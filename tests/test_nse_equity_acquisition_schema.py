"""Raw bhavcopy schema must preserve full UDiFF fields (no silent column drop)."""

from __future__ import annotations

import pandas as pd
import pytest

from engines.acquisition import nse_equity_acquisition_engine as acq


def test_enforce_schema_preserves_optional_udiff_columns():
    df = pd.DataFrame([{
        "SYMBOL": "AAA", "SERIES": "EQ", "OPEN": 10, "HIGH": 11, "LOW": 9, "CLOSE": 10.5,
        "TOTTRDQTY": 1000, "PREVCLOSE": 10.0, "TOTTRDVAL": 10500, "TOTALTRADES": 50,
        "DELIV_QTY": 600, "DELIV_PER": 60.0, "TIMESTAMP": "24-Dec-2026", "ISIN": "INE000A01000",
    }])
    out = acq.enforce_schema(df)
    cols = list(out.columns)
    for c in ("SYMBOL", "SERIES", "CLOSE_PRICE", "TTL_TRD_QNTY", "TRADE_DATE",
              "PREV_CLOSE", "TURNOVER_LACS", "NO_OF_TRADES", "DELIV_QTY", "DELIV_PER", "ISIN"):
        assert c in cols
    assert "OPEN" not in cols and "TOTTRDVAL" not in cols  # renamed, not duplicated
    assert out.loc[0, "TURNOVER_LACS"] == 10500


def test_enforce_schema_still_rejects_missing_required_columns():
    df = pd.DataFrame([{"SYMBOL": "AAA", "SERIES": "EQ", "CLOSE_PRICE": 10.0}])
    with pytest.raises(ValueError, match="Missing columns"):
        acq.enforce_schema(df)


def test_merge_full_bhavcopy_combines_udiff_isin_and_legacy_delivery():
    from datetime import date

    udiff = pd.DataFrame([
        {
            "TradDt": "2026-12-24", "TckrSymb": "AAA", "SctySrs": "EQ",
            "ISIN": "INE000A01000", "OpnPric": 100.0, "HghPric": 102.0, "LwPric": 99.0,
            "ClsPric": 101.0, "LastPric": 100.5, "PrvsClsgPric": 98.0,
            "TtlTradgVol": 1000, "TtlTrfVal": 101000.0, "TtlNbOfTxsExctd": 12,
        },
        {
            "TradDt": "2026-12-24", "TckrSymb": "SME1", "SctySrs": "SM",
            "ISIN": "INE000A01001", "OpnPric": 10.0, "HghPric": 11.0, "LwPric": 9.5,
            "ClsPric": 10.5, "LastPric": 10.5, "PrvsClsgPric": 10.0,
            "TtlTradgVol": 500, "TtlTrfVal": 5250.0, "TtlNbOfTxsExctd": 3,
        },
    ])
    legacy = pd.DataFrame([
        {
            "SYMBOL": "AAA", "SERIES": "EQ", "DATE1": "24-Dec-2026", "PREV_CLOSE": 98.0,
            "OPEN_PRICE": 100.0, "HIGH_PRICE": 102.0, "LOW_PRICE": 99.0, "LAST_PRICE": 100.5,
            "CLOSE_PRICE": 101.0, "AVG_PRICE": 100.2, "TTL_TRD_QNTY": 1000,
            "TURNOVER_LACS": 10.1, "NO_OF_TRADES": 12, "DELIV_QTY": "700", "DELIV_PER": "70.0",
        },
    ])
    out = acq._merge_full_bhavcopy(udiff, legacy, date(2026, 12, 24))
    cols = list(out.columns)
    for c in ("SYMBOL", "SERIES", "CLOSE_PRICE", "TRADE_DATE", "PREV_CLOSE", "TURNOVER_LACS",
              "NO_OF_TRADES", "DELIV_QTY", "DELIV_PER", "ISIN"):
        assert c in cols
    assert list(out["SYMBOL"]) == ["AAA"]  # SM series filtered out
    row = out.iloc[0]
    # (RR/IV retention is covered in test_prepare_keeps_reit_and_invit_series.)
    assert row["ISIN"] == "INE000A01000"
    assert row["TURNOVER_LACS"] == 10.1
    assert row["DELIV_QTY"] == 700 and row["DELIV_PER"] == 70.0
    assert row["NO_OF_TRADES"] == 12 and row["PREV_CLOSE"] == 98.0


def test_prepare_keeps_reit_and_invit_series():
    from datetime import date

    legacy = pd.DataFrame([
        {"SYMBOL": "AAA", "SERIES": "EQ", "DATE1": "24-Dec-2026", "PREV_CLOSE": 98.0,
         "OPEN_PRICE": 100.0, "HIGH_PRICE": 102.0, "LOW_PRICE": 99.0, "LAST_PRICE": 100.5,
         "CLOSE_PRICE": 101.0, "AVG_PRICE": 100.2, "TTL_TRD_QNTY": 1000,
         "TURNOVER_LACS": 10.1, "NO_OF_TRADES": 12, "DELIV_QTY": "700", "DELIV_PER": "70.0"},
        {"SYMBOL": "BIRET", "SERIES": "RR", "DATE1": "24-Dec-2026", "PREV_CLOSE": 316.0,
         "OPEN_PRICE": 316.3, "HIGH_PRICE": 319.0, "LOW_PRICE": 315.0, "LAST_PRICE": 317.01,
         "CLOSE_PRICE": 317.48, "AVG_PRICE": 317.41, "TTL_TRD_QNTY": 687738,
         "TURNOVER_LACS": 2182.94, "NO_OF_TRADES": 8471, "DELIV_QTY": "617721", "DELIV_PER": "89.82"},
        {"SYMBOL": "INDIGRID", "SERIES": "IV", "DATE1": "24-Dec-2026", "PREV_CLOSE": 163.0,
         "OPEN_PRICE": 163.0, "HIGH_PRICE": 164.0, "LOW_PRICE": 162.5, "LAST_PRICE": 163.9,
         "CLOSE_PRICE": 163.93, "AVG_PRICE": 163.5, "TTL_TRD_QNTY": 391068,
         "TURNOVER_LACS": 639.2, "NO_OF_TRADES": 5000, "DELIV_QTY": "300000", "DELIV_PER": "76.7"},
        {"SYMBOL": "SME1", "SERIES": "SM", "DATE1": "24-Dec-2026", "PREV_CLOSE": 10.0,
         "OPEN_PRICE": 10.0, "HIGH_PRICE": 11.0, "LOW_PRICE": 9.5, "LAST_PRICE": 10.5,
         "CLOSE_PRICE": 10.5, "AVG_PRICE": 10.2, "TTL_TRD_QNTY": 500,
         "TURNOVER_LACS": 0.5, "NO_OF_TRADES": 3, "DELIV_QTY": "100", "DELIV_PER": "20.0"},
    ])
    out = acq._merge_full_bhavcopy(None, legacy, date(2026, 12, 24))
    assert dict(zip(out["SYMBOL"], out["SERIES"])) == {
        "AAA": "EQ", "BIRET": "RR", "INDIGRID": "IV",
    }
    assert out.loc[out["SYMBOL"] == "BIRET", "CLOSE_PRICE"].iloc[0] == 317.48


def test_merge_full_bhavcopy_udiff_only_converts_turnover_to_lakhs_and_keeps_isin():
    from datetime import date

    udiff = pd.DataFrame([{
        "TradDt": "2026-12-24", "TckrSymb": "AAA", "SctySrs": "EQ",
        "ISIN": "INE000A01000", "OpnPric": 100.0, "HghPric": 102.0, "LwPric": 99.0,
        "ClsPric": 101.0, "LastPric": 100.5, "PrvsClsgPric": 98.0,
        "TtlTradgVol": 1000, "TtlTrfVal": 101000.0, "TtlNbOfTxsExctd": 12,
    }])
    out = acq._merge_full_bhavcopy(udiff, None, date(2026, 12, 24))
    row = out.iloc[0]
    assert row["ISIN"] == "INE000A01000"
    assert row["TURNOVER_LACS"] == pytest.approx(1.01)
    assert row["NO_OF_TRADES"] == 12 and row["PREV_CLOSE"] == 98.0
    assert "DELIV_QTY" not in out.columns


def test_fill_missing_isin_in_year_uses_sibling_dates_and_master(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    (raw / "2026").mkdir(parents=True)
    master = tmp_path / "master"
    master.mkdir()

    base = {
        "SYMBOL": "AAA", "SERIES": "EQ", "OPEN_PRICE": 10.0, "HIGH_PRICE": 11.0,
        "LOW_PRICE": 9.0, "CLOSE_PRICE": 10.5, "TTL_TRD_QNTY": 100,
        "TRADE_DATE": "2026-01-15", "PREV_CLOSE": 10.0, "LAST_PRICE": 10.4,
        "AVG_PRICE": 10.2, "TURNOVER_LACS": 1.0, "NO_OF_TRADES": 5,
        "DELIV_QTY": 50, "DELIV_PER": 50.0,
    }
    prev = dict(base, ISIN="INE000A01000")
    pd.DataFrame([prev]).to_csv(raw / "2026" / "bhavcopy_20260114.csv", index=False)
    missing = [dict(base, SYMBOL="AAA"), dict(base, SYMBOL="CCC")]
    pd.DataFrame(missing).to_csv(raw / "2026" / "bhavcopy_20260115.csv", index=False)

    pd.DataFrame({"SYMBOL": ["CCC"], "ISIN": ["INE000C01000"]}).to_csv(
        master / "equity_master.csv", index=False,
    )
    pd.DataFrame({
        "symbol": ["AAA", "CCC"], "isin": ["INE000A01000", "INE000C01000"],
    }).to_csv(master / "company_fundamentals_master.csv", index=False)

    overlay = tmp_path / "overlay"
    before_raw = (raw / "2026" / "bhavcopy_20260115.csv").read_bytes()

    monkeypatch.setattr(acq, "NSE_EQUITY_BHAVCOPY_DIR", raw)
    monkeypatch.setattr(acq, "EQUITY_MASTER_DIR", master)
    monkeypatch.setattr(acq, "ISIN_OVERLAY_DIR", overlay)
    monkeypatch.setattr(acq, "_ISIN_LOOKUP_CACHE", {"mtime": None, "map": {}})

    result = acq.fill_missing_isin_in_year(2026)
    assert result == {"files_fixed": 1, "rows_filled": 2}

    # Raw bhavcopy is immutable: unchanged bytes and still no ISIN column.
    assert (raw / "2026" / "bhavcopy_20260115.csv").read_bytes() == before_raw
    raw_df = pd.read_csv(raw / "2026" / "bhavcopy_20260115.csv")
    assert "ISIN" not in raw_df.columns
    assert not (raw / "2026" / "bhavcopy_20260115.parquet").exists()

    # Enriched copy lives in the derived overlay area.
    fixed = pd.read_csv(overlay / "2026" / "bhavcopy_20260115.csv", dtype={"ISIN": str})
    assert fixed.set_index("SYMBOL")["ISIN"].to_dict() == {
        "AAA": "INE000A01000", "CCC": "INE000C01000",
    }
    pq = pd.read_parquet(overlay / "2026" / "bhavcopy_20260115.parquet")
    assert pq.set_index("SYMBOL")["ISIN"].to_dict() == {
        "AAA": "INE000A01000", "CCC": "INE000C01000",
    }
    # Second pass is idempotent (identical overlay -> no rewrites).
    assert acq.fill_missing_isin_in_year(2026) == {"files_fixed": 0, "rows_filled": 0}
