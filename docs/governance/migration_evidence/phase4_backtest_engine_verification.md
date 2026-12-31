# Migration verification — Phase 4 Engine 4: legacy backtest engine look-ahead

Date: 2026-12-31
Engine: `engines/backtest/backtest_engine.py`
Tests: `tests/test_backtest_engine_migration.py`

## Changes

- `_trade_row()` now returns `None` for any horizon whose `exit_dt` exceeds the latest
  available data date; no stale-close returns.
- `run_label_screen()` is disabled with explicit `LABEL_SCREEN_DISABLED: look-ahead bias`
  error; retrospective dead implementation removed. Requires point-in-time label snapshots
  to re-enable.
- `_scan_symbol_momentum()` enters on the first session strictly after the signal date
  (`_next_session_date`) with that session's close as entry price (no same-bar entry).
- Portfolio trades and momentum now use the same elapsed-horizon rule via `_trade_row`.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 5 passed | `py -3.11 -B -m pytest tests/test_backtest_engine_migration.py -q` |
| Next-session helper | PASS | `test_next_session_date_requires_strictly_later_session` |
| Unelapsed horizons return None | PASS | `test_trade_row_does_not_use_stale_price_before_horizon_elapsed` |
| Elapsed horizon return computed correctly | PASS | `test_trade_row_computes_only_elapsed_horizons` |
| Label screen disabled with explicit reason | PASS | `test_label_screen_is_disabled_for_look_ahead` |
| Momentum next-session entry | PASS | `test_momentum_enters_next_session_not_signal_close` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test |

## Note

Frontend `/backtest` label-screen action will now receive an explicit error instead of
hindsight results; momentum/portfolio horizons not yet elapsed show blank/None.
