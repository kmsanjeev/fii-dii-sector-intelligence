"""
Order Manager -- Phase 24
Order lifecycle: place, cancel, status poll, blotter.

Paper mode: simulates immediate fill at LTP (MARKET) or limit price (LIMIT).
Live mode:  routes through DhanOrderAdapter; requires security_master.json.

All orders (paper + live) are appended to data/execution/orders.csv.
"""

import csv
import json
import os
import shutil
import sys
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger
from engines.execution.risk_engine import RiskResult, check_order, load_config

logger = get_logger(__name__)

EXEC_DIR   = cfg.DATA_DIR / "execution"
ORDERS_CSV = EXEC_DIR / "orders.csv"
PORTFOLIO_INTEL_CSV = cfg.DATA_DIR / "portfolio" / "portfolio_intelligence.csv"
LIVE_GATE_FILE = EXEC_DIR / "live_trading_gate.json"
LIVE_TRADING_ENV = "VEDA_LIVE_TRADING_ENABLED"


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def live_trading_gate() -> dict:
    """Return ``{"allowed": bool, "reason": str}`` for live-order routing.

    Live routing stays closed unless BOTH are present:
      1. ``VEDA_LIVE_TRADING_ENABLED=1`` in the runtime environment.
      2. A governed backtest gate record at ``data/execution/live_trading_gate.json``
         with ``status == "PASSED"``, a non-empty ``evidence`` list, and at least
         one strategy whose ``verdict`` is ``PASS`` (all listed strategies must PASS).

    No live gate record ships with the repository; paper mode remains default.
    """
    if not _env_flag(LIVE_TRADING_ENV):
        return {
            "allowed": False,
            "reason": f"{LIVE_TRADING_ENV} is not enabled",
        }
    if not LIVE_GATE_FILE.exists():
        return {
            "allowed": False,
            "reason": f"governed backtest gate record missing ({LIVE_GATE_FILE.name})",
        }
    try:
        record = json.loads(LIVE_GATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "allowed": False,
            "reason": f"governed backtest gate record unreadable ({type(exc).__name__})",
        }
    if not isinstance(record, dict):
        return {"allowed": False, "reason": "governed backtest gate record must be a JSON object"}
    status = str(record.get("status", "")).strip().upper()
    if status != "PASSED":
        return {
            "allowed": False,
            "reason": f"governed backtest gate status is {status or 'EMPTY'} (must be PASSED)",
        }
    if not str(record.get("validated_on", "")).strip():
        return {"allowed": False, "reason": "governed backtest gate record missing validated_on"}
    evidence = record.get("evidence")
    if not isinstance(evidence, list) or not [e for e in evidence if str(e).strip()]:
        return {"allowed": False, "reason": "governed backtest gate record has no evidence entries"}
    strategies = record.get("strategies")
    if (
        not isinstance(strategies, list)
        or not strategies
        or not all(
            isinstance(s, dict) and str(s.get("verdict", "")).strip().upper() == "PASS"
            for s in strategies
        )
    ):
        return {
            "allowed": False,
            "reason": "governed backtest gate requires at least one strategy and every strategy verdict PASS",
        }
    return {"allowed": True, "reason": "governed live trading gate open"}

_COLS = [
    "order_id", "created_at", "symbol", "sector", "exchange",
    "action", "qty", "price", "order_type",
    "status", "paper", "filled_qty", "avg_fill_price",
    "arrival_price",
    "broker_order_id", "reject_reason", "notes",
]


@dataclass
class Order:
    order_id:        str
    created_at:      str
    symbol:          str
    sector:          str
    exchange:        str
    action:          str
    qty:             int
    price:           float
    order_type:      str
    status:          str        # PENDING | FILLED | CANCELLED | REJECTED
    paper:           bool
    filled_qty:      int   = 0
    avg_fill_price:  float = 0.0
    arrival_price:   float = 0.0   # LTP at decision time -- TCA benchmark (Phase R4)
    broker_order_id: str   = ""
    reject_reason:   str   = ""
    notes:           str   = ""


# ── Persistence ───────────────────────────────────────────────────────────────

def _ensure() -> None:
    EXEC_DIR.mkdir(parents=True, exist_ok=True)
    _migrate_schema()


def _migrate_schema() -> None:
    """One-time migration: add arrival_price column to a pre-R4 orders.csv.
    Old rows get arrival_price=0 -- TCA reports them as NO_ARRIVAL, never guesses."""
    if not ORDERS_CSV.exists():
        return
    with open(ORDERS_CSV, newline="", encoding="utf-8") as f:
        header = f.readline().strip()
    if "arrival_price" in header:
        return
    logger.info("[OrderMgr] Migrating orders.csv schema: adding arrival_price column")
    with open(ORDERS_CSV, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    tmp = ORDERS_CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=_COLS)
        w.writeheader()
        for row in rows:
            row.setdefault("arrival_price", "0.0")
            w.writerow({k: row.get(k, "") for k in _COLS})
    shutil.move(str(tmp), str(ORDERS_CSV))


def _load_orders() -> list[Order]:
    _ensure()
    if not ORDERS_CSV.exists():
        return []
    orders: list[Order] = []
    with open(ORDERS_CSV, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                orders.append(Order(
                    order_id        = row.get("order_id", ""),
                    created_at      = row.get("created_at", ""),
                    symbol          = row.get("symbol", ""),
                    sector          = row.get("sector", ""),
                    exchange        = row.get("exchange", "NSE"),
                    action          = row.get("action", "BUY"),
                    qty             = int(row.get("qty") or 0),
                    price           = float(row.get("price") or 0),
                    order_type      = row.get("order_type", "MARKET"),
                    status          = row.get("status", "PENDING"),
                    paper           = str(row.get("paper", "true")).lower() in ("true", "1", "yes"),
                    filled_qty      = int(row.get("filled_qty") or 0),
                    avg_fill_price  = float(row.get("avg_fill_price") or 0),
                    arrival_price   = float(row.get("arrival_price") or 0),
                    broker_order_id = row.get("broker_order_id", ""),
                    reject_reason   = row.get("reject_reason", ""),
                    notes           = row.get("notes", ""),
                ))
            except Exception as exc:
                logger.warning("[OrderMgr] Skipping malformed row: %s", exc)
    return orders


def _save_orders(orders: list[Order]) -> None:
    _ensure()
    tmp = ORDERS_CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=_COLS)
        w.writeheader()
        for o in orders:
            row = asdict(o)
            row["paper"] = "true" if o.paper else "false"
            w.writerow(row)
    shutil.move(str(tmp), str(ORDERS_CSV))


def _append_order(order: Order) -> None:
    _ensure()
    write_header = not ORDERS_CSV.exists()
    with open(ORDERS_CSV, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=_COLS)
        if write_header:
            w.writeheader()
        row = asdict(order)
        row["paper"] = "true" if order.paper else "false"
        w.writerow(row)


# ── Public API ────────────────────────────────────────────────────────────────

def get_blotter(status_filter: Optional[str] = None, limit: int = 200) -> list[dict]:
    """Return orders most-recent first, optionally filtered by status."""
    orders = _load_orders()
    if status_filter and status_filter.upper() != "ALL":
        orders = [o for o in orders if o.status == status_filter.upper()]
    orders.sort(key=lambda o: o.created_at, reverse=True)
    result = []
    for o in orders[:limit]:
        d = asdict(o)
        d["order_value"] = round(o.qty * (o.avg_fill_price or o.price), 2)
        result.append(d)
    return result


def get_pending_symbols() -> list[str]:
    return [o.symbol for o in _load_orders() if o.status == "PENDING"]


def _holdings_context(portfolio_value: float) -> tuple[dict[str, float], float, str]:
    """Read the portfolio snapshot for sector exposure and cash headroom.

    Returns ``(holdings_by_sector, cash_available, error)``. Missing or invalid
    holdings snapshots return an error string so risk checks fail closed.
    """
    if not PORTFOLIO_INTEL_CSV.exists():
        return {}, 0.0, f"Portfolio holdings snapshot missing ({PORTFOLIO_INTEL_CSV.name})"
    by_sector: dict[str, float] = {}
    total = 0.0
    try:
        with open(PORTFOLIO_INTEL_CSV, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            if not reader.fieldnames or "current_value" not in reader.fieldnames:
                return {}, 0.0, "Portfolio holdings snapshot invalid (missing current_value)"
            for row in reader:
                raw_value = row.get("current_value")
                if raw_value in (None, ""):
                    continue
                value = float(raw_value)
                if value <= 0:
                    continue
                sector = str(row.get("sector") or "UNKNOWN").strip().upper() or "UNKNOWN"
                by_sector[sector] = by_sector.get(sector, 0.0) + value
                total += value
    except (OSError, TypeError, ValueError) as exc:
        return {}, 0.0, f"Portfolio holdings snapshot unreadable ({type(exc).__name__})"
    cash = max(0.0, float(portfolio_value) - total) if portfolio_value > 0 else 0.0
    return by_sector, cash, ""


def place_order(
    symbol: str,
    sector: str,
    action: str,
    qty: int,
    price: float = 0.0,
    order_type: str = "MARKET",
    exchange: str = "NSE",
    notes: str = "",
    portfolio_value: float = 0.0,
) -> dict:
    """
    Place a paper or live order after risk checks.
    Returns {"success": bool, "order_id": str, "message": str}
    Risk checks fail closed on missing holdings/portfolio inputs.
    """
    symbol = str(symbol or "").strip().upper()
    action = str(action or "").strip().upper()
    order_type = str(order_type or "").strip().upper()
    if not symbol:
        return {"success": False, "order_id": "", "message": "Symbol is required"}
    if action not in {"BUY", "SELL"}:
        return {"success": False, "order_id": "", "message": "Action must be BUY or SELL"}
    if isinstance(qty, bool) or not isinstance(qty, int) or qty <= 0:
        return {"success": False, "order_id": "", "message": "Quantity must be a positive integer"}
    if order_type not in {"MARKET", "LIMIT"}:
        return {"success": False, "order_id": "", "message": "Order type must be MARKET or LIMIT"}
    try:
        price = float(price or 0.0)
    except (TypeError, ValueError):
        return {"success": False, "order_id": "", "message": "Price must be numeric"}
    if price < 0:
        return {"success": False, "order_id": "", "message": "Price cannot be negative"}
    if order_type == "LIMIT" and price <= 0:
        return {"success": False, "order_id": "", "message": "LIMIT order requires positive price"}

    risk_cfg = load_config()
    paper    = bool(risk_cfg.get("paper_mode", True))

    if not paper:
        gate = live_trading_gate()
        if not gate["allowed"]:
            msg = f"[BLOCKED] Live order rejected: {gate['reason']}"
            logger.warning("[OrderMgr] %s", msg)
            return {"success": False, "order_id": "", "message": msg}

    # Use config portfolio_value if caller did not supply one
    try:
        portfolio_value = float(portfolio_value or 0.0)
    except (TypeError, ValueError):
        portfolio_value = 0.0
    if portfolio_value <= 0:
        try:
            portfolio_value = float(risk_cfg.get("portfolio_value", 0.0) or 0.0)
        except (TypeError, ValueError):
            portfolio_value = 0.0

    ltp = _fetch_ltp(symbol)
    if paper and order_type == "MARKET" and ltp <= 0:
        return {
            "success": False,
            "order_id": "",
            "message": f"No LTP available for paper MARKET order on {symbol}",
        }
    order_value = qty * (price if price > 0 else ltp)
    holdings_by_sector, cash_available, holdings_err = _holdings_context(portfolio_value)
    if holdings_err:
        msg = f"[BLOCKED] {holdings_err} -- risk checks fail closed"
        logger.warning("[OrderMgr] %s", msg)
        return {"success": False, "order_id": "", "message": msg}

    # Risk check
    risk: RiskResult = check_order(
        symbol             = symbol,
        sector             = sector or "UNKNOWN",
        order_value        = order_value,
        portfolio_value    = portfolio_value,
        cash_available     = cash_available,
        pending_symbols    = get_pending_symbols(),
        holdings_by_sector = holdings_by_sector,
    )

    if not risk.passed:
        logger.warning("[OrderMgr] Risk FAIL %s: %s", symbol, risk.reason)
        return {"success": False, "order_id": "", "message": risk.reason}

    # ADV participation check (Phase R4): soft warning, never blocks
    adv_warning = ""
    try:
        from engines.execution.order_slicer import check_participation
        part = check_participation(symbol, qty)
        if part and part.exceeds:
            adv_warning = (
                f" | WARNING: order is {part.participation_pct:.1f}% of 20d ADV "
                f"(limit {part.max_participation_pct:.0f}%) -- consider slicing "
                f"via /api/execution/slice_plan"
            )
            logger.warning("[OrderMgr] ADV %s: %s x%d = %.1f%% of ADV",
                           symbol, action, qty, part.participation_pct)
    except Exception as exc:
        logger.debug("[OrderMgr] ADV check skipped: %s", exc)

    order_id   = str(uuid.uuid4())[:8].upper()
    created_at = datetime.now(timezone.utc).isoformat()

    if paper:
        fill_price = price if (order_type == "LIMIT" and price > 0) else ltp
        order = Order(
            order_id       = order_id,
            created_at     = created_at,
            symbol         = symbol.upper(),
            sector         = sector or "UNKNOWN",
            exchange       = exchange,
            action         = action.upper(),
            qty            = qty,
            price          = price,
            order_type     = order_type,
            status         = "FILLED",
            paper          = True,
            filled_qty     = qty,
            avg_fill_price = fill_price,
            arrival_price  = ltp,
            notes          = notes,
        )
        _append_order(order)
        msg = f"[PAPER] {action.upper()} {qty} {symbol} @ {fill_price:.2f} filled" + adv_warning
        logger.info("[OrderMgr] %s", msg)
        return {"success": True, "order_id": order_id, "message": msg}

    # Live order via Dhan
    broker_oid, err = _place_dhan(symbol, action, qty, price, order_type, exchange)
    status = "REJECTED" if err else "PENDING"
    order = Order(
        order_id        = order_id,
        created_at      = created_at,
        symbol          = symbol.upper(),
        sector          = sector or "UNKNOWN",
        exchange        = exchange,
        action          = action.upper(),
        qty             = qty,
        price           = price,
        order_type      = order_type,
        status          = status,
        paper           = False,
        arrival_price   = ltp,
        broker_order_id = broker_oid,
        reject_reason   = err,
        notes           = notes,
    )
    _append_order(order)
    if err:
        return {"success": False, "order_id": order_id, "message": err}
    msg = f"[LIVE] {action.upper()} {qty} {symbol} placed (broker_id={broker_oid})" + adv_warning
    logger.info("[OrderMgr] %s", msg)
    return {"success": True, "order_id": order_id, "message": msg}


def cancel_order(order_id: str) -> dict:
    orders = _load_orders()
    target = next((o for o in orders if o.order_id == order_id), None)
    if not target:
        return {"success": False, "message": f"Order {order_id} not found"}
    if target.status != "PENDING":
        return {"success": False, "message": f"Order {order_id} is {target.status} -- cannot cancel"}

    if target.paper:
        target.status = "CANCELLED"
        _save_orders(orders)
        return {"success": True, "message": f"Paper order {order_id} cancelled"}

    err = _cancel_dhan(target.broker_order_id)
    if err:
        return {"success": False, "message": err}
    target.status = "CANCELLED"
    _save_orders(orders)
    return {"success": True, "message": f"Live order {order_id} cancelled"}


def get_order_status(order_id: str) -> Optional[dict]:
    orders = _load_orders()
    target = next((o for o in orders if o.order_id == order_id), None)
    if not target:
        return None
    # Poll broker for live pending orders
    if not target.paper and target.status == "PENDING":
        _poll_status(target, orders)
    d = asdict(target)
    d["order_value"] = round(target.qty * (target.avg_fill_price or target.price), 2)
    return d


# ── Internal helpers ──────────────────────────────────────────────────────────

def _fetch_ltp(symbol: str) -> float:
    """Best-effort LTP from bull_run_probability.csv for paper MARKET fills."""
    try:
        import pandas as pd
        br = cfg.INTELLIGENCE_DIR / "bull_run_probability.csv"
        if br.exists():
            df = pd.read_csv(br, usecols=["symbol", "close_now"])
            row = df[df["symbol"].str.upper() == symbol.upper()]
            if not row.empty:
                return float(row.iloc[0]["close_now"])
    except Exception:
        pass
    return 0.0


def _place_dhan(
    symbol: str, action: str, qty: int,
    price: float, order_type: str, exchange: str,
) -> tuple[str, str]:
    """Returns (broker_order_id, error_str)."""
    try:
        from engines.broker.sync_engine import load_credentials
        from engines.execution.dhan_order_adapter import DhanOrderAdapter
        creds = load_credentials()
    except Exception as exc:
        return ("", f"No broker credentials: {exc}")

    if not isinstance(creds, dict):
        return ("", "No broker credentials configured")
    if creds.get("broker") != "dhan":
        return ("", f"Live orders require Dhan credentials (current: {creds.get('broker')})")

    from engines.execution.dhan_order_adapter import DhanOrderAdapter
    sec_id = DhanOrderAdapter.get_security_id(symbol, exchange)
    if not sec_id:
        return ("", f"security_id not found for {symbol}:{exchange} -- run security-master refresh")

    adapter = DhanOrderAdapter(creds["client_id"], creds["access_token"])
    return adapter.place_order(
        security_id = sec_id,
        exchange    = exchange,
        action      = action,
        qty         = qty,
        order_type  = order_type,
        price       = price if order_type == "LIMIT" else 0.0,
    )


def _cancel_dhan(broker_order_id: str) -> str:
    """Returns error_str ("" on success)."""
    try:
        from engines.broker.sync_engine import load_credentials
        from engines.execution.dhan_order_adapter import DhanOrderAdapter
        creds = load_credentials()
        adapter = DhanOrderAdapter(creds["client_id"], creds["access_token"])
        return adapter.cancel_order(broker_order_id)
    except Exception as exc:
        return str(exc)


def _poll_status(order: Order, all_orders: list[Order]) -> None:
    try:
        from engines.broker.sync_engine import load_credentials
        from engines.execution.dhan_order_adapter import DhanOrderAdapter
        creds   = load_credentials()
        adapter = DhanOrderAdapter(creds["client_id"], creds["access_token"])
        s = adapter.get_order_status(order.broker_order_id)
        if s:
            order.status          = s.get("status", order.status)
            order.filled_qty      = int(s.get("filled_qty", 0))
            order.avg_fill_price  = float(s.get("avg_price", 0.0))
            _save_orders(all_orders)
    except Exception as exc:
        logger.warning("[OrderMgr] Status poll failed: %s", exc)
