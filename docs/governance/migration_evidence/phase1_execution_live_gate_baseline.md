# Migration baseline — Phase 1 Engine 1: execution live-order containment

Date: 2026-12-31
Engine (primary): `engines/execution/order_manager.py`
Companions: `backend/routers/execution.py` (declared with `--allow`), `tests/test_execution_live_gate.py`
Risk: SAFETY-CRITICAL (`--ack-safety` required)

## Baseline state before change

- `data/execution/execution_config.json`: `paper_mode: true`, `portfolio_value: 0.0`.
- `PUT /api/execution/config` accepted `paper_mode: false` with no gate and wrote it to config.
- `engines/execution/order_manager.py::place_order` used `paper_mode` from config only:
  if false it called `_place_dhan` (live Dhan routing). No backtest gate, env gate, or
  live-trading evidence check existed; `engines/execution/live_trader.py` and
  `LIVE_TRADE_MODE` referenced in `MODULE_REGISTRY.md` do not exist in code.
- Audit findings: live order route reachable (but adapter call broken against installed
  `dhanhq`), `SAFETY_ACK_REQUIRED` guardrail not yet enforced, no execution-specific tests.
- Existing targeted tests: none referenced `order_manager`/`execution` router.
- API contract: `/api/execution/config` GET/PUT and `/api/execution/order` POST unchanged in path/method;
  no OpenAPI schema change from adding a response key to an untyped dict.

## Intended behaviour delta (safety gate)

Live order routing must be blocked unless BOTH:
1. `VEDA_LIVE_TRADING_ENABLED` is truthy (`1/true/yes/on`) in the runtime environment, AND
2. `data/execution/live_trading_gate.json` exists with:
   `status == "PASSED"`, non-empty `validated_on`, non-empty `evidence` list, and
   at least one strategy with every strategy `verdict == "PASS"`.

No gate record is committed; all strategies remain `UNCALIBRATED / PAPER ONLY`.

Paper mode behaviour must remain unchanged.
