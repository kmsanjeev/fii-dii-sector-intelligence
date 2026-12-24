"""Tests for /api/charts/ohlcv?mode=rsi_futures used by the shared chart."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routers import charts
from engines.common import config as cfg


def _client():
    app = FastAPI()
    app.include_router(charts.router)
    return TestClient(app)


def test_charts_rsi_futures_mode_daily_weekly_monthly_quarterly(built_dataset, monkeypatch):
    monkeypatch.setattr(cfg, "RSI_CROSS_DB", built_dataset["db_path"])
    client = _client()

    daily = client.get("/api/charts/ohlcv", params={"symbol": "AAA", "timeframe": "1D", "mode": "rsi_futures"})
    assert daily.status_code == 200
    data = daily.json()
    assert data["mode"] == "rsi_futures" and data["symbol"] == "AAA" and data["timeframe"] == "1D"
    assert data["count"] == 230 and len(data["bars"]) == 230
    assert data["supported_timeframes"] == ["1D", "1W", "1M", "3M"]
    assert data["indicator"] == {"rsi": 14, "ma": 14}
    last = data["bars"][-1]
    assert {"time", "open", "high", "low", "close", "volume", "rsi", "rsi_ma", "cross_up", "cross_dn"} <= set(last)
    assert last["time"] == built_dataset["latest_date"]
    assert last["rsi"] is not None and last["rsi_ma"] is not None
    assert last["cross_up"] is True and last["cross_dn"] is False
    assert isinstance(last["volume"], (int, float))

    weekly = client.get("/api/charts/ohlcv", params={"symbol": "AAA", "timeframe": "1W", "mode": "rsi_futures"}).json()
    assert weekly["timeframe"] == "1W" and 30 <= weekly["count"] < 230
    assert weekly["bars"][-1]["rsi"] is not None and weekly["bars"][-1]["rsi_ma"] is not None
    monthly = client.get("/api/charts/ohlcv", params={"symbol": "AAA", "timeframe": "1M", "mode": "rsi_futures"}).json()
    assert monthly["timeframe"] == "1M" and monthly["count"] < weekly["count"]
    quarterly = client.get("/api/charts/ohlcv", params={"symbol": "AAA", "timeframe": "3M", "mode": "rsi_futures"}).json()
    assert quarterly["timeframe"] == "3M" and 1 <= quarterly["count"] < monthly["count"]

    # Slug lookup resolves M_M -> M&M.
    slug = client.get("/api/charts/ohlcv", params={"symbol": "M_M", "timeframe": "1D", "mode": "rsi_futures"})
    assert slug.status_code == 200 and slug.json()["symbol"] == "M&M" and slug.json()["count"] == 230

    # Date filters apply to RSI mode too.
    filtered = client.get(
        "/api/charts/ohlcv",
        params={"symbol": "AAA", "timeframe": "1D", "mode": "rsi_futures", "from_date": "2024-11-01", "to_date": "2024-11-15"},
    ).json()
    assert 1 <= filtered["count"] <= 15 and filtered["bars"][0]["time"] >= "2024-11-01"
    assert all(b["time"] <= "2024-11-15" for b in filtered["bars"])


def test_charts_rsi_futures_mode_errors(built_dataset, monkeypatch, tmp_path):
    monkeypatch.setattr(cfg, "RSI_CROSS_DB", built_dataset["db_path"])
    client = _client()

    intraday = client.get("/api/charts/ohlcv", params={"symbol": "AAA", "timeframe": "5M", "mode": "rsi_futures"})
    assert intraday.status_code == 400 and "Intraday futures candles are not available" in intraday.json()["detail"]
    bad_mode = client.get("/api/charts/ohlcv", params={"symbol": "AAA", "timeframe": "1D", "mode": "bogus"})
    assert bad_mode.status_code == 400
    unknown = client.get("/api/charts/ohlcv", params={"symbol": "NOPE", "timeframe": "1D", "mode": "rsi_futures"})
    assert unknown.status_code == 404

    monkeypatch.setattr(cfg, "RSI_CROSS_DB", tmp_path / "missing.duckdb")
    missing = client.get("/api/charts/ohlcv", params={"symbol": "AAA", "timeframe": "1D", "mode": "rsi_futures"})
    assert missing.status_code == 503 and "not built" in missing.json()["detail"]
