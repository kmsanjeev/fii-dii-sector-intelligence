"""Deterministic replay/backtest harness for Trade Desk.

Reads stored intraday bars (``engines/backtest/intraday_store.py``), runs the
existing event-driven ORB+VWAP backtester, and maps each simulated trade into
the Paper Book trade schema/lifecycle statuses so the Trade Desk can validate
plans offline while the market is closed.

Replay results never write to the live paper book file.  They are persisted to
``data/execution/playbook_replay_last.json`` for inspection and are explicitly
labelled REPLAY / BACKTEST ONLY.
"""

from __future__ import annotations

import json
import math
import threading
import uuid
from dataclasses import fields
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from engines.backtest.intraday_futures_backtest import OrbVwapConfig, run_orb_vwap_backtest
from engines.backtest.intraday_store import (
    INTRADAY_REAL_FUTURES_DIR,
    IST,
    derive_rel_volume,
    list_intraday_coverage,
    load_intraday_bars,
    normalize_interval,
)
from engines.common import config as cfg
from backend.services.futures_playbook import (
    _by_symbol,
    _lot_size_map,
    _num,
    load_playbook_frames,
)

REPLAY_LAST_PATH = cfg.DATA_DIR / "execution" / "playbook_replay_last.json"
REPLAY_LAST_REAL_FUTURES_PATH = cfg.DATA_DIR / "execution" / "playbook_replay_real_futures_last.json"
REPLAY_STORES = ("proxy", "real_futures")
LOCK = threading.RLock()
REPLAY_JOBS: dict[str, dict[str, Any]] = {}
REPLAY_JOBS_LOCK = threading.RLock()


def load_lot_sizes_by_symbol() -> dict[str, int]:
    """Map F&O stock symbols to actual contract lot size from latest bhavcopy.

    Uses ``fno_intelligence.contract_id`` -> latest F&O bhavcopy ``FinInstrmId``
    -> ``NewBrdLotQty`` (same mapping as the Trade Desk playbook).  Returns only
    positive integer lot sizes; all 218 current stock-futures symbols map.
    """
    frames = load_playbook_frames()
    fno = _by_symbol(frames.get("fno_intelligence"))
    lots_by_contract = _lot_size_map(frames.get("fno_bhavcopy"))
    out: dict[str, int] = {}
    for symbol, row in fno.items():
        if str(row.get("underlying_type") or "").upper() != "STOCK":
            continue
        contract = _num(row.get("contract_id"))
        if contract is None:
            continue
        lot = lots_by_contract.get(str(int(contract)))
        if lot and int(lot) > 0:
            out[str(symbol).upper()] = int(lot)
    return out


def _now_ist() -> datetime:
    return datetime.now(IST)


def _fmt(dt: datetime) -> str:
    return dt.astimezone(IST).strftime("%d %b %Y, %H:%M:%S IST")


def _map_exit_reason(reason: str) -> tuple[str, str]:
    raw = str(reason or "").lower()
    if raw.startswith("target"):
        return "T2_HIT", raw.upper()
    if raw.startswith("stop"):
        return "STOPPED", raw.upper()
    if raw in ("square_off", "session_end"):
        return "SQUARE_OFF", raw.upper()
    if raw == "vwap_exit":
        return "MANUAL_CLOSED", "VWAP_EXIT"
    return "MANUAL_CLOSED", raw.upper() or "REPLAY_EXIT"


def _build_config(payload: Mapping[str, Any] | None) -> OrbVwapConfig:
    if not payload:
        return OrbVwapConfig()
    allowed = {f.name for f in fields(OrbVwapConfig)}
    kwargs: dict[str, Any] = {}
    for key, value in payload.items():
        if key in allowed and value is not None:
            kwargs[key] = value
    return OrbVwapConfig(**kwargs)


def _replay_paper_record(trade: Mapping[str, Any], *, qty: int) -> dict[str, Any]:
    direction = str(trade.get("direction") or "LONG").upper()
    sign = 1 if direction == "LONG" else -1
    entry = float(trade.get("entry") or 0.0)
    exit_ = float(trade.get("exit") or 0.0)
    stop = float(trade.get("stop") or 0.0)
    risk_per_unit = float(trade.get("risk_per_unit") or abs(entry - stop) or 0.0)
    qty = max(1, int(qty or 1))
    planned_risk = round(risk_per_unit * qty, 2)
    gross_per_unit = (exit_ - entry) * sign
    gross_r = gross_per_unit / risk_per_unit if risk_per_unit > 0 else 0.0
    net_r = float(trade.get("net_r") or 0.0)
    gross_pnl = round(gross_r * planned_risk, 2)
    realized_pnl = round(net_r * planned_risk, 2)
    costs = round(gross_pnl - realized_pnl, 2)
    status, exit_reason = _map_exit_reason(str(trade.get("exit_reason") or ""))
    t1 = round(entry + sign * 1.5 * risk_per_unit, 2)
    t2 = float(trade.get("target") or round(entry + sign * 2.5 * risk_per_unit, 2))
    trade_id = f"RP-{str(trade.get('date') or '').replace('-', '')}-{str(trade.get('symbol') or '').upper()}-{direction}"
    created_iso = str(trade.get("signal_time") or trade.get("entry_time") or "")
    closed_iso = str(trade.get("exit_time") or "")
    created_display = created_iso.replace("T", " ")[:19]
    closed_display = closed_iso.replace("T", " ")[:19]
    return {
        "id": trade_id,
        "created_at": created_display,
        "created_at_iso": created_iso,
        "entry_time": created_iso,
        "exit_time": closed_iso,
        "symbol": str(trade.get("symbol") or "").upper(),
        "sector": "REPLAY",
        "direction": direction,
        "setup": str(trade.get("setup") or "ORB_VWAP"),
        "status": status,
        "exit_reason": exit_reason,
        "entry_trigger": entry,
        "entry_price": entry,
        "stop_loss": stop,
        "target1": t1,
        "target2": round(t2, 2),
        "lot_size": qty,
        "lots": 1,
        "qty": qty,
        "notional_inr": round(entry * qty, 2),
        "planned_risk_inr": planned_risk,
        "realized_pnl": realized_pnl,
        "realized_r": round(net_r, 3),
        "gross_pnl": gross_pnl,
        "costs_inr": costs,
        "gross_r": round(gross_r, 3),
        "mtm_pnl": realized_pnl,
        "mtm_r": round(net_r, 3),
        "t1_hit": status in ("T2_HIT", "SQUARE_OFF", "MANUAL_CLOSED") and net_r >= 1.5,
        "mfe_r": None,
        "mae_r": None,
        "exit_price": exit_,
        "closed_at": closed_display,
        "closed_at_iso": closed_iso,
        "updates": [
            {"at": created_display, "note": f"Replay signal {direction} {trade.get('signal_time')}."},
            {"at": closed_display, "note": f"Replay exit {exit_reason} at {exit_:.2f} ({net_r:+.2f}R net)."},
        ],
        "replay": True,
        "paper_only": True,
        "bars_context": {
            "or_high": trade.get("or_high"),
            "or_low": trade.get("or_low"),
            "or_mid": trade.get("or_mid"),
            "signal_vwap": trade.get("signal_vwap"),
            "rel_volume": trade.get("rel_volume"),
        },
    }


def _summary_from_trades(trades: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if not trades:
        return {
            "total_trades": 0, "wins": 0, "losses": 0, "win_rate_pct": None,
            "total_r": 0.0, "expectancy_r": None, "profit_factor": None,
            "net_pnl_inr": 0.0, "max_drawdown_r": 0.0, "long_trades": 0, "short_trades": 0,
        }
    net_r = [float(t.get("realized_r") or 0.0) for t in trades]
    wins = [r for r in net_r if r > 0]
    losses = [r for r in net_r if r < 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    cumulative = 0.0
    peak = 0.0
    max_dd = 0.0
    for value in net_r:
        cumulative += value
        peak = max(peak, cumulative)
        max_dd = max(max_dd, peak - cumulative)
    return {
        "total_trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / len(trades) * 100.0, 2),
        "total_r": round(sum(net_r), 3),
        "expectancy_r": round(sum(net_r) / len(net_r), 3),
        "profit_factor": round(gross_profit / gross_loss, 2) if gross_loss > 0 else None,
        "net_pnl_inr": round(sum(float(t.get("realized_pnl") or 0.0) for t in trades), 2),
        "max_drawdown_r": round(max_dd, 3),
        "long_trades": sum(1 for t in trades if t.get("direction") == "LONG"),
        "short_trades": sum(1 for t in trades if t.get("direction") == "SHORT"),
    }


def _normalize_store(store: str | None) -> str:
    value = str(store or "proxy").strip().lower()
    if value not in REPLAY_STORES:
        raise ValueError(f"unsupported replay store: {store!r} (use 'proxy' or 'real_futures')")
    return value


def _store_root(store: str | None = "proxy") -> Path | None:
    return INTRADAY_REAL_FUTURES_DIR if _normalize_store(store) == "real_futures" else None


def _last_path(store: str | None = "proxy") -> Path:
    return Path(REPLAY_LAST_REAL_FUTURES_PATH if _normalize_store(store) == "real_futures" else REPLAY_LAST_PATH)


def _save_last(result: Mapping[str, Any], store: str | None = "proxy") -> None:
    path = _last_path(store)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:  # noqa: BLE001 - replay response must still return
        pass


def get_last_replay(store: str | None = "proxy") -> dict[str, Any] | None:
    path = _last_path(store)
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except Exception:  # noqa: BLE001
        return None


def replay_status(store: str | None = "proxy") -> dict[str, Any]:
    store_key = _normalize_store(store)
    coverage = list_intraday_coverage(root=_store_root(store_key))
    last = get_last_replay(store_key)
    return {
        "contract_version": "futures-playbook-replay-status-1.0",
        "store": store_key,
        "coverage": coverage,
        "available_bars": sum(int(row.get("rows") or 0) for row in coverage),
        "last_replay": last,
        "updated_at": _fmt(_now_ist()),
    }


def start_replay_job(
    *,
    symbols: Sequence[str] | None = None,
    interval: str = "5m",
    start: str | None = None,
    end: str | None = None,
    qty: int | None = None,
    config: Mapping[str, Any] | None = None,
    store: str = "proxy",
) -> dict[str, Any]:
    """Start a replay in a daemon thread and return a pollable job handle.

    Full 218-symbol replay can exceed HTTP client timeouts; the UI polls
    ``get_replay_job`` until status is done/failed and then reads the result.
    """
    job_id = uuid.uuid4().hex[:10]
    created = _fmt(_now_ist())
    with REPLAY_JOBS_LOCK:
        # Keep the in-memory registry bounded.
        if len(REPLAY_JOBS) > 20:
            for stale in sorted(REPLAY_JOBS)[: len(REPLAY_JOBS) - 20]:
                REPLAY_JOBS.pop(stale, None)
        REPLAY_JOBS[job_id] = {
            "job_id": job_id,
            "status": "running",
            "started_at": created,
            "finished_at": None,
            "error": None,
            "result": None,
        }

    def _worker() -> None:
        try:
            result = run_playbook_replay(
                symbols=symbols, interval=interval, start=start, end=end, qty=qty, config=config, store=store
            )
            with REPLAY_JOBS_LOCK:
                job = REPLAY_JOBS.get(job_id)
                if job is not None:
                    job["status"] = "done"
                    job["finished_at"] = _fmt(_now_ist())
                    job["result"] = result
        except Exception as exc:  # noqa: BLE001 - surface sanitized error to poller
            with REPLAY_JOBS_LOCK:
                job = REPLAY_JOBS.get(job_id)
                if job is not None:
                    job["status"] = "failed"
                    job["finished_at"] = _fmt(_now_ist())
                    job["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"

    threading.Thread(target=_worker, name=f"playbook-replay-{job_id}", daemon=True).start()
    return {"job_id": job_id, "status": "running", "started_at": created}


def get_replay_job(job_id: str) -> dict[str, Any] | None:
    with REPLAY_JOBS_LOCK:
        job = REPLAY_JOBS.get(str(job_id or ""))
        if job is None:
            return None
        out = dict(job)
        # Only include the heavy result once complete.
        if out.get("status") == "running":
            out.pop("result", None)
        return out


def run_playbook_replay(
    *,
    symbols: Sequence[str] | None = None,
    interval: str = "5m",
    start: str | None = None,
    end: str | None = None,
    qty: int | None = None,
    config: Mapping[str, Any] | None = None,
    store: str = "proxy",
) -> dict[str, Any]:
    """Run ORB+VWAP replay on stored bars and map trades into Paper Book lifecycle."""
    tf = normalize_interval(interval)
    store_key = _normalize_store(store)
    bars = load_intraday_bars(symbols, tf, start=start, end=end, root=_store_root(store_key))
    warnings: list[str] = []
    if bars is None or bars.empty:
        cfg_obj = _build_config(config)
        empty = run_orb_vwap_backtest(None, cfg_obj)
        warnings.append(
            "No intraday bars in the selected local store for this filter. "
            "Ingest broker MCP 5m/15m history first (POST /api/futures-playbook/replay/ingest)."
        )
        result = {
            "contract_version": "futures-playbook-replay-1.0",
            "generated_at": _fmt(_now_ist()),
            "interval": tf,
            "store": store_key,
            "available": False,
            "bars": {"rows": 0, "symbols": [], "sessions": 0, "start": None, "end": None, "sources": []},
            "backtest": empty,
            "paper_trades": [],
            "paper_summary": _summary_from_trades([]),
            "validation": {
                "status": "REPLAY_ONLY",
                "paper_only": True,
                "note": "Replay uses stored intraday bars; no live paper book rows are created.",
            },
            "warnings": warnings + list(empty.get("warnings") or []),
        }
        _save_last(result, store_key)
        return result

    if "rel_volume" not in bars.columns or bars["rel_volume"].isna().any():
        bars = derive_rel_volume(bars)
    cfg_obj = _build_config(config)
    backtest = run_orb_vwap_backtest(bars, cfg_obj)
    lot_sizes: dict[str, int] = {}
    missing_lot_symbols: list[str] = []
    if qty is not None:
        qty_override = max(1, int(qty))
        qty_mode = "fixed_override"
        paper_trades = [
            _replay_paper_record(t, qty=qty_override) for t in backtest.get("trades") or []
        ]
        lot_sizes_used = {str(t.get("symbol") or "").upper(): qty_override for t in paper_trades}
    else:
        qty_mode = "actual_fno_contract_lot_size_1_lot"
        lot_sizes = load_lot_sizes_by_symbol()
        paper_trades = []
        lot_sizes_used: dict[str, int] = {}
        for t in backtest.get("trades") or []:
            sym = str(t.get("symbol") or "").upper()
            lot = lot_sizes.get(sym)
            if not lot:
                missing_lot_symbols.append(sym)
                continue
            paper_trades.append(_replay_paper_record(t, qty=int(lot)))
            lot_sizes_used[sym] = int(lot)
        if missing_lot_symbols:
            warnings.append(
                "Skipped trades for symbols without mapped F&O lot size: "
                + ", ".join(sorted(set(missing_lot_symbols)))
            )
    summary = _summary_from_trades(paper_trades)
    symbols_present = sorted({str(s).upper() for s in bars["symbol"].dropna().unique()})
    sessions = sorted({str(d) for d in bars.get("date", bars["timestamp"].dt.strftime("%Y-%m-%d")).dropna().unique()})
    sources = sorted({str(s) for s in bars.get("source", []).dropna().unique()}) if "source" in bars.columns else []
    if any("equity_proxy" in s for s in sources):
        warnings.append(
            "Stored bars are cash-equity proxy candles from broker MCP (equity_proxy), not futures contract bars; "
            "treat spread/expiry/lot-size behaviour as unvalidated until a futures feed is ingested."
        )
    if sources and all(":futures:" in s for s in sources):
        warnings.append(
            "Stored bars are real NFO stock-futures contract bars (with OI). Single-expiry contract history is short; "
            "contract-roll continuity and actual execution slippage/depth remain unvalidated."
        )
    warnings.append("Replay/backtest is still UNCALIBRATED forward-looking evidence; paper-trade 4-8 weeks before live.")
    if "No qualifying" in " ".join(backtest.get("warnings") or []):
        warnings.extend(backtest.get("warnings") or [])
    result = {
        "contract_version": "futures-playbook-replay-1.0",
        "generated_at": _fmt(_now_ist()),
        "interval": tf,
        "store": store_key,
        "available": True,
        "qty_mode": qty_mode,
        "qty_per_trade": qty_override if qty is not None else None,
        "lot_sizes_used": lot_sizes_used,
        "missing_lot_size_symbols": sorted(set(missing_lot_symbols)),
        "bars": {
            "rows": int(len(bars)),
            "symbols": symbols_present,
            "sessions": len(sessions),
            "start": sessions[0] if sessions else None,
            "end": sessions[-1] if sessions else None,
            "sources": sources,
        },
        "backtest": backtest,
        "paper_trades": paper_trades,
        "paper_summary": summary,
        "validation": {
            "status": "REPLAY_ONLY",
            "paper_only": True,
            "note": "Backtester uses next-bar entry, conservative stop-first same-bar handling, slippage+fees.",
        },
        "warnings": warnings,
    }
    _save_last(result, store_key)
    return result
