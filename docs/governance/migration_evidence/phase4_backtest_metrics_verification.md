# Migration verification — Phase 4 Engine 2: backtest metrics

Date: 2026-12-31
Engine: `engines/backtest/metrics.py`
Tests: `tests/test_backtest_metrics_migration.py`

## Changes

- Sharpe/Sortino now per-trade (mean/std and mean/downside deviation) with explicit
  `sharpe_basis`, `sortino_basis`, `annualized=False`; undefined ratios are None.
- Profit factor is `None` when there are wins and no losses; basis documented.
- Max drawdown estimated only for dated, non-overlapping sequential trades
  (`sequential_non_overlapping`); returns None with `overlapping_trades=True` or
  `not_estimable_missing_dates` otherwise.
- Added `total_trades`, `dropped_trades`, `drawdown_basis`, `overlapping_trades`;
  existing keys retained.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 5 passed | `py -3.11 -B -m pytest tests/test_backtest_metrics_migration.py -q` |
| Empty/dropped/missing-date handling | PASS | `test_empty_and_dropped_trades` |
| No fake annualisation of per-trade ratios | PASS | `test_per_trade_sharpe_and_sortino_are_not_fake_annualized` |
| Profit factor None without losses | PASS | `test_profit_factor_none_when_no_losses` |
| Sequential non-overlapping drawdown | PASS | `test_sequential_non_overlapping_drawdown_is_estimated` |
| Overlapping trades do not fake drawdown | PASS | `test_overlapping_trades_do_not_compound_into_fake_drawdown` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test |

## Follow-ups

- Legacy `backtest_engine.py` look-ahead and stale-exit-price logic remains a separate
  Phase 4 migration; metrics consumers should treat None ratios as undefined.
