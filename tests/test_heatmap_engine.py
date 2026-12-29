"""Tests for the evidence-first market heat-map snapshot engine."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

import engines.analytics.heatmap_engine as heatmap_engine
from engines.analytics.heatmap_engine import HeatmapEngine, UNCLASSIFIED_LABEL


def _dates(n: int = 45) -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-10-01", periods=n)]


def _write_stock(stock_dir: Path, symbol: str, dates: list[str], closes: list[float],
                 volumes: list[float] | None = None, ca: dict[str, str] | None = None) -> None:
    volumes = volumes or [1_000_000.0] * len(dates)
    rows = []
    for i, (d, c) in enumerate(zip(dates, closes)):
        rows.append({
            "date": d, "open": c * 0.99, "high": c * 1.01, "low": c * 0.98, "close": c,
            "volume": volumes[i], "ca_info": (ca or {}).get(d, ""),
        })
    pd.DataFrame(rows).to_parquet(stock_dir / f"{symbol}.parquet", index=False)


def _build(tmp_path: Path):
    dates = _dates()
    stock_dir = tmp_path / "stocks"; stock_dir.mkdir()
    n = len(dates)
    # AUTO: AAA + BBB; IT: CCC + DDD; OTHER: EEE + GAP; ETF: NIFTYBEES (excluded)
    _write_stock(stock_dir, "AAA", dates, [100 + i for i in range(n)], [2_000_000.0] * n)
    _write_stock(stock_dir, "BBB", dates, [200 - i * 0.5 for i in range(n)], [1_000_000.0] * n)
    _write_stock(stock_dir, "CCC", dates, [50 * (1.02 ** i) for i in range(n)], [3_000_000.0] * n)
    _write_stock(stock_dir, "DDD", dates, [80 + (i % 3) for i in range(n)], [500_000.0] * n)
    _write_stock(stock_dir, "EEE", dates, [10.0] * n, [100_000.0] * n, ca={dates[-2]: "Bonus 1:1"})
    # Relisted-style gap: old 2014 row + only newest row; must never bridge the gap.
    gap = pd.DataFrame([
        {"date": "2014-12-26", "open": 14, "high": 15, "low": 13, "close": 14.2, "volume": 100, "ca_info": ""},
        {"date": dates[-1], "open": 3400, "high": 3500, "low": 3300, "close": 3413.8, "volume": 7000, "ca_info": ""},
    ])
    gap.to_parquet(stock_dir / "GAP.parquet", index=False)
    _write_stock(stock_dir, "NIFTYBEES", dates, [20.0] * n)

    # Official NIFTY 50 cache + provenance meta.
    nifty = pd.DataFrame({
        "date": dates,
        "open": [100 + i for i in range(n)],
        "high": [101 + i for i in range(n)],
        "low": [99 + i for i in range(n)],
        "close": [100 + i for i in range(n)],
        "volume": [1] * n,
    })
    nifty_cache = tmp_path / "nifty50_daily.parquet"
    nifty.to_parquet(nifty_cache, index=False)
    (tmp_path / "nifty50_daily.meta.json").write_text(json.dumps({
        "source": "nse_mcp", "fetched_at_utc": "2026-12-26T00:00:00+00:00",
        "as_of": dates[-1], "rows": n,
    }), encoding="utf-8")

    cls = pd.DataFrame([
        {"SYMBOL": "AAA", "COMPANY_NAME": "Alpha Auto", "SECTOR": "AUTO", "THEME": "X", "INDUSTRY_NSE": "Auto", "SOURCE": "test", "LAST_UPDATED": "2026-12-24"},
        {"SYMBOL": "BBB", "COMPANY_NAME": "Beta Auto", "SECTOR": "AUTO", "THEME": "X", "INDUSTRY_NSE": "Auto", "SOURCE": "test", "LAST_UPDATED": "2026-12-24"},
        {"SYMBOL": "CCC", "COMPANY_NAME": "Gamma IT", "SECTOR": "IT", "THEME": "X", "INDUSTRY_NSE": "IT", "SOURCE": "test", "LAST_UPDATED": "2026-12-24"},
        {"SYMBOL": "DDD", "COMPANY_NAME": "Delta IT", "SECTOR": "IT", "THEME": "X", "INDUSTRY_NSE": "IT", "SOURCE": "test", "LAST_UPDATED": "2026-12-24"},
        {"SYMBOL": "EEE", "COMPANY_NAME": "Epsilon Other", "SECTOR": "OTHER", "THEME": "X", "INDUSTRY_NSE": "Misc", "SOURCE": "test", "LAST_UPDATED": "2026-12-24"},
    ])
    cls_file = tmp_path / "company_classification_v5.csv"
    cls.to_csv(cls_file, index=False)

    pd.DataFrame({"symbol": ["AAA", "BBB", "CCC", "DDD", "EEE", "GAP", "NIFTYBEES"]}).to_csv(
        tmp_path / "bull_run_probability.csv", index=False
    )
    pd.DataFrame({"symbol": ["AAA", "CCC", "EEE"], "downloaded_date": "2026-12-26"}).to_csv(tmp_path / "nifty_50_constituents.csv", index=False)

    snapshot = tmp_path / "snapshot.json"
    engine = HeatmapEngine(
        stock_dir=stock_dir, nifty_cache=nifty_cache, classification_file=cls_file,
        nifty_constituents_file=tmp_path / "nifty_50_constituents.csv",
        universe_file=tmp_path / "bull_run_probability.csv",
        snapshot_file=snapshot, external_checkpoints_file=tmp_path / "data_checkpoints.json",
    )
    return engine, dates, snapshot


def test_heatmap_snapshot_builds_three_maps_with_reconciled_evidence(tmp_path):
    engine, dates, snapshot_path = _build(tmp_path)
    assert engine.run() is True
    snap = json.loads(snapshot_path.read_text(encoding="utf-8"))

    assert snap["as_of"] == dates[-1]
    assert snap["default_period"] == "1W"
    assert [p["code"] for p in snap["periods"]] == ["1D", "1W", "1M"]
    assert snap["benchmark"]["source"] == "nse_mcp"
    assert snap["benchmark"]["name"] == "NIFTY 50"

    # 1W window: T-5 .. T and prior T-10 .. T-5; 1M uses 20 sessions.
    w1 = snap["calendar"]["windows"]["1W"]
    assert w1["sessions"] == 5
    assert w1["current_window"] == {"start": dates[-6], "end": dates[-1]}
    assert w1["prior_window"] == {"start": dates[-11], "end": dates[-6]}
    assert snap["calendar"]["windows"]["1M"]["current_window"]["start"] == dates[-21]

    # ETFs excluded, unclassified stays visible under OTHER, gap never bridged.
    stocks = snap["maps"]["stocks"]["periods"]["1W"]["tiles"]
    syms = {t["symbol"] for t in stocks}
    assert "NIFTYBEES" not in syms
    assert {"AAA", "BBB", "CCC", "DDD", "EEE", "GAP"} <= syms
    gap = next(t for t in stocks if t["symbol"] == "GAP")
    assert gap["return_pct"] is None and gap["prior_return_pct"] is None
    assert "n/a_current" in gap["flags"] and "n/a_prior" in gap["flags"]
    eee = next(t for t in stocks if t["symbol"] == "EEE")
    assert "corporate_action_in_window" in eee["flags"]

    # Sector tile vs stock evidence reconciliation (price, turnover, CMF).
    sectors = {t["sector"]: t for t in snap["maps"]["sectors"]["periods"]["1W"]["tiles"]}
    assert sectors["OTHER"]["is_unclassified"] is True
    assert sectors["OTHER"]["label"] == UNCLASSIFIED_LABEL
    ev = snap["maps"]["sectors"]["periods"]["1W"]["evidence"]
    for code in ("AUTO", "IT", "OTHER"):
        tile = sectors[code]
        rows = ev[code]["rows"]
        if tile["return_pct"] is not None:
            assert abs(sum(r["return_contribution_pp"] or 0.0 for r in rows) - tile["return_pct"]) < 0.01
        if tile["turnover_share_delta_pp"] is not None:
            assert abs(sum(r["turnover_share_delta_pp"] or 0.0 for r in rows) - tile["turnover_share_delta_pp"]) < 0.01
        if tile["cmf_delta_pp"] is not None:
            assert abs(sum(r["cmf_contribution_pp"] or 0.0 for r in rows) - tile["cmf_delta_pp"]) < 0.01
    # AUTO has two names; both must appear as evidence for the tile.
    assert {r["symbol"] for r in ev["AUTO"]["rows"]} == {"AAA", "BBB"}

    # NIFTY 50 map uses official index return and constituent tiles with impact proxy.
    nf = snap["maps"]["nifty50"]["periods"]["1W"]
    assert nf["index"]["source"] == "nse_mcp"
    assert nf["index"]["return_pct"] is not None
    assert {t["symbol"] for t in nf["tiles"]} == {"AAA", "CCC", "EEE"}
    assert all("impact_contribution_pp" in t for t in nf["tiles"])

    status = {c["id"]: c["status"] for c in snap["checkpoints"]}
    assert status["calendar_alignment"] == "PASS"
    assert status["nifty50_benchmark"] == "PASS"
    assert status["contribution_reconciliation"] == "PASS"
    assert status["classification_coverage"] == "PASS"
    assert status["nifty50_constituents"] == "PASS"


def test_heatmap_marks_stale_nifty_source_and_external_checkpoints(tmp_path):
    engine, _, snapshot_path = _build(tmp_path)
    # Remove official provenance -> WARN benchmark checkpoint; add external FAIL checkpoint.
    (tmp_path / "nifty50_daily.meta.json").unlink()
    (tmp_path / "data_checkpoints.json").write_text(json.dumps({"checkpoints": [
        {"id": "bulk_block_nse_parity", "status": "FAIL", "message": "local bulk rows differ from NSE"},
        {"id": "fpi_nsdl_latest", "status": "PASS", "message": "NSDL 2026-12-15 loaded"},
    ]}), encoding="utf-8")
    assert engine.run() is True
    snap = json.loads(snapshot_path.read_text(encoding="utf-8"))
    status = {c["id"]: c["status"] for c in snap["checkpoints"]}
    assert status["nifty50_benchmark"] == "WARN"
    assert status["bulk_block_nse_parity"] == "FAIL"
    assert status["fpi_nsdl_latest"] == "PASS"


def _add_symbols(engine, symbols: list[str]) -> None:
    cls = pd.read_csv(engine.classification_file)
    extra = pd.DataFrame([
        {"SYMBOL": s, "COMPANY_NAME": s, "SECTOR": "OTHER", "THEME": "X",
         "INDUSTRY_NSE": "Misc", "SOURCE": "test", "LAST_UPDATED": "2026-12-24"}
        for s in symbols
    ])
    pd.concat([cls, extra], ignore_index=True).to_csv(engine.classification_file, index=False)
    uni = pd.read_csv(engine.universe_file)
    uni = pd.concat([uni, pd.DataFrame({"symbol": symbols})], ignore_index=True)
    uni.to_csv(engine.universe_file, index=False)


def _write_latest_raw(tmp_path: Path, symbols: list[str]) -> Path:
    raw = tmp_path / "raw_bhavcopy"
    (raw / "2026").mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"SYMBOL": symbols}).to_csv(raw / "2026" / "bhavcopy_20261224.csv", index=False)
    return raw


def test_heatmap_reports_true_etf_exclusions_and_sme_outside_eq(tmp_path, monkeypatch):
    engine, _, snapshot_path = _build(tmp_path)
    # Two ETFs (NIFTYBEES already in universe + GOLDBEES) and one SME symbol
    # that never trades in the NSE EQ archive (not in latest raw bhavcopy).
    _add_symbols(engine, ["GOLDBEES", "SME1"])
    raw = _write_latest_raw(tmp_path, ["AAA", "BBB", "CCC", "DDD", "EEE", "GAP", "NIFTYBEES"])
    monkeypatch.setattr(heatmap_engine.cfg, "NSE_EQUITY_BHAVCOPY_DIR", raw)
    assert engine.run() is True
    snap = json.loads(snapshot_path.read_text(encoding="utf-8"))
    checks = {c["id"]: c for c in snap["checkpoints"]}

    assert checks["classification_coverage"]["status"] == "PASS"
    assert checks["classification_coverage"]["details"]["etf_excluded"] == 2
    assert snap["classification"]["etf_excluded"] == 2

    hc = checks["history_coverage"]
    assert hc["status"] == "PASS"
    assert hc["details"]["universe_loaded"] == 6
    assert hc["details"]["outside_eq_universe_count"] == 1
    assert hc["details"]["outside_eq_universe_sample"] == ["SME1"]
    assert hc["details"]["etf_excluded"] == 2


def test_heatmap_warns_when_eq_traded_symbol_lacks_history(tmp_path, monkeypatch):
    engine, _, snapshot_path = _build(tmp_path)
    _add_symbols(engine, ["NEWCO"])  # in raw EQ bhavcopy but no stock_history parquet
    raw = _write_latest_raw(tmp_path, ["AAA", "BBB", "CCC", "DDD", "EEE", "GAP", "NEWCO"])
    monkeypatch.setattr(heatmap_engine.cfg, "NSE_EQUITY_BHAVCOPY_DIR", raw)
    assert engine.run() is True
    snap = json.loads(snapshot_path.read_text(encoding="utf-8"))
    hc = next(c for c in snap["checkpoints"] if c["id"] == "history_coverage")
    assert hc["status"] == "WARN"
    assert hc["details"]["missing"] == ["NEWCO"]
    assert hc["details"]["missing_count"] == 1
    assert hc["details"]["outside_eq_universe_count"] == 0
