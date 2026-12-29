import numpy as np
import pandas as pd
import pytest

from engines.analytics.enhanced_rrg_engine import calculate_enhanced_rrg
from engines.analytics.max_pain_gex_engine import calculate_max_pain
from engines.fundamentals.altman_zscore_em_engine import calculate_altman_z_score_em
from engines.fundamentals.piotroski_fscore_engine import calculate_piotroski_f_score


def test_rrg_is_vectorized_and_does_not_backfill_missing_prices():
    index = pd.date_range("2026-01-01", periods=20, freq="D")
    asset = pd.Series(np.linspace(100, 120, 20), index=index)
    benchmark = pd.Series(np.linspace(100, 110, 20), index=index)
    asset.iloc[0] = np.nan
    benchmark.iloc[5] = 0.0

    result = calculate_enhanced_rrg(asset, benchmark, span=3, momentum_lookback=2)

    assert result.index.equals(index)
    assert result.loc[index[0], "RS"] != result.loc[index[-1], "RS"]
    assert result["RS_Ratio"].iloc[:2].isna().all()
    assert set(result["Quadrant"].dropna().unique()) <= {"Leading", "Weakening", "Lagging", "Improving", "Unknown"}


def test_max_pain_aggregates_duplicate_strikes_and_nan_oi():
    chain = pd.DataFrame(
        {
            "strikePrice": [100, 100, 110, 120],
            "callOpenInterest": [10, 5, np.nan, 0],
            "putOpenInterest": [0, 5, 20, 10],
        }
    )

    strike, profile = calculate_max_pain(chain)

    assert strike == 110.0
    assert profile["candidate_strike"].tolist() == [100.0, 110.0, 120.0]
    assert np.isfinite(profile["total_pain"]).all()


def test_piotroski_scores_quality_earnings_and_marks_incomplete_rows_unknown():
    healthy = {
        "net_income": 10, "net_income_prev": 5, "total_assets": 100, "total_assets_prev": 100,
        "operating_cash_flow": 20, "long_term_debt": 10, "long_term_debt_prev": 20,
        "current_assets": 30, "current_assets_prev": 20, "current_liabilities": 10,
        "current_liabilities_prev": 10, "shares_outstanding": 10, "shares_outstanding_prev": 10,
        "gross_margin": 0.4, "gross_margin_prev": 0.3, "asset_turnover": 1.2, "asset_turnover_prev": 1.0,
    }
    incomplete = {key: value for key, value in healthy.items()}
    incomplete["total_assets"] = 0

    result = calculate_piotroski_f_score(pd.DataFrame([healthy, incomplete], index=["healthy", "incomplete"]))

    assert result.loc["healthy", "F4_ACCRUAL"] == 1
    assert result.loc["healthy", "F_Score"] == 9
    assert result.loc["incomplete", "Fundamental_Status"] == "Unknown"


def test_altman_em_preserves_negative_equity_as_distress_and_zero_assets_unknown():
    data = pd.DataFrame(
        {
            "working_capital": [-50.0, 0.0], "net_income": [-20.0, 0.0], "ebit": [-10.0, 0.0],
            "total_assets": [100.0, 0.0], "book_value_equity": [-40.0, 0.0], "total_liabilities": [80.0, 10.0],
        },
        index=["distressed", "invalid"],
    )

    result = calculate_altman_z_score_em(data)

    assert result.loc["distressed", "Z_EM_Score"] < 1.10
    assert result.loc["distressed", "Distress_Zone"] == "Distress_Zone"
    assert result.loc["invalid", "Distress_Zone"] == "Unknown"
    assert pd.isna(result.loc["invalid", "Z_EM_Score"])