# Migration verification — Phase 3 Engine 1: technical indicators

Date: 2026-12-31
Engine: `engines/intelligence/technical_engine.py`
Tests: `tests/test_technical_engine_migration.py`

## Changes

- `ADJ_DIR = cfg.ADJUSTED_EQUITY_DIR` (no duplicate hardcoded path).
- `_rsi()` handles zero loss: 100.0 when gains > 0, 50.0 when flat; returns None only
  when insufficient/NaN history.
- Each output row now includes `data_as_of_date` (per-symbol last trading date) and
  `is_stale` (True when older than the run `as_of_date`); global `as_of_date` retained.
- Existing atomic temp+move output write preserved.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 2 passed | `py -3.11 -B -m pytest tests/test_technical_engine_migration.py -q` |
| RSI zero-loss/flat/down/short | PASS | `test_rsi_handles_zero_loss_and_monotonic_series` |
| Per-symbol date + stale flag | PASS | `test_run_stamps_per_symbol_data_date_and_stale_flag` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test; additive columns only |

## Follow-ups

- Consumers that need latest-session-only technical scores should filter `is_stale == False`
  in a later consumer migration.
