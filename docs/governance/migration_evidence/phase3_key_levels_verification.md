# Migration verification — Phase 3 Engine 2: key levels

Date: 2026-12-31
Engine: `engines/intelligence/key_levels_engine.py`
Tests: `tests/test_key_levels_engine_migration.py`

## Changes

- `_period_ohlc()` now uses the last bucket when the latest observation date reaches the
  bucket period end; otherwise it uses the previous complete bucket (or returns None if
  no complete bucket exists).
- `_compute_symbol()` fails closed: if ATR is unavailable/non-finite/non-positive, the
  symbol is skipped with a warning; no 2% price fallback is fabricated.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 4 passed | `py -3.11 -B -m pytest tests/test_key_levels_engine_migration.py -q` |
| Weekly partial vs complete bucket selection | PASS | `test_weekly_uses_previous_week_until_week_completes` |
| Monthly mid-month vs month-end bucket selection | PASS | `test_monthly_uses_previous_month_mid_month_and_current_on_month_end` |
| No ATR history -> skip, no fabricated 2% ATR | PASS | `test_symbol_without_atr_history_is_skipped_not_fabricated` |
| Normal history still computes ATR/levels | PASS | `test_symbol_with_enough_history_computes_atr` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test |

## Note

Symbols with sparse cached history (< ATR warm-up) will be absent from `key_levels.csv`
instead of receiving fallback ATR levels; this is intentional fail-closed behavior.
