"""Nifty 50 daily history fetch + SMA(200) regime for RSI Cross.

Sources (tried in order, matching the platform's existing provider stack):
  1. injected ``fetcher`` (tests)
  2. NSE official historical index API via ``nselib.indices.index_data``
  3. ``yfinance`` ``^NSEI`` fallback
  4. existing local cache ``data/rsi_cross/cache/nifty50_daily.parquet``

The cache is written atomically and is the only file written here.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from .indicators import parse_date, to_float

LOG = logging.getLogger("engines.rsi_cross.nifty")

NIFTY_COLUMNS = ["date", "open", "high", "low", "close", "volume"]


class NiftyFetchError(RuntimeError):
    """Raised when Nifty 50 history cannot be fetched from a provider."""


def _date_series(values: pd.Series) -> pd.Series:
    text = values.astype("string").str.strip()
    parsed = pd.to_datetime(text, errors="coerce", format="%d-%b-%Y")
    missing = parsed.isna()
    if missing.any():
        parsed.loc[missing] = pd.to_datetime(text.loc[missing], errors="coerce", format="mixed")
    missing = parsed.isna()
    if missing.any():
        parsed.loc[missing] = pd.to_datetime(text.loc[missing], errors="coerce", dayfirst=True)
    return parsed.dt.normalize()


def normalize_nifty_frame(frame: pd.DataFrame | None) -> pd.DataFrame:
    """Normalize Nifty history to date/open/high/low/close/volume, sorted and de-duplicated."""
    if frame is None or len(frame) == 0:
        return pd.DataFrame(columns=NIFTY_COLUMNS)
    df = frame.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "date" in df.columns:
        df["date"] = _date_series(df["date"])
    elif isinstance(df.index, pd.DatetimeIndex):
        df = df.reset_index()
        df.columns = [str(c).strip().lower() for c in df.columns]
        df["date"] = pd.to_datetime(df.iloc[:, 0], errors="coerce").dt.normalize()
    else:
        raise NiftyFetchError("Nifty history has no date column")
    # yfinance may provide a MultiIndex (field, ticker) after flattening.
    for column in ("open", "high", "low", "close", "volume"):
        if column not in df.columns:
            df[column] = None
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df = df.dropna(subset=["date", "close"])
    df = df[df["close"] > 0].copy()
    df["open"] = df["open"].fillna(df["close"])
    df["high"] = df["high"].fillna(df[["open", "close"]].max(axis=1))
    df["low"] = df["low"].fillna(df[["open", "close"]].min(axis=1))
    df["volume"] = df["volume"].fillna(0.0)
    df = df.drop_duplicates(subset="date", keep="last").sort_values("date")
    return df[NIFTY_COLUMNS].reset_index(drop=True)


def load_nifty_history(path: Path | str | None) -> pd.DataFrame:
    if not path:
        return pd.DataFrame(columns=NIFTY_COLUMNS)
    file_path = Path(path)
    if not file_path.exists():
        return pd.DataFrame(columns=NIFTY_COLUMNS)
    try:
        if file_path.suffix.lower() == ".parquet":
            frame = pd.read_parquet(file_path)
        else:
            frame = pd.read_csv(file_path)
        return normalize_nifty_frame(frame)
    except Exception as exc:  # noqa: BLE001 - corrupt cache behaves like missing cache
        LOG.warning("Could not read Nifty history cache %s: %s", file_path, exc)
        return pd.DataFrame(columns=NIFTY_COLUMNS)


def load_nifty_regime(path: Path | str | None) -> dict[str, Any]:
    """Return latest Nifty close and SMA(200) regime from a CSV/parquet history file."""
    frame = load_nifty_history(path)
    if frame.empty:
        return {"date": None, "close": None, "sma200": None, "regime": "Unavailable"}
    latest = frame.iloc[-1]
    closes = [float(v) for v in frame["close"].tail(200).tolist()]
    sma200 = sum(closes) / len(closes) if len(closes) == 200 else None
    latest_close = float(latest["close"])
    if sma200 is None:
        regime = "Unavailable"
    elif latest_close >= sma200:
        regime = "Above SMA200"
    else:
        regime = "Below SMA200"
    return {
        "date": pd.Timestamp(latest["date"]).date().isoformat(),
        "close": round(latest_close, 2),
        "sma200": round(sma200, 2) if sma200 is not None else None,
        "regime": regime,
    }


def parse_nse_index_chunks(chunks: list[dict], start: str | None = None, end: str | None = None) -> pd.DataFrame:
    """Normalize NSE historical index API chunks (EOD_TIMESTAMP / EOD_*_INDEX_VAL)."""
    rows = [r for chunk in chunks for r in (chunk.get("data") or [])]
    if not rows:
        return pd.DataFrame(columns=NIFTY_COLUMNS)
    df = pd.DataFrame(rows)
    if "EOD_TIMESTAMP" in df.columns:
        df["date"] = _date_series(df["EOD_TIMESTAMP"])
    elif "date" in df.columns:
        df["date"] = _date_series(df["date"])
    else:
        return pd.DataFrame(columns=NIFTY_COLUMNS)
    mapping = {
        "EOD_OPEN_INDEX_VAL": "open",
        "EOD_HIGH_INDEX_VAL": "high",
        "EOD_LOW_INDEX_VAL": "low",
        "EOD_CLOSE_INDEX_VAL": "close",
        "HIT_TRADED_QTY": "volume",
    }
    for src, dst in mapping.items():
        if src in df.columns:
            df[dst] = pd.to_numeric(df[src], errors="coerce")
    out = normalize_nifty_frame(df)
    if start:
        out = out[out["date"] >= pd.Timestamp(start)]
    if end:
        out = out[out["date"] <= pd.Timestamp(end)]
    return out.reset_index(drop=True)


def _disable_brotli() -> None:
    """Stop requests advertising Brotli, matching the platform's nselib fetchers.

    Some urllib3/brotli combinations fail to decode NSE's ``content-encoding: br``
    responses; asking for gzip/deflate avoids the broken decoder.
    """
    try:
        import requests.sessions as sessions
        import requests.utils as utils
    except Exception:  # noqa: BLE001
        return
    if getattr(utils.default_headers, "_rsi_cross_no_brotli", False):
        return
    original = utils.default_headers

    def patched():
        headers = original()
        headers["Accept-Encoding"] = "gzip, deflate"
        return headers

    patched._rsi_cross_no_brotli = True  # type: ignore[attr-defined]
    utils.default_headers = patched
    sessions.default_headers = patched


def fetch_nselib_nifty(start_date: str, end_date: str) -> pd.DataFrame:
    """Fetch Nifty 50 daily history from NSE's historical index endpoint via nselib."""
    try:
        from nselib.indices import index_data
    except Exception as exc:  # noqa: BLE001
        raise NiftyFetchError(f"nselib unavailable: {exc}") from exc
    _disable_brotli()
    s, e = pd.Timestamp(start_date), pd.Timestamp(end_date)
    chunks: list[dict] = []
    for year in range(s.year, e.year + 1):
        a = max(s, pd.Timestamp(year=year, month=1, day=1))
        b = min(e, pd.Timestamp(year=year, month=12, day=31))
        url = (
            "https://www.nseindia.com/api/historicalOR/indicesHistory"
            f"?indexType=NIFTY%2050&from={a:%d-%m-%Y}&to={b:%d-%m-%Y}&csv=true"
        )
        try:
            resp = index_data.nse_urlfetch(
                url, origin_url="https://www.nseindia.com/reports-indices-historical-index-data"
            )
            if resp.status_code != 200:
                raise NiftyFetchError(f"NSE index API HTTP {resp.status_code} for {a.date()}..{b.date()}")
            payload = resp.json()
            if not isinstance(payload, dict) or "data" not in payload:
                raise NiftyFetchError(f"NSE index API error for {a.date()}..{b.date()}")
            chunks.append({"from": a.strftime("%Y-%m-%d"), "to": b.strftime("%Y-%m-%d"), "data": payload["data"]})
        except NiftyFetchError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise NiftyFetchError(f"NSE index fetch failed for {a.date()}..{b.date()}: {exc}") from exc
    return parse_nse_index_chunks(chunks, start=start_date, end=end_date)


def fetch_yfinance_nifty(start_date: str, end_date: str) -> pd.DataFrame:
    """Fetch ^NSEI daily history via yfinance (fallback provider)."""
    try:
        import yfinance as yf
    except Exception as exc:  # noqa: BLE001
        raise NiftyFetchError(f"yfinance unavailable: {exc}") from exc
    try:
        raw = yf.download(
            "^NSEI",
            start=start_date,
            end=(date.fromisoformat(end_date) + timedelta(days=1)).isoformat(),
            progress=False,
            auto_adjust=False,
            threads=False,
        )
    except Exception as exc:  # noqa: BLE001
        raise NiftyFetchError(f"yfinance ^NSEI fetch failed: {exc}") from exc
    if raw is None or len(raw) == 0:
        raise NiftyFetchError("yfinance returned no ^NSEI rows")
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = [str(c[0]) for c in raw.columns]
    raw = raw.reset_index()
    return normalize_nifty_frame(raw)


def write_nifty_cache(cache_path: Path | str, frame: pd.DataFrame) -> Path:
    path = Path(cache_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp" + path.suffix)
    out = normalize_nifty_frame(frame)
    if path.suffix.lower() == ".parquet":
        out.to_parquet(tmp, index=False)
    else:
        out.to_csv(tmp, index=False)
    tmp.replace(path)
    return path


def refresh_nifty_cache(
    cache_path: Path | str,
    *,
    years: int = 5,
    end_date: str | None = None,
    fetcher: Callable[[str, str], pd.DataFrame] | None = None,
    allow_network: bool = True,
) -> tuple[pd.DataFrame, str, list[str]]:
    """Fetch Nifty 50 history into the cache; on failure reuse existing cache.

    Returns ``(frame, source, warnings)`` where source is one of
    ``provider``, ``nselib``, ``yfinance``, ``cache`` or ``unavailable``.
    """
    path = Path(cache_path)
    warnings: list[str] = []
    end = date.fromisoformat(end_date) if end_date else date.today()
    start = end - timedelta(days=int(years * 365.25) + 30)
    errors: list[str] = []

    fetchers: list[tuple[str, Callable[[str, str], pd.DataFrame]]] = []
    if fetcher is not None:
        fetchers.append(("provider", fetcher))
    elif allow_network:
        fetchers.extend([("nselib", fetch_nselib_nifty), ("yfinance", fetch_yfinance_nifty)])

    for source_name, fn in fetchers:
        try:
            frame = normalize_nifty_frame(fn(start.isoformat(), end.isoformat()))
            if frame.empty:
                raise NiftyFetchError("provider returned no rows")
            write_nifty_cache(path, frame)
            return frame, source_name, warnings
        except Exception as exc:  # noqa: BLE001
            message = str(exc) or type(exc).__name__
            errors.append(f"{source_name}: {message}")
            LOG.warning("Nifty fetch via %s failed: %s", source_name, message)

    cached = load_nifty_history(path)
    if not cached.empty:
        for message in errors:
            warnings.append(f"Nifty fetch failed ({message}); using cached Nifty history.")
        return cached, "cache", warnings
    for message in errors:
        warnings.append(f"Nifty fetch failed ({message}); no cached Nifty history.")
    if not errors:
        warnings.append("Nifty fetch skipped and no cached Nifty history available.")
    return pd.DataFrame(columns=NIFTY_COLUMNS), "unavailable", warnings
