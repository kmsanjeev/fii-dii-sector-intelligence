"""Read-only HDFC Sky intraday feed for NSE stock-futures contracts.

Why a separate module from ``mcp_intraday``:
* cash-equity candles use ``series=EQ``; futures candles need the contract
  trading symbol, HDFC token, exchange ``NFO`` and series ``FUTSTK``;
* HDFC futures candle rows include open interest (the 6th column), which the
  cash-equity parser intentionally discards;
* contract tokens are resolved from HDFC's public Compact scrip master instead
  of guessing futures symbols through the ``search`` tool.

All broker calls still go through ``mcp_broker.call_readonly_tool`` with the
existing HDFC read-only tool allowlist (``getCandleData`` only here).  The
Compact master is a public CSV inside a ZIP and is cached under
``data/cache`` (disposable, gitignored).
"""

from __future__ import annotations

import csv
import io
import json
import math
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import quote

from engines.broker import mcp_broker as mb
from engines.broker import mcp_intraday as mi
from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger("hdfc_futures")

IST = timezone(timedelta(hours=5, minutes=30))
IST_OFFSET_SECONDS = mi.IST_OFFSET_SECONDS
HDFC_MASTER_URL = "https://hdfcsky.com/api/v1/contract/Compact?info=download"
HDFC_MASTER_CACHE_PATH = Path(cfg.DATA_DIR) / "cache" / "hdfc_compact_master.csv"
HDFC_MASTER_TTL_SECONDS = 6 * 3600
HDFC_MASTER_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

HDFC_FUTURES_EXCHANGE = "NFO"
HDFC_FUTURES_INSTRUMENT = "FUTSTK"
HDFC_CHUNK_DAYS = mi.HDFC_CHUNK_DAYS
HDFC_CHUNK_SLEEP_S = mi.HDFC_CHUNK_SLEEP_S


class FuturesFeedUnavailable(RuntimeError):
    """Futures intraday data is unavailable for the requested contract."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = str(code or "FUTURES_FEED_UNAVAILABLE")


# ---------------------------------------------------------------------------
# Public Compact master (no auth) + cache
# ---------------------------------------------------------------------------

def _now_ist() -> datetime:
    return datetime.now(IST)


def _reference_date(now: Any = None) -> date:
    if now is None:
        return _now_ist().date()
    if isinstance(now, datetime):
        return now.astimezone(IST).date() if now.tzinfo else now.date()
    if isinstance(now, date):
        return now
    return date.fromisoformat(str(now)[:10])


def parse_compact_master_csv(text: str) -> list[dict[str, Any]]:
    """Parse HDFC CompactScrip.csv text into plain row dicts."""
    rows: list[dict[str, Any]] = []
    reader = csv.DictReader(io.StringIO(text))
    for row in reader or []:
        if isinstance(row, dict):
            rows.append({str(k or "").strip(): (v if v is not None else "") for k, v in row.items()})
    return rows


def _extract_zip_csv(content: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = [n for n in archive.namelist() if n.lower().endswith(".csv")]
        if not names:
            raise FuturesFeedUnavailable("MASTER_FORMAT_ERROR", "HDFC Compact archive has no CSV file.")
        return archive.read(names[0]).decode("utf-8-sig", errors="ignore")


def _download_master_text() -> str:
    import requests

    response = requests.get(
        HDFC_MASTER_URL,
        timeout=90,
        headers={"User-Agent": HDFC_MASTER_USER_AGENT},
    )
    if response.status_code != 200:
        raise FuturesFeedUnavailable(
            "MASTER_DOWNLOAD_FAILED",
            f"HDFC Compact master download returned HTTP {response.status_code}.",
        )
    content = response.content or b""
    if content[:2] == b"PK":
        return _extract_zip_csv(content)
    return content.decode("utf-8-sig", errors="ignore")


def load_compact_master(
    *,
    refresh: bool = False,
    cache_path: Path | None = None,
    ttl_seconds: int = HDFC_MASTER_TTL_SECONDS,
    downloader: Any = None,
) -> list[dict[str, Any]]:
    """Return cached/downloaded HDFC Compact master rows."""
    path = Path(cache_path) if cache_path else HDFC_MASTER_CACHE_PATH
    now_ts = time.time()
    if not refresh and path.exists():
        try:
            age = now_ts - path.stat().st_mtime
            if age <= max(0, int(ttl_seconds)):
                return parse_compact_master_csv(path.read_text(encoding="utf-8", errors="ignore"))
        except Exception:  # noqa: BLE001 - fall through to fresh download
            pass
    getter = downloader or _download_master_text
    text = getter()
    if not isinstance(text, str) or not text.strip():
        raise FuturesFeedUnavailable("MASTER_EMPTY", "HDFC Compact master download was empty.")
    rows = parse_compact_master_csv(text)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    except Exception as exc:  # noqa: BLE001 - cache write failure must not break fetch
        logger.warning("Could not write HDFC Compact master cache: %s", type(exc).__name__)
    return rows


def _parse_expiry(value: Any) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _tokened(row: Mapping[str, Any]) -> dict[str, Any] | None:
    if str(row.get("exchange") or "").upper() != HDFC_FUTURES_EXCHANGE:
        return None
    if str(row.get("instrument_name") or "").upper() != HDFC_FUTURES_INSTRUMENT:
        return None
    symbol = str(row.get("trading_symbol") or "").strip().upper()
    token = str(row.get("exchange_token") or "").strip()
    underlying = str(row.get("company_name") or "").strip().upper()
    expiry = _parse_expiry(row.get("expiry"))
    if not symbol or not token or not underlying or expiry is None:
        return None
    try:
        lot_size = int(float(row.get("lot_size") or 0))
    except (TypeError, ValueError):
        lot_size = 0
    return {
        "underlying": underlying,
        "contract_symbol": symbol,
        "token": token,
        "exchange": HDFC_FUTURES_EXCHANGE,
        "series": HDFC_FUTURES_INSTRUMENT,
        "expiry": expiry.isoformat(),
        "lot_size": lot_size,
        "close_price": _finite(row.get("close_price")),
    }


def futures_contracts(rows: Sequence[Mapping[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Return all NFO stock-futures contracts from Compact master rows."""
    out: list[dict[str, Any]] = []
    for raw in rows if rows is not None else load_compact_master():
        item = _tokened(raw)
        if item is not None:
            out.append(item)
    return out


def resolve_futures_contract(
    underlying: str | None = None,
    *,
    contract: str | None = None,
    as_of: Any = None,
    rows: Sequence[Mapping[str, Any]] | None = None,
    max_calendar_days: int = 400,
) -> dict[str, Any]:
    """Resolve one NFO stock-futures contract by trading symbol or underlying.

    With ``contract`` the exact trading symbol is matched (expired contracts in
    the master are allowed).  Otherwise the nearest non-expired expiry on/after
    ``as_of`` is selected; if none is non-expired, the latest expiry is used.
    Far-dated anomalous rows (> ``max_calendar_days`` from ``as_of``) are ignored
    unless explicitly requested via ``contract``.
    """
    contracts = futures_contracts(rows)
    if not contracts:
        raise FuturesFeedUnavailable("MASTER_NO_FUTURES", "No NFO stock-futures contracts found in HDFC master.")
    if contract:
        wanted = str(contract).strip().upper()
        exact = [c for c in contracts if c["contract_symbol"] == wanted]
        if not exact:
            raise FuturesFeedUnavailable(
                "CONTRACT_NOT_FOUND",
                f"HDFC Compact master has no NFO FUTSTK contract {wanted}.",
            )
        return dict(exact[0])
    target = str(underlying or "").strip().upper()
    if not target:
        raise FuturesFeedUnavailable("SYMBOL_REQUIRED", "underlying symbol or contract is required.")
    candidates = [c for c in contracts if c["underlying"] == target]
    if not candidates:
        raise FuturesFeedUnavailable(
            "CONTRACT_NOT_FOUND",
            f"HDFC Compact master has no NFO FUTSTK contract for {target}.",
        )
    as_of_date = _reference_date(as_of)
    sane: list[tuple[dict[str, Any], date]] = []
    for item in candidates:
        expiry = date.fromisoformat(item["expiry"])
        if abs((expiry - as_of_date).days) <= int(max_calendar_days):
            sane.append((item, expiry))
    if not sane:
        sane = [(item, date.fromisoformat(item["expiry"])) for item in candidates]
    valid = sorted((pair for pair in sane if pair[1] >= as_of_date), key=lambda p: (p[1], p[0]["contract_symbol"]))
    if valid:
        return dict(valid[0][0])
    latest = sorted(sane, key=lambda p: (p[1], p[0]["contract_symbol"]), reverse=True)
    return dict(latest[0][0])


# ---------------------------------------------------------------------------
# Candle parsing (HDFC rows include OI)
# ---------------------------------------------------------------------------

def _finite(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        value = value.replace(",", "").strip()
        if not value:
            return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _parse_futures_row(item: Any) -> tuple[float, float, float, float, float, float, float | None] | None:
    """Parse one HDFC row into ``(epoch, o, h, l, c, volume, oi)``.

    Live HDFC rows are ``[open, high, low, close, volume, oi, timestamp, cum_volume]``.
    Dict rows are also accepted for forward compatibility.
    """
    if isinstance(item, dict):
        lowered = {str(k).lower(): v for k, v in item.items()}
        def pick(*keys):
            for key in keys:
                if key in lowered and lowered[key] not in (None, ""):
                    return lowered[key]
            return None
        ts = mi._parse_epoch(pick("timestamp", "time", "datetime", "date", "dt", "ts", "t"))
        o = _finite(pick("open", "o"))
        h = _finite(pick("high", "h"))
        l = _finite(pick("low", "l"))
        c = _finite(pick("close", "c", "ltp", "last_price"))
        v = _finite(pick("volume", "vol", "v", "qty", "quantity"))
        oi = _finite(pick("oi", "open_interest", "openinterest", "open_int"))
        if ts is None or any(x is None for x in (o, h, l, c)):
            return None
        return (ts, float(o), float(h), float(l), float(c), max(0.0, v or 0.0), oi)
    if not isinstance(item, (list, tuple)) or len(item) < 6:
        return None
    nums = [_finite(item[i]) for i in range(5)]
    if any(x is None for x in nums):
        return None
    ts = None
    for value in item[5:]:
        if isinstance(value, str):
            ts = mi._parse_epoch(value)
            if ts is not None:
                break
    if ts is None:
        # Fallback: epoch timestamp may be in the first/other slot.
        ts = mi._parse_epoch(item[0])
        if ts is None:
            return None
    # OI sits between volume and the timestamp string in HDFC's 8-column layout.
    oi = None
    for value in item[5:]:
        if isinstance(value, str) and mi._parse_epoch(value) is not None:
            # Timestamp string found; the numeric value immediately before it is OI.
            idx = list(item).index(value)
            if idx > 4:
                cand = _finite(item[idx - 1])
                if cand is not None and idx >= 5:
                    # Distinguish OI from cumulative volume: OI is normally positive and
                    # sits at index 5 in the documented layout; accept only index 5.
                    if idx - 1 == 5:
                        oi = cand
            break
    o, h, l, c, v = nums
    return (ts, float(o), float(h), float(l), float(c), max(0.0, float(v)), oi)


def _extract_rows(payload: Any) -> list[Any]:
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, dict) and isinstance(data.get("results"), list):
            return data["results"]
        if isinstance(data, list):
            return data
        if isinstance(payload.get("results"), list):
            return payload["results"]
    if isinstance(payload, list):
        return payload
    for lst in mi._collect_lists(payload):
        if any(_parse_futures_row(row) for row in lst[:5]):
            return lst
    return []


def parse_futures_candles(payload: Any) -> list[tuple[float, float, float, float, float, float, float | None]]:
    rows = []
    for item in _extract_rows(payload):
        parsed = _parse_futures_row(item)
        if parsed is not None:
            rows.append(parsed)
    return rows


def _resample_with_oi(
    rows: list[tuple[float, float, float, float, float, float, float | None]],
    minutes: int,
) -> list[tuple[float, float, float, float, float, float, float | None]]:
    """Aggregate 1-minute futures rows into N-minute bars anchored at 09:15 IST."""
    if not rows or minutes <= 1:
        return list(rows)
    ordered = sorted(rows, key=lambda r: r[0])
    buckets: dict[int, dict[str, Any]] = {}
    session_open = 9 * 60 + 15
    for ts, o, h, l, c, v, oi in ordered:
        dt = datetime.fromtimestamp(float(ts), tz=IST)
        mod = dt.hour * 60 + dt.minute - session_open
        bucket_min = session_open if mod < 0 else session_open + (mod // minutes) * minutes
        day_start = datetime(dt.year, dt.month, dt.day, tzinfo=IST)
        bucket_epoch = (day_start + timedelta(minutes=bucket_min)).timestamp()
        key = int(round(bucket_epoch))
        b = buckets.get(key)
        if b is None:
            buckets[key] = {
                "epoch": bucket_epoch, "open": o, "high": h, "low": l, "close": c,
                "volume": v if v and v > 0 else 0.0, "oi": oi,
            }
        else:
            b["high"] = max(b["high"], h)
            b["low"] = min(b["low"], l)
            b["close"] = c
            if v and v > 0:
                b["volume"] += v
            if oi is not None:
                b["oi"] = oi
    return [
        (b["epoch"], b["open"], b["high"], b["low"], b["close"], b["volume"], b["oi"])
        for _, b in sorted(buckets.items())
    ]


def _to_chart_bars(
    rows: list[tuple[float, float, float, float, float, float, float | None]]
) -> list[dict[str, Any]]:
    clean: dict[int, tuple] = {}
    for row in rows or []:
        ts, o, h, l, c, v, oi = row
        if any(x is None for x in (o, h, l, c)) or min(o, h, l, c) <= 0 or h < l:
            continue
        epoch = int(round(float(ts)))
        clean[epoch] = (epoch, float(o), float(h), float(l), float(c), float(v or 0.0), oi)
    bars: list[dict[str, Any]] = []
    for epoch in sorted(clean):
        _, o, h, l, c, v, oi = clean[epoch]
        bar: dict[str, Any] = {
            "time": int(epoch) + IST_OFFSET_SECONDS,
            "open": round(o, 2),
            "high": round(h, 2),
            "low": round(l, 2),
            "close": round(c, 2),
            "volume": int(round(v)),
        }
        if oi is not None:
            bar["oi"] = round(float(oi), 2)
        bars.append(bar)
    return bars


# ---------------------------------------------------------------------------
# Fetch through HDFC Sky MCP
# ---------------------------------------------------------------------------

def _hdfc_connection(connection: Mapping[str, Any] | None = None) -> dict[str, Any]:
    if connection:
        return dict(connection)
    try:
        conns = mb.get_connected_connections()
    except Exception as exc:  # noqa: BLE001
        raise FuturesFeedUnavailable("BROKER_STATE_UNAVAILABLE", str(exc)[:180]) from exc
    conn = conns.get("hdfc-sky")
    if not conn:
        raise FuturesFeedUnavailable("HDFC_NOT_CONNECTED", "HDFC Sky MCP is not connected.")
    return dict(conn)


def fetch_futures_intraday(
    symbol: str | None,
    timeframe: str = "5M",
    *,
    contract: str | None = None,
    now: Any = None,
    days: int | None = None,
    connection: Mapping[str, Any] | None = None,
    master_rows: Sequence[Mapping[str, Any]] | None = None,
    refresh_master: bool = False,
) -> dict[str, Any]:
    """Fetch a stock-futures contract's intraday bars + OI via HDFC Sky MCP.

    ``symbol`` is the underlying (e.g. ``RELIANCE``); pass ``contract`` to pin
    an exact trading symbol (e.g. ``RELIANCE26DECFUT`` from the current master).
    """
    if timeframe not in mi.TIMEFRAME_MINUTES:
        raise ValueError(f"unsupported intraday timeframe: {timeframe!r}")
    rows_master = master_rows
    if rows_master is None:
        rows_master = load_compact_master(refresh=refresh_master)
    resolved = resolve_futures_contract(symbol, contract=contract, as_of=now, rows=rows_master)
    conn = _hdfc_connection(connection)

    end = _reference_date(now)
    lookback = int(days) if days else mi.TIMEFRAME_DAYS[timeframe]
    start = end - timedelta(days=lookback)
    chunks = mi._chunk_ranges(start, end, HDFC_CHUNK_DAYS)
    raw_symbol = resolved["contract_symbol"]
    variants = [raw_symbol]
    encoded = quote(raw_symbol, safe="")
    if encoded != raw_symbol:
        variants.append(encoded)

    rows: list[tuple] = []
    last_error: str | None = None
    for variant in variants:
        rows = []
        for idx, (chunk_start, chunk_end) in enumerate(chunks):
            try:
                _, text = mb.call_readonly_tool(
                    "hdfc-sky",
                    conn,
                    "getCandleData",
                    {
                        "symbol": variant,
                        "exchange": resolved["exchange"],
                        "token": resolved["token"],
                        "chartType": "MINUTE",
                        "series": resolved["series"],
                        "startDate": chunk_start.isoformat(),
                        "endDate": chunk_end.isoformat(),
                    },
                )
            except Exception as exc:  # noqa: BLE001
                code = getattr(exc, "code", None) or type(exc).__name__
                raise FuturesFeedUnavailable(
                    str(code),
                    mi._safe_error(exc),
                ) from exc
            payload = mi._parse_json_text(text)
            if payload is None:
                raise FuturesFeedUnavailable(
                    "HDFC_HISTORY_INVALID",
                    f"HDFC Sky futures candles returned invalid JSON for {raw_symbol}.",
                )
            if isinstance(payload, dict) and payload.get("error"):
                last_error = str(payload.get("error"))[:180]
                break
            rows.extend(parse_futures_candles(payload))
            if idx < len(chunks) - 1:
                time.sleep(HDFC_CHUNK_SLEEP_S)
        if rows:
            break
    if not rows and last_error:
        raise FuturesFeedUnavailable("HDFC_HISTORY_ERROR", last_error)
    if not rows:
        raise FuturesFeedUnavailable(
            "HDFC_HISTORY_EMPTY",
            f"HDFC Sky returned no {timeframe} futures candles for {raw_symbol}.",
        )
    target_min = mi.TIMEFRAME_MINUTES[timeframe]
    if target_min > 1:
        rows = _resample_with_oi(rows, target_min)
    bars = _to_chart_bars(rows)
    if not bars:
        raise FuturesFeedUnavailable(
            "HDFC_HISTORY_EMPTY",
            f"HDFC Sky futures bars were invalid after validation for {raw_symbol}.",
        )
    has_oi = any("oi" in b and b.get("oi") is not None for b in bars)
    return {
        "provider": "hdfc-sky",
        "provider_label": mb.PROVIDER_LABELS.get("hdfc-sky", "HDFC Sky MCP"),
        "contract": resolved,
        "timeframe": timeframe,
        "instrument": "futures",
        "has_oi": has_oi,
        "bars": bars,
        "attempts": [{"provider": "hdfc-sky", "ok": True, "bars": len(bars), "contract": raw_symbol}],
    }
