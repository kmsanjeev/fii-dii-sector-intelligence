"""Indian stock-futures transaction cost model for paper trades.

Figures are transparent, editable estimates for NSE single-stock futures and
are deliberately conservative.  They are not broker-confirmed contract notes:
* slippage is applied on both entry and exit turnover (default 3 bps/side),
* brokerage defaults to Rs 20 per order (Rs 40 round trip),
* STT 0.02% on sell turnover, exchange 0.00173% on turnover,
* SEBI 0.0001% on turnover, stamp duty 0.002% on buy turnover,
* GST 18% on brokerage + exchange + SEBI charges.
"""

from __future__ import annotations

from typing import Any, Mapping

DEFAULT_COST_CONFIG: dict[str, float] = {
    "slippage_bps_per_side": 3.0,
    "brokerage_per_order": 20.0,
    "stt_sell_bps": 2.0,
    "exchange_bps": 0.173,
    "sebi_bps": 0.01,
    "stamp_buy_bps": 0.2,
    "gst_pct": 18.0,
}


def _merged(config: Mapping[str, Any] | None) -> dict[str, float]:
    merged = dict(DEFAULT_COST_CONFIG)
    if config:
        for key, value in config.items():
            if key in merged:
                try:
                    merged[key] = float(value)
                except (TypeError, ValueError):
                    continue
    return merged


def estimate_futures_costs(
    qty: int,
    entry_price: float,
    exit_price: float,
    direction: str = "LONG",
    *,
    config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a rupee cost breakdown for one round-trip futures paper trade."""
    qty = max(0, int(qty or 0))
    entry = max(0.0, float(entry_price or 0.0))
    exit_ = max(0.0, float(exit_price or 0.0))
    direction = str(direction or "LONG").upper()
    cfg = _merged(config)
    if qty <= 0 or entry <= 0 or exit_ <= 0:
        return {
            "qty": qty,
            "entry_notional_inr": round(entry * qty, 2),
            "exit_notional_inr": round(exit_ * qty, 2),
            "slippage_inr": 0.0,
            "brokerage_inr": 0.0,
            "stt_inr": 0.0,
            "exchange_inr": 0.0,
            "sebi_inr": 0.0,
            "stamp_inr": 0.0,
            "gst_inr": 0.0,
            "total_inr": 0.0,
            "config": cfg,
        }
    entry_notional = entry * qty
    exit_notional = exit_ * qty
    turnover = entry_notional + exit_notional
    if direction == "SHORT":
        buy_notional, sell_notional = exit_notional, entry_notional
    else:
        buy_notional, sell_notional = entry_notional, exit_notional

    slippage = turnover * cfg["slippage_bps_per_side"] / 10_000.0
    brokerage = cfg["brokerage_per_order"] * 2.0
    stt = sell_notional * cfg["stt_sell_bps"] / 10_000.0
    exchange = turnover * cfg["exchange_bps"] / 10_000.0
    sebi = turnover * cfg["sebi_bps"] / 10_000.0
    stamp = buy_notional * cfg["stamp_buy_bps"] / 10_000.0
    gst = (brokerage + exchange + sebi) * cfg["gst_pct"] / 100.0
    total = slippage + brokerage + stt + exchange + sebi + stamp + gst
    return {
        "qty": qty,
        "entry_notional_inr": round(entry_notional, 2),
        "exit_notional_inr": round(exit_notional, 2),
        "slippage_inr": round(slippage, 2),
        "brokerage_inr": round(brokerage, 2),
        "stt_inr": round(stt, 2),
        "exchange_inr": round(exchange, 2),
        "sebi_inr": round(sebi, 2),
        "stamp_inr": round(stamp, 2),
        "gst_inr": round(gst, 2),
        "total_inr": round(total, 2),
        "config": cfg,
    }


def net_pnl_after_costs(
    qty: int,
    entry_price: float,
    exit_price: float,
    direction: str,
    *,
    config: Mapping[str, Any] | None = None,
) -> tuple[float, float, dict[str, Any]]:
    """Return ``(gross_pnl_inr, net_pnl_inr, cost_breakdown)``."""
    sign = 1 if str(direction).upper() == "LONG" else -1
    gross = (float(exit_price) - float(entry_price)) * sign * max(0, int(qty or 0))
    costs = estimate_futures_costs(qty, entry_price, exit_price, direction, config=config)
    net = gross - float(costs["total_inr"])
    return round(gross, 2), round(net, 2), costs
