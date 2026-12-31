from __future__ import annotations

import json

import pandas as pd

from engines.acquisition import stock_history_builder as shb
from engines.common import pg_stock_history


def _write_bhav(adj_dir, date_token: str, rows: list[dict], name: str | None = None):
    year_dir = adj_dir / "2026"
    year_dir.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(year_dir / (name or f"bhavcopy_{date_token}.csv"), index=False)


def _row(symbol="AAA", series="EQ", trade_date="2026-01-02", close=100.0):
    return {
        "SYMBOL": symbol, "SERIES": series, "TRADE_DATE": trade_date,
        "OPEN_PRICE": close, "HIGH_PRICE": close + 1, "LOW_PRICE": close - 1,
        "CLOSE_PRICE": close, "TTL_TRD_QNTY": 100, "TURNOVER_LACS": 1.0,
        "NO_OF_TRADES": 5, "ISIN": "INE000A01000",
    }


def _setup(tmp_path, monkeypatch):
    adj = tmp_path / "adjusted"
    (adj / "2026").mkdir(parents=True)
    out = tmp_path / "cache"
    monkeypatch.setattr(shb, "BHAVCOPY_DIR", adj)
    monkeypatch.setattr(shb, "OUTPUT_DIR", out)
    monkeypatch.setattr(shb, "MANIFEST", out / "manifest.json")
    monkeypatch.setattr(shb, "WORKERS", 1)
    monkeypatch.setattr(pg_stock_history, "sync_stock_history_file", lambda path: {})
    return adj, out


def _write_manifest(out, last_date):
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").write_text(
        json.dumps({"last_processed_date": last_date, "symbol_count": 0}),
        encoding="utf-8",
    )


def _manifest(out):
    return json.loads((out / "manifest.json").read_text(encoding="utf-8"))


def test_incremental_processes_only_standard_new_files(tmp_path, monkeypatch):
    adj, out = _setup(tmp_path, monkeypatch)
    _write_manifest(out, "2026-01-01")
    _write_bhav(adj, "20260102", [_row(trade_date="2026-01-02", close=101.0)])
    _write_bhav(adj, "20260201", [_row(trade_date="2026-02-01", close=999.0)], name="notes.csv")
    monkeypatch.setattr(shb, "_load_ca_lookup", lambda: {})

    assert shb.StockHistoryBuilder().run() is True

    df = pd.read_parquet(out / "AAA.parquet")
    assert list(df["date"]) == ["2026-01-02"]
    assert float(df["close"].iloc[0]) == 101.0
    assert _manifest(out)["last_processed_date"] == "2026-01-02"
    assert list(out.glob("*.tmp")) == []


def test_ca_lookup_is_refreshed_each_run(tmp_path, monkeypatch):
    adj, out = _setup(tmp_path, monkeypatch)
    _write_bhav(adj, "20260102", [_row(trade_date="2026-01-02")])
    monkeypatch.setattr(shb, "CA_LOOKUP", {})
    monkeypatch.setattr(shb, "_load_ca_lookup", lambda: {"AAA": {"2026-01-02": "Split"}})

    assert shb.StockHistoryBuilder(full_rebuild=True).run() is True

    df = pd.read_parquet(out / "AAA.parquet")
    assert df["ca_info"].iloc[0] == "Split"


def test_manifest_advances_when_pending_file_has_no_usable_rows(tmp_path, monkeypatch):
    adj, out = _setup(tmp_path, monkeypatch)
    _write_manifest(out, "2026-01-01")
    _write_bhav(adj, "20260102", [_row(series="BE", trade_date="2026-01-02")])
    monkeypatch.setattr(shb, "_load_ca_lookup", lambda: {})

    assert shb.StockHistoryBuilder().run() is True

    assert _manifest(out)["last_processed_date"] == "2026-01-02"
    assert not (out / "AAA.parquet").exists()


def test_full_rebuild_replaces_stale_rows_and_removes_obsolete_symbols(tmp_path, monkeypatch):
    adj, out = _setup(tmp_path, monkeypatch)
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{
        "date": "2020-01-01", "open": 1.0, "high": 1.0, "low": 1.0,
        "close": 1.0, "volume": 10, "ca_info": "",
    }]).to_parquet(out / "AAA.parquet", index=False)
    pd.DataFrame([{
        "date": "2020-01-01", "open": 2.0, "high": 2.0, "low": 2.0,
        "close": 2.0, "volume": 10, "ca_info": "",
    }]).to_parquet(out / "OBSOLETE.parquet", index=False)
    _write_bhav(adj, "20260102", [_row(trade_date="2026-01-02", close=100.0)])
    monkeypatch.setattr(shb, "_load_ca_lookup", lambda: {})

    assert shb.StockHistoryBuilder(full_rebuild=True).run() is True

    df = pd.read_parquet(out / "AAA.parquet")
    assert list(df["date"]) == ["2026-01-02"]
    assert float(df["close"].iloc[0]) == 100.0
    assert not (out / "OBSOLETE.parquet").exists()
