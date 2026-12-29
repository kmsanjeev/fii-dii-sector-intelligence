"""Vectorized Enhanced EMA Relative Rotation Graph calculations."""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd


RRG_COLUMNS = ["RS", "EMA_RS", "RS_Ratio", "ROC", "RS_Momentum", "Quadrant"]
Quadrant = Literal["Leading", "Weakening", "Lagging", "Improving", "Unknown"]


def calculate_enhanced_rrg(
    asset_prices: pd.Series,
    benchmark_prices: pd.Series,
    span: int = 14,
    momentum_lookback: int = 14,
) -> pd.DataFrame:
    """Calculate Enhanced EMA RRG metrics without look-ahead data.

    Inputs are aligned on their union index. Existing observations are carried
    forward only (never backward); zero or non-finite prices are treated as
    unavailable observations. The first ``span - 1`` ratio observations and
    the first ``momentum_lookback`` momentum observations may be NaN because
    their required history does not yet exist.
    """
    if not isinstance(asset_prices, pd.Series) or not isinstance(benchmark_prices, pd.Series):
        raise TypeError("asset_prices and benchmark_prices must be pandas.Series")
    if span < 1 or momentum_lookback < 1:
        raise ValueError("span and momentum_lookback must be positive integers")

    prices = pd.concat(
        [pd.to_numeric(asset_prices, errors="coerce"), pd.to_numeric(benchmark_prices, errors="coerce")],
        axis=1,
        keys=["asset", "benchmark"],
    ).sort_index()
    prices = prices.replace([np.inf, -np.inf, 0.0], np.nan).ffill()

    rs = prices["asset"].div(prices["benchmark"])
    ema_rs = rs.ewm(span=span, adjust=False, min_periods=1).mean()
    mean_ema_rs = ema_rs.rolling(window=span, min_periods=span).mean()
    rs_ratio = 100.0 * ema_rs.div(mean_ema_rs.replace(0.0, np.nan))

    prior_ratio = rs_ratio.shift(momentum_lookback)
    roc = rs_ratio.sub(prior_ratio).div(prior_ratio.replace(0.0, np.nan))
    ema_roc = roc.ewm(span=span, adjust=False, min_periods=1).mean()
    rs_momentum = 100.0 + (100.0 * ema_roc)

    valid = rs_ratio.notna() & rs_momentum.notna()
    conditions = [
        valid & (rs_ratio > 100.0) & (rs_momentum > 100.0),
        valid & (rs_ratio > 100.0) & (rs_momentum <= 100.0),
        valid & (rs_ratio <= 100.0) & (rs_momentum <= 100.0),
        valid & (rs_ratio <= 100.0) & (rs_momentum > 100.0),
    ]
    quadrants = np.select(conditions, ["Leading", "Weakening", "Lagging", "Improving"], default="Unknown")

    return pd.DataFrame(
        {
            "RS": rs,
            "EMA_RS": ema_rs,
            "RS_Ratio": rs_ratio,
            "ROC": roc,
            "RS_Momentum": rs_momentum,
            "Quadrant": quadrants,
        },
        index=prices.index,
    )[RRG_COLUMNS]