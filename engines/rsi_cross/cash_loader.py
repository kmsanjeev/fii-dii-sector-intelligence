"""Platform cash-history and classification loaders for RSI Cross.

Reads the platform's adjusted stock-history cache
(``data/NSE/nsecache/stock_history/<SYMBOL>.parquet``) and the reference
company classification file.  Raw platform files are opened read-only.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from .indicators import Bar, MarketDataError, parse_date, to_float


def _normalize_columns(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    frame.columns = [str(col).strip().lower() for col in frame.columns]
    return frame


def stock_history_path(stock_history_dir: Path | str, symbol: str) -> Path | None:
    """Resolve a symbol's stock-history parquet/csv path, tolerating ``&`` aliases."""
    base = Path(stock_history_dir)
    symbol_upper = str(symbol or "").strip().upper()
    if not symbol_upper:
        return None
    candidates = [
        base / f"{symbol_upper}.parquet",
        base / f"{symbol_upper}.csv",
        base / f"{symbol_upper.replace('&', '_')}.parquet",
        base / f"{symbol_upper.replace('&', '_')}.csv",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def load_bars_file(path: Path | str, limit: int | None = None) -> list[Bar]:
    """Load daily OHLCV bars from a platform stock-history parquet/csv file."""
    file_path = Path(path)
    if not file_path.exists():
        return []
    try:
        if file_path.suffix.lower() == ".parquet":
            frame = pd.read_parquet(file_path)
        else:
            frame = pd.read_csv(file_path)
    except Exception as exc:  # noqa: BLE001 - surface as data error to caller
        raise MarketDataError(f"{file_path.name}: {type(exc).__name__}: {exc}") from exc
    if frame.empty:
        return []
    frame = _normalize_columns(frame)
    if "date" not in frame.columns or "close" not in frame.columns:
        raise MarketDataError(f"{file_path.name}: missing date/close columns")
    for column in ("open", "high", "low", "volume"):
        if column not in frame.columns:
            frame[column] = None
    by_date: dict = {}
    for row in frame[["date", "open", "high", "low", "close", "volume"]].itertuples(index=False, name=None):
        day = parse_date(row[0])
        close = to_float(row[4])
        if day is None or close is None or close <= 0:
            continue
        open_ = to_float(row[1])
        high = to_float(row[2])
        low = to_float(row[3])
        volume = to_float(row[5]) or 0.0
        open_ = open_ if open_ and open_ > 0 else close
        high = high if high and high > 0 else max(open_, close)
        low = low if low and low > 0 else min(open_, close)
        if high < low:
            high, low = low, high
        by_date[day] = Bar(day, float(open_), float(high), float(low), float(close), float(max(volume, 0.0)))
    bars = [by_date[d] for d in sorted(by_date)]
    if limit is not None and limit > 0:
        bars = bars[-int(limit):]
    return bars


def load_cash_bars(
    stock_history_dir: Path | str,
    symbol: str,
    *,
    limit: int | None = 500,
) -> tuple[list[Bar], str | None]:
    """Return (bars, warning) for one symbol from the platform stock-history cache."""
    path = stock_history_path(stock_history_dir, symbol)
    if path is None:
        return [], f"{symbol}: stock_history file not found"
    try:
        bars = load_bars_file(path, limit=limit)
    except MarketDataError as exc:
        return [], str(exc)
    if not bars:
        return [], f"{symbol}: no valid stock_history bars"
    return bars, None


def load_classification(path: Path | str | None) -> dict[str, dict[str, str]]:
    """Load platform company classification (sector/theme/industry) keyed by symbol."""
    if not path:
        return {}
    file_path = Path(path)
    if not file_path.exists():
        return {}
    try:
        frame = pd.read_csv(file_path, dtype=str)
    except Exception:  # noqa: BLE001 - optional enrichment must never fail a build
        return {}
    if frame.empty:
        return {}
    frame.columns = [str(c).strip().upper() for c in frame.columns]
    symbol_col = "SYMBOL" if "SYMBOL" in frame.columns else frame.columns[0]
    mapping: dict[str, dict[str, str]] = {}
    for row in frame.to_dict("records"):
        symbol = str(row.get(symbol_col) or "").strip().upper()
        if not symbol:
            continue
        mapping[symbol] = {
            "sector": str(row.get("SECTOR") or "").strip(),
            "theme": str(row.get("THEME") or "").strip(),
            "industry": str(row.get("INDUSTRY_NSE") or row.get("INDUSTRY") or "").strip(),
        }
    return mapping


def cash_history_latest_date(stock_history_dir: Path | str, limit_files: int = 30) -> str | None:
    """Return the newest trade date seen in a sample of stock_history files (info helpers)."""
    base = Path(stock_history_dir)
    if not base.exists():
        return None
    latest = None
    for path in sorted(base.glob("*.parquet"), key=lambda p: p.stat().st_mtime, reverse=True)[: max(1, int(limit_files))]:
        try:
            frame = pd.read_parquet(path, columns=["date"])
        except Exception:  # noqa: BLE001
            continue
        if frame.empty:
            continue
        value = str(frame["date"].iloc[-1])[:10]
        if latest is None or value > latest:
            latest = value
    return latest


def symbol_metadata(classification: dict[str, dict[str, str]], symbol: str) -> dict[str, Any]:
    meta = classification.get(str(symbol or "").upper(), {})
    return {
        "sector": meta.get("sector") or "UNKNOWN",
        "theme": meta.get("theme") or "",
        "industry": meta.get("industry") or "",
    }
