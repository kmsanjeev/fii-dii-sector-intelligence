"""Cached NSE MCP cash-equity quotes for Trade Desk plan cards and paper marks.

Source of truth is NSE's official public MCP ``cm-market`` server (the same
source family used by the live index marquee): ``cm_get_equity_stocks``
prefix-filtered snapshots.  No Yahoo/yfinance fallback is used here.

Freshness policy:
* Quotes are cached for a short TTL (``QUOTE_TTL_SECONDS``) and served
  immediately while a background refresh runs (stale-while-revalidate) so the
  frontend's 10s poll never waits on NSE MCP's cold session handshake.
* The first request for a symbol set fetches synchronously once; later
  requests are non-blocking until the cache is older than ``MAX_STALE_SECONDS``.
* ``market_open`` is True only inside NSE equity hours (Mon-Fri 09:15-15:30 IST)
  AND when the returned quotes belong to the current IST session date.  On a
  weekday holiday the MCP payload is from the previous session, so the UI can
  show the honest red "market closed" dot instead of a green live dot.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Any, Mapping, Sequence

from engines.rsi_cross.nse_mcp import IST, NseMcpError, fetch_nse_mcp_stock_quotes
from backend.services.live_indices import is_nse_live_market_hours

LOG = logging.getLogger("backend.services.nse_stock_quotes")

QUOTE_TTL_SECONDS = 8.0
MAX_STALE_SECONDS = 120.0
FETCH_TIMEOUT_SECONDS = 30.0

_LOCK = threading.RLock()
_CACHE: dict[str, Any] = {
    "fetched_at": 0.0,
    "quotes": {},
    "updated_at": "",
    "warnings": [],
}
_INFLIGHT: set[tuple[str, ...]] = set()


def reset_cache() -> None:
    """Clear the in-memory quote cache (used by tests)."""
    with _LOCK:
        _CACHE.update({"fetched_at": 0.0, "quotes": {}, "updated_at": "", "warnings": []})
        _INFLIGHT.clear()


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _clean_symbols(symbols: Sequence[str]) -> list[str]:
    return sorted({str(s).strip().upper() for s in symbols if str(s).strip()})


def _fmt_ist(epoch: float) -> str:
    if not epoch:
        return "—"
    return datetime.fromtimestamp(float(epoch), IST).strftime("%d %b %Y, %H:%M:%S IST")


def _fetch_and_store(symbols: Sequence[str]) -> dict[str, Any]:
    cleaned = _clean_symbols(symbols)
    key = tuple(cleaned)
    warnings: list[str] = []
    quotes: dict[str, dict[str, Any]] = {}
    updated_at = ""
    try:
        quotes, updated_at = fetch_nse_mcp_stock_quotes(cleaned, timeout_s=FETCH_TIMEOUT_SECONDS)
    except NseMcpError as exc:
        warnings.append(str(exc))
        LOG.warning("NSE MCP stock quotes unavailable for %s: %s", cleaned, exc)
    except Exception as exc:  # noqa: BLE001 - network failures must degrade safely
        warnings.append(f"NSE MCP stock quotes request failed ({type(exc).__name__}).")
        LOG.warning("NSE MCP stock quotes request failed: %s", exc)
    with _LOCK:
        _INFLIGHT.discard(key)
        if quotes:
            _CACHE.update(
                {
                    "fetched_at": time.time(),
                    "quotes": dict(quotes),
                    "updated_at": str(updated_at or ""),
                    "warnings": [],
                }
            )
        else:
            _CACHE["warnings"] = list(warnings)
    return {
        "quotes": quotes,
        "updated_at": str(updated_at or ""),
        "warnings": warnings,
    }


def _spawn_refresh(symbols: Sequence[str]) -> None:
    cleaned = tuple(_clean_symbols(symbols))
    if not cleaned:
        return
    with _LOCK:
        if cleaned in _INFLIGHT:
            return
        _INFLIGHT.add(cleaned)
    thread = threading.Thread(
        target=_fetch_and_store,
        args=(cleaned,),
        name="nse-stock-quotes-refresh",
        daemon=True,
    )
    thread.start()


def _market_state(quotes: Mapping[str, Mapping[str, Any]], now_ist: datetime) -> bool:
    clock_open = is_nse_live_market_hours(now_ist)
    if not clock_open:
        return False
    today = now_ist.date().isoformat()
    dates = {
        str(q.get("quote_date"))
        for q in quotes.values()
        if isinstance(q, Mapping) and q.get("quote_date")
    }
    if dates and today not in dates:
        # Weekday exchange holiday: MCP still carries the previous session.
        return False
    return True


def _build_response(
    symbols: Sequence[str],
    cached_quotes: Mapping[str, Mapping[str, Any]],
    *,
    fetched_at: float,
    updated_at: str,
    warnings: Sequence[str],
    refreshing: bool,
) -> dict[str, Any]:
    now_ist = datetime.now(IST)
    market_open = _market_state(cached_quotes, now_ist)
    today = now_ist.date().isoformat()
    items: dict[str, dict[str, Any]] = {}
    for symbol in symbols:
        raw = cached_quotes.get(symbol)
        if not isinstance(raw, Mapping):
            continue
        price = _finite(raw.get("ltp"))
        if price is None or price <= 0:
            continue
        quote_date = str(raw.get("quote_date") or "") or None
        stale = bool(raw.get("stale"))
        live = bool(market_open and not stale and (quote_date == today if quote_date else True))
        items[symbol] = {
            "price": round(price, 2),
            "source": "nse_mcp",
            "provider_source": str(raw.get("source") or "NSE MCP cm-market"),
            "change_pct": round(_finite(raw.get("change_pct")) or 0.0, 2),
            "quote_date": quote_date,
            "quote_time": str(raw.get("quote_time") or "") or None,
            "timestamp": str(raw.get("timestamp_display") or "") or None,
            "stale": stale or not live,
            "live": live,
            "market_open": market_open,
        }
    all_warnings = list(warnings)
    if refreshing:
        all_warnings.append("Refreshing NSE MCP quotes in background.")
    return {
        "quotes": items,
        "market_open": market_open,
        "status": "live" if market_open else "closed",
        "fetched_at": _fmt_ist(fetched_at),
        "fetched_at_epoch": fetched_at,
        "updated_at": updated_at,
        "warnings": all_warnings,
    }


def get_nse_stock_quotes(
    symbols: Sequence[str], *, force: bool = False, background_if_cold: bool = False
) -> dict[str, Any]:
    """Return NSE MCP quotes for ``symbols`` with cache metadata + market status.

    ``background_if_cold=True`` is used by the polling card endpoint: if the
    cache does not cover the symbols it spawns a refresh and returns whatever
    is cached (often nothing on the very first poll) instead of blocking the
    HTTP request on NSE MCP's cold session handshake (~15-25s).
    """
    cleaned = _clean_symbols(symbols)
    if not cleaned:
        return {
            "quotes": {},
            "market_open": False,
            "status": "closed",
            "fetched_at": "—",
            "fetched_at_epoch": 0.0,
            "updated_at": "",
            "warnings": [],
        }
    now = time.time()
    with _LOCK:
        cached = dict(_CACHE)
        cached_quotes = dict(cached.get("quotes") or {})
        age = now - float(cached.get("fetched_at") or 0.0)
        have_all = all(symbol in cached_quotes for symbol in cleaned)
        if not force and have_all and age < QUOTE_TTL_SECONDS:
            return _build_response(
                cleaned,
                cached_quotes,
                fetched_at=float(cached.get("fetched_at") or 0.0),
                updated_at=str(cached.get("updated_at") or ""),
                warnings=list(cached.get("warnings") or []),
                refreshing=False,
            )
        all_symbols = sorted(set(cleaned) | set(cached_quotes))
        if not force and have_all and age < MAX_STALE_SECONDS:
            _spawn_refresh(all_symbols)
            return _build_response(
                cleaned,
                cached_quotes,
                fetched_at=float(cached.get("fetched_at") or 0.0),
                updated_at=str(cached.get("updated_at") or ""),
                warnings=list(cached.get("warnings") or []),
                refreshing=True,
            )
        if not force and background_if_cold:
            _spawn_refresh(all_symbols)
            warming = list(cached.get("warnings") or [])
            if not cached_quotes:
                warming.append("Fetching NSE MCP live quotes in background.")
            return _build_response(
                cleaned,
                cached_quotes,
                fetched_at=float(cached.get("fetched_at") or 0.0),
                updated_at=str(cached.get("updated_at") or ""),
                warnings=warming,
                refreshing=bool(cached_quotes),
            )

    # Cold cache (or explicit force): fetch synchronously once.
    fetched = _fetch_and_store(all_symbols)
    with _LOCK:
        current_quotes = dict(_CACHE.get("quotes") or {})
        fetched_at = float(_CACHE.get("fetched_at") or 0.0)
        updated_at = str(_CACHE.get("updated_at") or "")
        cache_warnings = list(_CACHE.get("warnings") or [])
    if not current_quotes and fetched["quotes"]:
        current_quotes = dict(fetched["quotes"])
    return _build_response(
        cleaned,
        current_quotes,
        fetched_at=fetched_at,
        updated_at=updated_at,
        warnings=fetched["warnings"] or cache_warnings,
        refreshing=False,
    )
