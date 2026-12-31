"""Local parquet store for intraday futures/cash-proxy bars.

Layout::

    data/intraday/futures/<SYMBOL>/<interval>.parquet

Canonical schema (one row per bar)::

    timestamp (IST wall-clock naive), symbol, date (YYYY-MM-DD), interval,
    open, high, low, close, volume, oi, rel_volume, source, ingested_at

The ORB+VWAP backtester consumes ``timestamp, symbol, open, high, low, close,
volume, rel_volume``.  ``rel_volume`` may be supplied by the data provider;
when absent ``derive_rel_volume`` estimates it from prior sessions at the same
time-of-day (or falls back to 1.0 when no history exists).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from engines.common import config as cfg

IST = timezone(timedelta(hours=5, minutes=30))
INTRADAY_FUTURES_DIR = cfg.DATA_DIR / "intraday" / "futures"
INTRADAY_REAL_FUTURES_DIR = cfg.DATA_DIR / "intraday" / "futures_real"
INTERVAL_ALIASES = {"1m": "1m", "5m": "5m", "5M": "5m", "15m": "15m", "15M": "15m", "1h": "1h", "1H": "1h"}
BAR_COLUMNS = [
    "timestamp", "symbol", "date", "interval", "open", "high", "low",
    "close", "volume", "oi", "rel_volume", "source", "ingested_at",
]
_SYMBOL_RE = re.compile(r"^[A-Z0-9&_.-]{1,32}$")
_COVERAGE_CACHE: dict[str, Any] = {"key": None, "rows": []}
import threading as _threading
_COVERAGE_LOCK = _threading.Lock()


def normalize_interval(value: str | None) -> str:
    text = str(value or "5m").strip()
    if text not in INTERVAL_ALIASES:
        raise ValueError(f"unsupported intraday interval: {value!r} (use 1m, 5m, 15m or 1h)")
    return INTERVAL_ALIASES[text]


def _clean_symbol(symbol: str) -> str:
    clean = str(symbol or "").strip().upper().replace("/", "_").replace(" ", "_")
    if not _SYMBOL_RE.match(clean):
        raise ValueError(f"invalid symbol for intraday store: {symbol!r}")
    return clean


def _store_root(root: Path | str | None = None) -> Path:
    return Path(root) if root is not None else Path(INTRADAY_FUTURES_DIR)


def bar_store_path(symbol: str, interval: str = "5m", *, root: Path | str | None = None) -> Path:
    clean = _clean_symbol(symbol)
    tf = normalize_interval(interval)
    return _store_root(root) / clean / f"{tf}.parquet"


def empty_bars_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=BAR_COLUMNS)


def _to_ist_naive(series: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(series, errors="coerce")
    if getattr(parsed.dt, "tz", None) is not None:
        parsed = parsed.dt.tz_convert(IST).dt.tz_localize(None)
    return parsed


def normalize_intraday_bars(
    frame: pd.DataFrame,
    symbol: str,
    interval: str = "5m",
    *,
    source: str = "manual",
) -> tuple[pd.DataFrame, list[str]]:
    """Normalize raw bars to the canonical store schema; returns (df, warnings)."""
    tf = normalize_interval(interval)
    clean_symbol = _clean_symbol(symbol)
    if frame is None or frame.empty:
        raise ValueError("No intraday bars supplied.")
    df = frame.copy()
    required = {"timestamp", "open", "high", "low", "close", "volume"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing intraday bar columns: {sorted(missing)}")
    warnings: list[str] = []
    ts = _to_ist_naive(df["timestamp"])
    df["timestamp"] = ts
    before = len(df)
    df = df.dropna(subset=["timestamp"]).copy()
    if len(df) < before:
        warnings.append(f"Dropped {before - len(df)} row(s) with invalid timestamps.")
    for col in ("open", "high", "low", "close", "volume", "oi", "rel_volume"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = float("nan")
    before = len(df)
    df = df.dropna(subset=["open", "high", "low", "close"]).copy()
    if len(df) < before:
        warnings.append(f"Dropped {before - len(df)} row(s) with invalid OHLC.")
    df = df[(df["open"] > 0) & (df["high"] > 0) & (df["low"] > 0) & (df["close"] > 0)].copy()
    bad_range = df["high"] < df["low"]
    if bad_range.any():
        warnings.append(f"Dropped {int(bad_range.sum())} row(s) with high < low.")
        df = df[~bad_range].copy()
    if df.empty:
        raise ValueError("No valid intraday bars remain after validation.")
    df["symbol"] = clean_symbol
    df["date"] = df["timestamp"].dt.strftime("%Y-%m-%d")
    df["interval"] = tf
    df["volume"] = df["volume"].fillna(0.0).clip(lower=0.0)
    df["source"] = str(source or "manual")
    df["ingested_at"] = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")
    # Keep supplied rel_volume when valid, otherwise leave NaN for derivation.
    df.loc[df["rel_volume"].isna() | (df["rel_volume"] <= 0), "rel_volume"] = float("nan")
    df = df.drop_duplicates(subset=["symbol", "timestamp"], keep="last")
    df = df.sort_values("timestamp").reset_index(drop=True)
    for col in BAR_COLUMNS:
        if col not in df.columns:
            df[col] = None
    return df[BAR_COLUMNS], warnings


def save_intraday_bars(
    symbol: str,
    frame: pd.DataFrame,
    interval: str = "5m",
    *,
    source: str = "manual",
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Upsert normalized bars into the per-symbol parquet file."""
    tf = normalize_interval(interval)
    clean_symbol = _clean_symbol(symbol)
    normalized, warnings = normalize_intraday_bars(frame, clean_symbol, tf, source=source)
    path = bar_store_path(clean_symbol, tf, root=root)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = empty_bars_frame()
    if path.exists():
        try:
            existing = pd.read_parquet(path)
            if "timestamp" in existing.columns:
                existing["timestamp"] = _to_ist_naive(existing["timestamp"])
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Existing store file unreadable; replacing ({type(exc).__name__}).")
            existing = empty_bars_frame()
    combined = pd.concat([existing, normalized], ignore_index=True) if not existing.empty else normalized
    combined["timestamp"] = _to_ist_naive(combined["timestamp"])
    combined = combined.drop_duplicates(subset=["symbol", "timestamp"], keep="last")
    combined = combined.sort_values("timestamp").reset_index(drop=True)
    tmp = path.with_suffix(".tmp.parquet")
    combined.to_parquet(tmp, index=False)
    tmp.replace(path)
    return {
        "symbol": clean_symbol,
        "interval": tf,
        "path": str(path),
        "rows_saved": int(len(normalized)),
        "rows_total": int(len(combined)),
        "start": str(combined["timestamp"].min()) if len(combined) else None,
        "end": str(combined["timestamp"].max()) if len(combined) else None,
        "dates": sorted({str(d) for d in combined.get("date", pd.Series(dtype=str)).dropna().unique()}),
        "warnings": warnings,
    }


def load_intraday_bars(
    symbols: Sequence[str] | None = None,
    interval: str = "5m",
    *,
    start: str | None = None,
    end: str | None = None,
    root: Path | str | None = None,
) -> pd.DataFrame:
    """Load stored bars, optionally filtered by symbols and date range."""
    tf = normalize_interval(interval)
    root = _store_root(root)
    if not root.exists():
        return empty_bars_frame()
    if symbols:
        wanted = [_clean_symbol(s) for s in symbols if str(s).strip()]
        paths = [bar_store_path(sym, tf, root=root) for sym in wanted]
        paths = [p for p in paths if p.exists()]
    else:
        paths = sorted(root.glob(f"*/{tf}.parquet"))
    frames: list[pd.DataFrame] = []
    if paths:
        # Single pyarrow multi-file read is dramatically faster than per-file pandas
        # reads on Windows (218 files: ~3s vs ~180s).
        try:
            combined = pd.read_parquet([str(p) for p in paths])
            if not combined.empty:
                combined["timestamp"] = _to_ist_naive(combined["timestamp"])
                frames = [combined]
        except Exception:  # noqa: BLE001 - fall back to per-file reads
            frames = []
    if not frames:
        for path in paths:
            try:
                df = pd.read_parquet(path)
                if df.empty:
                    continue
                df["timestamp"] = _to_ist_naive(df["timestamp"])
                frames.append(df)
            except Exception:  # noqa: BLE001 - skip corrupt file, coverage will show gap
                continue
    if not frames:
        return empty_bars_frame()
    bars = pd.concat(frames, ignore_index=True)
    if "date" not in bars.columns:
        bars["date"] = bars["timestamp"].dt.strftime("%Y-%m-%d")
    if start:
        bars = bars[bars["date"] >= str(start)[:10]]
    if end:
        bars = bars[bars["date"] <= str(end)[:10]]
    bars = bars.drop_duplicates(subset=["symbol", "timestamp"], keep="last")
    bars = bars.sort_values(["symbol", "timestamp"]).reset_index(drop=True)
    return bars


def derive_rel_volume(bars: pd.DataFrame) -> pd.DataFrame:
    """Fill missing ``rel_volume`` from prior sessions at the same time-of-day.

    Provided values are preserved.  When a symbol/time-of-day has no prior
    session, relative volume defaults to 1.0 (and therefore will not pass the
    ORB+VWAP min_rel_volume filter unless the threshold is lowered).
    """
    if bars is None or bars.empty:
        return bars
    df = bars.copy()
    df["timestamp"] = _to_ist_naive(df["timestamp"])
    df = df.sort_values(["symbol", "timestamp"]).reset_index(drop=True)
    if "rel_volume" not in df.columns:
        df["rel_volume"] = float("nan")
    else:
        df["rel_volume"] = pd.to_numeric(df["rel_volume"], errors="coerce")
    vol = pd.to_numeric(df["volume"], errors="coerce").fillna(0.0).clip(lower=0.0)
    # Sorted by timestamp, so prior rows in the same symbol/time-of-day group are
    # earlier sessions. Use integer group keys for a fast vectorized prior-mean.
    tod_minutes = df["timestamp"].dt.hour.astype("int64") * 60 + df["timestamp"].dt.minute.astype("int64")
    symbol_code = pd.factorize(df["symbol"], sort=False)[0].astype("int64")
    group_key = symbol_code * 100_000 + tod_minutes
    vol_series = pd.Series(vol.to_numpy(), index=df.index)
    grouped = vol_series.groupby(group_key, sort=False)
    prior_count = grouped.cumcount()
    prior_sum = grouped.cumsum() - vol_series
    prior_mean = prior_sum / prior_count.where(prior_count > 0)
    derived = (vol_series / prior_mean).where(prior_mean > 0, 1.0)
    derived = derived.replace([float("inf"), float("-inf")], 1.0).fillna(1.0)
    missing = df["rel_volume"].isna() | (df["rel_volume"] <= 0)
    df.loc[missing, "rel_volume"] = derived.loc[missing]
    df["rel_volume"] = pd.to_numeric(df["rel_volume"], errors="coerce").fillna(1.0).round(3)
    return df


def _coverage_row(df: pd.DataFrame, tf: str, fallback_symbol: str) -> dict[str, Any]:
    ts = _to_ist_naive(df["timestamp"])
    dates = sorted({str(d) for d in ts.dt.strftime("%Y-%m-%d").dropna().unique()})
    sources = sorted({str(s) for s in df.get("source", pd.Series(dtype=str)).dropna().unique()})
    return {
        "symbol": str(df["symbol"].iloc[0]).upper() if "symbol" in df.columns else fallback_symbol.upper(),
        "interval": tf,
        "rows": int(len(df)),
        "sessions": len(dates),
        "start": dates[0] if dates else None,
        "end": dates[-1] if dates else None,
        "start_time": str(ts.min()) if len(ts) else None,
        "end_time": str(ts.max()) if len(ts) else None,
        "sources": sources,
        "last_ingested_at": str(df["ingested_at"].max()) if "ingested_at" in df.columns and df["ingested_at"].notna().any() else None,
    }


def list_intraday_coverage(
    interval: str | None = None, *, root: Path | str | None = None
) -> list[dict[str, Any]]:
    """Return per-symbol/interval coverage rows from the local bar store."""
    root = _store_root(root)
    if not root.exists():
        return []
    intervals = [normalize_interval(interval)] if interval else sorted(set(INTERVAL_ALIASES.values()))
    all_paths = sorted(p for tf in intervals for p in root.glob(f"*/{tf}.parquet"))
    cache_key = (str(root),) + tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in all_paths)
    with _COVERAGE_LOCK:
        if _COVERAGE_CACHE.get("key") == cache_key and _COVERAGE_CACHE.get("rows") is not None:
            return list(_COVERAGE_CACHE["rows"])
    rows: list[dict[str, Any]] = []
    for tf in intervals:
        paths = sorted(root.glob(f"*/{tf}.parquet"))
        if not paths:
            continue
        # Fast path: one multi-file pyarrow read grouped by symbol.
        try:
            combined = pd.read_parquet(
                [str(p) for p in paths],
                columns=["timestamp", "symbol", "source", "ingested_at"],
            )
            if not combined.empty:
                if "symbol" not in combined.columns:
                    combined["symbol"] = "UNKNOWN"
                for symbol, df in combined.groupby("symbol", sort=True):
                    if df.empty:
                        continue
                    rows.append(_coverage_row(df, tf, str(symbol)))
                continue
        except Exception:  # noqa: BLE001 - fall back to per-file reads
            pass
        for path in paths:
            try:
                df = pd.read_parquet(path)
            except Exception:  # noqa: BLE001
                continue
            if df.empty:
                continue
            rows.append(_coverage_row(df, tf, path.parent.name))
    with _COVERAGE_LOCK:
        _COVERAGE_CACHE["key"] = cache_key
        _COVERAGE_CACHE["rows"] = rows
    return rows
