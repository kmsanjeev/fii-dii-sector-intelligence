"""Tests for live NSE index marquee quotes (no network calls)."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta
from typing import Any

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routers import market
from backend.services import live_indices
from backend.services.live_indices import (
    KEY_INDICES,
    LiveIndicesService,
    is_nse_live_market_hours,
    normalize_all_indices_payload,
    parse_nse_timestamp,
)
from engines.rsi_cross.nse_mcp import IST, normalize_index_quote_payload


def _ist(day: int, hour: int, minute: int) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=IST)


def _static_items() -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            "ret_30d": round(1.0 + idx * 0.1, 2),
            "ret_365d": round(5.0 + idx * 0.2, 2),
            "momentum_score": round(2.0 + idx * 0.3, 2),
        }
        for idx, name in enumerate(KEY_INDICES)
    ]


def _all_indices_payload(timestamp: str = "29-Dec-2026 11:24") -> dict[str, Any]:
    rows = []
    for idx, name in enumerate(KEY_INDICES):
        prev = 100.0 + idx
        last = prev + 1.25
        rows.append(
            {
                "index": name,
                "indexSymbol": name,
                "last": last,
                "variation": round(last - prev, 2),
                "percentChange": round((last - prev) / prev * 100.0, 2),
                "previousClose": prev,
                "open": prev + 0.5,
                "high": last + 0.5,
                "low": prev - 0.5,
            }
        )
    return {"data": rows, "timestamp": timestamp}


def test_market_hours_gate_boundaries():
    assert is_nse_live_market_hours(_ist(29, 9, 14)) is False
    assert is_nse_live_market_hours(_ist(29, 9, 15)) is True
    assert is_nse_live_market_hours(_ist(29, 15, 30)) is True
    assert is_nse_live_market_hours(_ist(29, 15, 31)) is False
    assert is_nse_live_market_hours(_ist(26, 11, 0)) is False  # Saturday


def test_static_snapshot_outside_market_hours_never_fetches():
    calls: list[str] = []

    def fetcher() -> dict[str, Any]:
        calls.append("primary")
        raise AssertionError("must not fetch outside market hours")

    def mcp_fetcher(_names):
        calls.append("mcp")
        raise AssertionError("must not fetch outside market hours")

    static = _static_items()
    for clock in (_ist(29, 9, 0), _ist(29, 15, 45), _ist(26, 11, 30)):
        service = LiveIndicesService(
            all_indices_fetcher=fetcher,
            mcp_fetcher=mcp_fetcher,
            clock=lambda c=clock: c,
        )
        payload = service.snapshot(static)
        assert payload["mode"] == "static"
        assert payload["market_open"] is False
        assert payload["fallback"] is False
        assert payload["source"] == "index_momentum"
        assert payload["indices"] == static
        assert all("live_price" not in item for item in payload["indices"])
    assert calls == []


def test_live_market_hours_returns_live_index_prices():
    fetcher_calls: list[str] = []

    def fetcher() -> dict[str, Any]:
        fetcher_calls.append("primary")
        return _all_indices_payload()

    service = LiveIndicesService(
        all_indices_fetcher=fetcher,
        mcp_fetcher=lambda _names: (_ for _ in ()).throw(AssertionError("MCP should not run")),
        clock=lambda: _ist(29, 11, 24),
    )
    payload = service.snapshot(_static_items())

    assert payload["mode"] == "live"
    assert payload["market_open"] is True
    assert payload["source"] == "nse_all_indices"
    assert payload["as_of"] == "29-Dec-2026 11:24"
    assert payload["stale"] is False
    assert payload["fallback"] is False
    assert payload["warnings"] == []
    assert payload["refresh_seconds"] == 1
    assert payload["count"] == len(KEY_INDICES)
    assert len(fetcher_calls) == 1
    nifty = payload["indices"][0]
    assert nifty["name"] == "NIFTY 50"
    assert nifty["live_price"] == 101.25
    assert nifty["live_change"] == 1.25
    assert nifty["live_change_pct"] == 1.25
    assert nifty["live_prev_close"] == 100.0
    assert nifty["live_timestamp"] == "29-Dec-2026 11:24"
    assert nifty["live_source"] == "nse_all_indices"
    # Stored 30D fields remain present for fallback/backward compatibility.
    assert nifty["ret_30d"] == 1.0

    # Cached within TTL: no extra upstream call.
    again = service.snapshot(_static_items())
    assert again["mode"] == "live"
    assert len(fetcher_calls) == 1


def test_primary_failure_falls_back_to_nse_mcp_quotes():
    mcp_seen: list[list[str]] = []

    def fetcher() -> dict[str, Any]:
        raise RuntimeError("allIndices blocked")

    def mcp_fetcher(names):
        mcp_seen.append(list(names))
        return {
            "NIFTY 50": {
                "name": "NIFTY 50", "price": 25290.0, "change": -100.5,
                "change_pct": -0.4, "prev_close": 25390.5,
                "timestamp": "29-Dec-2026 11:25", "source": "nse_mcp",
            },
            "NIFTY BANK": {
                "name": "NIFTY BANK", "price": 63050.0, "change": -320.0,
                "change_pct": -0.5, "prev_close": 63370.0,
                "timestamp": "29-Dec-2026 11:25", "source": "nse_mcp",
            },
        }

    service = LiveIndicesService(
        all_indices_fetcher=fetcher,
        mcp_fetcher=mcp_fetcher,
        clock=lambda: _ist(29, 11, 25),
    )
    payload = service.snapshot(_static_items())

    assert mcp_seen == [list(KEY_INDICES)]
    assert payload["mode"] == "live"
    assert payload["source"] == "nse_mcp"
    assert payload["as_of"] == "29-Dec-2026 11:25"
    assert any("using NSE MCP index quotes" in w for w in payload["warnings"])
    assert any("allIndices blocked" in w for w in payload["warnings"])
    by_name = {item["name"]: item for item in payload["indices"]}
    assert by_name["NIFTY 50"]["live_price"] == 25290.0
    assert by_name["NIFTY 50"]["live_source"] == "nse_mcp"
    # Unsupported legacy index falls back to its 30D row without live fields.
    assert "live_price" not in by_name["NIFTY SMALLCAP 100"]


def test_outage_serves_stale_live_then_static_snapshot():
    state = {"now": _ist(29, 11, 0), "fail": False}

    def fetcher() -> dict[str, Any]:
        if state["fail"]:
            raise RuntimeError("upstream down")
        return _all_indices_payload("29-Dec-2026 11:00")

    def mcp_fetcher(_names):
        raise RuntimeError("mcp down")

    service = LiveIndicesService(
        all_indices_fetcher=fetcher,
        mcp_fetcher=mcp_fetcher,
        clock=lambda: state["now"],
        cache_ttl=15,
        failure_retry_seconds=0,
        stale_max_age=60,
    )
    first = service.snapshot(_static_items())
    assert first["mode"] == "live" and first["stale"] is False

    state["fail"] = True
    state["now"] = state["now"] + timedelta(seconds=20)
    stale = service.snapshot(_static_items())
    assert stale["mode"] == "live"
    assert stale["stale"] is True
    assert stale["indices"][0]["live_price"] == 101.25
    assert any("last fetched live index quotes" in w for w in stale["warnings"])

    state["now"] = state["now"] + timedelta(seconds=120)
    expired = service.snapshot(_static_items())
    assert expired["mode"] == "static"
    assert expired["market_open"] is True
    assert expired["fallback"] is True
    assert expired["indices"] == _static_items()
    assert any("upstream down" in w for w in expired["warnings"])


def test_slow_cold_fetch_returns_static_immediately_then_goes_live():
    gate = threading.Event()
    started = threading.Event()

    def fetcher() -> dict[str, Any]:
        started.set()
        if not gate.wait(timeout=2.0):
            raise RuntimeError("cold fetch gated")
        return _all_indices_payload("29-Dec-2026 11:24")

    service = LiveIndicesService(
        all_indices_fetcher=fetcher,
        mcp_fetcher=lambda _names: (_ for _ in ()).throw(AssertionError("MCP should not run")),
        clock=lambda: _ist(29, 11, 24),
        refresh_wait_seconds=0.05,
    )
    t0 = time.monotonic()
    cold = service.snapshot(_static_items())
    elapsed = time.monotonic() - t0
    assert elapsed < 2.0
    assert cold["mode"] == "static"
    assert cold["market_open"] is True
    assert cold["fallback"] is True
    assert any("being fetched" in w for w in cold["warnings"])
    assert started.wait(1.0)

    gate.set()
    deadline = time.monotonic() + 2.0
    payload = cold
    while time.monotonic() < deadline:
        payload = service.snapshot(_static_items())
        if payload["mode"] == "live":
            break
        time.sleep(0.02)
    assert payload["mode"] == "live"
    assert payload["indices"][0]["live_price"] == 101.25


def test_holiday_timestamp_mismatch_falls_back_and_negative_caches():
    calls: list[int] = []
    state = {"now": _ist(29, 11, 0)}

    def fetcher() -> dict[str, Any]:
        calls.append(1)
        return _all_indices_payload("28-Dec-2026 15:30")

    service = LiveIndicesService(
        all_indices_fetcher=fetcher,
        mcp_fetcher=lambda _names: (_ for _ in ()).throw(AssertionError("MCP should not run")),
        clock=lambda: state["now"],
    )
    payload = service.snapshot(_static_items())
    assert payload["mode"] == "static"
    assert payload["market_open"] is False
    assert payload["fallback"] is True
    assert payload["indices"] == _static_items()
    assert any("not today's IST session" in w for w in payload["warnings"])
    assert len(calls) == 1

    state["now"] = state["now"] + timedelta(seconds=20)
    again = service.snapshot(_static_items())
    assert again["mode"] == "static"
    assert len(calls) == 1


def test_normalizers_parse_all_indices_and_mcp_payloads():
    quotes, as_of, session_dt = normalize_all_indices_payload(_all_indices_payload("29-Dec-2026 11:24"), ("NIFTY 50",))
    assert as_of == "29-Dec-2026 11:24"
    assert session_dt is not None and session_dt.date().isoformat() == "2026-12-29"
    assert quotes["NIFTY 50"] == {
        "name": "NIFTY 50",
        "price": 101.25,
        "change": 1.25,
        "change_pct": 1.25,
        "prev_close": 100.0,
        "open": 100.5,
        "high": 101.75,
        "low": 99.5,
        "timestamp": "29-Dec-2026 11:24",
        "source": "nse_all_indices",
    }

    parsed = parse_nse_timestamp("29-Dec-2026 11:24")
    assert parsed is not None and parsed.tzinfo is not None and parsed.hour == 11

    mcp = normalize_index_quote_payload(
        {
            "nseTimestamp": "29-Dec-2026 11:22:34",
            "index": {
                "indexName": "NIFTY 50",
                "last": 25292.5,
                "previousClose": 25390.65,
                "change": -98.15,
                "percChange": -0.39,
                "open": 25401.3,
                "high": 25428.95,
                "low": 25290.4,
                "timeVal": "29-Dec-2026 11:22",
            },
        },
        "NIFTY 50",
    )
    assert mcp is not None
    assert mcp["price"] == 25292.5 and mcp["change_pct"] == -0.39
    assert mcp["timestamp"] == "29-Dec-2026 11:22" and mcp["source"] == "nse_mcp"
    assert normalize_index_quote_payload({"error": "Index not found"}, "NOPE") is None


def test_nse_all_indices_fetch_uses_cache_busting_params_headers(monkeypatch):
    calls: list[dict[str, Any]] = []

    class _Response:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return _all_indices_payload()

    class _Session:
        headers: dict[str, str] = {}
        cookies = type("_Cookies", (), {"clear": lambda self: None})()

        def get(self, url, **kwargs):
            calls.append({"url": url, **kwargs})
            return _Response()

    monkeypatch.setattr(live_indices, "_NSE_SESSION", _Session())
    payload = live_indices.fetch_nse_all_indices_payload()
    assert payload["data"]
    assert calls and calls[0]["url"] == live_indices.NSE_ALL_INDICES_URL
    assert str(calls[0]["params"]["_"]).isdigit()
    assert calls[0]["headers"]["Cache-Control"] == "no-cache"
    assert calls[0]["headers"]["Pragma"] == "no-cache"


def test_market_indices_route_wires_live_service(monkeypatch):
    df = pd.DataFrame(
        [
            {
                "INDEX_NAME": "NIFTY 50",
                "RETURN_30D": 1.0,
                "RETURN_365D": 5.0,
                "MOMENTUM_SCORE": 2.0,
            }
        ]
    )
    monkeypatch.setattr(market.data_loader, "get", lambda name: df if name == "index_momentum" else None)
    service = LiveIndicesService(
        all_indices_fetcher=lambda: _all_indices_payload("29-Dec-2026 11:24"),
        mcp_fetcher=lambda _names: (_ for _ in ()).throw(AssertionError("MCP should not run")),
        clock=lambda: _ist(29, 11, 24),
    )
    monkeypatch.setattr(market, "get_live_indices_service", lambda: service)

    app = FastAPI()
    app.include_router(market.router)
    client = TestClient(app)
    response = client.get("/api/market/indices")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["mode"] == "live" and body["market_open"] is True
    nifty = next(item for item in body["indices"] if item["name"] == "NIFTY 50")
    assert nifty["live_price"] == 101.25 and nifty["ret_30d"] == 1.0
