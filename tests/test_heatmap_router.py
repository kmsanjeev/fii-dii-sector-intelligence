"""Heat-map API router tests (snapshot-backed, read-only)."""

from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routers import heatmap


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(heatmap.router)
    return TestClient(app)


def _snapshot() -> dict:
    base = {
        "symbol": "AAA", "name": "Alpha", "sector": "AUTO", "sector_label": "Auto",
        "is_unclassified": False, "return_pct": 1.25, "prior_return_pct": -0.5, "delta_pp": 1.75,
        "tv20_cr": 100.0, "cmf_cur": 0.1, "cmf_prior": 0.0, "cmf_delta_pp": 10.0, "flags": [],
    }
    return {
        "schema_version": "heatmap-1.0", "as_of": "2026-12-24", "generated_at_utc": "2026-12-26T00:00:00+00:00",
        "default_period": "1W",
        "periods": [{"code": "1D", "sessions": 1, "label": "Daily"}, {"code": "1W", "sessions": 5, "label": "Weekly"}],
        "calendar": {"windows": {"1W": {"current_window": {"start": "2026-12-17", "end": "2026-12-24"}}}},
        "benchmark": {"name": "NIFTY 50", "returns": {"1W": {"current_pct": -1.48, "prior_pct": -0.23, "delta_pp": -1.25}}},
        "classification": {"source": "company_classification_v5.csv"},
        "checkpoints": [{"id": "bulk_block_nse_parity", "status": "PASS"}],
        "maps": {
            "stocks": {"periods": {"1W": {"tiles": [base], "universe": 1, "liquidity_top_n": 500, "top_liquid": ["AAA"]}}},
            "sectors": {"periods": {"1W": {
                "tiles": [{"sector": "AUTO", "return_pct": 1.25, "is_unclassified": False}],
                "evidence": {"AUTO": {"metric_definitions": {"return": "x"}, "rows": [base]}},
                "market_turnover_cr": 1000.0, "market_turnover_prior_cr": 900.0,
            }}},
            "nifty50": {"periods": {"1W": {
                "index": {"name": "NIFTY 50", "return_pct": -1.48, "prior_return_pct": -0.23, "delta_pp": -1.25, "source": "nse_mcp"},
                "tiles": [{**base, "impact_contribution_pp": 0.1}], "universe": 1, "constituents_source": "nifty_50_constituents.csv",
            }}},
        },
    }


def test_heatmap_endpoints_slice_snapshot(tmp_path, monkeypatch):
    snap_file = tmp_path / "market_heatmap_snapshot.json"
    snap_file.write_text(json.dumps(_snapshot()), encoding="utf-8")
    monkeypatch.setattr(heatmap, "SNAPSHOT_FILE", snap_file)
    heatmap._CACHE.update({"mtime": None, "data": None})
    client = _client()

    ov = client.get("/api/heatmap/overview")
    assert ov.status_code == 200 and ov.json()["as_of"] == "2026-12-24"
    assert ov.json()["checkpoints"][0]["id"] == "bulk_block_nse_parity"

    stocks = client.get("/api/heatmap/stocks", params={"period": "1W"})
    assert stocks.status_code == 200 and stocks.json()["tiles"][0]["symbol"] == "AAA"
    assert stocks.json()["period"] == "1W"

    sectors = client.get("/api/heatmap/sectors")
    assert sectors.status_code == 200 and sectors.json()["tiles"][0]["sector"] == "AUTO"
    assert "evidence" not in sectors.json()  # drawer payload is separate

    ev = client.get("/api/heatmap/sectors/evidence", params={"sector": "auto", "period": "1W"})
    assert ev.status_code == 200 and ev.json()["sector"] == "AUTO"
    assert ev.json()["rows"][0]["symbol"] == "AAA"

    nf = client.get("/api/heatmap/nifty50", params={"period": "1W"})
    assert nf.status_code == 200 and nf.json()["index"]["source"] == "nse_mcp"

    bad = client.get("/api/heatmap/stocks", params={"period": "3Y"})
    assert bad.status_code == 400
    missing = client.get("/api/heatmap/sectors/evidence", params={"sector": "NOPE", "period": "1W"})
    assert missing.status_code == 404


def test_heatmap_missing_snapshot_returns_503(tmp_path, monkeypatch):
    monkeypatch.setattr(heatmap, "SNAPSHOT_FILE", tmp_path / "missing.json")
    heatmap._CACHE.update({"mtime": None, "data": None})
    r = _client().get("/api/heatmap/overview")
    assert r.status_code == 503 and "not built" in r.json()["detail"]
