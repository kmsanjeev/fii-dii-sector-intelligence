# Migration baseline — Phase 3 Engine 6: sector capital flow

Date: 2026-12-31
Engine: `engines/participant/sector_capital_flow_engine.py`
Tests: `tests/test_sector_capital_flow_migration.py`, `tests/test_sector_capital_flow_etf.py`

## Baseline defects (audit)

- Missing platform sectors (zero turnover) were filled with `0.0` attributed flows even
  when the F&O flow row for the date was NaN, while present sectors received NaN (mixed
  missing-vs-zero semantics).
- Non-ASCII arrows/em-dashes in logger/print output.
