# Changelog

## 2026-08-27

- Added stateless Phase 2 multi-factor risk/stress engine.
- Added vectorized factor exposure and covariance construction.
- Added portfolio variance and MCAR calculations.
- Added named historical factor-shock replay.
- Added vectorized Cholesky Monte Carlo VaR with deterministic seeding.
- Added five focused tests and validation records.

## 2026-09-03

- Added covariance positive-semidefinite and negative-variance guards.
- Added explicit active-weight MCAR wrapper and optional `ALPHA` factor.
- Added multi-day Monte Carlo and Expected Shortfall outputs.
- Added correlated specific-risk simulation.
- Removed legacy risk-engine `iterrows()` usage.
- Revalidated 16 focused quantitative/portfolio tests.
- Added non-production compatibility adapter and adapter contract test; focused validation now passes 17 tests.
- Added safe risk-engine mode resolver and deterministic reconciliation helpers; production routes remain unchanged.
- Focused migration-gate validation now passes 19 tests.
- Added fail-closed API mode gate; legacy remains the only production execution mode.
- Focused API-gate validation now passes 23 tests.

## Current status

- Focused quantitative/API-gate validation: **23 passed**.
- API refresh routes: legacy mode remains authoritative; non-legacy modes fail closed with an explicit migration error.
- Daily scheduler: still uses legacy risk engines; shadow/stateless scheduler stages are pending.
- Old/new production-data reconciliation: pending.
- Final stateless production activation: not yet approved.