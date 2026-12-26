"""Nifty 50 source tests: NSE MCP official history, nselib fallback, no yfinance."""

from __future__ import annotations

import json

import pandas as pd

from engines.rsi_cross import nifty, nse_mcp


def _row(day: str, close: float) -> dict:
    return {
        "indexName": "Nifty 50", "date": day, "open": close - 10, "high": close + 20,
        "low": close - 30, "close": close, "pointsChange": 10.0, "pctChange": 0.5,
        "volume": 1000, "turnoverCr": 500.0, "pe": 20.0, "pb": 3.0, "divYield": 1.2,
    }


def test_index_history_chains_chunks_dedupes_and_filters():
    calls: list[tuple[str, int, str]] = []

    def fake_chunk(end_date, months, index_name):
        calls.append((index_name, months, end_date))
        assert index_name == "Nifty 50" and months == 12
        if end_date == "2026-12-24":
            return {
                "index": "Nifty 50", "from_date": "2026-09-28", "to_date": "2026-12-24",
                "next_end_date": "2026-09-25",
                "data": [_row("2026-09-28", 100.0), _row("2026-12-24", 120.0)],
            }
        return {
            "index": "Nifty 50", "from_date": "2026-01-01", "to_date": "2026-09-25",
            "next_end_date": None,
            "data": [_row("2026-01-01", 80.0), _row("2026-09-28", 100.0), _row("2025-12-31", 70.0)],
        }

    rows = nse_mcp.fetch_nse_mcp_index_history(
        "Nifty 50", "2026-01-01", "2026-12-24", chunk_fetcher=fake_chunk,
    )
    assert len(calls) == 2
    assert [r["date"] for r in rows] == ["2026-01-01", "2026-09-28", "2026-12-24"]
    assert rows[0]["close"] == 80.0 and rows[-1]["close"] == 120.0
    assert rows[0]["turnover_cr"] == 500.0


def test_index_history_rejects_invalid_payload():
    def bad_chunk(end_date, months, index_name):
        return {"error": "index_name is required"}

    try:
        nse_mcp.fetch_nse_mcp_index_history("Nifty 50", "2026-01-01", "2026-12-24", chunk_fetcher=bad_chunk)
    except nse_mcp.NseMcpError as exc:
        assert "error" in str(exc).lower()
    else:  # pragma: no cover
        raise AssertionError("expected NseMcpError")


def test_nse_mcp_nifty_frame_and_yfinance_removed(monkeypatch):
    monkeypatch.setattr(
        nifty, "fetch_nse_mcp_index_history",
        lambda name, start, end: [
            {"date": "2026-12-23", "open": 25409.6, "high": 25526.0, "low": 25312.4, "close": 25526.0, "volume": 220359260},
            {"date": "2026-12-24", "open": 25490.45, "high": 25496.25, "low": 25253.0, "close": 25280.4, "volume": 201792784},
        ],
    )
    frame = nifty.fetch_nse_mcp_nifty("2021-11-24", "2026-12-24")
    assert list(frame.columns) == nifty.NIFTY_COLUMNS
    assert frame["close"].tolist() == [25526.0, 25280.4]
    assert not hasattr(nifty, "fetch_yfinance_nifty")


def test_refresh_prefers_nse_mcp_then_nselib_and_writes_meta(tmp_path, monkeypatch):
    cache = tmp_path / "nifty50_daily.parquet"
    frame = pd.DataFrame([
        {"date": "2026-12-23", "open": 1, "high": 1, "low": 1, "close": 25526.0, "volume": 1},
        {"date": "2026-12-24", "open": 1, "high": 1, "low": 1, "close": 25280.4, "volume": 1},
    ])

    calls: list[str] = []

    def fail_mcp(start, end):
        calls.append("nse_mcp")
        raise nifty.NiftyFetchError("mcp down")

    def ok_nselib(start, end):
        calls.append("nselib")
        return frame.copy()

    monkeypatch.setattr(nifty, "fetch_nse_mcp_nifty", fail_mcp)
    monkeypatch.setattr(nifty, "fetch_nselib_nifty", ok_nselib)

    out, source, warnings = nifty.refresh_nifty_cache(cache, end_date="2026-12-24")
    assert calls == ["nse_mcp", "nselib"]
    assert source == "nselib" and len(out) == 2
    meta = json.loads(nifty.nifty_meta_path(cache).read_text(encoding="utf-8"))
    assert meta["source"] == "nselib" and meta["as_of"] == "2026-12-24" and meta["rows"] == 2
    # Cache is readable and normalized.
    again = nifty.load_nifty_history(cache)
    assert again["close"].tolist() == [25526.0, 25280.4]
    assert any("mcp down" in w for w in warnings) is False


def test_refresh_nse_mcp_partial_history_merges_older_cache(tmp_path, monkeypatch):
    cache = tmp_path / "nifty50_daily.parquet"
    old = pd.DataFrame([{"date": "2021-11-24", "open": 1, "high": 1, "low": 1, "close": 17000.0, "volume": 1}])
    nifty.write_nifty_cache(cache, old)
    recent = pd.DataFrame([
        {"date": "2026-12-23", "open": 1, "high": 1, "low": 1, "close": 25526.0, "volume": 1},
        {"date": "2026-12-24", "open": 1, "high": 1, "low": 1, "close": 25280.4, "volume": 1},
    ])
    monkeypatch.setattr(nifty, "fetch_nse_mcp_nifty", lambda s, e: recent.copy())
    out, source, _ = nifty.refresh_nifty_cache(cache, end_date="2026-12-24")
    assert source == "nse_mcp"
    assert out["date"].dt.strftime("%Y-%m-%d").tolist() == ["2021-11-24", "2026-12-23", "2026-12-24"]
    meta = json.loads(nifty.nifty_meta_path(cache).read_text(encoding="utf-8"))
    assert meta["source"] == "nse_mcp" and meta["merged_older_cache"] is True and meta["as_of"] == "2026-12-24"


def test_refresh_seeds_meta_from_provider_and_falls_back_to_cache(tmp_path, monkeypatch):
    cache = tmp_path / "nifty50_daily.parquet"
    frame = pd.DataFrame([
        {"date": "2026-12-24", "open": 25490.45, "high": 25496.25, "low": 25253.0, "close": 25280.4, "volume": 1},
    ])
    out, source, _ = nifty.refresh_nifty_cache(
        cache, end_date="2026-12-24", fetcher=lambda s, e: frame.copy(), allow_network=False,
    )
    assert source == "provider"
    assert json.loads(nifty.nifty_meta_path(cache).read_text(encoding="utf-8"))["source"] == "provider"

    # Now providers fail; cached frame is returned with explicit source "cache".
    def boom(start, end):
        raise nifty.NiftyFetchError("down")

    monkeypatch.setattr(nifty, "fetch_nse_mcp_nifty", boom)
    monkeypatch.setattr(nifty, "fetch_nselib_nifty", boom)
    cached, source2, warnings2 = nifty.refresh_nifty_cache(cache, end_date="2026-12-24")
    assert source2 == "cache" and len(cached) == 1
    assert any("using cached Nifty history" in w for w in warnings2)
