"""Tests for the selection-first ORB + OI strategy."""

from __future__ import annotations

import pandas as pd

from engines.backtest.orb_selection_backtest import OrbSelectionConfig, run_orb_selection_backtest


def _long_bars(symbol: str, *, rvol: float, volume: int, oi_path: list[float] | None, day: str = "2026-12-28"):
    times = ["09:15", "09:20", "09:25", "09:30", "09:35", "09:40"]
    rows = {
        "timestamp": [f"{day} {t}:00" for t in times],
        "symbol": [symbol] * len(times),
        "open": [99.0, 99.0, 99.0, 99.5, 101.2, 102.0],
        "high": [100.0, 100.0, 100.0, 101.2, 106.5, 107.0],
        "low": [98.5, 98.5, 98.5, 99.0, 101.0, 102.0],
        "close": [99.5, 99.4, 99.6, 101.0, 104.0, 106.8],
        "volume": [volume] * len(times),
        "rel_volume": [rvol] * len(times),
    }
    if oi_path is not None:
        rows["oi"] = oi_path
    return pd.DataFrame(rows)


def _short_bars(symbol: str, *, rvol: float = 3.0, volume: int = 20_000, day: str = "2026-12-28"):
    times = ["09:15", "09:20", "09:25", "09:30", "09:35", "09:40"]
    return pd.DataFrame({
        "timestamp": [f"{day} {t}:00" for t in times],
        "symbol": [symbol] * len(times),
        "open": [101.0, 101.0, 101.0, 100.5, 98.8, 98.0],
        "high": [101.5, 101.5, 101.5, 101.2, 99.0, 98.2],
        "low": [100.0, 100.0, 100.0, 98.8, 93.5, 92.0],
        "close": [100.5, 100.6, 100.4, 99.0, 96.0, 93.0],
        "volume": [volume] * len(times),
        "rel_volume": [rvol] * len(times),
        "oi": [1000, 1050, 1100, 1200, 1300, 1400],
    })


def test_top_n_selection_takes_only_ranked_symbol():
    aaa = _long_bars("AAA", rvol=3.0, volume=20_000, oi_path=[1000, 1050, 1100, 1200, 1300, 1400])
    bbb = _long_bars("BBB", rvol=1.5, volume=10_000, oi_path=[1000, 1010, 1020, 1030, 1040, 1050])
    bars = pd.concat([aaa, bbb], ignore_index=True)
    result = run_orb_selection_backtest(bars, OrbSelectionConfig(top_n=1, stop_mode="or_opposite"))
    assert result["strategy"] == "ORB_SELECTION_OI"
    assert result["selected_count"] == 1
    assert result["trade_count"] == 1
    trade = result["trades"][0]
    assert trade["symbol"] == "AAA" and trade["direction"] == "LONG"
    assert trade["selection_rank"] == 1
    assert trade["exit_reason"] == "target"
    # Opposite-side stop = opening-range low, not OR midpoint.
    assert trade["stop"] == 98.5
    assert trade["oi_change_pct"] == 10.0
    assert result["metrics"]["wins"] == 1 and result["metrics"]["net_total_r"] > 0

    both = run_orb_selection_backtest(bars, OrbSelectionConfig(top_n=2))
    assert both["selected_count"] == 2 and both["trade_count"] == 2
    assert {t["symbol"] for t in both["trades"]} == {"AAA", "BBB"}


def test_oi_confirmation_fails_closed_when_missing_or_flat():
    missing_oi = _long_bars("AAA", rvol=3.0, volume=20_000, oi_path=None)
    blocked = run_orb_selection_backtest(missing_oi, OrbSelectionConfig(top_n=1, require_oi_confirmation=True))
    assert blocked["trade_count"] == 0
    assert any("OI confirmation fails closed" in w for w in blocked["warnings"])
    allowed = run_orb_selection_backtest(missing_oi, OrbSelectionConfig(top_n=1, require_oi_confirmation=False))
    assert allowed["trade_count"] == 1

    flat_oi = _long_bars("AAA", rvol=3.0, volume=20_000, oi_path=[1000, 1000, 1000, 1000, 1000, 1000])
    flat = run_orb_selection_backtest(flat_oi, OrbSelectionConfig(top_n=1, require_oi_confirmation=True))
    assert flat["trade_count"] == 0

    rising = _long_bars("AAA", rvol=3.0, volume=20_000, oi_path=[1000, 1050, 1100, 1200, 1300, 1400])
    ok = run_orb_selection_backtest(rising, OrbSelectionConfig(top_n=1, require_oi_confirmation=True))
    assert ok["trade_count"] == 1


def test_short_setup_and_or_mid_stop_mode():
    bars = _short_bars("SSS")
    result = run_orb_selection_backtest(
        bars, OrbSelectionConfig(top_n=1, stop_mode="or_opposite", require_oi_confirmation=True)
    )
    assert result["trade_count"] == 1
    trade = result["trades"][0]
    assert trade["direction"] == "SHORT"
    assert trade["stop"] == 101.5  # opposite side of opening range
    assert trade["exit_reason"] == "target"

    mid = run_orb_selection_backtest(
        bars, OrbSelectionConfig(top_n=1, stop_mode="or_mid", require_oi_confirmation=True)
    )
    assert mid["trade_count"] == 1
    assert mid["trades"][0]["stop"] == 100.75  # OR midpoint


def test_no_trades_when_selection_filters_everything():
    aaa = _long_bars("AAA", rvol=0.5, volume=20_000, oi_path=[1000, 1050, 1100, 1200, 1300, 1400])
    result = run_orb_selection_backtest(aaa, OrbSelectionConfig(top_n=5, min_rel_volume=1.5))
    assert result["trade_count"] == 0 and result["selected_count"] == 0
    assert any("No qualifying" in w for w in result["warnings"])
