# Migration baseline — Phase 4 Engine 4: legacy backtest engine look-ahead

Date: 2026-12-31
Engine: `engines/backtest/backtest_engine.py`
Tests: `tests/test_backtest_engine_migration.py`

## Baseline defects (audit)

- `run_label_screen()` selected current EMERGING labels and measured returns for a past
  entry date (hindsight/look-ahead bias).
- `_trade_row()` used `_price_on_or_before(series, exit_dt)` without checking whether the
  horizon had elapsed; unelapsed horizons returned the stale last close as if it were the
  future price (fabricated 90/180/365d returns).
- Momentum screen entered at the signal bar close (same-bar execution) rather than the
  next session.
