"""Service-layer tests: futures screener, live cash, detail, dashboard, CSV."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from engines.rsi_cross.nse_mcp import IST, NseMcpError, NseMcpService
from engines.rsi_cross.service import RsiCrossService, parse_filters
from tests.rsi_cross.conftest import FakeNse, make_quote


def test_parse_filters_defaults_and_legacy_weekly():
    defaults = parse_filters({})
    assert defaults["source"] == "cash" and defaults["timeframe"] == "1D"
    legacy_weekly = parse_filters({"timeframe": "1W"})
    assert legacy_weekly["source"] == "futures" and legacy_weekly["timeframe"] == "1W"
    futures = parse_filters({"source": "futures", "timeframe": "1W", "rsi_min": "-5", "rsi_max": "150"})
    assert futures["source"] == "futures" and futures["rsi_min"] == "0" and futures["rsi_max"] == "100"
    unknown = parse_filters({"signal": "bogus", "trend": "nope", "q": "  abc  "})
    assert unknown["signal"] == "all" and unknown["trend"] == "all" and unknown["q"] == "abc"


def test_service_info_and_futures_snapshots(service, built_dataset):
    info = service.info()
    assert info["loaded"] is True
    assert info["instruments"] == 4
    assert info["active_symbols"] == 4
    assert info["latest_date"] == built_dataset["latest_date"]
    assert info["nifty"]["regime"] == "Above SMA200"
    assert info["nifty"]["sma200"] is not None
    assert info["source_fno_latest"] == built_dataset["latest_date"]
    assert info["cash_symbols"] == 4
    assert info["schema_version"] == "rsi-cross-1.0"
    assert any("sector tag" in w for w in info["warnings"]) is False

    rows = service.snapshot("1D")
    by_symbol = {row["symbol"]: row for row in rows}
    assert by_symbol["AAA"]["cross_up"] is True and by_symbol["AAA"]["signal"] == "Crossed up"
    assert by_symbol["BBB"]["cross_dn"] is True and by_symbol["BBB"]["signal"] == "Crossed down"
    assert by_symbol["M&M"]["slug"] == "M_M" and by_symbol["M&M"]["sector"] == "TEST"
    assert by_symbol["AAA"]["rsi"] is not None and by_symbol["AAA"]["rsi_ma"] is not None
    assert by_symbol["AAA"]["rsi_gap"] == round(by_symbol["AAA"]["rsi"] - by_symbol["AAA"]["rsi_ma"], 2)
    assert by_symbol["AAA"]["rsi_change"] is not None
    assert by_symbol["AAA"]["last_cross"] == "up" and by_symbol["AAA"]["bars_since_cross"] == 0
    assert by_symbol["AAA"]["volume"] == pytest.approx(3290.0, abs=2.0)
    assert by_symbol["AAA"]["oi"] is not None and by_symbol["AAA"]["oi_change_pct"] is not None
    weekly = service.snapshot("1W")
    assert len(weekly) == 4 and all(r["timeframe"] == "1W" for r in weekly)


def test_futures_screen_filters_sort_pagination_and_sector(service):
    filtered = service.screen(source="futures", timeframe="1D", filters={"signal": "cross_up"})
    assert [r["symbol"] for r in filtered["rows"]] == ["AAA"]
    down = service.screen(source="futures", timeframe="1D", filters={"signal": "cross_dn"})
    assert [r["symbol"] for r in down["rows"]] == ["BBB"]
    sector = service.screen(source="futures", timeframe="1D", filters={"sector": "TEST"})
    assert [r["symbol"] for r in sector["rows"]] == ["M&M"]
    by_search = service.screen(source="futures", timeframe="1D", filters={"q": "m&m"})
    assert [r["symbol"] for r in by_search["rows"]] == ["M&M"]
    by_slug = service.screen(source="futures", timeframe="1D", filters={"q": "m_m"})
    assert [r["symbol"] for r in by_slug["rows"]] == ["M&M"]
    rsi_range = service.screen(source="futures", timeframe="1D", filters={"rsi_min": "50", "rsi_max": "100"})
    assert all(50 <= r["rsi"] <= 100 for r in rsi_range["rows"])
    none = service.screen(source="futures", timeframe="1D", filters={"rsi_min": "999"})
    assert none["rows"] == [] and none["total"] == 0

    sorted_desc = service.screen(source="futures", timeframe="1D", sort="rsi", direction="desc", per_page=10)
    assert sorted_desc["rows"][0]["symbol"] == "AAA"
    sorted_asc = service.screen(source="futures", timeframe="1D", sort="symbol", direction="asc")
    assert [r["symbol"] for r in sorted_asc["rows"]] == sorted(r["symbol"] for r in service.snapshot("1D"))

    paged = service.screen(source="futures", timeframe="1D", sort="symbol", direction="asc", page=2, per_page=2)
    assert paged["total"] == 4 and paged["pages"] == 2 and paged["page"] == 2
    assert len(paged["rows"]) == 2
    clamped = service.screen(source="futures", timeframe="1D", page=99, per_page=2)
    assert clamped["page"] == clamped["pages"] == 2


def test_cash_screener_uses_platform_bars_and_quotes(service, fake_nse, built_dataset):
    cash = service.cash_screener()
    assert set(cash["rows"]) == {"AAA", "BBB", "CCC", "M&M"}
    assert cash["missing"] == []
    assert cash["history_symbols"] == 4 and cash["live_symbols"] == 4
    assert cash["refresh_seconds"] == 20
    assert cash["status_text"] in ("Market open", "Market closed")
    assert cash["quote_time_display"] == "18 Nov 2024, 14:05:00 IST"
    assert fake_nse.calls == ["raw_quotes"]

    row = cash["rows"]["AAA"]
    assert row["date"] == built_dataset["latest_date"]
    assert row["close"] == pytest.approx(123.45)
    assert row["live_used"] is True and row["sector"] == "ALPHA"
    assert row["rsi"] is not None and row["rsi_ma"] is not None
    assert row["signal_key"] in ("cross_up", "cross_dn", "above_ma", "below_ma")
    assert row["trend_key"] in ("above", "below")
    assert row["bars_count"] == 230  # live quote replaces the same-day historical bar
    assert row["change_5d_pct"] is not None and row["volume"] == 1234567.0
    assert row["high_52w"] == 200.0 and row["low_52w"] == 80.0
    assert row["pos_52w"] == round((123.45 - 80.0) / (200.0 - 80.0) * 100.0, 1)
    assert row["rsi_gap"] == pytest.approx(round(row["rsi"] - row["rsi_ma"], 2), abs=0.02)
    assert row["rsi_change"] is not None


def test_cash_screen_default_and_futures_toggle_and_api_rows(service):
    # Default source for /screener service is live cash (parse_filters), router defaults to futures.
    result = service.screen(source="cash", timeframe="1D", filters={"q": "AAA"})
    assert result["source"] == "cash" and [r["symbol"] for r in result["rows"]] == ["AAA"]
    assert result["cash_meta"] is not None and result["fallback_notice"] is None
    assert result["nifty"]["regime"] == "Above SMA200"
    futures = service.screen(source="futures", timeframe="1W")
    assert futures["source"] == "futures" and len(futures["rows"]) == 4

    rows_api = service.cash_rows_api()
    aaa = rows_api["rows"]["AAA"]
    assert aaa["date"] == "2024-11-15" or aaa["date"] != "-"
    assert aaa["close"] == "123.45"
    assert aaa["change_1d_pct"].endswith("%") and aaa["rsi"] != "—" and aaa["rsi_ma"] != "—"
    assert aaa["signal"] in ("Crossed up", "Crossed down", "Above MA", "Below MA")
    assert aaa["trend"] in ("Above", "Below") and aaa["signal_key"] in ("cross_up", "cross_dn", "above_ma", "below_ma")
    assert aaa["volume_change_pct"].startswith("+") or aaa["volume_change_pct"].startswith("-")
    assert aaa["volume_change_pct"].endswith("%")
    assert aaa["rsi_gap"][0] in "+-" and aaa["rsi_change"][0] in "+-"
    assert aaa["pos_52w"].endswith("%") and "52W range:" in aaa["range_52w_title"]
    assert rows_api["live_symbols"] == 4 and rows_api["history_symbols"] == 4
    assert rows_api["stale_quotes"] is False and rows_api["warnings"] == []

    pulse = service.cash_pulse_api()
    assert pulse["cash_cross_up"] >= 1 and pulse["cash_cross_dn"] >= 1
    assert pulse["advancers"] + pulse["decliners"] + pulse["unchanged"] == 4
    assert pulse["live_symbols"] == 4 and pulse["latest_date"] == "2024-11-15"
    assert pulse["quote_time_ist"] == "14:05:00 IST"


def test_cash_falls_back_to_eod_bars_when_quotes_fail(built_dataset):
    failing = FakeNse(fail_quotes=True)
    svc = RsiCrossService(built_dataset["db_path"], nse_mcp=failing)
    cash = svc.cash_screener()
    assert set(cash["rows"]) == {"AAA", "BBB", "CCC", "M&M"}
    assert cash["live_symbols"] == 0
    assert all(row["live_used"] is False for row in cash["rows"].values())
    assert any("Showing cash data through the last EOD bar" in w for w in cash["warnings"])
    # Quote failure is a warning (EOD fallback), not a 503.
    rows_api = svc.cash_rows_api()
    assert rows_api["rows"]["AAA"]["close"] == "115.06" or float(rows_api["rows"]["AAA"]["close"].replace(",", "")) > 0
    assert rows_api["stale_quotes"] is False


def test_cash_screener_unavailable_without_cash_history(service, built_dataset, tmp_path):
    # Copy DB and delete cash bars via a fresh small DB? Simpler: build a service over a DB with no cash bars.
    from engines.rsi_cross.builder import BuildConfig, build_rsi_cross_db

    config = BuildConfig(
        fno_dir=built_dataset["fno_dir"],
        stock_history_dir=built_dataset["stock_history_dir"],
        classification_path=built_dataset["classification_path"],
        corporate_actions_path=built_dataset["corporate_actions_path"],
        nifty_cache_path=built_dataset["nifty_cache_path"],
        db_path=tmp_path / "no_cash.duckdb",
        years=1,
        roll_days=3,
        max_workers=2,
        full_rebuild=True,
        fetch_nifty=False,
        build_cash=False,
        build_nifty=True,
    )
    build_rsi_cross_db(config)
    svc = RsiCrossService(config.db_path, nse_mcp=service._nse)
    with pytest.raises(NseMcpError, match="cash history"):
        svc.cash_screener()
    fallback = svc.screen(source="cash", timeframe="1D")
    assert fallback["source"] == "futures"
    assert "Live NSE cash screener unavailable" in fallback["fallback_notice"]
    assert len(fallback["rows"]) == 4


def test_export_csv_contains_extended_columns_and_cash_rows(service):
    csv_text, filename, count = service.export_csv(source="futures", timeframe="1D")
    assert count == 4 and filename.startswith("screener_1d_") and filename.endswith(".csv")
    header = csv_text.splitlines()[0]
    assert "RSI Gap,Volume,OI,OI Change %,Bars Since Cross,52W Position %,Volume Change %,RSI Change,Sector,Theme" in header
    assert "AAA" in csv_text and "ALPHA" in csv_text
    cash_csv, _, cash_count = service.export_csv(source="cash", filters={"q": "AAA"})
    assert cash_count == 1 and "AAA" in cash_csv and "123.45" in cash_csv and "cash" not in cash_csv.splitlines()[0].lower()


def test_symbol_detail_chart_payload_and_lookup(service):
    detail = service.symbol_detail("AAA", "1D")
    assert detail is not None and detail["row"]["symbol"] == "AAA"
    assert detail["row"]["timeframe"] == "1D"
    assert detail["recent_bars"] and detail["recent_bars"][0]["date"] == detail["row"]["date"]
    assert detail["recent_crosses"]
    assert detail["chart_svg"].startswith("<svg") and "tv-candle" in detail["chart_svg"]
    assert detail["chart_payload"]["bars"][-1]["d"] == detail["row"]["date"]
    assert detail["chart_count"] == 120 and detail["bar_count"] == 230
    weekly = service.symbol_detail("AAA", "1W")
    assert weekly["row"]["timeframe"] == "1W" and weekly["bar_count"] < 230
    assert service.symbol_detail("NOPE", "1D") is None
    by_symbol = service.symbol_detail("m&m", "1D")
    assert by_symbol is not None and by_symbol["record"]["symbol"] == "M&M"

    lookup = service.lookup("m&m")
    assert lookup["found"] is True and lookup["symbol"] == "M&M" and lookup["slug"] == "M_M"
    assert service.lookup("aa")["found"] is False


def test_dashboard_aggregates_and_views(service):
    dash = service.dashboard("daily_up")
    assert dash["daily"]["instruments"] == 4
    assert dash["daily"]["cross_up"] == 1 and dash["daily"]["cross_dn"] == 1
    assert dash["weekly"]["instruments"] == 4
    assert [r["symbol"] for r in dash["signal_rows"]] == ["AAA"]
    assert dash["view_total"] == 1
    assert dash["tabs"][0]["key"] == "daily_up" and dash["tabs"][0]["count"] == 1
    assert dash["tabs"][1]["count"] == 1
    assert sum(dash["buckets"].values()) == 4
    assert dash["nifty"]["regime"] == "Above SMA200"
    assert dash["info"]["loaded"] is True
    assert dash["saved_total"] == 0 and dash["saved_cards"] == []
    assert dash["loaded_ist"] != "not loaded"
    weekly_down = service.dashboard("weekly_down")
    assert weekly_down["view"] == "weekly_down" and weekly_down["view_total"] in (0, 1, 2, 3, 4)


def test_live_quotes_and_live_snapshot_and_missing_data_graceful(tmp_path):
    fake = FakeNse(quotes={"AAA": make_quote("AAA", ltp=123.45)})
    empty_service = RsiCrossService(tmp_path / "missing.duckdb", nse_mcp=fake)
    info = empty_service.info()
    assert info["loaded"] is False and info["last_error"]
    assert empty_service.snapshot("1D") == []
    assert empty_service.symbol_detail("AAA") is None
    assert empty_service.lookup("AAA")["found"] is False

    fake2 = FakeNse(quotes={"AAA": make_quote("AAA", ltp=123.45)})
    svc = RsiCrossService(tmp_path / "unused.duckdb", nse_mcp=fake2)
    assert svc.live_snapshot("AAA") is None  # no universe loaded -> symbol not found
