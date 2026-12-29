# Implementation Record

## Module

`engines/risk/multi_factor_risk_engine.py`

## Public calculations

- `prices_to_returns`: converts positive price panels to simple returns without forward-filling missing prices.
- `estimate_factor_model`: aligns complete observations and estimates `R = F @ B.T + E` with `np.linalg.lstsq`; computes `Sigma` using pandas sample covariance (`ddof=1`) and diagonal `Omega` from residual variance.
- `build_total_covariance`: computes `B @ Sigma @ B.T + Omega`.
- `portfolio_variance`: computes `w.T @ total_covariance @ w`.
- `calculate_mcar`: computes Euler active-risk contribution per asset and reconciles to tracking error.
- `replay_factor_shock`: maps named shocks to factor columns and returns positive drawdown for a negative expected portfolio return.
- `monte_carlo_factor_var`: uses Cholesky factorization and NumPy matrix multiplication to simulate 10,000 paths by default and returns 95%/99% VaR.
- `calculate_active_mcar`: derives active weights from portfolio and benchmark weights before MCAR calculation.

## Data-integrity policy

- Dates are inner-aligned and sorted.
- Incomplete return observations are dropped only after alignment.
- No backward fill or future observation is used.
- Missing shock keys, extra shock keys, invalid dimensions, and non-finite numeric inputs fail explicitly.
- Negative equity is not relevant to this risk seam and is not clipped.

## Remediation completed on 2026-09-03

- Added positive-semidefinite validation for factor, specific, total, and active covariance matrices.
- Materially negative portfolio variance now fails explicitly; only numerical noise is clamped to zero.
- Added optional explicit `ALPHA` factor handling to make intercept policy visible.
- Added multi-day Monte Carlo horizons and 95%/99% Expected Shortfall.
- Added full specific-covariance Cholesky simulation instead of silently discarding off-diagonal specific risk.
- Removed `iterrows()` usage from the active legacy factor and stress engines while preserving their output schemas and missing-history fallback behavior.
- Added `multi_factor_risk_adapter.py` as a non-production compatibility seam that composes the stateless calculations into a stable snapshot-shaped dictionary.
- Added `risk_engine_mode.py` with safe `legacy`/`shadow`/`stateless` resolution; invalid or unset values remain on `legacy`.
- Added `risk_reconciliation.py` for deterministic scalar comparison and tolerance classification.
- Added a fail-closed API gate: only `legacy` mode can execute the current production refresh routes; `shadow` and `stateless` return an explicit migration-not-enabled response until wiring is complete.