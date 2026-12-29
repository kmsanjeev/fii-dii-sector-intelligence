"""DuckDB store for RSI Cross derived data with build guardrails.

Tables (schema version ``rsi-cross-1.0``):
  meta               build manifest (key/value)
  futures_contracts  raw stock-futures contract rows read from F&O bhavcopy
  futures_bars       ratio back-adjusted continuous stock-futures bars
  futures_snapshots  latest 1D / 1W screener rows per active symbol
  universe           active F&O stock-futures symbols + sector/theme tags
  cash_bars          platform stock_history bars (trimmed window) for active symbols
  nifty_daily        Nifty 50 spot daily history cache

Builds write a temporary database, validate it, then atomically replace the
target file.  API readers open short-lived read-only connections.
"""

from __future__ import annotations

import io
import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from engines.common import config as cfg

SCHEMA_VERSION = "rsi-cross-1.0"
_DEFAULT_SQLITE_PATH = Path(cfg.RSI_CROSS_DB)


def is_postgres_store(db_path: Path | str | None = None) -> bool:
    """True when the default RSI Cross store is served from PostgreSQL.

    Explicit non-default paths (tests/CLI overrides) keep the DuckDB backend.
    """
    if not (os.environ.get("DATABASE_URL") or "").strip():
        return False
    requested = Path(db_path) if db_path is not None else Path(cfg.RSI_CROSS_DB)
    return requested == _DEFAULT_SQLITE_PATH
SIGNAL_KEYS = {"cross_up", "cross_dn", "above_ma", "below_ma", "none"}
TIMEFRAMES = ("1D", "1W")

CASH_BAR_COLUMNS = ["symbol", "trade_date", "open", "high", "low", "close", "volume"]
NIFTY_COLUMNS = ["trade_date", "open", "high", "low", "close", "volume"]
UNIVERSE_COLUMNS = ["symbol", "slug", "sector", "theme", "industry", "latest_expiry", "lot_size", "is_active"]
CONTRACT_COLUMNS = [
    "symbol", "trade_date", "expiry_date", "open", "high", "low", "close",
    "volume", "oi", "oi_change", "lot_size", "schema_variant", "source_file",
]
BAR_COLUMNS = [
    "symbol", "slug", "trade_date", "open", "high", "low", "close", "close_unadjusted",
    "volume", "oi", "lot_size", "contract_expiry", "roll", "adj_factor",
]
SNAPSHOT_COLUMNS = [
    "timeframe", "symbol", "slug", "universe", "sector", "theme", "date", "close",
    "change_1d_pct", "change_5d_pct", "volume", "volume_change_pct", "rsi", "rsi_ma",
    "rsi_gap", "rsi_change", "cross_up", "cross_dn", "signal", "signal_key", "trend",
    "trend_key", "last_cross", "bars_since_cross", "oi", "oi_change_pct", "oi_roll",
    "high_52w", "low_52w", "pos_52w", "nifty_regime", "nifty_close", "nifty_sma200",
    "bars_count", "live_used",
]


class StoreError(RuntimeError):
    """Raised for DuckDB store read/write failures."""


class StoreValidationError(StoreError):
    """Raised when a build fails reconciliation checks before publishing."""

    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        preview = "; ".join(self.errors[:15])
        more = f" (+{len(self.errors) - 15} more)" if len(self.errors) > 15 else ""
        super().__init__(f"RSI Cross build validation failed: {preview}{more}")


def _as_frame(frame: pd.DataFrame | None, columns: list[str]) -> pd.DataFrame:
    if frame is None:
        return pd.DataFrame(columns=columns)
    out = frame.copy()
    for column in columns:
        if column not in out.columns:
            out[column] = None
    return out[columns].reset_index(drop=True)


def _dt(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce").dt.normalize()


def _duplicate_count(frame: pd.DataFrame, keys: list[str]) -> int:
    if frame.empty:
        return 0
    return int(frame.duplicated(subset=keys).sum())


def validate_tables(
    *,
    meta: dict[str, Any] | None,
    universe: pd.DataFrame,
    futures_contracts: pd.DataFrame,
    futures_bars: pd.DataFrame,
    futures_snapshots: pd.DataFrame,
    cash_bars: pd.DataFrame,
    nifty_daily: pd.DataFrame,
    expected_latest: str | None = None,
) -> dict[str, Any]:
    """Reconcile derived tables before writing; raises StoreValidationError on failure."""
    errors: list[str] = []
    universe = _as_frame(universe, UNIVERSE_COLUMNS)
    contracts = _as_frame(futures_contracts, CONTRACT_COLUMNS)
    bars = _as_frame(futures_bars, BAR_COLUMNS)
    snapshots = _as_frame(futures_snapshots, SNAPSHOT_COLUMNS)
    cash = _as_frame(cash_bars, CASH_BAR_COLUMNS)
    nifty = _as_frame(nifty_daily, NIFTY_COLUMNS)

    if meta is not None and str(meta.get("schema_version", SCHEMA_VERSION)) != SCHEMA_VERSION:
        errors.append(f"schema_version mismatch: {meta.get('schema_version')} != {SCHEMA_VERSION}")

    # --- universe ---------------------------------------------------------
    if universe.empty:
        errors.append("universe is empty")
    else:
        if universe["symbol"].isna().any() or (universe["symbol"].astype(str).str.strip() == "").any():
            errors.append("universe has blank symbols")
        if universe["symbol"].duplicated().any():
            errors.append("universe has duplicate symbols")
        if _dt(universe["latest_expiry"]).isna().any():
            errors.append("universe has null latest_expiry")
    active_symbols = set(universe["symbol"].astype(str).str.upper()) if not universe.empty else set()

    # --- raw contracts ----------------------------------------------------
    if contracts.empty:
        errors.append("futures_contracts is empty")
    else:
        if _duplicate_count(contracts, ["symbol", "trade_date", "expiry_date"]):
            errors.append("futures_contracts has duplicate (symbol, trade_date, expiry_date) rows")
        if contracts[["symbol", "trade_date", "expiry_date"]].isna().any().any():
            errors.append("futures_contracts has null keys")
        if _dt(contracts["expiry_date"]).lt(_dt(contracts["trade_date"])).any():
            errors.append("futures_contracts has expiry_date before trade_date")
        numeric = contracts[["open", "high", "low", "close"]].apply(pd.to_numeric, errors="coerce")
        if numeric.isna().any().any() or (numeric <= 0).any().any():
            errors.append("futures_contracts has non-positive or missing OHLC")
        if (numeric["high"] < numeric["low"]).any():
            errors.append("futures_contracts has high < low")
        if (pd.to_numeric(contracts["volume"], errors="coerce").fillna(0) < 0).any():
            errors.append("futures_contracts has negative volume")
        if (pd.to_numeric(contracts["oi"], errors="coerce").fillna(0) < 0).any():
            errors.append("futures_contracts has negative OI")
        latest_contract = _dt(contracts["trade_date"]).max()
        if expected_latest and latest_contract != pd.Timestamp(expected_latest).normalize():
            errors.append(f"futures_contracts latest date {latest_contract.date()} != source {expected_latest}")

    # --- continuous bars --------------------------------------------------
    if bars.empty:
        errors.append("futures_bars is empty")
    else:
        if _duplicate_count(bars, ["symbol", "trade_date"]):
            errors.append("futures_bars has duplicate (symbol, trade_date) rows")
        if _dt(bars["trade_date"]).isna().any() or bars["symbol"].isna().any():
            errors.append("futures_bars has null keys")
        numeric = bars[["open", "high", "low", "close"]].apply(pd.to_numeric, errors="coerce")
        if numeric.isna().any().any() or (numeric <= 0).any().any():
            errors.append("futures_bars has non-positive or missing OHLC")
        if (numeric["high"] < numeric["low"]).any():
            errors.append("futures_bars has high < low")
        adj = pd.to_numeric(bars["adj_factor"], errors="coerce")
        if adj.isna().any() or (adj <= 0).any():
            errors.append("futures_bars has invalid adj_factor")
        if not set(bars["symbol"].astype(str).str.upper()).issuperset(active_symbols):
            errors.append("futures_bars missing active universe symbols")
        latest_bar = _dt(bars["trade_date"]).max()
        if expected_latest and latest_bar != pd.Timestamp(expected_latest).normalize():
            errors.append(f"futures_bars latest date {latest_bar.date()} != source {expected_latest}")
        ordered = bars.assign(
            _trade_date=_dt(bars["trade_date"]),
            _expiry=_dt(bars["contract_expiry"]),
            _roll=bars["roll"].fillna(False).astype(bool),
        ).sort_values(["symbol", "_trade_date"])
        prev_expiry = ordered.groupby("symbol")["_expiry"].shift(1)
        first_rows = prev_expiry.isna()
        if (ordered["_roll"] & first_rows).any():
            errors.append("futures_bars has roll=True on a symbol's first bar")
        bad_roll = ordered["_roll"] & prev_expiry.notna() & (ordered["_expiry"] == prev_expiry)
        if bad_roll.any():
            errors.append("futures_bars has roll=True without an expiry change")
        changed_expiry = prev_expiry.notna() & (ordered["_expiry"] != prev_expiry)
        missing_roll = changed_expiry & ~ordered["_roll"]
        if missing_roll.any():
            errors.append("futures_bars has expiry change without roll=True")

    # --- snapshots --------------------------------------------------------
    if snapshots.empty:
        errors.append("futures_snapshots is empty")
    else:
        if _duplicate_count(snapshots, ["timeframe", "symbol"]):
            errors.append("futures_snapshots has duplicate (timeframe, symbol) rows")
        if set(snapshots["timeframe"].astype(str)) != set(TIMEFRAMES):
            errors.append(f"futures_snapshots timeframes {sorted(set(snapshots['timeframe']))} != {list(TIMEFRAMES)}")
        for timeframe in TIMEFRAMES:
            symbols = set(snapshots.loc[snapshots["timeframe"] == timeframe, "symbol"].astype(str).str.upper())
            missing = sorted(active_symbols - symbols)
            if missing:
                errors.append(f"futures_snapshots {timeframe} missing active symbols: {missing[:5]}")
        if snapshots["symbol"].duplicated().any() and len(snapshots) != len(active_symbols) * len(TIMEFRAMES):
            errors.append("futures_snapshots row count != active_symbols * 2")
        if _dt(snapshots["date"]).isna().any():
            errors.append("futures_snapshots has null dates")
        if expected_latest and (_dt(snapshots["date"]) != pd.Timestamp(expected_latest).normalize()).any():
            errors.append("futures_snapshots date != source latest date")
        bad_signal = ~snapshots["signal_key"].astype(str).isin(SIGNAL_KEYS)
        if bad_signal.any():
            errors.append("futures_snapshots has invalid signal_key")
        rsi = pd.to_numeric(snapshots["rsi"], errors="coerce")
        if ((rsi < 0) | (rsi > 100)).any():
            errors.append("futures_snapshots has RSI outside [0, 100]")

    # --- cash bars --------------------------------------------------------
    if not cash.empty:
        if _duplicate_count(cash, ["symbol", "trade_date"]):
            errors.append("cash_bars has duplicate (symbol, trade_date) rows")
        if _dt(cash["trade_date"]).isna().any() or cash["symbol"].isna().any():
            errors.append("cash_bars has null keys")
        numeric = cash[["open", "high", "low", "close"]].apply(pd.to_numeric, errors="coerce")
        if numeric.isna().any().any() or (numeric <= 0).any().any():
            errors.append("cash_bars has non-positive or missing OHLC")
        if (numeric["high"] < numeric["low"]).any():
            errors.append("cash_bars has high < low")
        if (pd.to_numeric(cash["volume"], errors="coerce").fillna(0) < 0).any():
            errors.append("cash_bars has negative volume")

    # --- nifty ------------------------------------------------------------
    if not nifty.empty:
        if _duplicate_count(nifty, ["trade_date"]):
            errors.append("nifty_daily has duplicate trade_date rows")
        if _dt(nifty["trade_date"]).isna().any():
            errors.append("nifty_daily has null trade_date")
        close = pd.to_numeric(nifty["close"], errors="coerce")
        if close.isna().any() or (close <= 0).any():
            errors.append("nifty_daily has invalid close")
        ordered_nifty = _dt(nifty["trade_date"])
        if ordered_nifty.is_monotonic_decreasing or not ordered_nifty.is_monotonic_increasing:
            errors.append("nifty_daily is not sorted ascending by date")

    if errors:
        raise StoreValidationError(errors)

    return {
        "schema_version": SCHEMA_VERSION,
        "universe_symbols": int(len(universe)),
        "futures_contracts": int(len(contracts)),
        "futures_bars": int(len(bars)),
        "futures_symbols": int(bars["symbol"].nunique()) if not bars.empty else 0,
        "futures_snapshots": int(len(snapshots)),
        "cash_symbols": int(cash["symbol"].nunique()) if not cash.empty else 0,
        "cash_bars": int(len(cash)),
        "nifty_rows": int(len(nifty)),
        "contracts_latest": _dt(contracts["trade_date"]).max().date().isoformat() if not contracts.empty else None,
        "bars_latest": _dt(bars["trade_date"]).max().date().isoformat() if not bars.empty else None,
        "cash_latest": _dt(cash["trade_date"]).max().date().isoformat() if not cash.empty else None,
        "nifty_latest": _dt(nifty["trade_date"]).max().date().isoformat() if not nifty.empty else None,
    }


_SCHEMA_SQL = """
CREATE TABLE meta (
    key VARCHAR PRIMARY KEY,
    value VARCHAR
);
CREATE TABLE futures_contracts (
    symbol VARCHAR NOT NULL,
    trade_date DATE NOT NULL,
    expiry_date DATE NOT NULL,
    open DOUBLE NOT NULL,
    high DOUBLE NOT NULL,
    low DOUBLE NOT NULL,
    close DOUBLE NOT NULL,
    volume DOUBLE,
    oi DOUBLE,
    oi_change DOUBLE,
    lot_size DOUBLE,
    schema_variant VARCHAR,
    source_file VARCHAR,
    PRIMARY KEY (symbol, trade_date, expiry_date)
);
CREATE TABLE futures_bars (
    symbol VARCHAR NOT NULL,
    slug VARCHAR NOT NULL,
    trade_date DATE NOT NULL,
    open DOUBLE NOT NULL,
    high DOUBLE NOT NULL,
    low DOUBLE NOT NULL,
    close DOUBLE NOT NULL,
    close_unadjusted DOUBLE,
    volume DOUBLE,
    oi DOUBLE,
    lot_size DOUBLE,
    contract_expiry DATE,
    roll BOOLEAN,
    adj_factor DOUBLE,
    PRIMARY KEY (symbol, trade_date)
);
CREATE TABLE futures_snapshots (
    timeframe VARCHAR NOT NULL,
    symbol VARCHAR NOT NULL,
    slug VARCHAR,
    universe VARCHAR,
    sector VARCHAR,
    theme VARCHAR,
    date DATE,
    close DOUBLE,
    change_1d_pct DOUBLE,
    change_5d_pct DOUBLE,
    volume DOUBLE,
    volume_change_pct DOUBLE,
    rsi DOUBLE,
    rsi_ma DOUBLE,
    rsi_gap DOUBLE,
    rsi_change DOUBLE,
    cross_up BOOLEAN,
    cross_dn BOOLEAN,
    signal VARCHAR,
    signal_key VARCHAR,
    trend VARCHAR,
    trend_key VARCHAR,
    last_cross VARCHAR,
    bars_since_cross BIGINT,
    oi DOUBLE,
    oi_change_pct DOUBLE,
    oi_roll BOOLEAN,
    high_52w DOUBLE,
    low_52w DOUBLE,
    pos_52w DOUBLE,
    nifty_regime VARCHAR,
    nifty_close DOUBLE,
    nifty_sma200 DOUBLE,
    bars_count BIGINT,
    live_used BOOLEAN,
    PRIMARY KEY (timeframe, symbol)
);
CREATE TABLE universe (
    symbol VARCHAR PRIMARY KEY,
    slug VARCHAR,
    sector VARCHAR,
    theme VARCHAR,
    industry VARCHAR,
    latest_expiry DATE,
    lot_size DOUBLE,
    is_active BOOLEAN
);
CREATE TABLE cash_bars (
    symbol VARCHAR NOT NULL,
    trade_date DATE NOT NULL,
    open DOUBLE,
    high DOUBLE,
    low DOUBLE,
    close DOUBLE,
    volume DOUBLE,
    PRIMARY KEY (symbol, trade_date)
);
CREATE TABLE nifty_daily (
    trade_date DATE PRIMARY KEY,
    open DOUBLE,
    high DOUBLE,
    low DOUBLE,
    close DOUBLE,
    volume DOUBLE
);
"""


def _insert_frame(con: duckdb.DuckDBPyConnection, view: str, sql: str, frame: pd.DataFrame, columns: list[str]) -> None:
    df = _as_frame(frame, columns).copy()
    # Convert datetime-like object columns to pandas timestamps and NaN to None for safe casting.
    for column in df.columns:
        if df[column].dtype == object:
            series = df[column]
            if series.map(lambda v: hasattr(v, "date") or hasattr(v, "year")).any():
                df[column] = pd.to_datetime(series, errors="coerce")
    con.register(view, df)
    con.execute(sql.replace("{view}", view))
    con.unregister(view)


def _pg_value(v: Any) -> Any:
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, pd.Timestamp):
        return v.date()
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, np.datetime64):
        return pd.Timestamp(v).date()
    if hasattr(v, "to_pydatetime"):
        try:
            return v.to_pydatetime().date()
        except Exception:
            pass
    if hasattr(v, "item"):
        try:
            return v.item()
        except Exception:
            pass
    return v


def _write_db_postgres(
    *,
    meta: dict[str, Any],
    universe: pd.DataFrame,
    futures_contracts: pd.DataFrame,
    futures_bars: pd.DataFrame,
    futures_snapshots: pd.DataFrame,
    cash_bars: pd.DataFrame,
    nifty_daily: pd.DataFrame,
    schema: str = "rsi_cross",
) -> None:
    import psycopg

    from backend.db.engine import get_psycopg_dsn

    tables = [
        ("futures_contracts", CONTRACT_COLUMNS, futures_contracts),
        ("futures_bars", BAR_COLUMNS, futures_bars),
        ("futures_snapshots", SNAPSHOT_COLUMNS, futures_snapshots),
        ("universe", UNIVERSE_COLUMNS, universe),
        ("cash_bars", CASH_BAR_COLUMNS, cash_bars),
        ("nifty_daily", NIFTY_COLUMNS, nifty_daily),
    ]
    meta_rows = [
        (str(key), value if isinstance(value, str) else json.dumps(value, default=str))
        for key, value in (meta or {}).items()
    ]
    date_columns = {
        "latest_expiry", "trade_date", "contract_expiry", "expiry_date", "date",
    }
    integer_columns = {"bars_since_cross", "bars_count"}

    def _copy_frame(cur, table: str, columns: list[str], frame: pd.DataFrame | None) -> None:
        out = _as_frame(frame, columns).copy()
        for column in columns:
            if column in date_columns:
                out[column] = pd.to_datetime(out[column], errors="coerce").dt.strftime("%Y-%m-%d")
            elif column in integer_columns:
                out[column] = pd.to_numeric(out[column], errors="coerce").round().astype("Int64")
        buffer = io.StringIO()
        out.to_csv(buffer, index=False, header=False, na_rep="\\N")
        with cur.copy(
            f"COPY {schema}.{table} ({', '.join(columns)}) FROM STDIN WITH (FORMAT CSV, NULL '\\N')"
        ) as copy:
            copy.write(buffer.getvalue())

    with psycopg.connect(get_psycopg_dsn()) as con:
        with con.cursor() as cur:
            cur.execute(
                "TRUNCATE TABLE "
                + ", ".join(f"{schema}.{name}" for name, _, _ in tables)
                + f", {schema}.meta RESTART IDENTITY CASCADE"
            )
            for table, columns, frame in tables:
                _copy_frame(cur, table, columns, frame)
            if meta_rows:
                meta_frame = pd.DataFrame(meta_rows, columns=["key", "value"])
                buffer = io.StringIO()
                meta_frame.to_csv(buffer, index=False, header=False, na_rep="\\N")
                with cur.copy(
                    f"COPY {schema}.meta (key, value) FROM STDIN WITH (FORMAT CSV, NULL '\\N')"
                ) as copy:
                    copy.write(buffer.getvalue())
        con.commit()


def write_db(
    db_path: Path | str,
    *,
    meta: dict[str, Any],
    universe: pd.DataFrame,
    futures_contracts: pd.DataFrame,
    futures_bars: pd.DataFrame,
    futures_snapshots: pd.DataFrame,
    cash_bars: pd.DataFrame,
    nifty_daily: pd.DataFrame,
    expected_latest: str | None = None,
    validate: bool = True,
) -> dict[str, Any]:
    """Validate tables and atomically replace the store (PostgreSQL default, DuckDB override)."""
    target = Path(db_path)
    report = validate_tables(
        meta=meta,
        universe=universe,
        futures_contracts=futures_contracts,
        futures_bars=futures_bars,
        futures_snapshots=futures_snapshots,
        cash_bars=cash_bars,
        nifty_daily=nifty_daily,
        expected_latest=expected_latest,
    ) if validate else {}
    if is_postgres_store(db_path):
        _write_db_postgres(
            meta=meta,
            universe=universe,
            futures_contracts=futures_contracts,
            futures_bars=futures_bars,
            futures_snapshots=futures_snapshots,
            cash_bars=cash_bars,
            nifty_daily=nifty_daily,
        )
        return report
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.stem + ".tmp" + target.suffix)
    for leftover in (tmp, Path(str(tmp) + ".wal")):
        try:
            leftover.unlink()
        except FileNotFoundError:
            pass
    con = duckdb.connect(str(tmp))
    try:
        con.execute(_SCHEMA_SQL)
        _insert_frame(
            con, "_incoming",
            """INSERT INTO futures_contracts
               SELECT CAST(symbol AS VARCHAR), CAST(trade_date AS DATE), CAST(expiry_date AS DATE),
                      CAST(open AS DOUBLE), CAST(high AS DOUBLE), CAST(low AS DOUBLE), CAST(close AS DOUBLE),
                      CAST(volume AS DOUBLE), CAST(oi AS DOUBLE), CAST(oi_change AS DOUBLE),
                      CAST(lot_size AS DOUBLE), CAST(schema_variant AS VARCHAR), CAST(source_file AS VARCHAR)
               FROM {view}""",
            futures_contracts, CONTRACT_COLUMNS,
        )
        _insert_frame(
            con, "_incoming",
            """INSERT INTO futures_bars
               SELECT CAST(symbol AS VARCHAR), CAST(slug AS VARCHAR), CAST(trade_date AS DATE),
                      CAST(open AS DOUBLE), CAST(high AS DOUBLE), CAST(low AS DOUBLE), CAST(close AS DOUBLE),
                      CAST(close_unadjusted AS DOUBLE), CAST(volume AS DOUBLE), CAST(oi AS DOUBLE),
                      CAST(lot_size AS DOUBLE), CAST(contract_expiry AS DATE), CAST(roll AS BOOLEAN),
                      CAST(adj_factor AS DOUBLE)
               FROM {view}""",
            futures_bars, BAR_COLUMNS,
        )
        snapshots = _as_frame(futures_snapshots, SNAPSHOT_COLUMNS).copy()
        # Nullable integer for BIGINT bars_since_cross (None allowed).
        snapshots["bars_since_cross"] = pd.array(
            [None if (v is None or (isinstance(v, float) and np.isnan(v))) else int(v) for v in snapshots["bars_since_cross"]],
            dtype="Int64",
        )
        snapshots["bars_count"] = pd.array(
            [None if (v is None or (isinstance(v, float) and np.isnan(v))) else int(v) for v in snapshots["bars_count"]],
            dtype="Int64",
        )
        _insert_frame(
            con, "_incoming",
            """INSERT INTO futures_snapshots
               SELECT CAST(timeframe AS VARCHAR), CAST(symbol AS VARCHAR), CAST(slug AS VARCHAR),
                      CAST(universe AS VARCHAR), CAST(sector AS VARCHAR), CAST(theme AS VARCHAR),
                      CAST(date AS DATE), CAST(close AS DOUBLE), CAST(change_1d_pct AS DOUBLE),
                      CAST(change_5d_pct AS DOUBLE), CAST(volume AS DOUBLE), CAST(volume_change_pct AS DOUBLE),
                      CAST(rsi AS DOUBLE), CAST(rsi_ma AS DOUBLE), CAST(rsi_gap AS DOUBLE),
                      CAST(rsi_change AS DOUBLE), CAST(cross_up AS BOOLEAN), CAST(cross_dn AS BOOLEAN),
                      CAST(signal AS VARCHAR), CAST(signal_key AS VARCHAR), CAST(trend AS VARCHAR),
                      CAST(trend_key AS VARCHAR), CAST(last_cross AS VARCHAR),
                      CAST(bars_since_cross AS BIGINT), CAST(oi AS DOUBLE), CAST(oi_change_pct AS DOUBLE),
                      CAST(oi_roll AS BOOLEAN), CAST(high_52w AS DOUBLE), CAST(low_52w AS DOUBLE),
                      CAST(pos_52w AS DOUBLE), CAST(nifty_regime AS VARCHAR), CAST(nifty_close AS DOUBLE),
                      CAST(nifty_sma200 AS DOUBLE), CAST(bars_count AS BIGINT), CAST(live_used AS BOOLEAN)
               FROM {view}""",
            snapshots, SNAPSHOT_COLUMNS,
        )
        _insert_frame(
            con, "_incoming",
            """INSERT INTO universe
               SELECT CAST(symbol AS VARCHAR), CAST(slug AS VARCHAR), CAST(sector AS VARCHAR),
                      CAST(theme AS VARCHAR), CAST(industry AS VARCHAR), CAST(latest_expiry AS DATE),
                      CAST(lot_size AS DOUBLE), CAST(is_active AS BOOLEAN)
               FROM {view}""",
            universe, UNIVERSE_COLUMNS,
        )
        _insert_frame(
            con, "_incoming",
            """INSERT INTO cash_bars
               SELECT CAST(symbol AS VARCHAR), CAST(trade_date AS DATE), CAST(open AS DOUBLE),
                      CAST(high AS DOUBLE), CAST(low AS DOUBLE), CAST(close AS DOUBLE), CAST(volume AS DOUBLE)
               FROM {view}""",
            cash_bars, CASH_BAR_COLUMNS,
        )
        _insert_frame(
            con, "_incoming",
            """INSERT INTO nifty_daily
               SELECT CAST(trade_date AS DATE), CAST(open AS DOUBLE), CAST(high AS DOUBLE),
                      CAST(low AS DOUBLE), CAST(close AS DOUBLE), CAST(volume AS DOUBLE)
               FROM {view}""",
            nifty_daily, NIFTY_COLUMNS,
        )
        meta_rows = [
            (str(key), value if isinstance(value, str) else json.dumps(value, default=str))
            for key, value in (meta or {}).items()
        ]
        if meta_rows:
            con.executemany("INSERT INTO meta VALUES (?, ?)", meta_rows)
        con.execute("CHECKPOINT")
    finally:
        con.close()
    try:
        os.replace(tmp, target)
    except OSError as exc:
        raise StoreError(f"Could not atomically replace {target}: {exc}") from exc
    for leftover in (Path(str(tmp) + ".wal"),):
        try:
            leftover.unlink()
        except FileNotFoundError:
            pass
    return report


def _read(db_path: Path | str, sql: str, params: list[Any] | None = None) -> pd.DataFrame:
    if is_postgres_store(db_path):
        import psycopg

        from backend.db.engine import get_psycopg_dsn

        try:
            with psycopg.connect(get_psycopg_dsn()) as con:
                with con.cursor() as cur:
                    cur.execute("SET TRANSACTION READ ONLY")
                    cur.execute(sql.replace("?", "%s"), tuple(params or []))
                    rows = cur.fetchall()
                    columns = [d.name for d in cur.description] if cur.description else []
                con.rollback()
            return pd.DataFrame(rows, columns=columns) if rows else pd.DataFrame(columns=columns)
        except Exception as exc:  # noqa: BLE001
            raise StoreError(f"PostgreSQL read failed: {exc}") from exc
    path = Path(db_path)
    if not path.exists():
        raise StoreError(f"RSI Cross store not found: {path}")
    con = duckdb.connect(str(path), read_only=True)
    try:
        return con.execute(sql, params or []).fetchdf()
    except Exception as exc:  # noqa: BLE001
        raise StoreError(f"DuckDB read failed: {exc}") from exc
    finally:
        con.close()


def read_build_stamp(db_path: Path | str) -> str | None:
    """Cheap state version probe used by the API service cache."""
    if not is_postgres_store(db_path):
        return None
    frame = _read(db_path, "SELECT value FROM meta WHERE key = ?", ["built_at"])
    return str(frame.iloc[0]["value"]) if not frame.empty else None


def read_meta(db_path: Path | str) -> dict[str, str]:
    frame = _read(db_path, "SELECT key, value FROM meta")
    return {str(row.key): str(row.value) for row in frame.itertuples(index=False)}


def read_universe(db_path: Path | str) -> pd.DataFrame:
    return _read(db_path, "SELECT * FROM universe ORDER BY symbol")


def read_futures_contracts(db_path: Path | str) -> pd.DataFrame:
    return _read(
        db_path,
        "SELECT * FROM futures_contracts ORDER BY symbol, trade_date, expiry_date",
    )


def read_futures_bars(db_path: Path | str, symbol: str | None = None) -> pd.DataFrame:
    if symbol:
        return _read(
            db_path,
            "SELECT * FROM futures_bars WHERE symbol = ? ORDER BY trade_date",
            [str(symbol).upper()],
        )
    return _read(db_path, "SELECT * FROM futures_bars ORDER BY symbol, trade_date")


def read_snapshots(db_path: Path | str, timeframe: str | None = None) -> pd.DataFrame:
    if timeframe:
        return _read(
            db_path,
            "SELECT * FROM futures_snapshots WHERE timeframe = ? ORDER BY symbol",
            [timeframe],
        )
    return _read(db_path, "SELECT * FROM futures_snapshots ORDER BY timeframe, symbol")


def read_cash_bars(db_path: Path | str) -> pd.DataFrame:
    return _read(db_path, "SELECT * FROM cash_bars ORDER BY symbol, trade_date")


def read_nifty_daily(db_path: Path | str) -> pd.DataFrame:
    return _read(db_path, "SELECT * FROM nifty_daily ORDER BY trade_date")
