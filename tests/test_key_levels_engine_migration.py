from __future__ import annotations

import pandas as pd

from engines.intelligence import key_levels_engine as kle


def _df(dates):
    rows = []
    for i, dt in enumerate(dates):
        rows.append({
            "date": dt.strftime("%Y-%m-%d"),
            "open": 95.0 + i,
            "high": 100.0 + i,
            "low": 90.0 + i,
            "close": 95.0 + i,
            "volume": 1000 + i * 10,
        })
    return pd.DataFrame(rows)


def test_weekly_uses_previous_week_until_week_completes():
    week1 = pd.bdate_range("2026-01-05", "2026-01-09")
    mid = pd.bdate_range("2026-01-12", "2026-01-14")
    full = pd.bdate_range("2026-01-12", "2026-01-16")

    partial = kle._period_ohlc(_df(list(week1) + list(mid)), "W-FRI")
    assert partial == {"h": 104.0, "l": 90.0, "c": 99.0}

    complete = kle._period_ohlc(_df(list(week1) + list(full)), "W-FRI")
    assert complete == {"h": 109.0, "l": 95.0, "c": 104.0}


def test_monthly_uses_previous_month_mid_month_and_current_on_month_end():
    feb = pd.bdate_range("2026-02-02", "2026-02-27")
    mid_mar = pd.bdate_range("2026-03-02", "2026-03-18")
    full_mar = pd.bdate_range("2026-03-02", "2026-03-31")

    mid_df = _df(list(feb) + list(mid_mar))
    res = kle._period_ohlc(mid_df, "ME")
    assert res["c"] == float(mid_df[mid_df["date"].str.startswith("2026-02")]["close"].iloc[-1])

    full_df = _df(list(feb) + list(full_mar))
    mar = full_df[full_df["date"].str.startswith("2026-03")]
    res_end = kle._period_ohlc(full_df, "ME")
    assert res_end == {"h": float(mar["high"].max()), "l": float(mar["low"].min()), "c": float(mar["close"].iloc[-1])}


def test_symbol_without_atr_history_is_skipped_not_fabricated(tmp_path, monkeypatch):
    dates = pd.bdate_range("2026-01-05", periods=17)
    pq = tmp_path / "TEST.parquet"
    _df(dates).to_parquet(pq, index=False)
    monkeypatch.setattr(kle, "CACHE", tmp_path)

    assert kle._compute_symbol("TEST", None) is None


def test_symbol_with_enough_history_computes_atr(tmp_path, monkeypatch):
    dates = pd.bdate_range("2026-01-05", periods=30)
    pq = tmp_path / "TEST.parquet"
    _df(dates).to_parquet(pq, index=False)
    monkeypatch.setattr(kle, "CACHE", tmp_path)

    result = kle._compute_symbol("TEST", None)
    assert result is not None
    assert result["atr_14"] is not None and result["atr_14"] > 0
    assert result["symbol"] == "TEST"
