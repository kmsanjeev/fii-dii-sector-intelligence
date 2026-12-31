from __future__ import annotations

import asyncio
from datetime import date

import pandas as pd

from engines.acquisition import nse_fno_acquisition_engine as fno


def _setup(tmp_path, monkeypatch):
    raw = tmp_path / "fno"
    (raw / "2026").mkdir(parents=True)
    monkeypatch.setattr(fno, "FNO_ROOT", raw)
    monkeypatch.setattr(fno, "VALIDATION_CACHE_FILE", tmp_path / "cache" / "fno_validation_cache.json")
    monkeypatch.setattr(fno, "_VALIDATION_CACHE", None)
    return raw


def test_existing_valid_raw_fno_is_skipped_even_with_force(tmp_path, monkeypatch):
    raw = _setup(tmp_path, monkeypatch)
    path = raw / "2026" / "fo_20260102.csv"
    original = ("INSTRUMENT,SYMBOL,CLOSE\n" + "FUT,AAA,100\n" * 5).encode()
    path.write_bytes(original)

    async def _should_not_fetch(*args, **kwargs):
        raise AssertionError("must not fetch when raw file exists")

    monkeypatch.setattr(fno, "fetch_from_nselib", _should_not_fetch)
    result = asyncio.run(fno.process_day(
        asyncio.Semaphore(1), None, date(2026, 1, 2), force=True
    ))
    assert result == "SKIPPED"
    assert path.read_bytes() == original


def test_corrupt_existing_fno_is_not_deleted(tmp_path, monkeypatch):
    raw = _setup(tmp_path, monkeypatch)
    path = raw / "2026" / "fo_20260102.csv"
    original = b"corrupt"
    path.write_bytes(original)

    async def _should_not_fetch(*args, **kwargs):
        raise AssertionError("must not fetch when corrupt raw file exists")

    monkeypatch.setattr(fno, "fetch_from_nselib", _should_not_fetch)
    result = asyncio.run(fno.process_day(
        asyncio.Semaphore(1), None, date(2026, 1, 2), force=False
    ))
    assert result == "FAILED"
    assert path.exists() and path.read_bytes() == original


def test_new_fno_download_writes_atomically(tmp_path, monkeypatch):
    raw = _setup(tmp_path, monkeypatch)

    def _fetch(trade_date):
        return pd.DataFrame({"INSTRUMENT": ["FUT"], "SYMBOL": ["AAA"], "CLOSE": [100.0]})

    monkeypatch.setattr(fno, "fetch_from_nselib", _fetch)
    result = asyncio.run(fno.process_day(
        asyncio.Semaphore(1), None, date(2026, 1, 2), force=False
    ))
    assert result == "DOWNLOADED"
    path = raw / "2026" / "fo_20260102.csv"
    assert path.exists()
    assert list(pd.read_csv(path)["SYMBOL"]) == ["AAA"]
    assert list(path.parent.glob("*.tmp")) == []


def test_recovery_queue_is_written_atomically(tmp_path, monkeypatch):
    recovery = tmp_path / "reports" / "fno_recovery_queue.csv"
    monkeypatch.setattr(fno, "RECOVERY_FILE", recovery)
    fno._write_recovery_queue([date(2026, 1, 3), date(2026, 1, 2)])
    df = pd.read_csv(recovery)
    assert list(df["TRADE_DATE"]) == ["2026-01-02", "2026-01-03"]
    assert set(df["STATUS"]) == {"FAILED"}
    assert list(recovery.parent.glob("*.tmp")) == []


def test_fno_derived_paths_outside_raw_tree():
    raw = str(fno.FNO_ROOT.resolve())
    for path in (fno.REGISTRY_FILE, fno.COVERAGE_FILE, fno.RECOVERY_FILE,
                 fno.UNAVAILABLE_FILE, fno.VALIDATION_CACHE_FILE):
        assert not str(path.resolve()).startswith(raw), f"{path} should be outside raw fno dir"
