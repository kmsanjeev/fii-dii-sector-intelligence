"""Broker-MCP intraday candles for the platform chart (read-only, yfinance fallback).

Provider priority (deterministic, based on the 2026-12-26 feasibility check):
  1. ``zerodha-kite``  - structured historical candles, CA-adjusted, documented caps.
  2. ``indmoney``      - official OHLC candle tool, 1-minute to 1-month intervals,
                         up to 1 year lookback. Arguments are discovered from the
                         server's ``tools/list`` JSON schema so no speculative
                         tool contract is hard-coded.
  3. ``hdfc-sky``      - native 1-minute MINUTE candles + DAY; coarser timeframes
                         are resampled from 1-minute bars (31-day API chunks).

Dhan MCP is intentionally not in the automatic chain yet: its historical tool
uses an action/payload agent contract that must be re-verified after OAuth
reconnect (the stored session expired and the account Data API plan was
inactive on 2026-12-26).  Kotak Neo / Motilal Oswal expose no intraday history;
Upstox MCP documents account data only.  NSE MCP has live snapshots (1-3 min
delayed) and EOD daily history only, not historical intraday candles.

All failures raise :class:`IntradayUnavailable`; callers fall back to yfinance.
No order/alert/mutating tool is reachable: every call goes through
``mcp_broker.call_readonly_tool`` (tool + mode allowlists).
"""

from __future__ import annotations

import json
import math
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import quote

from engines.broker import mcp_broker as mb
from engines.common.logger import get_logger

logger = get_logger("mcp_intraday")

IST = timezone(timedelta(hours=5, minutes=30))
IST_OFFSET_SECONDS = 19800  # lightweight-charts renders unix as UTC; chart uses IST-shifted epoch

INTRADAY_TIMEFRAMES = ("1m", "5M", "15M", "1H")
TIMEFRAME_MINUTES = {"1m": 1, "5M": 5, "15M": 15, "1H": 60}
# Same lookback windows the legacy chart query used (max available history).
TIMEFRAME_DAYS = {"1m": 7, "5M": 7, "15M": 60, "1H": 730}

PROVIDER_PRIORITY = ("zerodha-kite", "indmoney", "hdfc-sky")

KITE_INTERVAL = {
    "1m": "minute",
    "5M": "5minute",
    "15M": "15minute",
    "1H": "60minute",
}
# Kite Connect historical docs/staff limits (calendar days per request).
KITE_MAX_DAYS = {
    "minute": 60,
    "3minute": 100,
    "5minute": 100,
    "10minute": 100,
    "15minute": 200,
    "30minute": 200,
    "60minute": 400,
    "day": 2000,
}
KITE_TOKEN_TTL_S = 6 * 3600
_KITE_TOKEN_CACHE: dict[tuple[str, str], tuple[float, int]] = {}

# HDFC chart API measured cap: 31 calendar days per MINUTE request.
HDFC_CHUNK_DAYS = 31
HDFC_CHUNK_SLEEP_S = 0.12

_KITE_TS_KEYS = ("date", "timestamp", "datetime", "time", "dt", "ts", "t")
_OHLC_KEYS = {
    "open": ("open", "o", "open_price", "openprice"),
    "high": ("high", "h", "high_price", "highprice"),
    "low": ("low", "l", "low_price", "lowprice"),
    "close": ("close", "c", "close_price", "closeprice", "ltp", "last_price", "lastprice"),
    "volume": ("volume", "vol", "v", "qty", "quantity", "total_traded_volume", "ttl_trd_qnty"),
}


class IntradayUnavailable(RuntimeError):
    """Broker MCP intraday data is unavailable; caller should fall back."""

    def __init__(self, code: str, message: str = "", attempts: list[dict] | None = None):
        super().__init__(message or code)
        self.code = str(code or "BROKER_MCP_UNAVAILABLE")
        self.attempts = list(attempts or [])


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


def _safe_error(exc: Exception) -> str:
    text = str(exc) or type(exc).__name__
    try:
        return str(mb._sanitize_error(text))[:240]
    except Exception:  # noqa: BLE001
        return text[:240]


def _parse_json_text(text: str) -> Any:
    payload = mb.parse_json_payload(text)
    if payload is not None:
        return payload
    try:
        return json.loads(str(text or "").strip())
    except (TypeError, ValueError):
        return None


def _finite(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        value = value.replace(",", "").strip()
        if not value:
            return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _parse_epoch(value: Any) -> float | None:
    """Parse provider timestamps into UTC epoch seconds.

    Numeric values are treated as epoch seconds (or milliseconds when large);
    naive date/time strings are treated as Asia/Kolkata wall time.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        if not math.isfinite(num) or num <= 0:
            return None
        if num > 1e11:  # milliseconds
            num /= 1000.0
        return num
    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return _parse_epoch(float(text))
    for fmt in (
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S.%f%z",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d-%m-%Y",
        "%d-%b-%Y %H:%M:%S",
    ):
        try:
            dt = datetime.strptime(text, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=IST)
            return dt.timestamp()
        except ValueError:
            continue
    try:
        import pandas as pd

        ts = pd.Timestamp(text)
        if pd.isna(ts):
            return None
        if ts.tzinfo is None:
            ts = ts.tz_localize("Asia/Kolkata")
        return float(ts.timestamp())
    except Exception:  # noqa: BLE001
        return None


def _pick(row: dict, keys: tuple[str, ...]) -> Any:
    lowered = {str(k).lower(): v for k, v in row.items()}
    for key in keys:
        if key in lowered and lowered[key] not in (None, ""):
            return lowered[key]
    return None


def _row_from_dict(row: dict) -> tuple[float, float, float, float, float, float] | None:
    if not isinstance(row, dict):
        return None
    ts = _parse_epoch(_pick(row, _KITE_TS_KEYS))
    if ts is None:
        return None
    vals = {name: _finite(_pick(row, keys)) for name, keys in _OHLC_KEYS.items()}
    if any(vals[k] is None for k in ("open", "high", "low", "close")):
        return None
    volume = vals["volume"] if vals["volume"] is not None and vals["volume"] >= 0 else 0.0
    return (ts, vals["open"], vals["high"], vals["low"], vals["close"], volume)


def _row_from_array(item: list | tuple, *, ts_first: bool = True) -> tuple[float, float, float, float, float, float] | None:
    if not isinstance(item, (list, tuple)) or len(item) < 5:
        return None
    if ts_first:
        ts = _parse_epoch(item[0])
        if ts is None:
            return None
        nums = [_finite(x) for x in item[1:6]]
        if len(nums) < 4 or any(nums[i] is None for i in range(4)):
            return None
        volume = nums[4] if len(nums) > 4 and nums[4] is not None and nums[4] >= 0 else 0.0
        return (ts, nums[0], nums[1], nums[2], nums[3], volume)
    return None


def _rows_to_chart_bars(rows: list[tuple]) -> list[dict]:
    """Convert canonical (epoch, o, h, l, c, v) rows to chart bars."""
    clean: dict[int, tuple] = {}
    for row in rows or []:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            continue
        ts = _parse_epoch(row[0])
        if ts is None:
            continue
        o, h, l, c = (_finite(row[i]) for i in (1, 2, 3, 4))
        if any(v is None for v in (o, h, l, c)) or c <= 0 or o <= 0 or h <= 0 or l <= 0:
            continue
        if h < l:
            continue
        v = _finite(row[5])
        v = v if v is not None and v >= 0 else 0.0
        epoch = int(round(ts))
        clean[epoch] = (epoch, o, h, l, c, v)
    bars = []
    for epoch in sorted(clean):
        _, o, h, l, c, v = clean[epoch]
        bars.append({
            "time": int(epoch) + IST_OFFSET_SECONDS,
            "open": round(float(o), 2),
            "high": round(float(h), 2),
            "low": round(float(l), 2),
            "close": round(float(c), 2),
            "volume": int(round(float(v))),
        })
    return bars


def _reference_date(now: Any = None) -> date:
    if now is None:
        return datetime.now(IST).date()
    if isinstance(now, datetime):
        if now.tzinfo is None:
            return now.date()
        return now.astimezone(IST).date()
    if isinstance(now, date):
        return now
    try:
        return date.fromisoformat(str(now)[:10])
    except ValueError:
        return datetime.now(IST).date()


def _chunk_ranges(start: date, end: date, max_days: int) -> list[tuple[date, date]]:
    if start > end:
        return []
    max_days = max(1, int(max_days))
    chunks: list[tuple[date, date]] = []
    cur = start
    while cur <= end:
        chunk_end = min(cur + timedelta(days=max_days - 1), end)
        chunks.append((cur, chunk_end))
        cur = chunk_end + timedelta(days=1)
    return chunks


def _resample_canonical_rows(
    rows: list[tuple[float, float, float, float, float, float]],
    minutes: int,
) -> list[tuple[float, float, float, float, float, float]]:
    """Aggregate 1-minute rows into N-minute bars anchored at 09:15 IST."""
    if not rows or minutes <= 1:
        return list(rows)
    ordered = sorted(rows, key=lambda r: r[0])
    buckets: dict[int, dict[str, float]] = {}
    for ts, o, h, l, c, v in ordered:
        dt = datetime.fromtimestamp(float(ts), tz=IST)
        session_open = 9 * 60 + 15
        mod = dt.hour * 60 + dt.minute - session_open
        bucket_min = session_open if mod < 0 else session_open + (mod // minutes) * minutes
        day_start = datetime(dt.year, dt.month, dt.day, tzinfo=IST)
        bucket_epoch = (day_start + timedelta(minutes=bucket_min)).timestamp()
        key = int(round(bucket_epoch))
        b = buckets.get(key)
        if b is None:
            buckets[key] = {
                "epoch": bucket_epoch, "open": o, "high": h, "low": l, "close": c,
                "volume": v if v and v > 0 else 0.0,
            }
        else:
            b["high"] = max(b["high"], h)
            b["low"] = min(b["low"], l)
            b["close"] = c
            if v and v > 0:
                b["volume"] += v
    return [
        (b["epoch"], b["open"], b["high"], b["low"], b["close"], b["volume"])
        for _, b in sorted(buckets.items())
    ]


# ---------------------------------------------------------------------------
# Zerodha Kite MCP
# ---------------------------------------------------------------------------


def clear_kite_token_cache() -> None:
    _KITE_TOKEN_CACHE.clear()


def _kite_instrument_token(connection: dict, symbol: str) -> int:
    cache_key = (str(connection.get("connected_at") or ""), symbol.upper())
    now = time.time()
    cached = _KITE_TOKEN_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]
    _, text = mb.call_readonly_tool(
        "zerodha-kite", connection, "market",
        {"mode": "search", "query": f"NSE:{symbol}", "filter_on": "id", "verbosity": "compact"},
    )
    payload = _parse_json_text(text)
    if payload is None:
        raise IntradayUnavailable("KITE_SEARCH_INVALID", "Kite instrument search returned invalid JSON.")
    data = payload.get("data") if isinstance(payload, dict) else payload
    rows: list[dict] = []
    if isinstance(data, list):
        rows = [r for r in data if isinstance(r, dict)]
    else:
        rows = [r for r in _collect_dicts(payload) if _pick(r, ("tradingsymbol", "symbol"))]
    for row in rows:
        exch = str(_pick(row, ("exchange",)) or "").upper()
        sym = str(_pick(row, ("tradingsymbol", "symbol")) or "").upper()
        if sym != symbol.upper():
            continue
        if exch and exch != "NSE":
            continue
        token = _pick(row, ("instrument_token", "instrumenttoken", "token"))
        try:
            token_int = int(float(token))
        except (TypeError, ValueError):
            continue
        if token_int > 0:
            _KITE_TOKEN_CACHE[cache_key] = (now + KITE_TOKEN_TTL_S, token_int)
            return token_int
    raise IntradayUnavailable("KITE_TOKEN_NOT_FOUND", f"Kite instrument token not found for NSE:{symbol}.")


def _parse_kite_candles(payload: Any) -> list[tuple[float, float, float, float, float, float]]:
    data = payload.get("data") if isinstance(payload, dict) else payload
    if isinstance(data, dict):
        for key in ("candles", "data", "results", "rows"):
            if key in data:
                data = data[key]
                break
    rows: list[tuple] = []
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                row = _row_from_dict(item)
            else:
                row = _row_from_array(item, ts_first=True)
            if row:
                rows.append(row)
    if not rows:
        for row in _extract_candles_generic(payload):
            rows.append(row)
    return rows


def _fetch_kite(connection: dict, symbol: str, timeframe: str, *, now: Any = None, days: int | None = None) -> list[tuple]:
    token = _kite_instrument_token(connection, symbol)
    interval = KITE_INTERVAL[timeframe]
    days = int(days) if days else TIMEFRAME_DAYS[timeframe]
    end = _reference_date(now)
    start = end - timedelta(days=days)
    chunks = _chunk_ranges(start, end, KITE_MAX_DAYS[interval])
    rows: list[tuple] = []
    for idx, (chunk_start, chunk_end) in enumerate(chunks):
        _, text = mb.call_readonly_tool(
            "zerodha-kite", connection, "market",
            {
                "mode": "historical",
                "instrument_token": token,
                "interval": interval,
                "from_date": chunk_start.isoformat(),
                "to_date": chunk_end.isoformat(),
                "continuous": False,
                "oi": False,
            },
        )
        payload = _parse_json_text(text)
        if payload is None:
            raise IntradayUnavailable("KITE_HISTORY_INVALID", "Kite historical data returned invalid JSON.")
        if isinstance(payload, dict) and payload.get("error"):
            raise IntradayUnavailable("KITE_HISTORY_ERROR", str(payload.get("error"))[:180])
        chunk_rows = _parse_kite_candles(payload)
        rows.extend(chunk_rows)
        if idx < len(chunks) - 1 and len(chunks) > 3:
            time.sleep(0.34)  # respect Kite's 3 historical requests/second limit
    if not rows:
        raise IntradayUnavailable("KITE_HISTORY_EMPTY", f"Kite returned no {timeframe} candles for {symbol}.")
    return rows


# ---------------------------------------------------------------------------
# HDFC Sky MCP
# ---------------------------------------------------------------------------


def _collect_dicts(obj: Any, depth: int = 0) -> list[dict]:
    if depth > 8:
        return []
    out: list[dict] = []
    if isinstance(obj, dict):
        out.append(obj)
        for value in obj.values():
            if isinstance(value, (dict, list)):
                out.extend(_collect_dicts(value, depth + 1))
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                out.extend(_collect_dicts(item, depth + 1))
    return out


def _find_hdfc_token(payload: Any, symbol: str) -> tuple[str, str]:
    target = symbol.upper()
    best: tuple[int, str, str] | None = None
    for row in _collect_dicts(payload):
        sym = str(_pick(row, ("symbol", "tradingsymbol", "trading_symbol", "scripname", "scrip_name", "displayname", "display_name", "name")) or "").strip().upper()
        token = _pick(row, ("token", "scriptoken", "scrip_token", "instrumenttoken", "instrument_token", "securitytoken", "security_token", "exchangetoken", "exchange_token", "id", "scripid"))
        if not sym or token in (None, ""):
            continue
        exch = str(_pick(row, ("exchange", "exchangesegment", "exchange_segment", "exch")) or "").upper()
        score = 0
        if sym == target:
            score += 4
        elif target in sym or sym in target:
            score += 1
        else:
            continue
        if "NSE" in exch:
            score += 3
        elif exch and exch not in ("NSE", "NSE_EQ"):
            score -= 1
        if "EQ" in str(_pick(row, ("series", "seriesType", "series_type")) or "").upper():
            score += 1
        candidate = (score, str(token), "NSE")
        if best is None or candidate[0] > best[0]:
            best = candidate
    if best is None:
        raise IntradayUnavailable("HDFC_TOKEN_NOT_FOUND", f"HDFC Sky scrip token not found for {symbol}.")
    return best[1], best[2]


def _parse_hdfc_candles(payload: Any) -> list[tuple[float, float, float, float, float, float]]:
    """Parse HDFC chart-candle rows.

    Live rows are 8 columns: [open, high, low, close, volume, oi,
    "DD-MM-YYYY[ HH:MM]", cum_volume], not chronologically ordered.
    """
    results = None
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, dict) and isinstance(data.get("results"), list):
            results = data["results"]
        elif isinstance(data, list):
            results = data
        elif isinstance(payload.get("results"), list):
            results = payload["results"]
    elif isinstance(payload, list):
        results = payload
    if results is None:
        # Recursively locate a candle-like list.
        for lst in _collect_lists(payload):
            if any(_hdfc_row(row) for row in lst[:5]):
                results = lst
                break
    rows: list[tuple] = []
    for item in results or []:
        row = _hdfc_row(item)
        if row:
            rows.append(row)
    if not rows:
        rows = _extract_candles_generic(payload)
    return rows


def _collect_lists(obj: Any, depth: int = 0) -> list[list]:
    if depth > 8:
        return []
    out: list[list] = []
    if isinstance(obj, dict):
        for value in obj.values():
            if isinstance(value, list):
                out.append(value)
            if isinstance(value, (dict, list)):
                out.extend(_collect_lists(value, depth + 1))
    elif isinstance(obj, list):
        out.append(obj)
        for item in obj:
            if isinstance(item, (dict, list)):
                out.extend(_collect_lists(item, depth + 1))
    return out


def _hdfc_row(item: Any) -> tuple[float, float, float, float, float, float] | None:
    if isinstance(item, dict):
        return _row_from_dict(item)
    if not isinstance(item, (list, tuple)) or len(item) < 6:
        return None
    nums = [_finite(item[i]) for i in range(5)]
    if any(v is None for v in nums):
        return None
    ts = None
    for value in item[5:]:
        if isinstance(value, str):
            ts = _parse_epoch(value)
            if ts is not None:
                break
    if ts is None:
        return None
    o, h, l, c, v = nums
    return (ts, o, h, l, c, max(0.0, v))


def _fetch_hdfc(connection: dict, symbol: str, timeframe: str, *, now: Any = None, days: int | None = None) -> list[tuple]:
    _, search_text = mb.call_readonly_tool("hdfc-sky", connection, "search", {"searchTerm": symbol})
    search_payload = _parse_json_text(search_text)
    if search_payload is None:
        raise IntradayUnavailable("HDFC_SEARCH_INVALID", "HDFC Sky scrip search returned invalid JSON.")
    token, exchange = _find_hdfc_token(search_payload, symbol)
    end = _reference_date(now)
    days = int(days) if days else TIMEFRAME_DAYS[timeframe]
    start = end - timedelta(days=days)
    chunks = _chunk_ranges(start, end, HDFC_CHUNK_DAYS)
    rows: list[tuple] = []
    # HDFC getCandleData expects URL-encoded symbols for names containing '&'
    # (e.g. M&M -> M%26M); raw '&' returns an empty candle set.
    variants = [symbol]
    encoded = quote(symbol, safe="")
    if encoded != symbol:
        variants.append(encoded)
    last_error: str | None = None
    for variant in variants:
        rows = []
        for idx, (chunk_start, chunk_end) in enumerate(chunks):
            _, text = mb.call_readonly_tool(
                "hdfc-sky", connection, "getCandleData",
                {
                    "symbol": variant,
                    "exchange": exchange,
                    "token": str(token),
                    "chartType": "MINUTE",
                    "series": "EQ",
                    "startDate": chunk_start.isoformat(),
                    "endDate": chunk_end.isoformat(),
                },
            )
            payload = _parse_json_text(text)
            if payload is None:
                raise IntradayUnavailable("HDFC_HISTORY_INVALID", "HDFC Sky candles returned invalid JSON.")
            if isinstance(payload, dict) and payload.get("error"):
                last_error = str(payload.get("error"))[:180]
                break
            rows.extend(_parse_hdfc_candles(payload))
            if idx < len(chunks) - 1:
                time.sleep(HDFC_CHUNK_SLEEP_S)
        if rows:
            break
    if not rows and last_error:
        raise IntradayUnavailable("HDFC_HISTORY_ERROR", last_error)
    if not rows:
        raise IntradayUnavailable("HDFC_HISTORY_EMPTY", f"HDFC Sky returned no {timeframe} candles for {symbol}.")
    target_min = TIMEFRAME_MINUTES[timeframe]
    if target_min > 1:
        rows = _resample_canonical_rows(rows, target_min)
    return rows


# ---------------------------------------------------------------------------
# INDmoney MCP (schema-driven; documented tool names)
# ---------------------------------------------------------------------------

INDMONEY_LOOKUP_TOOL = "lookup_ind_keys"
INDMONEY_OHLC_TOOL = "get_indian_stocks_ohlc"
IND_LOOKUP_QUERY_KEYS = ("query", "search", "q", "term", "keyword", "text", "symbol", "name", "input")
IND_KEY_FIELDS = ("ind_key", "indkey", "instrument_key", "instrumentkey", "key", "security_id", "scrip_code", "scripcode", "identifier", "id")
IND_SYMBOL_FIELDS = ("symbol", "tradingsymbol", "trading_symbol", "name", "display_name", "displayname", "company_name", "short_name", "scrip_name")


def _schema_of(tool: dict) -> dict:
    schema = tool.get("inputSchema") or tool.get("input_schema") or {}
    return schema if isinstance(schema, dict) else {}


def _enum_days(value: Any) -> float | None:
    text = str(value or "").strip().lower().replace("_", "").replace("-", "").replace(" ", "")
    if not text:
        return None
    if text in ("today", "1d", "day", "daily"):
        return 1.0
    if text in ("ytd", "max"):
        return 365.0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(minute|minutes|min|mins|m|hour|hours|hr|hrs|h|day|days|d|week|weeks|w|month|months|mo|y|year|years)", text)
    if not m:
        return None
    n = float(m.group(1))
    unit = m.group(2)
    if unit in ("minute", "minutes", "min", "mins", "m"):
        return n / 1440.0
    if unit in ("hour", "hours", "hr", "hrs", "h"):
        return n / 24.0
    if unit in ("day", "days", "d"):
        return n
    if unit in ("week", "weeks", "w"):
        return n * 7.0
    if unit in ("month", "months", "mo"):
        return n * 30.0
    return n * 365.0


def _interval_minutes(value: Any) -> float | None:
    text = str(value or "").strip().lower().replace("_", "").replace("-", "").replace(" ", "")
    if not text:
        return None
    aliases = {
        "minute": 1.0, "minutely": 1.0, "min": 1.0, "5min": 5.0,
        "15min": 15.0, "hour": 60.0, "hourly": 60.0, "hr": 60.0,
    }
    if text in aliases:
        return aliases[text]
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(minute|minutes|mins|min|m|hour|hours|hr|hrs|h|day|days|d)", text)
    if not m:
        return None
    n = float(m.group(1))
    unit = m.group(2)
    if unit in ("minute", "minutes", "mins", "min", "m"):
        return n
    if unit in ("hour", "hours", "hr", "hrs", "h"):
        return n * 60.0
    return n * 1440.0


def _range_days(value: Any) -> float | None:
    text = str(value or "").strip().lower().replace("_", "").replace("-", "").replace(" ", "")
    if not text:
        return None
    if text in ("today", "1d", "day", "daily"):
        return 1.0
    if text in ("ytd", "max"):
        return 365.0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(d|day|days|w|week|weeks|mo|month|months|m|y|year|years)", text)
    if not m:
        return None
    n = float(m.group(1))
    unit = m.group(2)
    if unit in ("d", "day", "days"):
        return n
    if unit in ("w", "week", "weeks"):
        return n * 7.0
    if unit in ("mo", "month", "months", "m"):
        return n * 30.0
    return n * 365.0


def _default_interval_token(minutes: int) -> str:
    return {1: "1minute", 5: "5minute", 15: "15minute", 60: "60minute"}.get(minutes, f"{minutes}minute")


def _choose_interval(prop: dict, minutes: int) -> str | None:
    enum = prop.get("enum") or []
    if isinstance(enum, list) and enum:
        for val in enum:
            if _interval_minutes(val) == float(minutes):
                return val
        return None
    desc = str(prop.get("description") or "")
    for tok in re.findall(r"[A-Za-z0-9_]+", desc):
        if _interval_minutes(tok) == float(minutes):
            return tok
    return _default_interval_token(minutes)


def _choose_range(prop: dict, days: int) -> Any:
    enum = prop.get("enum") or []
    if isinstance(enum, list) and enum:
        scored = [(_range_days(v), v) for v in enum]
        scored = [(d, v) for d, v in scored if d is not None]
        if scored:
            within = [x for x in scored if x[0] <= days + 1e-9]
            if within:
                within.sort(key=lambda x: (-x[0], str(x[1])))
                return within[0][1]
            scored.sort(key=lambda x: (x[0], str(x[1])))
            return scored[0][1]
        return enum[-1]
    typ = str(prop.get("type") or "").lower()
    if typ in ("integer", "number"):
        return int(days)
    desc = str(prop.get("description") or "")
    tokens = []
    for tok in re.findall(r"[A-Za-z0-9_]+", desc):
        d = _range_days(tok)
        if d is not None and d <= days + 1e-9:
            tokens.append((d, tok))
    if tokens:
        tokens.sort(key=lambda x: (-x[0], len(x[1])))
        return tokens[0][1]
    return f"{int(days)}d"


def _pick_enum_value(enum: list, preferred: tuple[str, ...], default: str | None = None) -> Any:
    for token in preferred:
        for val in enum or []:
            if str(val).upper() == token.upper():
                return val
    for token in preferred:
        for val in enum or []:
            if token.upper() in str(val).upper():
                return val
    return default


def _guess_lookup_args(tool: dict, symbol: str) -> dict | None:
    schema = _schema_of(tool)
    props = schema.get("properties") or {}
    required = list(schema.get("required") or [])
    args: dict[str, Any] = {}
    for key, spec in props.items():
        lk = str(key).lower()
        spec = spec or {}
        if any(tok in lk for tok in IND_LOOKUP_QUERY_KEYS) and not any(
            bad in lk for bad in ("limit", "page", "offset", "count", "type", "exchange", "asset", "segment")
        ):
            args[key] = symbol
            break
    for key in required:
        if key in args:
            continue
        spec = props.get(key) or {}
        lk = str(key).lower()
        enum = spec.get("enum") or []
        if "exchange" in lk or lk in ("exch",):
            args[key] = _pick_enum_value(enum, ("NSE",), "NSE")
        elif any(tok in lk for tok in ("asset", "segment", "market", "category")):
            args[key] = _pick_enum_value(enum, ("IND_STOCK", "EQUITY", "STOCK", "CASH"), None) or (enum[0] if enum else "EQUITY")
        elif "default" in spec:
            args[key] = spec["default"]
        elif "query" in lk or "search" in lk or "symbol" in lk or "name" in lk:
            args[key] = symbol
        else:
            return None
    if not args:
        args = {"query": symbol}
    return args


def _guess_ohlc_args(tool: dict, ind_key: str, timeframe: str, days: int, today: date) -> dict | None:
    schema = _schema_of(tool)
    props = schema.get("properties") or {}
    required = list(schema.get("required") or [])
    minutes = TIMEFRAME_MINUTES[timeframe]
    days_eff = min(int(days), 365)
    args: dict[str, Any] = {}
    key_filled = False
    for key, raw_spec in props.items():
        spec = raw_spec or {}
        lk = str(key).lower()
        enum = spec.get("enum") or []
        if (
            any(tok in lk for tok in ("ind_key", "indkey", "ind_keyid", "instrument_key", "instrumentkey", "security_id", "scrip_code", "scripcode"))
            or (lk == "key" and not key_filled)
        ):
            args[key] = ind_key
            key_filled = True
        elif any(tok in lk for tok in ("interval", "timeframe", "candle", "resolution")):
            val = _choose_interval(spec, minutes)
            if val is not None:
                args[key] = val
        elif any(tok in lk for tok in ("range", "lookback", "duration", "period", "days", "history")):
            args[key] = _choose_range(spec, days_eff)
        elif any(tok in lk for tok in ("start_date", "startdate", "from_date", "fromdate", "start_time", "starttime", "from", "start")):
            args[key] = (today - timedelta(days=days_eff)).isoformat()
        elif any(tok in lk for tok in ("end_date", "enddate", "to_date", "todate", "end_time", "endtime", "to", "end")):
            args[key] = today.isoformat()
        elif "exchange" in lk or lk == "exch":
            if key in required or enum:
                args[key] = _pick_enum_value(enum, ("NSE",), "NSE")
        elif any(tok in lk for tok in ("segment", "asset_class", "assetclass", "asset", "market", "category")):
            if key in required or enum:
                args[key] = _pick_enum_value(enum, ("EQ", "EQUITY", "IND_STOCK", "STOCK", "CASH", "NSE"), None) or (enum[0] if enum else "EQUITY")
        elif "symbol" in lk and key in required and not key_filled:
            args[key] = ind_key
            key_filled = True
        elif key in required and "default" in spec:
            args[key] = spec["default"]
    for key in required:
        if key in args:
            continue
        spec = props.get(key) or {}
        lk = str(key).lower()
        enum = spec.get("enum") or []
        if any(tok in lk for tok in ("key", "symbol", "instrument", "scrip")):
            args[key] = ind_key
            key_filled = True
        elif any(tok in lk for tok in ("interval", "timeframe", "resolution")):
            args[key] = _choose_interval(spec, minutes) or _default_interval_token(minutes)
        elif any(tok in lk for tok in ("range", "lookback", "period", "duration", "days")):
            args[key] = _choose_range(spec, days_eff)
        elif "exchange" in lk or lk == "exch":
            args[key] = _pick_enum_value(enum, ("NSE",), "NSE")
        elif any(tok in lk for tok in ("asset", "segment", "market", "category")):
            args[key] = _pick_enum_value(enum, ("EQ", "EQUITY", "IND_STOCK", "STOCK", "CASH"), None) or (enum[0] if enum else "EQUITY")
        elif "default" in spec:
            args[key] = spec["default"]
        else:
            return None
    return args


def _find_ind_key(payload: Any, symbol: str) -> str | None:
    target = symbol.upper()
    best: tuple[int, str] | None = None
    for row in _collect_dicts(payload):
        key_val = _pick(row, IND_KEY_FIELDS)
        if key_val in (None, "") or isinstance(key_val, (dict, list)):
            continue
        sym_val = str(_pick(row, IND_SYMBOL_FIELDS) or "").upper()
        score = 0
        if sym_val == target:
            score += 4
        elif target and target in sym_val:
            score += 1
        # NSE equity keys are usually NSE_RELIANCE / NSE|RELIANCE etc.
        key_text = str(key_val).upper()
        if target and target in key_text:
            score += 2
        if any(tag in key_text for tag in ("NSE", "EQ", "STOCK")):
            score += 1
        if sym_val and target not in sym_val and target not in key_text:
            continue
        candidate = (score, str(key_val))
        if best is None or candidate[0] > best[0]:
            best = candidate
    if best is not None:
        return best[1]
    if isinstance(payload, str) and payload.strip():
        return payload.strip()
    return None


def _extract_candles_generic(payload: Any) -> list[tuple[float, float, float, float, float, float]]:
    """Schema-tolerant candle extraction for array/object provider payloads."""
    rows: list[tuple] = []
    seen_lists: set[int] = set()

    def walk(obj: Any, depth: int = 0) -> None:
        if depth > 8 or len(rows) > 500000:
            return
        if isinstance(obj, dict):
            row = _row_from_dict(obj)
            if row:
                rows.append(row)
                return
            for key in ("candles", "data", "ohlc", "bars", "results", "result", "prices", "series", "values", "items"):
                if key in obj:
                    walk(obj[key], depth + 1)
            if not rows:
                for val in obj.values():
                    if isinstance(val, (dict, list)):
                        walk(val, depth + 1)
        elif isinstance(obj, list):
            if id(obj) in seen_lists:
                return
            seen_lists.add(id(obj))
            for item in obj:
                if isinstance(item, dict):
                    walk(item, depth + 1)
                elif isinstance(item, (list, tuple)):
                    row = _row_from_array(item, ts_first=True)
                    if row:
                        rows.append(row)
                    else:
                        walk(item, depth + 1)

    walk(payload)
    return rows


def _fetch_indmoney(connection: dict, symbol: str, timeframe: str, *, now: Any = None, days: int | None = None) -> list[tuple]:
    tools = mb._oauth_list_tools("indmoney", connection)
    by_name = {str(t.get("name") or ""): t for t in tools if isinstance(t, dict)}
    lookup_tool = by_name.get(INDMONEY_LOOKUP_TOOL)
    ohlc_tool = by_name.get(INDMONEY_OHLC_TOOL)
    if lookup_tool is None or ohlc_tool is None:
        raise IntradayUnavailable("INDMONEY_TOOLS_MISSING", "INDmoney MCP candle tools are not exposed.")
    lookup_args = _guess_lookup_args(lookup_tool, symbol)
    if lookup_args is None:
        raise IntradayUnavailable("INDMONEY_LOOKUP_SCHEMA", "INDmoney lookup tool schema could not be mapped.")
    _, lookup_text = mb.call_readonly_tool("indmoney", connection, INDMONEY_LOOKUP_TOOL, lookup_args)
    lookup_payload = _parse_json_text(lookup_text)
    if lookup_payload is None:
        raise IntradayUnavailable("INDMONEY_LOOKUP_INVALID", "INDmoney instrument lookup returned invalid JSON.")
    ind_key = _find_ind_key(lookup_payload, symbol)
    if not ind_key:
        raise IntradayUnavailable("INDMONEY_KEY_NOT_FOUND", f"INDmoney instrument key not found for {symbol}.")

    today = _reference_date(now)
    days = int(days) if days else TIMEFRAME_DAYS[timeframe]
    ohlc_args = _guess_ohlc_args(ohlc_tool, ind_key, timeframe, days, today)
    if ohlc_args is None:
        raise IntradayUnavailable("INDMONEY_OHLC_SCHEMA", "INDmoney OHLC tool schema could not be mapped.")
    _, text = mb.call_readonly_tool("indmoney", connection, INDMONEY_OHLC_TOOL, ohlc_args)
    payload = _parse_json_text(text)
    if payload is None:
        raise IntradayUnavailable("INDMONEY_OHLC_INVALID", "INDmoney OHLC tool returned invalid JSON.")
    if isinstance(payload, dict) and (payload.get("error") or payload.get("success") is False):
        raise IntradayUnavailable("INDMONEY_OHLC_ERROR", str(payload.get("error") or "provider error")[:180])
    rows = _extract_candles_generic(payload)
    if not rows:
        raise IntradayUnavailable("INDMONEY_OHLC_EMPTY", f"INDmoney returned no {timeframe} candles for {symbol}.")
    return rows


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

_PROVIDER_FETCHERS: dict[str, Callable[..., list[tuple]]] = {
    "zerodha-kite": _fetch_kite,
    "indmoney": _fetch_indmoney,
    "hdfc-sky": _fetch_hdfc,
}


def connected_intraday_connections(
    connections: dict[str, dict] | None = None,
) -> list[tuple[str, dict]]:
    if connections is None:
        try:
            connections = mb.get_connected_connections()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not read broker MCP connections: %s", _safe_error(exc))
            connections = {}
    return [(p, connections[p]) for p in PROVIDER_PRIORITY if connections.get(p)]


def fetch_intraday_bars(
    symbol: str,
    timeframe: str,
    *,
    connections: dict[str, dict] | None = None,
    now: Any = None,
    days: int | None = None,
) -> dict[str, Any]:
    """Fetch intraday candles from the first working connected broker MCP.

    Returns ``{"bars", "provider", "provider_label", "attempts"}``. Raises
    :class:`IntradayUnavailable` with ``code`` = ``NO_BROKER_CONNECTED`` when
    no provider is connected, or ``BROKER_MCP_UNAVAILABLE`` when all connected
    providers failed (caller falls back to yfinance).
    """
    symbol = str(symbol or "").strip().upper()
    if not symbol:
        raise ValueError("symbol is required")
    if timeframe not in TIMEFRAME_MINUTES:
        raise ValueError(f"unsupported intraday timeframe: {timeframe!r}")

    conns = connected_intraday_connections(connections)
    if not conns:
        raise IntradayUnavailable(
            "NO_BROKER_CONNECTED",
            "No broker MCP connection is active; using yfinance fallback.",
        )

    attempts: list[dict[str, Any]] = []
    for provider, connection in conns:
        fetcher = _PROVIDER_FETCHERS.get(provider)
        if fetcher is None:
            continue
        try:
            if days is None:
                rows = fetcher(connection, symbol, timeframe, now=now)
            else:
                rows = fetcher(connection, symbol, timeframe, now=now, days=days)
            bars = _rows_to_chart_bars(rows)
            if not bars:
                raise IntradayUnavailable("EMPTY_RESPONSE", f"{provider} returned no usable {timeframe} bars.")
            attempts.append({"provider": provider, "ok": True, "bars": len(bars)})
            label = mb.PROVIDER_LABELS.get(provider, provider)
            return {
                "bars": bars,
                "provider": provider,
                "provider_label": label,
                "attempts": attempts,
            }
        except IntradayUnavailable as exc:
            attempts.append({"provider": provider, "ok": False, "error": exc.code, "message": _safe_error(exc)})
            logger.warning("Broker MCP intraday %s failed for %s %s: %s (%s)", provider, symbol, timeframe, exc.code, _safe_error(exc))
        except Exception as exc:  # noqa: BLE001 - try next provider / fallback
            code = getattr(exc, "code", None) or type(exc).__name__
            attempts.append({"provider": provider, "ok": False, "error": code, "message": _safe_error(exc)})
            logger.warning("Broker MCP intraday %s failed for %s %s: %s (%s)", provider, symbol, timeframe, code, _safe_error(exc))
    raise IntradayUnavailable(
        "BROKER_MCP_UNAVAILABLE",
        f"All connected broker MCP providers failed for {symbol} {timeframe}.",
        attempts,
    )
