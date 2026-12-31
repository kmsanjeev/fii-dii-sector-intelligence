"""Tests for the read-only HDFC Sky stock-futures intraday feed."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from engines.broker import hdfc_futures as hf
from engines.broker import mcp_broker

IST = timezone(timedelta(hours=5, minutes=30))


def _master_rows() -> list[dict]:
    return [
        {"exchange_token": "59097", "trading_symbol": "RELIANCE26DECFUT", "company_name": "RELIANCE",
         "expiry": "29-Dec-2026", "lot_size": "500", "instrument_name": "FUTSTK", "exchange": "NFO",
         "close_price": "1229.1"},
        {"exchange_token": "55121", "trading_symbol": "RELIANCE27JANFUT", "company_name": "RELIANCE",
         "expiry": "25-Jan-2027", "lot_size": "500", "instrument_name": "FUTSTK", "exchange": "NFO",
         "close_price": "1236.3"},
        {"exchange_token": "67655", "trading_symbol": "RELIANCE27FEBFUT", "company_name": "RELIANCE",
         "expiry": "23-Feb-2027", "lot_size": "500", "instrument_name": "FUTSTK", "exchange": "NFO",
         "close_price": "1244.5"},
        {"exchange_token": "999999", "trading_symbol": "RELIANCE27NOV2036FUT", "company_name": "RELIANCE",
         "expiry": "27-Nov-2036", "lot_size": "500", "instrument_name": "FUTSTK", "exchange": "NFO",
         "close_price": "999.0"},
        {"exchange_token": "1", "trading_symbol": "RELIANCE-EQ", "company_name": "RELIANCE",
         "expiry": "", "lot_size": "1", "instrument_name": "EQ", "exchange": "NSE", "close_price": "1200"},
        {"exchange_token": "2", "trading_symbol": "RELIANCE27JAN900CE", "company_name": "RELIANCE",
         "expiry": "25-Jan-2027", "lot_size": "500", "instrument_name": "OPTSTK", "exchange": "NFO",
         "close_price": "20"},
        {"exchange_token": "55058", "trading_symbol": "M&M27JANFUT", "company_name": "M&M",
         "expiry": "25-Jan-2027", "lot_size": "200", "instrument_name": "FUTSTK", "exchange": "NFO",
         "close_price": "3464"},
    ]


def _shifted(day: int, hh: int, mm: int) -> int:
    return int(datetime(2026, 12, day, hh, mm, tzinfo=IST).timestamp()) + hf.IST_OFFSET_SECONDS


def test_parse_compact_master_and_resolve_contracts():
    text = "exchange_token,trading_symbol,company_name,expiry,lot_size,instrument_name,exchange,close_price\n" \
           "59097,RELIANCE26DECFUT,RELIANCE,29-Dec-2026,500,FUTSTK,NFO,1229.1\n" \
           "55121,RELIANCE27JANFUT,RELIANCE,25-Jan-2027,500,FUTSTK,NFO,1236.3\n"
    rows = hf.parse_compact_master_csv(text)
    assert len(rows) == 2 and rows[0]["exchange_token"] == "59097"

    contracts = hf.futures_contracts(_master_rows())
    assert [c["contract_symbol"] for c in contracts] == [
        "RELIANCE26DECFUT", "RELIANCE27JANFUT", "RELIANCE27FEBFUT", "RELIANCE27NOV2036FUT", "M&M27JANFUT",
    ]
    # On 2026-12-28 the December contract is still active; the far-dated 2036 row is ignored.
    dec = hf.resolve_futures_contract("RELIANCE", as_of=date(2026, 12, 28), rows=_master_rows())
    assert dec["contract_symbol"] == "RELIANCE26DECFUT" and dec["token"] == "59097"
    # After December expiry the nearest non-expired contract rolls to January.
    jan = hf.resolve_futures_contract("RELIANCE", as_of=date(2026, 12, 30), rows=_master_rows())
    assert jan["contract_symbol"] == "RELIANCE27JANFUT" and jan["expiry"] == "2027-01-25"
    # Explicit contract can still pin a just-expired contract present in the master.
    pinned = hf.resolve_futures_contract("RELIANCE", contract="reliance26decfut", as_of=date(2026, 12, 30), rows=_master_rows())
    assert pinned["contract_symbol"] == "RELIANCE26DECFUT"
    # Ampersand underlying resolves exactly.
    mnm = hf.resolve_futures_contract("M&M", as_of=date(2026, 12, 30), rows=_master_rows())
    assert mnm["contract_symbol"] == "M&M27JANFUT" and mnm["lot_size"] == 200
    with pytest.raises(hf.FuturesFeedUnavailable) as exc:
        hf.resolve_futures_contract("UNKNOWN", rows=_master_rows())
    assert exc.value.code == "CONTRACT_NOT_FOUND"


def test_compact_master_cache_and_refresh(tmp_path):
    calls = {"n": 0}

    def downloader():
        calls["n"] += 1
        return (
            "exchange_token,trading_symbol,company_name,expiry,lot_size,instrument_name,exchange,close_price\n"
            f"{calls['n']},RELIANCE27JANFUT,RELIANCE,25-Jan-2027,500,FUTSTK,NFO,1236.3\n"
        )

    first = hf.load_compact_master(cache_path=tmp_path / "master.csv", downloader=downloader, ttl_seconds=3600)
    second = hf.load_compact_master(cache_path=tmp_path / "master.csv", downloader=downloader, ttl_seconds=3600)
    third = hf.load_compact_master(cache_path=tmp_path / "master.csv", downloader=downloader, refresh=True)
    assert calls["n"] == 2
    assert first[0]["exchange_token"] == "1" and second[0]["exchange_token"] == "1"
    assert third[0]["exchange_token"] == "2"


def test_fetch_futures_intraday_parses_oi_resamples_and_sends_contract_args(monkeypatch):
    calls: list[dict] = []

    def fake_call(provider, connection, tool, args=None):
        assert provider == "hdfc-sky" and tool == "getCandleData"
        calls.append(dict(args or {}))
        # HDFC futures rows include OI in column 6 and are unordered.
        return {}, json.dumps({"data": {"results": [
            [101, 102, 100.5, 101.5, 30, 1200, "28-12-2026 09:17", 300],
            [100, 101, 99.5, 100.5, 10, 1000, "28-12-2026 09:15", 100],
            [100.2, 100.8, 100, 100.7, 20, 1100, "28-12-2026 09:16", 200],
            [105, 106, 104, 105.5, 40, 1500, "28-12-2026 09:20", 400],
        ]}})

    monkeypatch.setattr(mcp_broker, "call_readonly_tool", fake_call)
    monkeypatch.setattr(hf, "HDFC_CHUNK_SLEEP_S", 0)
    res = hf.fetch_futures_intraday(
        "RELIANCE", "5M", contract="RELIANCE26DECFUT", now=date(2026, 12, 28), days=7,
        connection={"connected": True}, master_rows=_master_rows(),
    )
    assert res["provider"] == "hdfc-sky" and res["instrument"] == "futures"
    assert res["contract"]["contract_symbol"] == "RELIANCE26DECFUT" and res["has_oi"] is True
    assert len(calls) == 1
    assert calls[0] == {
        "symbol": "RELIANCE26DECFUT", "exchange": "NFO", "token": "59097",
        "chartType": "MINUTE", "series": "FUTSTK",
        "startDate": "2026-12-21", "endDate": "2026-12-28",
    }
    bars = res["bars"]
    assert len(bars) == 2
    assert bars[0] == {
        "time": _shifted(28, 9, 15), "open": 100.0, "high": 102.0, "low": 99.5,
        "close": 101.5, "volume": 60, "oi": 1200.0,
    }
    assert bars[1]["time"] == _shifted(28, 9, 20)
    assert bars[1]["close"] == 105.5 and bars[1]["volume"] == 40 and bars[1]["oi"] == 1500.0


def test_fetch_futures_retries_url_encoded_ampersand_symbol(monkeypatch):
    seen: list[str] = []

    def fake_call(provider, connection, tool, args=None):
        symbol = args["symbol"]
        seen.append(symbol)
        if "&" in symbol:
            return {}, json.dumps({"data": {"results": []}})
        return {}, json.dumps({"data": {"results": [
            [10, 11, 9, 10.5, 5, 700, "28-12-2026 09:15", 5],
        ]}})

    monkeypatch.setattr(mcp_broker, "call_readonly_tool", fake_call)
    res = hf.fetch_futures_intraday(
        "M&M", "1m", now=date(2026, 12, 28), days=1,
        connection={"connected": True}, master_rows=_master_rows(),
    )
    assert seen == ["M&M27JANFUT", "M%26M27JANFUT"]
    assert len(res["bars"]) == 1 and res["bars"][0]["oi"] == 700.0


def test_futures_ingest_writes_separate_store_with_oi(monkeypatch, tmp_path):
    from backend.services import intraday_ingest
    from engines.backtest import intraday_store as store

    proxy_root = tmp_path / "proxy"
    real_root = tmp_path / "real"
    monkeypatch.setattr(store, "INTRADAY_FUTURES_DIR", proxy_root)
    monkeypatch.setattr(store, "INTRADAY_REAL_FUTURES_DIR", real_root)
    # Seed a proxy bar for the same underlying/date to prove stores stay separate.
    proxy_frame = __import__("pandas").DataFrame({
        "timestamp": ["2026-12-28 09:15:00"],
        "open": [99.0], "high": [100.0], "low": [98.0], "close": [99.5], "volume": [10],
    })
    store.save_intraday_bars("RELIANCE", proxy_frame, "5m", source="broker_mcp:hdfc-sky:equity_proxy")

    def fake_fetch(symbol, timeframe, **kwargs):
        assert symbol == "RELIANCE" and timeframe == "5M"
        assert kwargs["now"] == date(2026, 12, 29) and kwargs["days"] == 35
        return {
            "provider": "hdfc-sky", "provider_label": "HDFC Sky MCP", "has_oi": True,
            "contract": {"contract_symbol": "RELIANCE26DECFUT", "expiry": "2026-12-29", "lot_size": 500},
            "bars": [
                {"time": _shifted(28, 9, 15), "open": 100.0, "high": 102.0, "low": 99.5,
                 "close": 101.5, "volume": 60, "oi": 1200.0},
                {"time": _shifted(28, 9, 20), "open": 101.5, "high": 103.0, "low": 101.0,
                 "close": 102.5, "volume": 40, "oi": 1500.0},
            ],
        }

    monkeypatch.setattr(hf, "fetch_futures_intraday", fake_fetch)
    monkeypatch.setattr(hf, "load_compact_master", lambda **kwargs: _master_rows())
    res = intraday_ingest.ingest_broker_futures_intraday(
        ["RELIANCE"], "5m", now=date(2026, 12, 29), days=35, root=real_root,
    )
    item = res["results"][0]
    assert res["saved"] == 1 and item["status"] == "saved"
    assert item["contract_symbol"] == "RELIANCE26DECFUT" and item["has_oi"] is True
    assert item["rows_saved"] == 2 and item["sessions"] == 1
    assert res["store"] == str(real_root)

    real = store.load_intraday_bars(["RELIANCE"], "5m", root=real_root)
    assert len(real) == 2 and real["oi"].notna().all()
    assert list(real["source"].unique()) == ["broker_mcp:hdfc-sky:futures:RELIANCE26DECFUT"]
    proxy = store.load_intraday_bars(["RELIANCE"], "5m", root=proxy_root)
    assert len(proxy) == 1 and proxy["source"].iloc[0] == "broker_mcp:hdfc-sky:equity_proxy"
    # Coverage is per-root (cache must not leak between proxy and real stores).
    assert store.list_intraday_coverage("5m", root=real_root)[0]["rows"] == 2
    assert store.list_intraday_coverage("5m", root=proxy_root)[0]["rows"] == 1


def test_fetch_futures_honest_failures(monkeypatch):
    monkeypatch.setattr(mcp_broker, "get_connected_connections", lambda: {})
    with pytest.raises(hf.FuturesFeedUnavailable) as exc:
        hf._hdfc_connection(None)
    assert exc.value.code in ("HDFC_NOT_CONNECTED", "BROKER_STATE_UNAVAILABLE")

    def empty_call(provider, connection, tool, args=None):
        return {}, json.dumps({"data": {"results": []}})

    monkeypatch.setattr(mcp_broker, "call_readonly_tool", empty_call)
    with pytest.raises(hf.FuturesFeedUnavailable) as empty:
        hf.fetch_futures_intraday(
            "RELIANCE", "5M", now=date(2026, 12, 28), days=1,
            connection={"connected": True}, master_rows=_master_rows(),
        )
    assert empty.value.code == "HDFC_HISTORY_EMPTY"

    def bad_json(provider, connection, tool, args=None):
        return {}, "not-json"

    monkeypatch.setattr(mcp_broker, "call_readonly_tool", bad_json)
    with pytest.raises(hf.FuturesFeedUnavailable) as bad:
        hf.fetch_futures_intraday(
            "RELIANCE", "5M", now=date(2026, 12, 28), days=1,
            connection={"connected": True}, master_rows=_master_rows(),
        )
    assert bad.value.code == "HDFC_HISTORY_INVALID"
