"""PostgreSQL mirror for per-symbol stock history parquet files.

The canonical table is ``core.stock_history`` (symbol, date + OHLCV/isin/ca_info)
with per-symbol metadata in ``core.stock_history_catalog``. Existing parquet
files remain on disk as rollback backups.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from engines.common import pg_datasets as pgd

logger = logging.getLogger("engines.common.pg_stock_history")

_SYNC_STATE = threading.local()
_THREAD_STATE = threading.local()
_TABLES_READY = False
_TABLES_LOCK = threading.Lock()
_CATALOG_CACHE: dict[str, dict[str, Any]] = {}
_CATALOG_CACHE_LOCK = threading.Lock()
_CATALOG_COLUMNS = (
    "symbol", "relative_path", "columns_json", "row_count",
    "source_mtime_ns", "source_size", "synced_at", "status", "metadata_json",
)
_UNION_COLUMNS = (
    "date", "open", "high", "low", "close", "prev_close",
    "volume", "turnover", "trades", "isin", "ca_info",
)
_TEXT_COLUMNS = {"date", "isin", "ca_info"}
_COPY_COLUMNS = "symbol, date, open, high, low, close, prev_close, volume, turnover, trades, isin, ca_info"
_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS core.stock_history (
    symbol TEXT NOT NULL,
    date TEXT NOT NULL,
    open DOUBLE PRECISION,
    high DOUBLE PRECISION,
    low DOUBLE PRECISION,
    close DOUBLE PRECISION,
    prev_close DOUBLE PRECISION,
    volume DOUBLE PRECISION,
    turnover DOUBLE PRECISION,
    trades DOUBLE PRECISION,
    isin TEXT,
    ca_info TEXT
)
"""
_CATALOG_DDL = """
CREATE TABLE IF NOT EXISTS core.stock_history_catalog (
    symbol TEXT PRIMARY KEY,
    relative_path TEXT NOT NULL,
    columns_json TEXT NOT NULL,
    row_count BIGINT NOT NULL DEFAULT 0,
    source_mtime_ns BIGINT,
    source_size BIGINT,
    synced_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'OK',
    metadata_json TEXT
)
"""


def _resolve(path: Any) -> tuple[str, Path, str] | None:
    if path is None or isinstance(path, (bytes, bytearray)) or hasattr(path, "read"):
        return None
    try:
        raw = os.fspath(path)
    except TypeError:
        return None
    if not raw:
        return None
    from engines.common import config as cfg

    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = Path.cwd() / p
    try:
        p = p.resolve()
        root = Path(cfg.STOCK_HISTORY_CACHE).resolve()
        rel = p.relative_to(root).as_posix()
    except (ValueError, OSError):
        return None
    if "/" in rel or p.suffix.lower() != ".parquet":
        return None
    name = p.name.lower()
    if name.startswith("~$") or ".tmp" in name:
        return None
    symbol = p.stem.upper()
    if not symbol:
        return None
    return symbol, p, rel


def _ensure_tables(con) -> None:
    global _TABLES_READY
    if _TABLES_READY:
        return
    with _TABLES_LOCK:
        if _TABLES_READY:
            return
        pgd._ensure_catalog(con)
        con.execute(_TABLE_DDL)
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_stock_history_symbol_date "
            "ON core.stock_history (symbol, date)"
        )
        con.execute(_CATALOG_DDL)
        con.commit()
        _TABLES_READY = True


def _thread_con():
    con = getattr(_THREAD_STATE, "con", None)
    if con is None or getattr(con, "closed", True):
        import psycopg
        from psycopg.rows import tuple_row

        from backend.db.engine import get_psycopg_dsn

        con = psycopg.connect(get_psycopg_dsn(), row_factory=tuple_row)
        _THREAD_STATE.con = con
    if not _TABLES_READY:
        _ensure_tables(con)
    return con


def _as_catalog_dict(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    if isinstance(row, dict):
        return row
    return dict(zip(_CATALOG_COLUMNS, row))


def _catalog_row(
    con, symbol: str, *, use_cache: bool = True, refresh: bool = False
) -> dict[str, Any] | None:
    if use_cache and not refresh:
        with _CATALOG_CACHE_LOCK:
            cached = _CATALOG_CACHE.get(symbol)
        if cached is not None:
            return cached
    row = con.execute(
        f"SELECT {', '.join(_CATALOG_COLUMNS)} FROM core.stock_history_catalog WHERE symbol = %s",
        (symbol,),
    ).fetchone()
    result = _as_catalog_dict(row)
    if result is not None:
        with _CATALOG_CACHE_LOCK:
            _CATALOG_CACHE[symbol] = result
    return result


def _cache_catalog_row(con, symbol: str) -> dict[str, Any] | None:
    with _CATALOG_CACHE_LOCK:
        _CATALOG_CACHE.pop(symbol, None)
    return _catalog_row(con, symbol, use_cache=False)


def sync_stock_history_symbol(path: Any, *, force: bool = False) -> dict[str, Any]:
    resolved = _resolve(path)
    if resolved is None:
        return {"status": "SKIPPED", "reason": "unmanaged"}
    symbol, p, rel = resolved
    if not p.exists():
        return {"status": "SKIPPED", "reason": "missing", "symbol": symbol}
    if getattr(_SYNC_STATE, "syncing", False):
        return {"status": "SKIPPED", "reason": "reentrant", "symbol": symbol}
    _SYNC_STATE.syncing = True
    try:
        stat = p.stat()
        con = _thread_con()
        try:
            existing = _catalog_row(con, symbol, use_cache=False)
            if (
                not force
                and existing
                and existing.get("status") == "OK"
                and existing.get("source_mtime_ns") == stat.st_mtime_ns
                and existing.get("source_size") == stat.st_size
            ):
                con.rollback()
                return {
                    "status": "SKIPPED",
                    "reason": "unchanged",
                    "symbol": symbol,
                    "row_count": int(existing.get("row_count") or 0),
                }

            frame = pgd._ORIG_READ_PARQUET(p)
            columns = [str(column) for column in frame.columns]
            column_index = {str(column): index for index, column in enumerate(frame.columns)}
            rows: list[tuple[Any, ...]] = []
            for record in frame.itertuples(index=False, name=None):
                values = []
                for column in _UNION_COLUMNS:
                    index = column_index.get(column)
                    if index is None:
                        values.append(None)
                    else:
                        kind = "text" if column in _TEXT_COLUMNS else "float"
                        values.append(pgd._clean_value(record[index], kind))
                rows.append((symbol, *values))

            synced_at = datetime.now(timezone.utc).isoformat()
            con.rollback()
            con.execute("DELETE FROM core.stock_history WHERE symbol = %s", (symbol,))
            with con.cursor() as cur:
                with cur.copy(f"COPY core.stock_history ({_COPY_COLUMNS}) FROM STDIN") as copy:
                    for row in rows:
                        copy.write_row(row)
            con.execute(
                """
                INSERT INTO core.stock_history_catalog
                    (symbol, relative_path, columns_json, row_count, source_mtime_ns,
                     source_size, synced_at, status, metadata_json)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'OK', %s)
                ON CONFLICT (symbol) DO UPDATE SET
                    relative_path = EXCLUDED.relative_path,
                    columns_json = EXCLUDED.columns_json,
                    row_count = EXCLUDED.row_count,
                    source_mtime_ns = EXCLUDED.source_mtime_ns,
                    source_size = EXCLUDED.source_size,
                    synced_at = EXCLUDED.synced_at,
                    status = EXCLUDED.status,
                    metadata_json = EXCLUDED.metadata_json
                """,
                (
                    symbol,
                    rel,
                    json.dumps(columns),
                    len(rows),
                    stat.st_mtime_ns,
                    stat.st_size,
                    synced_at,
                    json.dumps({"source_path": str(p)}),
                ),
            )
            con.commit()
            with _CATALOG_CACHE_LOCK:
                _CATALOG_CACHE[symbol] = {
                    "symbol": symbol,
                    "relative_path": rel,
                    "columns_json": json.dumps(columns),
                    "row_count": len(rows),
                    "source_mtime_ns": stat.st_mtime_ns,
                    "source_size": stat.st_size,
                    "synced_at": synced_at,
                    "status": "OK",
                    "metadata_json": json.dumps({"source_path": str(p)}),
                }
        except Exception:
            con.rollback()
            raise
        return {
            "status": "SYNCED",
            "symbol": symbol,
            "row_count": len(rows),
            "column_count": len(columns),
        }
    finally:
        _SYNC_STATE.syncing = False


def sync_stock_history_file(path: Any) -> dict[str, Any]:
    """Write-through helper called by the stock-history builder."""
    if not pgd.bridge_active():
        return {"status": "SKIPPED", "reason": "bridge inactive"}
    resolved = _resolve(path)
    if resolved is None:
        return {"status": "SKIPPED", "reason": "unmanaged"}
    return sync_stock_history_symbol(resolved[1])


def try_read_stock_history(path: Any, *, columns: list[str] | None = None) -> pd.DataFrame | None:
    if not pgd.bridge_active():
        return None
    resolved = _resolve(path)
    if resolved is None:
        return None
    symbol, p, _rel = resolved
    con = None
    try:
        con = _thread_con()
        row = _catalog_row(con, symbol)
        stat = p.stat() if p.exists() else None
        if stat is not None and (
            row is None
            or row.get("status") != "OK"
            or row.get("source_mtime_ns") != stat.st_mtime_ns
            or row.get("source_size") != stat.st_size
        ):
            con.rollback()
            try:
                sync_stock_history_symbol(p)
            except Exception as exc:  # noqa: BLE001 - fall back to file
                logger.warning("[PGStockHistory] sync failed for %s: %s", symbol, exc)
                return None
            row = _catalog_row(con, symbol, use_cache=False)
        if row is None or row.get("status") != "OK":
            con.rollback()
            return None
        manifest_columns = json.loads(row["columns_json"])
        if columns is not None:
            requested = [str(column) for column in columns]
            if any(column not in manifest_columns for column in requested):
                con.rollback()
                return None
            selected = requested
        else:
            selected = [column for column in manifest_columns if column in _UNION_COLUMNS]
        if not selected:
            con.rollback()
            return pd.DataFrame()
        select_sql = ", ".join(f'"{column}"' for column in selected)
        records = con.execute(
            f"SELECT {select_sql} FROM core.stock_history WHERE symbol = %s ORDER BY date",
            (symbol,),
        ).fetchall()
        con.rollback()
        if records:
            frame = pd.DataFrame(records, columns=selected)
        else:
            frame = pd.DataFrame(columns=selected)
        for column in selected:
            if column in _TEXT_COLUMNS:
                if records:
                    frame[column] = frame[column].astype(object)
            else:
                frame[column] = pd.to_numeric(frame[column], errors="coerce")
        return frame.reset_index(drop=True)
    except Exception as exc:  # noqa: BLE001
        if con is not None:
            try:
                con.rollback()
            except Exception:
                pass
        logger.warning("[PGStockHistory] PG read failed for %s: %s", symbol, exc)
        return None


def rebuild_stock_history_from_parquet() -> dict[str, Any]:
    """Load every stock-history parquet file into PG via one streaming pass."""
    import duckdb
    import pyarrow.parquet as pq

    from engines.common import config as cfg

    root = Path(cfg.STOCK_HISTORY_CACHE)
    files = sorted(p for p in root.glob("*.parquet") if ".tmp" not in p.name.lower())
    if not files:
        return {"status": "EMPTY", "files": 0, "rows": 0}
    glob_path = str(root / "*.parquet").replace("\\", "/")
    stage = f"stock_history__stg_{os.getpid()}"
    con = pgd._connect()
    try:
        _ensure_tables(con)
        ddl_stage = _TABLE_DDL.replace("core.stock_history", f'core."{stage}"')
        con.execute(f'DROP TABLE IF EXISTS core."{stage}"')
        con.execute(ddl_stage)
        query = f"""
            SELECT
                regexp_extract(filename, '[\\\\/]([^\\\\/]+)\\.parquet$', 1) AS symbol,
                CAST(date AS VARCHAR) AS date,
                CAST(open AS DOUBLE) AS open,
                CAST(high AS DOUBLE) AS high,
                CAST(low AS DOUBLE) AS low,
                CAST(close AS DOUBLE) AS close,
                CAST(prev_close AS DOUBLE) AS prev_close,
                CAST(volume AS DOUBLE) AS volume,
                CAST(turnover AS DOUBLE) AS turnover,
                CAST(trades AS DOUBLE) AS trades,
                CAST(isin AS VARCHAR) AS isin,
                CAST(ca_info AS VARCHAR) AS ca_info
            FROM read_parquet('{glob_path}', union_by_name = true, filename = true)
        """
        duck = duckdb.connect()
        relation = duck.execute(query)
        total_rows = 0
        with con.cursor() as cur:
            with cur.copy(f'COPY core."{stage}" ({_COPY_COLUMNS}) FROM STDIN') as copy:
                while True:
                    batch = relation.fetchmany(50000)
                    if not batch:
                        break
                    for row in batch:
                        copy.write_row(tuple(row))
                    total_rows += len(batch)
        con.execute(
            f'CREATE INDEX idx_{stage}_symbol_date ON core."{stage}" (symbol, date)'
        )
        con.execute("DROP TABLE IF EXISTS core.stock_history")
        con.execute(f'ALTER TABLE core."{stage}" RENAME TO stock_history')
        con.execute(
            f'ALTER INDEX idx_{stage}_symbol_date RENAME TO idx_stock_history_symbol_date'
        )

        counts = {
            row["symbol"]: int(row["n"])
            for row in con.execute(
                "SELECT symbol, COUNT(*) AS n FROM core.stock_history GROUP BY symbol"
            ).fetchall()
        }
        synced_at = datetime.now(timezone.utc).isoformat()
        catalog_rows = []
        for p in files:
            symbol = p.stem.upper()
            try:
                schema_cols = [str(name) for name in pq.read_schema(p).names]
            except Exception:
                schema_cols = [column for column in _UNION_COLUMNS]
            stat = p.stat()
            catalog_rows.append(
                (
                    symbol,
                    p.name,
                    json.dumps(schema_cols),
                    counts.get(symbol, 0),
                    stat.st_mtime_ns,
                    stat.st_size,
                    synced_at,
                    "OK",
                    json.dumps({"source_path": str(p)}),
                )
            )
        con.execute("DELETE FROM core.stock_history_catalog")
        with con.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO core.stock_history_catalog
                    (symbol, relative_path, columns_json, row_count, source_mtime_ns,
                     source_size, synced_at, status, metadata_json)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                catalog_rows,
            )
        con.commit()
        return {
            "status": "SYNCED",
            "files": len(files),
            "rows": total_rows,
            "symbols": len(counts),
            "catalog_rows": len(catalog_rows),
        }
    finally:
        con.close()
