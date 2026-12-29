"""
Charts Router -- Phase 11
GET /api/charts/ohlcv    -- OHLCV bars for a symbol (timeframe-based candles)
GET /api/charts/signals  -- intelligence overlays for chart panel
GET /api/charts/symbols  -- symbol autocomplete list
GET /api/charts/movers   -- top gainers / losers (live)

Data strategy (hybrid):
  1m / 5M / 15M / 1H -- PRIMARY: connected broker MCP intraday candles
                        (Zerodha Kite > INDmoney > HDFC Sky read-only tools)
                        FALLBACK: yfinance when no broker is connected or the
                        broker MCP call fails
  1D / 1W / 1M / 3M -- PRIMARY: bhavcopy parquet cache (full history, 1995+)
                        TOP-UP:  nselib live bar for today if cache is stale
                        FALLBACK: nselib 5Y fetch if symbol not in cache

Timeframe = candle resolution, not date range. Max available history always returned.
"""

import sys
import threading
import time
import warnings
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger("charts")
router = APIRouter(prefix="/api/charts", tags=["charts"])

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BULL_RUN      = cfg.INTELLIGENCE_DIR / "bull_run_probability.csv"
ML_SCORES     = cfg.INTELLIGENCE_DIR / "ml_scores_combined.csv"
SECTOR_ROT    = cfg.INTELLIGENCE_DIR / "sector_rotation_intelligence.csv"
SHP_CSV       = cfg.NSE_DIR / "shareholding" / "quarterly_shp.csv"
EQUITY_MASTER = cfg.NSE_DIR / "equity_master" / "equity_master.csv"

VALID_TIMEFRAMES = {"1m", "5M", "15M", "1H", "1D", "1W", "1M", "3M"}

_INTRADAY    = {"1m", "5M", "15M", "1H"}
_YF_INTERVAL = {"1m": "1m", "5M": "5m", "15M": "15m", "1H": "1h"}
_YF_PERIOD   = {"1m": "7d", "5M": "7d", "15M": "60d", "1H": "730d"}

# ``1M`` (uppercase) has always meant 1 Month in persisted URLs.  1-minute is
# addressed as lowercase ``1m`` (alias ``1MIN``) so existing monthly links keep
# working unchanged.
_TIMEFRAME_ALIASES = {"1m": "1m", "1min": "1m", "1MIN": "1m", "1Min": "1m"}


def _normalize_timeframe(raw: str) -> str:
    text = str(raw or "").strip()
    if text in _TIMEFRAME_ALIASES:
        return _TIMEFRAME_ALIASES[text]
    return text.upper()


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _parse_nse_date(d: str) -> str:
    """'30-Jun-2026' -> '2026-06-30'"""
    try:
        return pd.to_datetime(d, format="%d-%b-%Y").strftime("%Y-%m-%d")
    except Exception:
        return d


def _normalize_daily_df(df: pd.DataFrame) -> pd.DataFrame:
    """Strip rupee cols, rename, numeric-parse, produce 'time' col (YYYY-MM-DD)."""
    df = df[[c for c in df.columns if "₹" not in c]]
    col_map = {
        "OpenPrice":           "open",
        "HighPrice":           "high",
        "LowPrice":            "low",
        "ClosePrice":          "close",
        "TotalTradedQuantity": "volume",
        "Date":                "date",
    }
    df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})
    for col in ["open", "high", "low", "close", "volume"]:
        if col in df.columns:
            df[col] = pd.to_numeric(
                df[col].astype(str).str.replace(",", ""), errors="coerce"
            )
    df["time"] = df["date"].apply(_parse_nse_date)
    df = df.dropna(subset=["time", "open", "high", "low", "close"])
    df = df.sort_values("time").drop_duplicates(subset=["time"], keep="last")
    return df


def _to_bars(df: pd.DataFrame) -> list[dict]:
    """Convert df with time/open/high/low/close/volume to records list."""
    cols = ["time", "open", "high", "low", "close", "volume"]
    return df[cols].to_dict(orient="records")


def _resample_bars(df: pd.DataFrame, timeframe: str) -> list[dict]:
    """Resample daily OHLCV to weekly / monthly / quarterly candles."""
    df2 = df.copy()
    df2["_dt"] = pd.to_datetime(df2["time"])
    df2 = df2.sort_values("_dt").set_index("_dt")

    # Group by period-END anchor (correct OHLCV aggregation boundaries).
    # After aggregation, convert the END label → START date for candle display.
    freq_map = {"1W": "W-FRI", "1M": "ME", "3M": "QE"}
    freq = freq_map[timeframe]

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        r = df2[["open", "high", "low", "close", "volume"]].resample(freq).agg(
            open=("open",   "first"),
            high=("high",   "max"),
            low=("low",    "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
        ).dropna(subset=["close"])

    r = r[r["open"].notna()].reset_index()

    # Convert period-END label → period-START date (first day of the candle)
    if timeframe == "1W":
        # W-FRI gives Friday; subtract 4 days → Monday (first trading day of week)
        r["time"] = (r["_dt"] - pd.Timedelta(days=4)).dt.strftime("%Y-%m-%d")
    elif timeframe == "1M":
        # ME gives last day of month → convert to 1st of that month
        r["time"] = r["_dt"].dt.to_period("M").dt.start_time.dt.strftime("%Y-%m-%d")
    elif timeframe == "3M":
        # QE gives last day of quarter → convert to 1st of that quarter
        r["time"] = r["_dt"].dt.to_period("Q").dt.start_time.dt.strftime("%Y-%m-%d")
    return _to_bars(r)


# ---------------------------------------------------------------------------
# Cache read (primary source for 1D+)
# ---------------------------------------------------------------------------

def _read_cache(symbol: str) -> pd.DataFrame | None:
    """
    Read per-symbol parquet from stock_history cache.
    Returns df with columns [time, open, high, low, close, volume] sorted asc.
    Returns None if symbol not in cache.
    """
    cache_path = cfg.STOCK_HISTORY_CACHE / f"{symbol.upper()}.parquet"
    if not cache_path.exists():
        return None

    try:
        df = pd.read_parquet(cache_path)
    except Exception as e:
        logger.warning(f"[cache] Failed to read {symbol}: {e}")
        return None

    # Keep only needed columns; 'date' is string 'YYYY-MM-DD' in the cache
    df = df[["date", "open", "high", "low", "close", "volume"]].copy()
    df = df.dropna(subset=["open", "close"])
    df = df.sort_values("date")
    df = df.drop_duplicates(subset=["date"], keep="last")
    df = df.rename(columns={"date": "time"})

    # Numeric safety
    for col in ["open", "high", "low", "close"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0).astype(int)
    df = df.dropna(subset=["open", "close"])

    return df


# ---------------------------------------------------------------------------
# nselib live top-up (fills today's bar when cache is stale by 1 day)
# ---------------------------------------------------------------------------

def _topup_live(symbol: str, df: pd.DataFrame) -> pd.DataFrame:
    """
    Append today's bar from nselib if the cache doesn't have it yet.
    Best-effort: returns df unchanged on any error.
    """
    today_str = date.today().strftime("%Y-%m-%d")
    if today_str in df["time"].values:
        return df  # cache already current

    # Skip weekends — NSE closed
    if date.today().weekday() >= 5:
        return df

    try:
        from nselib import capital_market
        fmt = "%d-%m-%Y"
        from_dt = (date.today() - timedelta(days=7)).strftime(fmt)
        to_dt   = date.today().strftime(fmt)
        live_df = capital_market.price_volume_data(
            symbol.upper(), from_date=from_dt, to_date=to_dt
        )
        if live_df is None or live_df.empty:
            return df

        live_df = _normalize_daily_df(live_df)
        live_df = live_df[["time", "open", "high", "low", "close", "volume"]]

        combined = pd.concat([df, live_df], ignore_index=True)
        combined = combined.drop_duplicates(subset=["time"], keep="last")
        combined = combined.sort_values("time").reset_index(drop=True)
        logger.info(f"[charts] Live top-up for {symbol}: +{len(live_df)} bars")
        return combined

    except Exception as e:
        logger.debug(f"[charts] Top-up skipped for {symbol}: {e}")
        return df


# ---------------------------------------------------------------------------
# nselib fallback (when symbol not in cache)
# ---------------------------------------------------------------------------

def _fetch_nselib(symbol: str, years: int = 5) -> pd.DataFrame:
    """Fetch N years of daily OHLCV from nselib. Used when cache is absent."""
    from nselib import capital_market

    today = date.today()
    fmt   = "%d-%m-%Y"
    kwargs: dict = {
        "from_date": (today - timedelta(days=years * 365 + 2)).strftime(fmt),
        "to_date":   today.strftime(fmt),
    }

    df = None
    for attempt in range(3):
        try:
            df = capital_market.price_volume_data(symbol.upper(), **kwargs)
            break
        except Exception as e:
            if attempt == 2:
                raise HTTPException(status_code=502, detail=f"NSE API error: {e}")
            time.sleep(2 ** attempt)

    if df is None or df.empty:
        raise HTTPException(status_code=404, detail=f"No data for {symbol}")

    df = _normalize_daily_df(df)
    return df[["time", "open", "high", "low", "close", "volume"]]


# ---------------------------------------------------------------------------
# Intraday: broker MCP primary, yfinance fallback
# ---------------------------------------------------------------------------

def _fetch_intraday_yfinance(symbol: str, timeframe: str) -> list[dict]:
    """Fallback intraday bars (1m / 5M / 15M / 1H) from yfinance.

    Used only when no broker MCP is connected or every connected broker MCP
    provider fails; keeps the chart available without broker credentials.
    """
    try:
        import yfinance as yf
    except ImportError:
        raise HTTPException(
            status_code=501,
            detail="yfinance not installed -- run: py -3.11 -m pip install yfinance",
        )

    iv  = _YF_INTERVAL[timeframe]
    prd = _YF_PERIOD[timeframe]
    ticker = symbol.upper() + ".NS"

    df = None
    for attempt in range(3):
        try:
            df = yf.download(
                ticker, period=prd, interval=iv,
                auto_adjust=True, progress=False,
            )
            break
        except Exception as e:
            if attempt == 2:
                raise HTTPException(status_code=502, detail=f"yfinance error: {e}")
            time.sleep(2 ** attempt)

    if df is None or df.empty:
        raise HTTPException(status_code=404, detail=f"No intraday data for {symbol}")

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df.reset_index()

    col_map: dict = {}
    for c in df.columns:
        cl = str(c).lower()
        if cl in ("datetime", "date", "index"): col_map[c] = "dt"
        elif cl == "open":   col_map[c] = "open"
        elif cl == "high":   col_map[c] = "high"
        elif cl == "low":    col_map[c] = "low"
        elif cl == "close":  col_map[c] = "close"
        elif cl == "volume": col_map[c] = "volume"
    df = df.rename(columns=col_map).dropna(subset=["close"])

    IST_OFFSET = 19800  # UTC+5:30 in seconds

    bars: list[dict] = []
    seen: set = set()
    for _, row in df.iterrows():
        ts = pd.Timestamp(row["dt"])
        # Ensure tz-aware in IST so .timestamp() always returns correct UTC epoch
        if ts.tzinfo is None:
            ts = ts.tz_localize("Asia/Kolkata")
        else:
            ts = ts.tz_convert("Asia/Kolkata")
        # Add IST offset so lightweight-charts (which renders unix as UTC) shows IST time
        unix = int(ts.timestamp()) + IST_OFFSET
        if unix in seen:
            continue
        seen.add(unix)
        bars.append({
            "time":   unix,
            "open":   round(float(row["open"]),  2),
            "high":   round(float(row["high"]),  2),
            "low":    round(float(row["low"]),   2),
            "close":  round(float(row["close"]), 2),
            "volume": int(row["volume"]) if pd.notna(row.get("volume")) else 0,
        })

    return sorted(bars, key=lambda x: x["time"])


def _resolve_intraday_bars(symbol: str, timeframe: str) -> tuple[list[dict], dict]:
    """Return intraday bars plus source metadata.

    Priority: connected broker MCP (Kite > INDmoney > HDFC Sky) -> yfinance.
    Broker errors never break the chart; they are logged sanitized and the
    response falls back to yfinance with a ``fallback_reason`` code.
    """
    fallback_code: str | None = None
    try:
        from engines.broker import mcp_intraday

        result = mcp_intraday.fetch_intraday_bars(symbol, timeframe)
        bars = result.get("bars") or []
        if bars:
            return bars, {
                "source": "broker_mcp",
                "provider": result.get("provider"),
                "provider_label": result.get("provider_label") or result.get("provider"),
            }
        fallback_code = "BROKER_MCP_EMPTY"
    except Exception as exc:  # noqa: BLE001 - fallback must always run
        fallback_code = getattr(exc, "code", None) or type(exc).__name__
        if fallback_code == "NO_BROKER_CONNECTED":
            logger.info(
                "[charts] Intraday %s %s: no broker MCP connected -> yfinance fallback",
                symbol, timeframe,
            )
        else:
            logger.warning(
                "[charts] Broker MCP intraday failed for %s %s (%s) -> yfinance fallback",
                symbol, timeframe, fallback_code,
            )

    bars = _fetch_intraday_yfinance(symbol, timeframe)
    return bars, {"source": "yfinance", "fallback_reason": fallback_code}


# Per-request source metadata for the bars-only ``_fetch_intraday`` hook (kept
# for backwards compatibility with callers/tests that monkeypatch it).
_INTRADAY_META = threading.local()


def _fetch_intraday(symbol: str, timeframe: str) -> list[dict]:
    """Backward-compatible bars-only intraday helper (broker MCP -> yfinance)."""
    bars, meta = _resolve_intraday_bars(symbol, timeframe)
    _INTRADAY_META.value = meta
    return bars


# ---------------------------------------------------------------------------
# Main dispatcher
# ---------------------------------------------------------------------------

def _fetch_ohlcv(symbol: str, timeframe: str) -> list[dict]:
    """
    Return OHLCV bars for the requested candle timeframe.

    Intraday (1m/5M/15M/1H) -> broker MCP primary, yfinance fallback
    Daily+  (1D/1W/1M/3M)   -> bhavcopy parquet cache (primary)
                              + nselib live top-up (if today missing)
                              + nselib 5Y fallback (if not in cache)
    """
    if timeframe in _INTRADAY:
        return _fetch_intraday(symbol, timeframe)

    # --- Daily+ path ---
    df = _read_cache(symbol)

    if df is not None:
        logger.info(f"[charts] Cache hit: {symbol} ({len(df)} bars)")
        df = _topup_live(symbol, df)
    else:
        logger.info(f"[charts] Cache miss: {symbol} -> nselib fallback")
        df = _fetch_nselib(symbol, years=5)

    if timeframe == "1D":
        return _to_bars(df)

    return _resample_bars(df, timeframe)


# ---------------------------------------------------------------------------
# RSI Cross continuous futures mode (shared chart, Phase 2)
# ---------------------------------------------------------------------------

RSI_FUTURES_TIMEFRAMES = ("1D", "1W", "1M", "3M")


def _resample_futures_bars(bars: list, timeframe: str) -> list:
    """Resample daily RSI Cross futures Bar records into weekly/monthly/quarterly."""
    if timeframe == "1D":
        return list(bars)
    from engines.rsi_cross.indicators import Bar, resample_weekly

    if timeframe == "1W":
        return resample_weekly(bars)
    groups: list[list[Bar]] = []
    last_key: tuple[int, int] | None = None
    for bar in bars:
        if timeframe == "1M":
            key = (bar.date.year, bar.date.month)
        elif timeframe == "3M":
            key = (bar.date.year, (bar.date.month - 1) // 3)
        else:
            key = (bar.date.year, bar.date.month)
        if key != last_key:
            groups.append([bar])
            last_key = key
        else:
            groups[-1].append(bar)
    out: list[Bar] = []
    for group in groups:
        out.append(
            Bar(
                date=group[-1].date,
                open=group[0].open,
                high=max(b.high for b in group),
                low=min(b.low for b in group),
                close=group[-1].close,
                volume=sum(b.volume for b in group),
                oi=group[-1].oi,
                roll=any(b.roll for b in group),
                contract_expiry=group[-1].contract_expiry,
            )
        )
    return out


def _fetch_rsi_futures_bars(symbol: str) -> tuple[str, list]:
    """Resolve symbol/slug in the RSI Cross DuckDB and return (symbol, daily Bars)."""
    from engines.rsi_cross.futures_builder import bars_from_continuous
    from engines.rsi_cross.store import is_postgres_store, read_futures_bars, read_universe

    db_path = Path(cfg.RSI_CROSS_DB)
    if not is_postgres_store(db_path) and not db_path.exists():
        raise HTTPException(status_code=503, detail="RSI Cross store is not built yet")
    query = symbol.strip().upper()
    try:
        frame = read_futures_bars(db_path, query)
        resolved = query
        if frame is None or frame.empty:
            universe = read_universe(db_path)
            match = universe[
                (universe["symbol"].astype(str).str.upper() == query)
                | (universe["slug"].astype(str).str.upper() == query)
            ]
            if match.empty:
                raise HTTPException(status_code=404, detail=f"No RSI futures data for {symbol}")
            resolved = str(match.iloc[0]["symbol"]).upper()
            frame = read_futures_bars(db_path, resolved)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - degrade to 503 safely
        logger.warning("[charts] RSI futures read failed for %s: %s", symbol, exc)
        raise HTTPException(status_code=503, detail="RSI Cross store is unavailable") from exc
    if frame is None or frame.empty:
        raise HTTPException(status_code=404, detail=f"No RSI futures data for {symbol}")
    daily = bars_from_continuous(frame)
    if not daily:
        raise HTTPException(status_code=404, detail=f"No RSI futures data for {symbol}")
    return resolved, daily


def _get_rsi_futures_ohlcv(
    symbol: str,
    timeframe: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
) -> dict:
    """OHLCV + RSI(14)/SMA(14-of-RSI) + cross flags for the shared chart."""
    if timeframe not in RSI_FUTURES_TIMEFRAMES:
        raise HTTPException(
            status_code=400,
            detail="Intraday futures candles are not available for mode=rsi_futures; "
                   f"use one of {list(RSI_FUTURES_TIMEFRAMES)}",
        )
    resolved, daily = _fetch_rsi_futures_bars(symbol)
    from engines.rsi_cross.indicators import compute_indicators

    bars_tf = _resample_futures_bars(daily, timeframe)
    indicators = compute_indicators(bars_tf)
    bars: list[dict] = []
    for bar, ind in zip(bars_tf, indicators):
        bars.append(
            {
                "time": bar.date.isoformat(),
                "open": round(bar.open, 2),
                "high": round(bar.high, 2),
                "low": round(bar.low, 2),
                "close": round(bar.close, 2),
                "volume": round(bar.volume or 0.0, 2),
                "rsi": round(ind.rsi, 2) if ind.rsi is not None else None,
                "rsi_ma": round(ind.rsi_ma, 2) if ind.rsi_ma is not None else None,
                "cross_up": bool(ind.cross_up),
                "cross_dn": bool(ind.cross_dn),
                "oi": round(bar.oi, 2) if bar.oi else None,
                "roll": bool(bar.roll),
                "contract_expiry": bar.contract_expiry,
            }
        )
    if from_date:
        bars = [b for b in bars if str(b["time"]) >= from_date]
    if to_date:
        bars = [b for b in bars if str(b["time"]) <= to_date]
    return {
        "symbol": resolved,
        "timeframe": timeframe,
        "mode": "rsi_futures",
        "bars": bars,
        "count": len(bars),
        "from": bars[0]["time"] if bars else None,
        "to": bars[-1]["time"] if bars else None,
        "indicator": {"rsi": 14, "ma": 14},
        "supported_timeframes": list(RSI_FUTURES_TIMEFRAMES),
    }


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/ohlcv")
def get_ohlcv(
    symbol:    str            = Query(...,   description="NSE equity symbol e.g. RELIANCE"),
    timeframe: str            = Query("1D", description="1m (minute) | 5M | 15M | 1H | 1D | 1W | 1M (month) | 3M"),
    from_date: Optional[str]  = Query(None, description="Start date YYYY-MM-DD (daily+ only)"),
    to_date:   Optional[str]  = Query(None, description="End date YYYY-MM-DD (daily+ only)"),
    mode:      str            = Query("cash", description="cash (default) | rsi_futures"),
):
    """
    OHLCV candlestick bars for a symbol.

    Daily+ timeframes use the full bhavcopy parquet cache (1995+) with a live
    nselib top-up for today's bar. Intraday timeframes use the connected broker
    MCP (Kite / INDmoney / HDFC Sky) with a yfinance fallback.

    ``mode=rsi_futures`` returns RSI Cross continuous stock-futures bars from
    the RSI Cross DuckDB (1D/1W/1M/3M) with RSI(14)/SMA(14) + cross flags for the
    shared chart. Cash mode is unchanged.

    from_date / to_date filter daily+ bars by date range (inclusive, YYYY-MM-DD).
    Intraday bars are not filtered (always returns available window).
    """
    tf = _normalize_timeframe(timeframe)
    if tf not in VALID_TIMEFRAMES:
        raise HTTPException(
            status_code=400,
            detail=f"timeframe must be one of {sorted(VALID_TIMEFRAMES)}",
        )
    mode_key = (mode or "cash").strip().lower()
    if mode_key not in ("cash", "rsi_futures"):
        raise HTTPException(status_code=400, detail="mode must be cash or rsi_futures")
    if mode_key == "rsi_futures":
        return _get_rsi_futures_ohlcv(symbol, tf, from_date=from_date, to_date=to_date)

    intraday_meta: dict | None = None
    if tf in _INTRADAY:
        _INTRADAY_META.value = None
        bars = _fetch_ohlcv(symbol, tf)
        intraday_meta = getattr(_INTRADAY_META, "value", None)
    else:
        bars = _fetch_ohlcv(symbol, tf)

    # Apply date-range filter for daily+ bars (time field is "YYYY-MM-DD" string)
    if bars and tf not in _INTRADAY:
        if from_date:
            bars = [b for b in bars if str(b["time"]) >= from_date]
        if to_date:
            bars = [b for b in bars if str(b["time"]) <= to_date]

    response = {
        "symbol":    symbol.upper(),
        "timeframe": tf,
        "bars":      bars,
        "count":     len(bars),
        "from":      bars[0]["time"]  if bars else None,
        "to":        bars[-1]["time"] if bars else None,
    }
    if intraday_meta:
        response.update(intraday_meta)
    return response


@router.get("/signals")
def get_signals(symbol: str = Query(..., description="NSE equity symbol")):
    """Intelligence overlay signals for the chart panel."""
    sym = symbol.upper().strip()
    result: dict = {"symbol": sym}

    if BULL_RUN.exists():
        br = pd.read_csv(BULL_RUN)
        br["symbol"] = br["symbol"].str.strip().str.upper()
        row = br[br["symbol"] == sym]
        if not row.empty:
            r = row.iloc[0]
            result["bull_run_score"]    = float(r.get("bull_run_score", 0))
            result["label"]             = str(r.get("label", "NEUTRAL"))
            result["price_score"]       = float(r.get("price_score", 0))
            result["sector_flow_score"] = float(r.get("sector_flow_score", 0))
            result["deal_score"]        = float(r.get("deal_score", 0))
            result["corporate_score"]   = float(r.get("corporate_score", 0))
            result["market_regime"]     = str(r.get("market_regime", ""))
            result["regime_multiplier"] = float(r.get("regime_multiplier", 1))
            result["sector"]            = str(r.get("sector", ""))
            result["as_of_date"]        = str(r.get("as_of_date", ""))

    if ML_SCORES.exists():
        ml = pd.read_csv(ML_SCORES)
        ml["symbol"] = ml["symbol"].str.strip().str.upper()
        row = ml[ml["symbol"] == sym]
        if not row.empty:
            r = row.iloc[0]
            result["ml_bull_run_score"]  = float(r["ml_bull_run_score"])  if pd.notna(r.get("ml_bull_run_score"))  else None
            result["accumulation_score"] = float(r["accumulation_score"]) if pd.notna(r.get("accumulation_score")) else None

    if SECTOR_ROT.exists() and result.get("sector"):
        sec = pd.read_csv(SECTOR_ROT)
        row = sec[sec["sector"] == result["sector"]]
        if not row.empty:
            r = row.iloc[0]
            result["rotation_signal"] = str(r.get("rotation_signal", ""))
            result["sector_combined"] = float(r.get("combined_score", 0))

    if SHP_CSV.exists():
        shp = pd.read_csv(SHP_CSV)
        shp["symbol"] = shp["symbol"].str.strip().str.upper()
        rows = shp[shp["symbol"] == sym].copy()
        if not rows.empty:
            rows["quarter_end_date"] = pd.to_datetime(
                rows["quarter_end_date"], format="%d-%b-%Y", errors="coerce"
            )
            latest = rows.sort_values("quarter_end_date", ascending=False).iloc[0]
            result["shp_fii_pct"]      = float(latest["fii_pct"])      if pd.notna(latest.get("fii_pct"))      else None
            result["shp_dii_pct"]      = float(latest["dii_pct"])      if pd.notna(latest.get("dii_pct"))      else None
            result["shp_promoter_pct"] = float(latest["promoter_pct"]) if pd.notna(latest.get("promoter_pct")) else None
            result["shp_quarter"]      = str(latest.get("window_label", ""))

    return result


@router.get("/symbols")
def get_symbols(q: str = Query("", description="Search prefix")):
    """Return EQ symbols for autocomplete."""
    if not EQUITY_MASTER.exists():
        raise HTTPException(status_code=503, detail="equity_master.csv not loaded")
    em = pd.read_csv(EQUITY_MASTER)
    eq = em[em["SERIES"] == "EQ"][["SYMBOL", "COMPANY_NAME"]].copy()
    eq["SYMBOL"] = eq["SYMBOL"].str.strip().str.upper()
    if q:
        q_up = q.upper()
        eq = eq[
            eq["SYMBOL"].str.startswith(q_up) |
            eq["COMPANY_NAME"].str.upper().str.contains(q_up, na=False)
        ]
    eq = eq.sort_values("SYMBOL").head(50)
    return {"symbols": eq.to_dict(orient="records")}


@router.get("/movers")
def get_movers(type: str = Query("gainers", description="gainers | losers")):
    """Top gainers or losers from NSE live data."""
    from nselib import capital_market
    try:
        to_get = "gainers" if type != "losers" else "losers"
        df = capital_market.top_gainers_or_losers(to_get=to_get)
        df = df[[c for c in df.columns if "₹" not in c]]
        if "series" in df.columns:
            df = df[df["series"] == "EQ"]
        rows = df.head(10).to_dict(orient="records")
        return {"type": to_get, "movers": rows}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"NSE API error: {e}")
