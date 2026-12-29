"""Compatibility adapter for the stateless multi-factor risk calculations.

This module does not perform file I/O and does not replace the existing API or
daily runners. It provides a stable snapshot-shaped result so callers can
reconcile the new calculations with the legacy file-backed engines before a
runtime migration.
"""

from __future__ import annotations

from typing import Mapping, Sequence

import numpy as np
import pandas as pd

from engines.risk.multi_factor_risk_engine import (
    FactorModelResult,
    calculate_active_mcar,
    estimate_factor_model,
    monte_carlo_factor_var,
    portfolio_variance,
    replay_factor_shock,
)


def build_multi_factor_snapshot(
    asset_returns: pd.DataFrame,
    factor_returns: pd.DataFrame,
    portfolio_weights: Sequence[float] | np.ndarray,
    benchmark_weights: Sequence[float] | np.ndarray,
    *,
    factor_shock: Mapping[str, float] | None = None,
    include_intercept: bool = False,
    monte_carlo_paths: int = 10_000,
    monte_carlo_seed: int | None = None,
    horizon_days: int = 1,
) -> dict:
    """Build a deterministic, API-adapter-friendly multi-factor snapshot."""
    model: FactorModelResult = estimate_factor_model(
        asset_returns, factor_returns, include_intercept=include_intercept
    )
    weights = np.asarray(portfolio_weights, dtype=np.float64).reshape(-1)
    benchmark = np.asarray(benchmark_weights, dtype=np.float64).reshape(-1)
    if weights.shape != benchmark.shape or weights.size != model["beta"].shape[0]:
        raise ValueError("portfolio and benchmark weights must match model assets")

    variance = portfolio_variance(
        weights,
        model["beta"],
        model["factor_covariance"],
        model["specific_covariance"],
    )
    covariance = model["beta"].to_numpy() @ model["factor_covariance"] @ model["beta"].to_numpy().T + model["specific_covariance"]
    mcar = calculate_active_mcar(weights, benchmark, covariance)
    mc = monte_carlo_factor_var(
        weights,
        model["beta"],
        model["factor_covariance"],
        specific_covariance=model["specific_covariance"],
        n_simulations=monte_carlo_paths,
        random_seed=monte_carlo_seed,
        horizon_days=horizon_days,
    )

    snapshot = {
        "method": "STATELESS_MULTI_FACTOR",
        "assets": model["beta"].index.tolist(),
        "factors": model["beta"].columns.tolist(),
        "portfolio_variance": variance,
        "portfolio_volatility": float(np.sqrt(variance)),
        "tracking_error": float(np.sqrt(max((weights - benchmark) @ covariance @ (weights - benchmark), 0.0))),
        "mcar": dict(zip(model["beta"].index.tolist(), mcar.tolist())),
        "monte_carlo": mc,
        "data_observations": int(len(model["aligned_asset_returns"])),
    }
    if factor_shock is not None:
        snapshot["factor_shock_drawdown"] = replay_factor_shock(weights, model["beta"], factor_shock)
    return snapshot