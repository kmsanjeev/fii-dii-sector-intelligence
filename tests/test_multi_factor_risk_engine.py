from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from engines.risk.multi_factor_risk_engine import (
    build_total_covariance,
    calculate_active_mcar,
    calculate_mcar,
    estimate_factor_model,
    monte_carlo_factor_var,
    portfolio_variance,
    prices_to_returns,
    replay_factor_shock,
)
from engines.risk.multi_factor_risk_adapter import build_multi_factor_snapshot
from engines.risk.risk_engine_mode import resolve_risk_engine_mode
from engines.risk.risk_reconciliation import compare_metric, reconcile_scalar_mapping


def _fixture_returns() -> tuple[pd.DataFrame, pd.DataFrame]:
    index = pd.date_range("2026-01-01", periods=12, freq="D")
    factors = pd.DataFrame(
        {"MARKET": np.linspace(-0.02, 0.025, 12), "RATE": np.linspace(0.01, -0.012, 12)}, index=index
    )
    assets = pd.DataFrame(
        {
            "AAA": 1.5 * factors["MARKET"] + 0.5 * factors["RATE"],
            "BBB": -0.5 * factors["MARKET"] + 2.0 * factors["RATE"],
        },
        index=index,
    )
    return assets, factors


def test_estimation_drops_only_incomplete_aligned_observations_and_reconstructs_matrix():
    assets, factors = _fixture_returns()
    assets.loc[assets.index[2], "AAA"] = np.nan
    factors = factors.drop(index=factors.index[0])

    model = estimate_factor_model(assets, factors)
    covariance = build_total_covariance(model["beta"], model["factor_covariance"], model["specific_covariance"])

    assert len(model["aligned_asset_returns"]) == 10
    assert model["beta"].shape == (2, 2)
    assert model["factor_covariance"].shape == (2, 2)
    assert model["specific_covariance"].shape == (2, 2)
    assert np.allclose(covariance, covariance.T)
    assert np.all(np.diag(covariance) >= 0.0)


def test_factor_model_can_include_an_explicit_alpha_factor():
    assets, factors = _fixture_returns()
    model = estimate_factor_model(assets, factors, include_intercept=True)

    assert model["beta"].columns.tolist() == ["ALPHA", "MARKET", "RATE"]
    assert model["aligned_factor_returns"].columns.tolist() == ["ALPHA", "MARKET", "RATE"]


def test_portfolio_variance_matches_direct_institutional_formula_and_mcar_reconciles():
    beta = pd.DataFrame([[1.0, 0.2], [0.4, 1.2], [-0.3, 0.5]], columns=["MKT", "RATE"])
    sigma = np.array([[0.04, 0.01], [0.01, 0.09]])
    omega = np.diag([0.01, 0.02, 0.03])
    weights = np.array([0.5, 0.3, 0.2])
    covariance = build_total_covariance(beta, sigma, omega)

    expected = float(weights @ (beta.to_numpy() @ sigma @ beta.to_numpy().T + omega) @ weights)
    assert portfolio_variance(weights, beta, sigma, omega) == pytest.approx(expected)

    active = np.array([0.2, -0.1, 0.05])
    mcar = calculate_mcar(active, covariance)
    tracking_error = np.sqrt(active @ covariance @ active)
    assert mcar.sum() == pytest.approx(tracking_error)
    assert np.allclose(calculate_active_mcar([0.5, 0.3, 0.2], [0.3, 0.4, 0.15], covariance), calculate_mcar(active, covariance))


def test_factor_shock_is_named_and_returns_positive_drawdown_for_negative_shock():
    beta = pd.DataFrame([[1.0, 0.5], [0.5, 1.0]], index=["AAA", "BBB"], columns=["MARKET", "RATE"])
    drawdown = replay_factor_shock([0.6, 0.4], beta, {"MARKET": -0.10, "RATE": -0.05})

    assert drawdown == pytest.approx(0.115)
    with pytest.raises(ValueError, match="every model factor"):
        replay_factor_shock([0.6, 0.4], beta, {"MARKET": -0.10})


def test_monte_carlo_is_reproducible_and_returns_ordered_var():
    beta = pd.DataFrame([[1.0], [0.5]], columns=["MARKET"])
    sigma = np.array([[0.04]])
    omega = np.diag([0.01, 0.01])

    first = monte_carlo_factor_var([0.6, 0.4], beta, sigma, specific_covariance=omega, n_simulations=10_000, random_seed=7)
    second = monte_carlo_factor_var([0.6, 0.4], beta, sigma, specific_covariance=omega, n_simulations=10_000, random_seed=7)

    assert first == second
    assert first["simulations"] == 10_000
    assert first["horizon_days"] == 1
    assert first["es_99"] >= first["var_99"]
    assert first["var_95"] > 0.0
    assert first["var_99"] >= first["var_95"]


def test_prices_to_returns_does_not_forward_fill_missing_prices():
    prices = pd.DataFrame({"AAA": [100.0, np.nan, 110.0], "BBB": [50.0, 51.0, 52.0]}, index=pd.date_range("2026-01-01", periods=3))
    returns = prices_to_returns(prices)

    assert pd.isna(returns.loc[returns.index[1], "AAA"])
    assert returns.loc[returns.index[1], "BBB"] == pytest.approx(52.0 / 51.0 - 1.0)


def test_invalid_covariance_is_rejected_instead_of_hidden_by_jitter():
    beta = pd.DataFrame([[1.0]], columns=["MARKET"])
    with pytest.raises(ValueError, match="positive semidefinite"):
        monte_carlo_factor_var([1.0], beta, np.array([[-0.01]]), n_simulations=100)


def test_mcar_rejects_an_invalid_active_covariance():
    with pytest.raises(ValueError, match="positive semidefinite"):
        calculate_mcar([1.0], np.array([[-0.01]]))


def test_multi_day_monte_carlo_returns_expected_shortfall():
    beta = pd.DataFrame([[1.0]], columns=["MARKET"])
    result = monte_carlo_factor_var([1.0], beta, np.array([[0.04]]), horizon_days=10, n_simulations=2_000, random_seed=11)

    assert result["horizon_days"] == 10
    assert result["es_95"] >= result["var_95"]
    assert result["es_99"] >= result["var_99"]


def test_compatibility_adapter_returns_snapshot_without_file_io():
    assets, factors = _fixture_returns()
    snapshot = build_multi_factor_snapshot(
        assets,
        factors,
        [0.6, 0.4],
        [0.5, 0.5],
        factor_shock={"MARKET": -0.05, "RATE": -0.02},
        monte_carlo_paths=2_000,
        monte_carlo_seed=13,
    )

    assert snapshot["method"] == "STATELESS_MULTI_FACTOR"
    assert snapshot["data_observations"] == 12
    assert set(snapshot["mcar"]) == {"AAA", "BBB"}
    assert snapshot["monte_carlo"]["simulations"] == 2_000
    assert snapshot["factor_shock_drawdown"] > 0.0


def test_risk_engine_mode_defaults_safely_to_legacy():
    assert resolve_risk_engine_mode("shadow") == "shadow"
    assert resolve_risk_engine_mode("stateless") == "stateless"
    assert resolve_risk_engine_mode("invalid") == "legacy"
    assert resolve_risk_engine_mode("") == "legacy"


def test_nonlegacy_mode_is_not_treated_as_production_ready():
    assert resolve_risk_engine_mode("shadow") != "legacy"
    assert resolve_risk_engine_mode("stateless") != "legacy"


def test_reconciliation_classifies_matching_tolerant_and_material_values():
    assert compare_metric("variance", 1.0, 1.0).status == "MATCH"
    assert compare_metric("variance", 1.0, 1.0000001).status == "WITHIN_TOLERANCE"
    assert compare_metric("variance", 1.0, 1.2).status == "MATERIAL_DIFFERENCE"

    results = reconcile_scalar_mapping(
        {"variance": 1.0, "volatility": 2.0},
        {"variance": 1.0, "volatility": 2.0},
    )
    assert all(item.status == "MATCH" for item in results)