from __future__ import annotations

from pathlib import Path

import pandas as pd

from engines.analytics import price_adjustment_engine as eng


def test_atomic_csv_and_parquet_leave_no_temp_files(tmp_path):
    df = pd.DataFrame({"SYMBOL": ["AAA", "BBB"], "CLOSE_PRICE": [10.5, 20.0]})
    csv_path = tmp_path / "nested" / "out.csv"
    pq_path = tmp_path / "nested" / "out.parquet"

    eng._atomic_write_csv(df, csv_path)
    eng._atomic_write_parquet(df, pq_path)

    assert pd.read_csv(csv_path).to_dict(orient="list") == df.to_dict(orient="list")
    assert pd.read_parquet(pq_path).to_dict(orient="list") == df.to_dict(orient="list")
    leftovers = [p.name for p in csv_path.parent.iterdir() if ".tmp" in p.name]
    assert leftovers == []


def test_adjust_year_propagates_force_flag(monkeypatch):
    monkeypatch.setattr(eng, "get_year_files", lambda year: [Path("raw.csv")])
    captured = []

    def fake_adjust(raw_file, lookup, force=False):
        captured.append(force)
        return "adjusted"

    monkeypatch.setattr(eng, "adjust_bhavcopy_file", fake_adjust)
    result = eng.adjust_year(2026, pd.DataFrame(), workers=1, force=True)
    assert result == {"year": 2026, "adjusted": 1, "skipped": 0, "errors": 0}
    assert captured == [True]

    captured.clear()
    result = eng.adjust_year(2026, pd.DataFrame(), workers=1, force=False)
    assert captured == [False]


def test_full_rebuild_recomputes_without_deleting_directories(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    (raw / "2026").mkdir(parents=True)
    adjusted = tmp_path / "adjusted"
    sanity = adjusted / "sanity"
    sanity.mkdir(parents=True)
    sentinel = sanity / "keep_me.csv"
    sentinel.write_text("keep", encoding="utf-8")
    report = adjusted / "adjusted_equity_validation.csv"
    report.write_text("keep", encoding="utf-8")

    monkeypatch.setattr(eng, "NSE_EQUITY_BHAVCOPY_DIR", raw)
    monkeypatch.setattr(eng, "ADJUSTED_EQUITY_DIR", adjusted)
    monkeypatch.setattr(eng, "SANITY_DIR", sanity)
    monkeypatch.setattr(eng, "build_adjustment_lookup", lambda: pd.DataFrame())
    monkeypatch.setattr(eng, "validate_adjusted_storage", lambda: pd.DataFrame())

    calls = []

    def fake_adjust_year(year, lookup, workers=1, force=False):
        calls.append((year, force))
        return {"year": year, "adjusted": 0, "skipped": 0, "errors": 0}

    monkeypatch.setattr(eng, "adjust_year", fake_adjust_year)

    result = eng.adjust_all(full_rebuild=True)

    assert result == [{"year": 2026, "adjusted": 0, "skipped": 0, "errors": 0}]
    assert calls == [(2026, True)]
    assert sentinel.read_text(encoding="utf-8") == "keep"
    assert report.read_text(encoding="utf-8") == "keep"
