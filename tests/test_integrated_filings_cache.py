from __future__ import annotations


def test_integrated_filings_reuses_cached_xbrl_rows(monkeypatch) -> None:
    from engines.fundamentals import integrated_filings as module

    job = {
        "symbol": "TEST",
        "qe_date": "2026-09-30",
        "basis": "Consolidated",
        "filing_date": "2026-10-15",
        "xbrl": "https://example.invalid/test.xml",
    }
    cached = [{
        "symbol": "TEST",
        "date_end": "2026-09-30",
        "standalone_or_consolidated": "Consolidated",
        "filing_date": "2026-10-15",
        "xbrl_url": "https://example.invalid/test.xml",
        "window_label": "Q2FY27",
        "revenue_cr": 100.0,
        "net_profit_cr": 10.0,
        "source": "nse_integrated_xbrl",
    }]
    monkeypatch.setattr(module, "create_session", lambda origin: object())
    monkeypatch.setattr(module, "_fetch_window_metadata", lambda session, f, t: [{"meta": 1}])
    monkeypatch.setattr(module, "_select_primary_filings", lambda rows, symbols: ([job], {}))
    monkeypatch.setattr(module, "_load_face_values", lambda: {})

    def fail_if_parsed(*args, **kwargs):
        raise AssertionError("cached XBRL row should not be re-downloaded/parsed")

    monkeypatch.setattr(module, "fetch_xml", fail_if_parsed)

    rows = module.fetch_integrated_rows(
        [{"from_date": "01-10-2026", "to_date": "31-12-2026", "window_label": "Q2FY27"}],
        cached_rows=cached,
    )
    assert len(rows) == 1
    assert rows[0]["symbol"] == "TEST"
    assert rows[0]["revenue_cr"] == 100.0
