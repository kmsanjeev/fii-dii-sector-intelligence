from __future__ import annotations

from pathlib import Path

import pandas as pd

from engines.acquisition import nse_corporate_actions_acquisition_engine as ca


def _row(symbol, subject, exdate, isin):
    return {
        "symbol": symbol, "series": "EQ", "ind": "Test", "faceVal": 10,
        "subject": subject, "exDate": exdate, "recDate": exdate,
        "bcStartDate": None, "bcEndDate": None, "ndStartDate": None,
        "comp": "Test Ltd", "isin": isin, "ndEndDate": None,
        "caBroadcastDate": exdate,
    }


def _setup(tmp_path, monkeypatch):
    ca_dir = tmp_path / "raw_ca"
    em_dir = tmp_path / "equity_master"
    reports = tmp_path / "reports"
    ca_dir.mkdir()
    em_dir.mkdir()
    reports.mkdir()
    monkeypatch.setattr(ca, "CORPORATE_ACTIONS_DIR", ca_dir)
    monkeypatch.setattr(ca, "EQUITY_MASTER_DIR", em_dir)
    monkeypatch.setattr(ca, "REPORTS_DIR", reports)
    monkeypatch.setattr(ca, "MASTER_CSV", em_dir / "nse_corporate_actions_master.csv")
    monkeypatch.setattr(ca, "MASTER_PARQUET", em_dir / "nse_corporate_actions_master.parquet")
    monkeypatch.setattr(ca, "DERIVED_CSV", em_dir / "nse_corporate_actions_derived.csv")
    monkeypatch.setattr(ca, "DERIVED_PARQUET", em_dir / "nse_corporate_actions_derived.parquet")
    monkeypatch.setattr(ca, "ACQUISITION_LOG", reports / "corporate_actions" / "corporate_actions_acquisition_log.csv")
    return ca_dir, em_dir, reports


def test_download_year_reports_true_new_records(tmp_path, monkeypatch):
    ca_dir, em_dir, reports = _setup(tmp_path, monkeypatch)
    first = pd.DataFrame([
        _row("AAA", "Bonus 1:1", "2026-01-10", "INE000A01000"),
        _row("BBB", "Face Value Split From Rs 10 To Rs 2", "2026-02-10", "INE000B01000"),
    ])
    second = pd.DataFrame([
        _row("AAA", "Bonus 1:1", "2026-01-10", "INE000A01000"),
        _row("BBB", "Face Value Split From Rs 10 To Rs 2", "2026-02-10", "INE000B01000"),
        _row("CCC", "Dividend Rs 5", "2026-03-10", "INE000C01000"),
    ])
    frames = [first, second]
    monkeypatch.setattr(ca, "fetch_year", lambda year: frames.pop(0))

    result1 = ca.download_year(2026)
    assert result1["fetched"] == 2 and result1["new_records"] == 2
    result2 = ca.download_year(2026)
    assert result2["fetched"] == 3 and result2["new_records"] == 1

    log = pd.read_csv(ca.ACQUISITION_LOG)
    assert list(log["NEW_RECORDS"]) == [2, 1]
    assert list(log["RECORDS_FETCHED"]) == [2, 3]
    assert len(pd.read_csv(ca.MASTER_CSV)) == 3
    assert len(pd.read_csv(ca.DERIVED_CSV)) == 3
    assert list(reports.rglob("*.tmp")) == []
    assert list(em_dir.glob("*.tmp")) == []
    assert not list(ca_dir.glob("*.tmp"))


def test_download_range_rate_limits_between_years(tmp_path, monkeypatch):
    calls = []
    sleeps = []
    monkeypatch.setattr(ca, "download_year", lambda year: calls.append(year) or {"year": year})
    monkeypatch.setattr(ca.time, "sleep", lambda s: sleeps.append(s))

    results = ca.download_range(2024, 2026)

    assert calls == [2024, 2025, 2026]
    assert sleeps == [ca.CORPORATE_ACTION_RATE_LIMIT_S, ca.CORPORATE_ACTION_RATE_LIMIT_S]
    assert [r["year"] for r in results] == [2024, 2025, 2026]


def test_acquisition_log_lives_in_reports_not_raw_tree():
    assert "reports" in str(ca.ACQUISITION_LOG).replace("\\", "/").lower()
    assert "corporate_actions_acquisition_log.csv" in ca.ACQUISITION_LOG.name
