from __future__ import annotations

import json

import pytest
from fastapi import HTTPException

from backend.routers import execution as execution_router
from engines.execution import order_manager as om
from engines.execution import risk_engine as re_engine


def _valid_gate() -> dict:
    return {
        "status": "PASSED",
        "validated_on": "2026-12-31",
        "evidence": ["docs/governance/migration_evidence/example.md"],
        "strategies": [{"name": "weekly_rsi_portfolio", "verdict": "PASS"}],
    }


def _write_gate(tmp_path, payload) -> None:
    (tmp_path / "live_trading_gate.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


def test_live_gate_closed_without_env(tmp_path, monkeypatch):
    monkeypatch.delenv(om.LIVE_TRADING_ENV, raising=False)
    monkeypatch.setattr(om, "LIVE_GATE_FILE", tmp_path / "live_trading_gate.json")
    _write_gate(tmp_path, _valid_gate())
    gate = om.live_trading_gate()
    assert gate["allowed"] is False
    assert om.LIVE_TRADING_ENV in gate["reason"]


def test_live_gate_requires_valid_governed_record(tmp_path, monkeypatch):
    gate_file = tmp_path / "live_trading_gate.json"
    monkeypatch.setenv(om.LIVE_TRADING_ENV, "1")
    monkeypatch.setattr(om, "LIVE_GATE_FILE", gate_file)

    # Missing record -> blocked.
    assert om.live_trading_gate()["allowed"] is False

    # Invalid JSON -> blocked.
    gate_file.write_text("{not json", encoding="utf-8")
    assert om.live_trading_gate()["allowed"] is False

    # Wrong status -> blocked.
    _write_gate(tmp_path, {**_valid_gate(), "status": "FAILED"})
    assert om.live_trading_gate()["allowed"] is False

    # Missing validated_on -> blocked.
    payload = _valid_gate()
    payload.pop("validated_on")
    _write_gate(tmp_path, payload)
    assert om.live_trading_gate()["allowed"] is False

    # Empty evidence -> blocked.
    _write_gate(tmp_path, {**_valid_gate(), "evidence": []})
    assert om.live_trading_gate()["allowed"] is False

    # Any non-PASS strategy -> blocked.
    _write_gate(tmp_path, {
        **_valid_gate(),
        "strategies": [{"name": "x", "verdict": "FAIL"}],
    })
    assert om.live_trading_gate()["allowed"] is False

    # No strategies -> blocked.
    _write_gate(tmp_path, {**_valid_gate(), "strategies": []})
    assert om.live_trading_gate()["allowed"] is False

    # Complete PASS record + env -> allowed.
    _write_gate(tmp_path, _valid_gate())
    gate = om.live_trading_gate()
    assert gate["allowed"] is True


def test_place_order_blocks_live_when_gate_closed_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv(om.LIVE_TRADING_ENV, raising=False)
    monkeypatch.setattr(om, "LIVE_GATE_FILE", tmp_path / "missing_gate.json")
    monkeypatch.setattr(om, "EXEC_DIR", tmp_path / "execution")
    monkeypatch.setattr(om, "ORDERS_CSV", tmp_path / "execution" / "orders.csv")
    monkeypatch.setattr(
        om, "load_config",
        lambda: {"paper_mode": False, "portfolio_value": 100000.0},
    )

    result = om.place_order(
        symbol="RELIANCE", sector="ENERGY", action="BUY", qty=1, price=100.0,
    )

    assert result["success"] is False
    assert "Live order rejected" in result["message"]
    assert not om.ORDERS_CSV.exists()


def test_paper_order_still_works(tmp_path, monkeypatch):
    monkeypatch.setattr(om, "EXEC_DIR", tmp_path / "execution")
    monkeypatch.setattr(om, "ORDERS_CSV", tmp_path / "execution" / "orders.csv")
    monkeypatch.setattr(
        om, "load_config",
        lambda: {
            "paper_mode": True,
            "portfolio_value": 100000.0,
            "max_position_pct": 15.0,
            "max_sector_pct": 25.0,
            "min_cash_pct": 10.0,
            "allow_duplicate_orders": False,
        },
    )
    monkeypatch.setattr(re_engine, "CONFIG_FILE", tmp_path / "no_config.json")
    (tmp_path / "portfolio_intelligence.csv").write_text(
        "symbol,qty,current_value,sector\n", encoding="utf-8"
    )
    monkeypatch.setattr(om, "PORTFOLIO_INTEL_CSV", tmp_path / "portfolio_intelligence.csv")
    monkeypatch.setattr(om, "_fetch_ltp", lambda symbol: 100.0)

    result = om.place_order(
        symbol="RELIANCE", sector="ENERGY", action="BUY", qty=1, price=100.0,
        portfolio_value=100000.0,
    )

    assert result["success"] is True
    assert "PAPER" in result["message"]
    assert om.ORDERS_CSV.exists()


def test_router_blocks_disabling_paper_mode_when_gate_closed(monkeypatch):
    monkeypatch.setattr(
        execution_router, "live_trading_gate",
        lambda: {"allowed": False, "reason": "gate closed"},
    )
    with pytest.raises(HTTPException) as exc:
        execution_router.update_config(execution_router.ConfigUpdate(paper_mode=False))
    assert exc.value.status_code == 409
    assert "Live trading is locked" in exc.value.detail


def test_router_get_config_reports_effective_paper_mode(monkeypatch):
    monkeypatch.setattr(
        execution_router, "load_config",
        lambda: {"paper_mode": False, "portfolio_value": 0.0},
    )
    monkeypatch.setattr(
        execution_router, "live_trading_gate",
        lambda: {"allowed": False, "reason": "gate closed"},
    )
    data = execution_router.get_config()
    assert data["paper_mode"] is True
    assert data["live_trading_allowed"] is False


def test_router_allows_saving_paper_mode_when_gate_closed(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        execution_router, "live_trading_gate",
        lambda: {"allowed": False, "reason": "gate closed"},
    )
    monkeypatch.setattr(
        execution_router, "save_config",
        lambda updates: captured.update(updates) or {**updates, "paper_mode": True},
    )
    result = execution_router.update_config(execution_router.ConfigUpdate(paper_mode=True))
    assert captured == {"paper_mode": True}
    assert result["paper_mode"] is True
