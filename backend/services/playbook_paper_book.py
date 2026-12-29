"""Paper-trade book for Today's Futures Playbook plans.

Lifecycle:
    ARMED -> OPEN -> (T1_HIT) -> T2_HIT / STOPPED / SQUARE_OFF / MANUAL_CLOSED
    ARMED -> CANCELLED / EXPIRED (not triggered by square-off)

Persists to ``data/execution/playbook_paper_trades.json`` with atomic writes.
Quotes are supplied by the caller (or fetched via the best-effort live quote
helper); evaluation never pretends an EOD close is a live tick — the source is
stored and displayed on every marked paper trade.
"""

from __future__ import annotations

import json
import math
import threading
import uuid
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from engines.common import config as cfg
from backend.services.nse_stock_quotes import get_nse_stock_quotes
from backend.services.paper_costs import DEFAULT_COST_CONFIG, estimate_futures_costs, net_pnl_after_costs
from backend.services.playbook_confirmation import ConfirmationConfig, build_confirmation_snapshot
from backend.services.futures_playbook import _by_symbol, build_playbook, load_playbook_frames, _num, _text

IST = timezone(timedelta(hours=5, minutes=30))
PAPER_BOOK_PATH = cfg.DATA_DIR / "execution" / "playbook_paper_trades.json"
PAPER_JOURNAL_PATH = cfg.DATA_DIR / "execution" / "playbook_paper_journal.json"
PAPER_VERSION = 1
OPEN_STATUSES = {"ARMED", "OPEN", "T1_HIT"}
CLOSED_STATUSES = {"T2_HIT", "STOPPED", "SQUARE_OFF", "MANUAL_CLOSED", "CANCELLED", "EXPIRED"}
LOCK = threading.RLock()

# Paper-only risk guards (conservative defaults; editable here for now).
ENTRY_CUTOFF = time(13, 0)
MAX_TRADES_PER_DAY = 5
MAX_OPEN_TRADES = 5
MAX_OPEN_RISK_INR = 25_000.0
MAX_DAILY_LOSS_INR = 10_000.0
REQUIRE_INTRADAY_CONFIRMATION = True
CONFIRMATION_MIN_RVOL = 1.5
CONFIRMATION_OR_MINUTES = 15
CONFIRMATION_INTERVAL = "5m"


def _confirmation_config() -> ConfirmationConfig:
    return ConfirmationConfig(
        interval=CONFIRMATION_INTERVAL,
        or_minutes=CONFIRMATION_OR_MINUTES,
        min_rel_volume=CONFIRMATION_MIN_RVOL,
    )


def confirm_paper_entry(
    symbol: str,
    direction: str,
    price: float,
    entry_trigger: float,
    now: datetime,
) -> dict[str, Any]:
    """Gate an ARMED paper trade via 5m ORB + VWAP + relative-volume evidence."""
    return build_confirmation_snapshot(
        symbol, direction, price, entry_trigger, now, config=_confirmation_config()
    )


def _now_ist() -> datetime:
    return datetime.now(IST)


def _fmt_dt(dt: datetime) -> str:
    return dt.astimezone(IST).strftime("%d %b %Y, %H:%M:%S IST")


def _iso_dt(dt: datetime) -> str:
    return dt.astimezone(IST).isoformat(timespec="seconds")


def _empty_store() -> dict[str, Any]:
    return {"version": PAPER_VERSION, "trades": []}


def _load_unlocked() -> dict[str, Any]:
    path = Path(PAPER_BOOK_PATH)
    if not path.exists():
        return _empty_store()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return _empty_store()
    if not isinstance(raw, dict) or not isinstance(raw.get("trades"), list):
        return _empty_store()
    return raw


def _save_unlocked(store: dict[str, Any]) -> None:
    path = Path(PAPER_BOOK_PATH)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def _round(value: Any, digits: int = 2) -> float | None:
    number = _num(value)
    return round(number, digits) if number is not None else None


def _new_id(now: datetime) -> str:
    return f"PT-{now.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"


def _find_plan(playbook: Mapping[str, Any], symbol: str, direction: str) -> dict[str, Any] | None:
    key = "longs" if direction == "LONG" else "shorts"
    for plan in playbook.get(key) or []:
        if _text(plan.get("symbol")).upper() == symbol.upper():
            return plan
    return None


def _parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=IST)
    return parsed.astimezone(IST)


def _guard_snapshot_unlocked(store: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    now_ist = now.astimezone(IST)
    today = now_ist.date()
    trades = [t for t in (store.get("trades") or []) if isinstance(t, dict)]
    open_trades = [t for t in trades if t.get("status") in OPEN_STATUSES]
    today_trades = [
        t for t in trades
        if (dt := _parse_dt(t.get("created_at_iso"))) is not None and dt.date() == today
    ]
    open_risk = sum(float(t.get("planned_risk_inr") or 0.0) for t in open_trades)
    today_realized = sum(
        float(t.get("realized_pnl") or 0.0)
        for t in trades
        if t.get("status") not in OPEN_STATUSES
        and t.get("status") != "CANCELLED"
        and t.get("realized_pnl") is not None
        and (dt := _parse_dt(t.get("closed_at_iso") or t.get("created_at_iso"))) is not None
        and dt.date() == today
    )
    kill_switch = today_realized <= -float(MAX_DAILY_LOSS_INR)
    return {
        "trades_today": len(today_trades),
        "max_trades_per_day": int(MAX_TRADES_PER_DAY),
        "open_trades": len(open_trades),
        "max_open_trades": int(MAX_OPEN_TRADES),
        "open_planned_risk_inr": round(open_risk, 2),
        "max_open_risk_inr": float(MAX_OPEN_RISK_INR),
        "today_realized_pnl_inr": round(today_realized, 2),
        "max_daily_loss_inr": float(MAX_DAILY_LOSS_INR),
        "kill_switch_active": bool(kill_switch),
        "entry_cutoff_ist": ENTRY_CUTOFF.strftime("%H:%M"),
        "require_intraday_confirmation": bool(REQUIRE_INTRADAY_CONFIRMATION),
        "confirmation_min_rel_volume": float(CONFIRMATION_MIN_RVOL),
        "confirmation_or_minutes": int(CONFIRMATION_OR_MINUTES),
        "cost_model": dict(DEFAULT_COST_CONFIG),
    }


def paper_guards_status(now: datetime | None = None) -> dict[str, Any]:
    now = (now or _now_ist()).astimezone(IST)
    with LOCK:
        store = _load_unlocked()
        return _guard_snapshot_unlocked(store, now)


def create_paper_trade(
    symbol: str,
    direction: str,
    *,
    capital: float = 1_000_000.0,
    risk_pct: float = 0.5,
    per_side: int = 3,
    playbook: Mapping[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Create an ARMED paper trade from the current playbook plan."""
    symbol = str(symbol or "").strip().upper()
    direction = str(direction or "").strip().upper()
    if direction not in ("LONG", "SHORT"):
        raise ValueError("direction must be LONG or SHORT")
    if not symbol:
        raise ValueError("symbol is required")
    now = now or _now_ist()
    if playbook is None:
        playbook = build_playbook(capital=capital, risk_pct=risk_pct, per_side=per_side)
    plan = _find_plan(playbook, symbol, direction)
    if plan is None:
        raise LookupError(f"{symbol} {direction} is not in the current playbook")
    sizing = plan.get("sizing") or {}
    if not sizing.get("tradable") or int(sizing.get("lots") or 0) < 1:
        raise ValueError(
            str(sizing.get("note") or "Plan is not tradable at the current risk budget; adjust capital/risk and rebuild.")
        )
    entry = plan.get("entry") or {}
    targets = plan.get("targets") or {}
    lot_size = int(sizing.get("lot_size") or 0)
    lots = int(sizing.get("lots") or 0)
    qty = int(sizing.get("qty") or lots * lot_size)
    risk_per_unit = abs(float(entry.get("trigger") or 0) - float(plan.get("stop_loss") or 0))
    planned_risk_inr = round(risk_per_unit * qty, 2)
    record = {
        "id": _new_id(now),
        "created_at": _fmt_dt(now),
        "created_at_iso": _iso_dt(now),
        "symbol": symbol,
        "sector": _text(plan.get("sector")) or "UNKNOWN",
        "direction": direction,
        "setup": _text(plan.get("setup")),
        "status": "ARMED",
        "entry_trigger": float(entry.get("trigger") or 0),
        "entry_price": None,
        "stop_loss": float(plan.get("stop_loss") or 0),
        "target1": float(targets.get("t1") or 0),
        "target2": float(targets.get("t2") or 0),
        "lot_size": lot_size,
        "lots": lots,
        "qty": qty,
        "risk_budget_inr": _round(sizing.get("risk_budget_inr")),
        "planned_risk_inr": planned_risk_inr,
        "planned_reward_t1_inr": _round(sizing.get("reward_t1_inr")),
        "planned_reward_t2_inr": _round(sizing.get("reward_t2_inr")),
        "risk_per_unit": round(risk_per_unit, 4),
        "last_price": None,
        "last_price_source": None,
        "last_checked_at": None,
        "mtm_pnl": 0.0,
        "mtm_r": 0.0,
        "t1_hit": False,
        "max_price": None,
        "min_price": None,
        "mfe_r": 0.0,
        "mae_r": 0.0,
        "confirmation": None,
        "exit_price": None,
        "exit_reason": None,
        "closed_at": None,
        "closed_at_iso": None,
        "realized_pnl": None,
        "realized_r": None,
        "gross_pnl": None,
        "costs_inr": None,
        "cost_breakdown": None,
        "capital": float(capital),
        "risk_pct": float(risk_pct),
        "cost_config": dict(DEFAULT_COST_CONFIG),
        "updates": [{"at": _fmt_dt(now), "note": "Paper trade armed at plan trigger."}],
        "plan_snapshot": {
            "confidence": plan.get("confidence"),
            "rationale": plan.get("rationale"),
            "invalidation": plan.get("invalidation"),
            "entry": entry,
            "targets": targets,
            "data": plan.get("data"),
        },
        "paper_only": True,
    }
    with LOCK:
        store = _load_unlocked()
        guards = _guard_snapshot_unlocked(store, now)
        if guards["kill_switch_active"]:
            raise ValueError(
                f"Paper kill switch active: today's realized loss Rs {abs(guards['today_realized_pnl_inr']):,.2f} "
                f"hit the daily limit Rs {guards['max_daily_loss_inr']:,.2f}; no new armed trades today."
            )
        if guards["trades_today"] >= guards["max_trades_per_day"]:
            raise ValueError(
                f"Daily paper trade limit reached ({guards['trades_today']}/{guards['max_trades_per_day']}); no new armed trades today."
            )
        if guards["open_trades"] >= guards["max_open_trades"]:
            raise ValueError(
                f"Open paper trade limit reached ({guards['open_trades']}/{guards['max_open_trades']}); close or cancel one first."
            )
        projected_risk = guards["open_planned_risk_inr"] + planned_risk_inr
        if projected_risk > guards["max_open_risk_inr"]:
            raise ValueError(
                f"Open paper risk limit exceeded: Rs {projected_risk:,.2f} > Rs {guards['max_open_risk_inr']:,.2f} "
                f"(existing Rs {guards['open_planned_risk_inr']:,.2f} + new Rs {planned_risk_inr:,.2f})."
            )
        store.setdefault("trades", []).insert(0, record)
        _save_unlocked(store)
    return record


def _direction_sign(trade: Mapping[str, Any]) -> int:
    return 1 if str(trade.get("direction")).upper() == "LONG" else -1


def _log_update(trade: dict[str, Any], now: datetime, note: str) -> None:
    updates = trade.setdefault("updates", [])
    updates.append({"at": _fmt_dt(now), "note": note})
    if len(updates) > 30:
        del updates[:-30]


def _apply_close(
    trade: dict[str, Any],
    exit_price: float,
    now: datetime,
    status: str,
    exit_reason: str,
    *,
    note_prefix: str = "",
) -> None:
    direction = str(trade.get("direction") or "LONG").upper()
    entry = float(trade.get("entry_price") or trade.get("entry_trigger") or 0.0)
    stop = float(trade.get("stop_loss") or 0.0)
    qty = int(trade.get("qty") or 0)
    gross, net, breakdown = net_pnl_after_costs(
        qty, entry, exit_price, direction, config=trade.get("cost_config")
    )
    risk_amount = abs(entry - stop) * qty
    net_r = net / risk_amount if risk_amount > 0 else 0.0
    trade["status"] = status
    trade["exit_price"] = round(exit_price, 2)
    trade["exit_reason"] = exit_reason
    trade["closed_at"] = _fmt_dt(now)
    trade["closed_at_iso"] = _iso_dt(now)
    trade["gross_pnl"] = round(gross, 2)
    trade["costs_inr"] = round(float(breakdown.get("total_inr") or 0.0), 2)
    trade["cost_breakdown"] = breakdown
    trade["realized_pnl"] = round(net, 2)
    trade["realized_r"] = round(net_r, 3)
    trade["mtm_pnl"] = round(net, 2)
    trade["mtm_r"] = round(net_r, 3)
    prefix = f"{note_prefix} " if note_prefix else ""
    _log_update(
        trade,
        now,
        f"{prefix}Closed {status} at {exit_price:.2f} (gross {gross:+.2f}, costs {float(breakdown.get('total_inr') or 0.0):.2f}, "
        f"net {net:+.2f} INR, {net_r:+.2f}R).",
    )


def evaluate_paper_trades(
    quotes: Mapping[str, float],
    *,
    quote_source: str | Mapping[str, str] = "quote",
    now: datetime | None = None,
    auto_square_off: bool = True,
) -> dict[str, Any]:
    """Evaluate ARMED/OPEN paper trades against the supplied quotes."""
    now = (now or _now_ist()).astimezone(IST)
    source_map = quote_source if isinstance(quote_source, Mapping) else {}
    default_source = "quote" if isinstance(quote_source, Mapping) else str(quote_source)
    booked: list[str] = []
    with LOCK:
        store = _load_unlocked()
        trades = store.get("trades") or []
        kill_switch_active = _guard_snapshot_unlocked(store, now)["kill_switch_active"]
        for trade in trades:
            if not isinstance(trade, dict) or trade.get("status") not in OPEN_STATUSES:
                continue
            symbol = _text(trade.get("symbol")).upper()
            price = _num(quotes.get(symbol)) if quotes else None
            if price is None or price <= 0:
                continue
            direction = str(trade.get("direction")).upper()
            sign = _direction_sign(trade)
            entry_trigger = float(trade.get("entry_trigger") or 0)
            stop = float(trade.get("stop_loss") or 0)
            t1 = float(trade.get("target1") or 0)
            t2 = float(trade.get("target2") or 0)
            qty = int(trade.get("qty") or 0)
            trade["last_price"] = round(price, 2)
            trade["last_price_source"] = source_map.get(symbol, default_source)
            trade["last_checked_at"] = _fmt_dt(now)
            trade["max_price"] = max(float(trade.get("max_price") or price), price)
            trade["min_price"] = min(float(trade.get("min_price") or price), price)

            if trade.get("status") == "ARMED":
                if kill_switch_active:
                    _apply_close(trade, price, now, "CANCELLED", "KILL_SWITCH_DAILY_LOSS")
                    trade["gross_pnl"] = 0.0
                    trade["costs_inr"] = 0.0
                    trade["cost_breakdown"] = None
                    trade["realized_pnl"] = 0.0
                    trade["realized_r"] = 0.0
                    trade["mtm_pnl"] = 0.0
                    trade["mtm_r"] = 0.0
                    _log_update(trade, now, "Cancelled before entry: daily paper loss kill switch active.")
                    booked.append(str(trade.get("symbol")))
                    continue
                triggered = price >= entry_trigger if direction == "LONG" else price <= entry_trigger
                previous_confirmation = (trade.get("confirmation") or {}).get("status")
                confirmation = confirm_paper_entry(symbol, direction, price, entry_trigger, now)
                trade["confirmation"] = confirmation
                if not triggered:
                    if auto_square_off and now.time() >= time(15, 15):
                        trade["status"] = "EXPIRED"
                        trade["exit_reason"] = "NOT_TRIGGERED_BY_SQUARE_OFF"
                        trade["closed_at"] = _fmt_dt(now)
                        trade["closed_at_iso"] = _iso_dt(now)
                        trade["realized_pnl"] = 0.0
                        trade["realized_r"] = 0.0
                        _log_update(trade, now, "Expired without trigger by 15:15 IST.")
                        booked.append(str(trade.get("symbol")))
                    elif auto_square_off and now.time() > ENTRY_CUTOFF:
                        trade["status"] = "EXPIRED"
                        trade["exit_reason"] = "NO_ENTRY_AFTER_CUTOFF"
                        trade["closed_at"] = _fmt_dt(now)
                        trade["closed_at_iso"] = _iso_dt(now)
                        trade["realized_pnl"] = 0.0
                        trade["realized_r"] = 0.0
                        _log_update(trade, now, "Expired without trigger: no fresh entry after 13:00 IST.")
                        booked.append(str(trade.get("symbol")))
                    continue
                if auto_square_off and now.time() > ENTRY_CUTOFF:
                    trade["status"] = "EXPIRED"
                    trade["exit_reason"] = "NO_ENTRY_AFTER_CUTOFF"
                    trade["closed_at"] = _fmt_dt(now)
                    trade["closed_at_iso"] = _iso_dt(now)
                    trade["realized_pnl"] = 0.0
                    trade["realized_r"] = 0.0
                    _log_update(trade, now, "Trigger ignored: no fresh entry after 13:00 IST.")
                    booked.append(str(trade.get("symbol")))
                    continue
                conf_status = str(confirmation.get("status") or "DATA_UNAVAILABLE")
                if REQUIRE_INTRADAY_CONFIRMATION and conf_status != "CONFIRMED":
                    if previous_confirmation != conf_status:
                        reasons = "; ".join(confirmation.get("reasons") or []) or "no confirmation detail"
                        _log_update(
                            trade, now,
                            f"Entry blocked by intraday confirmation ({conf_status}): {reasons}",
                        )
                    continue
                trade["status"] = "OPEN"
                trade["entry_price"] = round(entry_trigger, 2)
                trade["mtm_pnl"] = 0.0
                trade["mtm_r"] = 0.0
                conf_note = (
                    f"confirmation {conf_status} (VWAP {confirmation.get('vwap')}, "
                    f"OR {confirmation.get('or_high')}/{confirmation.get('or_low')}, "
                    f"RVOL {confirmation.get('rel_volume')}x)"
                )
                _log_update(
                    trade, now,
                    f"Triggered {direction} paper fill at {entry_trigger:.2f} (quote {price:.2f}; {conf_note}).",
                )

            entry_price = float(trade.get("entry_price") or entry_trigger)
            risk = abs(entry_price - stop)
            if risk <= 0:
                continue
            t1 = t1 if t1 > 0 else entry_price + sign * 1.5 * risk
            t2 = t2 if t2 > 0 else entry_price + sign * 2.5 * risk

            # Conservative sequence: stop check, then T2, then mark T1.
            stop_hit = price <= stop if direction == "LONG" else price >= stop
            t2_hit = price >= t2 if direction == "LONG" else price <= t2
            t1_hit = price >= t1 if direction == "LONG" else price <= t1
            if t1_hit:
                trade["t1_hit"] = True
                if trade.get("status") == "OPEN":
                    trade["status"] = "T1_HIT"
            pnl = (price - entry_price) * sign * qty
            r_mult = (price - entry_price) * sign / risk
            trade["mtm_pnl"] = round(pnl, 2)
            trade["mtm_r"] = round(r_mult, 3)
            trade["mfe_r"] = round(max(float(trade.get("mfe_r") or 0), r_mult), 3)
            trade["mae_r"] = round(min(float(trade.get("mae_r") or 0), r_mult), 3)

            square_off_due = (
                auto_square_off
                and now.time() >= time(15, 15)
                and now.date() >= datetime.fromisoformat(str(trade.get("created_at_iso"))).astimezone(IST).date()
            )
            if stop_hit:
                reason, close = "STOPPED", True
            elif t2_hit:
                reason, close = "T2_HIT", True
            elif square_off_due:
                reason, close = "SQUARE_OFF", True
            else:
                reason, close = "", False
            if close:
                _apply_close(trade, price, now, reason, reason)
                booked.append(str(trade.get("symbol")))
            elif t1_hit and not trade.get("_t1_logged"):
                trade["_t1_logged"] = True
                _log_update(trade, now, f"T1 reached at {price:.2f}; trailing toward T2/stop.")
        _save_unlocked(store)
    return paper_book_response(now=now)


def mark_paper_book(
    quotes: Mapping[str, float] | None = None,
    *,
    quote_fetcher: Any | None = None,
    quote_source: str = "quote",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Fetch quotes for active paper trades (or use supplied quotes), then evaluate."""
    now = now or _now_ist()
    with LOCK:
        store = _load_unlocked()
        active_symbols = sorted({
            _text(t.get("symbol")).upper()
            for t in store.get("trades") or []
            if isinstance(t, dict) and t.get("status") in OPEN_STATUSES
        })
    provided = {str(k).upper(): float(v) for k, v in (quotes or {}).items() if _num(v) is not None}
    warnings: list[str] = []
    quote_sources: dict[str, str] = {sym: "provided" for sym in provided}
    missing = [s for s in active_symbols if s not in provided]
    if missing:
        fetched, sources, fetch_warnings = (quote_fetcher or fetch_live_stock_quotes)(missing)
        provided.update({k: float(v) for k, v in fetched.items() if _num(v) is not None})
        quote_sources.update(sources)
        warnings.extend(fetch_warnings)
    response = evaluate_paper_trades(provided, quote_source=quote_sources, now=now)
    response["quotes_used"] = {k: round(v, 2) for k, v in sorted(provided.items())}
    response["quote_sources"] = quote_sources
    response["warnings"] = warnings
    return response


def _enrich_trade(trade: dict[str, Any]) -> dict[str, Any]:
    item = dict(trade)
    item.pop("_t1_logged", None)
    if item.get("status") in ("OPEN", "T1_HIT") and item.get("last_price") and item.get("entry_price"):
        sign = _direction_sign(item)
        qty = int(item.get("qty") or 0)
        risk = abs(float(item["entry_price"]) - float(item.get("stop_loss") or 0))
        pnl = (float(item["last_price"]) - float(item["entry_price"])) * sign * qty
        item["mtm_pnl"] = round(pnl, 2)
        item["mtm_r"] = round((float(item["last_price"]) - float(item["entry_price"])) * sign / risk, 3) if risk > 0 else 0.0
    item["is_open"] = item.get("status") in OPEN_STATUSES
    return item


def paper_book_response(*, now: datetime | None = None) -> dict[str, Any]:
    now = now or _now_ist()
    with LOCK:
        store = _load_unlocked()
    trades = [_enrich_trade(t) for t in store.get("trades") or [] if isinstance(t, dict)]
    open_trades = [t for t in trades if t.get("is_open")]
    closed_trades = [t for t in trades if not t.get("is_open")]
    unrealized = sum(float(t.get("mtm_pnl") or 0.0) for t in open_trades if t.get("status") in ("OPEN", "T1_HIT"))
    realized_values = [float(t.get("realized_pnl") or 0.0) for t in closed_trades if t.get("status") != "CANCELLED"]
    realized = sum(realized_values)
    closed_r = [float(t.get("realized_r") or 0.0) for t in closed_trades if t.get("realized_r") is not None and t.get("status") != "CANCELLED"]
    wins = [r for r in closed_r if r > 0]
    open_risk = sum(float(t.get("planned_risk_inr") or 0.0) for t in open_trades if t.get("status") in ("ARMED", "OPEN", "T1_HIT"))
    total_costs = sum(float(t.get("costs_inr") or 0.0) for t in closed_trades if t.get("status") != "CANCELLED")
    summary = {
        "open_count": len(open_trades),
        "armed_count": sum(1 for t in open_trades if t.get("status") == "ARMED"),
        "active_count": sum(1 for t in open_trades if t.get("status") in ("OPEN", "T1_HIT")),
        "closed_count": len(closed_trades),
        "unrealized_pnl_inr": round(unrealized, 2),
        "realized_pnl_inr": round(realized, 2),
        "total_pnl_inr": round(unrealized + realized, 2),
        "total_costs_inr": round(total_costs, 2),
        "open_planned_risk_inr": round(open_risk, 2),
        "closed_expectancy_r": round(sum(closed_r) / len(closed_r), 3) if closed_r else None,
        "closed_win_rate_pct": round(len(wins) / len(closed_r) * 100.0, 2) if closed_r else None,
        "closed_total_r": round(sum(closed_r), 3),
    }
    with LOCK:
        store = _load_unlocked()
        guards = _guard_snapshot_unlocked(store, now)
    return {
        "contract_version": "futures-playbook-paper-1.1",
        "updated_at": _fmt_dt(now),
        "trades": trades,
        "open_trades": open_trades,
        "closed_trades": closed_trades,
        "summary": summary,
        "guards": guards,
    }


def close_paper_trade(
    trade_id: str,
    *,
    price: float | None = None,
    quotes: Mapping[str, float] | None = None,
    quote_fetcher: Any | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    now = now or _now_ist()
    with LOCK:
        store = _load_unlocked()
        trade = next((t for t in store.get("trades") or [] if isinstance(t, dict) and t.get("id") == trade_id), None)
        if trade is None:
            return None
        if trade.get("status") not in OPEN_STATUSES:
            raise ValueError("Paper trade is already closed.")
    price = _num(price)
    if price is None and quotes:
        price = _num(quotes.get(_text(trade.get("symbol")).upper()))
    if price is None:
        fetched, _sources, _warnings = (quote_fetcher or fetch_live_stock_quotes)([trade["symbol"]])
        price = _num(fetched.get(_text(trade.get("symbol")).upper()))
    if price is None or price <= 0:
        price = _num(trade.get("last_price"))
    if price is None or price <= 0:
        raise ValueError("No price available to close paper trade; refresh quotes first.")
    with LOCK:
        store = _load_unlocked()
        trade = next((t for t in store.get("trades") or [] if isinstance(t, dict) and t.get("id") == trade_id), None)
        if trade is None:
            return None
        sign = _direction_sign(trade)
        if trade.get("status") == "ARMED":
            trade["status"] = "CANCELLED"
            trade["exit_reason"] = "CANCELLED_BEFORE_ENTRY"
            trade["closed_at"] = _fmt_dt(now)
            trade["closed_at_iso"] = _iso_dt(now)
            trade["realized_pnl"] = 0.0
            trade["realized_r"] = 0.0
            _log_update(trade, now, "Cancelled before trigger.")
        else:
            _apply_close(trade, price, now, "MANUAL_CLOSED", "MANUAL_CLOSE", note_prefix="Manual close:")
        _save_unlocked(store)
    return paper_book_response(now=now)


def cancel_paper_trade(trade_id: str, *, now: datetime | None = None) -> dict[str, Any] | None:
    now = now or _now_ist()
    with LOCK:
        store = _load_unlocked()
        trade = next((t for t in store.get("trades") or [] if isinstance(t, dict) and t.get("id") == trade_id), None)
        if trade is None:
            return None
        if trade.get("status") not in OPEN_STATUSES:
            raise ValueError("Paper trade is already closed.")
        trade["status"] = "CANCELLED"
        trade["exit_reason"] = "CANCELLED_BY_USER"
        trade["closed_at"] = _fmt_dt(now)
        trade["closed_at_iso"] = _iso_dt(now)
        trade["realized_pnl"] = 0.0
        trade["realized_r"] = 0.0
        _log_update(trade, now, "Cancelled by user.")
        _save_unlocked(store)
    return paper_book_response(now=now)


def stock_quote_snapshot(symbols: list[str]) -> dict[str, Any]:
    """NSE MCP live stock quote snapshot for playbook cards (with EOD reference)."""
    cleaned = sorted({str(s).strip().upper() for s in symbols if str(s).strip()})
    snapshot = get_nse_stock_quotes(cleaned, background_if_cold=True)
    nse_quotes: Mapping[str, Mapping[str, Any]] = snapshot.get("quotes") or {}
    warnings = list(snapshot.get("warnings") or [])
    tech: dict[str, Mapping[str, Any]] = {}
    try:
        frames = load_playbook_frames()
        tech = _by_symbol(frames.get("technical"))
    except Exception:
        tech = {}
    items: dict[str, dict[str, Any]] = {}
    fallback_used = False
    for symbol in cleaned:
        info = nse_quotes.get(symbol) or {}
        live_price = _num(info.get("price"))
        source = "nse_mcp" if live_price is not None else "unavailable"
        eod_close = _num((tech.get(symbol) or {}).get("close_now"))
        if live_price is None and eod_close is not None and eod_close > 0:
            live_price = round(eod_close, 2)
            source = "eod_close"
            fallback_used = True
        change_pct = (
            round((live_price - eod_close) / eod_close * 100.0, 2)
            if live_price is not None and eod_close not in (None, 0)
            else None
        )
        if change_pct is None and info.get("change_pct") is not None:
            change_pct = info.get("change_pct")
        items[symbol] = {
            "price": round(live_price, 2) if live_price is not None else None,
            "source": source,
            "eod_close": round(eod_close, 2) if eod_close is not None else None,
            "change_pct": change_pct,
            "live": bool(info.get("live")) if source == "nse_mcp" else False,
            "market_open": bool(snapshot.get("market_open")),
            "quote_date": info.get("quote_date"),
            "quote_time": info.get("quote_time"),
            "timestamp": info.get("timestamp"),
            "stale": bool(info.get("stale")) if source == "nse_mcp" else True,
        }
    if fallback_used:
        warnings.append(
            "NSE MCP stock quotes unavailable for some symbols; used latest EOD close fallback (source=eod_close)."
        )
    fetched_at = snapshot.get("fetched_at")
    if not fetched_at or fetched_at == "—" or not snapshot.get("fetched_at_epoch"):
        fetched_at = _fmt_dt(_now_ist())
    return {
        "quotes": items,
        "market_open": bool(snapshot.get("market_open")),
        "status": snapshot.get("status") or ("live" if snapshot.get("market_open") else "closed"),
        "fetched_at": fetched_at,
        "updated_at": snapshot.get("updated_at") or "",
        "warnings": warnings,
    }


def fetch_live_stock_quotes(symbols: list[str]) -> tuple[dict[str, float], dict[str, str], list[str]]:
    """Best-effort NSE MCP quote lookup + labelled EOD-close fallback."""
    symbols = sorted({str(s).strip().upper() for s in symbols if str(s).strip()})
    if not symbols:
        return {}, {}, []
    snapshot = get_nse_stock_quotes(symbols)
    quotes: dict[str, float] = {}
    sources: dict[str, str] = {}
    warnings = list(snapshot.get("warnings") or [])
    for sym, info in (snapshot.get("quotes") or {}).items():
        price = _num(info.get("price"))
        if price is not None and price > 0:
            quotes[sym] = round(price, 2)
            sources[sym] = "nse_mcp"
    missing = [s for s in symbols if s not in quotes]
    if missing:
        try:
            frames = load_playbook_frames()
            tech = _by_symbol(frames.get("technical"))
            for sym in missing:
                row = tech.get(sym) or {}
                price = _num(row.get("close_now"))
                if price is not None and price > 0:
                    quotes[sym] = round(price, 2)
                    sources[sym] = "eod_close"
            if any(sources.get(s) == "eod_close" for s in missing):
                warnings.append(
                    "NSE MCP stock quotes unavailable for some symbols; used latest EOD close fallback (source=eod_close)."
                )
        except Exception:
            pass
    return quotes, sources, warnings


def _load_journal_unlocked() -> dict[str, Any]:
    path = Path(PAPER_JOURNAL_PATH)
    if not path.exists():
        return {"version": 1, "days": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"version": 1, "days": {}}
    if not isinstance(raw, dict) or not isinstance(raw.get("days"), dict):
        return {"version": 1, "days": {}}
    return raw


def _save_journal_unlocked(store: dict[str, Any]) -> None:
    path = Path(PAPER_JOURNAL_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def snapshot_eod_journal(now: datetime | None = None) -> dict[str, Any]:
    """Persist an immutable day snapshot of the Paper Book (one entry per date)."""
    now = (now or _now_ist()).astimezone(IST)
    book = paper_book_response(now=now)
    day = now.date().isoformat()
    snapshot = {
        "date": day,
        "generated_at": _fmt_dt(now),
        "summary": book.get("summary"),
        "guards": book.get("guards"),
        "open_trades": book.get("open_trades") or [],
        "closed_trades": book.get("closed_trades") or [],
        "trade_count": len(book.get("trades") or []),
        "paper_only": True,
    }
    with LOCK:
        journal = _load_journal_unlocked()
        journal["days"][day] = snapshot
        journal["version"] = 1
        _save_journal_unlocked(journal)
    return snapshot


def paper_journal_response() -> dict[str, Any]:
    with LOCK:
        journal = _load_journal_unlocked()
    days = journal.get("days") or {}
    ordered = [days[k] for k in sorted(days.keys(), reverse=True)]
    return {
        "contract_version": "futures-playbook-paper-journal-1.0",
        "days": ordered,
        "saved_days": len(ordered),
    }
