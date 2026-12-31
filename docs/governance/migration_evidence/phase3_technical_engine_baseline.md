# Migration baseline — Phase 3 Engine 1: technical indicators

Date: 2026-12-31
Engine: `engines/intelligence/technical_engine.py`
Tests: `tests/test_technical_engine_migration.py`

## Baseline defects (audit)

- Symbols not trading on the latest session kept older close/indicators but were stamped
  with the global latest `as_of_date` (no per-symbol freshness).
- `_rsi()` returned `None` when average loss was zero (monotonic up series should be 100).
- Engine read a hardcoded `data/NSE/adjusted_equity` path instead of `cfg.ADJUSTED_EQUITY_DIR`.
