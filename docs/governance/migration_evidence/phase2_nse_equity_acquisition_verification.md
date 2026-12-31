# Migration verification — Phase 2 Engine 1: NSE equity acquisition raw immutability

Date: 2026-12-31
Engine: `engines/acquisition/nse_equity_acquisition_engine.py`
Tests: `tests/test_nse_equity_acquisition_schema.py`, `tests/test_nse_equity_acquisition_raw_guard.py`

## Changes

- Raw files are immutable:
  - existing valid raw file -> `SKIPPED` even with `force=True` (never overwrites)
  - existing invalid/corrupt raw file -> `FAILED`, file left untouched (no unlink)
  - new downloads stage in `CACHE_DIR/equity_download_tmp` then atomically `os.replace`
    into raw only when no raw target exists; temp cleanup in `finally`
  - missing parquet sibling built via temp file + atomic replace
- `fill_missing_isin_in_year()` now writes derived overlay copies to
  `ISIN_OVERLAY_DIR/YYYY` (`CACHE_DIR/equity_isin_overlay`); raw untouched; unchanged
  overlay skipped for idempotency.
- Derived caches/reports moved out of raw tree:
  - `EQUITY_VALIDATION_CACHE_FILE -> CACHE_DIR/equity_validation_cache.json`
  - registry/coverage/available/integrity/missing-dates reports -> `REPORTS_DIR/equity_acquisition/`
  - CSV reports use `_atomic_write_csv()` (temp + `os.replace`)
- CLI help and `refresh_full_schema` docstring updated to reflect immutable raw semantics.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 10 passed (schema + raw guard) | `py -3.11 -B -m pytest tests/test_nse_equity_acquisition_schema.py tests/test_nse_equity_acquisition_raw_guard.py -q` |
| Existing valid raw untouched with force | PASS | `test_existing_valid_raw_is_never_overwritten_even_with_force` |
| Corrupt raw not deleted | PASS | `test_corrupt_existing_raw_is_not_deleted` |
| New download atomic + temp cleaned | PASS | `test_new_raw_download_is_atomic_and_keeps_temp_clean` |
| ISIN overlay + raw unchanged + idempotent | PASS | `test_fill_missing_isin_in_year_uses_sibling_dates_and_master` |
| Derived paths outside raw tree | PASS | `test_derived_paths_live_outside_raw_tree` |
| Secret scan / DB boundary | PASS | guardrail script |
| Rollback | PASS | revert engine + tests; overlay/cache/report location revert is config-free |

## Operational notes

- First run after migration re-validates raw files once because the validation cache moved
  to `CACHE_DIR` (old raw-dir cache ignored).
- `--refresh-full-schema YEAR` now only downloads missing dates; existing raw dates are
  skipped by design. Corrupt raw files require manual quarantine outside the engine.
- `--fill-isin YEAR` writes cache overlays; consumers that need ISIN-filled frames must
  read the overlay path until the PostgreSQL migration introduces resolved ISIN.
