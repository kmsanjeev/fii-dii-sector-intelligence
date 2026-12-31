# Migration verification — Phase 4 Engine 3: trade conviction label drift

Date: 2026-12-31
Engine: `engines/intelligence/trade_conviction_engine.py`
Tests: `tests/test_trade_conviction_migration.py`

## Changes

- Sector rotation scoring covers current labels: `STRONG_ACCUMULATION` (+10),
  `PRICE_LED` (+7), `DISTRIBUTION` (-12); legacy labels retained; `NEUTRAL` = 0.
- Valuation scoring covers `EXPENSIVE_OR_WEAK` (-8) alongside `EXPENSIVE`; `MODERATE`
  neutral.
- Management `WEAK` treated like `DECLINING` (-4).
- Conviction signals mapped: positive producer labels (+6), `PROMOTER_SELLING` (-6).
- Sector snapshot uses latest `date` row per sector; symbol-level merges dedupe F&O
  signals; empty output guard added.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 4 passed | `py -3.11 -B -m pytest tests/test_trade_conviction_migration.py -q` |
| Current sector labels scored | PASS | `test_sector_rotation_current_labels_are_scored` |
| Current valuation labels scored | PASS | `test_valuation_current_labels_are_scored` |
| Current conviction/management labels scored | PASS | `test_conviction_and_management_current_labels_are_scored` |
| Latest sector snapshot + no duplicate rows | PASS | `test_run_uses_latest_sector_snapshot_and_has_no_duplicate_symbols` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test |

## Note

Scores/actions change for symbols with current producer labels (previously those signals
were ignored). This is a behavioural correction; alert thresholds/UI should be reviewed
against the new score distribution before treating scores as calibrated.
