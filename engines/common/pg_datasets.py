"""PostgreSQL-backed store and pandas compatibility bridge for processed datasets.

Processed CSV/Parquet tables under ``data/`` are mirrored into typed tables in
the PostgreSQL ``core`` schema (``core.dataset_catalog`` + ``core.ds_*``).
Local files remain untouched as rollback backups. In production the bridge
serves ``pandas.read_csv`` / ``pandas.read_parquet`` calls for managed paths
from PostgreSQL and write-through mirrors ``DataFrame.to_csv`` /
``to_parquet`` outputs back into PostgreSQL.

Isolated test runs (``PYTEST_CURRENT_TEST``) and explicit temp paths bypass the
bridge and keep using local files.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

logger = logging.getLogger("engines.common.pg_datasets")

_ORIG_READ_CSV = pd.read_csv
_ORIG_READ_PARQUET = pd.read_parquet
_ORIG_TO_CSV = pd.DataFrame.to_csv
_ORIG_TO_PARQUET = pd.DataFrame.to_parquet

_INSTALLED = False
_INSTALL_LOCK = threading.Lock()
_STATE = threading.local()
_CATALOG_READY = False
_CATALOG_LOCK = threading.Lock()

_MANAGED_SUFFIXES = {".csv", ".parquet"}
_EXCLUDED_PREFIXES = (
    "NSE/bhavcopy",
    "NSE/nsecache",
    "NSE/adjusted_equity",
    "veda",
    "research",
    "rsi_cross",
    "auth",
    "logs",
    "reports",
    "voice_samples",
)
_CSV_SUPPORTED_KWARGS = {"low_memory", "usecols", "nrows", "parse_dates", "dtype"}
_PARQUET_SUPPORTED_KWARGS = {"columns"}
_CATALOG_COLUMNS = (
    "dataset_key", "relative_path", "format", "table_name", "columns_json",
    "row_count", "source_mtime_ns", "source_size", "synced_at", "status",
    "metadata_json",
)
_READ_STATE = threading.local()


def _env_flag(name: str, default: bool = True) -> bool:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    return str(raw).strip().lower() not in {"0", "false", "no", "off"}


def bridge_active() -> bool:
    if not _env_flag("VEDA_PG_DATASETS", default=True):
        return False
    if not (os.environ.get("DATABASE_URL") or "").strip():
        return False
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("VEDA_PG_DATASETS_FORCE") != "1":
        return False
    return True


def _data_root() -> Path:
    from engines.common import config as cfg

    return Path(cfg.DATA_DIR).resolve()


def _resolve_managed(path: Any) -> tuple[str | None, Path | None]:
    if path is None:
        return None, None
    if isinstance(path, (bytes, bytearray)):
        return None, None
    if hasattr(path, "read") or hasattr(path, "write"):
        return None, None
    try:
        raw = os.fspath(path)
    except TypeError:
        return None, None
    if not raw or "\n" in str(raw):
        return None, None
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = Path.cwd() / p
    try:
        p = p.resolve()
        rel = p.relative_to(_data_root()).as_posix()
    except (ValueError, OSError):
        return None, None
    if p.suffix.lower() not in _MANAGED_SUFFIXES:
        return None, None
    lower_name = p.name.lower()
    if lower_name.startswith("~$") or ".tmp." in lower_name or lower_name.endswith(".tmp"):
        return None, None
    if any(rel == prefix or rel.startswith(prefix + "/") for prefix in _EXCLUDED_PREFIXES):
        return None, None
    return rel, p


def _table_name_for(key: str) -> str:
    stem = key.rsplit(".", 1)[0]
    safe = re.sub(r"[^0-9a-z]+", "_", stem.lower()).strip("_") or "dataset"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
    return f"ds_{safe[:40]}_{digest}"


def _safe_column_names(columns: list[Any]) -> tuple[list[tuple[str, str]], list[str]]:
    mapping: list[tuple[str, str]] = []
    used: dict[str, int] = {}
    for index, raw_name in enumerate(columns):
        source = str(raw_name) if raw_name is not None else f"column_{index + 1}"
        base = re.sub(r"[^0-9a-zA-Z_]+", "_", source).strip("_").lower()
        if not base:
            base = f"column_{index + 1}"
        if base[0].isdigit():
            base = "c_" + base
        if base == "_row_id":
            base = "c_row_id"
        base = base[:55]
        count = used.get(base, 0)
        used[base] = count + 1
        candidate = base if count == 0 else f"{base}_{count + 1}"
        while any(candidate == existing for _, existing in mapping):
            count += 1
            used[base] = count + 1
            candidate = f"{base}_{count + 1}"
        mapping.append((source, candidate))
    return mapping, [safe for _, safe in mapping]


def _connect():
    import psycopg
    from psycopg.rows import dict_row

    from backend.db.engine import get_psycopg_dsn

    con = psycopg.connect(get_psycopg_dsn(), row_factory=dict_row)
    _ensure_catalog(con)
    return con


def _ensure_catalog(con) -> None:
    global _CATALOG_READY
    if _CATALOG_READY:
        return
    with _CATALOG_LOCK:
        if _CATALOG_READY:
            return
        con.execute("CREATE SCHEMA IF NOT EXISTS core")
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS core.dataset_catalog (
                dataset_key TEXT PRIMARY KEY,
                relative_path TEXT NOT NULL UNIQUE,
                format TEXT NOT NULL,
                table_name TEXT NOT NULL,
                columns_json TEXT NOT NULL,
                row_count BIGINT NOT NULL DEFAULT 0,
                source_mtime_ns BIGINT,
                source_size BIGINT,
                synced_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'OK',
                metadata_json TEXT
            )
            """
        )
        con.commit()
        _CATALOG_READY = True


def _thread_connection():
    con = getattr(_READ_STATE, "con", None)
    if con is None or getattr(con, "closed", True):
        import psycopg
        from psycopg.rows import tuple_row

        from backend.db.engine import get_psycopg_dsn

        con = psycopg.connect(get_psycopg_dsn(), row_factory=tuple_row)
        _READ_STATE.con = con
    _ensure_catalog(con)
    return con


def _reset_thread_connection() -> None:
    con = getattr(_READ_STATE, "con", None)
    if con is not None:
        try:
            con.close()
        except Exception:
            pass
    _READ_STATE.con = None


def _catalog_row(con, key: str) -> dict[str, Any] | None:
    row = con.execute(
        f"SELECT {', '.join(_CATALOG_COLUMNS)} FROM core.dataset_catalog WHERE dataset_key = %s",
        (key,),
    ).fetchone()
    if row is None:
        return None
    if isinstance(row, dict):
        return row
    return dict(zip(_CATALOG_COLUMNS, row))


def _pg_type_for(series: pd.Series) -> tuple[str, str]:
    dtype = series.dtype
    if pd.api.types.is_bool_dtype(dtype):
        return "boolean", "bool"
    if pd.api.types.is_integer_dtype(dtype):
        return "bigint", "int"
    if pd.api.types.is_float_dtype(dtype):
        return "double precision", "float"
    if pd.api.types.is_datetime64_any_dtype(dtype):
        if getattr(dtype, "tz", None) is not None:
            return "timestamptz", "timestamp"
        return "timestamp", "timestamp"
    non_null = series.dropna()
    if not non_null.empty and all(isinstance(value, bool) for value in non_null.head(2000)):
        return "boolean", "bool"
    return "text", "text"


def _clean_value(value: Any, kind: str) -> Any:
    if value is None:
        return None
    if kind == "text":
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        if isinstance(value, (dict, list, tuple)):
            return json.dumps(value, ensure_ascii=False, default=str)
        return str(value)
    if kind == "bool":
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        return bool(value)
    if kind == "int":
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        return int(value)
    if kind == "float":
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        return float(value)
    if kind == "timestamp":
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        ts = pd.Timestamp(value)
        if pd.isna(ts):
            return None
        return ts.to_pydatetime()
    return value


def sync_dataset(path: Any, *, force: bool = False, format: str | None = None) -> dict[str, Any]:
    """Mirror a managed CSV/Parquet file into a typed PostgreSQL table."""
    rel, p = _resolve_managed(path)
    if rel is None or p is None:
        return {"status": "SKIPPED", "reason": "unmanaged"}
    if not p.exists():
        return {"status": "SKIPPED", "reason": "missing", "dataset_key": rel}
    if getattr(_STATE, "syncing", False):
        return {"status": "SKIPPED", "reason": "reentrant", "dataset_key": rel}
    _STATE.syncing = True
    try:
        stat = p.stat()
        fmt = format or p.suffix.lower().lstrip(".")
        key = rel
        with _connect() as con:
            existing = _catalog_row(con, key)
            if (
                not force
                and existing
                and existing.get("status") == "OK"
                and existing.get("source_mtime_ns") == stat.st_mtime_ns
                and existing.get("source_size") == stat.st_size
            ):
                reg = con.execute(
                    "SELECT to_regclass(%s) AS name",
                    (f'core."{existing["table_name"]}"',),
                ).fetchone()
                if reg and reg.get("name"):
                    return {
                        "status": "SKIPPED",
                        "reason": "unchanged",
                        "dataset_key": key,
                        "row_count": int(existing.get("row_count") or 0),
                    }
        if fmt == "csv":
            df = _ORIG_READ_CSV(p, low_memory=False)
        elif fmt == "parquet":
            df = _ORIG_READ_PARQUET(p)
        else:
            return {"status": "SKIPPED", "reason": f"unsupported format {fmt}", "dataset_key": key}

        mapping, safe_names = _safe_column_names(list(df.columns))
        types: list[str] = []
        kinds: list[str] = []
        for index in range(len(mapping)):
            pg_type, kind = _pg_type_for(df.iloc[:, index])
            types.append(pg_type)
            kinds.append(kind)

        values: list[tuple[Any, ...]] = []
        for row_values in df.itertuples(index=False, name=None):
            values.append(tuple(_clean_value(value, kind) for value, kind in zip(row_values, kinds)))

        table = _table_name_for(key)
        stage = f"{table}__stg_{os.getpid()}_{threading.get_ident()}"
        cols_ddl = ", ".join(
            ['"_row_id" BIGINT NOT NULL']
            + [f'"{safe}" {pg_type}' for safe, pg_type in zip(safe_names, types)]
        )
        copy_cols = ", ".join(['"_row_id"'] + [f'"{safe}"' for safe in safe_names])
        synced_at = datetime.now(timezone.utc).isoformat()
        columns_meta = [
            {"source": original, "column": safe, "type": pg_type, "kind": kind}
            for (original, safe), pg_type, kind in zip(mapping, types, kinds)
        ]

        with _connect() as con:
            con.execute(f'DROP TABLE IF EXISTS core."{stage}"')
            con.execute(f'CREATE TABLE core."{stage}" ({cols_ddl})')
            with con.cursor() as cur:
                with cur.copy(f'COPY core."{stage}" ({copy_cols}) FROM STDIN') as copy:
                    for row_id, row in enumerate(values, start=1):
                        copy.write_row((row_id, *row))
            con.execute(f'DROP TABLE IF EXISTS core."{table}"')
            con.execute(f'ALTER TABLE core."{stage}" RENAME TO "{table}"')
            con.execute(
                """
                INSERT INTO core.dataset_catalog
                    (dataset_key, relative_path, format, table_name, columns_json, row_count,
                     source_mtime_ns, source_size, synced_at, status, metadata_json)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'OK', %s)
                ON CONFLICT (dataset_key) DO UPDATE SET
                    relative_path = EXCLUDED.relative_path,
                    format = EXCLUDED.format,
                    table_name = EXCLUDED.table_name,
                    columns_json = EXCLUDED.columns_json,
                    row_count = EXCLUDED.row_count,
                    source_mtime_ns = EXCLUDED.source_mtime_ns,
                    source_size = EXCLUDED.source_size,
                    synced_at = EXCLUDED.synced_at,
                    status = EXCLUDED.status,
                    metadata_json = EXCLUDED.metadata_json
                """,
                (
                    key,
                    rel,
                    fmt,
                    table,
                    json.dumps(columns_meta, ensure_ascii=False),
                    len(df),
                    stat.st_mtime_ns,
                    stat.st_size,
                    synced_at,
                    json.dumps({"source_path": str(p)}, ensure_ascii=False),
                ),
            )
            con.commit()
        return {
            "status": "SYNCED",
            "dataset_key": key,
            "format": fmt,
            "table_name": table,
            "row_count": len(df),
            "column_count": len(mapping),
            "source_size": stat.st_size,
        }
    finally:
        _STATE.syncing = False


def _read_from_pg(con, row: dict[str, Any], *, columns: list[str] | None = None) -> pd.DataFrame:
    mapping = json.loads(row["columns_json"])
    if columns is not None:
        requested = [str(name) for name in columns]
        selected = [item for item in mapping if item["source"] in requested or item["column"] in requested]
        if len(selected) != len(requested):
            # Unknown column names: let pandas/file path raise the original error.
            raise KeyError(f"unknown parquet columns: {requested}")
    else:
        selected = mapping
    table = row["table_name"]
    select_cols = ", ".join(f'"{item["column"]}"' for item in selected)
    if select_cols:
        records = con.execute(
            f'SELECT {select_cols} FROM core."{table}" ORDER BY "_row_id"'
        ).fetchall()
    else:
        records = []
    if records:
        selected_columns = [item["column"] for item in selected]
        frame = pd.DataFrame(records, columns=selected_columns)
        frame = frame.rename(columns={item["column"]: item["source"] for item in selected})
        frame = frame[[item["source"] for item in selected]]
    else:
        frame = pd.DataFrame(columns=[item["source"] for item in selected])
    for item in selected:
        source = item["source"]
        kind = item.get("kind")
        if kind == "timestamp":
            frame[source] = pd.to_datetime(frame[source], errors="coerce")
        elif kind == "float":
            frame[source] = pd.to_numeric(frame[source], errors="coerce")
        elif kind == "int":
            frame[source] = pd.to_numeric(frame[source], errors="coerce")
            if not frame[source].isna().any():
                frame[source] = frame[source].astype("int64")
        elif kind == "bool" and not frame.empty:
            if not frame[source].isna().any():
                frame[source] = frame[source].astype(bool)
    return frame.reset_index(drop=True)


def try_read_dataset(path: Any, *, format: str | None = None, **kwargs: Any) -> pd.DataFrame | None:
    """Return the PostgreSQL-backed DataFrame, or None when the caller should fall back."""
    if not bridge_active():
        return None
    rel, p = _resolve_managed(path)
    if rel is None or p is None:
        return None
    fmt = format or p.suffix.lower().lstrip(".")
    allowed = _CSV_SUPPORTED_KWARGS if fmt == "csv" else _PARQUET_SUPPORTED_KWARGS
    if set(kwargs) - allowed:
        return None
    row: dict[str, Any] | None = None
    need_sync = False
    try:
        con = _thread_connection()
        row = _catalog_row(con, rel)
        stat = p.stat() if p.exists() else None
        if stat is not None and (
            row is None
            or row.get("status") != "OK"
            or row.get("source_mtime_ns") != stat.st_mtime_ns
            or row.get("source_size") != stat.st_size
        ):
            need_sync = True
        if row is None and stat is None:
            con.rollback()
            return None
        if need_sync:
            con.rollback()
            try:
                sync_dataset(p, format=fmt)
            except Exception as exc:  # noqa: BLE001 - never break the caller's file fallback
                logger.warning("[PGDatasets] sync failed for %s: %s", rel, exc)
                return None
            row = _catalog_row(con, rel)
        if row is None or row.get("status") != "OK":
            con.rollback()
            return None
        columns = kwargs.get("columns") if fmt == "parquet" else None
        frame = _read_from_pg(con, row, columns=columns)
        con.rollback()
    except Exception as exc:  # noqa: BLE001 - fall back to local file
        _reset_thread_connection()
        logger.warning("[PGDatasets] PG read failed for %s: %s", rel, exc)
        return None

    if fmt == "csv":
        usecols = kwargs.get("usecols")
        if usecols is not None:
            if callable(usecols):
                usecols = [column for column in frame.columns if usecols(column)]
            frame = frame[[column for column in usecols if column in frame.columns]]
        nrows = kwargs.get("nrows")
        if nrows is not None:
            frame = frame.head(int(nrows))
        parse_dates = kwargs.get("parse_dates")
        if parse_dates:
            if parse_dates is True:
                for column in frame.columns:
                    if any(token in str(column).lower() for token in ("date", "time", "timestamp")):
                        frame[column] = pd.to_datetime(frame[column], errors="coerce")
            elif isinstance(parse_dates, (list, tuple)):
                for column in parse_dates:
                    if column in frame.columns:
                        frame[column] = pd.to_datetime(frame[column], errors="coerce")
        dtype = kwargs.get("dtype")
        if isinstance(dtype, dict):
            for column, target in dtype.items():
                if column in frame.columns:
                    frame[column] = frame[column].astype(target)
    return frame


def read_dataset(path: Any, *, format: str | None = None, **kwargs: Any) -> pd.DataFrame:
    """Read via PostgreSQL when available, otherwise fall back to the local file."""
    frame = try_read_dataset(path, format=format, **kwargs)
    if frame is not None:
        return frame
    fmt = format or Path(os.fspath(path)).suffix.lower().lstrip(".")
    reader = _ORIG_READ_CSV if fmt == "csv" else _ORIG_READ_PARQUET
    return reader(path, **kwargs)


def dataset_info(path: Any) -> dict[str, Any] | None:
    """Return the catalog row for a managed dataset without touching the file."""
    rel, _p = _resolve_managed(path)
    if rel is None:
        return None
    try:
        con = _thread_connection()
        row = _catalog_row(con, rel)
        con.rollback()
        return row
    except Exception as exc:  # noqa: BLE001
        _reset_thread_connection()
        logger.warning("[PGDatasets] catalog lookup failed for %s: %s", rel, exc)
        return None


def sync_all_datasets(*, force: bool = False) -> dict[str, Any]:
    """Sync every managed CSV/Parquet file under DATA_DIR into PostgreSQL."""
    root = _data_root()
    files = sorted(
        p
        for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in _MANAGED_SUFFIXES
    )
    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for p in files:
        rel, resolved = _resolve_managed(p)
        if rel is None or resolved is None:
            continue
        try:
            result = sync_dataset(resolved, force=force)
            if result.get("status") == "SYNCED":
                results.append(result)
        except Exception as exc:  # noqa: BLE001
            errors.append({"dataset_key": rel, "error": f"{type(exc).__name__}: {exc}"})
    return {"files_found": len(files), "synced": results, "errors": errors}


def _ensure_synced_after_write(path_or_buf: Any) -> None:
    if not bridge_active() or getattr(_STATE, "syncing", False):
        return
    try:
        from engines.common import pg_stock_history

        stock_resolved = pg_stock_history._resolve(path_or_buf)
    except Exception:
        stock_resolved = None
    if stock_resolved is not None:
        _symbol, stock_path, _rel = stock_resolved
        if not stock_path.exists():
            return
        try:
            pg_stock_history.sync_stock_history_symbol(stock_path)
        except Exception as exc:  # noqa: BLE001 - write-through must not break writers
            logger.warning("[PGDatasets] stock history write-through failed for %s: %s", _symbol, exc)
        return
    rel, p = _resolve_managed(path_or_buf)
    if rel is None or p is None or not p.exists():
        return
    try:
        sync_dataset(p)
    except Exception as exc:  # noqa: BLE001 - write-through must not break writers
        logger.warning("[PGDatasets] write-through sync failed for %s: %s", rel, exc)


def _read_csv_wrapper(*args: Any, **kwargs: Any):
    if args:
        path_arg = args[0]
        extra_args = args[1:]
        clean_kwargs = kwargs
    else:
        path_arg = kwargs.get("filepath_or_buffer", kwargs.get("path_or_buf"))
        extra_args = ()
        clean_kwargs = {k: v for k, v in kwargs.items() if k not in ("filepath_or_buffer", "path_or_buf")}
    if not extra_args and path_arg is not None and bridge_active():
        frame = try_read_dataset(path_arg, format="csv", **clean_kwargs)
        if frame is not None:
            return frame
    return _ORIG_READ_CSV(*args, **kwargs)


def _read_parquet_wrapper(*args: Any, **kwargs: Any):
    if args:
        path_arg = args[0]
        extra_args = args[1:]
        clean_kwargs = kwargs
    else:
        path_arg = kwargs.get("path")
        extra_args = ()
        clean_kwargs = {k: v for k, v in kwargs.items() if k != "path"}
    if not extra_args and path_arg is not None and bridge_active():
        if set(clean_kwargs) <= {"columns"}:
            try:
                from engines.common import pg_stock_history

                stock_frame = pg_stock_history.try_read_stock_history(
                    path_arg, columns=clean_kwargs.get("columns")
                )
                if stock_frame is not None:
                    return stock_frame
            except Exception as exc:  # noqa: BLE001 - fall through to local file
                logger.warning("[PGDatasets] stock history read failed for %s: %s", path_arg, exc)
        frame = try_read_dataset(path_arg, format="parquet", **clean_kwargs)
        if frame is not None:
            return frame
    return _ORIG_READ_PARQUET(*args, **kwargs)


def _to_csv_wrapper(self, path_or_buf=None, *args: Any, **kwargs: Any):
    result = _ORIG_TO_CSV(self, path_or_buf, *args, **kwargs)
    _ensure_synced_after_write(path_or_buf)
    return result


def _to_parquet_wrapper(self, path=None, *args: Any, **kwargs: Any):
    result = _ORIG_TO_PARQUET(self, path, *args, **kwargs)
    _ensure_synced_after_write(path)
    return result


def install_pandas_bridge() -> None:
    """Install the pandas read/write bridge once per process."""
    global _INSTALLED
    if _INSTALLED:
        return
    with _INSTALL_LOCK:
        if _INSTALLED:
            return
        pd.read_csv = _read_csv_wrapper  # type: ignore[assignment]
        pd.read_parquet = _read_parquet_wrapper  # type: ignore[assignment]
        pd.DataFrame.to_csv = _to_csv_wrapper  # type: ignore[method-assign]
        pd.DataFrame.to_parquet = _to_parquet_wrapper  # type: ignore[method-assign]
        _INSTALLED = True
