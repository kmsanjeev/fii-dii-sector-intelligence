"""Vectorized Altman Emerging Market Z-Score calculation."""

from __future__ import annotations

import numpy as np
import pandas as pd


def calculate_altman_z_score_em(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate the EM score using X2 as return on assets.

    Formula: ``3.25 + 6.56*X1 + 3.26*X2 + 6.72*X3 + 1.05*X4``.
    Invalid denominators yield NaN ratios and an ``Unknown`` zone; negative
    equity is retained as a valid distress signal rather than clipped.
    """
    required = {"working_capital", "net_income", "ebit", "total_assets", "book_value_equity", "total_liabilities"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(f"fundamentals dataframe is missing columns: {sorted(missing)}")

    values = df[list(required)].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
    assets = values["total_assets"].replace(0.0, np.nan)
    liabilities = values["total_liabilities"].replace(0.0, np.nan)
    x1 = values["working_capital"].div(assets)
    x2 = values["net_income"].div(assets)
    x3 = values["ebit"].div(assets)
    x4 = values["book_value_equity"].div(liabilities)
    score = 3.25 + 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * x4

    result = pd.DataFrame(
        {"X1_WorkingCapital_TA": x1, "X2_ROA": x2, "X3_EBIT_TA": x3, "X4_BVEquity_TL": x4, "Z_EM_Score": score},
        index=df.index,
    )
    result["Distress_Zone"] = np.select(
        [score.isna(), score > 2.60, score >= 1.10],
        ["Unknown", "Safe_Zone", "Grey_Zone"],
        default="Distress_Zone",
    )
    return result