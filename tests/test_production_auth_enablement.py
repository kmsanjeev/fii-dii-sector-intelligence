"""Production auth enablement tests: policy validation, config API guards, WS auth, preflight."""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from backend.auth import preflight, store
from backend.auth import router as auth_router
from backend.auth.middleware import AuthMiddleware
from backend.ws.live_ticker import live_ticker_endpoint
from engines.common import config as cfg


@pytest.fixture
def isolated_auth_store(monkeypatch, tmp_dir):
    auth_dir = tmp_dir / "auth"
    monkeypatch.setattr(store, "AUTH_DIR", auth_dir)
    monkeypatch.setattr(store, "DB_PATH", auth_dir / "users.db")
    monkeypatch.setattr(store, "CFG_PATH", auth_dir / "auth_config.json")
    for name in ["VEDA_RUNTIME_ENV", "ENVIRONMENT", "VEDA_AUTH_ENABLED", "ADMIN_EMAIL", "ADMIN_PASSWORD"]:
        monkeypatch.delenv(name, raising=False)
    return store


def _auth_client() -> TestClient:
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.get("/private")
    def private():
        return {"ok": True}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    app.include_router(auth_router.router)
    return TestClient(app)


def _ws_client() -> TestClient:
    app = FastAPI()
    app.websocket("/ws/live")(live_ticker_endpoint)
    return TestClient(app)


def test_parse_cors_origins_trims_deduplicates_and_defaults():
    assert cfg.parse_cors_origins(" https://app.example.com/ , http://localhost:5173,https://app.example.com ") == [
        "https://app.example.com",
        "http://localhost:5173",
    ]
    assert cfg.parse_cors_origins("") == []
    defaults = cfg.parse_cors_origins()
    assert "http://localhost:5173" in defaults
    for origin in defaults:
        assert not origin.endswith("/")


def test_token_expiry_validation_bounds():
    assert store.validate_token_expiry_days(7) == 7
    assert store.validate_token_expiry_days(1) == 1
    assert store.validate_token_expiry_days(90) == 90
    for bad in (0, -1, 91, True, "7", 7.5, None):
        with pytest.raises(ValueError, match="token_expiry_days must be an integer"):
            store.validate_token_expiry_days(bad)


def test_validate_runtime_auth_policy_rejects_invalid_token_expiry(monkeypatch, isolated_auth_store):
    isolated_auth_store.save_auth_config({"enabled": True, "token_expiry_days": 0})
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "production")
    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")

    with pytest.raises(RuntimeError, match="invalid auth configuration"):
        isolated_auth_store.validate_runtime_auth_policy(user_count_override=1)


def test_put_auth_config_guards_production(monkeypatch, isolated_auth_store):
    isolated_auth_store.init_db()
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "production")
    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")
    admin = isolated_auth_store.create_user("admin@example.com", "StrongAdmin123", role="admin")
    token = isolated_auth_store.create_session(admin.id)
    headers = {"Authorization": f"Bearer {token}"}
    client = _auth_client()

    disabled = client.put("/api/auth/config", headers=headers, json={"enabled": False})
    assert disabled.status_code == 400
    assert "cannot be disabled via the api in production" in disabled.json()["detail"].lower()

    for bad_days in (0, 91):
        resp = client.put("/api/auth/config", headers=headers, json={"token_expiry_days": bad_days})
        assert resp.status_code == 400
        assert "token_expiry_days must be an integer" in resp.json()["detail"]

    # Empty update is still rejected.
    assert client.put("/api/auth/config", headers=headers, json={}).status_code == 400

    valid = client.put("/api/auth/config", headers=headers, json={"token_expiry_days": 14})
    assert valid.status_code == 200
    assert valid.json()["token_expiry_days"] == 14
    loaded = isolated_auth_store.load_auth_config()
    assert loaded["token_expiry_days"] == 14
    assert loaded["enabled"] is True  # VEDA_AUTH_ENABLED=true env override remains authoritative


def test_preflight_is_read_only_and_passes_with_bootstrap_credentials(monkeypatch, isolated_auth_store):
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "production")
    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongAdmin123")
    monkeypatch.setenv("VEDA_CORS_ORIGINS", "https://app.example.com/, http://localhost:5173,https://app.example.com")

    report = preflight.run_auth_preflight()

    assert report["production"] is True
    assert report["runtime_env"] == "production"
    assert report["auth_enabled"] is True
    assert report["auth_source"] == "env"
    assert report["existing_users"] == 0
    assert report["bootstrap_credentials_present"] is True
    assert report["bootstrap_password_policy_ok"] is True
    assert report["token_expiry_valid"] is True
    assert report["setup_allowed"] is False
    assert report["cors_origins"] == ["https://app.example.com", "http://localhost:5173"]
    assert report["runtime_auth_policy_error"] is None
    assert report["ready"] is True
    assert "StrongAdmin123" not in json.dumps(report)
    # Preflight must not create the auth database.
    assert not isolated_auth_store.DB_PATH.exists()


def test_preflight_fails_when_production_auth_disabled_and_reports_existing_admin(monkeypatch, isolated_auth_store):
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "production")
    monkeypatch.delenv("VEDA_AUTH_ENABLED", raising=False)
    isolated_auth_store.save_auth_config({"enabled": False})

    failed = preflight.run_auth_preflight()
    assert failed["ready"] is False
    assert failed["auth_enabled"] is False
    assert "requires authentication" in failed["runtime_auth_policy_error"]
    assert not isolated_auth_store.DB_PATH.exists()

    # First boot with env credentials creates the admin; preflight then passes
    # for existing users even after ADMIN_EMAIL / ADMIN_PASSWORD are removed.
    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongAdmin123")
    isolated_auth_store.bootstrap_admin()
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)

    ready = preflight.run_auth_preflight()
    assert ready["ready"] is True
    assert ready["existing_users"] == 1
    assert ready["bootstrap_credentials_present"] is False
    assert ready["runtime_auth_policy_error"] is None


def test_preflight_flags_weak_bootstrap_password(monkeypatch, isolated_auth_store):
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "production")
    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "weakpass")

    report = preflight.run_auth_preflight()

    assert report["ready"] is False
    assert report["bootstrap_password_policy_ok"] is False
    assert "at least 12 characters" in report["runtime_auth_policy_error"]
    assert "weakpass" not in json.dumps(report)


def test_live_ticker_websocket_requires_auth_when_enabled(monkeypatch, isolated_auth_store):
    isolated_auth_store.init_db()
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "local")
    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")
    admin = isolated_auth_store.create_user("admin@example.com", "StrongAdmin123", role="admin")
    token = isolated_auth_store.create_session(admin.id)
    client = _ws_client()

    denied_types = (WebSocketDisconnect, WebSocketDenialResponse)
    with pytest.raises(denied_types):
        with client.websocket_connect("/ws/live"):
            pass

    with pytest.raises(denied_types):
        with client.websocket_connect("/ws/live?token=invalid-token"):
            pass

    with client.websocket_connect(f"/ws/live?token={token}") as ws:
        tick = ws.receive_json()
    assert "ts" in tick and "market_hours" in tick


def test_live_ticker_websocket_remains_open_when_auth_disabled(monkeypatch, isolated_auth_store):
    isolated_auth_store.init_db()
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "local")
    monkeypatch.delenv("VEDA_AUTH_ENABLED", raising=False)
    client = _ws_client()

    with client.websocket_connect("/ws/live") as ws:
        tick = ws.receive_json()
    assert "ts" in tick and "market_hours" in tick
