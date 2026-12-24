"""Ported NSE MCP live/history tests (injected fetchers, no network)."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest

from engines.rsi_cross.indicators import Bar
from engines.rsi_cross.nse_mcp import (
    IST,
    NseMcpError,
    NseMcpService,
    _is_market_open,
    apply_corporate_actions,
    merge_live_bar,
    normalize_history_rows,
    normalize_live_timeframe,
    quote_display,
    resample_daily_bars,
)


def _bar(day: str, o: float, h: float, l: float, c: float, v: float = 100.0) -> Bar:
    return Bar(date.fromisoformat(day), o, h, l, c, v)


def _quote(day: str, ltp: float, *, qtime: str = "14:05:00") -> dict:
    open_ = ltp - 5.0
    prev = ltp - 3.0
    change = ltp - prev
    return {
        "symbol": "AAA",
        "series": "EQ",
        "ltp": ltp,
        "open": open_,
        "high": ltp + 2.0,
        "low": open_ - 2.0,
        "prev_close": prev,
        "change": change,
        "change_pct": change / prev * 100.0,
        "volume": 1234567.0,
        "fifty_two_week_high": 200.0,
        "fifty_two_week_low": 80.0,
        "quote_date": day,
        "quote_time": qtime,
        "timestamp_display": f"18 Nov 2024, {qtime} IST",
        "updated_at": "2024-11-18T08:35:00Z",
        "source": "NSE MCP cm-market",
        "stale": False,
    }


@pytest.fixture()
def aaa_history(built_dataset):
    days = built_dataset["days"]
    rows = built_dataset["bars"]["AAA"]
    return [Bar(d, r[0], r[1], r[2], r[3], r[4]) for d, r in zip(days, rows)]


def test_market_hours_equity_and_commodity_sessions():
    def at(day: int, hour: int, minute: int) -> datetime:
        return datetime(2024, 11, day, hour, minute, tzinfo=IST)

    assert _is_market_open(at(18, 8, 59)) is False
    assert _is_market_open(at(18, 9, 0)) is True
    assert _is_market_open(at(18, 15, 45)) is True
    assert _is_market_open(at(18, 15, 46)) is False
    assert _is_market_open(at(18, 12, 0), "equity") is True
    assert _is_market_open(at(23, 10, 0)) is False
    assert _is_market_open(at(24, 14, 0), "equity") is False

    assert _is_market_open(at(18, 8, 59), "commodity") is False
    assert _is_market_open(at(18, 9, 0), "commodity") is True
    assert _is_market_open(at(18, 23, 59), "commodity") is True
    assert _is_market_open(at(19, 0, 15), "commodity") is True
    assert _is_market_open(at(19, 0, 16), "commodity") is False
    assert _is_market_open(at(23, 0, 10), "commodity") is True
    assert _is_market_open(at(23, 0, 16), "commodity") is False
    assert _is_market_open(at(18, 0, 10), "commodity") is False
    assert _is_market_open(at(24, 22, 0), "commodity") is False


def test_normalize_timeframe_sanitises_unknown_values():
    assert normalize_live_timeframe("1d") == "1D"
    assert normalize_live_timeframe("1w") == "1W"
    assert normalize_live_timeframe("1M") == "1M"
    assert normalize_live_timeframe("5m") == "1D"
    assert normalize_live_timeframe(None) == "1D"


def test_resample_daily_bars_builds_weekly_and_monthly_candles():
    daily = [
        _bar("2024-01-29", 100, 105, 99, 102, 10),
        _bar("2024-01-30", 102, 108, 101, 107, 20),
        _bar("2024-01-31", 107, 109, 103, 104, 30),
        _bar("2024-02-01", 104, 110, 102, 108, 40),
        _bar("2024-02-02", 108, 112, 106, 111, 50),
        _bar("2024-02-05", 111, 115, 109, 113, 60),
        _bar("2024-02-06", 113, 114, 107, 109, 70),
    ]
    weekly = resample_daily_bars(daily, "1W")
    assert [b.date.isoformat() for b in weekly] == ["2024-02-02", "2024-02-06"]
    assert weekly[0].open == 100 and weekly[0].high == 112 and weekly[0].low == 99
    assert weekly[0].close == 111 and weekly[0].volume == 150
    assert weekly[1].open == 111 and weekly[1].close == 109 and weekly[1].volume == 130
    monthly = resample_daily_bars(daily, "1M")
    assert [b.date.isoformat() for b in monthly] == ["2024-01-31", "2024-02-06"]
    assert monthly[0].open == 100 and monthly[0].high == 109 and monthly[0].low == 99
    assert monthly[0].close == 104 and monthly[0].volume == 60
    assert monthly[1].open == 104 and monthly[1].high == 115 and monthly[1].low == 102
    assert monthly[1].close == 109 and monthly[1].volume == 220
    assert resample_daily_bars(daily, "1D") == daily


def test_corporate_actions_adjust_split_history():
    bars = [
        _bar("2025-06-03", 1000, 1010, 990, 1000, 100),
        _bar("2025-06-04", 200, 205, 198, 202, 600),
    ]
    adjusted, applied = apply_corporate_actions(
        bars,
        [
            {"exDate": "2025-06-04", "actionType": "SPLIT", "adjustmentFactor": 0.2},
            {"exDate": "2025-03-01", "actionType": "DIVIDEND", "adjustmentFactor": 1.0},
        ],
    )
    assert applied is True
    assert adjusted[0].open == pytest.approx(200.0) and adjusted[0].close == pytest.approx(200.0)
    assert adjusted[0].high == pytest.approx(202.0) and adjusted[0].low == pytest.approx(198.0)
    assert adjusted[0].volume == pytest.approx(500.0)
    assert adjusted[1].close == 202 and adjusted[1].volume == 600
    unchanged, applied_again = apply_corporate_actions(bars, [])
    assert applied_again is False and unchanged == bars


def test_merge_live_bar_appends_replaces_and_ignores_older_quotes():
    daily = [_bar("2024-11-14", 100, 102, 99, 101), _bar("2024-11-15", 101, 103, 100, 102)]
    merged, used = merge_live_bar(daily, _quote("2024-11-18", 110.0))
    assert used is True and len(merged) == 3
    assert merged[-1].date.isoformat() == "2024-11-18"
    assert merged[-1].close == 110.0
    replaced, used = merge_live_bar(daily, _quote("2024-11-15", 104.0))
    assert used is True and len(replaced) == 2 and replaced[-1].close == 104.0
    ignored, used = merge_live_bar(daily, _quote("2024-11-13", 90.0))
    assert used is False and ignored == daily
    assert merge_live_bar(daily, None) == (daily, False)


def test_history_rows_and_quote_display():
    bars = normalize_history_rows(
        [
            {"date": "2024-01-02", "open": 10, "high": 12, "low": 9, "close": 11, "volume": 100},
            {"date": "2024-01-01", "open": 9, "high": 10, "low": 8, "close": 9.5, "volume": 50},
            {"date": "bad", "close": 1},
        ]
    )
    assert [b.date.isoformat() for b in bars] == ["2024-01-01", "2024-01-02"]
    display = quote_display(_quote("2024-11-18", 110.0))
    assert display["ltp"] == "110.00" and display["change"].startswith("+")
    assert display["change_pct"].endswith("%") and display["direction"] == "up"
    assert display["volume"] == "1.23M" and display["high_52w"] == "200.00"
    empty = quote_display(None)
    assert empty["ltp"] == "—" and empty["direction"] == "flat"


def test_live_snapshot_merges_quote_and_supports_daily_weekly_monthly(tmp_path, aaa_history):
    calls = {"quotes": 0, "history": 0}

    def quote_fetcher(symbol):
        calls["quotes"] += 1
        quote = _quote("2024-11-18", 123.45)
        quote["symbol"] = symbol
        return quote

    def history_fetcher(symbol):
        calls["history"] += 1
        return aaa_history

    service = NseMcpService(
        tmp_path / "nse_cache", quote_fetcher=quote_fetcher, history_fetcher=history_fetcher,
        quote_ttl=60, history_ttl=600, refresh_seconds=20, live_timeout=1, history_timeout=1,
    )
    daily = service.live_snapshot("AAA", "1D")
    assert daily["timeframe"] == "1D" and daily["timeframe_label"] == "Daily"
    assert daily["used_live_quote"] is True
    assert daily["quote"]["ltp"] == 123.45 and daily["quote"]["symbol"] == "AAA"
    assert daily["quote_display"]["ltp"] == "123.45"
    last_payload = daily["chart_payload"]["bars"][-1]
    assert last_payload["d"] == "2024-11-18" and last_payload["c"] == 123.45
    assert last_payload["dt"] == "Mon, 18 Nov 2024 · 14:05:00 IST (live)"
    assert "(live)" in daily["chart_legend"]["date_label"]
    assert "NSE cash · unadjusted (INR)" in daily["chart_svg"]
    assert "tv-candle tv-up" in daily["chart_svg"] and "tv-volume" in daily["chart_svg"]
    assert daily["refresh_seconds"] == 20 and daily["warnings"] == []
    assert daily["chart_count"] == 120

    weekly = service.live_snapshot("AAA", "1W")
    assert weekly["timeframe"] == "1W" and weekly["timeframe_label"] == "Weekly"
    weekly_last = weekly["chart_payload"]["bars"][-1]
    assert weekly_last["d"] == "2024-11-18"
    assert weekly_last["dt"] == "Week ending Mon, 18 Nov 2024 · live"
    assert weekly["chart_legend"]["date_label"].startswith("Week ending")
    monthly = service.live_snapshot("AAA", "1M")
    monthly_last = monthly["chart_payload"]["bars"][-1]
    assert monthly["timeframe"] == "1M" and monthly["timeframe_label"] == "Monthly"
    assert monthly_last["dt"] == "Month ending Mon, 18 Nov 2024 · live"
    assert monthly["chart_svg"].startswith("<svg")

    assert calls["history"] == 1 and calls["quotes"] == 1
    cache_file = tmp_path / "nse_cache" / "history_AAA.json"
    assert cache_file.exists()
    cached = json.loads(cache_file.read_text(encoding="utf-8"))
    assert cached["symbol"] == "AAA" and len(cached["bars"]) == len(aaa_history)
    assert service.live_snapshot("AAA", "15m")["timeframe"] == "1D"
    with pytest.raises(NseMcpError):
        service.live_snapshot("../evil", "1D")


def test_live_snapshot_handles_quote_failure_and_stale_quote(tmp_path, aaa_history):
    state = {"fail": False}

    def history_fetcher(symbol):
        return aaa_history

    def quote_fetcher(symbol):
        if state["fail"]:
            raise NseMcpError("NSE live MCP is temporarily unavailable.")
        return _quote("2024-11-18", 123.45)

    service = NseMcpService(
        tmp_path / "nse_cache", quote_fetcher=quote_fetcher, history_fetcher=history_fetcher,
        quote_ttl=60, history_ttl=600,
    )
    state["fail"] = True
    snap = service.live_snapshot("AAA", "1D")
    assert snap["quote"] is None and snap["used_live_quote"] is False
    assert snap["quote_display"]["ltp"] == "—"
    assert any("temporarily unavailable" in w for w in snap["warnings"])
    assert snap["chart_payload"]["bars"][-1]["d"] != "2024-11-18"
    assert "(live)" not in snap["chart_legend"]["date_label"]

    state["fail"] = False
    service.quote_ttl = 1
    first = service.live_snapshot("AAA", "1D")
    assert first["quote"]["ltp"] == 123.45
    service._quotes["AAA"]["fetched_at"] -= 120
    state["fail"] = True
    stale = service.live_snapshot("AAA", "1D")
    assert stale["quote"] is not None and stale["quote"]["stale"] is True
    assert stale["quote_display"]["stale"] is True and stale["used_live_quote"] is True
    assert any("last fetched live quote" in w for w in stale["warnings"])


def test_history_failure_uses_disk_cache_and_raises_without_cache(tmp_path, aaa_history):
    cache_dir = tmp_path / "nse_cache"
    service = NseMcpService(
        cache_dir,
        quote_fetcher=lambda symbol: _quote("2024-11-18", 123.45),
        history_fetcher=lambda symbol: aaa_history,
        history_ttl=600,
    )
    assert service.live_snapshot("AAA", "1D")["used_live_quote"] is True
    cache_file = cache_dir / "history_AAA.json"
    payload = json.loads(cache_file.read_text(encoding="utf-8"))
    payload["fetched_at"] = 0
    cache_file.write_text(json.dumps(payload), encoding="utf-8")

    def failing_history(symbol):
        raise NseMcpError("NSE bhavcopy is down.")

    service2 = NseMcpService(
        cache_dir,
        quote_fetcher=lambda symbol: _quote("2024-11-18", 125.0),
        history_fetcher=failing_history,
        history_ttl=600,
    )
    stale = service2.live_snapshot("AAA", "1D")
    assert any("Showing cached NSE history" in w for w in stale["warnings"])
    assert stale["chart_payload"]["bars"][-1]["d"] == "2024-11-18"

    service3 = NseMcpService(
        tmp_path / "empty_cache",
        quote_fetcher=lambda symbol: _quote("2024-11-18", 125.0),
        history_fetcher=failing_history,
        history_ttl=600,
    )
    with pytest.raises(NseMcpError, match="NSE bhavcopy is down"):
        service3.live_snapshot("AAA", "1D")


def test_disabled_service_raises(tmp_path):
    service = NseMcpService(tmp_path / "cache", enabled=False)
    with pytest.raises(NseMcpError, match="disabled"):
        service.live_snapshot("AAA", "1D")
    with pytest.raises(NseMcpError, match="disabled"):
        service.live_quotes(["AAA"])
    with pytest.raises(NseMcpError, match="disabled"):
        service.raw_quotes(["AAA"])


def test_bulk_live_quotes_and_raw_quotes_cache_and_fall_back_to_stale(tmp_path):
    state = {"calls": 0, "fail": False}

    def bulk_fetcher(symbols):
        state["calls"] += 1
        if state["fail"]:
            raise NseMcpError("NSE live quotes are down.")
        assert "AAA" in symbols and "BBB" in symbols
        quotes = {}
        for symbol, ltp in (("AAA", 123.45), ("BBB", 200.50)):
            quote = _quote("2024-11-18", ltp)
            quote["symbol"] = symbol
            quotes[symbol] = quote
        return quotes, "2024-11-18T08:35:00Z"

    service = NseMcpService(
        tmp_path / "cache", bulk_quote_fetcher=bulk_fetcher, bulk_quote_ttl=60, screener_refresh_seconds=15,
    )
    first = service.live_quotes(["BBB", "AAA", "CCC"])
    assert first["quotes"]["AAA"]["ltp"] == "123.45" and first["quotes"]["AAA"]["direction"] == "up"
    assert first["quotes"]["BBB"]["change_pct"].startswith("+") and first["quotes"]["BBB"]["change_pct"].endswith("%")
    assert first["missing"] == ["CCC"] and first["warnings"] == [] and first["stale"] is False
    assert first["refresh_seconds"] == 15 and first["status_text"] in ("Market open", "Market closed")
    assert first["updated_at"] == "2024-11-18T08:35:00Z"
    subset = service.live_quotes(["AAA"])
    assert state["calls"] == 1 and list(subset["quotes"]) == ["AAA"] and subset["missing"] == []

    raw = service.raw_quotes(["AAA", "BBB"])
    assert raw["quotes"]["AAA"]["ltp"] == 123.45 and isinstance(raw["quotes"]["AAA"], dict)
    assert raw["stale"] is False

    state["fail"] = True
    service.bulk_quote_ttl = 1
    service._bulk_quotes["fetched_at"] -= 120
    stale = service.live_quotes(["AAA", "BBB"])
    assert stale["stale"] is True and stale["quotes"]["AAA"]["stale"] is True
    assert any("Showing cached NSE live quotes" in w for w in stale["warnings"])
    assert stale["quotes"]["BBB"]["ltp"] == "200.50"

    failing = NseMcpService(tmp_path / "cache2", bulk_quote_fetcher=bulk_fetcher)
    with pytest.raises(NseMcpError, match="NSE live quotes are down"):
        failing.live_quotes(["AAA"])


def test_cash_screener_service_computes_rows_and_caches(tmp_path, aaa_history):
    calls = {"history": 0, "bulk": 0}

    def history_fetcher(symbols):
        calls["history"] += 1
        found = {"AAA": aaa_history[-61:]} if "AAA" in symbols else {}
        errors = {s: "not found" for s in symbols if s != "AAA"}
        return found, errors

    def bulk_fetcher(symbols):
        calls["bulk"] += 1
        quote = _quote("2024-11-18", 123.45)
        quote["symbol"] = "AAA"
        return {"AAA": quote}, "2024-11-18T08:35:00Z"

    cache_dir = tmp_path / "cash_cache_service"
    service = NseMcpService(
        cache_dir, bulk_quote_fetcher=bulk_fetcher, cash_history_fetcher=history_fetcher,
        bulk_quote_ttl=60, screener_refresh_seconds=25,
    )
    result = service.cash_screener(["BBB", "AAA"])
    assert list(result["rows"]) == ["AAA"] and result["missing"] == ["BBB"]
    assert result["history_symbols"] == 1 and result["live_symbols"] == 1
    assert result["refresh_seconds"] == 25
    assert any("unavailable for 1 symbol" in w for w in result["warnings"])
    assert result["status_text"] in ("Market open", "Market closed")
    assert result["quote_time_display"] == "18 Nov 2024, 14:05:00 IST"
    row = result["rows"]["AAA"]
    assert row["date"] == "2024-11-18" and row["close"] == 123.45
    last_close = aaa_history[-61:][-1].close
    assert row["change_1d_pct"] == round((123.45 / last_close - 1.0) * 100.0, 2)
    assert row["rsi"] is not None and row["rsi_ma"] is not None
    assert row["signal_key"] in ("cross_up", "cross_dn", "above_ma", "below_ma")
    assert row["trend_key"] in ("above", "below") and row["live_used"] is True
    assert row["bars_count"] == 61 + 1
    assert row["rsi_gap"] == round(row["rsi"] - row["rsi_ma"], 2)
    assert row["high_52w"] == 200.0 and row["low_52w"] == 80.0
    assert row["pos_52w"] == round((123.45 - 80.0) / (200.0 - 80.0) * 100.0, 1)

    again = service.cash_screener(["AAA"])
    assert calls == {"history": 1, "bulk": 1} and again["rows"]["AAA"]["close"] == 123.45
    cache_file = cache_dir / "cash_screener_history.json"
    assert cache_file.exists()
    cached = json.loads(cache_file.read_text(encoding="utf-8"))
    assert "AAA" in cached["symbols"]

    service._bulk_quotes["fetched_at"] -= 120
    service.cash_screener(["AAA"])
    assert calls == {"history": 1, "bulk": 2}

    def failing_history(symbols):
        raise NseMcpError("NSE cash history is down.")

    fresh = NseMcpService(
        cache_dir, bulk_quote_fetcher=bulk_fetcher, cash_history_fetcher=failing_history,
        bulk_quote_ttl=60,
    )
    reused = fresh.cash_screener(["AAA"])
    assert reused["rows"]["AAA"]["close"] == 123.45

    broken = NseMcpService(
        tmp_path / "empty_cash_cache", bulk_quote_fetcher=bulk_fetcher,
        cash_history_fetcher=failing_history,
    )
    with pytest.raises(NseMcpError, match="down"):
        broken.cash_screener(["AAA"])
