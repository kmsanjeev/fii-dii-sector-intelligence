# Migration verification — Phase 2 Engine 2: price adjustment atomic writes

Date: 2026-12-31
Engine: `engines/analytics/price_adjustment_engine.py`
Tests: `tests/test_price_adjustment_atomic.py`

## Changes

- Added `_atomic_write_csv()` / `_atomic_write_parquet()` (temp file in target
  directory + `os.replace`, cleanup on failure) and used them for:
  - adjusted output CSV/parquet
  - sanity CSV files
  - `adjusted_equity_validation.csv`
- `adjust_bhavcopy_file` / `adjust_year` accept `force`; `adjust_all(full_rebuild=True)`
  no longer calls `shutil.rmtree`; it recomputes every file atomically while preserving
  existing sanity files and validation reports (old outputs remain readable during rebuild).
- CLI `--full` help updated; raw bhavcopy remains read-only.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 3 passed | `py -3.11 -B -m pytest tests/test_price_adjustment_atomic.py -q` |
| Atomic CSV/parquet, no tmp leftovers | PASS | `test_atomic_csv_and_parquet_leave_no_temp_files` |
| Force flag propagated to per-file adjust | PASS | `test_adjust_year_propagates_force_flag` |
| Full rebuild preserves dirs/sanity/report | PASS | `test_full_rebuild_recomputes_without_deleting_directories` |
| Raw immutability | PASS | only reads from `NSE_EQUITY_BHAVCOPY_DIR` |
| Secret scan / DB boundary | PASS | guardrail script |
| Rollback | PASS | revert engine + test; no persistent state |

## Follow-ups

- Actual full rebuild of adjusted data was not run as part of this gate (unit-level
  verification only); production rebuild/parity is a separate data operation.
