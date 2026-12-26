"""Pre-plot data checkpoint tests (bulk/block, delivery, FPI, NIFTY, bhavcopy)."""

from __future__ import annotations

import pandas as pd

from engines.common import data_checkpoints as dc


def _local_deals():
    return pd.DataFrame([
        {"date": "2026-12-24", "symbol": "AAA", "deal_type": "BULK", "client_name": "SOME FUND", "direction": "BUY", "qty": 1000.0, "price": 50.0, "value_cr": 0.005},
        {"date": "2026-12-24", "symbol": "BBB", "deal_type": "BLOCK", "client_name": "GOLDMAN SACHS", "direction": "SELL", "qty": 2000.0, "price": 120.0, "value_cr": 0.024},
    ])


def _raw_nse_bulk():
    return pd.DataFrame([
        {"Date": "24-DEC-2026", "Symbol": "AAA", "SecurityName": "Alpha", "ClientName": "SOME FUND", "Buy/Sell": "BUY", "QuantityTraded": "1,000", "TradePrice/Wght.Avg.Price": "50.00"},
    ])


def _raw_nse_block():
    return pd.DataFrame([
        {"Date": "24-DEC-2026", "Symbol": "BBB", "SecurityName": "Beta", "ClientName": "GOLDMAN SACHS", "Buy/Sell": "SELL", "QuantityTraded": "2,000", "TradePrice/Wght.Avg.Price": "120.00"},
    ])


def test_bulk_block_parity_passes_on_exact_nse_match():
    cp = dc.compare_bulk_block(_local_deals(), _raw_nse_bulk(), _raw_nse_block(), ["2026-12-24"])
    assert cp["status"] == "PASS"
    assert cp["details"]["local_rows"] == cp["details"]["nse_rows"] == 2
    assert cp["details"]["local_value_cr"] == cp["details"]["nse_value_cr"]


def test_bulk_block_parity_fails_on_tampered_row():
    local = _local_deals()
    local.loc[0, "qty"] = 999.0
    cp = dc.compare_bulk_block(local, _raw_nse_bulk(), _raw_nse_block(), ["2026-12-24"])
    assert cp["status"] == "FAIL"
    assert cp["details"]["missing_in_nse"] == 1 and cp["details"]["extra_in_nse"] == 1


def test_delivery_parity_exact_and_mismatch():
    local = pd.DataFrame([
        {"SYMBOL": "AAA", "SERIES": "EQ", "CLOSE_PRICE": 100.5, "TTL_TRD_QNTY": 1000},
        {"SYMBOL": "BBB", "SERIES": "BE", "CLOSE_PRICE": 10.0, "TTL_TRD_QNTY": 5},
    ])
    nse = pd.DataFrame([
        {"SYMBOL": "AAA", "SERIES": "EQ", "CLOSE_PRICE": "100.50", "TTL_TRD_QNTY": "1,000"},
        {"SYMBOL": "BBB", "SERIES": "BE", "CLOSE_PRICE": "10.00", "TTL_TRD_QNTY": "5"},
    ])
    ok = dc.compare_delivery(local, nse, "2026-12-24")
    assert ok["status"] == "PASS" and ok["details"]["local_eq"] == 1

    bad_nse = nse.copy()
    bad_nse.loc[0, "TTL_TRD_QNTY"] = "1,001"
    bad = dc.compare_delivery(local, bad_nse, "2026-12-24")
    assert bad["status"] == "FAIL" and bad["details"]["volume_mismatches"] == 1


def test_fpi_checkpoint_compares_latest_published_fortnight():
    fpi_df = pd.DataFrame({"date": ["2026-06-30", "2026-12-15"], "auc_equity_crore": [1, 2]})
    reports = {"2026-06-30": "u1", "2026-12-15": "u2", "2026-12-31": "future"}
    ok = dc.fpi_checkpoint(fpi_df, reports, ["2012-12-31"], today="2026-12-26")
    assert ok["status"] == "PASS"
    assert ok["details"]["nsdl_latest_published"] == "2026-12-15"

    stale = dc.fpi_checkpoint(fpi_df[fpi_df["date"] == "2026-06-30"], reports, [], today="2026-12-26")
    assert stale["status"] == "FAIL"


def test_nifty_parity_and_bhavcopy_schema_checks(tmp_path):
    cache = pd.DataFrame([{"date": "2026-12-23", "close": 25526.0}, {"date": "2026-12-24", "close": 25280.4}])
    official = [{"date": "2026-12-24", "close": 25280.4}]
    ok = dc.nifty_parity_check(cache, official)
    assert ok["status"] == "PASS"
    bad = dc.nifty_parity_check(cache, [{"date": "2026-12-24", "close": 25200.0}])
    assert bad["status"] == "FAIL"
    assert dc.nifty_parity_check(cache, [])["status"] == "WARN"

    compact = tmp_path / "bhavcopy_compact.csv"
    pd.DataFrame(columns=["SYMBOL", "SERIES", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY", "TRADE_DATE"]).to_csv(compact, index=False)
    assert dc.bhavcopy_schema_check(compact)["status"] == "WARN"

    full = tmp_path / "bhavcopy_full.csv"
    cols = ["SYMBOL", "SERIES", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY", "TRADE_DATE",
            "PREV_CLOSE", "TURNOVER_LACS", "NO_OF_TRADES", "DELIV_QTY", "DELIV_PER", "ISIN"]
    pd.DataFrame(columns=cols).to_csv(full, index=False)
    assert dc.bhavcopy_schema_check(full)["status"] == "PASS"

    broken = tmp_path / "bhavcopy_broken.csv"
    pd.DataFrame(columns=["SYMBOL", "CLOSE_PRICE"]).to_csv(broken, index=False)
    assert dc.bhavcopy_schema_check(broken)["status"] == "FAIL"
