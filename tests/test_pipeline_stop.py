from __future__ import annotations

import json


def test_kill_switch_clears_stale_running_snapshot(monkeypatch, tmp_path) -> None:
    from engines.orchestration import daily_refresh as module

    status_file = tmp_path / "pipeline_status.json"
    stop_flag = tmp_path / "pipeline.stop"
    monkeypatch.setattr(module, "STATUS_FILE", status_file)
    monkeypatch.setattr(module, "STOP_FLAG", stop_flag)
    monkeypatch.setattr(module, "_run_thread", None)
    monkeypatch.setattr(module, "_active_proc", None)
    monkeypatch.setattr(module, "_pid_exists", lambda pid: False)

    status_file.write_text(json.dumps({
        "state": "RUNNING",
        "run_id": "stale-run",
        "current_stage": "15D_shareholding",
        "current_label": "Shareholding Acquisition (8 quarters)",
        "active_pid": 27812,
        "stages": {
            "15D_shareholding": {"status": "RUNNING", "process_alive": True},
            "15C_valuation": {"status": "DONE"},
        },
    }), encoding="utf-8")

    ok, msg = module.stop_pipeline()
    assert ok is True
    assert "cleared" in msg.lower()
    final = json.loads(status_file.read_text(encoding="utf-8"))
    assert final["state"] == "STOPPED"
    assert final["current_stage"] is None
    assert final["stages"]["15D_shareholding"]["status"] == "STOPPED"
    assert final["stages"]["15D_shareholding"]["process_alive"] is False
    assert not stop_flag.exists()


def test_kill_switch_when_idle_is_idempotent(monkeypatch, tmp_path) -> None:
    from engines.orchestration import daily_refresh as module

    status_file = tmp_path / "pipeline_status.json"
    stop_flag = tmp_path / "pipeline.stop"
    monkeypatch.setattr(module, "STATUS_FILE", status_file)
    monkeypatch.setattr(module, "STOP_FLAG", stop_flag)
    monkeypatch.setattr(module, "_run_thread", None)
    monkeypatch.setattr(module, "_active_proc", None)
    status_file.write_text(json.dumps({"state": "STOPPED", "stages": {}}), encoding="utf-8")

    ok, msg = module.stop_pipeline()
    assert ok is True
    assert "not running" in msg.lower()
    assert not stop_flag.exists()
