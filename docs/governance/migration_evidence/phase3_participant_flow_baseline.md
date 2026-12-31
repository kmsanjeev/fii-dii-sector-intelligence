# Migration baseline — Phase 3 Engine 4: participant flow

Date: 2026-12-31
Engine: `engines/participant/participant_flow_engine.py`
Tests: `tests/test_participant_flow_migration.py`

## Baseline defects (audit)

- Hardcoded `ROOT / "data" / ...` for historical input and intelligence output paths
  instead of `cfg.DATA_DIR` / `cfg.INTELLIGENCE_DIR`.
- Non-ASCII arrows/em-dashes in logger/print output (Windows cp1252 console risk).
