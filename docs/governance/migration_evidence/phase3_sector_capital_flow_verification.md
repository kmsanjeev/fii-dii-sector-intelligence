# Migration verification — Phase 3 Engine 6: sector capital flow

Date: 2026-12-31
Engine: `engines/participant/sector_capital_flow_engine.py`
Tests: `tests/test_sector_capital_flow_migration.py`, `tests/test_sector_capital_flow_etf.py`

## Changes

- Absent platform sectors now follow the same attribution rule as present sectors:
  attributed flow = 0.0 only when the F&O column value exists for the date, otherwise NaN.
- ASCII-only logger/print output.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 5 passed (4 new + 1 existing ETF test) | `py -3.11 -B -m pytest tests/test_sector_capital_flow_migration.py tests/test_sector_capital_flow_etf.py -q` |
| Absent sector = 0 when F&O values exist | PASS | `test_absent_sector_is_zero_only_when_fno_values_exist` |
| Absent sector = NaN when F&O values missing | PASS | `test_absent_sector_is_nan_when_fno_values_missing` |
| Date not in F&O history skipped | PASS | `test_date_not_in_fno_history_is_skipped` |
| ETF exclusion unchanged | PASS | existing `test_process_one_file_excludes_etf_symbols` |
| ASCII output | PASS | `test_logger_and_print_lines_are_ascii_safe` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test |

## Follow-ups

- Downstream sector flow score / rotation engines and frontend heatmap should display
  NaN as missing rather than zero.
- Filename parsing in `_collect_bhavcopy_files` remains pattern-based; guard with tests
  in a later migration if needed.
