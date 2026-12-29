"""Bulk/block engine: gap-aware NSE range fetch and honest participant labels."""

from __future__ import annotations

import pandas as pd

from engines.corporate import block_bulk_deal_engine as bb


def test_classifier_fallback_is_unclassified_not_retail():
    assert bb._classify_client("GOLDMAN SACHS (SINGAPORE) PTE") == "FII"
    assert bb._classify_client("HDFC MUTUAL FUND") == "MF"
    assert bb._classify_client("LIC OF INDIA") == "INSURANCE"
    # Corporates previously fell into RETAIL; they must stay UNCLASSIFIED.
    assert bb._classify_client("POONAWALLA AVIATION PRIVATE LIMITED") == "UNCLASSIFIED"
    assert bb._classify_client("SERUM INSTITUTE OF INDIA PRIVATE LIMITED") == "UNCLASSIFIED"


def test_download_with_retry_requests_explicit_date_range(monkeypatch):
    calls = []

    def fake_func(from_date=None, to_date=None, period=None):
        calls.append((from_date, to_date, period))
        return pd.DataFrame([{"Date": "24-DEC-2026", "Symbol": "AAA", "ClientName": "X", "Buy/Sell": "BUY",
                              "QuantityTraded": "10", "TradePrice/Wght.Avg.Price": "5"}])

    monkeypatch.setattr(bb.time, "sleep", lambda *_: None)
    engine = bb.BlockBulkDealEngine()
    out = engine._download_with_retry(fake_func, "BULK", "21-08-2026", "26-12-2026")
    # Range is split into NSE-friendly <=30-day windows.
    assert len(calls) == 5
    assert calls[0] == ("21-08-2026", "19-09-2026", None)
    assert calls[-1][1] == "26-12-2026"
    assert len(out) == 5


def test_backfill_start_date_detects_middle_gaps():
    from datetime import date
    today = date(2026, 12, 26)
    cal = [date(2026, 8, 20), date(2026, 9, 22), date(2026, 12, 24)]
    # Existing history has Aug 20 and Dec 24 but is missing Sep 22 -> start 3 days before gap.
    assert bb.BlockBulkDealEngine._backfill_start_date(
        ["2026-08-20", "2026-12-24"], today, calendar_dates=cal
    ) == date(2026, 9, 19)
    # No gaps -> only recent 3-day overlap is refetched.
    assert bb.BlockBulkDealEngine._backfill_start_date(
        ["2026-08-20", "2026-09-22", "2026-12-24"], today, calendar_dates=cal
    ) == date(2026, 12, 21)
    # Empty history -> 190-day fallback.
    assert bb.BlockBulkDealEngine._backfill_start_date([], today, calendar_dates=[]) == date(2026, 6, 19)


def test_run_backfills_range_and_relabels_legacy_retail_rows(tmp_path, monkeypatch):
    deals = tmp_path / "block_bulk_deals.csv"
    signals = tmp_path / "institutional_deal_signals.csv"
    records = tmp_path / "deal_records.csv"
    recovery = tmp_path / "corporate_recovery_queue.csv"
    # Pre-existing history ends at 2026-08-20 with an old RETAIL-labelled corporate row.
    pd.DataFrame([{
        "date": "2026-08-20", "symbol": "AAA", "company": "Alpha", "deal_type": "BULK",
        "client_name": "POONAWALLA AVIATION PRIVATE LIMITED", "participant": "RETAIL", "direction": "BUY",
        "qty": 100.0, "price": 10.0, "value_cr": 0.0001, "seq_id": 0,
    }]).to_csv(deals, index=False)

    monkeypatch.setattr(bb, "DEALS_HISTORY", deals)
    monkeypatch.setattr(bb, "SIGNALS_OUTPUT", signals)
    monkeypatch.setattr(bb, "RECORDS_OUTPUT", records)
    monkeypatch.setattr(bb, "RECOVERY_QUEUE", recovery)
    monkeypatch.setattr(bb.time, "sleep", lambda *_: None)
    monkeypatch.setattr(
        bb.BlockBulkDealEngine, "_trading_calendar_dates",
        staticmethod(lambda today, lookback_days=190: [pd.Timestamp("2026-08-20").date(), pd.Timestamp("2026-09-22").date()]),
    )

    captured = {"bulk": [], "block": []}

    def fake_bulk(from_date=None, to_date=None, period=None):
        captured["bulk"].append((from_date, to_date))
        if from_date != "17-08-2026":
            return pd.DataFrame()
        return pd.DataFrame([
            {"Date": "22-SEP-2026", "Symbol": "BBB", "SecurityName": "Beta", "ClientName": "SOME CORP PRIVATE LIMITED",
             "Buy/Sell": "SELL", "QuantityTraded": "500", "TradePrice/Wght.Avg.Price": "20"},
        ])

    def fake_block(from_date=None, to_date=None, period=None):
        captured["block"].append((from_date, to_date))
        if from_date != "17-08-2026":
            return pd.DataFrame()
        return pd.DataFrame([
            {"Date": "23-SEP-2026", "Symbol": "CCC", "SecurityName": "Gamma", "ClientName": "GOLDMAN SACHS",
             "Buy/Sell": "BUY", "QuantityTraded": "100", "TradePrice/Wght.Avg.Price": "50"},
        ])

    import nselib.capital_market as cm
    monkeypatch.setattr(cm, "bulk_deal_data", fake_bulk)
    monkeypatch.setattr(cm, "block_deals_data", fake_block)

    ok = bb.BlockBulkDealEngine().run()
    assert ok is True
    # Explicit range starts before the last stored date (2026-08-20) because
    # Sep 22 is missing from history, so the missed Sep-Oct sessions are backfilled.
    assert captured["bulk"][0][0] == "17-08-2026"
    assert captured["block"][0][0] == "17-08-2026"
    out = pd.read_csv(deals)
    assert len(out) == 3
    by_sym = out.set_index("symbol")
    assert by_sym.loc["AAA", "participant"] == "UNCLASSIFIED"  # legacy label migrated
    assert by_sym.loc["BBB", "participant"] == "UNCLASSIFIED"
    assert by_sym.loc["CCC", "participant"] == "FII"
    assert sorted(out["seq_id"].tolist()) == [0, 1, 2]
    assert out["date"].tolist() == sorted(out["date"].tolist())
    assert signals.exists()
