"""Read-only production auth preflight.

Run:
    py -3.11 -m backend.auth.preflight

Validates the runtime environment, auth flag/config, admin bootstrap
readiness, password policy, token expiry bounds and CORS allowlist without
creating or mutating ``data/auth/users.db``. Prints a JSON report (never
secrets) and exits 0 when the runtime auth policy passes, 1 otherwise.

The same production policy is enforced at backend startup by
``backend.auth.store.validate_runtime_auth_policy()``.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

from engines.common import config as cfg  # noqa: F401 - triggers .env loading
from backend.auth import store


def _read_only_user_count() -> int:
    """Count users without creating the auth directory/database."""
    db_path = Path(store.DB_PATH)
    if not db_path.exists():
        return 0
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            row = con.execute("SELECT COUNT(*) FROM users").fetchone()
            return int(row[0]) if row else 0
        finally:
            con.close()
    except sqlite3.Error:
        return 0


def run_auth_preflight() -> dict:
    """Return a secret-free readiness report for production auth."""
    runtime_env = store.get_runtime_env()
    auth_cfg = store.load_auth_config()
    existing_users = _read_only_user_count()

    admin_email = os.environ.get("ADMIN_EMAIL", "").strip()
    admin_password = os.environ.get("ADMIN_PASSWORD", "")
    bootstrap_creds_present = bool(admin_email and admin_password)
    password_policy_ok = None
    password_policy_error = None
    if admin_password:
        try:
            store.validate_password_strength(admin_password)
            password_policy_ok = True
        except ValueError as exc:
            password_policy_ok = False
            password_policy_error = str(exc)

    token_expiry_value = auth_cfg.get("token_expiry_days", store.TOKEN_EXPIRY_DAYS)
    token_expiry_ok = True
    token_expiry_error = None
    try:
        store.validate_token_expiry_days(token_expiry_value)
    except ValueError as exc:
        token_expiry_ok = False
        token_expiry_error = str(exc)

    policy_error = None
    try:
        store.validate_runtime_auth_policy(user_count_override=existing_users)
    except (RuntimeError, ValueError) as exc:
        policy_error = str(exc)

    return {
        "runtime_env": runtime_env,
        "production": runtime_env == "production",
        "auth_enabled": bool(auth_cfg.get("enabled", False)),
        "auth_source": auth_cfg.get("auth_source", "unknown"),
        "auth_config_file_present": Path(store.CFG_PATH).exists(),
        "setup_allowed": store.is_setup_allowed(),
        "token_expiry_days": token_expiry_value,
        "token_expiry_valid": token_expiry_ok,
        "token_expiry_error": token_expiry_error,
        "existing_users": existing_users,
        "bootstrap_credentials_present": bootstrap_creds_present,
        "bootstrap_password_policy_ok": password_policy_ok,
        "bootstrap_password_policy_error": password_policy_error,
        "cors_origins": cfg.parse_cors_origins(),
        "runtime_auth_policy_error": policy_error,
        "ready": policy_error is None,
    }


def main() -> int:
    result = run_auth_preflight()
    print(json.dumps(result, indent=2))
    if not result["ready"]:
        print(
            "Preflight FAILED: fix runtime_auth_policy_error before starting production.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
