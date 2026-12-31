# Migration baseline — Phase 3 Engine 5: participant intelligence

Date: 2026-12-31
Engine: `engines/participant/participant_intelligence_engine.py`
Tests: `tests/test_participant_intelligence_migration.py`

## Baseline defects (audit)

- Hardcoded `ROOT / "data" / "intelligence"` paths instead of `cfg.INTELLIGENCE_DIR`.
- Non-ASCII arrows/em-dashes in logger/print output (Windows cp1252 console risk).
