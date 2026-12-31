# Migration baseline — Phase 3 Engine 3: participant acquisition

Date: 2026-12-31
Engine: `engines/participant/participant_acquisition_engine.py`
Tests: `tests/test_participant_acquisition_migration.py`

## Baseline defects (audit)

- `HISTORICAL_DIR` used hardcoded `ROOT / "data" / ...` instead of `cfg.DATA_DIR`.
- `_safe_float()` returned `0.0` for missing/invalid values (silently fabricated zero flows);
  cash schema missing categories were zero-filled.
- Fetch exception classifier treated any message containing `"nse"` or `"available"` as
  holiday/unavailable, masking transient API errors and skipping retry/recovery logging.
- Recovery queue overwrote prior failures each run; Unicode arrows/em-dash in logs/prints.
