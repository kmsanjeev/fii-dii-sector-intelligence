"""Phase 3 platform revamp tests: pipeline stage merge + safe chat provider summary."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routers import chat as chat_router
from backend.routers import pipeline as pipeline_router
from engines.ai.chatbot.chat_engine import _CHAT_PROVIDERS
from engines.orchestration import refresh_scheduler
from engines.orchestration.daily_refresh import STAGES, STAGE_SECTIONS, merge_stage_status


def test_merge_stage_status_fills_current_registry_and_metadata():
    merged = merge_stage_status({
        "1A_bhavcopy_equity": {"status": "DONE", "duration_s": 1.2},
    })
    stage_ids = [stage[0] for stage in STAGES]

    assert list(merged)[:len(stage_ids)] == stage_ids
    assert len(merged) == len(stage_ids)
    assert len(stage_ids) == len(set(stage_ids))
    assert len(stage_ids) >= 43
    assert "1G_rsi_cross" in stage_ids

    rsi = merged["1G_rsi_cross"]
    assert rsi["status"] == "PENDING"
    assert rsi["label"] == "RSI Cross DuckDB Build (incremental)"
    assert rsi["section"] == "Daily Acquisition"
    assert rsi["order"] == stage_ids.index("1G_rsi_cross") + 1

    first = merged["1A_bhavcopy_equity"]
    assert first["status"] == "DONE"
    assert first["duration_s"] == 1.2
    assert first["section"] == "Daily Acquisition"

    assert merged["7B_event_calendar"]["section"] == "Intelligence Gathering"
    assert merged["R3_monte_carlo"]["status"] == "PENDING"
    orders = [entry["order"] for entry in merged.values()]
    assert orders == sorted(orders)

    # Every current stage has a section assignment (no silent "Other").
    assert all(entry["section"] != "Other" for entry in merged.values())
    section_ids = {sid for ids in STAGE_SECTIONS.values() for sid in ids}
    assert section_ids == set(stage_ids)


def test_merge_stage_status_keeps_retired_stage_at_end():
    merged = merge_stage_status({
        "1A_bhavcopy_equity": {"status": "DONE"},
        "retired_stage": {"status": "DONE", "label": "Old stage"},
    })

    assert list(merged)[-1] == "retired_stage"
    retired = merged["retired_stage"]
    assert retired["section"] == "Other"
    assert retired["status"] == "DONE"
    assert retired["label"] == "Old stage"


def test_merge_stage_status_handles_empty_snapshot():
    merged = merge_stage_status(None)
    assert len(merged) == len(STAGES)
    assert all(entry["status"] == "PENDING" for entry in merged.values())


def test_pipeline_status_endpoint_merges_saved_snapshot_with_registry(monkeypatch):
    saved = {
        "state": "DONE",
        "run_id": "20261225_000538",
        "started_at": "2026-12-25 00:05:38 IST",
        "last_run_at": "2026-12-25 00:33:45 IST",
        "current_stage": None,
        "current_label": None,
        "active_pid": None,
        "heartbeat_at": None,
        "stages": {"1A_bhavcopy_equity": {"status": "DONE", "duration_s": 23.8}},
    }
    monkeypatch.setattr(pipeline_router, "read_status", lambda: saved)
    monkeypatch.setattr(refresh_scheduler, "next_run_ist", lambda: "2026-12-25 18:00 IST")

    app = FastAPI()
    app.include_router(pipeline_router.router)
    client = TestClient(app)

    response = client.get("/api/pipeline/status")
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "DONE"
    assert body["next_run_ist"] == "2026-12-25 18:00 IST"
    assert len(body["stages"]) == len(STAGES)

    rsi = body["stages"]["1G_rsi_cross"]
    assert rsi["status"] == "PENDING"
    assert rsi["section"] == "Daily Acquisition"
    assert rsi["label"] == "RSI Cross DuckDB Build (incremental)"
    assert body["stages"]["1A_bhavcopy_equity"]["status"] == "DONE"
    assert body["stages"]["7B_event_calendar"]["status"] == "PENDING"


def test_chat_providers_endpoint_lists_chain_without_secrets(monkeypatch):
    secret = "test-secret-opencode-token-value"
    monkeypatch.setenv("OPENCODE_API_KEY", secret)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)

    app = FastAPI()
    app.include_router(chat_router.router)
    client = TestClient(app)

    response = client.get("/api/chat/providers")
    assert response.status_code == 200
    body = response.json()

    assert body["total_count"] == len(_CHAT_PROVIDERS)
    assert body["providers"][0]["name"] == "OpenCodeGo"
    assert body["providers"][0]["model"] == "deepseek-v4.1-flash"
    assert body["providers"][0]["configured"] is True
    assert body["providers"][0]["auth"] == "oauth_token_or_api_key"
    assert body["primary"] == "OpenCodeGo"

    nvidia = next(p for p in body["providers"] if p["name"] == "Nvidia")
    assert nvidia["model"] == "nvidia/nemotron-3.5-lightning-30b-a3b"
    assert nvidia["configured"] is False

    assert secret not in response.text
    for provider in body["providers"]:
        assert set(provider) == {
            "priority", "name", "model", "env_var", "configured", "base_url", "auth",
        }
        assert provider["env_var"].endswith("_KEY") or provider["env_var"] == "GITHUB_MODELS_TOKEN"
