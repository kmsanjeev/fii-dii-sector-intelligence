"""Delivery-history backfill engine tests."""

from __future__ import annotations

import json

import pandas as pd

from engines.acquisition.delivery_history_engine import DeliveryHistoryEngine


def _delivery_df():
    return pd.DataFrame([
        {"SYMBOL": "AAA", "SERIES": "EQ", "CLOSE_PRICE": 101.5, "TTL_TRD_QNTY": 1000, "DELIV_PER": 55.5,
         "DELIV_QTY": 555, "TURNOVER_LACS": 10.15, "DATE1": "23-Dec-2026"},
        {"SYMBOL": "BBB", "SERIES": "BE", "CLOSE_PRICE": 10.0, "TTL_TRD_QNTY": 50, "DELIV_PER": 0,
         "DELIV_QTY": 0, "TURNOVER_LACS": 0.01, "DATE1": "23-Dec-2026"},
    ])


def _raw_bhav():
    return pd.DataFrame([
        {"SYMBOL": "AAA", "SERIES": "EQ", "CLOSE_PRICE": 101.5, "TTL_TRD_QNTY": 1000},
    ])


def test_backfill_writes_missing_sessions_and_validates_against_bhavcopy(tmp_path):
    raw_dir = tmp_path / "bhav"; (raw_dir / "2026").mkdir(parents=True)
    _raw_bhav().to_csv(raw_dir / "2026" / "bhavcopy_20261223.csv", index=False)
    delivery_dir = tmp_path / "delivery"
    fetched: list[str] = []

    def fetcher(iso):
        fetched.append(iso)
        return _delivery_df()

    engine = DeliveryHistoryEngine(
        delivery_dir=delivery_dir, raw_bhavcopy_dir=raw_dir,
        calendar=["2026-12-22", "2026-12-23"], fetcher=fetcher,
        status_file=tmp_path / "status.json", api_delay=0,
    )
    summary = engine.run()
    assert summary["pending"] == 2 and summary["fetched"] == 2 and summary["validated"] == 2
    assert summary["failed"] == []
    assert (delivery_dir / "2026" / "sec_del_20261223.csv").exists()
    assert (delivery_dir / "2026" / "sec_del_20261222.csv").exists()
    assert json.loads((tmp_path / "status.json").read_text())["fetched"] == 2

    # Second run skips both existing files.
    summary2 = engine.run()
    assert summary2["pending"] == 0 and summary2["already_present"] == 2 and len(fetched) == 2


def test_backfill_rejects_bhavcopy_mismatch(tmp_path):
    raw_dir = tmp_path / "bhav"; (raw_dir / "2026").mkdir(parents=True)
    bad_raw = _raw_bhav(); bad_raw.loc[0, "CLOSE_PRICE"] = 999.0
    bad_raw.to_csv(raw_dir / "2026" / "bhavcopy_20261223.csv", index=False)
    engine = DeliveryHistoryEngine(
        delivery_dir=tmp_path / "delivery", raw_bhavcopy_dir=raw_dir,
        calendar=["2026-12-23"], fetcher=lambda iso: _delivery_df(),
        status_file=tmp_path / "status.json", api_delay=0,
    )
    summary = engine.run()
    assert summary["fetched"] == 0 and len(summary["failed"]) == 1
    assert "mismatch" in summary["failed"][0]["error"]
    assert not (tmp_path / "delivery" / "2026" / "sec_del_20261223.csv").exists()
