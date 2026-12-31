"""Tests for the RSI Cross dry-run strategy and ₹10L capital rules."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from engines.backtest.rsi_cross_strategy import (
    RsiCrossPlanConfig,
    SeedCapitalRules,
    _adx_values,
    _atr_values,
    _summarize_trades,
    run_rsi_cross_plan,
    simulate_seed_capital,
)
from engines.rsi_cross.indicators import Bar


def _synthetic_daily(symbol: str = "AAA", n: int = 320) -> pd.DataFrame:
    rows = []
    start = date(2024, 1, 1)
    price = 100.0
    for i in range(n):
        # Sine wave plus mild uptrend guarantees multiple RSI/SMA crossings.
        target = 100.0 + 18.0 * np.sin(i / 9.0) + 0.05 * i
        open_ = price
        close = float(target)
        high = max(open_, close) * 1.01
        low = min(open_, close) * 0.99
        rows.append({
            "symbol": symbol,
            "trade_date": start + timedelta(days=i),
            "open": round(open_, 4), "high": round(high, 4), "low": round(low, 4),
            "close": round(close, 4), "volume": 10_000.0, "oi": 5000.0,
        })
        price = close
    return pd.DataFrame(rows)


def test_atr_and_trade_summary():
    bars = [
        Bar(date(2026, 1, 1), 100, 102, 99, 101, 10),
        Bar(date(2026, 1, 2), 101, 104, 100, 103, 10),
        Bar(date(2026, 1, 3), 103, 105, 101, 102, 10),
    ]
    atr = _atr_values(bars, 2)
    assert atr[0] is None and atr[1] is not None and atr[2] is not None

    trades = [
        {"entry_date": "2026-01-02", "exit_date": "2026-01-05", "symbol": "AAA",
         "gross_return_pct": 5.0, "net_return_pct": 4.0, "net_r": 1.0, "bars_held": 3},
        {"entry_date": "2026-01-03", "exit_date": "2026-01-06", "symbol": "BBB",
         "gross_return_pct": -3.0, "net_return_pct": -4.0, "net_r": -0.5, "bars_held": 3},
    ]
    summary = _summarize_trades(trades)
    assert summary["trades"] == 2 and summary["wins"] == 1 and summary["win_rate_pct"] == 50.0
    assert summary["gross_win_rate_pct"] == 50.0
    assert summary["total_r"] == 0.5 and summary["expectancy_r"] == 0.25
    assert summary["profit_factor"] == 2.0
    assert summary["max_drawdown_r"] == 0.5


def test_adx_trending_series_has_values_above_20():
    bars = []
    start = date(2026, 1, 1)
    price = 100.0
    for i in range(60):
        open_ = price
        price += 1.0
        bars.append(Bar(start + timedelta(days=i), open_, price + 0.5, open_ - 0.2, price, 1000.0))
    adx = _adx_values(bars, 14)
    assert adx[0] is None and adx[-1] is not None
    assert adx[-1] > 20.0


def test_seed_capital_ranking_and_risk_caps():
    base = {
        "plan": "test", "entry_date": "2026-01-02", "exit_date": "2026-01-09",
        "entry_exec": 100.0, "exit_exec": 105.0, "risk_per_unit": 5.0,
        "net_r": 1.0, "exit_reason": "x", "fee_bps_effective": 0.0,
    }
    weak = {**base, "symbol": "AAA", "rsi_at_entry": 55.0, "rsi_ma_at_entry": 54.0}
    strong = {**base, "symbol": "BBB", "rsi_at_entry": 62.0, "rsi_ma_at_entry": 55.0}
    rules = SeedCapitalRules(
        capital_inr=1_000_000, risk_per_trade_pct=0.5, max_open_positions=1,
        max_open_risk_pct=1.5, max_position_notional_pct=20.0, entry_ranking="rsi_gap_desc",
    )
    out = simulate_seed_capital([weak, strong], rules)
    assert out["taken"] == 1 and out["skipped"] == 1
    assert out["skip_reasons"] == {"max_open_positions": 1}
    pos = out["trades"][0]
    assert pos["symbol"] == "BBB"
    # risk budget 5000 / risk_per_unit 5 = 1000 shares; notional cap 200000/100 = 2000; cash 10000 -> 1000 qty.
    assert pos["qty"] == 1000
    assert pos["planned_risk_inr"] == 5000.0
    assert pos["realized_pnl_inr"] == 5000.0
    assert out["net_pnl_inr"] == 5000.0


def test_seed_capital_notional_cap_and_cash_cap():
    trade = {
        "plan": "test", "symbol": "AAA", "entry_date": "2026-01-02", "exit_date": "2026-01-09",
        "entry_exec": 100.0, "exit_exec": 100.0, "risk_per_unit": 1.0,
        "net_r": 0.0, "exit_reason": "x", "fee_bps_effective": 0.0,
        "rsi_at_entry": 60.0, "rsi_ma_at_entry": 55.0,
    }
    rules = SeedCapitalRules(
        capital_inr=1_000_000, risk_per_trade_pct=0.5, max_open_positions=3,
        max_open_risk_pct=1.5, max_position_notional_pct=20.0,
    )
    out = simulate_seed_capital([trade], rules)
    # Notional cap 20% of 10L = 2L => 2000 shares, less than risk qty 5000.
    assert out["trades"][0]["qty"] == 2000
    assert out["trades"][0]["planned_risk_inr"] == 2000.0


def test_run_rsi_cross_plan_generates_trades_with_next_bar_entry():
    history = _synthetic_daily()
    plan = RsiCrossPlanConfig(name="unit_daily", timeframe="1D", max_hold_bars=5, stop_atr=3.0)
    result = run_rsi_cross_plan(history, config=plan, capital_rules=SeedCapitalRules())
    assert result["plan"] == "unit_daily"
    assert result["metrics"]["trades"] > 0
    for trade in result["trades"]:
        assert trade["entry_date"] > trade["signal_date"]  # next-bar entry, no same-bar lookahead
        assert trade["direction"] == "LONG"
        assert trade["exit_date"] >= trade["entry_date"]
    assert result["capital"]["starting_capital_inr"] == 1_000_000.0
    assert result["capital"]["taken"] >= 0
