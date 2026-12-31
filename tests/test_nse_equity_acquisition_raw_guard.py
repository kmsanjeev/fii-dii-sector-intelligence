from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path

import pandas as pd

from engines.acquisition import nse_equity_acquisition_engine as acq


def _df() -> pd.DataFrame:
    return pd.DataFrame([{
        "SYMBOL": "AAA", "SERIES": "EQ", "OPEN_PRICE": 100.0,
        "HIGH_PRICE": 102.0, "LOW_PRICE": 99.0, "CLOSE_PRICE": 101.0,
        "TTL_TRD_QNTY": 1000, "TRADE_DATE": "2026-12-24",
    }])


def _setup(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    (raw / "2026").mkdir(parents=True)
    monkeypatch.setattr(acq, "NSE_EQUITY_BHAVCOPY_DIR", raw)
    monkeypatch.setattr(acq, "DOWNLOAD_TMP_DIR", tmp_path / "tmp")
    monkeypatch.setattr(acq, "CACHE_DIR", tmp_path / "cache")
    return raw


def test_existing_valid_raw_is_never_overwritten_even_with_force(tmp_path, monkeypatch):
    raw = _setup(tmp_path, monkeypatch)
    csv_file = raw / "2026" / "bhavcopy_20261224.csv"
    original = b"SYMBOL,SERIES\nAAA,EQ\n"
    csv_file.write_bytes(original)
    monkeypatch.setattr(acq, "is_valid_bhavcopy", lambda p: True)

    async def _should_not_fetch(*args, **kwargs):
        raise AssertionError("must not fetch when raw file exists")

    monkeypatch.setattr(acq, "fetch_from_nselib", _should_not_fetch)
    result = asyncio.run(acq.process_day(
        asyncio.Semaphore(1), None, date(2026, 12, 24), force=True
    ))
    assert result == "SKIPPED"
    assert csv_file.read_bytes() == original


def test_corrupt_existing_raw_is_not_deleted(tmp_path, monkeypatch):
    raw = _setup(tmp_path, monkeypatch)
    csv_file = raw / "2026" / "bhavcopy_20261224.csv"
    original = b"corrupt raw bytes"
    csv_file.write_bytes(original)
    monkeypatch.setattr(acq, "is_valid_bhavcopy", lambda p: False)

    async def _should_not_fetch(*args, **kwargs):
        raise AssertionError("must not fetch or replace corrupt raw file")

    monkeypatch.setattr(acq, "fetch_from_nselib", _should_not_fetch)
    result = asyncio.run(acq.process_day(
        asyncio.Semaphore(1), None, date(2026, 12, 24), force=False
    ))
    assert result == "FAILED"
    assert csv_file.exists()
    assert csv_file.read_bytes() == original


def test_new_raw_download_is_atomic_and_keeps_temp_clean(tmp_path, monkeypatch):
    raw = _setup(tmp_path, monkeypatch)

    def _fetch(trade_date):
        return _df()

    monkeypatch.setattr(acq, "fetch_from_nselib", _fetch)
    result = asyncio.run(acq.process_day(
        asyncio.Semaphore(1), None, date(2026, 12, 24), force=False
    ))
    assert result == "DOWNLOADED"
    csv_file = raw / "2026" / "bhavcopy_20261224.csv"
    pq_file = raw / "2026" / "bhavcopy_20261224.parquet"
    assert csv_file.exists()
    assert pq_file.exists()
    assert len(pd.read_csv(csv_file)) == 1
    assert list((tmp_path / "tmp").glob("*.tmp*")) == []


def test_derived_paths_live_outside_raw_tree():
    raw = str(acq.NSE_EQUITY_BHAVCOPY_DIR.resolve())
    for path in (acq.REGISTRY_FILE, acq.COVERAGE_FILE, acq.INTEGRITY_FILE,
                 acq.MISSING_DATES_FILE, acq.AVAILABLE_YEARS_FILE,
                 acq.EQUITY_VALIDATION_CACHE_FILE, acq.ISIN_OVERLAY_DIR,
                 acq.DOWNLOAD_TMP_DIR):
        resolved = str(path.resolve())
        assert not resolved.startswith(raw), f"{path} should not be inside raw bhavcopy dir"
