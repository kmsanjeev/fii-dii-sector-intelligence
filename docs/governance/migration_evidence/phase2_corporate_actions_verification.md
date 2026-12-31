# Migration verification — Phase 2 Engine 5: corporate actions acquisition

Date: 2026-12-31
Engine: `engines/acquisition/nse_corporate_actions_acquisition_engine.py`
Tests: `tests/test_corporate_actions_migration.py`, `tests/test_corporate_actions_refresh.py`

## Changes

- Added `_atomic_write_csv()` / `_atomic_write_parquet()` (temp + `os.replace`, cleanup)
  and used them for master, derived and acquisition log writes.
- `download_year()` computes true new-record count as keys
  `(symbol, subject, exDate, isin)` in fetched year frame minus existing year-file keys;
  logs `fetched` and accurate `new_records`; returns `new_records` in result.
- `ACQUISITION_LOG` moved to `REPORTS_DIR/corporate_actions/corporate_actions_acquisition_log.csv`.
- `download_range()` sleeps `CORPORATE_ACTION_RATE_LIMIT_S` (1.0s) between yearly fetches.
- Existing legacy `SPLT`/`FRM` parser fix retained.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 73 passed (70 existing corpus action refresh + 3 new migration) | `py -3.11 -B -m pytest tests/test_corporate_actions_migration.py tests/test_corporate_actions_refresh.py -q` |
| Accurate new_records across repeated year fetch | PASS | `test_download_year_reports_true_new_records` (2 then 1) |
| Atomic writes leave no tmp | PASS | same test checks reports/equity_master/raw_ca for `*.tmp` |
| Rate limit between years | PASS | `test_download_range_rate_limits_between_years` |
| Acquisition log outside raw tree | PASS | `test_acquisition_log_lives_in_reports_not_raw_tree` |
| Secret scan / DB boundary | PASS | guardrail script |
| Rollback | PASS | revert engine changes; parser fix preserved |

## Note

Yearly NSE corporate-action files (`data/NSE/corporate_actions/YYYY.csv`) are refreshed
authoritatively with `replace=True` (existing source-of-record design, now atomic);
the legacy parser change from earlier work in this file remains intact.
