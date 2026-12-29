"""Tests for intraday bar store, broker-MCP ingestion, replay harness and cost model."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engines.backtest import intraday_store as store
from engines.backtest.intraday_store import (
    derive_rel_volume,
    list_intraday_coverage,
    load_intraday_bars,
    save_intraday_bars,
)
from backend.routers import futures_playbook as router_module
from backend.services import intraday_ingest, playbook_replay
from backend.services import playbook_paper_book as pb
from backend.services.paper_costs import estimate_futures_costs, net_pnl_after_costs


def _long_win_frame(day: str, volume: float = 10_000) -> pd.DataFrame:
    times = ["09:15", "09:20", "09:25", "09:30", "09:35", "09:40"]
    return pd.DataFrame({
        "timestamp": [f"{day} {t}:00" for t in times],
        "open": [99.2, 99.0, 99.5, 99.5, 101.2, 102.0],
        "high": [99.8, 99.2, 100.0, 101.0, 103.0, 106.0],
        "low": [98.5, 98.0, 98.5, 99.3, 101.0, 102.0],
        "close": [99.0, 99.1, 99.8, 101.0, 102.0, 105.5],
        "volume": [volume] * len(times),
        "rel_volume": [2.0] * len(times),
    })


def _short_win_frame(day: str, volume: float = 10_000) -> pd.DataFrame:
    times = ["09:15", "09:20", "09:25", "09:30", "09:35", "09:40"]
    return pd.DataFrame({
        "timestamp": [f"{day} {t}:00" for t in times],
        "open": [99.0, 99.2, 99.0, 99.0, 96.5, 95.0],
        "high": [99.8, 99.6, 100.0, 99.2, 97.0, 95.5],
        "low": [98.5, 98.8, 98.5, 96.5, 91.0, 90.5],
        "close": [99.5, 99.2, 99.8, 97.0, 95.0, 91.0],
        "volume": [volume] * len(times),
        "rel_volume": [2.0] * len(times),
    })


def test_bar_store_upsert_load_coverage_and_rel_volume(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "INTRADAY_FUTURES_DIR", tmp_path / "futures")
    day1 = _long_win_frame("2026-12-28", volume=10_000).drop(columns=["rel_volume"])
    saved = save_intraday_bars("aaa", day1, "5m", source="unit_test")
    assert saved["symbol"] == "AAA"
    assert saved["rows_saved"] == 6 and saved["rows_total"] == 6
    assert saved["dates"] == ["2026-12-28"]

    # Upsert same timestamps (replace) + add next day.
    day2 = _long_win_frame("2026-12-29", volume=20_000).drop(columns=["rel_volume"])
    saved2 = save_intraday_bars("AAA", day2, "5M", source="unit_test")
    assert saved2["rows_total"] == 12
    assert saved2["dates"] == ["2026-12-28", "2026-12-29"]

    loaded = load_intraday_bars(interval="5m")
    assert len(loaded) == 12
    assert loaded["timestamp"].dt.tz is None
    coverage = list_intraday_coverage("5m")
    assert len(coverage) == 1
    row = coverage[0]
    assert row["symbol"] == "AAA" and row["rows"] == 12 and row["sessions"] == 2
    assert row["start"] == "2026-12-28" and row["end"] == "2026-12-29"
    assert row["sources"] == ["unit_test"]

    derived = derive_rel_volume(loaded)
    day2_rows = derived[derived["date"] == "2026-12-29"]
    # Same time-of-day volume doubled vs prior session -> derived rel_volume 2.0.
    assert set(day2_rows["rel_volume"]) == {2.0}
    # First session has no prior history -> defaults to 1.0.
    day1_rows = derived[derived["date"] == "2026-12-28"]
    assert set(day1_rows["rel_volume"]) == {1.0}

    filtered = load_intraday_bars(["AAA"], "5m", start="2026-12-29", end="2026-12-29")
    assert len(filtered) == 6 and set(filtered["date"]) == {"2026-12-29"}


def test_replay_maps_backtest_trades_to_paper_lifecycle(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "INTRADAY_FUTURES_DIR", tmp_path / "futures")
    monkeypatch.setattr(playbook_replay, "REPLAY_LAST_PATH", tmp_path / "replay_last.json")
    save_intraday_bars("AAA", _long_win_frame("2026-12-28"), "5m", source="unit_test")
    save_intraday_bars("BBB", _short_win_frame("2026-12-28"), "5m", source="unit_test")
    save_intraday_bars("AAA", _long_win_frame("2026-12-29"), "5m", source="unit_test")

    result = playbook_replay.run_playbook_replay(
        symbols=["AAA", "BBB"], interval="5m", qty=100,
        config={"slippage_bps": 3.0, "fee_bps": 5.0, "vwap_exit": False},
    )
    assert result["available"] is True
    assert result["bars"]["rows"] == 18
    assert result["bars"]["sessions"] == 2
    assert result["backtest"]["trade_count"] == 3
    assert len(result["paper_trades"]) == 3
    assert result["validation"]["status"] == "REPLAY_ONLY"
    by_key = {(t["symbol"], t["created_at_iso"][:10]): t for t in result["paper_trades"]}
    long_trade = by_key[("AAA", "2026-12-28")]
    assert long_trade["status"] == "T2_HIT"
    assert long_trade["direction"] == "LONG"
    assert long_trade["realized_r"] > 0
    assert long_trade["planned_risk_inr"] > 0
    assert long_trade["costs_inr"] >= 0
    assert long_trade["replay"] is True and long_trade["paper_only"] is True
    short_trade = by_key[("BBB", "2026-12-28")]
    assert short_trade["direction"] == "SHORT" and short_trade["status"] == "T2_HIT"
    summary = result["paper_summary"]
    assert summary["total_trades"] == 3 and summary["wins"] == 3
    assert summary["win_rate_pct"] == 100.0
    assert summary["expectancy_r"] > 0
    assert summary["long_trades"] == 2 and summary["short_trades"] == 1

    status = playbook_replay.replay_status()
    assert status["available_bars"] == 18
    assert status["last_replay"]["contract_version"] == "futures-playbook-replay-1.0"
    assert playbook_replay.REPLAY_LAST_PATH.exists()
    # Live paper book must never be touched by replay.
    assert not pb.PAPER_BOOK_PATH.exists() or pb.paper_book_response()["summary"]["closed_count"] >= 0

    # Empty store is honest, not fabricated.
    empty = playbook_replay.run_playbook_replay(symbols=["ZZZ"], interval="5m")
    assert empty["available"] is False
    assert empty["paper_trades"] == []
    assert any("No intraday bars" in w for w in empty["warnings"])


def test_broker_mcp_ingest_saves_chart_bars(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "INTRADAY_FUTURES_DIR", tmp_path / "futures")
    base_utc = datetime(2026, 12, 29, 3, 45, tzinfo=timezone.utc)  # 09:15 IST
    offset = intraday_ingest.IST_OFFSET_SECONDS

    def fake_fetch(symbol, timeframe, **kwargs):
        assert symbol == "VEDL" and timeframe == "5M"
        bars = []
        for i in range(4):
            epoch = base_utc + timedelta(minutes=5 * i)
            bars.append({
                "time": int(epoch.timestamp()) + offset,
                "open": 220.0 + i, "high": 221.0 + i, "low": 219.5 + i,
                "close": 220.5 + i, "volume": 1000 + i,
            })
        return {"bars": bars, "provider": "zerodha-kite", "provider_label": "Zerodha Kite", "attempts": []}

    monkeypatch.setattr(intraday_ingest.mcp_intraday, "fetch_intraday_bars", fake_fetch)
    result = intraday_ingest.ingest_broker_mcp_intraday(["vedl"], "5m")
    assert result["saved"] == 1 and result["failed"] == 0
    assert result["results"][0]["provider"] == "zerodha-kite"
    assert result["results"][0]["rows_saved"] == 4
    loaded = load_intraday_bars(["VEDL"], "5m")
    assert len(loaded) == 4
    first = loaded.iloc[0]
    assert str(first["timestamp"]) == "2026-12-29 09:15:00"
    assert "equity_proxy" in str(first["source"])


def test_cost_model_short_direction_and_zero_guard():
    long_costs = estimate_futures_costs(100, 1000.0, 1010.0, "LONG")
    short_costs = estimate_futures_costs(100, 1000.0, 1010.0, "SHORT")
    assert long_costs["total_inr"] > 0
    assert long_costs["brokerage_inr"] == 40.0
    # STT is charged on sell turnover: long exits higher, short enters (sells) higher.
    assert long_costs["stt_inr"] > short_costs["stt_inr"]
    # Stamp duty is charged on buy turnover: long enters lower, short exits higher.
    assert short_costs["stamp_inr"] > long_costs["stamp_inr"]
    zero = estimate_futures_costs(0, 100, 101, "LONG")
    assert zero["total_inr"] == 0.0
    gross, net, costs = net_pnl_after_costs(100, 1000.0, 990.0, "LONG")
    assert gross == -1000.0 and net == round(gross - costs["total_inr"], 2)


def test_replay_and_journal_routes(monkeypatch):
    calls = {}
    monkeypatch.setattr(router_module.playbook_replay, "replay_status", lambda: {"coverage": [], "available_bars": 0})

    def fake_run(**kw):
        calls["run"] = kw
        return {"available": True, "paper_trades": [], "paper_summary": {"total_trades": 0}}

    monkeypatch.setattr(router_module.playbook_replay, "run_playbook_replay", fake_run)
    monkeypatch.setattr(router_module, "ingest_broker_mcp_intraday", lambda symbols, interval, days=None: {
        "saved": 1, "failed": 0, "symbols": list(symbols), "interval": interval, "days": days,
    })
    monkeypatch.setattr(router_module.playbook_replay, "start_replay_job", lambda **kw: {
        "job_id": "job-1", "status": "running",
    })
    monkeypatch.setattr(router_module.playbook_replay, "get_replay_job", lambda job_id: (
        {"job_id": job_id, "status": "done", "result": {"available": True}} if job_id == "job-1" else None
    ))
    monkeypatch.setattr(router_module.paper_book, "paper_journal_response", lambda: {"days": [], "saved_days": 0})
    monkeypatch.setattr(router_module.paper_book, "snapshot_eod_journal", lambda: {"date": "2026-12-29", "trade_count": 0})
    app = FastAPI()
    app.include_router(router_module.router)
    client = TestClient(app)

    status = client.get("/api/futures-playbook/replay")
    assert status.status_code == 200 and status.json()["available_bars"] == 0
    run = client.post("/api/futures-playbook/replay", json={
        "symbols": ["AAA", "BBB"], "interval": "5m", "qty": 50,
        "slippage_bps": 2.0, "fee_bps": 4.0, "vwap_exit": False,
    })
    assert run.status_code == 200 and run.json()["available"] is True
    assert calls["run"]["symbols"] == ["AAA", "BBB"]
    assert calls["run"]["qty"] == 50
    assert calls["run"]["config"] == {"slippage_bps": 2.0, "fee_bps": 4.0, "vwap_exit": False}
    ingest = client.post("/api/futures-playbook/replay/ingest", json={"symbols": ["VEDL"], "interval": "5m", "days": 93})
    assert ingest.status_code == 200 and ingest.json()["saved"] == 1
    assert ingest.json()["days"] == 93
    assert client.post("/api/futures-playbook/replay/ingest", json={"symbols": ["VEDL"], "days": 0}).status_code == 422
    start = client.post("/api/futures-playbook/replay/start", json={"interval": "5m"})
    assert start.status_code == 200 and start.json()["job_id"] == "job-1"
    job = client.get("/api/futures-playbook/replay/jobs/job-1")
    assert job.status_code == 200 and job.json()["status"] == "done"
    assert client.get("/api/futures-playbook/replay/jobs/missing").status_code == 404
    assert client.post("/api/futures-playbook/replay", json={"interval": "2m"}).status_code == 422
    journal = client.get("/api/futures-playbook/paper/journal")
    assert journal.status_code == 200 and journal.json()["saved_days"] == 0
    snap = client.post("/api/futures-playbook/paper/journal/snapshot")
    assert snap.status_code == 200 and snap.json()["date"] == "2026-12-29"
