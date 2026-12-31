# Migration verification — Phase 3 Engine 3: participant acquisition

Date: 2026-12-31
Engine: `engines/participant/participant_acquisition_engine.py`
Tests: `tests/test_participant_acquisition_migration.py`

## Changes

- `HISTORICAL_DIR` now derives from `cfg.DATA_DIR / "historical" / "institutional"`.
- `_safe_float()` returns NaN for missing/invalid values (no silent zero).
- `_net_futures()` returns NaN for missing participant rows; `_regime()` returns `UNKNOWN`
  for non-finite scores; missing cash schema columns are NaN not 0.0.
- Added `_is_unavailable_error()` narrow regex (no data/not found/404/data not available/
  no record/holiday); transient NSE/API errors retry and land in `failed_dates` +
  recovery queue.
- Empty participant frames return None instead of raising.
- Recovery queue merges existing queue and dedupes by (date, source), atomic `os.replace`.
- ASCII-only summary/log output.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 7 passed | `py -3.11 -B -m pytest tests/test_participant_acquisition_migration.py -q` |
| Config-derived paths | PASS | `test_paths_use_config_data_dir` |
| No silent zero for invalid floats | PASS | `test_safe_float_does_not_silently_zero_invalid_values` |
| Narrow unavailable classifier | PASS | `test_unavailable_error_classification_is_narrow` |
| Transient NSE error logged/retried (not holiday) | PASS | `test_fno_transient_nse_error_is_logged_not_treated_as_holiday` |
| Explicit no-data not logged as failure | PASS | `test_fno_explicit_no_data_is_not_logged_as_failure` |
| Recovery queue merge/dedupe/atomic | PASS | `test_recovery_queue_merges_existing_and_dedupes` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test |

## Follow-ups

- `participant_flow_engine.py` and `participant_intelligence_engine.py` still have hardcoded
  data paths / Unicode logs; migrate them next in the participant chain.
