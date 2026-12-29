"""Incremental stock-history rebuild must ignore adjusted_equity/sanity extracts."""

from __future__ import annotations

import json

import pandas as pd

from engines.acquisition import stock_history_builder as shb


def test_incremental_build_excludes_sanity_extracts(tmp_path, monkeypatch):
    adj = tmp_path / "adjusted_equity"
    (adj / "2026").mkdir(parents=True)
    (adj / "sanity").mkdir(parents=True)
    out = tmp_path / "stock_history"
    out.mkdir()
    (out / "manifest.json").write_text(
        json.dumps({"last_processed_date": "2026-01-01", "symbol_count": 0}),
        encoding="utf-8",
    )

    good = {
        "SYMBOL": "AAA", "SERIES": "EQ", "OPEN_PRICE": 100.0, "HIGH_PRICE": 102.0,
        "LOW_PRICE": 99.0, "CLOSE_PRICE": 101.0, "PREV_CLOSE": 100.0,
        "TTL_TRD_QNTY": 1000, "TURNOVER_LACS": 10.1, "NO_OF_TRADES": 12,
        "ISIN": "INE000A01000", "TRADE_DATE": "2026-01-02",
    }
    pd.DataFrame([good]).to_csv(adj / "2026" / "bhavcopy_20260102.csv", index=False)

    # Sanity extract for the same date carries raw/unadjusted values.  Its
    # filename has no parseable date (``*_sanity``), so if it were included in
    # the incremental scan it would be selected by mtime and, sorting after
    # the year directory, override the adjusted row via keep="last".
    bad = dict(good, CLOSE_PRICE=9999.0, PREV_CLOSE=0.0)
    pd.DataFrame([bad]).to_csv(adj / "sanity" / "bhavcopy_20260102_sanity.csv", index=False)

    monkeypatch.setattr(shb, "BHAVCOPY_DIR", adj)
    monkeypatch.setattr(shb, "OUTPUT_DIR", out)
    monkeypatch.setattr(shb, "MANIFEST", out / "manifest.json")
    monkeypatch.setattr(shb, "CA_LOOKUP", {})

    assert shb.StockHistoryBuilder(full_rebuild=False).run() is True

    df = pd.read_parquet(out / "AAA.parquet")
    assert len(df) == 1
    assert float(df.iloc[0]["close"]) == 101.0
    assert df.iloc[0]["isin"] == "INE000A01000"
    assert float(df.iloc[0]["turnover"]) == 10.1
    assert float(df.iloc[0]["trades"]) == 12
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["last_processed_date"] == "2026-01-02"
    assert manifest["symbol_count"] == 1


def test_builder_keeps_reit_and_invit_series_but_not_sme(tmp_path, monkeypatch):
    adj = tmp_path / "adjusted_equity"
    (adj / "2026").mkdir(parents=True)
    out = tmp_path / "stock_history"
    out.mkdir()
    (out / "manifest.json").write_text(
        json.dumps({"last_processed_date": "2026-01-01", "symbol_count": 0}),
        encoding="utf-8",
    )

    base = {
        "OPEN_PRICE": 100.0, "HIGH_PRICE": 102.0, "LOW_PRICE": 99.0,
        "CLOSE_PRICE": 101.0, "PREV_CLOSE": 100.0, "TTL_TRD_QNTY": 1000,
        "TURNOVER_LACS": 10.1, "NO_OF_TRADES": 12, "TRADE_DATE": "2026-01-02",
    }
    rows = [
        dict(base, SYMBOL="BIRET", SERIES="RR", ISIN="INE0BIRET001"),
        dict(base, SYMBOL="INDIGRID", SERIES="IV", ISIN="INE0INDIG001"),
        dict(base, SYMBOL="SME1", SERIES="SM", ISIN="INE0SME00001"),
    ]
    pd.DataFrame(rows).to_csv(adj / "2026" / "bhavcopy_20260102.csv", index=False)

    monkeypatch.setattr(shb, "BHAVCOPY_DIR", adj)
    monkeypatch.setattr(shb, "OUTPUT_DIR", out)
    monkeypatch.setattr(shb, "MANIFEST", out / "manifest.json")
    monkeypatch.setattr(shb, "CA_LOOKUP", {})

    assert shb.StockHistoryBuilder(full_rebuild=False).run() is True
    assert (out / "BIRET.parquet").exists()
    assert (out / "INDIGRID.parquet").exists()
    assert not (out / "SME1.parquet").exists()
    assert float(pd.read_parquet(out / "BIRET.parquet").iloc[0]["close"]) == 101.0
