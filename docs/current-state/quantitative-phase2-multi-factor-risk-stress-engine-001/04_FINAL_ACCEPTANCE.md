# Final Acceptance

## Decision

`QUANTITATIVE_PHASE2_MULTI_FACTOR_RISK_STRESS_ENGINE_IMPLEMENTED_WITH_CONDITIONS`

## Accepted

- Stateless module added at the approved path.
- Factor exposure, Sigma, Omega, total covariance, portfolio variance, MCAR, shock replay, and Cholesky Monte Carlo VaR are implemented.
- Inputs are aligned and NaN-safe without look-ahead filling.
- No row iteration APIs or standard row loops are used.
- Twenty-three focused quantitative/portfolio/API-gate tests pass under Python 3.11.
- Existing market-data refresh files are untouched; legacy factor/stress engines received behavior-preserving row-iteration refactors.
- Active legacy factor/stress engines no longer use `iterrows()` or `itertuples()`.
- Covariance validity, MCAR derivation, multi-day simulation, Expected Shortfall, and explicit intercept behavior are covered.

## Conditions

- The module expects return panels for factor estimation; use `prices_to_returns` for price DataFrames.
- Monte Carlo VaR is factor-return VaR and includes specific risk only when `specific_covariance` is supplied.
- The default one-period VaR uses simple simulated returns and does not model transaction costs, liquidity, nonlinear derivatives, or time-varying beta.
- The new module is not yet the authoritative API/scheduler implementation; migration remains blocked on output reconciliation and adapter validation.
- Full repository validation has two unrelated existing failures in corporate/freshness tests and one FastAPI/httpx deprecation warning.
- Runtime endpoints remain on the legacy engines until the compatibility adapter and cross-engine comparison gate pass.
- The compatibility adapter exists and is tested, but no feature flag or production route switch has been enabled.
- The feature-mode resolver and reconciliation helpers exist. The API refresh routes use the mode gate and reject non-legacy modes safely; scheduler mode handling and shadow/stateless execution remain pending.