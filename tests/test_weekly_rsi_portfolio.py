"""Unit tests for the weekly RSI portfolio validator."""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from engines.backtest.weekly_rsi_portfolio import compute_metrics, simulate
from engines.rsi_cross.indicators import Bar


def _flat_weekly(symbol: str, n: int = 120) -> list[Bar]:
    start = date(2015, 1, 2)
    bars = []
    for i in range(n):
        d = start + timedelta(weeks=i)
        price = 100.0 + 0.1 * i
        bars.append(Bar(d, price, price + 1, price - 1, price, 10000))
    return bars


def test_no_signal_keeps_capital_flat():
    weekly = {"AAA": _flat_weekly("AAA"), "BBB": _flat_weekly("BBB")}
    res = simulate(weekly, capital=1_000_000.0)
    assert res.trades.empty
    assert res.equity.iloc[-1] == 1_000_000.0
    assert res.equity.min() == 1_000_000.0


def test_compute_metrics_profit_factor_and_drawdown():
    idx = pd.to_datetime(["2022-01-07", "2022-01-14", "2022-01-21", "2022-01-28"])
    eq = pd.Series([100.0, 110.0, 99.0, 120.0], index=idx)
    trades = pd.DataFrame([
        {"exit_date": "2022-01-14", "net_pnl": 10.0, "weeks": 2, "side": "LONG"},
        {"exit_date": "2022-01-21", "net_pnl": -4.0, "weeks": 1, "side": "SHORT"},
        {"exit_date": "2022-01-28", "net_pnl": 8.0, "weeks": 3, "side": "LONG"},
    ])
    m = compute_metrics(eq, trades, start="2022-01-07", end="2022-01-28")
    assert m["total_return_pct"] == 20.0
    assert m["max_drawdown_pct"] == -10.0
    assert m["trades"] == 3
    assert m["win_rate_pct"] == 66.67
    assert m["profit_factor"] == 4.5
    assert m["long_trades"] == 2
    assert m["short_trades"] == 1
