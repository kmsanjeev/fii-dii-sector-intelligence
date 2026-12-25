from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest


@pytest.fixture
def isolated_auth_store(monkeypatch, tmp_dir):
    from backend.auth import store

    auth_dir = tmp_dir / "auth"
    monkeypatch.setattr(store, "AUTH_DIR", auth_dir)
    monkeypatch.setattr(store, "DB_PATH", auth_dir / "users.db")
    monkeypatch.setattr(store, "CFG_PATH", auth_dir / "auth_config.json")
    for name in ["VEDA_RUNTIME_ENV", "ENVIRONMENT", "VEDA_AUTH_ENABLED", "ADMIN_EMAIL", "ADMIN_PASSWORD"]:
        monkeypatch.delenv(name, raising=False)
    return store


def _make_auth_client() -> TestClient:
    from backend.auth import router as auth_router
    from backend.auth.middleware import AuthMiddleware

    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.get("/private")
    def private():
        return {"ok": True}

    @app.post("/private")
    def private_write():
        return {"ok": True}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    app.include_router(auth_router.router)
    return TestClient(app)


def test_validate_runtime_auth_policy_requires_auth_in_production(monkeypatch, isolated_auth_store):
    isolated_auth_store.init_db()
    isolated_auth_store.save_auth_config({"enabled": False})
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "production")
    monkeypatch.delenv("VEDA_AUTH_ENABLED", raising=False)

    with pytest.raises(RuntimeError, match="requires authentication"):
        isolated_auth_store.validate_runtime_auth_policy()


def test_bootstrap_admin_skips_without_env_credentials_in_local(monkeypatch, isolated_auth_store):
    isolated_auth_store.save_auth_config({"enabled": True})
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "local")
    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")

    isolated_auth_store.bootstrap_admin()

    assert isolated_auth_store.user_count() == 0


def test_bootstrap_admin_creates_first_admin_from_env(monkeypatch, isolated_auth_store):
    isolated_auth_store.save_auth_config({"enabled": True})
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "production")
    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongAdmin123")

    isolated_auth_store.bootstrap_admin()

    assert isolated_auth_store.user_count() == 1
    admin = isolated_auth_store.get_user_by_email("admin@example.com")
    assert admin is not None
    assert admin.role == "admin"
    isolated_auth_store.validate_runtime_auth_policy()


def test_setup_is_disabled_in_production(monkeypatch, isolated_auth_store):
    isolated_auth_store.init_db()
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "production")
    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")

    client = _make_auth_client()
    response = client.post("/api/auth/setup", json={"email": "admin@example.com", "password": "StrongAdmin123"})

    assert response.status_code == 403
    assert "disabled" in response.json()["detail"]


def test_setup_enforces_password_policy(monkeypatch, isolated_auth_store):
    isolated_auth_store.init_db()
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "local")

    client = _make_auth_client()
    response = client.post("/api/auth/setup", json={"email": "admin@example.com", "password": "weakpass"})

    assert response.status_code == 400
    assert "at least 12 characters" in response.json()["detail"]


def test_auth_disabled_mode_blocks_non_loopback_requests(monkeypatch, isolated_auth_store):
    isolated_auth_store.init_db()
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "local")

    from backend.auth import middleware as auth_middleware

    monkeypatch.setattr(auth_middleware, "_is_loopback_request", lambda request: False)
    client = _make_auth_client()

    assert client.get("/health").status_code == 200
    response = client.get("/private")
    assert response.status_code == 403
    assert "loopback" in response.json()["detail"].lower()


def test_role_model_narrows_to_admin_and_trader(isolated_auth_store):
    store = isolated_auth_store
    store.init_db()

    admin = store.create_user("admin@example.com", "StrongAdmin123", role="admin")
    default_user = store.create_user("trader@example.com", "StrongTrader123")

    assert admin.role == "admin"
    assert default_user.role == "trader"

    with pytest.raises(ValueError, match="Role must be one of"):
        store.create_user("legacy@example.com", "StrongLegacy123", role="analyst")
    with pytest.raises(ValueError, match="Role must be one of"):
        store.update_user(default_user.id, role="analyst")


def test_init_db_migrates_legacy_analyst_role_to_trader(isolated_auth_store):
    store = isolated_auth_store
    store.init_db()
    pw_hash, salt = store._hash_pw("StrongLegacy123")
    with store._conn() as con:
        con.execute(
            "INSERT INTO users (id, email, password_hash, salt, role, active, created_at) "
            "VALUES (?,?,?,?,?,1,?)",
            ("legacy-id", "legacy@example.com", pw_hash, salt, "analyst", "2026-01-01T00:00:00+00:00"),
        )

    store.init_db()

    migrated = store.get_user_by_email("legacy@example.com")
    assert migrated is not None
    assert migrated.role == "trader"


def test_trader_can_write_and_unsupported_role_is_rejected(monkeypatch, isolated_auth_store):
    store = isolated_auth_store
    store.init_db()
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "local")
    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")

    trader = store.create_user("trader@example.com", "StrongTrader123", role="trader")
    token = store.create_session(trader.id)
    legacy = store.create_user("legacy@example.com", "StrongLegacy123", role="trader")
    legacy_token = store.create_session(legacy.id)
    with store._conn() as con:
        con.execute("UPDATE users SET role = 'analyst' WHERE id = ?", (legacy.id,))

    client = _make_auth_client()
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/private", headers=headers).status_code == 200
    assert client.post("/private", headers=headers).status_code == 200

    legacy_response = client.get("/private", headers={"Authorization": f"Bearer {legacy_token}"})
    assert legacy_response.status_code == 403
    assert "unsupported role" in legacy_response.json()["detail"].lower()


def test_user_admin_routes_validate_roles(monkeypatch, isolated_auth_store):
    store = isolated_auth_store
    store.init_db()
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "local")
    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")

    admin = store.create_user("admin@example.com", "StrongAdmin123", role="admin")
    token = store.create_session(admin.id)
    client = _make_auth_client()
    headers = {"Authorization": f"Bearer {token}"}

    rejected = client.post(
        "/api/auth/users",
        headers=headers,
        json={"email": "new@example.com", "password": "StrongNewPass123", "role": "analyst"},
    )
    assert rejected.status_code == 400

    created = client.post(
        "/api/auth/users",
        headers=headers,
        json={"email": "trader2@example.com", "password": "StrongNewPass123"},
    )
    assert created.status_code == 200
    assert created.json()["role"] == "trader"

    updated = client.put(
        f"/api/auth/users/{created.json()['id']}",
        headers=headers,
        json={"role": "analyst"},
    )
    assert updated.status_code == 400


def test_auth_me_is_public_for_login_bootstrap(monkeypatch, isolated_auth_store):
    store = isolated_auth_store
    store.init_db()
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "local")
    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")
    admin = store.create_user("admin@example.com", "StrongAdmin123", role="admin")
    token = store.create_session(admin.id)
    client = _make_auth_client()

    # Protected routes still require a token when auth is enabled.
    assert client.get("/private").status_code == 401

    # /api/auth/me must be reachable without a token so the frontend can
    # distinguish "auth enabled, please log in" from an outage/401 loop.
    anon = client.get("/api/auth/me")
    assert anon.status_code == 200
    assert anon.json() == {"enabled": True, "user": None}

    authenticated = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert authenticated.status_code == 200
    body = authenticated.json()
    assert body["enabled"] is True
    assert body["user"]["email"] == "admin@example.com"
    assert body["user"]["role"] == "admin"

    # Logout is public and revokes a valid token when supplied.
    logged_out = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert logged_out.status_code == 200
    assert client.get("/private", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert client.post("/api/auth/logout").status_code == 200


def test_auth_me_reports_disabled_when_auth_is_off(monkeypatch, isolated_auth_store):
    store = isolated_auth_store
    store.init_db()
    monkeypatch.setenv("VEDA_RUNTIME_ENV", "local")
    monkeypatch.delenv("VEDA_AUTH_ENABLED", raising=False)
    client = _make_auth_client()

    response = client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json() == {"enabled": False, "user": None}
