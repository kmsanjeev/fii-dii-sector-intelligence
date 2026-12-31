from __future__ import annotations

import math

from engines.backtest.metrics import compute_metrics


def test_empty_and_dropped_trades():
    empty = compute_metrics([])
    assert empty["trade_count"] == 0 and empty["drawdown_basis"] == "empty"

    out = compute_metrics([
        {"ret_90d": 10.0, "entry_date": "2026-01-01"},
        {"ret_90d": None, "entry_date": "2026-02-01"},
    ])
    assert out["trade_count"] == 1
    assert out["total_trades"] == 2
    assert out["dropped_trades"] == 1
    assert out["drawdown_basis"] == "sequential_non_overlapping"
    assert out["max_drawdown"] == 0.0

    undated = compute_metrics([{"ret_90d": 10.0}])
    assert undated["max_drawdown"] is None
    assert undated["drawdown_basis"] == "not_estimable_missing_dates"


def test_per_trade_sharpe_and_sortino_are_not_fake_annualized():
    trades = [
        {"ret_90d": 10.0, "entry_date": "2026-01-01"},
        {"ret_90d": -5.0, "entry_date": "2026-04-05"},
        {"ret_90d": 15.0, "entry_date": "2026-07-10"},
    ]
    out = compute_metrics(trades)
    rets = [10.0, -5.0, 15.0]
    mean = sum(rets) / 3
    std = math.sqrt(sum((r - mean) ** 2 for r in rets) / 2)
    assert out["sharpe"] == round(mean / std, 2)
    downside_dev = math.sqrt(sum(min(r, 0.0) ** 2 for r in rets) / 3)
    assert out["sortino"] == round(mean / downside_dev, 2)
    assert out["annualized"] is False
    assert out["sharpe_basis"] == "per_trade_no_annualization"


def test_profit_factor_none_when_no_losses():
    out = compute_metrics([
        {"ret_90d": 5.0, "entry_date": "2026-01-01"},
        {"ret_90d": 10.0, "entry_date": "2026-04-05"},
    ])
    assert out["profit_factor"] is None
    assert out["sortino"] is None

    mixed = compute_metrics([
        {"ret_90d": 10.0, "entry_date": "2026-01-01"},
        {"ret_90d": -5.0, "entry_date": "2026-04-05"},
    ])
    assert mixed["profit_factor"] == 2.0


def test_sequential_non_overlapping_drawdown_is_estimated():
    trades = [
        {"ret_90d": 10.0, "entry_date": "2026-01-01"},
        {"ret_90d": -20.0, "entry_date": "2026-04-05"},
        {"ret_90d": 10.0, "entry_date": "2026-07-10"},
    ]
    out = compute_metrics(trades)
    assert out["drawdown_basis"] == "sequential_non_overlapping"
    assert out["overlapping_trades"] is False
    assert out["max_drawdown"] == -20.0


def test_overlapping_trades_do_not_compound_into_fake_drawdown():
    trades = [
        {"ret_90d": 10.0, "entry_date": "2026-01-01"},
        {"ret_90d": -20.0, "entry_date": "2026-02-01"},
    ]
    out = compute_metrics(trades)
    assert out["overlapping_trades"] is True
    assert out["drawdown_basis"] == "not_estimable_overlapping_trades"
    assert out["max_drawdown"] is None
