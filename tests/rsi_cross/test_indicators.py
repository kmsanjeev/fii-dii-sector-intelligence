"""Unit tests for the copied RSI/MA indicator and chart helpers."""

from __future__ import annotations

import math
from datetime import date, timedelta

import pytest

from engines.rsi_cross.indicators import (
    Bar,
    build_chart_payload,
    build_chart_svg,
    build_screener_row,
    compute_indicators,
    compute_rsi_tv,
    compute_sma,
    last_cross_info,
    resample_weekly,
)


def _bars(closes, start=date(2024, 1, 1)):
    return [Bar(start + timedelta(days=i), c, c + 1, c - 1, c, 100.0) for i, c in enumerate(closes)]


def test_rsi_tv_is_seeded_with_sma_and_bounded():
    up = [float(i) for i in range(1, 60)]
    rsi = compute_rsi_tv(up, 14)
    assert all(v is None for v in rsi[:14])
    assert rsi[14] == pytest.approx(100.0)
    flat = [100.0] * 40
    flat_rsi = compute_rsi_tv(flat, 14)
    assert flat_rsi[14] == pytest.approx(50.0)
    closes = [100 + (i % 3) for i in range(30)]
    r = compute_rsi_tv(closes, 14)
    assert r[14] is not None and 0 <= r[14] <= 100


def test_sma_handles_leading_none_window():
    values = [None, None, 1.0, 2.0, 3.0, 4.0]
    sma = compute_sma(values, 3)
    assert sma[:4] == [None, None, None, None]
    assert sma[4] == pytest.approx(2.0)
    assert sma[5] == pytest.approx(3.0)


def test_indicators_detect_cross_up_and_down():
    closes = [100 + 8 * math.sin(i / 2.5) + 0.05 * i for i in range(78)] + [105.0]
    ind = compute_indicators(_bars(closes))
    assert ind[-1].cross_up is True and ind[-1].cross_dn is False
    closes_dn = [100 + 8 * math.sin(i / 2.5 + 1.0) + 0.05 * i for i in range(78)] + [85.0]
    ind_dn = compute_indicators(_bars(closes_dn))
    assert ind_dn[-1].cross_dn is True and ind_dn[-1].cross_up is False


def test_weekly_resample_ohlcv_and_label():
    days = [date(2024, 1, d) for d in (1, 2, 3, 4, 5, 8, 9, 10, 11, 12, 15, 16, 17, 18, 19)]
    daily = [Bar(d, 100 + i, 105 + i, 95 + i, 101 + i, 10 + i) for i, d in enumerate(days)]
    weekly = resample_weekly(daily)
    assert len(weekly) == 3
    assert weekly[0].date == date(2024, 1, 5)
    assert weekly[0].open == 100 and weekly[0].close == 105
    assert weekly[0].high == 109 and weekly[0].low == 95
    assert weekly[0].volume == sum(10 + i for i in range(5))
    assert weekly[-1].date == date(2024, 1, 19)
    assert weekly == sorted(weekly, key=lambda b: b.date)


def test_weekly_resample_keeps_last_oi_and_flags_roll():
    days = [date(2024, 1, d) for d in (1, 2, 3, 4, 5, 8)]
    bars = [
        Bar(d, 100, 101, 99, 100, 10, oi=1000 + i * 100, roll=(i == 2),
            contract_expiry="E1" if i < 5 else "E2")
        for i, d in enumerate(days)
    ]
    weekly = resample_weekly(bars)
    assert len(weekly) == 2
    assert weekly[0].oi == 1400 and weekly[0].contract_expiry == "E1" and weekly[0].roll is True
    assert weekly[1].oi == 1500 and weekly[1].contract_expiry == "E2" and weekly[1].roll is False


def test_last_cross_info_reports_direction_and_age():
    closes = [100 + 8 * math.sin(i / 2.5) + 0.05 * i for i in range(78)] + [105.0]
    series = compute_indicators(_bars(closes))
    direction, bars_since = last_cross_info(series)
    assert direction == "up" and bars_since == 0
    assert last_cross_info(series[:-2])[1] >= 2
    assert last_cross_info([]) == ("", None)


def test_build_screener_row_roll_safe_oi_and_fields():
    closes = [100 + 3.0 * math.sin(i / 3.0) + 0.1 * i for i in range(40)]
    bars = [Bar(date(2024, 1, 1) + timedelta(days=i), c, c + 1, c - 1, c, 1000.0 + i, oi=100000 + i * 1000)
            for i, c in enumerate(closes)]
    plain = compute_indicators(bars)
    row = build_screener_row(
        symbol="PLAIN", slug="PLAIN", timeframe="1D", series=plain,
        sector="TEST", nifty_regime="Above SMA200", nifty_close=20000.0, nifty_sma200=19000.0,
    )
    assert row["oi"] == 139000.0 and row["oi_roll"] is False
    assert row["oi_change_pct"] == round((139000.0 / 138000.0 - 1.0) * 100.0, 2)
    assert row["volume"] == 1039.0
    assert row["volume_change_pct"] == round((1039.0 / 1038.0 - 1.0) * 100.0, 2)
    assert row["rsi_gap"] == round(row["rsi"] - row["rsi_ma"], 2)
    assert row["rsi_change"] is not None
    assert row["sector"] == "TEST" and row["nifty_regime"] == "Above SMA200"
    assert row["high_52w"] is not None and row["pos_52w"] is not None

    rolled_bars = list(bars)
    last = rolled_bars[-1]
    rolled_bars[-2] = Bar(last.date - timedelta(days=1), last.close, last.close + 1, last.close - 1, last.close, 100.0,
                          oi=138000.0, contract_expiry="2024-02-22")
    rolled_bars[-1] = Bar(last.date, last.close, last.close + 1, last.close - 1, last.close, 1039.0,
                          oi=500000.0, roll=True, contract_expiry="2024-03-28")
    rolled = build_screener_row(
        symbol="ROLLED", slug="ROLLED", timeframe="1D", series=compute_indicators(rolled_bars)
    )
    assert rolled["oi"] == 500000.0 and rolled["oi_roll"] is True and rolled["oi_change_pct"] is None


def test_candlestick_chart_has_candles_volume_axes_and_payload():
    start = date(2024, 1, 1)
    closes = [100 + 8 * math.sin(i / 2.5) + 0.05 * i for i in range(180)]
    bars = []
    for i, c in enumerate(closes):
        open_price = c - 1.0 if i % 2 == 0 else c + 1.0
        bars.append(Bar(start + timedelta(days=i), open_price, c + 1, c - 1, c, 100.0 + i))
    series = compute_indicators(bars)
    chart_series = series[-120:]
    payload = build_chart_payload(chart_series, "1D")
    svg = build_chart_svg(chart_series, width=1040, height=532, symbol="AAA", timeframe="1D")
    assert svg.count('class="tv-candle tv-up"') + svg.count('class="tv-candle tv-down"') == len(chart_series)
    assert 'class="tv-candle tv-up"' in svg and 'class="tv-candle tv-down"' in svg
    assert svg.count('class="tv-volume"') > 0
    assert "Price (adj) · INR" in svg and "Volume" in svg and "RSI(14) · SMA(14)" in svg
    assert 'id="tvCrosshair"' in svg and 'id="tvTooltip"' in svg
    assert 'class="tv-rsi-line"' in svg and 'class="tv-ma-line"' in svg
    bars_payload = payload["bars"]
    assert len(bars_payload) == 120
    last = bars_payload[-1]
    assert {"d", "ds", "dt", "o", "h", "l", "c", "v", "rsi", "ma"} <= set(last)
    assert last["h"] >= max(last["o"], last["c"]) and last["l"] <= min(last["o"], last["c"])
    assert "15:30 IST" in last["dt"]
    weekly_payload = build_chart_payload(compute_indicators(resample_weekly(bars))[-20:], "1W")
    assert "Week ending" in weekly_payload["bars"][-1]["dt"]
