from __future__ import annotations

import csv
import json
from pathlib import Path

from engines.execution import order_manager as om
from engines.execution import risk_engine as re_engine


def _cfg(tmp_path, monkeypatch, **overrides):
    data = {
        "paper_mode": True,
        "portfolio_value": 100000.0,
        "max_position_pct": 10.0,
        "max_sector_pct": 25.0,
        "min_cash_pct": 10.0,
        "allow_duplicate_orders": False,
    }
    data.update(overrides)
    path = tmp_path / "execution_config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(re_engine, "CONFIG_FILE", path)
    return path


def _check(**kw):
    base = dict(
        symbol="RELIANCE",
        sector="ENERGY",
        order_value=10000.0,
        portfolio_value=100000.0,
        cash_available=100000.0,
        pending_symbols=[],
        holdings_by_sector={},
    )
    base.update(kw)
    return re_engine.check_order(**base)


def test_missing_portfolio_value_fails_closed(tmp_path, monkeypatch):
    _cfg(tmp_path, monkeypatch)
    result = _check(portfolio_value=0.0)
    assert result.passed is False
    assert "fail closed" in result.reason.lower()


def test_invalid_inputs_fail_closed(tmp_path, monkeypatch):
    _cfg(tmp_path, monkeypatch)
    assert _check(symbol=" ").passed is False
    assert _check(order_value=0).passed is False
    assert _check(order_value=-5).passed is False
    assert _check(order_value="abc").passed is False
    assert _check(pending_symbols=None).passed is False
    assert _check(holdings_by_sector=None).passed is False
    assert _check(holdings_by_sector={"ENERGY": "bad"}).passed is False
    assert _check(cash_available=-1).passed is False
    assert _check(cash_available="bad").passed is False


def test_duplicate_guard_still_blocks(tmp_path, monkeypatch):
    _cfg(tmp_path, monkeypatch)
    result = _check(pending_symbols=["reliance"])
    assert result.passed is False
    assert "Duplicate" in result.reason


def test_position_size_and_sector_caps(tmp_path, monkeypatch):
    _cfg(tmp_path, monkeypatch)
    assert _check(order_value=20000.0).passed is False
    result = _check(holdings_by_sector={"ENERGY": 20000.0})
    assert result.passed is False
    assert "Sector ENERGY" in result.reason
    # lowercase sector key is normalised by check_order
    result = _check(sector="energy", holdings_by_sector={"ENERGY": 20000.0})
    assert result.passed is False


def test_cash_floor_checks_when_cash_is_zero(tmp_path, monkeypatch):
    _cfg(tmp_path, monkeypatch)
    result = _check(cash_available=0.0)
    assert result.passed is False
    assert "cash floor" in result.reason.lower()


def test_valid_order_passes(tmp_path, monkeypatch):
    _cfg(tmp_path, monkeypatch)
    result = _check()
    assert result.passed is True


def _write_portfolio(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["symbol", "qty", "current_value", "sector"])
        writer.writeheader()
        writer.writerows(rows)


def _paper_setup(tmp_path, monkeypatch, config: dict, portfolio_rows: list[dict] | None):
    monkeypatch.setattr(om, "EXEC_DIR", tmp_path / "execution")
    monkeypatch.setattr(om, "ORDERS_CSV", tmp_path / "execution" / "orders.csv")
    monkeypatch.setattr(om, "load_config", lambda: config)
    cfg_path = tmp_path / "execution_config.json"
    cfg_path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setattr(re_engine, "CONFIG_FILE", cfg_path)
    portfolio = tmp_path / "portfolio_intelligence.csv"
    if portfolio_rows is not None:
        _write_portfolio(portfolio, portfolio_rows)
    monkeypatch.setattr(om, "PORTFOLIO_INTEL_CSV", portfolio)
    monkeypatch.setattr(om, "_fetch_ltp", lambda symbol: 100.0)


BASE_CONFIG = {
    "paper_mode": True,
    "portfolio_value": 100000.0,
    "max_position_pct": 10.0,
    "max_sector_pct": 25.0,
    "min_cash_pct": 10.0,
    "allow_duplicate_orders": False,
}


def test_order_manager_rejects_invalid_inputs(tmp_path, monkeypatch):
    _paper_setup(tmp_path, monkeypatch, dict(BASE_CONFIG), [])
    assert om.place_order(symbol="", sector="IT", action="BUY", qty=1, price=100.0)["success"] is False
    assert om.place_order(symbol="X", sector="IT", action="HOLD", qty=1, price=100.0)["success"] is False
    assert om.place_order(symbol="X", sector="IT", action="BUY", qty=0, price=100.0)["success"] is False
    assert om.place_order(symbol="X", sector="IT", action="BUY", qty=-1, price=100.0)["success"] is False
    assert om.place_order(symbol="X", sector="IT", action="BUY", qty=1, price=100.0, order_type="STOP")["success"] is False
    assert om.place_order(symbol="X", sector="IT", action="BUY", qty=1, price=0.0, order_type="LIMIT")["success"] is False
    assert not om.ORDERS_CSV.exists()


def test_order_manager_fails_closed_on_missing_holdings(tmp_path, monkeypatch):
    _paper_setup(tmp_path, monkeypatch, dict(BASE_CONFIG), None)
    result = om.place_order(symbol="RELIANCE", sector="ENERGY", action="BUY", qty=1, price=100.0)
    assert result["success"] is False
    assert "holdings snapshot missing" in result["message"].lower()
    assert not om.ORDERS_CSV.exists()


def test_order_manager_uses_real_sector_exposure(tmp_path, monkeypatch):
    _paper_setup(
        tmp_path, monkeypatch, dict(BASE_CONFIG),
        [{"symbol": "RELIANCE", "qty": 250, "current_value": 30000.0, "sector": "ENERGY"}],
    )
    # ENERGY already 30% of portfolio -> adding any ENERGY order breaches 25% cap.
    result = om.place_order(symbol="ONGC", sector="ENERGY", action="BUY", qty=1, price=100.0)
    assert result["success"] is False
    assert "Sector ENERGY" in result["message"]


def test_order_manager_fails_when_portfolio_value_unset(tmp_path, monkeypatch):
    cfg = dict(BASE_CONFIG)
    cfg["portfolio_value"] = 0.0
    _paper_setup(tmp_path, monkeypatch, cfg, [])
    result = om.place_order(symbol="RELIANCE", sector="ENERGY", action="BUY", qty=1, price=100.0)
    assert result["success"] is False
    assert "fail closed" in result["message"].lower()


def test_paper_market_order_requires_ltp(tmp_path, monkeypatch):
    _paper_setup(tmp_path, monkeypatch, dict(BASE_CONFIG), [])
    monkeypatch.setattr(om, "_fetch_ltp", lambda symbol: 0.0)
    result = om.place_order(symbol="RELIANCE", sector="ENERGY", action="BUY", qty=1, price=0.0)
    assert result["success"] is False
    assert "No LTP" in result["message"]


def test_paper_order_passes_with_valid_holdings(tmp_path, monkeypatch):
    _paper_setup(
        tmp_path, monkeypatch, dict(BASE_CONFIG),
        [{"symbol": "INFY", "qty": 10, "current_value": 10000.0, "sector": "IT"}],
    )
    result = om.place_order(symbol="RELIANCE", sector="ENERGY", action="BUY", qty=1, price=100.0)
    assert result["success"] is True
    assert "PAPER" in result["message"]
    assert om.ORDERS_CSV.exists()
