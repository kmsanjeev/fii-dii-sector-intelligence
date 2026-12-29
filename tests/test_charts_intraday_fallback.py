"""Chart intraday resolver: broker MCP primary, yfinance fallback."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from backend.routers import charts
from engines.broker import mcp_intraday


def _bars(n: int = 2) -> list[dict]:
    return [
        {"time": 1766544000 + i * 60, "open": 100.0 + i, "high": 101.0 + i,
         "low": 99.0 + i, "close": 100.5 + i, "volume": 1000 + i}
        for i in range(n)
    ]


def test_resolve_intraday_prefers_broker_mcp_and_skips_yfinance(monkeypatch):
    calls = []
    monkeypatch.setattr(
        mcp_intraday, "fetch_intraday_bars",
        lambda symbol, tf: {"bars": _bars(), "provider": "zerodha-kite", "provider_label": "Zerodha Kite MCP"},
    )
    monkeypatch.setattr(
        charts, "_fetch_intraday_yfinance",
        lambda symbol, tf: calls.append((symbol, tf)) or _bars(1),
    )
    bars, meta = charts._resolve_intraday_bars("reliance", "1m")
    assert len(bars) == 2
    assert meta == {"source": "broker_mcp", "provider": "zerodha-kite", "provider_label": "Zerodha Kite MCP"}
    assert calls == []


def test_resolve_intraday_falls_back_to_yfinance_when_no_broker_connected(monkeypatch):
    def no_broker(symbol, tf):
        raise mcp_intraday.IntradayUnavailable("NO_BROKER_CONNECTED", "none")

    calls = []
    monkeypatch.setattr(mcp_intraday, "fetch_intraday_bars", no_broker)
    monkeypatch.setattr(
        charts, "_fetch_intraday_yfinance",
        lambda symbol, tf: calls.append((symbol, tf)) or _bars(3),
    )
    bars, meta = charts._resolve_intraday_bars("RELIANCE", "5M")
    assert len(bars) == 3
    assert meta == {"source": "yfinance", "fallback_reason": "NO_BROKER_CONNECTED"}
    assert calls == [("RELIANCE", "5M")]


def test_resolve_intraday_falls_back_to_yfinance_when_broker_mcp_fails(monkeypatch):
    def broker_fail(symbol, tf):
        raise mcp_intraday.IntradayUnavailable("BROKER_MCP_UNAVAILABLE", "all failed")

    calls = []
    monkeypatch.setattr(mcp_intraday, "fetch_intraday_bars", broker_fail)
    monkeypatch.setattr(
        charts, "_fetch_intraday_yfinance",
        lambda symbol, tf: calls.append((symbol, tf)) or _bars(1),
    )
    bars, meta = charts._resolve_intraday_bars("TCS", "15M")
    assert len(bars) == 1
    assert meta == {"source": "yfinance", "fallback_reason": "BROKER_MCP_UNAVAILABLE"}
    assert calls == [("TCS", "15M")]


def test_resolve_intraday_falls_back_on_unexpected_broker_exception(monkeypatch):
    def broker_boom(symbol, tf):
        raise RuntimeError("mcp client crashed")

    monkeypatch.setattr(mcp_intraday, "fetch_intraday_bars", broker_boom)
    monkeypatch.setattr(charts, "_fetch_intraday_yfinance", lambda symbol, tf: _bars(1))
    _bars_out, meta = charts._resolve_intraday_bars("INFY", "1H")
    assert meta["source"] == "yfinance" and meta["fallback_reason"] == "RuntimeError"


def test_resolve_intraday_propagates_yfinance_error_when_both_fail(monkeypatch):
    def broker_fail(symbol, tf):
        raise mcp_intraday.IntradayUnavailable("NO_BROKER_CONNECTED", "none")

    def yf_fail(symbol, tf):
        raise HTTPException(status_code=502, detail="yfinance error: upstream unavailable")

    monkeypatch.setattr(mcp_intraday, "fetch_intraday_bars", broker_fail)
    monkeypatch.setattr(charts, "_fetch_intraday_yfinance", yf_fail)
    with pytest.raises(HTTPException) as exc:
        charts._resolve_intraday_bars("RELIANCE", "1m")
    assert exc.value.status_code == 502 and "yfinance" in exc.value.detail


def test_ohlcv_endpoint_returns_intraday_source_metadata(monkeypatch):
    monkeypatch.setattr(
        charts, "_resolve_intraday_bars",
        lambda symbol, tf: (_bars(2), {"source": "broker_mcp", "provider": "zerodha-kite", "provider_label": "Zerodha Kite MCP"}),
    )
    out = charts.get_ohlcv(symbol="RELIANCE", timeframe="1m", from_date=None, to_date=None, mode="cash")
    assert out["symbol"] == "RELIANCE" and out["timeframe"] == "1m" and out["count"] == 2
    assert out["source"] == "broker_mcp" and out["provider"] == "zerodha-kite"
    assert out["from"] == _bars(2)[0]["time"] and out["to"] == _bars(2)[-1]["time"]
