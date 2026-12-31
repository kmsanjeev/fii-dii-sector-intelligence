"""Broker-MCP intraday bar ingestion into the local replay store.

Uses the existing read-only ``engines.broker.mcp_intraday`` provider chain
(Zerodha Kite / INDmoney / HDFC Sky).  Those adapters currently return cash
equity candles, so ingested bars are labelled ``equity_proxy``.  The store
schema is futures-ready (includes ``oi``) and can accept a dedicated futures
contract feed later without changing the replay harness.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Sequence

import pandas as pd

from engines.backtest import intraday_store
from engines.backtest.intraday_store import (
    IST,
    normalize_interval,
    save_intraday_bars,
)
from engines.broker import hdfc_futures, mcp_intraday

LOG = logging.getLogger("backend.services.intraday_ingest")

BROKER_TIMEFRAME = {"1m": "1m", "5m": "5M", "15m": "15M", "1h": "1H"}
IST_OFFSET_SECONDS = mcp_intraday.IST_OFFSET_SECONDS


def _bars_to_frame(bars: Sequence[dict[str, Any]]) -> pd.DataFrame:
    """Convert chart bars (IST-shifted epoch ``time``) to canonical timestamps."""
    rows = []
    for bar in bars or []:
        if not isinstance(bar, dict):
            continue
        raw_time = bar.get("time")
        if raw_time is None:
            continue
        try:
            epoch = float(raw_time) - float(IST_OFFSET_SECONDS)
        except (TypeError, ValueError):
            continue
        ts = datetime.fromtimestamp(epoch, tz=timezone.utc).astimezone(IST).replace(tzinfo=None)
        rows.append({
            "timestamp": ts,
            "open": bar.get("open"),
            "high": bar.get("high"),
            "low": bar.get("low"),
            "close": bar.get("close"),
            "volume": bar.get("volume"),
        })
    return pd.DataFrame(rows)


def _futures_bars_to_frame(bars: Sequence[dict[str, Any]]) -> pd.DataFrame:
    """Convert HDFC futures chart bars (IST-shifted epoch) including OI."""
    rows = []
    for bar in bars or []:
        if not isinstance(bar, dict):
            continue
        raw_time = bar.get("time")
        if raw_time is None:
            continue
        try:
            epoch = float(raw_time) - float(IST_OFFSET_SECONDS)
        except (TypeError, ValueError):
            continue
        ts = datetime.fromtimestamp(epoch, tz=timezone.utc).astimezone(IST).replace(tzinfo=None)
        rows.append({
            "timestamp": ts,
            "open": bar.get("open"),
            "high": bar.get("high"),
            "low": bar.get("low"),
            "close": bar.get("close"),
            "volume": bar.get("volume"),
            "oi": bar.get("oi"),
        })
    return pd.DataFrame(rows)


def ingest_broker_futures_intraday(
    symbols: Sequence[str],
    interval: str = "5m",
    *,
    now: Any = None,
    days: int | None = None,
    contract: str | None = None,
    root: Any = None,
    master_rows: Sequence[dict[str, Any]] | None = None,
    refresh_master: bool = False,
    sleep_s: float = 0.05,
) -> dict[str, Any]:
    """Fetch real NFO stock-futures bars + OI via HDFC Sky and persist.

    Bars are written to the real-futures store root (default
    ``data/intraday/futures_real``), never mixed with cash-equity proxy bars.
    ``now`` selects both the candle end date and the contract expiry used for
    resolution (nearest non-expired expiry on/after ``now``).
    """
    tf = normalize_interval(interval)
    broker_tf = BROKER_TIMEFRAME[tf]
    cleaned = sorted({str(s).strip().upper() for s in symbols if str(s).strip()})
    store_root = intraday_store.INTRADAY_REAL_FUTURES_DIR if root is None else root
    rows_master = master_rows
    if rows_master is None:
        rows_master = hdfc_futures.load_compact_master(refresh=refresh_master)
    results: list[dict[str, Any]] = []
    warnings: list[str] = []
    saved = 0
    failed = 0
    for idx, symbol in enumerate(cleaned):
        try:
            fetched = hdfc_futures.fetch_futures_intraday(
                symbol,
                broker_tf,
                contract=contract,
                now=now,
                days=days,
                master_rows=rows_master,
            )
            frame = _futures_bars_to_frame(fetched.get("bars") or [])
            meta = fetched.get("contract") or {}
            contract_symbol = str(meta.get("contract_symbol") or symbol)
            source = f"broker_mcp:{fetched.get('provider') or 'hdfc-sky'}:futures:{contract_symbol}"
            write = save_intraday_bars(symbol, frame, tf, source=source, root=store_root)
            saved += 1
            results.append({
                "symbol": symbol,
                "status": "saved",
                "provider": fetched.get("provider"),
                "provider_label": fetched.get("provider_label"),
                "contract_symbol": contract_symbol,
                "contract_expiry": meta.get("expiry"),
                "lot_size": meta.get("lot_size"),
                "has_oi": bool(fetched.get("has_oi")),
                "rows_saved": write["rows_saved"],
                "rows_total": write["rows_total"],
                "start": write["start"],
                "end": write["end"],
                "sessions": len(write["dates"]),
                "warnings": write["warnings"],
            })
            if write["warnings"]:
                warnings.extend(f"{symbol}: {w}" for w in write["warnings"])
        except hdfc_futures.FuturesFeedUnavailable as exc:
            failed += 1
            results.append({
                "symbol": symbol, "status": "failed", "error": exc.code, "message": str(exc),
            })
            warnings.append(f"{symbol}: {exc.code} - {exc}")
        except Exception as exc:  # noqa: BLE001 - one symbol must not abort batch
            failed += 1
            message = f"{type(exc).__name__}: {str(exc)[:180]}"
            LOG.warning("futures ingest failed for %s: %s", symbol, message)
            results.append({"symbol": symbol, "status": "failed", "error": type(exc).__name__, "message": message})
            warnings.append(f"{symbol}: {message}")
        if idx < len(cleaned) - 1 and float(sleep_s) > 0:
            time.sleep(float(sleep_s))
    return {
        "contract_version": "intraday-futures-ingest-1.0",
        "interval": tf,
        "days_requested": int(days) if days else None,
        "as_of": str(now) if now is not None else None,
        "store": str(store_root),
        "requested": len(cleaned),
        "saved": saved,
        "failed": failed,
        "results": results,
        "warnings": warnings,
        "source_note": "Real NFO stock-futures contract bars via HDFC Sky MCP (OI preserved).",
        "generated_at": datetime.now(IST).strftime("%d %b %Y, %H:%M:%S IST"),
    }


def ingest_broker_mcp_intraday(
    symbols: Sequence[str],
    interval: str = "5m",
    *,
    connections: dict[str, dict] | None = None,
    now: Any = None,
    days: int | None = None,
) -> dict[str, Any]:
    """Fetch intraday bars for each symbol via connected broker MCP and persist."""
    tf = normalize_interval(interval)
    broker_tf = BROKER_TIMEFRAME[tf]
    cleaned = sorted({str(s).strip().upper() for s in symbols if str(s).strip()})
    results: list[dict[str, Any]] = []
    warnings: list[str] = []
    saved = 0
    failed = 0
    for idx, symbol in enumerate(cleaned):
        try:
            fetched = mcp_intraday.fetch_intraday_bars(
                symbol, broker_tf, connections=connections, now=now, days=days
            )
            frame = _bars_to_frame(fetched.get("bars") or [])
            provider = str(fetched.get("provider") or "broker_mcp")
            source = f"broker_mcp:{provider}:equity_proxy"
            write = save_intraday_bars(symbol, frame, tf, source=source)
            saved += 1
            results.append({
                "symbol": symbol,
                "status": "saved",
                "provider": provider,
                "provider_label": fetched.get("provider_label"),
                "rows_saved": write["rows_saved"],
                "rows_total": write["rows_total"],
                "start": write["start"],
                "end": write["end"],
                "sessions": len(write["dates"]),
                "warnings": write["warnings"],
            })
            if write["warnings"]:
                warnings.extend(f"{symbol}: {w}" for w in write["warnings"])
        except mcp_intraday.IntradayUnavailable as exc:
            failed += 1
            message = str(exc) or exc.code
            results.append({
                "symbol": symbol, "status": "failed", "error": exc.code,
                "message": message, "attempts": exc.attempts,
            })
            warnings.append(f"{symbol}: {exc.code} - {message}")
        except Exception as exc:  # noqa: BLE001 - one symbol must not abort batch
            failed += 1
            message = f"{type(exc).__name__}: {str(exc)[:180]}"
            LOG.warning("intraday ingest failed for %s: %s", symbol, message)
            results.append({"symbol": symbol, "status": "failed", "error": type(exc).__name__, "message": message})
            warnings.append(f"{symbol}: {message}")
        # Be gentle with broker APIs between symbols.
        if idx < len(cleaned) - 1:
            time.sleep(0.05)
    return {
        "contract_version": "intraday-ingest-1.0",
        "interval": tf,
        "days_requested": int(days) if days else None,
        "requested": len(cleaned),
        "saved": saved,
        "failed": failed,
        "results": results,
        "warnings": warnings,
        "source_note": "Broker MCP intraday adapters currently return cash-equity candles (equity_proxy).",
        "generated_at": datetime.now(IST).strftime("%d %b %Y, %H:%M:%S IST"),
    }
