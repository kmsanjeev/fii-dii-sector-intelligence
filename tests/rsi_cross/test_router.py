"""FastAPI router tests for /api/rsi-cross/* with an injected service."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.auth.middleware import AuthMiddleware
from backend.routers import rsi_cross as rsi_cross_router
from engines.rsi_cross.service import RsiCrossService
from tests.rsi_cross.conftest import FakeNse, make_quote


def _client(service: RsiCrossService) -> TestClient:
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(rsi_cross_router.router)
    app.dependency_overrides[rsi_cross_router.get_service] = lambda: service
    return TestClient(app)


def test_status_dashboard_screener_and_export(service):
    client = _client(service)
    status = client.get("/api/rsi-cross/status")
    assert status.status_code == 200
    assert status.json()["loaded"] is True and status.json()["instruments"] == 4

    dash = client.get("/api/rsi-cross/dashboard", params={"view": "daily_up"})
    assert dash.status_code == 200
    payload = dash.json()
    assert payload["daily"]["cross_up"] == 1
    assert [r["symbol"] for r in payload["signal_rows"]] == ["AAA"]

    screener = client.get("/api/rsi-cross/screener", params={"source": "futures", "timeframe": "1D", "signal": "cross_up"})
    assert screener.status_code == 200
    data = screener.json()
    assert [r["symbol"] for r in data["rows"]] == ["AAA"]
    assert data["total"] == 1 and data["source"] == "futures"
    assert data["filters"]["signal"] == "cross_up"

    paged = client.get(
        "/api/rsi-cross/screener",
        params={"source": "futures", "timeframe": "1D", "sort": "symbol", "dir": "asc", "page": 1, "per_page": 2},
    ).json()
    assert paged["total"] == 4 and paged["pages"] == 2 and len(paged["rows"]) == 2

    export = client.get("/api/rsi-cross/export.csv", params={"source": "futures", "timeframe": "1D"})
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("text/csv")
    assert "attachment; filename=\"screener_1d_" in export.headers["content-disposition"]
    assert "Symbol,Universe,Timeframe,Date,Close" in export.text
    assert "AAA" in export.text and "Sector,Theme" in export.text.splitlines()[0]


def test_cash_endpoints_default_screener_and_fallback(built_dataset, service):
    client = _client(service)
    # /screener defaults to futures in the API; cash is explicit.
    default = client.get("/api/rsi-cross/screener").json()
    assert default["source"] == "futures" and default["total"] == 4

    cash = client.get("/api/rsi-cross/screener", params={"source": "cash", "q": "AAA"})
    assert cash.status_code == 200
    cash_data = cash.json()
    assert cash_data["source"] == "cash" and [r["symbol"] for r in cash_data["rows"]] == ["AAA"]
    assert cash_data["cash_meta"]["live_symbols"] == 4
    assert cash_data["nifty"]["regime"] == "Above SMA200"

    rows = client.get("/api/rsi-cross/cash/rows")
    assert rows.status_code == 200 and rows.headers["cache-control"] == "no-store"
    rows_data = rows.json()
    assert rows_data["ok"] is True and rows_data["refresh_seconds"] == 20
    assert rows_data["live_symbols"] == 4 and rows_data["history_symbols"] == 4
    aaa = rows_data["rows"]["AAA"]
    assert aaa["close"] == "123.45" and aaa["signal"] in ("Crossed up", "Crossed down", "Above MA", "Below MA")
    assert aaa["pos_52w"].endswith("%") and "52W range:" in aaa["range_52w_title"]

    pulse = client.get("/api/rsi-cross/cash/pulse")
    assert pulse.status_code == 200 and pulse.headers["cache-control"] == "no-store"
    pulse_data = pulse.json()
    assert pulse_data["ok"] is True and pulse_data["cash_cross_up"] >= 1
    assert pulse_data["live_symbols"] == 4 and pulse_data["quote_time_ist"] == "14:05:00 IST"

    cash_export = client.get("/api/rsi-cross/export.csv", params={"source": "cash", "q": "AAA"})
    assert cash_export.status_code == 200 and "123.45" in cash_export.text

    # Quote outage falls back to EOD cash rows with a warning (200), not an error.
    outage_service = RsiCrossService(built_dataset["db_path"], nse_mcp=FakeNse(fail_quotes=True))
    outage_client = _client(outage_service)
    rows_outage = outage_client.get("/api/rsi-cross/cash/rows")
    assert rows_outage.status_code == 200 and rows_outage.json()["live_symbols"] == 0
    assert any("last EOD bar" in w for w in rows_outage.json()["warnings"])


def test_live_quotes_live_symbol_and_errors(built_dataset, fake_nse):
    service = RsiCrossService(built_dataset["db_path"], nse_mcp=fake_nse)
    client = _client(service)

    quotes = client.get("/api/rsi-cross/live-quotes")
    assert quotes.status_code == 200 and quotes.headers["cache-control"] == "no-store"
    data = quotes.json()
    assert data["ok"] is True and "AAA" in data["quotes"]
    assert data["quotes"]["AAA"]["ltp"] == "123.45"

    live = client.get("/api/rsi-cross/live/AAA", params={"timeframe": "1W"})
    assert live.status_code == 200 and live.headers["cache-control"] == "no-store"
    live_data = live.json()
    assert live_data["ok"] is True and live_data["symbol"] == "AAA" and live_data["timeframe"] == "1W"
    assert live_data["chart_key"] == "abcdef123456"

    missing = client.get("/api/rsi-cross/live/NOPE")
    assert missing.status_code == 404
    assert missing.json()["ok"] is False and "not found" in missing.json()["error"].lower()

    failing_nse = FakeNse(fail_quotes=True, fail_snapshot=True)
    failing = _client(RsiCrossService(built_dataset["db_path"], nse_mcp=failing_nse))
    live_fail = failing.get("/api/rsi-cross/live/AAA")
    assert live_fail.status_code == 503 and live_fail.json()["ok"] is False
    assert "NSE MCP test outage" in live_fail.json()["error"]
    quotes_fail = failing.get("/api/rsi-cross/live-quotes")
    assert quotes_fail.status_code == 503 and quotes_fail.json()["ok"] is False
    assert "outage" in quotes_fail.json()["error"].lower()


def test_symbol_detail_and_lookup_endpoints(service):
    client = _client(service)
    detail = client.get("/api/rsi-cross/symbols/AAA", params={"timeframe": "1D"})
    assert detail.status_code == 200
    data = detail.json()
    assert data["ok"] is True and data["row"]["symbol"] == "AAA"
    assert data["recent_bars"] and data["recent_crosses"]
    assert data["chart_svg"].startswith("<svg")
    assert data["chart_payload"]["bars"][-1]["d"] == data["row"]["date"]
    assert data["record"]["sector"] == "ALPHA"
    weekly = client.get("/api/rsi-cross/symbols/AAA", params={"timeframe": "1W"}).json()
    assert weekly["timeframe"] == "1W" and weekly["row"]["timeframe"] == "1W"
    assert client.get("/api/rsi-cross/symbols/NOPE").status_code == 404

    lookup = client.get("/api/rsi-cross/lookup", params={"symbol": "m&m"})
    assert lookup.status_code == 200
    assert lookup.json()["found"] is True and lookup.json()["slug"] == "M_M"
    assert client.get("/api/rsi-cross/lookup", params={"symbol": "DOESNOTEXIST"}).json()["found"] is False


def test_router_requires_auth_when_enabled(built_dataset, fake_nse, monkeypatch):
    from backend.auth import middleware as auth_middleware

    monkeypatch.setattr(auth_middleware, "is_auth_enabled", lambda: True)
    monkeypatch.setattr(auth_middleware, "_resolve_user", lambda request: None)
    monkeypatch.setattr(auth_middleware, "_is_loopback_request", lambda request: True)
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(rsi_cross_router.router)
    client = TestClient(app)
    response = client.get("/api/rsi-cross/status")
    assert response.status_code == 401
    assert "authentication required" in response.json()["detail"].lower()
