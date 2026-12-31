# Migration baseline — Phase 2 Engine 5: corporate actions acquisition

Date: 2026-12-31
Engine: `engines/acquisition/nse_corporate_actions_acquisition_engine.py`
Tests: `tests/test_corporate_actions_migration.py`, `tests/test_corporate_actions_refresh.py`

## Baseline defects (audit)

- `refresh_master()`, `refresh_derived()`, and `log_acquisition_run()` wrote master,
  derived and acquisition-log CSVs/parquet non-atomically in the raw master/corporate-actions dirs.
- `download_year()` logged `new_records=before_count` (total fetched, not actually new).
- `download_range()` fetched years back-to-back with no delay between NSE requests.
- Acquisition log lived under `CORPORATE_ACTIONS_DIR` (raw tree).
- Pre-existing uncommitted change in this file (legacy `SPLT`/`FRM` parser normalisation,
  13 missed splits) is preserved untouched by this migration.
