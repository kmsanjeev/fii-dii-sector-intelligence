# Migration verification — Phase 1 Engine 2: pre-trade risk fail-closed

Date: 2026-12-31
Engine: `engines/execution/risk_engine.py`
Companion: `engines/execution/order_manager.py`
Tests: `tests/test_risk_engine_fail_closed.py`, `tests/test_execution_live_gate.py`

## Changes

- `risk_engine.check_order`: rejects missing/invalid symbol, order value, pending list,
  holdings dict, portfolio value (<=0), sector holdings, cash; no skip paths; position,
  sector and cash checks always evaluated; cash floor applies when cash is zero.
- `order_manager.place_order`: validates symbol/action/qty/order_type/price; reads
  `data/portfolio/portfolio_intelligence.csv` via `_holdings_context()` for sector
  exposure and cash headroom; fails closed when holdings snapshot is missing/invalid;
  rejects paper MARKET orders with no LTP; guards `_place_dhan` against missing creds.
- `order_manager._holdings_context()` derives cash = max(0, portfolio_value - holdings value).

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 19 passed (both execution suites) | `py -3.11 -B -m pytest tests/test_execution_live_gate.py tests/test_risk_engine_fail_closed.py -q` |
| Fail closed on portfolio_value<=0 | PASS | `test_missing_portfolio_value_fails_closed`, `test_order_manager_fails_when_portfolio_value_unset` |
| Invalid inputs rejected | PASS | `test_invalid_inputs_fail_closed`, `test_order_manager_rejects_invalid_inputs` |
| Duplicate guard preserved | PASS | `test_duplicate_guard_still_blocks` |
| Position/sector caps enforced | PASS | `test_position_size_and_sector_caps`, `test_order_manager_uses_real_sector_exposure` |
| Cash floor enforced at zero cash | PASS | `test_cash_floor_checks_when_cash_is_zero` |
| Missing holdings fail closed | PASS | `test_order_manager_fails_closed_on_missing_holdings` |
| Paper MARKET requires LTP | PASS | `test_paper_market_order_requires_ltp` |
| Valid paper order passes | PASS | `test_valid_order_passes`, `test_paper_order_passes_with_valid_holdings` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Safety ack | PASS | `--ack-safety` after review |
| Rollback | PASS | revert `risk_engine.py` + `order_manager.py` changes; no persistent state |

## Behaviour note

Default `execution_config.json` still has `portfolio_value: 0.0`; with fail-closed risk,
paper orders are rejected until a real portfolio value is configured. This is intentional
and replaces the prior silent skip of all sizing checks.
