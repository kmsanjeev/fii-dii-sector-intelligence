"""Tests for Today's Futures Playbook (EOD screening, long/short, paper-only)."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pandas as pd

from backend.routers import futures_playbook as playbook_router
from backend.services.futures_playbook import build_playbook


def _frames(*, tech_date: str = "2026-12-28", fno_date: str = "2026-12-28") -> dict[str, pd.DataFrame]:
    technical = pd.DataFrame([
        {
            "symbol": "LONGSTRONG", "close_now": 1000.0, "atr_14": 10.0, "atr_pct": 1.0,
            "trend_signal": "STRONG_UPTREND", "rsi": 60.0, "macd_cross": "BULLISH",
            "adx": 30.0, "adx_strength": "STRONG_TREND", "adx_direction": "BULLISH",
            "prox_52w_high": -2.0, "as_of_date": tech_date,
        },
        {
            "symbol": "SHORTWEAK", "close_now": 500.0, "atr_14": 10.0, "atr_pct": 2.0,
            "trend_signal": "DOWNTREND", "rsi": 40.0, "macd_cross": "BEARISH",
            "adx": 28.0, "adx_strength": "MODERATE_TREND", "adx_direction": "BEARISH",
            "prox_52w_high": -40.0, "as_of_date": tech_date,
        },
        {
            "symbol": "MIXED", "close_now": 300.0, "atr_14": 6.0, "atr_pct": 2.0,
            "trend_signal": "CONSOLIDATING", "rsi": 50.0, "macd_cross": "BULLISH",
            "adx": 14.0, "adx_strength": "RANGING", "adx_direction": "BULLISH",
            "prox_52w_high": -15.0, "as_of_date": tech_date,
        },
    ])
    key_levels = pd.DataFrame([
        {
            "symbol": "LONGSTRONG", "close": 1000.0, "atr_14": 10.0,
            "conf_res_1": 1002.0, "conf_sup_1": 970.0, "as_of_date": tech_date,
        },
        {
            "symbol": "SHORTWEAK", "close": 500.0, "atr_14": 10.0,
            "conf_res_1": 520.0, "conf_sup_1": 498.0, "as_of_date": tech_date,
        },
    ])
    fno = pd.DataFrame([
        {
            "symbol": "LONGSTRONG", "underlying_type": "STOCK", "instrument_class": "FUTURE",
            "contract_id": 111, "oi_signal": "LONG_BUILDUP", "turnover": 2_000_000_000.0,
            "contracts_volume": 5_000.0, "fut_close": 1001.0, "as_of_date": fno_date,
        },
        {
            "symbol": "SHORTWEAK", "underlying_type": "STOCK", "instrument_class": "FUTURE",
            "contract_id": 222, "oi_signal": "SHORT_BUILDUP", "turnover": 2_000_000_000.0,
            "contracts_volume": 5_000.0, "fut_close": 498.0, "as_of_date": fno_date,
        },
    ])
    rotation = pd.DataFrame([
        {"date": "2026-12-28", "sector": "PHARMA", "rotation_signal": "EARLY_ROTATION"},
        {"date": "2026-12-28", "sector": "METAL", "rotation_signal": "DISTRIBUTION"},
    ])
    participant = pd.DataFrame([
        {"date": "2026-12-28", "Market_Regime": "NEUTRAL", "Smart_Money_Score": 1.2},
    ])
    bull = pd.DataFrame([
        {"symbol": "LONGSTRONG", "sector": "PHARMA", "ret_30d": 8.0, "label": "BULL_RUN"},
        {"symbol": "SHORTWEAK", "sector": "METAL", "ret_30d": -8.0, "label": "AVOID"},
    ])
    bhav = pd.DataFrame([
        {"FinInstrmId": 111, "NewBrdLotQty": 100, "FinInstrmTp": "STF"},
        {"FinInstrmId": 222, "NewBrdLotQty": 200, "FinInstrmTp": "STF"},
    ])
    return {
        "technical": technical, "key_levels": key_levels, "fno_intelligence": fno,
        "sector_rotation": rotation, "participant_intelligence": participant,
        "bull_run": bull, "fno_bhavcopy": bhav,
    }


def test_builds_long_and_short_plans_with_risk_sizing():
    playbook = build_playbook(_frames(), capital=1_000_000, risk_pct=0.5, per_side=3)
    assert playbook["contract_version"] == "futures-playbook-1.0"
    assert playbook["no_trade"] is False
    assert playbook["validation"]["status"] == "UNCALIBRATED"
    assert playbook["validation"]["paper_only"] is True
    assert playbook["inputs"]["risk_budget_inr"] == 5000.0
    assert playbook["as_of"]["technical"] == "2026-12-28"

    assert [p["symbol"] for p in playbook["longs"]] == ["LONGSTRONG"]
    long_plan = playbook["longs"][0]
    assert long_plan["direction"] == "LONG"
    assert long_plan["entry"]["trigger"] == 1002.0
    assert long_plan["stop_loss"] == 995.0
    assert long_plan["targets"]["t1"] == 1012.5
    assert long_plan["targets"]["t2"] == 1019.5
    assert long_plan["sizing"]["lot_size"] == 100
    assert long_plan["sizing"]["one_lot_risk_inr"] == 700.0
    assert long_plan["sizing"]["lots"] == 7
    assert long_plan["sizing"]["qty"] == 700
    assert long_plan["sizing"]["tradable"] is True
    assert long_plan["paper_only"] is True
    assert long_plan["confidence"]["status"] == "UNCALIBRATED"

    assert [p["symbol"] for p in playbook["shorts"]] == ["SHORTWEAK"]
    short_plan = playbook["shorts"][0]
    assert short_plan["direction"] == "SHORT"
    assert short_plan["entry"]["trigger"] == 498.0
    assert short_plan["stop_loss"] == 505.0
    assert short_plan["targets"]["t1"] == 487.5
    assert short_plan["targets"]["t2"] == 480.5
    assert short_plan["sizing"]["lot_size"] == 200
    assert short_plan["sizing"]["one_lot_risk_inr"] == 1400.0
    assert short_plan["sizing"]["lots"] == 3
    assert short_plan["sizing"]["qty"] == 600
    assert short_plan["sizing"]["tradable"] is True

    warnings = " ".join(playbook["warnings"])
    assert "UNCALIBRATED" in warnings and "Intraday confirmation" in warnings
    assert "margin is not estimated" in warnings


def test_stale_fno_warning_and_risk_budget_too_small():
    playbook = build_playbook(_frames(fno_date="2026-12-24"), capital=10_000, risk_pct=0.5, per_side=3)
    warnings = " ".join(playbook["warnings"])
    assert "F&O snapshot 2026-12-24 is 4 day(s) older" in warnings
    assert "down-weighted 50%" in warnings
    assert playbook["longs"]
    plan = playbook["longs"][0]
    assert plan["sizing"]["lots"] == 0
    assert plan["sizing"]["qty"] == 0
    assert plan["sizing"]["tradable"] is False
    assert "exceeds per-trade budget" in plan["sizing"]["note"]


def test_no_trade_when_no_setup_passes_filters():
    frames = _frames()
    frames["technical"] = frames["technical"].iloc[[2]].copy()  # MIXED only
    frames["fno_intelligence"] = frames["fno_intelligence"].iloc[[0]].copy()
    frames["fno_intelligence"].loc[:, "symbol"] = "MIXED"
    frames["fno_intelligence"].loc[:, "contract_id"] = 111
    frames["fno_intelligence"].loc[:, "oi_signal"] = "NEUTRAL"
    frames["key_levels"] = frames["key_levels"].iloc[0:0].copy()
    frames["bull_run"] = frames["bull_run"].iloc[0:0].copy()
    # MIXED trend/rsi gives 50 base + 3 + 8 + 5 = 66 -> still above 50; force impossible floor.
    playbook = build_playbook(frames, capital=1_000_000, risk_pct=0.5, min_score=90)
    assert playbook["no_trade"] is True
    assert playbook["longs"] == [] and playbook["shorts"] == []
    assert "No stock futures passed" in (playbook["no_trade_reason"] or "")


def test_route_returns_playbook(monkeypatch):
    captured = {}

    def fake_build(**kwargs):
        captured.update(kwargs)
        return {"contract_version": "futures-playbook-1.0", "longs": [], "shorts": [], "no_trade": True}

    monkeypatch.setattr(playbook_router, "build_playbook", fake_build)
    app = FastAPI()
    app.include_router(playbook_router.router)
    client = TestClient(app)
    response = client.get("/api/futures-playbook", params={"capital": 2500000, "risk_pct": 0.4, "per_side": 2})
    assert response.status_code == 200
    assert captured == {"capital": 2_500_000.0, "risk_pct": 0.4, "per_side": 2, "min_score": 50.0}
    assert response.json()["no_trade"] is True
