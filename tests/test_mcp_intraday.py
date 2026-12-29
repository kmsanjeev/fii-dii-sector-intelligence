"""Tests for broker-MCP intraday chart data with yfinance fallback."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone, timedelta

import pytest

from engines.broker import mcp_broker, mcp_intraday

IST = timezone(timedelta(hours=5, minutes=30))


def _epoch_shifted(y: int, m: int, d: int, hh: int, mm: int) -> int:
    return int(datetime(y, m, d, hh, mm, tzinfo=IST).timestamp()) + mcp_intraday.IST_OFFSET_SECONDS


def test_kite_intraday_resolves_token_caches_and_chunks_history(monkeypatch):
    mcp_intraday.clear_kite_token_cache()
    calls: list[dict] = []

    def fake_call(provider, connection, tool, args=None):
        assert provider == "zerodha-kite" and tool == "market"
        args = dict(args or {})
        calls.append(args)
        if args["mode"] == "search":
            return {}, json.dumps({"data": [
                {"id": "BSE:RELIANCE", "instrument_token": 1, "tradingsymbol": "RELIANCE", "exchange": "BSE"},
                {"id": "NSE:RELIANCE", "instrument_token": 738561, "tradingsymbol": "RELIANCE", "exchange": "NSE"},
            ]})
        if args["mode"] == "historical":
            assert args["instrument_token"] == 738561
            if args["from_date"] == "2024-12-24":  # first 1H chunk (400-day Kite cap)
                return {}, json.dumps({"data": [
                    {"Date": "2026-12-24T10:15:00+0530", "Open": 102, "High": 103, "Low": 101, "Close": 102.5, "Volume": 20},
                ]})
            return {}, json.dumps({"data": [
                ["2026-12-24T09:15:00+0530", 100, 101, 99, 100.5, 10],
            ]})
        raise AssertionError(args)

    monkeypatch.setattr(mcp_broker, "call_readonly_tool", fake_call)
    conn = {"connected": True, "connected_at": "2026-12-26T00:00:00"}
    res = mcp_intraday.fetch_intraday_bars(
        "RELIANCE", "1H", connections={"zerodha-kite": conn}, now=date(2026, 12, 24),
    )
    assert res["provider"] == "zerodha-kite"
    assert res["provider_label"] == "Zerodha Kite MCP"
    search_calls = [c for c in calls if c["mode"] == "search"]
    hist_calls = [c for c in calls if c["mode"] == "historical"]
    assert len(search_calls) == 1
    assert search_calls[0] == {
        "mode": "search", "query": "NSE:RELIANCE", "filter_on": "id", "verbosity": "compact",
    }
    # 730-day window with 400-day Kite cap -> 2 chunks.
    assert len(hist_calls) == 2
    assert hist_calls[0]["interval"] == "60minute"
    span0 = date.fromisoformat(hist_calls[0]["to_date"]) - date.fromisoformat(hist_calls[0]["from_date"])
    assert span0.days <= 399
    assert hist_calls[-1]["to_date"] == "2026-12-24"
    assert all(c["continuous"] is False and c["oi"] is False for c in hist_calls)

    bars = res["bars"]
    assert [b["time"] for b in bars] == [
        _epoch_shifted(2026, 12, 24, 9, 15),
        _epoch_shifted(2026, 12, 24, 10, 15),
    ]
    assert bars[0] == {
        "time": _epoch_shifted(2026, 12, 24, 9, 15),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 10,
    }
    assert bars[1]["close"] == 102.5 and bars[1]["volume"] == 20

    # Instrument token is cached for subsequent timeframe requests.
    mcp_intraday.fetch_intraday_bars(
        "RELIANCE", "5M", connections={"zerodha-kite": conn}, now=date(2026, 12, 24),
    )
    assert len([c for c in calls if c["mode"] == "search"]) == 1
    five_min = [c for c in calls if c["mode"] == "historical"][-1]
    assert five_min["interval"] == "5minute"


def test_kite_5m_and_1m_windows_fit_single_request(monkeypatch):
    mcp_intraday.clear_kite_token_cache()
    calls: list[dict] = []

    def fake_call(provider, connection, tool, args=None):
        args = dict(args or {})
        calls.append(args)
        if args["mode"] == "search":
            return {}, json.dumps({"data": [{"instrument_token": 7, "tradingsymbol": "TCS", "exchange": "NSE"}]})
        return {}, json.dumps({"data": [["2026-12-24T09:15:00+0530", 10, 11, 9, 10.5, 100]]})

    monkeypatch.setattr(mcp_broker, "call_readonly_tool", fake_call)
    conn = {"connected": True, "connected_at": "c1"}
    mcp_intraday.fetch_intraday_bars("TCS", "1m", connections={"zerodha-kite": conn}, now=date(2026, 12, 24))
    mcp_intraday.fetch_intraday_bars("TCS", "5M", connections={"zerodha-kite": conn}, now=date(2026, 12, 24))
    hist = [c for c in calls if c["mode"] == "historical"]
    assert [c["interval"] for c in hist] == ["minute", "5minute"]
    assert all(c["from_date"] == "2026-12-17" and c["to_date"] == "2026-12-24" for c in hist)


def test_hdfc_minute_candles_are_parsed_and_resampled_from_0915(monkeypatch):
    calls: list[tuple[str, dict]] = []

    def fake_call(provider, connection, tool, args=None):
        assert provider == "hdfc-sky"
        calls.append((tool, dict(args or {})))
        if tool == "search":
            return {}, json.dumps({"data": [
                {"symbol": "SBIN", "exchange": "BSE", "token": "999", "series": "EQ"},
                {"symbol": "SBIN", "exchange": "NSE", "token": "3045", "series": "EQ"},
            ]})
        if tool == "getCandleData":
            # Unordered 8-column HDFC rows: [o,h,l,c,v,oi,"DD-MM-YYYY HH:MM",cum_vol]
            return {}, json.dumps({"data": {"results": [
                [101, 102, 100.5, 101.5, 30, 0, "24-12-2026 09:17", 0],
                [100, 101, 99.5, 100.5, 10, 0, "24-12-2026 09:15", 0],
                [100.2, 100.8, 100, 100.7, 20, 0, "24-12-2026 09:16", 0],
                [105, 106, 104, 105.5, 40, 0, "24-12-2026 09:20", 0],
            ]}})
        raise AssertionError(tool)

    monkeypatch.setattr(mcp_broker, "call_readonly_tool", fake_call)
    monkeypatch.setattr(mcp_intraday, "HDFC_CHUNK_SLEEP_S", 0)
    conn = {"connected": True}
    res = mcp_intraday.fetch_intraday_bars(
        "SBIN", "5M", connections={"hdfc-sky": conn}, now=date(2026, 12, 24),
    )
    assert res["provider"] == "hdfc-sky"
    search_call = next(c for c in calls if c[0] == "search")
    candle_calls = [c for c in calls if c[0] == "getCandleData"]
    assert search_call[1] == {"searchTerm": "SBIN"}
    assert len(candle_calls) == 1
    args = candle_calls[0][1]
    assert args == {
        "symbol": "SBIN", "exchange": "NSE", "token": "3045",
        "chartType": "MINUTE", "series": "EQ",
        "startDate": "2026-12-17", "endDate": "2026-12-24",
    }
    bars = res["bars"]
    # 09:15-09:19 grouped in 5m bar; 09:20 is the next 5m bar.
    assert len(bars) == 2
    assert bars[0]["time"] == _epoch_shifted(2026, 12, 24, 9, 15)
    assert bars[0]["open"] == 100.0
    assert bars[0]["high"] == 102.0
    assert bars[0]["low"] == 99.5
    assert bars[0]["close"] == 101.5
    assert bars[0]["volume"] == 60
    assert bars[1]["time"] == _epoch_shifted(2026, 12, 24, 9, 20)
    assert bars[1]["close"] == 105.5 and bars[1]["volume"] == 40


def test_hdfc_longer_timeframes_use_31_day_chunks(monkeypatch):
    calls: list[tuple[str, dict]] = []

    def fake_call(provider, connection, tool, args=None):
        calls.append((tool, dict(args or {})))
        if tool == "search":
            return {}, json.dumps([{"symbol": "RELIANCE", "exchange": "NSE", "token": "2885"}])
        return {}, json.dumps({"data": {"results": [[100, 101, 99, 100.5, 10, 0, args["startDate"][8:10] + "-" + args["startDate"][5:7] + "-" + args["startDate"][:4] + " 09:15", 0]]}})

    monkeypatch.setattr(mcp_broker, "call_readonly_tool", fake_call)
    monkeypatch.setattr(mcp_intraday, "HDFC_CHUNK_SLEEP_S", 0)
    mcp_intraday.fetch_intraday_bars(
        "RELIANCE", "15M", connections={"hdfc-sky": {"connected": True}}, now=date(2026, 12, 24),
    )
    candle_calls = [a for t, a in calls if t == "getCandleData"]
    assert len(candle_calls) == 2  # 61 inclusive days / 31-day cap
    assert candle_calls[0]["startDate"] == "2026-10-25" and candle_calls[0]["endDate"] == "2026-11-24"
    assert candle_calls[1]["startDate"] == "2026-11-25" and candle_calls[1]["endDate"] == "2026-12-24"


def test_indmoney_dynamic_ohlc_schema_candle_parsing_and_guard(monkeypatch):
    tools = [
        {"name": "lookup_ind_keys", "inputSchema": {
            "type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"],
        }},
        {"name": "get_indian_stocks_ohlc", "inputSchema": {
            "type": "object",
            "properties": {
                "ind_key": {"type": "string"},
                "interval": {"type": "string", "enum": ["1minute", "5minute", "15minute", "60minute", "1day"]},
                "range": {"type": "string", "enum": ["1d", "5d", "14d", "1m", "3m", "6m", "1y"]},
                "exchange": {"type": "string", "enum": ["NSE", "BSE"]},
            },
            "required": ["ind_key", "interval", "range"],
        }},
    ]
    calls: list[tuple[str, dict]] = []

    monkeypatch.setattr(mcp_broker, "_oauth_list_tools", lambda provider, conn: tools)

    def fake_call(provider, connection, tool, args=None):
        assert provider == "indmoney"
        assert mcp_broker.is_allowed_read_tool(provider, tool)
        calls.append((tool, dict(args or {})))
        if tool == "lookup_ind_keys":
            return {}, json.dumps({"data": [{"ind_key": "NSE_TCS", "symbol": "TCS", "name": "Tata Consultancy"}]})
        return {}, json.dumps({"candles": [
            [int(datetime(2026, 12, 24, 9, 15, tzinfo=IST).timestamp() * 1000), 100, 101, 99, 100.5, 1500],
            {"ts": "2026-12-24 09:30:00", "o": 100.5, "h": 102, "l": 100, "c": 101.5, "v": 2000},
        ]})

    monkeypatch.setattr(mcp_broker, "call_readonly_tool", fake_call)
    res = mcp_intraday.fetch_intraday_bars(
        "TCS", "15M", connections={"indmoney": {"connected": True}}, now=date(2026, 12, 24),
    )
    assert res["provider"] == "indmoney"
    assert calls[0] == ("lookup_ind_keys", {"query": "TCS"})
    assert calls[1] == ("get_indian_stocks_ohlc", {
        "ind_key": "NSE_TCS", "interval": "15minute", "range": "1m", "exchange": "NSE",
    })
    bars = res["bars"]
    assert [b["close"] for b in bars] == [100.5, 101.5]
    assert [b["volume"] for b in bars] == [1500, 2000]
    assert bars[0]["time"] == _epoch_shifted(2026, 12, 24, 9, 15)
    assert bars[1]["time"] == _epoch_shifted(2026, 12, 24, 9, 30)

    # Market-data allowlist is exact; order and unrelated mutating tools stay blocked.
    assert mcp_broker.is_allowed_read_tool("indmoney", "get_indian_stocks_ohlc")
    assert mcp_broker.is_allowed_read_tool("indmoney", "lookup_ind_keys")
    assert not mcp_broker.is_allowed_read_tool("indmoney", "place_order")
    assert not mcp_broker.is_allowed_read_tool("indmoney", "get_indian_stocks_autoinvest")
    assert not mcp_broker.is_allowed_read_tool("groww", "get_indian_stocks_ohlc")


def test_indmoney_rejects_calling_unlisted_market_tool_through_guard():
    with pytest.raises(mcp_broker.MCPBrokerError) as exc:
        mcp_broker.call_readonly_tool(
            "indmoney", {"connected": True}, "get_indian_stocks_ohlc_place_order", {},
        )
    assert exc.value.code == "MCP_TOOL_BLOCKED"


def test_fetch_intraday_no_broker_connected_raises_specific_code():
    with pytest.raises(mcp_intraday.IntradayUnavailable) as exc:
        mcp_intraday.fetch_intraday_bars("RELIANCE", "1m", connections={})
    assert exc.value.code == "NO_BROKER_CONNECTED"


def test_fetch_intraday_tries_next_provider_and_records_failed_attempts(monkeypatch):
    def kite_fail(*_a, **_k):
        raise mcp_intraday.IntradayUnavailable("KITE_HISTORY_EMPTY", "no Kite rows")

    def hdfc_ok(connection, symbol, timeframe, *, now=None):
        return [(datetime(2026, 12, 24, 9, 15, tzinfo=IST).timestamp(), 10, 11, 9, 10.5, 5)]

    monkeypatch.setitem(mcp_intraday._PROVIDER_FETCHERS, "zerodha-kite", kite_fail)
    monkeypatch.setitem(mcp_intraday._PROVIDER_FETCHERS, "hdfc-sky", hdfc_ok)
    res = mcp_intraday.fetch_intraday_bars(
        "RELIANCE", "1m",
        connections={"zerodha-kite": {"connected": True}, "hdfc-sky": {"connected": True}},
        now=date(2026, 12, 24),
    )
    assert res["provider"] == "hdfc-sky"
    assert res["attempts"][0]["provider"] == "zerodha-kite" and res["attempts"][0]["ok"] is False
    assert res["attempts"][0]["error"] == "KITE_HISTORY_EMPTY"
    assert res["attempts"][1]["ok"] is True and res["attempts"][1]["bars"] == 1

    def always_fail(*_a, **_k):
        raise mcp_intraday.IntradayUnavailable("PROVIDER_DOWN", "down")

    monkeypatch.setitem(mcp_intraday._PROVIDER_FETCHERS, "zerodha-kite", always_fail)
    monkeypatch.setitem(mcp_intraday._PROVIDER_FETCHERS, "hdfc-sky", always_fail)
    with pytest.raises(mcp_intraday.IntradayUnavailable) as exc:
        mcp_intraday.fetch_intraday_bars(
            "RELIANCE", "1m",
            connections={"zerodha-kite": {"connected": True}, "hdfc-sky": {"connected": True}},
        )
    assert exc.value.code == "BROKER_MCP_UNAVAILABLE"
    assert [a["provider"] for a in exc.value.attempts] == ["zerodha-kite", "hdfc-sky"]
