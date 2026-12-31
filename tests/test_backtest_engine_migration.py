from __future__ import annotations

import pandas as pd

from engines.backtest import backtest_engine as be


def _series(start="2026-01-01", periods=40, growth=1.0):
    dates = pd.bdate_range(start, periods=periods)
    return pd.Series([100.0 + i * growth for i in range(periods)], index=dates)


def test_next_session_date_requires_strictly_later_session():
    s = _series(periods=5)
    assert be._next_session_date(s, s.index[1]) == s.index[2]
    assert be._next_session_date(s, s.index[-1]) is None


def test_trade_row_does_not_use_stale_price_before_horizon_elapsed():
    s = pd.Series(
        [100.0, 110.0, 120.0],
        index=pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-03"]),
    )
    row = be._trade_row("AAA", "IT", pd.Timestamp("2026-01-02"), s, "TEST", entry_price=110.0)
    for h in be.HORIZONS:
        assert row[f"ret_{h}d"] is None


def test_trade_row_computes_only_elapsed_horizons():
    s = _series(periods=100)
    row = be._trade_row("AAA", "IT", s.index[0], s, "TEST", entry_price=float(s.iloc[0]))
    exit_dt = s.index[0] + pd.Timedelta(days=30)
    expected_exit = float(s[s.index <= exit_dt].iloc[-1])
    assert row["ret_30d"] == round((expected_exit - 100.0) / 100.0 * 100, 2)
    assert row["ret_60d"] is not None
    assert row["ret_90d"] is not None
    assert row["ret_180d"] is None
    assert row["ret_365d"] is None


def test_label_screen_is_disabled_for_look_ahead():
    result = be.run_label_screen(label="EMERGING", lookback_days=180)
    assert "LABEL_SCREEN_DISABLED" in result["error"]
    assert "look-ahead" in result["error"]


def test_momentum_enters_next_session_not_signal_close(monkeypatch):
    s = _series(periods=500, growth=1.0)
    monkeypatch.setattr(be, "_load_price_series", lambda symbol: s)
    row = pd.Series({
        "symbol": "AAA", "sector": "IT", "label": "EMERGING", "bull_run_score": 80.0,
    })
    start_dt = s.index[300]
    end_dt = s.index[320]
    trades = be._scan_symbol_momentum(row, start_dt, end_dt, min_ret_30d=1.0, min_ret_365d=5.0)
    assert trades
    first = trades[0]
    expected_entry = s.index[301]
    assert first["entry_date"] == expected_entry.strftime("%Y-%m-%d")
    assert first["entry_price"] == round(float(s.iloc[301]), 2)
