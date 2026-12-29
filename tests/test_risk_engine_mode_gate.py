from __future__ import annotations

from fastapi import HTTPException

from backend.routers import risk


def test_risk_refresh_gate_allows_legacy(monkeypatch):
    monkeypatch.setattr(risk, "risk_engine_mode_from_environment", lambda: "legacy")
    assert risk._require_legacy_mode() is None


def test_risk_refresh_gate_rejects_shadow(monkeypatch):
    monkeypatch.setattr(risk, "risk_engine_mode_from_environment", lambda: "shadow")
    try:
        risk._require_legacy_mode()
    except HTTPException as exc:
        assert exc.status_code == 503
        assert exc.detail["code"] == "RISK_ENGINE_MIGRATION_NOT_ENABLED"
        assert exc.detail["mode"] == "shadow"
    else:
        raise AssertionError("shadow mode must fail closed before migration is enabled")


def test_risk_refresh_gate_rejects_stateless(monkeypatch):
    monkeypatch.setattr(risk, "risk_engine_mode_from_environment", lambda: "stateless")
    try:
        risk._require_legacy_mode()
    except HTTPException as exc:
        assert exc.status_code == 503
        assert exc.detail["code"] == "RISK_ENGINE_MIGRATION_NOT_ENABLED"
        assert exc.detail["mode"] == "stateless"
    else:
        raise AssertionError("stateless mode must fail closed before migration is enabled")