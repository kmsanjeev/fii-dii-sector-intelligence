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


def test_normalize_holdings_includes_hdfc_net_holding_quantity():
    from engines.broker import mcp_broker

    rows = [
        {"symbol": "ACC", "exchange": "NSE", "quantity": 0, "net_holding_quantity": 28,
         "pledge_quantity": 28, "buy_avg": 1832.02, "ltp": 1048.8},
        {"symbol": "EQUITASBNK", "exchange": "NSE", "quantity": 72, "net_holding_quantity": 684,
         "pledge_quantity": 612, "buy_avg": 79.18, "ltp": 49.91},
        {"symbol": "SOLD", "exchange": "NSE", "quantity": 0, "net_holding_quantity": 0,
         "buy_avg": 100.0, "ltp": 90.0},
    ]
    holdings = mcp_broker.normalize_holdings(rows)
    assert [(h.symbol, h.qty) for h in holdings] == [("ACC", 28), ("EQUITASBNK", 684)]
    acc = holdings[0]
    assert acc.avg_cost == 1832.02 and acc.ltp == 1048.8
    assert acc.current_value == round(28 * 1048.8, 2)
    assert acc.pnl == round(28 * (1048.8 - 1832.02), 2)


def test_normalize_holdings_includes_hdfc_mtf_pms_quantity_rows():
    from engines.broker import mcp_broker

    rows = [
        {"symbol": "GABRIEL", "exchange": "NSE", "quantity": 0, "free_quantity": 0,
         "pledge_quantity": 0, "net_holding_quantity": 0, "pms_quantity": 33,
         "actual_buy_avg": 1550.55, "buy_avg": 1550.55, "ltp": 1465.5},
    ]
    holdings = mcp_broker.normalize_holdings(rows)
    assert [(h.symbol, h.qty) for h in holdings] == [("GABRIEL", 33)]
    assert holdings[0].avg_cost == 1550.55
    assert holdings[0].current_value == round(33 * 1465.5, 2)


def test_hdfc_holdings_retry_on_null_payload(monkeypatch):
    from engines.broker import mcp_broker

    calls: list[tuple] = []
    replies = [
        {"content": [{"type": "text", "text": json.dumps({"status": "", "message": "", "data": {"holdings": None}})}]},
        {"content": [{"type": "text", "text": json.dumps({"status": "success", "message": "", "data": {"holdings": [
            {"symbol": "ACC", "exchange": "NSE", "quantity": 0, "net_holding_quantity": 28,
             "pledge_quantity": 28, "buy_avg": 1832.02, "ltp": 1048.8},
            {"symbol": "SOLD", "exchange": "NSE", "quantity": 0, "net_holding_quantity": 0,
             "buy_avg": 100.0, "ltp": 90.0},
        ]}})}]},
    ]

    def fake_call(conn, tool, args=None):
        calls.append((tool, args or {}))
        result = replies.pop(0)
        return result, mcp_broker.result_text(result)

    monkeypatch.setattr(mcp_broker, "_hdfc_call", fake_call)
    monkeypatch.setattr(mcp_broker.time, "sleep", lambda *_a, **_k: None)
    holdings = mcp_broker._hdfc_holdings_rows({"provider": "hdfc-sky", "session_id": "s"})
    assert len(calls) == 2 and calls[0][0] == "fetchHoldings"
    assert [(h.symbol, h.qty) for h in holdings] == [("ACC", 28)]
    assert holdings[0].pnl == round(28 * (1048.8 - 1832.02), 2)


def test_hdfc_positions_normalization_handles_fno_and_short(monkeypatch):
    from engines.broker import mcp_broker

    def fake_call(conn, tool, args=None):
        assert tool in {"fetchPositions", "fetchHoldings"}
        if tool == "fetchHoldings":
            payload = {"status": "success", "message": "", "data": {"holdings": []}}
        elif args.get("type") == "historical":
            payload = {"status": "success", "message": "", "data": [
                {"symbol": "NIFTY26DECFUT", "exchange": "NFO", "product": "NRML", "segment": "Derivatives",
                 "net_quantity": 50, "average_price": 24000.0, "ltp": 24100.0, "multiplier": 50},
                {"symbol": "YESBANK", "exchange": "NSE", "product": "MIS", "segment": "Capital",
                 "net_quantity": -10, "average_price": 0, "average_buy_price": 0,
                 "average_sell_price": 20.5, "ltp": 19.5, "multiplier": 1},
                {"symbol": "ZERO", "exchange": "NSE", "net_quantity": 0, "ltp": 10},
            ]}
        else:
            payload = {"status": "success", "message": "", "data": []}
        result = {"content": [{"type": "text", "text": json.dumps(payload)}]}
        return result, mcp_broker.result_text(result)

    monkeypatch.setattr(mcp_broker, "_hdfc_call", fake_call)
    positions = mcp_broker._hdfc_positions({"provider": "hdfc-sky", "session_id": "s"})
    assert [
        (p.symbol, p.exchange, p.product, p.segment, p.qty, p.avg_cost, p.ltp, p.pnl)
        for p in positions
    ] == [
        ("NIFTY26DECFUT", "NFO", "NRML", "Derivatives", 50, 24000.0, 24100.0, 250000.0),
        ("YESBANK", "NSE", "MIS", "Capital", -10, 20.5, 19.5, 10.0),
    ]


def test_hdfc_positions_include_mtf_holdings_rows(monkeypatch):
    from engines.broker import mcp_broker

    def fake_call(conn, tool, args=None):
        if tool == "fetchHoldings":
            payload = {"status": "success", "message": "", "data": {"holdings": [
                {"symbol": "TEJASNET", "exchange": "NSE", "quantity": 78, "net_holding_quantity": 78,
                 "pms_quantity": 78, "buy_avg": 636.58, "ltp": 386.5},
                {"symbol": "GABRIEL", "exchange": "NSE", "quantity": 0, "net_holding_quantity": 0,
                 "pms_quantity": 33, "actual_buy_avg": 1550.55, "buy_avg": 1550.55, "ltp": 1465.5},
            ]}}
        else:
            payload = {"status": "success", "message": "", "data": []}
        result = {"content": [{"type": "text", "text": json.dumps(payload)}]}
        return result, mcp_broker.result_text(result)

    monkeypatch.setattr(mcp_broker, "_hdfc_call", fake_call)
    positions = mcp_broker._hdfc_positions({"provider": "hdfc-sky", "session_id": "s"})
    assert [(p.symbol, p.product, p.segment, p.qty, p.avg_cost) for p in positions] == [
        ("GABRIEL", "MTF", "MTF", 33, 1550.55),
    ]


def test_dhan_and_kite_positions_parsing():
    from engines.broker import mcp_broker

    assert mcp_broker.parse_dhan_positions_text("📈 No open positions.") == []
    assert mcp_broker._dhan_is_no_positions_text("📈 No open positions.") is True
    text = (
        "📈 Open Positions (2)\n\n"
        "NIFTY 26DEC FUT (NSE_FNO)\n"
        "  Net Qty: 50\n"
        "  Avg Price: ₹24,000.00\n"
        "  LTP: ₹24,100.00\n"
        "  P&L: ₹250000.00\n"
        "  Product: NRML\n\n"
        "RELIANCE (NSE_EQ)\n"
        "  Net Qty: -10\n"
        "  Avg Price: ₹1,400.00\n"
        "  LTP: ₹1,380.00\n"
        "  P&L: ₹200.00\n"
        "  Product: MIS\n"
    )
    positions = mcp_broker.parse_dhan_positions_text(text)
    assert [
        (p.symbol, p.qty, p.avg_cost, p.ltp, p.pnl, p.product, p.segment)
        for p in positions
    ] == [
        ("NIFTY 26DEC FUT", 50, 24000.0, 24100.0, 250000.0, "NRML", "NSE_FNO"),
        ("RELIANCE", -10, 1400.0, 1380.0, 200.0, "MIS", "NSE_EQ"),
    ]

    kite_rows = [
        {"tradingsymbol": "INFY", "exchange": "NSE", "product": "MIS", "quantity": 5,
         "average_price": 1400, "last_price": 1420, "pnl": 100, "multiplier": 1, "view": "day"},
        {"tradingsymbol": "INFY", "exchange": "NSE", "product": "MIS", "quantity": 3,
         "average_price": 1400, "last_price": 1420, "pnl": 60, "multiplier": 1, "view": "net"},
    ]
    net_rows = [r for r in kite_rows if r["view"] == "net"]
    normalized = mcp_broker._normalize_positions_from_rows(net_rows)
    assert [(p.symbol, p.qty, p.avg_cost, p.ltp, p.pnl, p.product) for p in normalized] == [
        ("INFY", 3, 1400.0, 1420.0, 60.0, "MIS"),
    ]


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
    monkeypatch.setattr(portfolio_router, "_connected_broker_portfolios", lambda: [])
    monkeypatch.setattr(portfolio_router, "ledger_portfolio", lambda: {
        "provider": "ledger", "display_name": "Ledger", "active": False,
        "holdings_count": 0, "positions_count": 0,
        "analytics": {}, "positions": [], "open_positions": [],
    })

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
