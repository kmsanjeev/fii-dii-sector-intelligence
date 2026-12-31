# Migration verification — Phase 4 `insider_trade_engine.py`

Date: 2026-12-31
Engine: `engines/intelligence/insider_trade_engine.py`
Tests: `tests/test_phase4_models_insider.py` (5 passed)

## Baseline defect

90-day sums were exported under `*_30d` column names and counts (`buy_value_30d_cr`,
`sell_value_30d_cr`, `net_value_30d_cr`, `buy_count_30d`, `sell_count_30d`), so the
Stock page, consensus engine and ML features consumed 90-day values as 30-day data.

## Change

Extended aggregation into `_aggregate_signals()`: keeps truthful 90-day fields from
LOOKBACK_DAYS window and computes 30-day fields from a separate 30-day window
(`SHORT_SIGNAL_DAYS = 30`), with symbols active in 90d but not 30d receiving zero 30d
sums; symbols older than 90d excluded. Conviction/score semantics preserved (90d basis).

## Verification

- `test_insider_signals_use_truthful_30d_and_90d_windows`: AAA 90d buy 15 / 30d buy 10,
  net 90d 14 / net 30d 10, buy_count_90d 2 / 30d 1, BBB 90d 4 / 30d 0, OLD excluded.
- Guardrail post gate PASS; revert engine + test to roll back.
