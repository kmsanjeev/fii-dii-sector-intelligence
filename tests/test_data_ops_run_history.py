"""Tests for persistent Data Control backfill run history + fast status metadata."""

from __future__ import annotations

import json
import os
from datetime import datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routers import data_ops


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(data_ops.router)
    return TestClient(app)


def test_recorded_last_success_and_latest_failed_attempt(monkeypatch, tmp_path):
    history_path = tmp_path / "data_ops_run_history.json"
    monkeypatch.setattr(data_ops, "RUN_HISTORY_PATH", history_path)
    monkeypatch.setattr(data_ops, "_ENGINE_ARTIFACTS", {})

    started = datetime(2026, 12, 28, 21, 30, tzinfo=data_ops._IST)
    finished = datetime(2026, 12, 28, 22, 22, tzinfo=data_ops._IST)
    snapshot = {
        "type": "overall_progress", "engine": "results_acquisition_full", "state": "done",
        "pct": 100.0, "phase": "Full backfill: filing windows", "done": 38, "total": 38,
        "unit": "window", "elapsed_s": 3120, "elapsed": "00:52", "duration": "00:52",
        "eta": "00:00", "eta_s": 0,
    }
    data_ops._record_engine_run(
        "results_acquisition_full", "done", snapshot, started, finished, run_id=1,
    )

    failed_started = datetime(2026, 12, 29, 10, 0, tzinfo=data_ops._IST)
    failed_finished = datetime(2026, 12, 29, 10, 5, tzinfo=data_ops._IST)
    data_ops._record_engine_run(
        "results_acquisition_full", "failed",
        {**snapshot, "state": "failed", "pct": 42.0, "eta": None},
        failed_started, failed_finished, run_id=2,
    )

    persisted = json.loads(history_path.read_text(encoding="utf-8"))
    entry = persisted["engines"]["results_acquisition_full"]
    assert len(entry["runs"]) == 2
    assert entry["last_run"]["status"] == "failed"
    assert entry["last_success"]["status"] == "done"
    assert entry["last_success"]["finished_at"] == "28 Dec 2026, 22:22 IST"
    assert entry["last_run"]["finished_at"] == "29 Dec 2026, 10:05 IST"

    response = _client().get("/api/data/runs")
    assert response.status_code == 200
    runs = response.json()["runs"]
    item = runs["results_acquisition_full"]
    assert item["last_run"]["status"] == "failed"
    assert item["last_success"]["finished_at"] == "28 Dec 2026, 22:22 IST"
    assert item["last_success"]["duration"] == "00:52"
    assert item["last_success"]["done"] == 38 and item["last_success"]["total"] == 38
    assert len(item["history"]) == 2
    assert item["history"][0]["run_id"] == 2 and item["history"][1]["run_id"] == 1


def test_runs_endpoint_uses_artifact_mtime_when_no_recorded_history(monkeypatch, tmp_path):
    monkeypatch.setattr(data_ops, "RUN_HISTORY_PATH", tmp_path / "missing_history.json")
    artifact = tmp_path / "valuation_scores.csv"
    artifact.write_text("symbol,score\nAAA,50\n", encoding="utf-8")
    stamp = datetime(2026, 12, 28, 21, 55, tzinfo=data_ops._IST).timestamp()
    os.utime(artifact, (stamp, stamp))
    monkeypatch.setattr(data_ops, "_ENGINE_ARTIFACTS", {"valuation_15b": artifact})

    response = _client().get("/api/data/runs")
    assert response.status_code == 200
    runs = response.json()["runs"]
    assert "valuation_15b" in runs
    last_success = runs["valuation_15b"]["last_success"]
    assert last_success["source"] == "artifact"
    assert last_success["finished_at"] == "28 Dec 2026, 21:55 IST"
    assert last_success["artifact"] == "valuation_scores.csv"
    assert runs["valuation_15b"]["last_run"] is None


def test_file_info_fast_metadata_counts_rows_and_max_date(tmp_path):
    path = tmp_path / "sample.csv"
    path.write_text(
        "symbol,date,value\n"
        "AAA,2026-01-02,1\n"
        "BBB,2026-01-05,2\n"
        "CCC,2026-01-03,3\n",
        encoding="utf-8",
    )
    info = data_ops._file_info(path)
    assert info["exists"] is True
    assert info["rows"] == 3
    assert info["as_of_date"] == "2026-01-05"
    assert info["last_modified"]
