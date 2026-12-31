# Migration baseline — Phase 1 Engine 2: pre-trade risk fail-closed

Date: 2026-12-31
Engine: `engines/execution/risk_engine.py`
Companion: `engines/execution/order_manager.py` (holdings/cash/input context), tests `tests/test_risk_engine_fail_closed.py`

## Baseline state before change

- `check_order()` returned `RiskResult(True, "Portfolio value not set -- size checks skipped")`
  whenever `portfolio_value <= 0` (default config `portfolio_value: 0.0`).
- Cash floor check was skipped whenever `cash_available == 0` (`if cash_available > 0 and ...`).
- `order_manager.place_order()` passed hardcoded `holdings_by_sector = {}` and
  `cash_available = portfolio_value * 0.9`; sector cap was never effective and cash was fictional.
- No input validation on symbol/action/qty/order type/price; negative qty accepted.
- Paper MARKET fills used 0.0 when LTP was unavailable.
- `_place_dhan` dereferenced `creds` before checking for None.
- Existing targeted tests: none referenced `risk_engine` / `check_order`.
