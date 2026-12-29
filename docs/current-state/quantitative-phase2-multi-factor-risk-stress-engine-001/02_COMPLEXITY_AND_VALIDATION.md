# Complexity and Validation

## Complexity

Let `T` be observations, `N` assets, `K` factors, and `P` simulations.

- Alignment/cleaning: O(T(N + K))
- OLS exposure estimation: delegated to NumPy linear algebra; normal-equation equivalent is O(TK^2 + K^3 + TKN)
- Factor covariance: O(TK^2)
- Total covariance: O(N^2K + NK^2)
- Portfolio variance/MCAR: O(N^2)
- Factor Monte Carlo: O(PK + PN) after exposure computation, with all paths generated through NumPy matrix operations

## Validation commands

```text
py -3.11 -m pytest tests/test_multi_factor_risk_engine.py -q
py -3.11 -m py_compile engines/risk/multi_factor_risk_engine.py tests/test_multi_factor_risk_engine.py
git diff --check -- engines/risk/multi_factor_risk_engine.py tests/test_multi_factor_risk_engine.py
```

## Result

Focused quantitative/portfolio/API-gate pytest after remediation: **23 passed**. Python 3.11 compilation and targeted diff checks passed. The repository-wide run previously collected 1,387 tests and completed with 1,385 passed, 2 unrelated corporate/freshness failures, and 1 warning in 20:47.

## Remaining validation work

- Cross-engine reconciliation between the new stateless seam and file-backed R1/R2/R3 outputs is still pending.
- Production API and daily scheduler migration is intentionally blocked until that reconciliation is complete.
- The API and scheduler still invoke the legacy file-backed engines; this is a known runtime integration gap, not a completed migration.
- The compatibility adapter is tested but not yet selected by production routes; old/new output reconciliation remains the migration gate.
- Mode resolution and scalar reconciliation are now implemented and tested; API/scheduler shadow wiring remains pending.
- API refresh routes now fail closed for non-legacy modes; scheduler execution remains legacy until shadow stages are implemented.
- Documentation synchronization completed on 2026-09-09: master state, acceptance wording, research log, and changelog current-status records now match the API-gate/runtime state.