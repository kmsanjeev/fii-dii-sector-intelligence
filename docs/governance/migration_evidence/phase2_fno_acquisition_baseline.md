# Migration baseline — Phase 2 Engine 4: F&O acquisition raw immutability + recovery queue

Date: 2026-12-31
Engine: `engines/acquisition/nse_fno_acquisition_engine.py`
Tests: `tests/test_fno_acquisition_migration.py`

## Baseline defects (audit)

- `process_day()` unlinked corrupt existing raw F&O files before re-download; `force=True`
  replaced existing raw files via `tmp.replace(out)`.
- `RECOVERY_FILE` constant defined but never written (recovery queue missing).
- Registry/coverage/unavailable-date reports and validation cache lived inside the raw
  `FNO_ROOT` tree; report writes were direct non-atomic `to_csv`.
