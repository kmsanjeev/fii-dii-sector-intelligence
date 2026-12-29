"""Vectorized Piotroski F-Score fundamental quality overlay."""

from __future__ import annotations

import numpy as np
import pandas as pd


def _ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    denominator = denominator.replace([np.inf, -np.inf, 0.0], np.nan)
    return numerator.div(denominator)


def calculate_piotroski_f_score(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate the nine Piotroski signals and conservative total score.

    Required columns are current and prior-year values for net income, total
    assets, long-term debt, current assets/current liabilities, shares issued,
    gross margin, and asset turnover, plus current operating cash flow.
    Missing or invalid inputs score zero and make the status ``Unknown``.
    """
    required = {
        "net_income", "net_income_prev", "total_assets", "total_assets_prev",
        "operating_cash_flow", "long_term_debt", "long_term_debt_prev",
        "current_assets", "current_assets_prev", "current_liabilities",
        "current_liabilities_prev", "shares_outstanding", "shares_outstanding_prev",
        "gross_margin", "gross_margin_prev", "asset_turnover", "asset_turnover_prev",
    }
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(f"fundamentals dataframe is missing columns: {sorted(missing)}")

    values = df[list(required)].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
    roa = _ratio(values["net_income"], values["total_assets"])
    roa_prev = _ratio(values["net_income_prev"], values["total_assets_prev"])
    leverage = _ratio(values["long_term_debt"], values["total_assets"])
    leverage_prev = _ratio(values["long_term_debt_prev"], values["total_assets_prev"])
    liquidity = _ratio(values["current_assets"], values["current_liabilities"])
    liquidity_prev = _ratio(values["current_assets_prev"], values["current_liabilities_prev"])

    comparisons = {
        "F1_ROA": roa > 0,
        "F2_CFO": values["operating_cash_flow"] > 0,
        "F3_DELTA_ROA": roa > roa_prev,
        "F4_ACCRUAL": values["operating_cash_flow"] > values["net_income"],
        "F5_DELTA_LEVER": leverage < leverage_prev,
        "F6_DELTA_LIQUID": liquidity > liquidity_prev,
        "F7_EQ_OFFER": values["shares_outstanding"] <= values["shares_outstanding_prev"],
        "F8_DELTA_MARGIN": values["gross_margin"] > values["gross_margin_prev"],
        "F9_DELTA_TURN": values["asset_turnover"] > values["asset_turnover_prev"],
    }
    result = pd.DataFrame({name: condition.fillna(False).astype("int8") for name, condition in comparisons.items()}, index=df.index)
    result["F_Score"] = result[list(comparisons)].sum(axis=1).astype("int8")
    complete = values.notna().all(axis=1)
    complete &= values["total_assets"].ne(0.0) & values["total_assets_prev"].ne(0.0)
    complete &= values["current_liabilities"].ne(0.0) & values["current_liabilities_prev"].ne(0.0)
    result["Fundamental_Status"] = np.select(
        [~complete, result["F_Score"] >= 8, result["F_Score"] <= 3],
        ["Unknown", "Pristine", "Value_Trap"],
        default="Neutral",
    )
    return result