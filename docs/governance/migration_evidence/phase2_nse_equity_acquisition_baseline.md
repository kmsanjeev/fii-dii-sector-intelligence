# Migration baseline — Phase 2 Engine 1: NSE equity acquisition raw immutability

Date: 2026-12-31
Engine: `engines/acquisition/nse_equity_acquisition_engine.py`
Tests: `tests/test_nse_equity_acquisition_schema.py`, `tests/test_nse_equity_acquisition_raw_guard.py`

## Baseline defects (audit)

- `process_day()` deleted existing raw CSV/parquet before re-download (lines 557-562) and
  wrote downloaded CSV/parquet directly into the raw folder (non-atomic).
- `force=True` re-downloaded and overwrote existing raw files; `refresh_full_schema(year)`
  forced replacement of all existing raw dates.
- `fill_missing_isin_in_year()` rewrote raw CSV and parquet in place (lines 726-728).
- Validation cache lived inside `NSE_EQUITY_BHAVCOPY_DIR` and registry/coverage/integrity/
  missing-date reports were written into `BHAVCOPY_DIR` (raw bhavcopy tree).
- Existing test asserted in-place raw rewrite behaviour (`test_fill_missing_isin_in_year_uses_sibling_dates_and_master`).
