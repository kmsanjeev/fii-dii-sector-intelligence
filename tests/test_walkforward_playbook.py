"""Tests for Trade Desk walk-forward fold construction and evaluation."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from engines.backtest.walkforward import (
    build_walkforward_folds,
    evaluate_walkforward,
    metrics_for_trades,
    slice_trades,
)


def _sessions(n: int) -> list[str]:
    start = datetime(2026, 11, 2)
    return [(start + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(n)]


def _trade(day: str, net_r: float, symbol: str = "AAA") -> dict:
    return {
        "symbol": symbol,
        "date": day,
        "entry_time": f"{day} 09:35:00",
        "direction": "LONG",
        "gross_r": net_r + 0.1,
        "net_r": net_r,
    }


def test_build_walkforward_folds_expanding_and_holdout():
    plan = build_walkforward_folds(
        _sessions(63),
        train_sessions=25,
        test_sessions=10,
        step_sessions=10,
        holdout_sessions=8,
    )
    assert plan["sessions_total"] == 63
    assert plan["available_sessions"] == 55
    assert plan["holdout_sessions"] == 8
    assert len(plan["folds"]) == 3
    first, second, third = plan["folds"]
    assert first["train_sessions"] == 25 and first["test_sessions"] == 10
    assert second["train_sessions"] == 35 and third["train_sessions"] == 45
    # Expanding training window always starts at the first session.
    assert first["train_start"] == second["train_start"] == third["train_start"]
    assert first["test_dates"][0] > first["train_end"]
    assert first["train_dates"][-1] < first["test_start"]
    # Test windows do not overlap.
    assert first["test_end"] < second["test_start"]
    assert second["test_end"] < third["test_start"]
    # Holdout is untouched by the last test window.
    assert third["test_end"] < plan["holdout_dates"][0]


def test_build_walkforward_folds_rejects_impossible_windows():
    with pytest.raises(ValueError):
        build_walkforward_folds(_sessions(10), train_sessions=12, test_sessions=2)
    with pytest.raises(ValueError):
        build_walkforward_folds(_sessions(12), train_sessions=10, test_sessions=2, holdout_sessions=1)
    with pytest.raises(ValueError):
        build_walkforward_folds(_sessions(8), train_sessions=5, test_sessions=5, step_sessions=5)


def test_slice_and_metrics_for_trades():
    trades = [
        _trade("2026-11-01", 1.0),
        _trade("2026-11-02", -0.5, "BBB"),
        _trade("2026-11-03", 0.0),
    ]
    sliced = slice_trades(trades, "2026-11-02", "2026-11-03")
    assert [t["symbol"] for t in sliced] == ["BBB", "AAA"]
    metrics = metrics_for_trades(sliced)
    assert metrics["trades"] == 2
    assert metrics["wins"] == 0 and metrics["losses"] == 1
    assert metrics["net_total_r"] == -0.5
    assert metrics["expectancy_r"] == -0.25
    assert metrics["profit_factor"] == 0.0


def test_evaluate_walkforward_selects_on_train_only():
    sessions = _sessions(60)
    plan = build_walkforward_folds(sessions, train_sessions=25, test_sessions=5, step_sessions=5)
    # Each fold's train of config A is positive; config B is negative.
    trades_a = [_trade(day, 1.0, sym) for day in sessions for sym in ("AAA", "BBB", "CCC")]
    trades_b = [_trade(day, -1.0, sym) for day in sessions for sym in ("AAA", "BBB", "CCC")]
    result = evaluate_walkforward(
        {"a": trades_a, "b": trades_b},
        plan,
        min_train_trades=3,
    )
    assert all(f["selected_config"] == "a" for f in result["folds"])
    assert result["oos_summary"]["trades"] == 15 * len(result["folds"])
    assert result["oos_summary"]["net_total_r"] > 0
    assert result["gate"]["all_folds_profitable"] is True
    assert result["status"] == "WALKFORWARD_RESEARCH_PASS"
    # Config B is present in per-fold test metrics for transparency.
    assert result["folds"][0]["config_test_metrics"]["b"]["net_total_r"] == -15.0


def test_evaluate_walkforward_min_train_trades_blocks_selection():
    plan = build_walkforward_folds(_sessions(10), train_sessions=5, test_sessions=2, step_sessions=2)
    trades = [_trade("2026-11-01", 1.0)]  # too few train trades in every fold
    result = evaluate_walkforward({"only": trades}, plan, min_train_trades=5)
    assert all(f["selected_config"] is None for f in result["folds"])
    assert result["status"] == "NOT_VALIDATED"
    assert result["oos_summary"]["trades"] == 0
