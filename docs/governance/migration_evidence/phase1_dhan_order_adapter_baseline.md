# Migration baseline — Phase 1 Engine 3: Dhan order adapter

Date: 2026-12-31
Engine: `engines/execution/dhan_order_adapter.py`
Tests: `tests/test_dhan_order_adapter.py`

## Baseline defects

- Constructor called `from dhanhq import dhanhq as DhanHQ; DhanHQ(client_id, token)`.
  Installed `dhanhq.dhanhq` is a module, not callable; verified TypeError at runtime.
  Read adapter (`engines/broker/dhan_adapter.py`) correctly uses
  `dhanhq(DhanContext(client_id, token))`.
- No gate check in the write-capable adapter constructor; live order path relied only on
  `order_manager` config flag.
- `get_order_status` read `data["price"]` as average fill price (limit/order price, not
  traded average) and only looked at `filledQty`.
- `place_order` accepted any exchange/order type/action/qty and silently defaulted unknown
  order types to MARKET; SL/SL-M mappings had no trigger price support.
