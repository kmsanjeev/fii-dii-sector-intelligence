"""Unit tests for the event-driven ORB+VWAP intraday futures backtester."""

from __future__ import annotations

import pandas as pd

from engines.backtest.intraday_futures_backtest import OrbVwapConfig, run_orb_vwap_backtest


def _bars(times, opens, highs, lows, closes, symbol="AAA", rvol=2.0, day="2026-12-28"):
    return pd.DataFrame({
        "timestamp": [f"{day} {t}:00+05:30" for t in times],
        "symbol": [symbol] * len(times),
        "open": opens, "high": highs, "low": lows, "close": closes,
        "volume": [10_000] * len(times),
        "rel_volume": [rvol] * len(times),
    })


def _long_win_bars(symbol="AAA", day="2026-12-28"):
    return _bars(
        ["09:15", "09:20", "09:25", "09:30", "09:35", "09:40"],
        [99.2, 99.0, 99.5, 99.5, 101.2, 102.0],
        [99.8, 99.2, 100.0, 101.0, 103.0, 106.0],
        [98.5, 98.0, 98.5, 99.3, 101.0, 102.0],
        [99.0, 99.1, 99.8, 101.0, 102.0, 105.5],
        symbol=symbol, day=day,
    )


def _short_win_bars(symbol="BBB", day="2026-12-28"):
    return _bars(
        ["09:15", "09:20", "09:25", "09:30", "09:35", "09:40"],
        [99.0, 99.2, 99.0, 99.0, 96.5, 95.0],
        [99.8, 99.6, 100.0, 99.2, 97.0, 95.5],
        [98.5, 98.8, 98.5, 96.5, 91.0, 90.5],
        [99.5, 99.2, 99.8, 97.0, 95.0, 91.0],
        symbol=symbol, day=day,
    )


def test_long_and_short_orb_vwap_win_and_metrics():
    bars = pd.concat([_long_win_bars(), _short_win_bars()], ignore_index=True)
    result = run_orb_vwap_backtest(bars, OrbVwapConfig(vwap_exit=False))
    assert result["trade_count"] == 2
    metrics = result["metrics"]
    assert metrics["trades"] == 2 and metrics["wins"] == 2
    assert metrics["win_rate_pct"] == 100.0
    assert metrics["long_trades"] == 1 and metrics["short_trades"] == 1
    assert metrics["net_total_r"] > 3.0
    assert metrics["max_drawdown_r"] == 0.0
    trades = {t["direction"]: t for t in result["trades"]}
    assert trades["LONG"]["exit_reason"] == "target"
    assert trades["SHORT"]["exit_reason"] == "target"
    assert trades["LONG"]["gross_r"] > 1.9 and trades["LONG"]["net_r"] > 1.8
    assert trades["SHORT"]["net_r"] > 1.8
    assert trades["LONG"]["entry_time"].startswith("2026-12-28 09:35")
    assert set(result["by_symbol"]) == {"AAA", "BBB"}
    assert result["equity_curve_r"][-1]["cumulative_r"] == metrics["net_total_r"]


def test_relative_volume_filter_blocks_trade():
    bars = _long_win_bars()
    bars["rel_volume"] = 1.0
    result = run_orb_vwap_backtest(bars)
    assert result["trade_count"] == 0
    assert result["metrics"]["trades"] == 0
    assert any("No qualifying" in w for w in result["warnings"])


def test_same_bar_stop_and_target_assumes_stop_first():
    bars = _bars(
        ["09:15", "09:20", "09:25", "09:30", "09:35"],
        [99.0, 99.0, 99.0, 99.5, 101.2],
        [99.8, 99.8, 100.0, 101.0, 106.0],
        [98.5, 98.5, 98.5, 99.0, 98.0],
        [99.0, 99.0, 99.8, 101.0, 100.0],
    )
    result = run_orb_vwap_backtest(bars, OrbVwapConfig(vwap_exit=False))
    assert result["trade_count"] == 1
    trade = result["trades"][0]
    assert trade["exit_reason"] == "stop_same_bar_conservative"
    assert trade["net_r"] < 0
    assert result["metrics"]["losses"] == 1


def test_vwap_exit_and_square_off():
    vwap_bars = _bars(
        ["09:15", "09:20", "09:25", "09:30", "09:35"],
        [99.0, 99.0, 99.0, 99.5, 101.2],
        [99.8, 99.8, 100.0, 102.0, 101.5],
        [98.5, 98.5, 98.5, 99.0, 100.4],
        [99.0, 99.0, 99.8, 101.5, 100.5],
    )
    # Force a rising VWAP above the exit close by using huge volume on the breakout bar.
    vwap_bars.loc[3, "volume"] = 1_000_000
    vwap_bars.loc[4, "volume"] = 1_000
    result = run_orb_vwap_backtest(vwap_bars, OrbVwapConfig(vwap_exit=True))
    assert result["trade_count"] == 1
    assert result["trades"][0]["exit_reason"] == "vwap_exit"

    square = _bars(
        ["09:15", "09:20", "09:25", "09:30", "09:35", "15:15"],
        [99.0, 99.0, 99.0, 99.5, 101.2, 102.0],
        [99.8, 99.8, 100.0, 102.0, 102.5, 102.8],
        [98.5, 98.5, 98.5, 99.0, 100.5, 101.5],
        [99.0, 99.0, 99.8, 101.5, 102.0, 102.4],
    )
    result2 = run_orb_vwap_backtest(square, OrbVwapConfig(vwap_exit=False))
    assert result2["trade_count"] == 1
    assert result2["trades"][0]["exit_reason"] == "square_off"


def test_costs_lower_net_r_and_drawdown_across_days():
    win = _long_win_bars("AAA", "2026-12-28")
    loss = _bars(
        ["09:15", "09:20", "09:25", "09:30", "09:35"],
        [99.0, 99.0, 99.0, 99.5, 101.2],
        [99.8, 99.8, 100.0, 101.0, 101.5],
        [98.5, 98.5, 98.5, 99.0, 98.5],
        [99.0, 99.0, 99.8, 101.0, 99.0],
        symbol="CCC", day="2026-12-29",
    )
    bars = pd.concat([win, loss], ignore_index=True)
    no_costs = run_orb_vwap_backtest(bars, OrbVwapConfig(vwap_exit=False, slippage_bps=0, fee_bps=0))
    with_costs = run_orb_vwap_backtest(bars, OrbVwapConfig(vwap_exit=False, slippage_bps=3, fee_bps=5))
    assert no_costs["trade_count"] == 2 and with_costs["trade_count"] == 2
    assert with_costs["metrics"]["net_total_r"] < no_costs["metrics"]["net_total_r"]
    m = with_costs["metrics"]
    assert m["wins"] == 1 and m["losses"] == 1 and m["win_rate_pct"] == 50.0
    assert m["max_drawdown_r"] > 0
    assert m["profit_factor"] is not None


def test_missing_required_columns_returns_warning():
    result = run_orb_vwap_backtest(pd.DataFrame({"timestamp": [], "open": []}))
    assert result["trade_count"] == 0
    assert result["warnings"]
