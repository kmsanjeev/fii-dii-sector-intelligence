from __future__ import annotations

import json
import types

import pytest

from engines.execution import order_manager as om
from engines.execution.dhan_order_adapter import DhanOrderAdapter


def _write_gate(path) -> None:
    path.write_text(json.dumps({
        "status": "PASSED",
        "validated_on": "2026-12-31",
        "evidence": ["docs/governance/migration_evidence/example.md"],
        "strategies": [{"name": "example", "verdict": "PASS"}],
    }), encoding="utf-8")


class FakeClient:
    def __init__(self):
        self.calls = []
        self.status_payload = {
            "status": "success",
            "data": {
                "orderStatus": "TRADED",
                "tradedQuantity": 7,
                "averagePrice": 245.5,
                "price": 200.0,
            },
        }

    def place_order(self, **kwargs):
        self.calls.append(kwargs)
        return {"status": "success", "data": {"orderId": "OID1"}}

    def cancel_order(self, order_id):
        self.calls.append(("cancel", order_id))
        return {"status": "success", "data": {}}

    def get_order_by_id(self, order_id):
        self.calls.append(("status", order_id))
        return self.status_payload


def _adapter_with_fake():
    adapter = DhanOrderAdapter.__new__(DhanOrderAdapter)
    adapter._client = FakeClient()
    return adapter


def test_adapter_constructor_blocked_without_gate(tmp_path, monkeypatch):
    monkeypatch.delenv(om.LIVE_TRADING_ENV, raising=False)
    monkeypatch.setattr(om, "LIVE_GATE_FILE", tmp_path / "missing_gate.json")
    with pytest.raises(RuntimeError, match="Live trading is locked"):
        DhanOrderAdapter("1234567890", "dummy-token")


def test_adapter_constructor_uses_dhan_context_when_gate_open(tmp_path, monkeypatch):
    gate_file = tmp_path / "live_trading_gate.json"
    _write_gate(gate_file)
    monkeypatch.setenv(om.LIVE_TRADING_ENV, "1")
    monkeypatch.setattr(om, "LIVE_GATE_FILE", gate_file)

    adapter = DhanOrderAdapter("1234567890", "dummy-token")

    assert not isinstance(adapter._client, types.ModuleType)
    assert hasattr(adapter._client, "place_order")
    assert hasattr(adapter._client, "cancel_order")
    assert hasattr(adapter._client, "get_order_by_id")


def test_place_order_validates_inputs_before_calling_client():
    adapter = _adapter_with_fake()
    cases = [
        dict(action="HOLD", qty=1, exchange="NSE", order_type="MARKET", price=0.0),
        dict(action="BUY", qty=0, exchange="NSE", order_type="MARKET", price=0.0),
        dict(action="BUY", qty=-1, exchange="NSE", order_type="MARKET", price=0.0),
        dict(action="BUY", qty=True, exchange="NSE", order_type="MARKET", price=0.0),
        dict(action="BUY", qty=1, exchange="NSE", order_type="STOP", price=0.0),
        dict(action="BUY", qty=1, exchange="NSE", order_type="LIMIT", price=0.0),
        dict(action="BUY", qty=1, exchange="NSE", order_type="MARKET", price=0.0, product_type="BAD"),
        dict(action="BUY", qty=1, exchange="MCX", order_type="MARKET", price=0.0),
    ]
    for case in cases:
        oid, err = adapter.place_order(security_id="123", **case)
        assert oid == "" and err
    assert adapter._client.calls == []


def test_place_order_success_and_argument_mapping():
    adapter = _adapter_with_fake()
    oid, err = adapter.place_order(
        security_id="123", exchange="NSE", action="buy", qty=5,
        order_type="MARKET", price=0.0,
    )
    assert (oid, err) == ("OID1", "")
    call = adapter._client.calls[0]
    assert call["security_id"] == "123"
    assert call["exchange_segment"] == "NSE_EQ"
    assert call["transaction_type"] == "BUY"
    assert call["quantity"] == 5
    assert call["order_type"] == "MARKET"
    assert call["price"] == 0


def test_status_uses_traded_average_price_not_limit_price():
    adapter = _adapter_with_fake()
    result = adapter.get_order_status("OID1")
    assert result == {"status": "FILLED", "filled_qty": 7, "avg_price": 245.5}

    adapter._client.status_payload = {
        "status": "success",
        "data": {
            "orderStatus": "PART_TRADED",
            "filledQty": 3,
            "avgTradedPrice": 101.25,
            "price": 99.0,
        },
    }
    result = adapter.get_order_status("OID1")
    assert result == {"status": "PENDING", "filled_qty": 3, "avg_price": 101.25}


def test_cancel_order_success_and_failure():
    adapter = _adapter_with_fake()
    assert adapter.cancel_order("OID1") == ""

    class RejectClient(FakeClient):
        def cancel_order(self, order_id):
            return {"status": "failure", "remarks": {"message": "already traded"}}

    adapter._client = RejectClient()
    assert adapter.cancel_order("OID1") == "already traded"
