# Phase 3 verification — remaining intelligence & sector engines

Date: 2026-12-31
Tests: `tests/test_phase3_remaining_contracts.py` (6 passed), `tests/test_sector_rotation_contract.py` (7 passed)

Audit status: these engines were rated OK (or OK/RISK) in `docs/audits/ENGINE_AUDIT_2026-12-30.md`.
No logic redesign was required; verification-only migration gates were added to lock contracts.

| Engine | Change / verification | Result |
|---|---|---|
| `engines/intelligence/price_momentum_engine.py` | No code change; helper contract tests for `_file_date`, `_pct_rank` (0-100 rank, NaN kept) | VERIFIED |
| `engines/intelligence/bull_run_probability_engine.py` | No code change; weights sum to 1, `_label_score` thresholds and ACCUMULATION/MARKDOWN split, `_pct_rank_0_100` | VERIFIED |
| `engines/intelligence/fno_engine.py` | No code change; atomic output write, PCR marked `UNINTERPRETED` with aggregate-stock-option semantics, UNAVAILABLE -> ERROR | VERIFIED |
| `engines/participant/sector_flow_score_engine.py` | ASCII logger/print output; cfg paths and `_zscore_norm` bounds (-100..100) tested | VERIFIED |
| `engines/participant/sector_rotation_intelligence_engine.py` | No code change; existing 7-test sector rotation contract suite passed | VERIFIED |

Rollback: revert the one ASCII-output change in `sector_flow_score_engine.py` if needed; all other rows are verification-only (no code changed).
Seed check: risk engines remain `UNCALIBRATED / PAPER ONLY`; no trading wiring added.
