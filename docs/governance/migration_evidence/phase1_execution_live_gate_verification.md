# Migration verification — Phase 1 Engine 1: execution live-order containment

Date: 2026-12-31
Engine: `engines/execution/order_manager.py`
Companions: `backend/routers/execution.py`, `tests/test_execution_live_gate.py`
Flag: `VEDA_LIVE_TRADING_ENABLED` (default off) + `live_trading_gate.json` (absent)

## Changes

- `order_manager.py`: added `LIVE_GATE_FILE`, `LIVE_TRADING_ENV`, `live_trading_gate()`;
  `place_order` rejects live routing with `[BLOCKED] Live order rejected: ...` and writes
  no order when the gate is closed.
- `backend/routers/execution.py`: `GET /api/execution/config` reports effective
  `paper_mode` (true when gate closed) plus `live_trading_allowed`; `PUT /api/execution/config`
  returns HTTP 409 for `paper_mode: false` while the gate is closed.
- Paper orders unchanged.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | `compile()` via guardrail gate |
| Unit tests | PASS — 7 passed | `py -3.11 -B -m pytest tests/test_execution_live_gate.py -q` |
| Live gate default closed | PASS | tests `test_live_gate_closed_without_env`, `test_live_gate_requires_valid_governed_record` |
| Live order blocked without gate | PASS | `test_place_order_blocks_live_when_gate_closed_and_writes_nothing` |
| Paper order still works | PASS | `test_paper_order_still_works` |
| Router config blocked | PASS | `test_router_blocks_disabling_paper_mode_when_gate_closed` (HTTP 409) |
| Router effective config | PASS | `test_router_get_config_reports_effective_paper_mode` |
| Secret scan | PASS | guardrail script |
| Raw immutability | PASS | no raw-data path touched |
| DB boundary | PASS | no DB reference added |
| Safety ack | PASS | ran with `--ack-safety` after review |
| Rollback | PASS | gate is env/file controlled; reverting the two files restores prior behaviour |

## Rollback

Set `VEDA_LIVE_TRADING_ENABLED=0` (default) or revert the two code files. No data migration
or persistent state changed. Config file remains `paper_mode: true`.

## Residual follow-ups

- Engine 2 (`risk_engine.py`): fail closed when `portfolio_value <= 0`, sector holdings
  hardcoded `{}`, cash hardcoded 90%.
- Engine 3 (`dhan_order_adapter.py`): fix or hard-disable live adapter SDK call.
- Frontend `ExecutionPage.tsx` still offers a "Switch to LIVE" button; backend now
  rejects it with a clear 409 message. UI disable is a later frontend change.
