# Migration baseline — Phase 4 Engine 2: backtest metrics validity

Date: 2026-12-31
Engine: `engines/backtest/metrics.py`
Tests: `tests/test_backtest_metrics_migration.py`

## Baseline defects (audit)

- Sharpe/Sortino divided per-trade returns by hold_days and annualised with sqrt(252)
  as if they were a daily portfolio time series (statistically invalid for overlapping
  multi-day trades).
- Max drawdown compounded trade returns as if every trade were sequential/all-in, even
  when holding windows overlapped or dates were unavailable.
- Profit factor returned 0.0 for all-win trade lists (should be undefined/None).
- `trade_count` silently dropped None returns without reporting total/dropped counts.
