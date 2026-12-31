from __future__ import annotations

import pandas as pd

from engines.ml import feature_engineering as fe


def test_maps_cover_live_producer_labels():
    assert {
        "LONG_BUILDUP", "SHORT_BUILDUP", "LONG_UNWINDING", "SHORT_COVERING", "NEUTRAL",
    }.issubset(fe.FNO_OI_MAP)
    assert {
        "CHEAP_QUALITY", "FAIR_VALUE", "MODERATE", "EXPENSIVE_OR_WEAK", "UNRATED",
    }.issubset(fe.VALUATION_MAP)
    assert {
        "STRONG_UPTREND", "UPTREND", "CONSOLIDATING", "NEUTRAL",
        "DOWNTREND", "INSUFFICIENT_DATA",
    }.issubset(fe.TREND_MAP)
    assert {
        "LEADING", "EARLY_ROTATION", "STRONG_ACCUMULATION", "PRICE_LED",
        "NEUTRAL", "DISTRIBUTION",
    }.issubset(fe.ROTATION_MAP)


def test_map_ordering_is_sensible():
    assert fe.FNO_OI_MAP["LONG_BUILDUP"] > fe.FNO_OI_MAP["NEUTRAL"] > fe.FNO_OI_MAP["SHORT_BUILDUP"]
    assert fe.FNO_OI_MAP["SHORT_COVERING"] > fe.FNO_OI_MAP["LONG_UNWINDING"]
    assert fe.VALUATION_MAP["CHEAP_QUALITY"] > fe.VALUATION_MAP["FAIR_VALUE"] > fe.VALUATION_MAP["EXPENSIVE_OR_WEAK"]
    assert fe.TREND_MAP["STRONG_UPTREND"] > fe.TREND_MAP["UPTREND"] > fe.TREND_MAP["DOWNTREND"]
    assert fe.ROTATION_MAP["EARLY_ROTATION"] > fe.ROTATION_MAP["NEUTRAL"] > fe.ROTATION_MAP["DISTRIBUTION"]


def test_sector_snapshot_uses_latest_row_per_sector(tmp_path, monkeypatch):
    path = tmp_path / "sector_rotation_intelligence.csv"
    pd.DataFrame([
        {"date": "2026-12-29", "sector": "IT", "combined_score": 10, "rotation_signal": "NEUTRAL"},
        {"date": "2026-12-30", "sector": "IT", "combined_score": 90, "rotation_signal": "LEADING"},
        {"date": "2026-12-29", "sector": "AUTO", "combined_score": 20, "rotation_signal": "DISTRIBUTION"},
        {"date": "2026-12-30", "sector": "AUTO", "combined_score": 40, "rotation_signal": "STRONG_ACCUMULATION"},
    ]).to_csv(path, index=False)
    monkeypatch.setattr(fe, "SECTOR_ROT", path)

    engine = fe.FeatureEngineeringEngine()
    df = pd.DataFrame({"symbol": ["AAA", "BBB"], "sector": ["IT", "AUTO"]})
    out = engine._add_sector_snapshot(df)

    assert len(out) == 2
    it = out[out["sector"] == "IT"].iloc[0]
    auto = out[out["sector"] == "AUTO"].iloc[0]
    assert it["sector_combined_score"] == 90
    assert it["rotation_signal_enc"] == fe.ROTATION_MAP["LEADING"]
    assert auto["sector_combined_score"] == 40
    assert auto["rotation_signal_enc"] == fe.ROTATION_MAP["STRONG_ACCUMULATION"]


def test_fno_features_deduplicates_symbols_and_maps_labels(tmp_path, monkeypatch):
    path = tmp_path / "fno_intelligence.csv"
    pd.DataFrame([
        {"symbol": "AAA", "oi_signal": "LONG_BUILDUP"},
        {"symbol": "AAA", "oi_signal": "LONG_UNWINDING"},
        {"symbol": "BBB", "oi_signal": "SHORT_COVERING"},
        {"symbol": "CCC", "oi_signal": "SHORT_BUILDUP"},
    ]).to_csv(path, index=False)
    monkeypatch.setattr(fe, "FNO_INTEL", path)

    engine = fe.FeatureEngineeringEngine()
    df = pd.DataFrame({"symbol": ["AAA", "BBB", "CCC"]})
    out = engine._add_fno_features(df).set_index("symbol")

    assert len(out) == 3
    assert out.loc["AAA", "fno_oi_signal_enc"] == fe.FNO_OI_MAP["LONG_UNWINDING"]
    assert out.loc["BBB", "fno_oi_signal_enc"] == fe.FNO_OI_MAP["SHORT_COVERING"]
    assert out.loc["CCC", "fno_oi_signal_enc"] == fe.FNO_OI_MAP["SHORT_BUILDUP"]
