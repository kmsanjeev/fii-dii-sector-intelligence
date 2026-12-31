# Migration verification — Phase 2 Engine 4: F&O acquisition

Date: 2026-12-31
Engine: `engines/acquisition/nse_fno_acquisition_engine.py`
Tests: `tests/test_fno_acquisition_migration.py`

## Changes

- Existing valid raw F&O file -> `SKIPPED` even with `force=True`; bytes untouched.
- Existing corrupt raw F&O file -> `FAILED`, never deleted/overwritten; manual quarantine.
- New downloads write temp then atomic replace only if target still absent; race guard
  leaves existing raw untouched.
- Recovery queue written atomically to `data/NSE/reports/fno_acquisition/fno_recovery_queue.csv`
  with failed dates from `download_year_range()`.
- Derived reports/cache moved out of raw tree:
  registry, coverage, recovery, unavailable dates -> `REPORTS_DIR/fno_acquisition/`;
  validation cache -> `CACHE_DIR/fno_validation_cache.json`.
- CSV report/cache writes use temp + `os.replace`.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 5 passed | `py -3.11 -B -m pytest tests/test_fno_acquisition_migration.py -q` |
| Existing valid raw untouched with force | PASS | `test_existing_valid_raw_fno_is_skipped_even_with_force` |
| Corrupt raw not deleted | PASS | `test_corrupt_existing_fno_is_not_deleted` |
| New F&O download atomic | PASS | `test_new_fno_download_writes_atomically` |
| Recovery queue atomic + rows | PASS | `test_recovery_queue_is_written_atomically` |
| Derived paths outside raw tree | PASS | `test_fno_derived_paths_outside_raw_tree` |
| Secret scan / DB boundary | PASS | guardrail script |
| Rollback | PASS | revert engine + test |

## Note

Existing legacy reports/caches in the raw F&O directory from prior runs are not deleted
by this migration (raw tree preserved); new runs write to derived directories.
