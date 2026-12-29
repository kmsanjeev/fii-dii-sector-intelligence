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

from engines.backtest.intraday_store import (
    IST,
    normalize_interval,
    save_intraday_bars,
)
from engines.broker import mcp_intraday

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
