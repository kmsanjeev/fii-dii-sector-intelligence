from __future__ import annotations

import pandas as pd

from engines.intelligence import trade_conviction_engine as tce


def _score(**overrides):
    base = {
        "trend_signal": None, "prox_52w_high": None, "oi_signal": None,
        "sector_rotation_signal": None, "fii_delta": None, "dii_delta": None,
        "promoter_delta": None, "conviction_signal": None, "valuation_label": None,
        "yoy_profit_pct": None, "yoy_revenue_pct": None, "roe_pct": None,
        "management_score": None, "management_label": None, "ml_bull_run_score": None,
    }
    base.update(overrides)
    return tce._score_row(pd.Series(base))


def test_sector_rotation_current_labels_are_scored():
    neutral = _score(sector_rotation_signal="NEUTRAL")[0]
    assert neutral == 50.0
    assert _score(sector_rotation_signal="STRONG_ACCUMULATION")[0] == neutral + 10
    assert _score(sector_rotation_signal="PRICE_LED")[0] == neutral + 7
    assert _score(sector_rotation_signal="DISTRIBUTION")[0] == neutral - 12
    assert _score(sector_rotation_signal="EARLY_ROTATION")[0] == neutral + 14


def test_valuation_current_labels_are_scored():
    assert _score(valuation_label="EXPENSIVE_OR_WEAK")[0] == 42.0
    assert _score(valuation_label="EXPENSIVE")[0] == 42.0
    assert _score(valuation_label="MODERATE")[0] == 50.0
    assert _score(valuation_label="CHEAP_QUALITY")[0] == 60.0
    assert _score(valuation_label="FAIR_VALUE")[0] == 55.0


def test_conviction_and_management_current_labels_are_scored():
    assert _score(conviction_signal="FII_ACCUMULATION")[0] == 56.0
    assert _score(conviction_signal="STRONG_PROMOTER_FII_BUY")[0] == 56.0
    assert _score(conviction_signal="PROMOTER_SELLING")[0] == 44.0
    assert _score(management_label="WEAK")[0] == 46.0


def test_run_uses_latest_sector_snapshot_and_has_no_duplicate_symbols(tmp_path, monkeypatch):
    bull = tmp_path / "bull_run_probability.csv"
    pd.DataFrame([
        {"symbol": "AAA", "sector": "IT", "as_of_date": "2026-12-30"},
        {"symbol": "BBB", "sector": "AUTO", "as_of_date": "2026-12-30"},
    ]).to_csv(bull, index=False)
    rot = tmp_path / "sector_rotation_intelligence.csv"
    pd.DataFrame([
        {"date": "2026-12-29", "sector": "IT", "rotation_signal": "DISTRIBUTION"},
        {"date": "2026-12-30", "sector": "IT", "rotation_signal": "STRONG_ACCUMULATION"},
        {"date": "2026-12-29", "sector": "AUTO", "rotation_signal": "NEUTRAL"},
        {"date": "2026-12-30", "sector": "AUTO", "rotation_signal": "PRICE_LED"},
    ]).to_csv(rot, index=False)
    output = tmp_path / "trade_conviction_scores.csv"
    missing = tmp_path / "missing.csv"

    monkeypatch.setattr(tce, "BULL_RUN", bull)
    monkeypatch.setattr(tce, "SECTOR_ROTATION", rot)
    monkeypatch.setattr(tce, "OUTPUT", output)
    for name in ("TECHNICAL", "FNO_INTEL", "HOLDING_TRENDS", "VALUATION",
                 "MANAGEMENT", "ML_SCORES"):
        monkeypatch.setattr(tce, name, missing)

    result = tce.run()
    assert result["status"] == "DONE"
    assert result["symbols"] == 2
    out = pd.read_csv(output).set_index("symbol")
    assert len(out) == 2
    assert out.loc["AAA", "sector_rotation_signal"] == "STRONG_ACCUMULATION"
    assert out.loc["BBB", "sector_rotation_signal"] == "PRICE_LED"
    assert out.loc["AAA", "score"] == 60.0
    assert out.loc["BBB", "score"] == 57.0
