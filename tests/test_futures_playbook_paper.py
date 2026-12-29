"""Paper-trade lifecycle tests for Today's Futures Playbook."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routers import futures_playbook as router_module
from backend.services import playbook_paper_book as pb


def _ist(day: int, hour: int, minute: int) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=pb.IST)


@pytest.fixture(autouse=True)
def _confirm_paper_entries(monkeypatch):
    """Lifecycle tests inject a confirmed gate; dedicated tests cover the gate itself."""
    def _confirmed(symbol, direction, price, entry_trigger, now):
        return {
            "status": "CONFIRMED", "symbol": symbol, "direction": direction,
            "checked_at": "29 Dec 2026, 10:10:00 IST", "session_date": "2026-12-29",
            "price": price, "entry_trigger": entry_trigger, "bar_interval": "5m",
            "bar_time": "2026-12-29 10:05:00", "bar_close": price,
            "vwap": entry_trigger - 1.0 if direction == "LONG" else entry_trigger + 1.0,
            "or_high": entry_trigger, "or_low": entry_trigger - 2.0,
            "rel_volume": 2.0, "min_rel_volume": 1.5,
            "checks": {"trigger": True, "vwap": True, "orb": True, "rvol": True},
            "reasons": [], "config": {},
        }
    monkeypatch.setattr(pb, "confirm_paper_entry", _confirmed)


def _plan(direction: str = "LONG", *, tradable: bool = True, lots: int = 7) -> dict:
    return {
        "symbol": "LONGSTRONG" if direction == "LONG" else "SHORTWEAK",
        "sector": "PHARMA" if direction == "LONG" else "METAL",
        "direction": direction,
        "setup": "TREND + OI CONFIRMATION",
        "confidence": {"screening_score": 82.0, "grade": "A_WATCH", "status": "UNCALIBRATED", "note": "uncalibrated"},
        "entry": {"trigger": 1002.0 if direction == "LONG" else 498.0, "zone_low": 998.0, "zone_high": 1004.0},
        "stop_loss": 995.0 if direction == "LONG" else 505.0,
        "targets": {
            "t1": 1012.5 if direction == "LONG" else 487.5,
            "t2": 1019.5 if direction == "LONG" else 480.5,
            "target_r1": 1.5, "target_r2": 2.5,
        },
        "sizing": {
            "lot_size": 100 if direction == "LONG" else 200,
            "lots": lots if tradable else 0,
            "qty": (100 if direction == "LONG" else 200) * (lots if tradable else 0),
            "risk_budget_inr": 5000.0,
            "one_lot_risk_inr": 700.0 if direction == "LONG" else 1400.0,
            "max_loss_inr": 4900.0,
            "reward_t1_inr": 7350.0,
            "reward_t2_inr": 12250.0,
            "tradable": tradable,
            "note": "ok" if tradable else "1 lot risk exceeds per-trade budget Rs 50.",
        },
        "rationale": ["Daily trend STRONG_UPTREND"],
        "invalidation": ["Invalid on close beyond stop."],
        "data": {"close": 1000.0, "atr_14": 10.0, "atr_pct": 1.0, "trend": "STRONG_UPTREND"},
        "paper_only": True,
    }


def _playbook() -> dict:
    return {"longs": [_plan("LONG")], "shorts": [_plan("SHORT", lots=3)]}


def test_armed_to_open_to_t1_to_t2_lifecycle(monkeypatch, tmp_path):
    monkeypatch.setattr(pb, "PAPER_BOOK_PATH", tmp_path / "paper.json")
    trade = pb.create_paper_trade("longstrong", "long", playbook=_playbook(), now=_ist(29, 10, 0))
    assert trade["status"] == "ARMED"
    assert trade["entry_trigger"] == 1002.0
    assert trade["qty"] == 700
    assert trade["planned_risk_inr"] == 4900.0

    # Not triggered yet.
    book = pb.mark_paper_book({"LONGSTRONG": 1000.0}, now=_ist(29, 10, 5))
    assert book["open_trades"][0]["status"] == "ARMED"
    assert book["summary"]["armed_count"] == 1

    # Trigger crossed -> OPEN at trigger price.
    book = pb.mark_paper_book({"LONGSTRONG": 1003.0}, now=_ist(29, 10, 10))
    t = book["open_trades"][0]
    assert t["status"] == "OPEN" and t["entry_price"] == 1002.0
    assert t["last_price"] == 1003.0
    assert t["mtm_pnl"] == 700.0
    assert round(t["mtm_r"], 3) == 0.143

    # T1 reached -> T1_HIT, still open.
    book = pb.mark_paper_book({"LONGSTRONG": 1012.5}, now=_ist(29, 10, 20))
    t = book["open_trades"][0]
    assert t["status"] == "T1_HIT" and t["t1_hit"] is True
    assert t["mtm_pnl"] == 7350.0

    # T2 reached -> closed with realized P&L and R.
    book = pb.mark_paper_book({"LONGSTRONG": 1020.0}, now=_ist(29, 10, 30))
    assert book["open_trades"] == []
    closed = book["closed_trades"][0]
    assert closed["status"] == "T2_HIT"
    assert closed["exit_price"] == 1020.0
    expected_gross, expected_net, expected_costs = pb.net_pnl_after_costs(700, 1002.0, 1020.0, "LONG")
    assert closed["gross_pnl"] == expected_gross == 12600.0
    assert closed["costs_inr"] == expected_costs["total_inr"] > 0
    assert closed["realized_pnl"] == expected_net < expected_gross
    assert closed["cost_breakdown"]["slippage_inr"] > 0
    assert closed["cost_breakdown"]["stt_inr"] > 0
    assert closed["cost_breakdown"]["gst_inr"] > 0
    assert round(closed["realized_r"], 3) == round(expected_net / 4900.0, 3)
    assert book["summary"]["realized_pnl_inr"] == expected_net
    assert book["summary"]["total_costs_inr"] == expected_costs["total_inr"]
    assert book["summary"]["closed_win_rate_pct"] == 100.0
    assert book["summary"]["total_pnl_inr"] == expected_net


def test_short_stop_loss_and_cancel_and_summary(monkeypatch, tmp_path):
    monkeypatch.setattr(pb, "PAPER_BOOK_PATH", tmp_path / "paper.json")
    short = pb.create_paper_trade("SHORTWEAK", "SHORT", playbook=_playbook(), now=_ist(29, 10, 0))
    armed_other = pb.create_paper_trade("LONGSTRONG", "LONG", playbook=_playbook(), now=_ist(29, 10, 1))
    assert short["status"] == "ARMED" and armed_other["status"] == "ARMED"

    # Cancel the long before trigger.
    book = pb.cancel_paper_trade(armed_other["id"], now=_ist(29, 10, 2))
    assert book["summary"]["open_count"] == 1
    assert any(t["status"] == "CANCELLED" for t in book["closed_trades"])

    # Short triggers at 498 then stops at 505.
    book = pb.mark_paper_book({"SHORTWEAK": 497.0}, now=_ist(29, 10, 5))
    t = book["open_trades"][0]
    assert t["status"] == "OPEN" and t["entry_price"] == 498.0
    assert t["qty"] == 600
    assert t["mtm_pnl"] == 600.0

    book = pb.mark_paper_book({"SHORTWEAK": 505.0}, now=_ist(29, 10, 10))
    assert book["open_trades"] == []
    closed = next(t for t in book["closed_trades"] if t["id"] == short["id"])
    assert closed["status"] == "STOPPED"
    expected_gross, expected_net, expected_costs = pb.net_pnl_after_costs(600, 498.0, 505.0, "SHORT")
    assert closed["gross_pnl"] == expected_gross == -4200.0
    assert closed["costs_inr"] == expected_costs["total_inr"] > 0
    assert closed["realized_pnl"] == expected_net < expected_gross
    assert closed["realized_r"] < -1.0
    assert book["summary"]["closed_win_rate_pct"] == 0.0


def test_nontradable_plan_rejected_and_manual_close(monkeypatch, tmp_path):
    monkeypatch.setattr(pb, "PAPER_BOOK_PATH", tmp_path / "paper.json")
    bad = {"longs": [_plan("LONG", tradable=False, lots=0)], "shorts": []}
    try:
        pb.create_paper_trade("LONGSTRONG", "LONG", playbook=bad, now=_ist(29, 10, 0))
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        assert "exceeds per-trade budget" in str(exc)

    trade = pb.create_paper_trade("LONGSTRONG", "LONG", playbook=_playbook(), now=_ist(29, 10, 0))
    pb.mark_paper_book({"LONGSTRONG": 1003.0}, now=_ist(29, 10, 5))
    book = pb.close_paper_trade(trade["id"], price=1005.0, now=_ist(29, 10, 6))
    closed = book["closed_trades"][0]
    assert closed["status"] == "MANUAL_CLOSED"
    _gross, expected_net, expected_costs = pb.net_pnl_after_costs(700, 1002.0, 1005.0, "LONG")
    assert closed["gross_pnl"] == 2100.0
    assert closed["costs_inr"] == expected_costs["total_inr"]
    assert closed["realized_pnl"] == expected_net


def test_square_off_expires_armed_or_closes_open(monkeypatch, tmp_path):
    monkeypatch.setattr(pb, "PAPER_BOOK_PATH", tmp_path / "paper.json")
    armed = pb.create_paper_trade("LONGSTRONG", "LONG", playbook=_playbook(), now=_ist(29, 10, 0))
    # Not triggered by square-off -> EXPIRED.
    book = pb.mark_paper_book({"LONGSTRONG": 1000.0}, now=_ist(29, 15, 20))
    assert book["closed_trades"][0]["id"] == armed["id"]
    assert book["closed_trades"][0]["status"] == "EXPIRED"
    assert book["closed_trades"][0]["exit_reason"] == "NOT_TRIGGERED_BY_SQUARE_OFF"

    # Recreate and trigger; square-off closes an open trade.
    trade = pb.create_paper_trade("LONGSTRONG", "LONG", playbook=_playbook(), now=_ist(29, 10, 0))
    pb.mark_paper_book({"LONGSTRONG": 1003.0}, now=_ist(29, 10, 5))
    book = pb.mark_paper_book({"LONGSTRONG": 1006.0}, now=_ist(29, 15, 20))
    closed = next(t for t in book["closed_trades"] if t["id"] == trade["id"])
    assert closed["status"] == "SQUARE_OFF"
    assert closed["exit_price"] == 1006.0


def test_intraday_confirmation_gate_blocks_until_confirmed(monkeypatch, tmp_path):
    monkeypatch.setattr(pb, "PAPER_BOOK_PATH", tmp_path / "paper.json")
    statuses = iter([
        {
            "status": "BLOCKED", "symbol": "LONGSTRONG", "direction": "LONG",
            "checked_at": "29 Dec 2026, 10:10:00 IST", "session_date": "2026-12-29",
            "price": 1003.0, "entry_trigger": 1002.0, "bar_interval": "5m",
            "bar_time": "2026-12-29 10:05:00", "bar_close": 1003.0,
            "vwap": 1004.0, "or_high": 1004.0, "or_low": 999.0,
            "rel_volume": 1.0, "min_rel_volume": 1.5,
            "checks": {"trigger": True, "vwap": False, "orb": False, "rvol": False},
            "reasons": ["Relative volume 1.00x below threshold 1.50x."], "config": {},
        },
        {
            "status": "CONFIRMED", "symbol": "LONGSTRONG", "direction": "LONG",
            "checked_at": "29 Dec 2026, 10:15:00 IST", "session_date": "2026-12-29",
            "price": 1004.0, "entry_trigger": 1002.0, "bar_interval": "5m",
            "bar_time": "2026-12-29 10:10:00", "bar_close": 1004.0,
            "vwap": 1001.0, "or_high": 1002.0, "or_low": 999.0,
            "rel_volume": 2.0, "min_rel_volume": 1.5,
            "checks": {"trigger": True, "vwap": True, "orb": True, "rvol": True},
            "reasons": [], "config": {},
        },
    ])
    monkeypatch.setattr(pb, "confirm_paper_entry", lambda *a, **k: next(statuses))
    trade = pb.create_paper_trade("LONGSTRONG", "LONG", playbook=_playbook(), now=_ist(29, 10, 0))

    # Trigger crossed but confirmation blocked -> stays ARMED with snapshot + audit note.
    book = pb.mark_paper_book({"LONGSTRONG": 1003.0}, now=_ist(29, 10, 10))
    open_trade = next(t for t in book["open_trades"] if t["id"] == trade["id"])
    assert open_trade["status"] == "ARMED"
    assert open_trade["entry_price"] is None
    assert open_trade["confirmation"]["status"] == "BLOCKED"
    assert open_trade["confirmation"]["checks"]["rvol"] is False
    assert any("Entry blocked by intraday confirmation" in u["note"] for u in open_trade["updates"])

    # Confirmation turns confirmed on a later mark -> opens at trigger and stores snapshot.
    book = pb.mark_paper_book({"LONGSTRONG": 1004.0}, now=_ist(29, 10, 15))
    open_trade = next(t for t in book["open_trades"] if t["id"] == trade["id"])
    assert open_trade["status"] == "OPEN"
    assert open_trade["entry_price"] == 1002.0
    assert open_trade["confirmation"]["status"] == "CONFIRMED"
    assert any("confirmation CONFIRMED" in u["note"] for u in open_trade["updates"])


def test_entry_cutoff_expires_armed_trades_after_1300(monkeypatch, tmp_path):
    monkeypatch.setattr(pb, "PAPER_BOOK_PATH", tmp_path / "paper.json")
    trade = pb.create_paper_trade("LONGSTRONG", "LONG", playbook=_playbook(), now=_ist(29, 10, 0))
    # Trigger crossed after 13:00 -> no fresh entry; expire without fill.
    book = pb.mark_paper_book({"LONGSTRONG": 1003.0}, now=_ist(29, 13, 5))
    assert trade["id"] not in [t["id"] for t in book["open_trades"]]
    closed = next(t for t in book["closed_trades"] if t["id"] == trade["id"])
    assert closed["status"] == "EXPIRED"
    assert closed["exit_reason"] == "NO_ENTRY_AFTER_CUTOFF"
    assert closed["entry_price"] is None
    assert closed["realized_pnl"] == 0.0


def test_daily_guards_open_limit_and_kill_switch(monkeypatch, tmp_path):
    monkeypatch.setattr(pb, "PAPER_BOOK_PATH", tmp_path / "paper.json")
    monkeypatch.setattr(pb, "MAX_OPEN_TRADES", 1)
    pb.create_paper_trade("LONGSTRONG", "LONG", playbook=_playbook(), now=_ist(29, 10, 0))
    book = pb.paper_book_response(now=_ist(29, 10, 1))
    assert book["guards"]["open_trades"] == 1 and book["guards"]["max_open_trades"] == 1
    try:
        pb.create_paper_trade("SHORTWEAK", "SHORT", playbook=_playbook(), now=_ist(29, 10, 2))
        raise AssertionError("expected open-limit ValueError")
    except ValueError as exc:
        assert "Open paper trade limit reached" in str(exc)

    # Kill switch: a stop-out beyond the daily loss limit blocks new trades.
    monkeypatch.setattr(pb, "MAX_OPEN_TRADES", 5)
    monkeypatch.setattr(pb, "MAX_DAILY_LOSS_INR", 100.0)
    pb.mark_paper_book({"LONGSTRONG": 1003.0}, now=_ist(29, 10, 5))
    pb.mark_paper_book({"LONGSTRONG": 995.0}, now=_ist(29, 10, 10))
    guards = pb.paper_guards_status(now=_ist(29, 10, 11))
    assert guards["kill_switch_active"] is True
    assert guards["today_realized_pnl_inr"] < -100.0
    try:
        pb.create_paper_trade("SHORTWEAK", "SHORT", playbook=_playbook(), now=_ist(29, 10, 12))
        raise AssertionError("expected kill-switch ValueError")
    except ValueError as exc:
        assert "kill switch active" in str(exc)


def test_eod_journal_snapshot_persists_day(monkeypatch, tmp_path):
    monkeypatch.setattr(pb, "PAPER_BOOK_PATH", tmp_path / "paper.json")
    monkeypatch.setattr(pb, "PAPER_JOURNAL_PATH", tmp_path / "journal.json")
    trade = pb.create_paper_trade("LONGSTRONG", "LONG", playbook=_playbook(), now=_ist(29, 10, 0))
    snapshot = pb.snapshot_eod_journal(now=_ist(29, 15, 35))
    assert snapshot["date"] == "2026-12-29"
    assert snapshot["trade_count"] == 1
    assert snapshot["open_trades"][0]["id"] == trade["id"]
    assert snapshot["summary"]["open_count"] == 1
    assert snapshot["guards"]["max_trades_per_day"] == 5
    response = pb.paper_journal_response()
    assert response["saved_days"] == 1
    assert response["days"][0]["date"] == "2026-12-29"
    # Re-snapshotting same day replaces that day's snapshot, not duplicates it.
    pb.snapshot_eod_journal(now=_ist(29, 15, 40))
    assert pb.paper_journal_response()["saved_days"] == 1


def test_paper_routes(monkeypatch):
    calls = {}

    def fake_create(symbol, direction, **kw):
        calls["create"] = (symbol, direction, kw)
        return {"id": "PT-1", "symbol": symbol, "direction": direction, "status": "ARMED"}

    monkeypatch.setattr(pb, "create_paper_trade", fake_create)
    monkeypatch.setattr(pb, "paper_book_response", lambda **_: {"trades": [], "open_trades": [], "closed_trades": [], "summary": {}})
    monkeypatch.setattr(pb, "mark_paper_book", lambda quotes=None: {"trades": [], "marked": list((quotes or {}).keys())})
    monkeypatch.setattr(pb, "close_paper_trade", lambda trade_id, price=None: None)
    monkeypatch.setattr(pb, "stock_quote_snapshot", lambda symbols: {
        "quotes": {s: {
            "price": 1015.5, "source": "nse_mcp", "eod_close": 1000.0, "change_pct": 1.55,
            "live": True, "market_open": True,
        } for s in symbols},
        "market_open": True,
        "status": "live",
        "fetched_at": "29 Dec 2026, 15:00:00 IST",
        "warnings": [],
    })
    app = FastAPI()
    app.include_router(router_module.router)
    client = TestClient(app)

    get_res = client.get("/api/futures-playbook/paper")
    assert get_res.status_code == 200
    create_res = client.post("/api/futures-playbook/paper/trades", json={
        "symbol": "LONGSTRONG", "direction": "LONG", "capital": 1000000, "risk_pct": 0.5, "per_side": 3,
    })
    assert create_res.status_code == 200
    assert calls["create"][0] == "LONGSTRONG" and calls["create"][1] == "LONG"
    mark_res = client.post("/api/futures-playbook/paper/mark", json={"quotes": {"LONGSTRONG": 1003.0}})
    assert mark_res.status_code == 200 and mark_res.json()["marked"] == ["LONGSTRONG"]
    assert client.post("/api/futures-playbook/paper/trades/NOPE/close").status_code == 404

    quotes_res = client.get("/api/futures-playbook/quotes?symbols=longstrong,SHORTWEAK,longstrong")
    assert quotes_res.status_code == 200
    body = quotes_res.json()
    assert sorted(body["quotes"]) == ["LONGSTRONG", "SHORTWEAK"]
    assert body["quotes"]["LONGSTRONG"]["source"] == "nse_mcp"
    assert body["quotes"]["LONGSTRONG"]["change_pct"] == 1.55
    assert body["market_open"] is True
    assert body["quotes"]["LONGSTRONG"]["live"] is True
    assert client.get("/api/futures-playbook/quotes?symbols=BAD$SYM").status_code == 400
    assert client.get("/api/futures-playbook/quotes?symbols=").status_code == 400


def test_stock_quote_snapshot_uses_nse_mcp_and_labelled_eod_fallback(monkeypatch):
    import pandas as pd

    calls = {}

    def fake_nse(symbols, **kwargs):
        calls["symbols"] = list(symbols)
        calls["kwargs"] = kwargs
        return {
            "quotes": {
                "LONGSTRONG": {
                    "price": 1015.5, "source": "nse_mcp", "provider_source": "NSE MCP cm-market",
                    "change_pct": 1.55, "live": True, "market_open": True,
                    "quote_date": "2026-12-29", "quote_time": "15:00:00",
                    "timestamp": "29 Dec 2026, 15:00:00 IST", "stale": False,
                },
            },
            "market_open": True,
            "status": "live",
            "fetched_at": "29 Dec 2026, 15:00:00 IST",
            "fetched_at_epoch": 1798546200.0,
            "updated_at": "2026-12-29T09:30:00Z",
            "warnings": ["SHORTWEAK: NSE MCP live quote unavailable."],
        }

    monkeypatch.setattr(pb, "get_nse_stock_quotes", fake_nse)
    monkeypatch.setattr(pb, "load_playbook_frames", lambda: {
        "technical": pd.DataFrame([
            {"symbol": "LONGSTRONG", "close_now": 1000.0},
            {"symbol": "SHORTWEAK", "close_now": 500.0},
        ])
    })
    snapshot = pb.stock_quote_snapshot(["longstrong", "SHORTWEAK", "longstrong"])
    assert calls["symbols"] == ["LONGSTRONG", "SHORTWEAK"]
    quotes = snapshot["quotes"]
    assert quotes["LONGSTRONG"]["price"] == 1015.5
    assert quotes["LONGSTRONG"]["source"] == "nse_mcp"
    assert quotes["LONGSTRONG"]["live"] is True
    assert quotes["LONGSTRONG"]["market_open"] is True
    assert quotes["LONGSTRONG"]["eod_close"] == 1000.0
    assert quotes["LONGSTRONG"]["change_pct"] == 1.55
    assert quotes["LONGSTRONG"]["quote_time"] == "15:00:00"
    # Missing NSE symbol falls back to the labelled EOD close, never Yahoo.
    assert quotes["SHORTWEAK"]["price"] == 500.0
    assert quotes["SHORTWEAK"]["source"] == "eod_close"
    assert quotes["SHORTWEAK"]["live"] is False
    assert quotes["SHORTWEAK"]["market_open"] is True
    assert snapshot["market_open"] is True
    assert snapshot["status"] == "live"
    assert any("EOD close fallback" in w for w in snapshot["warnings"])
    assert any("SHORTWEAK: NSE MCP live quote unavailable." in w for w in snapshot["warnings"])


def test_nse_stock_quotes_service_marks_live_only_for_current_session(monkeypatch):
    from backend.services import nse_stock_quotes as nsq

    nsq.reset_cache()
    today = __import__("datetime").datetime.now(nsq.IST).date().isoformat()
    calls = []

    def fake_fetch(symbols, timeout_s=30.0):
        calls.append(list(symbols))
        return {
            "LONGSTRONG": {
                "ltp": 1015.5, "change_pct": 1.55, "quote_date": today, "quote_time": "15:00:00",
                "timestamp_display": "29 Dec 2026, 15:00:00 IST", "source": "NSE MCP cm-market", "stale": False,
            }
        }, "2026-12-29T09:30:00Z"

    monkeypatch.setattr(nsq, "fetch_nse_mcp_stock_quotes", fake_fetch)
    monkeypatch.setattr(nsq, "is_nse_live_market_hours", lambda now: True)
    snapshot = nsq.get_nse_stock_quotes(["LONGSTRONG"])
    assert calls == [["LONGSTRONG"]]
    assert snapshot["market_open"] is True and snapshot["status"] == "live"
    q = snapshot["quotes"]["LONGSTRONG"]
    assert q["price"] == 1015.5 and q["source"] == "nse_mcp"
    assert q["live"] is True and q["market_open"] is True and q["stale"] is False

    # Cached response within TTL does not re-fetch.
    again = nsq.get_nse_stock_quotes(["LONGSTRONG"])
    assert len(calls) == 1 and again["quotes"]["LONGSTRONG"]["live"] is True

    # Outside market hours the same cached quote is marked closed (red dot).
    monkeypatch.setattr(nsq, "is_nse_live_market_hours", lambda now: False)
    closed = nsq.get_nse_stock_quotes(["LONGSTRONG"])
    assert closed["market_open"] is False and closed["status"] == "closed"
    q2 = closed["quotes"]["LONGSTRONG"]
    assert q2["live"] is False and q2["market_open"] is False and q2["stale"] is True
    nsq.reset_cache()

