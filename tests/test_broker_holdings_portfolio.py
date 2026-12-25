"""Broker-holdings overlays + Portfolio sync tests.

Covers the live-sync bugs fixed after real broker connections:
- /api/broker/holdings 500 when corporate_confidence_scores uses confidence_score_12m
- Portfolio page showing zero positions after a broker holdings sync
- Broker snapshot LTP fallback when local parquet cache is missing
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engines.broker import sync_engine
from engines.portfolio import portfolio_engine


def _write_broker_holdings(path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=[
        "symbol", "exchange", "isin", "qty", "avg_cost", "ltp",
        "current_value", "pnl", "pnl_pct", "last_synced",
    ]).to_csv(path, index=False)


def test_overlay_intelligence_handles_confidence_score_12m_and_missing_files(monkeypatch, tmp_dir):
    intel_dir = tmp_dir / "intelligence"
    intel_dir.mkdir(parents=True)
    (intel_dir / "bull_run_probability.csv").write_text(
        "symbol,sector,label,bull_run_score\nRELIANCE,Energy,BULL_RUN,81\n", encoding="utf-8",
    )
    (intel_dir / "corporate_confidence_scores.csv").write_text(
        "symbol,confidence_score_12m,sector\nRELIANCE,72,Energy\n", encoding="utf-8",
    )
    (intel_dir / "sector_rotation_intelligence.csv").write_text(
        "sector,rotation_signal\nEnergy,EARLY_ROTATION\n", encoding="utf-8",
    )
    # ml_bull_run_scores.csv intentionally missing.
    monkeypatch.setattr(sync_engine, "cfg", SimpleNamespace(INTELLIGENCE_DIR=intel_dir))

    df = pd.DataFrame([{
        "symbol": "reliance", "exchange": "NSE", "isin": "INE002A01018", "qty": 10,
        "avg_cost": 2500.0, "ltp": 2600.0, "current_value": 26000.0,
        "pnl": 1000.0, "pnl_pct": 4.0, "last_synced": "2026-12-25 20:27:36",
    }])
    out = sync_engine.overlay_intelligence(df)
    row = out.iloc[0]
    assert row["symbol"] == "RELIANCE"
    assert row["label"] == "BULL_RUN" and float(row["bull_run_score"]) == 81.0
    assert float(row["confidence_score"]) == 72.0
    assert row["rotation_signal"] == "EARLY_ROTATION"
    assert row["key_signal"] == "STRONG BUY"
    assert pd.isna(row["ml_bull_run_score"])


def test_broker_holdings_endpoint_returns_json_after_overlay(monkeypatch, tmp_dir):
    from backend.routers import broker as broker_router

    portfolio_dir = tmp_dir / "portfolio"
    holdings_path = portfolio_dir / "broker_holdings.csv"
    _write_broker_holdings(holdings_path, [
        {"symbol": "TEJASNET", "exchange": "NSE", "isin": "INE010J01012", "qty": 78,
         "avg_cost": 636.58, "ltp": 391.50, "current_value": 30537.0,
         "pnl": -19116.24, "pnl_pct": -38.50, "last_synced": "2026-12-25 20:27:36"},
        {"symbol": "UNKNOWNCO", "exchange": "NSE", "isin": "", "qty": 1,
         "avg_cost": 100.0, "ltp": 110.0, "current_value": 110.0,
         "pnl": 10.0, "pnl_pct": 10.0, "last_synced": "2026-12-25 20:27:36"},
    ])
    intel_dir = tmp_dir / "intelligence"
    intel_dir.mkdir(parents=True)
    (intel_dir / "corporate_confidence_scores.csv").write_text(
        "symbol,confidence_score_12m\nTEJASNET,65\n", encoding="utf-8",
    )
    monkeypatch.setattr(sync_engine, "BROKER_HOLDINGS", holdings_path)
    monkeypatch.setattr(sync_engine, "PORTFOLIO_DIR", portfolio_dir)
    monkeypatch.setattr(sync_engine, "cfg", SimpleNamespace(INTELLIGENCE_DIR=intel_dir))

    app = FastAPI()
    app.include_router(broker_router.router)
    client = TestClient(app)
    resp = client.get("/api/broker/holdings")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 2 and body["last_synced"] == "2026-12-25 20:27:36"
    by_symbol = {row["symbol"]: row for row in body["holdings"]}
    assert by_symbol["TEJASNET"]["exchange"] == "NSE"
    assert by_symbol["TEJASNET"]["qty"] == 78
    assert by_symbol["TEJASNET"]["ltp"] == 391.5
    assert by_symbol["TEJASNET"]["confidence_score"] == 65
    assert by_symbol["TEJASNET"]["key_signal"] == "CONSIDER STOP LOSS"
    assert by_symbol["UNKNOWNCO"].get("sector") is None
    assert by_symbol["UNKNOWNCO"]["confidence_score"] is None
    # Response must be strictly JSON-compliant (no NaN values).
    json.dumps(body, allow_nan=False)


def _isolate_portfolio(monkeypatch, tmp_dir):
    portfolio_dir = tmp_dir / "portfolio"
    portfolio_dir.mkdir(parents=True, exist_ok=True)
    intel_dir = tmp_dir / "no_intel"
    monkeypatch.setattr(portfolio_engine, "PORTFOLIO_DIR", portfolio_dir)
    monkeypatch.setattr(portfolio_engine, "TRANSACTIONS_CSV", portfolio_dir / "transactions.csv")
    monkeypatch.setattr(portfolio_engine, "BROKER_HOLDINGS_CSV", portfolio_dir / "broker_holdings.csv")
    monkeypatch.setattr(portfolio_engine, "POSITIONS_CSV", portfolio_dir / "positions.csv")
    monkeypatch.setattr(portfolio_engine, "INTEL_CSV", portfolio_dir / "portfolio_intelligence.csv")
    for attr, name in (
        ("BULL_RUN_CSV", "bull_run_probability.csv"),
        ("ML_SCORES_CSV", "ml_bull_run_scores.csv"),
        ("ANN_CSV", "company_announcements.csv"),
        ("CONFIDENCE_CSV", "corporate_confidence_scores.csv"),
        ("ROTATION_CSV", "sector_rotation_intelligence.csv"),
    ):
        monkeypatch.setattr(portfolio_engine, attr, intel_dir / name)
    monkeypatch.setattr(portfolio_engine, "cfg", SimpleNamespace(STOCK_HISTORY_CACHE=tmp_dir / "no_cache"))
    return portfolio_dir


def test_portfolio_rebuild_includes_broker_snapshot_without_double_counting(monkeypatch, tmp_dir):
    portfolio_dir = _isolate_portfolio(monkeypatch, tmp_dir)
    _write_broker_holdings(portfolio_dir / "broker_holdings.csv", [
        {"symbol": "HDFCBANK", "exchange": "NSE", "isin": "INE040A01034", "qty": 4,
         "avg_cost": 1600.0, "ltp": 1700.0, "current_value": 6800.0,
         "pnl": 400.0, "pnl_pct": 6.25, "last_synced": "2026-12-25 20:27:36"},
        {"symbol": "INFY", "exchange": "NSE", "isin": "", "qty": 2,
         "avg_cost": 1400.0, "ltp": 1500.0, "current_value": 3000.0,
         "pnl": 200.0, "pnl_pct": 7.14, "last_synced": "2026-12-25 20:27:36"},
        {"symbol": "TCS", "exchange": "NSE", "isin": "", "qty": 1,
         "avg_cost": 3000.0, "ltp": 3100.0, "current_value": 3100.0,
         "pnl": 100.0, "pnl_pct": 3.33, "last_synced": "2026-12-25 20:27:36"},
    ])
    # INFY is governed by the transaction ledger (qty 5 @ 1300), so the broker's
    # snapshot row (qty 2 @ 1400) must NOT be added on top.
    pd.DataFrame([
        {"date": "2026-01-01", "symbol": "INFY", "action": "BUY", "qty": 5, "price": 1300.0, "notes": ""},
    ]).to_csv(portfolio_engine.TRANSACTIONS_CSV, index=False)

    assert portfolio_engine.rebuild() is True
    intel = portfolio_engine.load_intelligence()
    assert set(intel["symbol"]) == {"HDFCBANK", "INFY", "TCS"}
    by_symbol = intel.set_index("symbol")

    infy = by_symbol.loc["INFY"]
    assert float(infy["qty"]) == 5.0 and float(infy["avg_cost"]) == 1300.0
    assert float(infy["invested"]) == 6500.0
    # Broker snapshot LTP is used as fallback when the local parquet cache is absent.
    assert float(infy["ltp"]) == 1500.0 and float(infy["current_value"]) == 7500.0

    hdfc = by_symbol.loc["HDFCBANK"]
    assert float(hdfc["qty"]) == 4.0 and float(hdfc["invested"]) == 6400.0
    assert float(hdfc["ltp"]) == 1700.0 and float(hdfc["current_value"]) == 6800.0
    assert float(hdfc["unrealized_pnl"]) == 400.0
    assert str(hdfc["first_bought"]) == "2026-12-25"

    analytics = portfolio_engine.compute_analytics(intel)
    assert analytics["num_positions"] == 3
    assert analytics["total_invested"] == 15900.0
    assert analytics["current_value"] == 17400.0
    assert analytics["unrealized_pnl"] == 1500.0

    saved_positions = pd.read_csv(portfolio_engine.POSITIONS_CSV)
    assert set(saved_positions["symbol"]) == {"HDFCBANK", "INFY", "TCS"}


def test_portfolio_rebuild_handles_empty_broker_snapshot(monkeypatch, tmp_dir):
    portfolio_dir = _isolate_portfolio(monkeypatch, tmp_dir)
    pd.DataFrame(columns=[
        "symbol", "exchange", "isin", "qty", "avg_cost", "ltp",
        "current_value", "pnl", "pnl_pct", "last_synced",
    ]).to_csv(portfolio_dir / "broker_holdings.csv", index=False)
    pd.DataFrame(columns=["date", "symbol", "action", "qty", "price", "notes"]).to_csv(
        portfolio_engine.TRANSACTIONS_CSV, index=False,
    )
    assert portfolio_engine.rebuild() is True
    saved_positions = pd.read_csv(portfolio_engine.POSITIONS_CSV)
    assert saved_positions.empty


def test_portfolio_endpoint_serialises_nan_positions_as_null(monkeypatch):
    from backend.routers import portfolio as portfolio_router

    intel = pd.DataFrame([{
        "symbol": "TEJASNET", "qty": 78.0, "avg_cost": 636.58, "invested": 49653.24,
        "first_bought": "2026-12-25", "last_action_date": "2026-12-25",
        "ltp": 391.50, "current_value": 30537.0, "unrealized_pnl": -19116.24,
        "unrealized_pnl_pct": -38.5, "sector": None, "intel_as_of": None,
        "bull_run_score": 37.43, "bull_run_label": "NEUTRAL",
        "ml_bull_run_score": None, "ml_label": None, "ann_score_30d": None,
        "corp_confidence": None, "rotation_signal": None, "key_signal": "CONSIDER STOP LOSS",
    }])
    monkeypatch.setattr(portfolio_router, "load_intelligence", lambda: intel)

    app = FastAPI()
    app.include_router(portfolio_router.router)
    client = TestClient(app)
    resp = client.get("/api/portfolio")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["analytics"]["num_positions"] == 1
    assert body["analytics"]["current_value"] == 30537.0
    first = body["positions"][0]
    assert first["symbol"] == "TEJASNET"
    assert first["ml_bull_run_score"] is None and first["sector"] is None
    json.dumps(body, allow_nan=False)
