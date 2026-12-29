"""Tests for per-engine backfill overall progress + ETA aggregation."""

from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routers import data_ops
from engines.common.run_progress import PROGRESS_PREFIX, emit_progress


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_emit_progress_round_trips_through_marker_parser(capsys):
    emit_progress(
        phase="Full backfill: filing windows", phase_index=1, phases_total=1,
        done=11, total=22, label="Q4FY23", unit="window", detail="22 windows",
    )
    line = capsys.readouterr().out.strip()
    assert line.startswith(PROGRESS_PREFIX)
    parsed = data_ops._parse_progress_marker(line)
    assert parsed == {
        "phase": "Full backfill: filing windows", "phase_index": 1, "phases_total": 1,
        "done": 11, "total": 22, "label": "Q4FY23", "unit": "window", "detail": "22 windows",
    }
    assert data_ops._parse_progress_marker("plain log line") is None
    assert data_ops._parse_progress_marker(f"{PROGRESS_PREFIX} not-json") is None


def test_fmt_clock_and_eta_aggregation_for_window_phase():
    clock = FakeClock()
    tracker = data_ops.EngineProgressTracker("results_acquisition_full", clock=clock)
    assert tracker.snapshot()["pct"] == 0.0
    assert tracker.snapshot()["eta"] is None

    clock.now = 100.0  # 100s elapsed
    tracker.apply_marker({
        "phase": "Full backfill: filing windows", "phase_index": 1, "phases_total": 1,
        "done": 11, "total": 22, "label": "Q4FY23", "unit": "window",
    })
    snap = tracker.snapshot()
    assert snap["pct"] == 50.0
    assert snap["state"] == "running"
    assert snap["eta_s"] == 100
    assert snap["eta"] == "01:40"
    assert snap["eta_clock"] and snap["eta_clock"].endswith("IST")
    assert snap["done"] == 11 and snap["total"] == 22 and snap["label"] == "Q4FY23"

    # A tqdm bar refines the current unit without moving overall progress backwards.
    tracker.apply_tqdm(50)
    assert tracker.snapshot()["sub_pct"] == 50.0
    assert tracker.snapshot()["pct"] == round((11 + 0.5) / 22 * 100, 1)
    refined = tracker.snapshot()["pct"]
    tracker.apply_tqdm(10)
    assert tracker.snapshot()["pct"] == refined

    # Next unit marker resets the tqdm refinement, and completion moves forward.
    tracker.apply_marker({
        "phase": "Full backfill: filing windows", "phase_index": 1, "phases_total": 1,
        "done": 12, "total": 22, "label": "Q4FY23", "unit": "window",
    })
    snap = tracker.snapshot()
    assert snap["pct"] == round(12 / 22 * 100, 1)
    assert snap["duration"] is None

    clock.now = 200.0
    tracker.finish("done")
    final = tracker.snapshot()
    assert final["state"] == "done"
    assert final["pct"] == 100.0
    assert final["eta_s"] == 0 and final["eta"] == "00:00"
    assert final["duration"] == "03:20"
    assert final["elapsed_s"] == 200
    assert final["elapsed"] == "03:20"


def test_phase_progress_without_unit_total_uses_tqdm_fraction_and_never_regresses():
    clock = FakeClock()
    tracker = data_ops.EngineProgressTracker("valuation_15b", clock=clock)
    clock.now = 10.0
    tracker.apply_marker({"phase": "TTM aggregation", "phase_index": 1, "phases_total": 3, "done": 0, "total": 0})
    assert tracker.snapshot()["pct"] == 0.0
    tracker.apply_tqdm(50)
    assert tracker.snapshot()["pct"] == round(0.5 / 3 * 100, 1)

    tracker.apply_marker({"phase": "Loading prices", "phase_index": 2, "phases_total": 3, "done": 0, "total": 0})
    assert tracker.snapshot()["pct"] == round(1 / 3 * 100, 1)
    tracker.apply_tqdm(100)
    assert tracker.snapshot()["pct"] == round(2 / 3 * 100, 1)

    tracker.apply_marker({"phase": "Scoring & saving", "phase_index": 3, "phases_total": 3, "done": 0, "total": 0})
    assert tracker.snapshot()["pct"] == round(2 / 3 * 100, 1)
    tracker.finish("done")
    assert tracker.snapshot()["pct"] == 100.0


def test_tqdm_only_fallback_and_failed_finish():
    clock = FakeClock()
    tracker = data_ops.EngineProgressTracker("unknown_engine", clock=clock)
    clock.now = 20.0
    tracker.apply_tqdm(40)
    assert tracker.snapshot()["pct"] == 40.0
    tracker.apply_tqdm(25)
    assert tracker.snapshot()["pct"] == 40.0
    tracker.finish("failed")
    snap = tracker.snapshot()
    assert snap["state"] == "failed"
    assert snap["pct"] == 40.0
    assert snap["eta"] is None and snap["eta_clock"] is None


def test_fmt_clock_formats_minutes_and_hours():
    assert data_ops._fmt_clock(None) == "--:--"
    assert data_ops._fmt_clock(0) == "00:00"
    assert data_ops._fmt_clock(95) == "01:35"
    assert data_ops._fmt_clock(3725) == "1:02:05"


def test_sse_runner_aggregates_markers_and_tqdm_from_subprocess(monkeypatch, tmp_path):
    script = tmp_path / "fake_progress_engine.py"
    script.write_text(
        "import json, time\n"
        "P = '@@ENGINE_PROGRESS@@'\n"
        "def emit(**k):\n"
        "    print(P + ' ' + json.dumps(k), flush=True)\n"
        "emit(phase='Filing windows', phase_index=1, phases_total=1, done=0, total=2, label='Q1', unit='window')\n"
        "print('XBRL Q1:  50%|#####     | 5/10 [00:00<00:01]', flush=True)\n"
        "time.sleep(0.05)\n"
        "emit(phase='Filing windows', phase_index=1, phases_total=1, done=1, total=2, label='Q1', unit='window')\n"
        "emit(phase='Filing windows', phase_index=1, phases_total=1, done=2, total=2, label='Q2', unit='window')\n"
        "print('engine finished ok', flush=True)\n",
        encoding="utf-8",
    )
    monkeypatch.setitem(data_ops.ENGINES, "test_fake_engine", {
        "label": "Fake Progress Engine", "script": str(script), "phase": "test",
    })
    history_path = tmp_path / "run_history.json"
    monkeypatch.setattr(data_ops, "RUN_HISTORY_PATH", history_path)

    events = []
    for chunk in data_ops._run_engine_sse("test_fake_engine"):
        if chunk.startswith("data: "):
            events.append(json.loads(chunk[len("data: "):]))

    overall = [e for e in events if e.get("type") == "overall_progress"]
    assert overall[0]["state"] == "running" and overall[0]["pct"] == 0.0
    assert all(e["engine"] == "test_fake_engine" for e in overall)
    # 0/2 -> tqdm refinement (50% of first window = 25%) -> 1/2 (50%) -> 2/2 (100% running) -> done
    pcts = [e["pct"] for e in overall]
    assert pcts == sorted(pcts)
    assert 25.0 in pcts and 50.0 in pcts
    assert overall[-1]["state"] == "done" and overall[-1]["pct"] == 100.0
    assert overall[-1]["duration"] is not None and overall[-1]["eta"] == "00:00"
    assert any(e["state"] == "running" and e["label"] == "Q2" and e["done"] == 2 for e in overall)

    lines = [e["line"] for e in events if "line" in e]
    assert any("Fake Progress Engine" in line for line in lines)
    assert "engine finished ok" in lines
    assert not any("@@ENGINE_PROGRESS@@" in line for line in lines)

    # Completed engine runs are persisted for the Data Control last-run display.
    persisted = json.loads(history_path.read_text(encoding="utf-8"))
    recorded = persisted["engines"]["test_fake_engine"]
    assert recorded["last_run"]["status"] == "done"
    assert recorded["last_success"]["status"] == "done"
    assert recorded["last_success"]["done"] == 2 and recorded["last_success"]["total"] == 2
    assert recorded["last_success"]["finished_at"]


def test_backup_pipeline_is_accepted_by_run_route(monkeypatch):
    def fake_stream(engine_name: str):
        yield 'data: {"all_done": true}\n\n'

    monkeypatch.setattr(data_ops, "_run_engine_sse", fake_stream)
    app = FastAPI()
    app.include_router(data_ops.router)
    client = TestClient(app)
    res = client.get("/api/data/run/pipeline_backup")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    assert '"all_done": true' in res.text
