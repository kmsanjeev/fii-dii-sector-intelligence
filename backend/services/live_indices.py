"""Live NSE index quotes for the platform marquee ticker.

Policy
------
* Live quotes are only fetched during the normal NSE equity session
  (Monday-Friday 09:15-15:30 IST).  Outside that window the stored 30D
  ``index_momentum`` snapshot remains the ticker source.
* The upstream quote timestamp must belong to the current IST date.  On an
  exchange holiday a weekday clock window still passes, but the payload is
  from the previous session, so the ticker keeps the 30D snapshot instead of
  mislabelling yesterday's close as live.
* Source order: NSE public ``allIndices`` feed (one request covers every key
  index) -> NSE official MCP ``cm_get_index_quote`` fallback -> last-good live
  snapshot marked stale for a bounded outage window -> static 30D snapshot.
* Refreshes run in a daemon thread and the endpoint returns immediately with
  the cached/static snapshot.  NSE's first request on a fresh TCP session can
  take ~20s (anti-bot handshake); later requests reuse the keep-alive session
  and take ~0.1s.  A background refresh keeps the HTTP endpoint inside the
  frontend's 15s timeout on cold start and during upstream slowness.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime
from typing import Any, Callable, Mapping, Sequence

import requests

from engines.rsi_cross.nse_mcp import IST, fetch_nse_mcp_index_quotes

LOG = logging.getLogger("backend.services.live_indices")

KEY_INDICES: tuple[str, ...] = (
    "NIFTY 50",
    "NIFTY BANK",
    "NIFTY IT",
    "NIFTY PHARMA",
    "NIFTY AUTO",
    "NIFTY FMCG",
    "NIFTY REALTY",
    "NIFTY METAL",
    "NIFTY MIDCAP 150",
    "NIFTY SMALLCAP 100",
    "NIFTY NEXT 50",
    "NIFTY INFRASTRUCTURE",
    "NIFTY MIDCAP 50",
)

NSE_ALL_INDICES_URL = "https://www.nseindia.com/api/allIndices"
NSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}
NSE_REQUEST_TIMEOUT: tuple[float, float] = (5.0, 30.0)
MCP_FALLBACK_TIMEOUT_SECONDS = 60.0

MARKET_OPEN_MINUTE = 9 * 60 + 15   # 09:15 IST
MARKET_CLOSE_MINUTE = 15 * 60 + 30  # 15:30 IST
CACHE_TTL_SECONDS = 1.0
HOLIDAY_CACHE_TTL_SECONDS = 300.0
FAILURE_RETRY_SECONDS = 10.0
STALE_MAX_AGE_SECONDS = 600.0
LIVE_REFRESH_SECONDS = 1
REFRESH_WAIT_SECONDS = 0.8

_NSE_SESSION = requests.Session()
_NSE_SESSION.headers.update(NSE_HEADERS)
_NSE_SESSION_LOCK = threading.Lock()


def _finite_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _rounded(value: Any, decimals: int = 2) -> float | None:
    number = _finite_float(value)
    return round(number, decimals) if number is not None else None


def _clean_name(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).upper()


def parse_nse_timestamp(value: Any) -> datetime | None:
    """Parse NSE's IST timestamp formats into an aware IST datetime."""
    text = str(value or "").strip()
    if not text:
        return None
    cleaned = re.sub(r"\s+IST$", "", text, flags=re.IGNORECASE).strip()
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M"):
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=IST)
    return parsed.astimezone(IST)


def _format_epoch_ist(epoch: float) -> str:
    return datetime.fromtimestamp(float(epoch), IST).strftime("%d %b %Y, %H:%M:%S IST")


def _format_now_ist(now: datetime) -> str:
    return now.astimezone(IST).strftime("%d %b %Y, %H:%M:%S IST")


def _as_ist(now: datetime) -> datetime:
    if now.tzinfo is None:
        now = now.replace(tzinfo=IST)
    return now.astimezone(IST)


def _age_text(seconds: float) -> str:
    minutes = max(0, int(seconds // 60))
    if minutes < 1:
        return "just now"
    if minutes < 120:
        return f"{minutes} min"
    return f"{minutes // 60} h"


def _describe_error(exc: Exception) -> str:
    text = str(exc).strip() or type(exc).__name__
    return text[:160]


def fetch_nse_all_indices_payload(
    timeout: tuple[float, float] = NSE_REQUEST_TIMEOUT,
) -> dict[str, Any]:
    """Fetch NSE's public all-indices JSON (single request for all 13 indices).

    The module-level ``requests.Session`` is kept alive so subsequent refreshes
    reuse NSE's keep-alive connection (~0.1s instead of a ~17-20s cold handshake).
    """
    with _NSE_SESSION_LOCK:
        def _request() -> requests.Response:
            # Cache-busting query param + no-cache headers are required: a bare
            # keep-alive request can keep returning the same minute-stale snapshot
            # even though the server timestamp is old.
            return _NSE_SESSION.get(
                NSE_ALL_INDICES_URL,
                params={"_": int(time.time() * 1000)},
                headers={
                    "Referer": "https://www.nseindia.com/market-data/live-market-indices",
                    "Accept": "application/json, text/plain, */*",
                    "Cache-Control": "no-cache",
                    "Pragma": "no-cache",
                },
                timeout=timeout,
            )

        response = _request()
        if response.status_code in (401, 403, 419):
            _NSE_SESSION.cookies.clear()
            response = _request()
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("NSE allIndices response was not a JSON object.")
    if not isinstance(payload.get("data"), list) or not payload["data"]:
        raise ValueError("NSE allIndices response contained no index rows.")
    return payload


def normalize_all_indices_payload(
    payload: Mapping[str, Any], names: Sequence[str] = KEY_INDICES
) -> tuple[dict[str, dict[str, Any]], str, datetime | None]:
    """Extract normalized live quotes for ``names`` from an allIndices payload."""
    rows = payload.get("data") if isinstance(payload, Mapping) else None
    if not isinstance(rows, list):
        raise ValueError("NSE allIndices response contained no index rows.")
    wanted = {_clean_name(name): str(name) for name in names}
    by_name: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        for key in (_clean_name(row.get("index")), _clean_name(row.get("indexSymbol"))):
            if key in wanted and key not in by_name:
                by_name[key] = row

    as_of = str(payload.get("timestamp") or "").strip()
    session_dt = parse_nse_timestamp(as_of)
    quotes: dict[str, dict[str, Any]] = {}
    for raw_name in names:
        name = str(raw_name)
        row = by_name.get(_clean_name(name))
        if row is None:
            continue
        last = _finite_float(row.get("last"))
        if last is None or last <= 0:
            continue
        prev_close = _finite_float(row.get("previousClose"))
        prev_close = prev_close if prev_close and prev_close > 0 else None
        change = _finite_float(row.get("variation"))
        if change is None:
            change = last - prev_close if prev_close is not None else 0.0
        change_pct = _finite_float(row.get("percentChange"))
        if change_pct is None and prev_close:
            change_pct = (change / prev_close) * 100.0
        quotes[name] = {
            "name": name,
            "price": round(last, 2),
            "change": round(change or 0.0, 2),
            "change_pct": round(change_pct or 0.0, 2),
            "prev_close": round(prev_close, 2) if prev_close is not None else None,
            "open": _rounded(row.get("open")),
            "high": _rounded(row.get("high")),
            "low": _rounded(row.get("low")),
            "timestamp": as_of,
            "source": "nse_all_indices",
        }
    return quotes, as_of, session_dt


def is_nse_live_market_hours(now: datetime) -> bool:
    """Normal NSE equity session: Mon-Fri 09:15-15:30 IST (holidays handled upstream)."""
    now_ist = _as_ist(now)
    minutes = now_ist.hour * 60 + now_ist.minute
    return 0 <= now_ist.weekday() <= 4 and MARKET_OPEN_MINUTE <= minutes <= MARKET_CLOSE_MINUTE


class LiveIndicesService:
    """Cache live index quotes and fall back to the static 30D snapshot."""

    def __init__(
        self,
        *,
        all_indices_fetcher: Callable[[], Mapping[str, Any]] | None = None,
        mcp_fetcher: Callable[[Sequence[str]], dict[str, dict[str, Any]]] | None = None,
        clock: Callable[[], datetime] | None = None,
        cache_ttl: float = CACHE_TTL_SECONDS,
        holiday_cache_ttl: float = HOLIDAY_CACHE_TTL_SECONDS,
        failure_retry_seconds: float = FAILURE_RETRY_SECONDS,
        stale_max_age: float = STALE_MAX_AGE_SECONDS,
        refresh_seconds: int = LIVE_REFRESH_SECONDS,
        refresh_wait_seconds: float = REFRESH_WAIT_SECONDS,
    ) -> None:
        self._all_indices_fetcher = all_indices_fetcher or fetch_nse_all_indices_payload
        self._mcp_fetcher = mcp_fetcher or (
            lambda names: fetch_nse_mcp_index_quotes(names, timeout_s=MCP_FALLBACK_TIMEOUT_SECONDS)
        )
        self._clock = clock or (lambda: datetime.now(IST))
        self.cache_ttl = max(1.0, float(cache_ttl))
        self.holiday_cache_ttl = max(self.cache_ttl, float(holiday_cache_ttl))
        self.failure_retry_seconds = max(0.0, float(failure_retry_seconds))
        self.stale_max_age = max(self.cache_ttl, float(stale_max_age))
        self.refresh_seconds = max(1, int(refresh_seconds))
        self.refresh_wait_seconds = max(0.0, float(refresh_wait_seconds))
        self._cond = threading.Condition(threading.RLock())
        self._cache: dict[str, Any] | None = None
        self._refresh_in_flight = False

    # ------------------------------ upstream fetch
    def _fetch_live(
        self,
    ) -> tuple[dict[str, dict[str, Any]], str | None, str, list[str]]:
        warnings: list[str] = []
        quotes: dict[str, dict[str, Any]] = {}
        source: str | None = None
        as_of = ""

        try:
            payload = self._all_indices_fetcher()
            primary, primary_ts, _ = normalize_all_indices_payload(payload, KEY_INDICES)
            if not primary:
                raise ValueError("NSE allIndices returned no matching key index quotes.")
            quotes.update(primary)
            as_of = primary_ts
            source = "nse_all_indices"
        except Exception as exc:  # noqa: BLE001 - fall back to MCP/static
            message = _describe_error(exc)
            warnings.append(f"NSE allIndices live indices unavailable ({message}).")
            LOG.warning("NSE allIndices live index fetch failed: %s", exc)

        missing = [name for name in KEY_INDICES if name not in quotes]
        if missing:
            try:
                fallback = self._mcp_fetcher(missing)
                if not isinstance(fallback, dict):
                    raise ValueError("NSE MCP index fallback returned an invalid payload.")
                accepted: dict[str, dict[str, Any]] = {}
                for name in missing:
                    quote = fallback.get(name)
                    if not isinstance(quote, dict):
                        continue
                    price = _finite_float(quote.get("price"))
                    if price is None or price <= 0:
                        continue
                    normalized = dict(quote)
                    normalized["name"] = name
                    normalized["price"] = round(price, 2)
                    normalized["change"] = round(_finite_float(quote.get("change")) or 0.0, 2)
                    normalized["change_pct"] = round(_finite_float(quote.get("change_pct")) or 0.0, 2)
                    normalized["source"] = str(quote.get("source") or "nse_mcp")
                    accepted[name] = normalized
                if not accepted:
                    raise ValueError("NSE MCP returned no matching index quotes.")
                quotes.update(accepted)
                if source is None:
                    source = "nse_mcp"
                    as_of = next(
                        (str(q.get("timestamp") or "") for q in accepted.values() if q.get("timestamp")),
                        "",
                    )
                    warnings.append(
                        "NSE allIndices unavailable; using NSE MCP index quotes "
                        f"({len(accepted)}/{len(KEY_INDICES)} indices)."
                    )
                else:
                    source = "nse_all_indices+nse_mcp"
                    warnings.append(
                        f"NSE allIndices omitted {len(accepted)} index(es); filled from NSE MCP."
                    )
            except Exception as exc:  # noqa: BLE001 - keep partial/static fallback
                message = _describe_error(exc)
                warnings.append(f"NSE MCP live index fallback unavailable ({message}).")
                LOG.warning("NSE MCP live index fallback failed: %s", exc)

        return quotes, source, as_of, warnings

    def _session_datetime(self, as_of: str, quotes: Mapping[str, Mapping[str, Any]]) -> datetime | None:
        parsed = parse_nse_timestamp(as_of)
        if parsed is not None:
            return parsed
        for quote in quotes.values():
            parsed = parse_nse_timestamp(quote.get("timestamp"))
            if parsed is not None:
                return parsed
        return None

    def _fetch_entry(self, now: datetime) -> dict[str, Any]:
        """Fetch upstream and build a new cache entry (runs off the request thread)."""
        completion_now = _as_ist(self._clock())
        now_ts = completion_now.timestamp()
        with self._cond:
            previous = self._cache

        quotes, source, as_of, warnings = self._fetch_live()
        if quotes:
            session_dt = self._session_datetime(as_of, quotes)
            holiday = session_dt is not None and session_dt.date() != completion_now.date()
            if holiday:
                label = as_of or session_dt.strftime("%d-%b-%Y %H:%M")
                holiday_warnings = list(warnings) + [
                    f"NSE index quotes are from {label}, not today's IST session; showing 30D snapshot."
                ]
                return {
                    "quotes": {},
                    "source": "index_momentum",
                    "as_of": as_of or None,
                    "fetched_at_epoch": now_ts,
                    "expires_at_epoch": now_ts + self.holiday_cache_ttl,
                    "holiday": True,
                    "stale": False,
                    "warnings": holiday_warnings,
                    "session_date": session_dt.date().isoformat(),
                }
            return {
                "quotes": quotes,
                "source": source or "nse_all_indices",
                "as_of": as_of or None,
                "fetched_at_epoch": now_ts,
                "expires_at_epoch": now_ts + self.cache_ttl,
                "holiday": False,
                "stale": False,
                "warnings": list(warnings),
                "session_date": session_dt.date().isoformat() if session_dt is not None else None,
            }

        if previous and previous.get("quotes") and not previous.get("holiday"):
            age = max(0.0, now_ts - float(previous.get("fetched_at_epoch") or 0.0))
            if age <= self.stale_max_age:
                stale = dict(previous)
                stale["stale"] = True
                stale["expires_at_epoch"] = now_ts + self.failure_retry_seconds
                stale["warnings"] = list(warnings) + [
                    f"Showing last fetched live index quotes ({_age_text(age)} old)."
                ]
                return stale

        return {
            "quotes": {},
            "source": "index_momentum",
            "as_of": None,
            "fetched_at_epoch": now_ts,
            "expires_at_epoch": now_ts + max(self.failure_retry_seconds, 1.0),
            "holiday": False,
            "stale": False,
            "warnings": list(warnings),
            "session_date": None,
        }

    def _refresh_worker(self, now: datetime) -> None:
        entry: dict[str, Any] | None = None
        try:
            entry = self._fetch_entry(now)
        except Exception:  # noqa: BLE001 - a worker crash must not wedge refreshes
            LOG.exception("Unexpected live index refresh failure")
        finally:
            with self._cond:
                if entry is not None:
                    self._cache = entry
                self._refresh_in_flight = False
                self._cond.notify_all()

    def _get_live(self, now: datetime) -> dict[str, Any] | None:
        """Kick a background refresh when needed and wait briefly for fast refreshes."""
        now_ts = now.timestamp()
        with self._cond:
            cached = self._cache
            expired = cached is None or now_ts >= float(cached.get("expires_at_epoch") or 0.0)
            started_here = False
            if expired and not self._refresh_in_flight:
                self._refresh_in_flight = True
                started_here = True
                threading.Thread(
                    target=self._refresh_worker,
                    args=(now,),
                    name="live-indices-refresh",
                    daemon=True,
                ).start()
            # Wait for a fast refresh on the first call or when refreshing behind
            # cached live data. If a slow cold fetch is already in flight, serve
            # the static snapshot immediately instead of blocking every 1s poll.
            should_wait = (
                self._refresh_in_flight
                and self.refresh_wait_seconds > 0
                and (started_here or cached is not None)
            )
            if should_wait:
                deadline = time.monotonic() + self.refresh_wait_seconds
                while self._refresh_in_flight:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    self._cond.wait(timeout=remaining)
            return self._cache

    # ------------------------------ response building
    def _response(
        self,
        items: list[dict[str, Any]],
        *,
        mode: str,
        market_open: bool,
        source: str,
        as_of: str | None,
        fetched_at_ist: str,
        stale: bool,
        fallback: bool,
        warnings: list[str],
    ) -> dict[str, Any]:
        return {
            "indices": items,
            "count": len(items),
            "mode": mode,
            "market_open": market_open,
            "source": source,
            "as_of": as_of,
            "fetched_at_ist": fetched_at_ist,
            "stale": stale,
            "fallback": fallback,
            "refresh_seconds": self.refresh_seconds,
            "warnings": warnings,
        }

    def _static_response(
        self,
        static_indices: Sequence[Mapping[str, Any]],
        now: datetime,
        *,
        market_open: bool,
        fallback: bool,
        warnings: list[str],
    ) -> dict[str, Any]:
        items = [dict(item) for item in static_indices]
        return self._response(
            items,
            mode="static",
            market_open=market_open,
            source="index_momentum",
            as_of=None,
            fetched_at_ist=_format_now_ist(now),
            stale=False,
            fallback=fallback,
            warnings=list(warnings),
        )

    def snapshot(self, static_indices: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Return live index quotes during market hours, otherwise the 30D snapshot."""
        now = _as_ist(self._clock())
        if not is_nse_live_market_hours(now):
            return self._static_response(
                static_indices, now, market_open=False, fallback=False, warnings=[]
            )

        live = self._get_live(now) or {}
        if live.get("holiday"):
            return self._static_response(
                static_indices,
                now,
                market_open=False,
                fallback=True,
                warnings=list(live.get("warnings") or []),
            )

        quotes: dict[str, dict[str, Any]] = live.get("quotes") or {}
        if not quotes:
            warnings = list(live.get("warnings") or [])
            if not warnings:
                warnings = ["Live NSE index quotes are being fetched; showing 30D snapshot temporarily."]
            return self._static_response(
                static_indices,
                now,
                market_open=True,
                fallback=True,
                warnings=warnings,
            )

        age = max(0.0, now.timestamp() - float(live.get("fetched_at_epoch") or 0.0))
        if age > self.stale_max_age:
            warnings = list(live.get("warnings") or []) + [
                f"Live index quotes are older than {_age_text(self.stale_max_age)}; showing 30D snapshot."
            ]
            return self._static_response(
                static_indices,
                now,
                market_open=True,
                fallback=True,
                warnings=warnings,
            )

        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        for base in static_indices:
            item = dict(base)
            name = str(item.get("name") or "")
            quote = quotes.get(name)
            if quote is not None:
                item["live_price"] = quote["price"]
                item["live_change"] = quote["change"]
                item["live_change_pct"] = quote["change_pct"]
                item["live_prev_close"] = quote.get("prev_close")
                item["live_timestamp"] = quote.get("timestamp") or None
                item["live_source"] = quote.get("source") or live.get("source")
                seen.add(name)
            items.append(item)

        # Static snapshot can be temporarily missing; live quotes should still render.
        for name in KEY_INDICES:
            quote = quotes.get(name)
            if name in seen or quote is None:
                continue
            items.append(
                {
                    "name": name,
                    "ret_30d": 0.0,
                    "ret_365d": 0.0,
                    "momentum_score": 0.0,
                    "live_price": quote["price"],
                    "live_change": quote["change"],
                    "live_change_pct": quote["change_pct"],
                    "live_prev_close": quote.get("prev_close"),
                    "live_timestamp": quote.get("timestamp") or None,
                    "live_source": quote.get("source") or live.get("source"),
                }
            )

        fetched_epoch = float(live.get("fetched_at_epoch") or now.timestamp())
        stale = bool(live.get("stale")) or age > max(60.0, self.cache_ttl * 4.0)
        warnings = list(live.get("warnings") or [])
        if stale and age > max(60.0, self.cache_ttl * 4.0):
            warnings.append(
                f"Live index quotes last refreshed {_age_text(age)} ago; refreshing in background."
            )
        return self._response(
            items,
            mode="live",
            market_open=True,
            source=str(live.get("source") or "nse_all_indices"),
            as_of=live.get("as_of"),
            fetched_at_ist=_format_epoch_ist(fetched_epoch),
            stale=stale,
            fallback=False,
            warnings=warnings,
        )


_SERVICE_LOCK = threading.Lock()
_SERVICE: LiveIndicesService | None = None


def get_live_indices_service() -> LiveIndicesService:
    global _SERVICE
    with _SERVICE_LOCK:
        if _SERVICE is None:
            _SERVICE = LiveIndicesService()
        return _SERVICE
