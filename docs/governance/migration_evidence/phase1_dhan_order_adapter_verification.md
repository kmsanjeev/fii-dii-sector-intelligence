# Migration verification — Phase 1 Engine 3: Dhan order adapter

Date: 2026-12-31
Engine: `engines/execution/dhan_order_adapter.py`
Tests: `tests/test_dhan_order_adapter.py`

## Changes

- Constructor now requires `live_trading_gate()` open (defence in depth; raises
  `RuntimeError("Live trading is locked: ...")` otherwise) and uses
  `dhanhq(DhanContext(client_id, access_token))`.
- `place_order` validates security_id, exchange, action, positive integer qty,
  MARKET/LIMIT order type, LIMIT price > 0, product type before calling the client;
  rejects SL/SL-M (no trigger price support in this adapter).
- `get_order_status` reads `avgTradedPrice` / `averagePrice` / `avgPrice` / `tradedPrice`
  (never limit `price`) and `filledQty` / `tradedQuantity`.
- `cancel_order` and response-parsing tested via fake client; no network calls in tests.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 25 passed across 3 execution suites | `pytest tests/test_execution_live_gate.py tests/test_risk_engine_fail_closed.py tests/test_dhan_order_adapter.py -q` |
| Constructor blocked when gate closed | PASS | `test_adapter_constructor_blocked_without_gate` |
| Constructor works with DhanContext when open | PASS | `test_adapter_constructor_uses_dhan_context_when_gate_open` |
| Input validation before client call | PASS | `test_place_order_validates_inputs_before_calling_client` |
| Place order argument mapping | PASS | `test_place_order_success_and_argument_mapping` |
| Fill price uses traded average | PASS | `test_status_uses_traded_average_price_not_limit_price` |
| Cancel success/failure parsing | PASS | `test_cancel_order_success_and_failure` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Safety ack | PASS | `--ack-safety` after review |
| Rollback | PASS | revert `dhan_order_adapter.py`; no persistent state |

## Residual follow-ups

- Live trading remains locked by env + governed gate record; no live order test is
  attempted against Dhan API.
- Router `/api/execution/security-master/refresh` still works without opening the
  live gate because it uses the static `refresh_security_master()` method, not the
  write constructor.
