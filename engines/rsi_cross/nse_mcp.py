"""Live NSE cash-market data via NSE's official public MCP servers (read-only).

Two official Streamable-HTTP endpoints are used; neither requires login or an API key:

* cm-market  ``https://mcp.nseindia.in/cmmkt/mcp``        live quotes (delayed ~1-3 minutes)
* bhavcopy   ``https://mcp.nseindia.in/bhavcopy/cm/mcp``  end-of-day daily cash history (~5 years)
  and official NSE index history/snapshot tools (``get_index_history``,
  ``get_index_snapshot``, ``get_index_performance``).

NSE MCP does **not** expose futures/options or historical intraday candles.  This module
therefore builds live-updating 1D / 1W / 1M cash candles by merging today's live quote into
daily bhavcopy history.  It only reads market data; it has no broker/order capability and
never writes to the repository data directory (history cache lives under
``cfg.RSI_CROSS_NSE_MCP_CACHE_DIR`` via the caller-supplied cache directory).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from .indicators import (
    Bar,
    _chart_legend,
    _float,
    _format_volume,
    _parse_date,
    build_chart_payload,
    build_chart_svg,
    compute_indicators,
    last_cross_info,
)

LOG = logging.getLogger("engines.rsi_cross.nse_mcp")

# India Standard Time has no DST; a fixed offset avoids needing tzdata on Windows.
IST = timezone(timedelta(hours=5, minutes=30))
LIVE_TIMEFRAMES = ("1D", "1W", "1M")
TIMEFRAME_LABELS = {"1D": "Daily", "1W": "Weekly", "1M": "Monthly"}
LIVE_ENDPOINT = "https://mcp.nseindia.in/cmmkt/mcp"
BHAVCOPY_ENDPOINT = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
_SYMBOL_RE = re.compile(r"^[A-Z0-9&_-]{1,30}$")


class NseMcpError(RuntimeError):
    """User-presentable error from the NSE MCP live/history integration."""


def normalize_live_timeframe(value: str | None) -> str:
    text = str(value or "").strip().upper()
    return text if text in LIVE_TIMEFRAMES else "1D"


def live_timeframe_label(timeframe: str) -> str:
    return TIMEFRAME_LABELS.get(normalize_live_timeframe(timeframe), "Daily")


def clean_symbol(symbol: str) -> str:
    text = str(symbol or "").strip().upper()
    if not _SYMBOL_RE.match(text):
        raise NseMcpError("Invalid NSE symbol.")
    return text


# ---------------------------------------------------------------------------
# Low-level MCP transport (official public endpoints, no auth headers)
# ---------------------------------------------------------------------------
def _text_of(result: Any) -> str:
    content = getattr(result, "content", None) or []
    return "\n".join(getattr(chunk, "text", "") for chunk in content if getattr(chunk, "text", None))


def _import_mcp():
    try:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise NseMcpError(
            "The 'mcp' package is not installed; install requirements.txt to enable NSE MCP live data."
        ) from exc
    return ClientSession, streamablehttp_client


async def _fetch_quote_async(symbol: str, timeout_s: float) -> dict[str, Any]:
    ClientSession, streamablehttp_client = _import_mcp()

    async def _run() -> Any:
        async with streamablehttp_client(LIVE_ENDPOINT, terminate_on_close=False) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await session.call_tool("cm_get_stock_quote", {"symbol": symbol})

    result = await asyncio.wait_for(_run(), timeout=timeout_s)
    text = _text_of(result)
    if getattr(result, "isError", False):
        raise NseMcpError(f"NSE live quote error for {symbol}: {(text[:180] or 'unknown error')}")
    try:
        payload = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise NseMcpError("NSE live quote returned an invalid response.") from exc
    return payload if isinstance(payload, dict) else {}


async def _fetch_bulk_quotes_async(
    symbols: Sequence[str], timeout_s: float
) -> tuple[dict[str, dict[str, Any]], str]:
    """Fetch live cash quotes for many symbols using prefix-filtered equity snapshots.

    ``cm_get_equity_stocks`` returns up to 500 stocks per call, so one call per first
    letter of the requested universe (22 calls for the 122-symbol universe) covers all
    symbols on a single MCP session.
    """
    ClientSession, streamablehttp_client = _import_mcp()
    wanted = {str(s).upper() for s in symbols if s}
    prefixes = sorted({s[0] for s in wanted})

    async def _run() -> tuple[dict[str, dict[str, Any]], str]:
        found: dict[str, dict[str, Any]] = {}
        updated_at = ""
        async with streamablehttp_client(LIVE_ENDPOINT, terminate_on_close=False) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                for prefix in prefixes:
                    res = await session.call_tool(
                        "cm_get_equity_stocks", {"limit": 500, "symbolFilter": prefix}
                    )
                    text = _text_of(res)
                    try:
                        payload = json.loads(text)
                    except (TypeError, ValueError) as exc:
                        raise NseMcpError("NSE live equity snapshot returned an invalid response.") from exc
                    if getattr(res, "isError", False) or not isinstance(payload, dict) or payload.get("error"):
                        error = payload.get("error") if isinstance(payload, dict) else text
                        raise NseMcpError(
                            f"NSE live equity snapshot error for prefix {prefix}: {str(error)[:180] or 'unknown error'}"
                        )
                    updated_at = str(payload.get("updatedAt") or updated_at)
                    for stock in payload.get("stocks") or []:
                        if not isinstance(stock, dict):
                            continue
                        symbol = str(stock.get("symbol") or "").upper()
                        if symbol not in wanted:
                            continue
                        try:
                            found[symbol] = _normalize_stock(stock, payload, symbol)
                        except NseMcpError:
                            continue
        return found, updated_at

    return await asyncio.wait_for(_run(), timeout=timeout_s)


async def _fetch_cash_histories_async(
    symbols: Sequence[str], timeout_s: float, workers: int = 6
) -> tuple[dict[str, list[Bar]], dict[str, str]]:
    """Fetch ~3 months of daily cash bars for many symbols using parallel MCP sessions."""
    ClientSession, streamablehttp_client = _import_mcp()
    clean = [str(s).upper() for s in symbols]
    worker_count = max(1, min(int(workers), len(clean)))
    chunks = [clean[i::worker_count] for i in range(worker_count)]

    async def run_chunk(chunk: Sequence[str]) -> tuple[dict[str, list[Bar]], dict[str, str]]:
        found: dict[str, list[Bar]] = {}
        errors: dict[str, str] = {}
        async with streamablehttp_client(BHAVCOPY_ENDPOINT, terminate_on_close=False) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                for symbol in chunk:
                    try:
                        res = await session.call_tool(
                            "get_stock_history", {"symbol": symbol, "months": 3, "endDate": "today"}
                        )
                        text = _text_of(res)
                        try:
                            payload = json.loads(text)
                        except (TypeError, ValueError):
                            errors[symbol] = "invalid response"
                            continue
                        if getattr(res, "isError", False) or not isinstance(payload, dict) or payload.get("error"):
                            error = payload.get("error") if isinstance(payload, dict) else text
                            errors[symbol] = str(error)[:160]
                            continue
                        bars = normalize_history_rows(payload.get("data") or [])
                        if bars:
                            found[symbol] = bars
                        else:
                            errors[symbol] = "no history rows"
                    except Exception as exc:  # noqa: BLE001 - one symbol must not abort the batch
                        errors[symbol] = type(exc).__name__
        return found, errors

    async def _run() -> tuple[dict[str, list[Bar]], dict[str, str]]:
        results = await asyncio.gather(*(run_chunk(chunk) for chunk in chunks), return_exceptions=True)
        found: dict[str, list[Bar]] = {}
        errors: dict[str, str] = {}
        for chunk, result in zip(chunks, results):
            if isinstance(result, Exception):
                LOG.warning("NSE cash history chunk failed (%d symbols): %s", len(chunk), result)
                for symbol in chunk:
                    errors[symbol] = type(result).__name__
                continue
            chunk_found, chunk_errors = result
            found.update(chunk_found)
            errors.update(chunk_errors)
        return found, errors

    return await asyncio.wait_for(_run(), timeout=timeout_s)


async def _fetch_history_async(
    symbol: str, years: int, timeout_s: float
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    ClientSession, streamablehttp_client = _import_mcp()
    max_chunks = max(1, int(years) * 4)  # server limit is 3 months per call
    today = datetime.now(IST).date()
    earliest = (today - timedelta(days=int(years * 365.25) + 14)).isoformat()

    async def _run() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        rows: list[dict[str, Any]] = []
        actions: list[dict[str, Any]] = []
        chunks = 0
        end = "today"
        seen: set[str] = set()
        async with streamablehttp_client(BHAVCOPY_ENDPOINT, terminate_on_close=False) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                while chunks < max_chunks:
                    res = await session.call_tool(
                        "get_stock_history",
                        {"symbol": symbol, "months": 3, "endDate": end},
                    )
                    text = _text_of(res)
                    try:
                        payload = json.loads(text)
                    except (TypeError, ValueError) as exc:
                        raise NseMcpError("NSE bhavcopy returned an invalid response.") from exc
                    if getattr(res, "isError", False) or not isinstance(payload, dict) or payload.get("error"):
                        error = payload.get("error") if isinstance(payload, dict) else text
                        raise NseMcpError(f"NSE bhavcopy error for {symbol}: {str(error)[:180] or 'unknown error'}")
                    rows.extend(payload.get("data") or [])
                    chunks += 1
                    next_end = payload.get("next_end_date")
                    from_date = str(payload.get("from_date") or "")
                    if not next_end or str(next_end) in seen or (from_date and from_date <= earliest):
                        break
                    seen.add(str(next_end))
                    end = str(next_end)
                # Corporate actions are used only to adjust historical prices for splits/bonus.
                try:
                    action_res = await session.call_tool(
                        "get_corporate_actions",
                        {"symbol": symbol, "fromDate": earliest, "toDate": today.isoformat()},
                    )
                    action_payload = json.loads(_text_of(action_res))
                    if isinstance(action_payload, dict) and not action_payload.get("error"):
                        actions = action_payload.get("actions") or []
                except Exception as exc:  # noqa: BLE001 - fall back to unadjusted prices
                    LOG.warning("NSE corporate actions unavailable for %s: %s", symbol, exc)
        return rows, actions

    return await asyncio.wait_for(_run(), timeout=timeout_s)


def _default_fetch_quote(symbol: str, timeout_s: float) -> dict[str, Any]:
    try:
        payload = asyncio.run(_fetch_quote_async(symbol, timeout_s))
    except NseMcpError:
        raise
    except (asyncio.TimeoutError, TimeoutError) as exc:
        raise NseMcpError("Timed out waiting for the NSE live quote.") from exc
    except Exception as exc:  # noqa: BLE001 - network/service failures are presented safely
        LOG.warning("NSE live quote request failed for %s: %s", symbol, exc)
        raise NseMcpError("Could not reach NSE live MCP. Check internet connectivity and try again.") from exc
    return _normalize_quote(payload, symbol)


def _default_fetch_bulk_quotes(symbols: Sequence[str], timeout_s: float) -> tuple[dict[str, dict[str, Any]], str]:
    try:
        return asyncio.run(_fetch_bulk_quotes_async(symbols, timeout_s))
    except NseMcpError:
        raise
    except (asyncio.TimeoutError, TimeoutError) as exc:
        raise NseMcpError("Timed out waiting for NSE live equity quotes.") from exc
    except Exception as exc:  # noqa: BLE001
        LOG.warning("NSE bulk live quotes request failed: %s", exc)
        raise NseMcpError("Could not reach NSE live MCP. Check internet connectivity and try again.") from exc


def fetch_nse_mcp_stock_quotes(
    symbols: Sequence[str], timeout_s: float = 30.0
) -> tuple[dict[str, dict[str, Any]], str]:
    """Fetch normalized NSE MCP cash quotes for ``symbols`` (one snapshot session)."""
    cleaned = [clean_symbol(str(s)) for s in symbols if str(s).strip()]
    if not cleaned:
        raise NseMcpError("No symbols supplied for live quotes.")
    return _default_fetch_bulk_quotes(cleaned, timeout_s)


def normalize_index_quote_payload(
    payload: dict[str, Any], requested_name: str
) -> dict[str, Any] | None:
    """Normalize a ``cm_get_index_quote`` envelope into a flat live index quote."""
    if not isinstance(payload, dict):
        return None
    index = payload.get("index")
    if not isinstance(index, dict):
        return None
    last = _float(index.get("last"))
    if last is None or last <= 0:
        return None
    prev_close = _float(index.get("previousClose"))
    prev_close = prev_close if prev_close and prev_close > 0 else None
    change = _float(index.get("change"))
    if change is None:
        change = last - prev_close if prev_close is not None else 0.0
    change_pct = _float(index.get("percChange"))
    if change_pct is None and prev_close:
        change_pct = (change / prev_close) * 100.0
    timestamp = str(index.get("timeVal") or payload.get("nseTimestamp") or "").strip()

    def _rounded(value: Any) -> float | None:
        number = _float(value)
        return round(number, 2) if number is not None else None

    return {
        "name": str(index.get("indexName") or requested_name).strip(),
        "price": round(last, 2),
        "change": round(change or 0.0, 2),
        "change_pct": round(change_pct or 0.0, 2),
        "prev_close": round(prev_close, 2) if prev_close is not None else None,
        "open": _rounded(index.get("open")),
        "high": _rounded(index.get("high")),
        "low": _rounded(index.get("low")),
        "timestamp": timestamp,
        "updated_at": str(payload.get("updatedAt") or ""),
        "source": "nse_mcp",
    }


async def _fetch_index_quotes_async(
    index_names: Sequence[str], timeout_s: float
) -> dict[str, dict[str, Any]]:
    """Fetch live index quotes sequentially over one NSE MCP session.

    Two legacy ticker names (NIFTY SMALLCAP 100 / NIFTY INFRASTRUCTURE) are not
    exposed by ``cm_get_index_quote``; their errors are skipped so supported
    indices can still be served.
    """
    ClientSession, streamablehttp_client = _import_mcp()
    clean: list[str] = []
    for raw in index_names:
        name = str(raw or "").strip()
        if name and name not in clean:
            clean.append(name)

    async def _run() -> dict[str, dict[str, Any]]:
        found: dict[str, dict[str, Any]] = {}
        async with streamablehttp_client(LIVE_ENDPOINT, terminate_on_close=False) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                for name in clean:
                    try:
                        res = await session.call_tool("cm_get_index_quote", {"indexName": name})
                        text = _text_of(res)
                        payload = json.loads(text)
                    except Exception as exc:  # noqa: BLE001 - skip one bad index response
                        LOG.warning("NSE index quote failed for %s: %s", name, exc)
                        continue
                    if getattr(res, "isError", False) or not isinstance(payload, dict) or payload.get("error"):
                        continue
                    quote = normalize_index_quote_payload(payload, name)
                    if quote:
                        found[name] = quote
        return found

    return await asyncio.wait_for(_run(), timeout=timeout_s)


def fetch_nse_mcp_index_quotes(
    index_names: Sequence[str], timeout_s: float = 30.0
) -> dict[str, dict[str, Any]]:
    """Synchronously fetch normalized live NSE MCP index quotes."""
    try:
        quotes = asyncio.run(_fetch_index_quotes_async(index_names, timeout_s))
    except NseMcpError:
        raise
    except (asyncio.TimeoutError, TimeoutError) as exc:
        raise NseMcpError("Timed out waiting for NSE live index quotes.") from exc
    except Exception as exc:  # noqa: BLE001
        LOG.warning("NSE live index quotes request failed: %s", exc)
        raise NseMcpError("Could not reach NSE live MCP for index quotes.") from exc
    if not quotes:
        raise NseMcpError("NSE live MCP returned no index quotes.")
    return quotes


def _default_fetch_cash_histories(
    symbols: Sequence[str], timeout_s: float
) -> tuple[dict[str, list[Bar]], dict[str, str]]:
    try:
        return asyncio.run(_fetch_cash_histories_async(symbols, timeout_s))
    except NseMcpError:
        raise
    except (asyncio.TimeoutError, TimeoutError) as exc:
        raise NseMcpError("Timed out fetching NSE cash history for the screener.") from exc
    except Exception as exc:  # noqa: BLE001
        LOG.warning("NSE cash screener history request failed: %s", exc)
        raise NseMcpError("Could not reach NSE bhavcopy MCP for screener history.") from exc


def _default_fetch_history(symbol: str, years: int, timeout_s: float) -> tuple[list[Bar], bool]:
    try:
        rows, actions = asyncio.run(_fetch_history_async(symbol, years, timeout_s))
    except NseMcpError:
        raise
    except (asyncio.TimeoutError, TimeoutError) as exc:
        raise NseMcpError("Timed out waiting for NSE bhavcopy history.") from exc
    except Exception as exc:  # noqa: BLE001
        LOG.warning("NSE history request failed for %s: %s", symbol, exc)
        raise NseMcpError("Could not reach NSE bhavcopy MCP. Check internet connectivity and try again.") from exc
    bars = normalize_history_rows(rows)
    return apply_corporate_actions(bars, actions)


# ---------------------------------------------------------------------------
# Official NSE index history (NSE MCP nse-bhavcopy server)
# ---------------------------------------------------------------------------

async def _fetch_index_history_chunk_async(
    index_name: str, months: int, end_date: str, timeout_s: float = 60.0
) -> dict[str, Any]:
    """Fetch one <=12-month chunk of an official NSE index history."""
    ClientSession, streamablehttp_client = _import_mcp()

    async def _run() -> dict[str, Any]:
        async with streamablehttp_client(BHAVCOPY_ENDPOINT, terminate_on_close=False) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                res = await session.call_tool(
                    "get_index_history",
                    {"indexName": index_name, "months": int(months), "endDate": end_date},
                )
                text = _text_of(res)
                try:
                    payload = json.loads(text)
                except (TypeError, ValueError) as exc:
                    raise NseMcpError("NSE MCP returned an invalid index-history response.") from exc
                if getattr(res, "isError", False) or not isinstance(payload, dict) or payload.get("error"):
                    error = payload.get("error") if isinstance(payload, dict) else text
                    raise NseMcpError(f"NSE index history error for {index_name}: {str(error)[:180] or 'unknown error'}")
                return payload

    return await asyncio.wait_for(_run(), timeout=timeout_s)


async def _fetch_index_history_chain_async(
    index_name: str, start: date, end: date, timeout_s: float = 90.0, max_chunks: int = 12
) -> list[dict[str, Any]]:
    """Chain all <=12-month chunks over ONE MCP session (avoids reconnect churn)."""
    ClientSession, streamablehttp_client = _import_mcp()

    async def _run() -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        cursor = end.isoformat()
        seen: set[str] = set()
        chunks = 0
        async with streamablehttp_client(BHAVCOPY_ENDPOINT, terminate_on_close=False) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                while chunks < max_chunks:
                    try:
                        res = await session.call_tool(
                            "get_index_history",
                            {"indexName": index_name, "months": 12, "endDate": cursor},
                        )
                        text = _text_of(res)
                        try:
                            payload = json.loads(text)
                        except (TypeError, ValueError) as exc:
                            raise NseMcpError("NSE MCP returned an invalid index-history response.") from exc
                        if getattr(res, "isError", False) or not isinstance(payload, dict) or payload.get("error"):
                            error = payload.get("error") if isinstance(payload, dict) else text
                            raise NseMcpError(f"NSE index history error for {index_name}: {str(error)[:180] or 'unknown error'}")
                    except Exception as exc:  # noqa: BLE001
                        # The NSE MCP index cache has a finite look-back (~2024-10
                        # for Nifty 50).  Older chunks can return "No data";
                        # keep the chunks already fetched instead of failing.
                        msg = str(exc).lower()
                        if rows and ("no data" in msg or "not found" in msg):
                            break
                        raise
                    rows.extend(payload.get("data") or [])
                    chunks += 1
                    next_end = str(payload.get("next_end_date") or "")[:10]
                    from_date = str(payload.get("from_date") or "")[:10]
                    if not next_end or next_end in seen:
                        break
                    try:
                        next_end_date = date.fromisoformat(next_end)
                    except ValueError:
                        break
                    if from_date and from_date <= start.isoformat():
                        break
                    if next_end_date < start or next_end_date >= date.fromisoformat(cursor):
                        break
                    seen.add(next_end)
                    cursor = next_end
        return rows

    return await asyncio.wait_for(_run(), timeout=timeout_s)


def _default_fetch_index_history(index_name: str, start: date, end: date, timeout_s: float) -> list[dict[str, Any]]:
    try:
        return asyncio.run(_fetch_index_history_chain_async(index_name, start, end, timeout_s))
    except NseMcpError:
        raise
    except BaseExceptionGroup as exc:  # noqa: F821 - Python 3.11 TaskGroup errors
        # Unwrap TaskGroup sub-exceptions so the real cause is visible.
        causes = [f"{type(e).__name__}: {str(e)[:120]}" for e in getattr(exc, "exceptions", [])[:3]]
        raise NseMcpError(f"NSE MCP index history failed for {index_name}: {'; '.join(causes) or str(exc)[:160]}") from exc
    except (asyncio.TimeoutError, TimeoutError) as exc:
        raise NseMcpError(f"Timed out fetching NSE index history for {index_name}.") from exc
    except Exception as exc:  # noqa: BLE001
        LOG.warning("NSE index history request failed for %s: %s", index_name, exc)
        raise NseMcpError("Could not reach NSE bhavcopy MCP for index history.") from exc


def normalize_index_history_rows(rows: Sequence[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Normalize NSE MCP ``get_index_history`` rows (no silent zero fills)."""
    out: list[dict[str, Any]] = []
    for raw in rows or []:
        if not isinstance(raw, dict):
            continue
        day = _parse_date(raw.get("date") or raw.get("Date") or "")
        if day is None:
            continue
        close = _float(raw.get("close"))
        if close is None or close <= 0:
            continue
        out.append({
            "date": day.isoformat(),
            "index_name": str(raw.get("indexName") or raw.get("index_name") or "").strip(),
            "open": _float(raw.get("open")),
            "high": _float(raw.get("high")),
            "low": _float(raw.get("low")),
            "close": close,
            "points_change": _float(raw.get("pointsChange")),
            "pct_change": _float(raw.get("pctChange")),
            "volume": _float(raw.get("volume")),
            "turnover_cr": _float(raw.get("turnoverCr")),
            "pe": _float(raw.get("pe")),
            "pb": _float(raw.get("pb")),
            "div_yield": _float(raw.get("divYield")),
        })
    return out


def fetch_nse_mcp_index_history(
    index_name: str,
    start_date: str,
    end_date: str,
    *,
    chunk_fetcher: Callable[[str, int, str], dict[str, Any]] | None = None,
    timeout_s: float = 90.0,
    max_chunks: int = 12,
) -> list[dict[str, Any]]:
    """Fetch daily official NSE index history by chaining MCP chunks.

    ``chunk_fetcher(end_date, months, index_name)`` is injectable for tests.
    The MCP tool returns up to 12 months per call and exposes ``next_end_date``
    for older chunks.  Rows are filtered to ``[start_date, end_date]``, deduped
    by trading date and sorted ascending.
    """
    start = date.fromisoformat(str(start_date)[:10])
    end = date.fromisoformat(str(end_date)[:10])
    if end < start:
        raise NseMcpError("Index history end_date precedes start_date.")
    rows: list[dict[str, Any]] = []
    if chunk_fetcher is None:
        # Production: one MCP session chained over 12-month windows.
        rows = _default_fetch_index_history(index_name, start, end, timeout_s)
    else:
        cursor = end.isoformat()
        seen: set[str] = set()
        chunks = 0
        while chunks < max_chunks:
            payload = chunk_fetcher(cursor, 12, index_name)
            if not isinstance(payload, dict):
                raise NseMcpError("NSE MCP returned an invalid index-history payload.")
            if payload.get("error"):
                raise NseMcpError(f"NSE index history error for {index_name}: {str(payload.get('error'))[:180]}")
            rows.extend(payload.get("data") or [])
            chunks += 1
            next_end = str(payload.get("next_end_date") or "")[:10]
            from_date = str(payload.get("from_date") or "")[:10]
            if not next_end or next_end in seen:
                break
            try:
                next_end_date = date.fromisoformat(next_end)
            except ValueError:
                break
            if from_date and from_date <= start.isoformat():
                break
            if next_end_date < start or next_end_date >= date.fromisoformat(cursor):
                if next_end_date >= date.fromisoformat(cursor):
                    break
            seen.add(next_end)
            cursor = next_end

    by_date: dict[str, dict[str, Any]] = {}
    for row in normalize_index_history_rows(rows):
        day = row["date"]
        if start.isoformat() <= day <= end.isoformat():
            by_date[day] = row
    return [by_date[d] for d in sorted(by_date)]


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------
def _parse_quote_timestamp(stock: dict[str, Any], payload: dict[str, Any]) -> tuple[date | None, str, str]:
    raw = str(stock.get("latestTimestamp") or "").strip()
    if raw:
        try:
            parsed = datetime.strptime(raw[:19], "%Y-%m-%d %H:%M:%S")
            return parsed.date(), parsed.strftime("%H:%M:%S"), parsed.strftime("%d %b %Y, %H:%M:%S IST")
        except ValueError:
            pass
    updated = str(payload.get("updatedAt") or "").strip()
    if updated:
        try:
            parsed = datetime.fromisoformat(updated.replace("Z", "+00:00")).astimezone(IST)
            return parsed.date(), parsed.strftime("%H:%M:%S"), parsed.strftime("%d %b %Y, %H:%M:%S IST")
        except ValueError:
            pass
    return None, "", ""


def _normalize_quote(payload: dict[str, Any], requested_symbol: str) -> dict[str, Any]:
    stock = payload.get("stock") if isinstance(payload, dict) else None
    if not isinstance(stock, dict):
        error = payload.get("error") if isinstance(payload, dict) else None
        raise NseMcpError(str(error) if error else "NSE did not return a live quote for this symbol.")
    return _normalize_stock(stock, payload, requested_symbol)


def _normalize_stock(stock: dict[str, Any], payload: dict[str, Any], requested_symbol: str) -> dict[str, Any]:
    ltp = _float(stock.get("lastTradedPrice"))
    if ltp is None or ltp <= 0:
        raise NseMcpError("NSE live quote did not contain a valid last traded price.")
    prev = _float(stock.get("preClosePrice"))
    prev = prev if prev and prev > 0 else ltp
    open_ = _float(stock.get("openPrice"))
    open_ = open_ if open_ and open_ > 0 else ltp
    high = _float(stock.get("highPrice"))
    high = high if high and high > 0 else max(open_, ltp)
    low = _float(stock.get("lowPrice"))
    low = low if low and low > 0 else min(open_, ltp)
    high = max(high, open_, ltp)
    low = min(low, open_, ltp)
    change = _float(stock.get("change"))
    if change is None:
        change = ltp - prev
    change_pct = _float(stock.get("perChange"))
    if change_pct is None:
        change_pct = ((change / prev) * 100.0) if prev else 0.0
    quote_date, quote_time, timestamp_display = _parse_quote_timestamp(stock, payload)
    return {
        "symbol": str(stock.get("symbol") or requested_symbol),
        "series": str(stock.get("series") or ""),
        "ltp": ltp,
        "open": open_,
        "high": high,
        "low": low,
        "prev_close": prev,
        "change": change,
        "change_pct": change_pct,
        "volume": _float(stock.get("volume")) or 0.0,
        "fifty_two_week_high": _float(stock.get("fiftyTwoWeekHigh")),
        "fifty_two_week_low": _float(stock.get("fiftyTwoWeekLow")),
        "quote_date": quote_date.isoformat() if quote_date else None,
        "quote_time": quote_time,
        "timestamp_display": timestamp_display,
        "updated_at": str(payload.get("updatedAt") or ""),
        "source": "NSE MCP cm-market",
        "stale": False,
    }


def normalize_history_rows(rows: Sequence[dict[str, Any]]) -> list[Bar]:
    by_date: dict[date, Bar] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        day = _parse_date(row.get("date"))
        close = _float(row.get("close"))
        if day is None or close is None or close <= 0:
            continue
        open_ = _float(row.get("open"))
        high = _float(row.get("high"))
        low = _float(row.get("low"))
        volume = _float(row.get("volume")) or 0.0
        open_ = open_ if open_ and open_ > 0 else close
        high = high if high and high > 0 else max(open_, close)
        low = low if low and low > 0 else min(open_, close)
        if high < low:
            high, low = low, high
        by_date[day] = Bar(day, open_, high, low, close, volume)
    return [by_date[d] for d in sorted(by_date)]


def apply_corporate_actions(
    bars: Sequence[Bar], actions: Sequence[dict[str, Any]] | None
) -> tuple[list[Bar], bool]:
    """Adjust historical OHLC (and inverse-adjust volume) for splits/bonus before their ex-date.

    NSE bhavcopy prices are unadjusted.  ``get_corporate_actions`` supplies an
    ``adjustmentFactor`` (new/old ratio, e.g. 0.2 for a 5-for-1 split) on the ex-date;
    bars strictly before the ex-date are multiplied by the cumulative factor.  Dividend
    entries carry factor 1.0 and therefore leave prices unchanged.
    """
    factors: list[tuple[date, float]] = []
    for action in actions or []:
        if not isinstance(action, dict):
            continue
        ex_date = _parse_date(action.get("exDate"))
        factor = _float(action.get("adjustmentFactor"))
        if ex_date is not None and factor is not None and factor > 0 and abs(factor - 1.0) > 1e-9:
            factors.append((ex_date, factor))
    if not factors or not bars:
        return list(bars), False
    # Sort ex-dates so overlapping actions compose consistently.
    factors.sort(key=lambda item: item[0])
    adjusted: list[Bar] = []
    for bar in bars:
        factor = 1.0
        for ex_date, action_factor in factors:
            if bar.date < ex_date:
                factor *= action_factor
        if abs(factor - 1.0) > 1e-9:
            adjusted.append(
                Bar(
                    bar.date,
                    bar.open * factor,
                    bar.high * factor,
                    bar.low * factor,
                    bar.close * factor,
                    bar.volume / factor,
                )
            )
        else:
            adjusted.append(bar)
    return adjusted, True


def merge_live_bar(daily: Sequence[Bar], quote: dict[str, Any] | None) -> tuple[list[Bar], bool]:
    """Merge today's live quote as the latest daily bar (or replace an existing same-day bar)."""
    bars = list(daily)
    if not quote or not quote.get("quote_date"):
        return bars, False
    try:
        quote_day = date.fromisoformat(str(quote["quote_date"]))
    except ValueError:
        return bars, False
    live_bar = Bar(
        quote_day,
        float(quote["open"]),
        float(quote["high"]),
        float(quote["low"]),
        float(quote["ltp"]),
        float(quote.get("volume") or 0.0),
    )
    if not bars:
        return [live_bar], True
    if quote_day == bars[-1].date:
        bars[-1] = live_bar
        return bars, True
    if quote_day > bars[-1].date:
        bars.append(live_bar)
        return bars, True
    return bars, False


def resample_daily_bars(bars: Sequence[Bar], timeframe: str) -> list[Bar]:
    """Aggregate daily cash bars into 1D, ISO-week (1W) or calendar-month (1M) candles."""
    tf = normalize_live_timeframe(timeframe)
    if tf == "1D":
        return list(bars)
    if not bars:
        return []
    groups: list[list[Bar]] = []
    last_key: tuple[int, int] | None = None
    for bar in bars:
        if tf == "1W":
            iso = bar.date.isocalendar()
            key = (int(iso[0]), int(iso[1]))
        else:
            key = (bar.date.year, bar.date.month)
        if key != last_key:
            groups.append([bar])
            last_key = key
        else:
            groups[-1].append(bar)
    result: list[Bar] = []
    for group in groups:
        result.append(
            Bar(
                date=group[-1].date,
                open=group[0].open,
                high=max(b.high for b in group),
                low=min(b.low for b in group),
                close=group[-1].close,
                volume=sum(b.volume for b in group),
            )
        )
    return result


# ---------------------------------------------------------------------------
# Display helpers
# ---------------------------------------------------------------------------
def _is_market_open(now_ist: datetime, segment: str = "equity") -> bool:
    """Return True when ``segment`` is inside its IST trading window.

    Equity: Monday-Friday 09:00-15:45 IST.
    Commodities: Monday-Friday from 09:00 IST through 00:15 IST the next day, so
    Tuesday-Saturday 00:00-00:15 belongs to the prior weekday's session.
    Exchange holidays are not evaluated here.
    """
    weekday = now_ist.weekday()  # Monday=0 ... Sunday=6
    minutes = now_ist.hour * 60 + now_ist.minute
    if str(segment).lower() == "commodity":
        if 0 <= weekday <= 4 and minutes >= 9 * 60:
            return True
        return 1 <= weekday <= 5 and minutes <= 15
    return 0 <= weekday <= 4 and 9 * 60 <= minutes <= 15 * 60 + 45


def _age_text(seconds: float) -> str:
    minutes = max(0, int(seconds // 60))
    if minutes < 1:
        return "just now"
    if minutes < 120:
        return f"{minutes} min"
    return f"{minutes // 60} h"


def _live_tooltip_label(quote: dict[str, Any], timeframe: str, bar_day: date) -> str:
    long_day = bar_day.strftime("%a, %d %b %Y")
    if timeframe == "1D":
        time_part = str(quote.get("quote_time") or "").strip()
        return f"{long_day} · {time_part} IST (live)" if time_part else f"{long_day} · live"
    prefix = "Week ending" if timeframe == "1W" else "Month ending"
    return f"{prefix} {long_day} · live"


def quote_display(quote: dict[str, Any] | None) -> dict[str, Any]:
    if not quote:
        return {
            "ltp": "—",
            "change": "—",
            "change_pct": "—",
            "open": "—",
            "high": "—",
            "low": "—",
            "prev_close": "—",
            "volume": "—",
            "high_52w": "—",
            "low_52w": "—",
            "timestamp": "—",
            "direction": "flat",
            "stale": False,
        }

    def price(value: Any) -> str:
        number = _float(value)
        return f"{number:,.2f}" if number is not None else "—"

    change = _float(quote.get("change")) or 0.0
    change_pct = _float(quote.get("change_pct")) or 0.0
    direction = "up" if change > 0 else ("down" if change < 0 else "flat")
    return {
        "ltp": price(quote.get("ltp")),
        "change": f"{change:+,.2f}",
        "change_pct": f"{change_pct:+.2f}%",
        "open": price(quote.get("open")),
        "high": price(quote.get("high")),
        "low": price(quote.get("low")),
        "prev_close": price(quote.get("prev_close")),
        "volume": _format_volume(quote.get("volume")),
        "high_52w": price(quote.get("fifty_two_week_high")),
        "low_52w": price(quote.get("fifty_two_week_low")),
        "timestamp": str(quote.get("timestamp_display") or "—"),
        "direction": direction,
        "stale": bool(quote.get("stale")),
    }


# ---------------------------------------------------------------------------
# Service with quote/history caches
# ---------------------------------------------------------------------------
class NseMcpService:
    """Fetches and caches NSE MCP live quotes and daily history; builds live charts."""

    def __init__(
        self,
        cache_dir: Path | str,
        *,
        enabled: bool = True,
        quote_ttl: int = 20,
        history_ttl: int = 21600,
        history_years: int = 5,
        refresh_seconds: int = 20,
        bulk_quote_ttl: int = 15,
        screener_refresh_seconds: int = 20,
        live_timeout: float = 15.0,
        history_timeout: float = 90.0,
        quote_fetcher: Callable[[str], dict[str, Any]] | None = None,
        history_fetcher: Callable[[str], list[Bar] | tuple[list[Bar], bool]] | None = None,
        bulk_quote_fetcher: Callable[
            [Sequence[str]], dict[str, dict[str, Any]] | tuple[dict[str, dict[str, Any]], str]
        ] | None = None,
        cash_history_fetcher: Callable[
            [Sequence[str]], tuple[dict[str, list[Bar]], dict[str, str]]
        ] | None = None,
        screener_history_timeout: float | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.enabled = bool(enabled)
        self.quote_ttl = max(1, int(quote_ttl))
        self.history_ttl = max(1, int(history_ttl))
        self.history_years = max(1, min(5, int(history_years)))
        self.refresh_seconds = max(5, min(300, int(refresh_seconds)))
        self.bulk_quote_ttl = max(1, int(bulk_quote_ttl))
        self.screener_refresh_seconds = max(5, min(300, int(screener_refresh_seconds)))
        self.live_timeout = float(live_timeout)
        self.history_timeout = float(history_timeout)
        self.screener_history_timeout = float(screener_history_timeout or history_timeout or 90.0)
        self._quote_fetcher = quote_fetcher or (
            lambda symbol: _default_fetch_quote(symbol, self.live_timeout)
        )
        self._history_fetcher = history_fetcher or (
            lambda symbol: _default_fetch_history(symbol, self.history_years, self.history_timeout)
        )
        self._bulk_quote_fetcher = bulk_quote_fetcher or (
            lambda symbols: _default_fetch_bulk_quotes(
                symbols, max(self.live_timeout * 3.0, 30.0)
            )
        )
        self._cash_history_fetcher = cash_history_fetcher or (
            lambda symbols: _default_fetch_cash_histories(symbols, self.screener_history_timeout)
        )
        self._lock = threading.RLock()
        self._screener_lock = threading.Lock()
        self._quotes: dict[str, dict[str, Any]] = {}
        self._bulk_quotes: dict[str, Any] | None = None
        self._history: dict[str, dict[str, Any]] = {}
        self._cash_histories: dict[str, dict[str, Any]] = {}
        self._cash_cache_loaded = False

    # ------------------------------ disk cache
    def _cache_path(self, symbol: str) -> Path:
        safe = re.sub(r"[^A-Z0-9_-]", "_", symbol.upper())
        return self.cache_dir / f"history_{safe}.json"

    def _read_disk_history(self, symbol: str) -> dict[str, Any] | None:
        path = self._cache_path(symbol)
        if not path.exists():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if raw.get("symbol") != symbol:
                return None
            bars: list[Bar] = []
            for item in raw.get("bars") or []:
                day = date.fromisoformat(str(item[0]))
                open_, high, low, close, volume = (float(x) for x in item[1:6])
                bars.append(Bar(day, open_, high, low, close, volume))
            if not bars:
                return None
            return {
                "fetched_at": float(raw.get("fetched_at") or 0.0),
                "bars": bars,
                "adjusted": bool(raw.get("adjusted", False)),
            }
        except (OSError, ValueError, TypeError, IndexError):
            return None

    def _write_disk_history(
        self, symbol: str, fetched_at: float, bars: Sequence[Bar], adjusted: bool
    ) -> None:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            path = self._cache_path(symbol)
            tmp = path.with_suffix(".tmp")
            payload = {
                "symbol": symbol,
                "fetched_at": fetched_at,
                "adjusted": bool(adjusted),
                "source": "NSE MCP nse-bhavcopy (EOD cash)",
                "bars": [
                    [b.date.isoformat(), b.open, b.high, b.low, b.close, b.volume] for b in bars
                ],
            }
            tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            tmp.replace(path)
        except OSError as exc:  # cache write failure must never break the page
            LOG.warning("Could not write NSE history cache for %s: %s", symbol, exc)

    # ------------------------------ cached fetches
    def _history_for(self, symbol: str) -> tuple[list[Bar], bool, list[str], bool]:
        now = time.time()
        warnings: list[str] = []
        with self._lock:
            cached = self._history.get(symbol) or self._read_disk_history(symbol)
            if cached and now - float(cached.get("fetched_at") or 0.0) < self.history_ttl:
                self._history[symbol] = cached
                return list(cached["bars"]), False, warnings, bool(cached.get("adjusted", False))
            try:
                result = self._history_fetcher(symbol)
                if isinstance(result, tuple):
                    bars, adjusted = result
                else:
                    bars, adjusted = result, False
                if not bars:
                    raise NseMcpError(f"No NSE cash history returned for {symbol}.")
            except Exception as exc:  # noqa: BLE001
                message = str(exc) if isinstance(exc, NseMcpError) else "NSE MCP bhavcopy request failed."
                LOG.warning("NSE history fetch failed for %s: %s", symbol, exc)
                if cached and cached.get("bars"):
                    self._history[symbol] = cached
                    age = _age_text(now - float(cached.get("fetched_at") or 0.0))
                    warnings.append(f"{message} Showing cached NSE history ({age} old).")
                    return (
                        list(cached["bars"]),
                        True,
                        warnings,
                        bool(cached.get("adjusted", False)),
                    )
                raise NseMcpError(message) from exc
            entry = {
                "fetched_at": now,
                "bars": sorted(bars, key=lambda b: b.date),
                "adjusted": bool(adjusted),
            }
            self._history[symbol] = entry
            self._write_disk_history(symbol, now, entry["bars"], entry["adjusted"])
            return list(entry["bars"]), False, warnings, entry["adjusted"]

    def _quote_for(self, symbol: str) -> tuple[dict[str, Any] | None, list[str]]:
        now = time.time()
        warnings: list[str] = []
        with self._lock:
            cached = self._quotes.get(symbol)
            if cached and now - float(cached["fetched_at"]) < self.quote_ttl:
                return dict(cached["quote"]), warnings
            try:
                quote = dict(self._quote_fetcher(symbol))
            except Exception as exc:  # noqa: BLE001
                message = str(exc) if isinstance(exc, NseMcpError) else "NSE live MCP request failed."
                LOG.warning("NSE live quote failed for %s: %s", symbol, exc)
                if cached:
                    stale = dict(cached["quote"])
                    stale["stale"] = True
                    age = _age_text(now - float(cached["fetched_at"]))
                    warnings.append(f"{message} Showing last fetched live quote ({age} old).")
                    return stale, warnings
                warnings.append(message)
                return None, warnings
            quote["stale"] = False
            self._quotes[symbol] = {"fetched_at": now, "quote": quote}
            return dict(quote), warnings

    # ------------------------------ public API
    def _bulk_response(
        self,
        selected: dict[str, dict[str, Any] | None],
        symbols: Sequence[str],
        *,
        fetched_at: float,
        updated_at: str,
        stale: bool,
        warnings: list[str],
    ) -> dict[str, Any]:
        now_ist = datetime.now(IST)
        fetched_ist = datetime.fromtimestamp(float(fetched_at), IST)
        market_open = _is_market_open(now_ist)
        formatted: dict[str, dict[str, Any]] = {}
        missing: list[str] = []
        for symbol in symbols:
            quote = selected.get(symbol)
            if not quote:
                missing.append(symbol)
                continue
            display = quote_display(quote)
            formatted[symbol] = {
                "ltp": display["ltp"],
                "change": display["change"],
                "change_pct": display["change_pct"],
                "direction": display["direction"],
                "timestamp": display["timestamp"],
                "stale": bool(quote.get("stale", False)) or stale,
            }
        return {
            "quotes": formatted,
            "missing": missing,
            "fetched_at_ist": fetched_ist.strftime("%d %b %Y, %H:%M:%S IST"),
            "fetched_time_ist": fetched_ist.strftime("%H:%M:%S IST"),
            "updated_at": updated_at,
            "market_open": market_open,
            "status_text": "Market open" if market_open else "Market closed",
            "status_class": "badge-green" if market_open else "badge-slate",
            "refresh_seconds": self.screener_refresh_seconds,
            "warnings": list(warnings),
            "stale": bool(stale),
        }

    def _bulk_quotes_raw(self, cleaned: Sequence[str]) -> dict[str, Any]:
        """Cached raw live quotes for the requested symbols (used by quotes + cash screener)."""
        now = time.time()
        with self._lock:
            cached = self._bulk_quotes
            if (
                cached
                and now - float(cached["fetched_at"]) < self.bulk_quote_ttl
                and set(cleaned).issubset(cached.get("quotes", {}).keys())
            ):
                return {
                    "quotes": {s: cached["quotes"].get(s) for s in cleaned},
                    "warnings": [],
                    "stale": False,
                    "fetched_at": float(cached["fetched_at"]),
                    "updated_at": str(cached.get("updated_at") or ""),
                }
            try:
                result = self._bulk_quote_fetcher(cleaned)
                if isinstance(result, tuple):
                    quotes, updated_at = result
                else:
                    quotes, updated_at = result, ""
                if not quotes:
                    raise NseMcpError("NSE live MCP returned no equity quotes.")
            except Exception as exc:  # noqa: BLE001
                message = str(exc) if isinstance(exc, NseMcpError) else "NSE MCP live quotes request failed."
                LOG.warning("NSE bulk live quotes failed: %s", exc)
                if cached and cached.get("quotes"):
                    age = _age_text(now - float(cached["fetched_at"]))
                    return {
                        "quotes": {s: cached["quotes"].get(s) for s in cleaned},
                        "warnings": [f"{message} Showing cached NSE live quotes ({age} old)."],
                        "stale": True,
                        "fetched_at": float(cached["fetched_at"]),
                        "updated_at": str(cached.get("updated_at") or ""),
                    }
                raise NseMcpError(message) from exc
            self._bulk_quotes = {
                "fetched_at": now,
                "quotes": quotes,
                "updated_at": str(updated_at or ""),
            }
            return {
                "quotes": {s: quotes.get(s) for s in cleaned},
                "warnings": [],
                "stale": False,
                "fetched_at": now,
                "updated_at": str(updated_at or ""),
            }

    def raw_quotes(self, symbols: Sequence[str]) -> dict[str, Any]:
        """Return cached raw live quote objects for ``symbols`` (used by the cash screener).

        Unlike :meth:`live_quotes` this keeps numeric fields (ltp/open/high/low/
        fifty_two_week_high/low/quote_date) so callers can merge the live bar into
        their own platform history without fetching NSE MCP daily history.
        """
        if not self.enabled:
            raise NseMcpError("Live NSE MCP data is disabled in the application configuration.")
        cleaned = sorted({clean_symbol(str(s)) for s in symbols if str(s).strip()})
        if not cleaned:
            raise NseMcpError("No symbols supplied for live quotes.")
        return self._bulk_quotes_raw(cleaned)

    def live_quotes(self, symbols: Sequence[str]) -> dict[str, Any]:
        """Return live NSE cash quotes for many symbols from one cached bulk snapshot."""
        if not self.enabled:
            raise NseMcpError("Live NSE MCP data is disabled in the application configuration.")
        cleaned = sorted({clean_symbol(str(s)) for s in symbols if str(s).strip()})
        raw = self._bulk_quotes_raw(cleaned)
        return self._bulk_response(
            raw["quotes"],
            cleaned,
            fetched_at=raw["fetched_at"],
            updated_at=raw["updated_at"],
            stale=raw["stale"],
            warnings=raw["warnings"],
        )

    # ------------------------------ cash screener (short history for all symbols)
    def _cash_cache_path(self) -> Path:
        return self.cache_dir / "cash_screener_history.json"

    def _load_cash_cache_locked(self) -> None:
        if self._cash_cache_loaded:
            return
        self._cash_cache_loaded = True
        path = self._cash_cache_path()
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            for symbol, entry in (raw.get("symbols") or {}).items():
                bars: list[Bar] = []
                for item in entry.get("bars") or []:
                    day = date.fromisoformat(str(item[0]))
                    open_, high, low, close, volume = (float(x) for x in item[1:6])
                    bars.append(Bar(day, open_, high, low, close, volume))
                if bars:
                    self._cash_histories[str(symbol).upper()] = {
                        "fetched_at": float(entry.get("fetched_at") or 0.0),
                        "bars": bars,
                    }
        except (OSError, ValueError, TypeError, IndexError):
            self._cash_histories = {}

    def _write_cash_cache_locked(self) -> None:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            path = self._cash_cache_path()
            tmp = path.with_suffix(".tmp")
            payload = {
                "updated_at": time.time(),
                "source": "NSE MCP nse-bhavcopy (3-month daily cash, unadjusted)",
                "symbols": {
                    symbol: {
                        "fetched_at": entry["fetched_at"],
                        "bars": [
                            [b.date.isoformat(), b.open, b.high, b.low, b.close, b.volume]
                            for b in entry["bars"]
                        ],
                    }
                    for symbol, entry in self._cash_histories.items()
                },
            }
            tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            tmp.replace(path)
        except OSError as exc:
            LOG.warning("Could not write NSE cash screener history cache: %s", exc)

    def _cash_histories_for(self, symbols: Sequence[str]) -> tuple[dict[str, list[Bar]], list[str]]:
        now = time.time()
        warnings: list[str] = []
        with self._screener_lock:
            self._load_cash_cache_locked()
            fresh = {
                s for s in symbols
                if self._cash_histories.get(s)
                and self._cash_histories[s]["bars"]
                and now - float(self._cash_histories[s]["fetched_at"]) < self.history_ttl
            }
            missing = [s for s in symbols if s not in fresh]
            if missing:
                try:
                    fetched, errors = self._cash_history_fetcher(missing)
                except Exception as exc:  # noqa: BLE001
                    message = str(exc) if isinstance(exc, NseMcpError) else "NSE MCP cash history request failed."
                    LOG.warning("NSE cash screener history failed: %s", exc)
                    stale = {
                        s: self._cash_histories[s]["bars"]
                        for s in symbols
                        if self._cash_histories.get(s) and self._cash_histories[s]["bars"]
                    }
                    if stale:
                        warnings.append(f"{message} Showing cached NSE cash history for {len(stale)} symbols.")
                        return stale, warnings
                    raise NseMcpError(message) from exc
                fetched = fetched or {}
                errors = errors or {}
                for symbol, bars in fetched.items():
                    if bars:
                        self._cash_histories[symbol] = {"fetched_at": now, "bars": bars}
                if fetched:
                    self._write_cash_cache_locked()
                if errors:
                    LOG.warning("NSE cash history missing for %d symbols", len(errors))
                    sample = ", ".join(sorted(errors)[:5])
                    warnings.append(
                        f"NSE cash history unavailable for {len(errors)} symbol(s): {sample}{'…' if len(errors) > 5 else ''}."
                    )
            result = {
                s: self._cash_histories[s]["bars"]
                for s in symbols
                if self._cash_histories.get(s) and self._cash_histories[s]["bars"]
            }
            if not result:
                raise NseMcpError("No NSE cash history is available for the screener.")
            return result, warnings

    def cash_screener(self, symbols: Sequence[str]) -> dict[str, Any]:
        """Compute live 1D RSI/MA screener rows for many symbols from NSE cash data.

        Histories (3 months, enough for RSI(14)+SMA(14) warm-up) are cached for
        ``history_ttl``; the live bulk quote is merged as today's forming bar and the
        indicators are recomputed on every call.
        """
        if not self.enabled:
            raise NseMcpError("Live NSE MCP data is disabled in the application configuration.")
        cleaned = sorted({clean_symbol(str(s)) for s in symbols if str(s).strip()})
        if not cleaned:
            raise NseMcpError("No symbols supplied for the cash screener.")

        from concurrent.futures import ThreadPoolExecutor

        history_error: Exception | None = None
        quote_error: Exception | None = None
        histories: dict[str, list[Bar]] = {}
        history_warnings: list[str] = []
        quote_data: dict[str, Any] = {
            "quotes": {}, "warnings": [], "stale": False,
            "fetched_at": time.time(), "updated_at": "",
        }
        with ThreadPoolExecutor(max_workers=2) as pool:
            future_hist = pool.submit(self._cash_histories_for, cleaned)
            future_quotes = pool.submit(self._bulk_quotes_raw, cleaned)
            try:
                histories, history_warnings = future_hist.result()
            except Exception as exc:  # noqa: BLE001
                history_error = exc
            try:
                quote_data = future_quotes.result()
            except Exception as exc:  # noqa: BLE001
                quote_error = exc

        if not histories:
            message = str(history_error) if isinstance(history_error, NseMcpError) else "NSE cash history is unavailable for the screener."
            raise NseMcpError(message) from history_error
        warnings = list(history_warnings)
        if quote_error is not None:
            message = str(quote_error) if isinstance(quote_error, NseMcpError) else "NSE live quotes are unavailable."
            warnings.append(f"{message} Showing cash data through the last EOD bar.")
        else:
            warnings.extend(quote_data.get("warnings") or [])

        quotes = quote_data.get("quotes") or {}
        rows: dict[str, dict[str, Any]] = {}
        live_count = 0
        for symbol in cleaned:
            bars = histories.get(symbol)
            if not bars:
                continue
            merged, used_quote = merge_live_bar(bars, quotes.get(symbol))
            indicators = compute_indicators(merged)
            if not indicators:
                continue
            last = indicators[-1]
            change_1d = None
            if len(indicators) >= 2 and indicators[-2].close:
                change_1d = (last.close / indicators[-2].close - 1.0) * 100.0
            change_5d = None
            if len(indicators) >= 6 and indicators[-6].close:
                change_5d = (last.close / indicators[-6].close - 1.0) * 100.0
            if last.cross_up:
                signal, signal_key = "Crossed up", "cross_up"
            elif last.cross_dn:
                signal, signal_key = "Crossed down", "cross_dn"
            elif last.rsi is not None and last.rsi_ma is not None and last.rsi > last.rsi_ma:
                signal, signal_key = "Above MA", "above_ma"
            elif last.rsi is not None and last.rsi_ma is not None:
                signal, signal_key = "Below MA", "below_ma"
            else:
                signal, signal_key = "Insufficient history", "none"
            if last.rsi is not None and last.rsi_ma is not None:
                trend_key = "above" if last.rsi > last.rsi_ma else "below"
                trend = "Above" if trend_key == "above" else "Below"
            else:
                trend_key, trend = "", "Unavailable"
            if used_quote:
                live_count += 1
            last_cross, bars_since_cross = last_cross_info(indicators)
            rsi_gap = (
                round(last.rsi - last.rsi_ma, 2)
                if last.rsi is not None and last.rsi_ma is not None
                else None
            )
            rsi_change = (
                round(last.rsi - indicators[-2].rsi, 2)
                if len(indicators) >= 2 and last.rsi is not None and indicators[-2].rsi is not None
                else None
            )
            volume_change_pct = None
            if len(indicators) >= 2 and last.volume and indicators[-2].volume:
                volume_change_pct = (last.volume / indicators[-2].volume - 1.0) * 100.0
            quote = quotes.get(symbol)
            high_52w = _float(quote.get("fifty_two_week_high")) if quote else None
            low_52w = _float(quote.get("fifty_two_week_low")) if quote else None
            pos_52w = None
            if high_52w is not None and low_52w is not None and high_52w > low_52w:
                pos_52w = max(0.0, min(100.0, (last.close - low_52w) / (high_52w - low_52w) * 100.0))
            rows[symbol] = {
                "symbol": symbol,
                "timeframe": "1D",
                "date": last.date.isoformat(),
                "close": round(last.close, 2),
                "change_1d_pct": round(change_1d, 2) if change_1d is not None else None,
                "change_5d_pct": round(change_5d, 2) if change_5d is not None else None,
                "volume": round(last.volume, 2) if last.volume else 0.0,
                "volume_change_pct": round(volume_change_pct, 2) if volume_change_pct is not None else None,
                "rsi": round(last.rsi, 2) if last.rsi is not None else None,
                "rsi_ma": round(last.rsi_ma, 2) if last.rsi_ma is not None else None,
                "rsi_gap": rsi_gap,
                "rsi_change": rsi_change,
                "cross_up": bool(last.cross_up),
                "cross_dn": bool(last.cross_dn),
                "signal": signal,
                "signal_key": signal_key,
                "trend": trend,
                "trend_key": trend_key,
                "last_cross": last_cross,
                "bars_since_cross": bars_since_cross,
                "high_52w": high_52w,
                "low_52w": low_52w,
                "pos_52w": round(pos_52w, 1) if pos_52w is not None else None,
                "bars_count": len(merged),
                "live_used": bool(used_quote),
            }

        now_ist = datetime.now(IST)
        fetched_ist = datetime.fromtimestamp(float(quote_data.get("fetched_at") or time.time()), IST)
        quote_time_display = next(
            (q.get("timestamp_display") for q in quotes.values() if q and q.get("timestamp_display")),
            None,
        )
        market_open = _is_market_open(now_ist)
        return {
            "rows": rows,
            "missing": [s for s in cleaned if s not in rows],
            "warnings": warnings,
            "history_symbols": len(histories),
            "live_symbols": live_count,
            "quote_time_display": quote_time_display,
            "fetched_at_ist": fetched_ist.strftime("%d %b %Y, %H:%M:%S IST"),
            "fetched_time_ist": fetched_ist.strftime("%H:%M:%S IST"),
            "updated_at": str(quote_data.get("updated_at") or ""),
            "market_open": market_open,
            "status_text": "Market open" if market_open else "Market closed",
            "status_class": "badge-green" if market_open else "badge-slate",
            "refresh_seconds": self.screener_refresh_seconds,
            "stale_quotes": bool(quote_data.get("stale")),
        }

    def live_snapshot(self, symbol: str, timeframe: str = "1D") -> dict[str, Any]:
        """Return live quote + cached NSE cash history merged into a candlestick snapshot."""
        if not self.enabled:
            raise NseMcpError("Live NSE MCP data is disabled in the application configuration.")
        symbol = clean_symbol(symbol)
        tf = normalize_live_timeframe(timeframe)
        warnings: list[str] = []

        daily, _, history_warnings, price_adjusted = self._history_for(symbol)
        warnings.extend(history_warnings)
        quote, quote_warnings = self._quote_for(symbol)
        warnings.extend(quote_warnings)

        merged, used_quote = merge_live_bar(daily, quote)
        aggregated = resample_daily_bars(merged, tf)
        if not aggregated:
            raise NseMcpError("No NSE cash bars are available for this symbol.")

        indicators = compute_indicators(aggregated)
        series = indicators[-120:]
        payload = build_chart_payload(series, tf)
        legend = _chart_legend(series, tf)

        if used_quote and quote and series:
            try:
                quote_day = date.fromisoformat(str(quote.get("quote_date")))
            except ValueError:
                quote_day = None
            if quote_day == series[-1].date:
                live_label = _live_tooltip_label(quote, tf, series[-1].date)
                payload["bars"][-1]["dt"] = live_label
                legend["date_label"] = live_label

        price_basis = (
            "NSE cash · splits/bonus adjusted (INR)"
            if price_adjusted
            else "NSE cash · unadjusted (INR)"
        )
        svg = build_chart_svg(
            series,
            width=1040,
            height=400,
            symbol=symbol,
            timeframe=tf,
            price_label=price_basis,
        )
        chart_key = hashlib.sha1(svg.encode("utf-8")).hexdigest()[:12]
        now_ist = datetime.now(IST)
        market_open = _is_market_open(now_ist)
        return {
            "symbol": symbol,
            "timeframe": tf,
            "timeframe_label": live_timeframe_label(tf),
            "quote": quote,
            "quote_display": quote_display(quote),
            "warnings": warnings,
            "chart_svg": svg,
            "chart_payload": payload,
            "chart_legend": legend,
            "chart_key": chart_key,
            "chart_count": len(series),
            "bar_count": len(aggregated),
            "history_bars": len(daily),
            "history_from": merged[0].date.isoformat() if merged else None,
            "history_to": merged[-1].date.isoformat() if merged else None,
            "history_source": "NSE MCP nse-bhavcopy (daily EOD cash)",
            "price_basis": price_basis,
            "price_adjusted": bool(price_adjusted),
            "used_live_quote": used_quote,
            "fetched_at_ist": now_ist.strftime("%d %b %Y, %H:%M:%S IST"),
            "market_open": market_open,
            "status_text": "Market open" if market_open else "Market closed",
            "status_class": "badge-green" if market_open else "badge-slate",
            "refresh_seconds": self.refresh_seconds,
        }
