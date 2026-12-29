"""
Auth Store -- Phase 25
SQLite-backed user, session, and API key management.
Zero external dependencies -- stdlib only (sqlite3, hashlib, secrets, hmac).

Schema:
  users     (id, email, password_hash, salt, role, active, created_at)
  sessions  (token, user_id, created_at, expires_at)
  api_keys  (id, user_id, name, key_prefix, key_hash, created_at, last_used_at, active)
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

_ROOT = Path(__file__).resolve().parents[2]

import sys
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger(__name__)

AUTH_DIR          = cfg.DATA_DIR / "auth"
DB_PATH           = AUTH_DIR / "users.db"
# Captured at import time: production uses PostgreSQL whenever DATABASE_URL is
# configured and DB_PATH is the default path. Tests/monkeypatched DB_PATH
# values continue to exercise the isolated SQLite implementation.
_DEFAULT_DB_PATH  = DB_PATH
CFG_PATH          = AUTH_DIR / "auth_config.json"
TOKEN_EXPIRY_DAYS = 7
TOKEN_EXPIRY_MIN_DAYS = 1
TOKEN_EXPIRY_MAX_DAYS = 90
API_KEY_PREFIX    = "cfip_"
PASSWORD_MIN_LENGTH = 12

# Phase 0 (RSI Cross integration): supported roles are admin + trader only.
# Legacy "analyst" accounts are mapped to trader by init_db().
VALID_ROLES = ("admin", "trader")
DEFAULT_ROLE = "trader"
LEGACY_ROLE_MAP = {"analyst": "trader"}

_DEFAULT_CFG = {"enabled": False, "token_expiry_days": TOKEN_EXPIRY_DAYS}


# ── Config ────────────────────────────────────────────────────────────────────

def _load_auth_config_file() -> dict:
    if CFG_PATH.exists():
        try:
            with open(CFG_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def get_runtime_env() -> str:
    raw = (os.environ.get("VEDA_RUNTIME_ENV") or os.environ.get("ENVIRONMENT") or "local").strip().lower()
    aliases = {
        "development": "dev",
        "devlocal": "local",
        "prod": "production",
        "stage": "production",
        "staging": "production",
    }
    return aliases.get(raw, raw or "local")


def _env_bool_override(name: str) -> Optional[bool]:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return None
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def is_loopback_only_mode() -> bool:
    return get_runtime_env() in {"dev", "local", "test"}


def is_setup_allowed() -> bool:
    return get_runtime_env() != "production"


def load_auth_config() -> dict:
    data = {**_DEFAULT_CFG, **_load_auth_config_file()}
    enabled_override = _env_bool_override("VEDA_AUTH_ENABLED")
    if enabled_override is not None:
        data["enabled"] = enabled_override
    data["runtime_env"] = get_runtime_env()
    data["setup_allowed"] = is_setup_allowed()
    data["auth_source"] = (
        "env"
        if enabled_override is not None
        else ("file" if CFG_PATH.exists() else "default")
    )
    return data


def save_auth_config(updates: dict) -> dict:
    data = {**_DEFAULT_CFG, **_load_auth_config_file()}
    data.update(updates)
    AUTH_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CFG_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    shutil.move(str(tmp), str(CFG_PATH))
    return data


def is_auth_enabled() -> bool:
    return bool(load_auth_config().get("enabled", False))


def _bootstrap_credentials() -> tuple[str, str]:
    return os.environ.get("ADMIN_EMAIL", "").strip(), os.environ.get("ADMIN_PASSWORD", "")


def password_policy_message() -> str:
    return (
        f"Password must be at least {PASSWORD_MIN_LENGTH} characters and include "
        "at least one uppercase letter, one lowercase letter, and one digit"
    )


def validate_password_strength(password: str) -> None:
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(password_policy_message())
    if not re.search(r"[A-Z]", password):
        raise ValueError(password_policy_message())
    if not re.search(r"[a-z]", password):
        raise ValueError(password_policy_message())
    if not re.search(r"\d", password):
        raise ValueError(password_policy_message())


def validate_token_expiry_days(value) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not (TOKEN_EXPIRY_MIN_DAYS <= value <= TOKEN_EXPIRY_MAX_DAYS)
    ):
        raise ValueError(
            f"token_expiry_days must be an integer between "
            f"{TOKEN_EXPIRY_MIN_DAYS} and {TOKEN_EXPIRY_MAX_DAYS}"
        )
    return value


def validate_runtime_auth_policy(*, user_count_override: Optional[int] = None) -> None:
    if get_runtime_env() != "production":
        return
    if not is_auth_enabled():
        raise RuntimeError(
            "Production runtime requires authentication. Set VEDA_AUTH_ENABLED=true "
            "or enable auth in the local auth config before startup."
        )
    try:
        validate_token_expiry_days(load_auth_config().get("token_expiry_days", TOKEN_EXPIRY_DAYS))
    except ValueError as exc:
        raise RuntimeError(f"Production runtime has invalid auth configuration: {exc}") from exc
    existing_users = user_count_override if user_count_override is not None else user_count()
    if existing_users > 0:
        return
    admin_email, admin_password = _bootstrap_credentials()
    if not admin_email or not admin_password:
        raise RuntimeError(
            "Production runtime requires an admin account before startup. Provide "
            "ADMIN_EMAIL and ADMIN_PASSWORD for first bootstrap or provision the user database offline."
        )
    validate_password_strength(admin_password)


# ── DB ─────────────────────────────────────────────────────────────────────────

def _uses_postgres() -> bool:
    return bool((os.environ.get("DATABASE_URL") or "").strip()) and Path(DB_PATH) == Path(_DEFAULT_DB_PATH)


def _conn():
    if _uses_postgres():
        from backend.db.compat import PgCompatConnection
        from backend.db.engine import get_psycopg_dsn

        return PgCompatConnection(get_psycopg_dsn())
    AUTH_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def init_db() -> None:
    if _uses_postgres():
        from sqlalchemy import text as _sa_text

        from backend.db.engine import get_engine
        from backend.db.schema import api_keys as _api_keys_table
        from backend.db.schema import sessions as _sessions_table
        from backend.db.schema import users as _users_table

        engine = get_engine()
        with engine.begin() as c:
            c.execute(_sa_text("CREATE SCHEMA IF NOT EXISTS auth"))
        _users_table.create(engine, checkfirst=True)
        _sessions_table.create(engine, checkfirst=True)
        _api_keys_table.create(engine, checkfirst=True)
        with _conn() as con:
            migrated = 0
            for legacy_role, mapped_role in LEGACY_ROLE_MAP.items():
                cur = con.execute(
                    "UPDATE users SET role = ? WHERE role = ?",
                    (mapped_role, legacy_role),
                )
                migrated += cur.rowcount or 0
        if migrated:
            logger.info("[Auth] Migrated %s legacy user(s) to current roles", migrated)
        logger.info("[Auth] DB ready (PostgreSQL)")
        return

    with _conn() as con:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id            TEXT PRIMARY KEY,
                email         TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                salt          TEXT NOT NULL,
                role          TEXT NOT NULL DEFAULT 'trader',
                active        INTEGER NOT NULL DEFAULT 1,
                created_at    TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token      TEXT PRIMARY KEY,
                user_id    TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS api_keys (
                id           TEXT PRIMARY KEY,
                user_id      TEXT NOT NULL,
                name         TEXT NOT NULL,
                key_prefix   TEXT NOT NULL,
                key_hash     TEXT NOT NULL,
                created_at   TEXT NOT NULL,
                last_used_at TEXT,
                active       INTEGER NOT NULL DEFAULT 1
            );
        """)
        # Narrow legacy role model to admin + trader (idempotent local migration).
        migrated = 0
        for legacy_role, mapped_role in LEGACY_ROLE_MAP.items():
            cur = con.execute(
                "UPDATE users SET role = ? WHERE role = ?",
                (mapped_role, legacy_role),
            )
            migrated += cur.rowcount or 0
        if migrated:
            logger.info("[Auth] Migrated %s legacy user(s) to current roles", migrated)
    logger.info("[Auth] DB ready at %s", DB_PATH)


# ── Dataclasses ───────────────────────────────────────────────────────────────

@dataclass
class User:
    id:         str
    email:      str
    role:       str    # admin | trader
    active:     bool
    created_at: str


@dataclass
class ApiKeyMeta:
    id:           str
    user_id:      str
    name:         str
    key_prefix:   str
    created_at:   str
    last_used_at: Optional[str]
    active:       bool


# ── Password helpers ──────────────────────────────────────────────────────────

def _hash_pw(password: str, salt: Optional[str] = None) -> tuple[str, str]:
    if salt is None:
        salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
    return h.hex(), salt


def _verify_pw(password: str, pw_hash: str, salt: str) -> bool:
    expected, _ = _hash_pw(password, salt)
    return hmac.compare_digest(expected, pw_hash)


# ── Users ─────────────────────────────────────────────────────────────────────

def _to_user(row) -> User:
    return User(id=row["id"], email=row["email"], role=row["role"],
                active=bool(row["active"]), created_at=row["created_at"])


def user_count() -> int:
    with _conn() as con:
        row = con.execute("SELECT COUNT(*) AS n FROM users").fetchone()
    if isinstance(row, dict):
        return int(row["n"])
    return int(row[0])


def create_user(email: str, password: str, role: str = DEFAULT_ROLE) -> User:
    if role not in VALID_ROLES:
        raise ValueError(f"Role must be one of: {', '.join(VALID_ROLES)}")
    validate_password_strength(password)
    uid  = str(uuid.uuid4())
    now  = datetime.now(timezone.utc).isoformat()
    ph, salt = _hash_pw(password)
    with _conn() as con:
        con.execute(
            "INSERT INTO users (id, email, password_hash, salt, role, active, created_at) VALUES (?,?,?,?,?,?,?)",
            (uid, email.lower().strip(), ph, salt, role, True, now),
        )
    logger.info("[Auth] User created: %s (%s)", email, role)
    return User(id=uid, email=email.lower().strip(), role=role, active=True, created_at=now)


def get_user_by_id(uid: str) -> Optional[User]:
    with _conn() as con:
        row = con.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    return _to_user(row) if row else None


def get_user_by_email(email: str) -> Optional[User]:
    with _conn() as con:
        row = con.execute("SELECT * FROM users WHERE email = ?", (email.lower().strip(),)).fetchone()
    return _to_user(row) if row else None


def list_users() -> list[User]:
    with _conn() as con:
        rows = con.execute("SELECT * FROM users ORDER BY created_at").fetchall()
    return [_to_user(r) for r in rows]


def update_user(uid: str, role: Optional[str] = None, active: Optional[bool] = None) -> Optional[User]:
    if role is not None and role not in VALID_ROLES:
        raise ValueError(f"Role must be one of: {', '.join(VALID_ROLES)}")
    with _conn() as con:
        if role is not None:
            con.execute("UPDATE users SET role = ? WHERE id = ?", (role, uid))
        if active is not None:
            con.execute("UPDATE users SET active = ? WHERE id = ?", (bool(active), uid))
    return get_user_by_id(uid)


def change_password(uid: str, new_password: str) -> None:
    validate_password_strength(new_password)
    ph, salt = _hash_pw(new_password)
    with _conn() as con:
        con.execute("UPDATE users SET password_hash = ?, salt = ? WHERE id = ?", (ph, salt, uid))


def authenticate(email: str, password: str) -> Optional[User]:
    with _conn() as con:
        row = con.execute("SELECT * FROM users WHERE email = ?", (email.lower().strip(),)).fetchone()
    if not row or not row["active"]:
        return None
    return _to_user(row) if _verify_pw(password, row["password_hash"], row["salt"]) else None


# ── Sessions ──────────────────────────────────────────────────────────────────

def create_session(uid: str) -> str:
    token       = secrets.token_urlsafe(32)
    now         = datetime.now(timezone.utc)
    expiry_days = int(load_auth_config().get("token_expiry_days", TOKEN_EXPIRY_DAYS))
    expires_at  = (now + timedelta(days=expiry_days)).isoformat()
    with _conn() as con:
        con.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?,?,?,?)",
            (token, uid, now.isoformat(), expires_at),
        )
    return token


def verify_session(token: str) -> Optional[User]:
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as con:
        row = con.execute(
            "SELECT user_id FROM sessions WHERE token = ? AND expires_at > ?",
            (token, now),
        ).fetchone()
    return get_user_by_id(row["user_id"]) if row else None


def revoke_session(token: str) -> None:
    with _conn() as con:
        con.execute("DELETE FROM sessions WHERE token = ?", (token,))


def purge_expired_sessions() -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as con:
        con.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))


# ── API keys ──────────────────────────────────────────────────────────────────

def create_api_key(uid: str, name: str) -> tuple[str, ApiKeyMeta]:
    """Returns (full_key, meta). full_key is shown ONCE — only its hash is stored."""
    key_id   = str(uuid.uuid4())[:8].upper()
    raw_key  = API_KEY_PREFIX + secrets.token_urlsafe(32)
    key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
    prefix   = raw_key[:12]      # e.g. "cfip_xKj7Qm"
    now      = datetime.now(timezone.utc).isoformat()
    with _conn() as con:
        con.execute(
            "INSERT INTO api_keys (id, user_id, name, key_prefix, key_hash, created_at, active) VALUES (?,?,?,?,?,?,?)",
            (key_id, uid, name, prefix, key_hash, now, True),
        )
    meta = ApiKeyMeta(id=key_id, user_id=uid, name=name, key_prefix=prefix,
                      created_at=now, last_used_at=None, active=True)
    logger.info("[Auth] API key created for user %s: %s (%s)", uid, key_id, name)
    return raw_key, meta


def verify_api_key(raw_key: str) -> Optional[User]:
    key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
    with _conn() as con:
        row = con.execute(
            "SELECT user_id FROM api_keys WHERE key_hash = ? AND active = ?",
            (key_hash, True),
        ).fetchone()
        if row:
            con.execute(
                "UPDATE api_keys SET last_used_at = ? WHERE key_hash = ?",
                (datetime.now(timezone.utc).isoformat(), key_hash),
            )
    return get_user_by_id(row["user_id"]) if row else None


def list_api_keys(uid: str) -> list[ApiKeyMeta]:
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM api_keys WHERE user_id = ? AND active = ? ORDER BY created_at",
            (uid, True),
        ).fetchall()
    return [ApiKeyMeta(id=r["id"], user_id=r["user_id"], name=r["name"],
                       key_prefix=r["key_prefix"], created_at=r["created_at"],
                       last_used_at=r["last_used_at"], active=bool(r["active"]))
            for r in rows]


def revoke_api_key(key_id: str, uid: str) -> bool:
    with _conn() as con:
        cur = con.execute(
            "UPDATE api_keys SET active = ? WHERE id = ? AND user_id = ?",
            (False, key_id, uid),
        )
    return cur.rowcount > 0


# ── Bootstrap ──────────────────────────────────────────────────────────────────

def bootstrap_admin() -> None:
    """
    Create the first admin user from env vars if auth is enabled and no users exist.
    In local/dev/test, missing env bootstrap credentials leave setup to `/api/auth/setup`.
    In production, runtime validation requires explicit bootstrap credentials or an existing admin.
    """
    if not is_auth_enabled():
        return
    init_db()
    if user_count() > 0:
        return
    email, password = _bootstrap_credentials()
    if not email or not password:
        logger.warning(
            "[Auth] No bootstrap admin credentials configured. Auth remains enabled, "
            "but first admin must be created through /api/auth/setup in local/dev/test."
        )
        return
    validate_password_strength(password)
    create_user(email, password, role="admin")
    logger.info("[Auth] Admin bootstrapped from environment: %s", email)
