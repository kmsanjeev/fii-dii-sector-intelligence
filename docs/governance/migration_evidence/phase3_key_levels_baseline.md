# Migration baseline — Phase 3 Engine 2: key levels

Date: 2026-12-31
Engine: `engines/intelligence/key_levels_engine.py`
Tests: `tests/test_key_levels_engine_migration.py`

## Baseline defects (audit)

- `_period_ohlc()` always discarded the last resampled bucket, even when the latest data
  reached the bucket's period end (e.g., Friday close or month-end close), so weekly/monthly
  pivots could be one period stale.
- `_compute_symbol()` silently fell back to `atr = close * 0.02` when ATR could not be
  computed, fabricating stops/targets/entry zones from a made-up volatility value.
