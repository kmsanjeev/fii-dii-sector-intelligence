"""Pure, vectorized multi-factor risk and stress calculations.

Inputs are historical *returns* indexed by date. Use :func:`prices_to_returns`
when local CSV inputs contain prices. This module deliberately owns no file
I/O, logging, persistence, broker integration, or portfolio state.
"""

from __future__ import annotations

from typing import Mapping, Sequence, TypedDict

import numpy as np
import pandas as pd


class FactorModelResult(TypedDict):
    """Estimated factor model components."""

    beta: pd.DataFrame
    factor_covariance: np.ndarray
    specific_covariance: np.ndarray
    specific_variance: pd.Series
    residual_returns: pd.DataFrame
    aligned_asset_returns: pd.DataFrame
    aligned_factor_returns: pd.DataFrame


class MonteCarloVaRResult(TypedDict):
    """Summary of a vectorized factor Monte Carlo run."""

    var_95: float
    var_99: float
    es_95: float
    es_99: float
    simulations: int
    horizon_days: int
    portfolio_return_mean: float
    portfolio_return_std: float


def prices_to_returns(prices: pd.DataFrame) -> pd.DataFrame:
    """Convert positive daily prices to simple returns without look-ahead.

    Invalid prices become missing, and the first return is removed. Missing
    observations are not forward-filled because doing so would manufacture a
    price observation and can distort return covariance.
    """
    if not isinstance(prices, pd.DataFrame):
        raise TypeError("prices must be a pandas.DataFrame")
    numeric = prices.apply(pd.to_numeric, errors="coerce")
    numeric = numeric.replace([np.inf, -np.inf, 0.0], np.nan)
    return numeric.sort_index().pct_change(fill_method=None).dropna(how="all")


def _aligned_returns(
    asset_returns: pd.DataFrame,
    factor_returns: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return finite, complete, date-aligned asset and factor return panels."""
    if not isinstance(asset_returns, pd.DataFrame) or not isinstance(factor_returns, pd.DataFrame):
        raise TypeError("asset_returns and factor_returns must be pandas.DataFrame objects")
    if asset_returns.empty or factor_returns.empty:
        raise ValueError("asset_returns and factor_returns must not be empty")
    if asset_returns.columns.has_duplicates or factor_returns.columns.has_duplicates:
        raise ValueError("asset and factor column names must be unique")

    assets = asset_returns.apply(pd.to_numeric, errors="coerce")
    factors = factor_returns.apply(pd.to_numeric, errors="coerce")
    aligned = assets.join(factors, how="inner", lsuffix="__asset", rsuffix="__factor")
    aligned = aligned.replace([np.inf, -np.inf], np.nan).dropna(how="any").sort_index()
    if aligned.empty:
        raise ValueError("no complete aligned observations remain after NaN removal")
    n_assets = assets.shape[1]
    return aligned.iloc[:, :n_assets], aligned.iloc[:, n_assets:]


def estimate_factor_model(
    asset_returns: pd.DataFrame,
    factor_returns: pd.DataFrame,
    *,
    include_intercept: bool = False,
) -> FactorModelResult:
    """Estimate ``R = F @ B.T + E`` using vectorized multivariate OLS.

    Returns ``B`` as an asset-by-factor DataFrame, the sample factor covariance
    matrix ``Sigma`` (``ddof=1``), diagonal specific covariance ``Omega``, and
    aligned residual observations. By default no intercept is added. Set
    ``include_intercept=True`` to add an explicit ``ALPHA`` factor.
    """
    assets, factors = _aligned_returns(asset_returns, factor_returns)
    if include_intercept:
        factors = factors.copy()
        factors.insert(0, "ALPHA", 1.0)
    if assets.shape[0] <= factors.shape[1]:
        raise ValueError("at least factor_count + 1 complete observations are required")

    factor_matrix = factors.to_numpy(dtype=np.float64)
    asset_matrix = assets.to_numpy(dtype=np.float64)
    coefficients = np.linalg.lstsq(factor_matrix, asset_matrix, rcond=None)[0]
    residual_matrix = asset_matrix - (factor_matrix @ coefficients)
    factor_covariance = factors.cov(ddof=1).to_numpy(dtype=np.float64)
    specific_variance = pd.Series(
        residual_matrix.var(axis=0, ddof=1), index=assets.columns, name="specific_variance"
    )
    specific_covariance = np.diag(specific_variance.to_numpy(dtype=np.float64))
    beta = pd.DataFrame(coefficients.T, index=assets.columns, columns=factors.columns)
    residual_returns = pd.DataFrame(residual_matrix, index=assets.index, columns=assets.columns)

    return {
        "beta": beta,
        "factor_covariance": factor_covariance,
        "specific_covariance": specific_covariance,
        "specific_variance": specific_variance,
        "residual_returns": residual_returns,
        "aligned_asset_returns": assets,
        "aligned_factor_returns": factors,
    }


def build_total_covariance(
    beta: pd.DataFrame | np.ndarray,
    factor_covariance: np.ndarray,
    specific_covariance: np.ndarray,
) -> np.ndarray:
    """Construct ``B @ Sigma @ B.T + Omega`` and symmetrize round-off noise."""
    beta_matrix = beta.to_numpy(dtype=np.float64) if isinstance(beta, pd.DataFrame) else np.asarray(beta, dtype=np.float64)
    sigma = np.asarray(factor_covariance, dtype=np.float64)
    omega = np.asarray(specific_covariance, dtype=np.float64)
    if beta_matrix.ndim != 2 or sigma.shape != (beta_matrix.shape[1], beta_matrix.shape[1]):
        raise ValueError("beta and factor_covariance dimensions are incompatible")
    if omega.shape != (beta_matrix.shape[0], beta_matrix.shape[0]):
        raise ValueError("specific_covariance must be square with one row per asset")
    _validate_positive_semidefinite(sigma, "factor covariance")
    _validate_positive_semidefinite(omega, "specific covariance")
    total = beta_matrix @ sigma @ beta_matrix.T + omega
    total = (total + total.T) / 2.0
    _validate_positive_semidefinite(total, "total covariance")
    return total


def _validate_positive_semidefinite(matrix: np.ndarray, name: str, tolerance: float = 1e-10) -> None:
    """Reject materially invalid covariance matrices; tolerate round-off only."""
    if not np.isfinite(matrix).all():
        raise ValueError(f"{name} contains non-finite values")
    minimum_eigenvalue = float(np.linalg.eigvalsh((matrix + matrix.T) / 2.0).min())
    scale = max(float(np.max(np.abs(matrix))), 1.0)
    if minimum_eigenvalue < -tolerance * scale:
        raise ValueError(f"{name} is not positive semidefinite")


def portfolio_variance(
    weights: Sequence[float] | np.ndarray,
    beta: pd.DataFrame | np.ndarray,
    factor_covariance: np.ndarray,
    specific_covariance: np.ndarray,
) -> float:
    """Calculate total portfolio variance using the institutional matrix formula."""
    covariance = build_total_covariance(beta, factor_covariance, specific_covariance)
    vector = np.asarray(weights, dtype=np.float64).reshape(-1)
    if vector.shape[0] != covariance.shape[0] or not np.isfinite(vector).all():
        raise ValueError("weights must be finite and match the number of assets")
    variance = float(vector @ covariance @ vector)
    tolerance = 1e-12 * max(float(np.max(np.abs(covariance))), 1.0)
    if variance < -tolerance:
        raise ValueError("covariance matrix produces materially negative variance")
    return max(variance, 0.0)


def calculate_mcar(
    active_weights: Sequence[float] | np.ndarray,
    active_covariance: np.ndarray,
) -> np.ndarray:
    """Return each asset's signed marginal contribution to active risk.

    The returned vector is the Euler component contribution:
    ``active_weight * (active_covariance @ active_weight) / tracking_error``.
    Its elements sum to total active risk, subject to floating-point error.
    """
    vector = np.asarray(active_weights, dtype=np.float64).reshape(-1)
    covariance = np.asarray(active_covariance, dtype=np.float64)
    if covariance.shape != (vector.size, vector.size):
        raise ValueError("active_covariance must be square and match active_weights")
    if not np.isfinite(vector).all() or not np.isfinite(covariance).all():
        raise ValueError("active weights and covariance must be finite")
    covariance = (covariance + covariance.T) / 2.0
    _validate_positive_semidefinite(covariance, "active covariance")
    tracking_error = float(np.sqrt(max(vector @ covariance @ vector, 0.0)))
    if tracking_error == 0.0:
        return np.zeros_like(vector)
    return vector * (covariance @ vector) / tracking_error


def calculate_active_mcar(
    portfolio_weights: Sequence[float] | np.ndarray,
    benchmark_weights: Sequence[float] | np.ndarray,
    active_covariance: np.ndarray,
) -> np.ndarray:
    """Calculate MCAR after deriving active weights consistently."""
    portfolio = np.asarray(portfolio_weights, dtype=np.float64).reshape(-1)
    benchmark = np.asarray(benchmark_weights, dtype=np.float64).reshape(-1)
    if portfolio.shape != benchmark.shape:
        raise ValueError("portfolio_weights and benchmark_weights must have the same shape")
    return calculate_mcar(portfolio - benchmark, active_covariance)


def replay_factor_shock(
    weights: Sequence[float] | np.ndarray,
    beta: pd.DataFrame,
    shock: Mapping[str, float],
) -> float:
    """Return positive expected drawdown from a factor shock mapping.

    A negative factor shock produces a positive drawdown. Every model factor
    must be supplied; extra shock keys are rejected to prevent silent schema
    mistakes.
    """
    if not isinstance(beta, pd.DataFrame):
        raise TypeError("beta must be a pandas.DataFrame for named shock mapping")
    shock_vector = pd.Series(shock, dtype="float64").reindex(beta.columns)
    if shock_vector.isna().any() or not np.isfinite(shock_vector.to_numpy()).all():
        raise ValueError("shock must provide one finite value for every model factor")
    if set(shock).difference(beta.columns):
        raise ValueError("shock contains factors not present in beta")
    vector = np.asarray(weights, dtype=np.float64).reshape(-1)
    if vector.size != beta.shape[0] or not np.isfinite(vector).all():
        raise ValueError("weights must be finite and match beta rows")
    expected_return = float((beta.to_numpy(dtype=np.float64).T @ vector) @ shock_vector.to_numpy())
    return float(-expected_return)


def monte_carlo_factor_var(
    weights: Sequence[float] | np.ndarray,
    beta: pd.DataFrame | np.ndarray,
    factor_covariance: np.ndarray,
    *,
    specific_covariance: np.ndarray | None = None,
    n_simulations: int = 10_000,
    random_seed: int | None = None,
    horizon_days: int = 1,
) -> MonteCarloVaRResult:
    """Simulate vectorized correlated factor returns and return 95/99% VaR.

    Factor paths are generated as ``Z @ L.T`` where ``L`` is the Cholesky
    factor of ``Sigma``. Specific risk is included when ``specific_covariance``
    is supplied. A tiny diagonal jitter is used only when numerical round-off
    prevents Cholesky decomposition of an otherwise semi-definite matrix.
    """
    if n_simulations < 2 or horizon_days < 1:
        raise ValueError("n_simulations must be at least 2")
    vector = np.asarray(weights, dtype=np.float64).reshape(-1)
    beta_matrix = beta.to_numpy(dtype=np.float64) if isinstance(beta, pd.DataFrame) else np.asarray(beta, dtype=np.float64)
    sigma = np.asarray(factor_covariance, dtype=np.float64)
    if beta_matrix.ndim != 2 or vector.size != beta_matrix.shape[0]:
        raise ValueError("weights and beta dimensions are incompatible")
    if not np.isfinite(vector).all() or not np.isfinite(beta_matrix).all():
        raise ValueError("weights and beta must be finite")
    exposure = beta_matrix.T @ vector
    sigma = (sigma + sigma.T) / 2.0
    if sigma.shape != (exposure.size, exposure.size) or not np.isfinite(sigma).all():
        raise ValueError("factor_covariance has invalid dimensions or values")
    _validate_positive_semidefinite(sigma, "factor covariance")
    try:
        cholesky = np.linalg.cholesky(sigma)
    except np.linalg.LinAlgError:
        jitter = max(float(np.trace(sigma)), 1.0) * 1e-12
        cholesky = np.linalg.cholesky(sigma + jitter * np.eye(sigma.shape[0]))

    rng = np.random.default_rng(random_seed)
    factor_returns = rng.standard_normal((n_simulations, horizon_days, exposure.size)) @ cholesky.T
    portfolio_returns = (factor_returns @ exposure).sum(axis=1)

    if specific_covariance is not None:
        omega = np.asarray(specific_covariance, dtype=np.float64)
        if omega.shape != (vector.size, vector.size) or not np.isfinite(omega).all():
            raise ValueError("specific_covariance has invalid dimensions or values")
        omega = (omega + omega.T) / 2.0
        _validate_positive_semidefinite(omega, "specific covariance")
        specific_cholesky = np.linalg.cholesky(omega + 1e-12 * np.eye(vector.size))
        specific_draws = rng.standard_normal((n_simulations, horizon_days, vector.size)) @ specific_cholesky.T
        portfolio_returns = portfolio_returns + (specific_draws @ vector).sum(axis=1)

    losses = -portfolio_returns
    var_95 = float(np.quantile(losses, 0.95))
    var_99 = float(np.quantile(losses, 0.99))
    return {
        "var_95": var_95,
        "var_99": var_99,
        "es_95": float(losses[losses >= var_95].mean()),
        "es_99": float(losses[losses >= var_99].mean()),
        "simulations": int(n_simulations),
        "horizon_days": int(horizon_days),
        "portfolio_return_mean": float(portfolio_returns.mean()),
        "portfolio_return_std": float(portfolio_returns.std(ddof=1)),
    }