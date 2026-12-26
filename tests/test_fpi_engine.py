"""Regression tests for NSDL fortnightly sector FPI acquisition.

The NSDL FPI Monitor hosts reports under ``https://fpi.nsdl.co.in/web``.
Static filenames use abbreviated month tokens for recent reports
(``FIIInvestSector_Dec152026.html``); older reports use full month names.
The selection page dropdown is the authoritative source for both dates and
URLs, so the engine must discover options instead of hard-coding filenames.
"""

from __future__ import annotations

import gzip
from datetime import date
from pathlib import Path

import pandas as pd

from engines.fpi import sector_fpi_engine as fpi

FIXTURES = Path(__file__).parent / "fixtures" / "fpi"


def _read_gz(name: str) -> str:
    with gzip.open(FIXTURES / name, "rt", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def test_selection_options_expose_authoritative_recent_filenames():
    html = _read_gz("nsdl_selection_20261226.html.gz")
    reports = fpi.parse_nsdl_selection_options(html)

    assert len(reports) >= 333
    assert max(reports) == "2026-12-15"
    assert reports["2026-12-15"] == (
        "https://fpi.nsdl.co.in/web/StaticReports/"
        "Fortnightly_Sector_wise_FII_Investment_Data/FIIInvestSector_Dec152026.html"
    )
    assert reports["2026-06-30"].endswith("/FIIInvestSector_June302026.html")
    # Every date previously stuck in the recovery queue is published by NSDL.
    for probe in (
        "2024-08-15", "2025-04-30", "2026-03-15", "2026-04-15",
        "2026-07-15", "2026-09-15", "2026-12-15",
    ):
        assert probe in reports
    # The page is hosted on fpi.nsdl.co.in, never www.
    assert all(url.startswith("https://fpi.nsdl.co.in/web/") for url in reports.values())


def test_parse_real_nsdl_dec_2026_report():
    html = _read_gz("nsdl_FIIInvestSector_Dec152026.html.gz")
    rows = fpi.parse_fpi_table(html)
    df = pd.DataFrame(rows)

    assert len(df) == 23
    assert int(df["auc_equity_crore"].sum()) == 7_403_363
    assert int(df["net_inv_equity_crore"].sum()) == 94_197
    assert df["sector_raw"].nunique() == 23
    assert df["sector_raw"].map(fpi.normalize_sector).notna().all()


def test_parser_reproduces_existing_june_2026_totals():
    html = _read_gz("nsdl_FIIInvestSector_June302026.html.gz")
    df = pd.DataFrame(fpi.parse_fpi_table(html))

    assert len(df) == 23
    assert int(df["auc_equity_crore"].sum()) == 6_864_934
    assert int(df["net_inv_equity_crore"].sum()) == -49_339


def test_waf_rejection_and_short_bodies_are_never_treated_as_data():
    waf = "<html><head><title>Request Rejected</title></head><body>Your support ID is: 123</body></html>"
    assert fpi._is_waf_rejection(waf)
    assert fpi.parse_nsdl_selection_options(waf) == {}


def test_fetch_date_prefers_discovered_nsdl_url(monkeypatch):
    html = _read_gz("nsdl_FIIInvestSector_Dec152026.html.gz")
    discovered = "https://fpi.nsdl.co.in/web/StaticReports/Fortnightly_Sector_wise_FII_Investment_Data/FIIInvestSector_Dec152026.html"
    calls: list[str] = []

    def fake_fetch(url, referer, session=None):
        calls.append(url)
        return html if url == discovered else None

    monkeypatch.setattr(fpi, "_fetch", fake_fetch)
    engine = fpi.SectorFPIEngine()
    rows, source = engine._fetch_date(
        date(2026, 12, 15),
        session=object(),
        nsdl_reports={"2026-12-15": discovered},
    )

    assert source == "NSDL"
    assert len(rows) == 23
    assert calls[0] == discovered


def test_run_uses_discovery_and_clears_resolved_recovery_dates(tmp_path, monkeypatch):
    out_file = tmp_path / "sector_fpi_fortnightly.csv"
    rec_file = tmp_path / "fpi_recovery_queue.csv"
    pd.DataFrame({"date": ["2026-12-15"]}).to_csv(rec_file, index=False)

    monkeypatch.setattr(fpi, "OUTPUT_FILE", out_file)
    monkeypatch.setattr(fpi, "RECOVERY_FILE", rec_file)
    monkeypatch.setattr(fpi.time, "sleep", lambda *_: None)
    monkeypatch.setattr(fpi, "generate_fortnightly_dates", lambda *_: [date(2026, 12, 15)])
    monkeypatch.setattr(
        fpi,
        "discover_nsdl_reports",
        lambda session=None: {"2026-12-15": "https://fpi.nsdl.co.in/web/StaticReports/x.html"},
    )

    def fake_fetch_date(self, d, *, session=None, nsdl_reports=None):
        assert d == date(2026, 12, 15)
        assert "2026-12-15" in (nsdl_reports or {})
        return (
            [{"sector_raw": "Information Technology", "auc_equity_crore": 460864.0, "net_inv_equity_crore": 10449.0}],
            "NSDL",
        )

    monkeypatch.setattr(fpi.SectorFPIEngine, "_fetch_date", fake_fetch_date)
    engine = fpi.SectorFPIEngine()
    assert engine.run() is True

    saved = pd.read_csv(out_file)
    assert saved["date"].astype(str).tolist() == ["2026-12-15"]
    assert saved["source"].tolist() == ["NSDL"]
    remaining = pd.read_csv(rec_file)
    assert remaining.empty
