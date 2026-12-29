# PRODUCTION AUTH ENABLEMENT RUNBOOK

Status: code hardening + runbook complete — 2026-12-25.
Local `data/auth/auth_config.json` remains `{"enabled": false, "token_expiry_days": 7}`.
Production enablement itself is a deployment-operator action (env + HTTPS) and
was **not** performed in this workspace.

Related: `docs/modules/AUTH_HARDENING.md`, `docs/auth-live-smoke/` (commit
`2139d785`, 19/19 live auth-enabled checks), `backend/auth/`,
`backend/ws/live_ticker.py`, `engines/common/config.py`.

---

## Runtime contract (enforced by code)

- `VEDA_RUNTIME_ENV=production` (aliases `prod`, `stage`, `staging` map to
  production) runs `validate_runtime_auth_policy()` at backend startup.
- Startup **fails closed** when:
  - authentication is disabled;
  - `token_expiry_days` is not an integer in **1–90**;
  - no users exist and `ADMIN_EMAIL` / `ADMIN_PASSWORD` are missing or the
    password fails policy (min 12 chars, at least one uppercase, lowercase and
    digit).
- `/api/auth/setup` is disabled in production (`403`). The first admin must
  come from `ADMIN_EMAIL`/`ADMIN_PASSWORD` bootstrap or a pre-provisioned
  `data/auth/users.db`.
- Auth-disabled mode is restricted to loopback clients and production refuses
  to start with auth disabled.
- `PUT /api/auth/config`:
  - rejects `enabled: false` when `VEDA_RUNTIME_ENV=production`;
  - validates `token_expiry_days` is an integer in 1–90.
- WebSocket `/ws/live` is no longer public when auth is enabled: clients must
  provide `?token=<session token>` (or `Authorization: Bearer ...` /
  `X-API-Key` / `?api_key=...`); otherwise the socket is closed with code
  `1008`. Browsers cannot set Authorization headers on WebSocket, so query
  `token` is the supported browser path. (No current frontend WebSocket client;
  future consumers must pass the token.)
- CORS allowlist is configured with `VEDA_CORS_ORIGINS` (comma-separated,
  trimmed/deduplicated; defaults to `http://localhost:3000`,
  `http://localhost:5173`, `http://localhost:5174`). Same-origin `/api`
  deployments behind a reverse proxy/tunnel do not need to change it; set the
  production frontend origin only for cross-origin hosting.
- Public paths when auth is enabled: `/`, `/health`, `/api/health`, `/docs`,
  `/openapi.json`, `/redoc`, `/api/auth/login`, `/api/auth/me`,
  `/api/auth/logout`. Restrict `/docs`/`/openapi.json` at the reverse proxy if
  they should not be internet-visible.
- Auth state lives in gitignored `data/auth/` (`users.db`, `auth_config.json`).
  Passwords are salted+hashed, sessions are opaque Bearer tokens with expiry,
  API keys are stored hashed with `cfip_` prefix, and logout revokes the
  session token.

---

## Environment variables

| Variable | Production value | Notes |
|---|---|---|
| `VEDA_RUNTIME_ENV` | `production` | Do not use `local`/`dev` in production |
| `VEDA_AUTH_ENABLED` | `true` | Env override takes precedence over `auth_config.json` |
| `ADMIN_EMAIL` | admin email | First bootstrap only; required when no users exist |
| `ADMIN_PASSWORD` | strong unique secret | Min 12 chars + upper/lower/digit; inject from secret manager; remove after first boot |
| `VEDA_CORS_ORIGINS` | optional, e.g. `https://app.example.com` | Only needed for cross-origin frontend |
| `data/auth/auth_config.json` | `{"enabled": true, "token_expiry_days": 7}` | Optional if env flag is set; gitignored; `token_expiry_days` 1–90 |

Recommended: use deployment/secret-manager environment variables rather than a
tracked `.env`; if `.env` is used on the server, keep it gitignored and
restricted to the service account.

---

## Read-only preflight

Run before starting (or restarting) production:

```powershell
py -3.11 -m backend.auth.preflight
```

- Prints a secret-free JSON report and exits `0` when the runtime auth policy
  passes, `1` otherwise.
- **Read-only:** counts existing users via SQLite `mode=ro` and does not create
  `data/auth/users.db`.
- First-boot example (production + auth enabled + strong admin env creds):
  `ready: true`, `existing_users: 0`, `bootstrap_credentials_present: true`,
  `bootstrap_password_policy_ok: true`, `token_expiry_valid: true`,
  `setup_allowed: false`, `runtime_auth_policy_error: null`.
- After first boot (admin created), remove `ADMIN_PASSWORD` (and optionally
  `ADMIN_EMAIL`) from the runtime environment, restart/re-run preflight:
  `ready: true`, `existing_users >= 1`, `bootstrap_credentials_present: false`,
  `runtime_auth_policy_error: null`.
- Common failures:
  - `auth_enabled: false` → `Production runtime requires authentication…`
  - no users + missing creds → `Production runtime requires an admin account…`
  - weak password → password-policy message in `runtime_auth_policy_error`
  - invalid expiry → `invalid auth configuration: token_expiry_days…`

---

## Enablement procedure

1. **Backup** existing `data/auth/` (if present) securely; confirm HTTPS /
   reverse-proxy / tunnel plan (never expose raw uvicorn on the public internet).
2. **Configure runtime secrets** in the deployment environment:
   `VEDA_RUNTIME_ENV=production`, `VEDA_AUTH_ENABLED=true`, strong
   `ADMIN_EMAIL`/`ADMIN_PASSWORD`, optional `VEDA_CORS_ORIGINS`.
3. **Run preflight** (`py -3.11 -m backend.auth.preflight`); require exit `0`.
4. **Start backend** behind the TLS reverse proxy/tunnel:

   ```powershell
   py -3.11 -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
   ```

   Build/serve the frontend over HTTPS with `/api` routed to the backend.
   First startup bootstraps the admin from env; check logs contain no password
   or token values.
5. **Remove `ADMIN_PASSWORD`** (and optionally `ADMIN_EMAIL`) from the running
   environment after successful first boot, restart, and re-run preflight.
6. **Run post-enable smoke checks** (repeat of `docs/auth-live-smoke`):

| Check | Expected |
|---|---|
| `GET /api/health` (no token) | `200` |
| `GET /api/auth/me` (no token) | `200 {"enabled": true, "user": null}` |
| `GET /api/rsi-cross/status` (no token) | `401` |
| `GET /api/broker/status` (no token) | `401` |
| `POST /api/auth/login` valid admin | `200` token + user |
| `GET /api/auth/users` admin Bearer | `200` |
| `GET /api/auth/users` trader Bearer | `403` |
| `POST /api/auth/logout` Bearer → reuse old token | `200` then `401` |
| `POST /api/auth/setup` in production | `403` |
| Admin `PUT /api/auth/config {"enabled": false}` | `400` |
| Admin `PUT /api/auth/config {"token_expiry_days": 0}` | `400` |
| `WS /ws/live` no token with auth enabled | closed `1008` |
| `WS /ws/live?token=<session>` | tick received |
| Browser `/rsi-cross/screener` unauthenticated | redirect `/login`, return after login |
| Browser sign out / revoked session | local session cleared, redirect `/login`, old token `401` |
| Login page network panel | no pre-login `/voice/tts` 401s (Phase 3 slice 1 lazy-gating) |

7. **Operate:** rotate admin password via `PUT /api/auth/me/password`; rotate
   API keys via `/api/auth/api-keys`; shorten/lengthen session lifetime within
   1–90 days via admin config; monitor auth logs; keep `data/auth/` backups
   encrypted and access-restricted.

---

## Rollback / incident handling

- **Never disable auth in production to work around an outage** — startup
  policy refuses it and the API guard rejects API disablement. Fix config or
  roll back the deployment release instead.
- Keep a pre-change backup of `data/auth/users.db` and `auth_config.json` so an
  admin lockout can be handled offline; do not delete the user database.
- A logged-in admin can change their own password (`PUT /api/auth/me/password`);
  suspend compromised users via admin endpoints and revoke API keys; logout
  revokes the current session; shorten `token_expiry_days` (1–90) to age out
  other sessions sooner.
- If the frontend is cross-origin and login calls fail CORS, fix
  `VEDA_CORS_ORIGINS` to the exact HTTPS origin and restart; do not broaden to
  `*` with credentials enabled.

---

## Local development

Local stays unchanged: `data/auth/auth_config.json` is `{"enabled": false,
"token_expiry_days": 7}` (two original local users after smoke cleanup), no
production auth env vars in `.env`, and `VEDA_RUNTIME_ENV` defaults to `local`.
As of 2026-12-28, the local UI still shows a sign-in page even when enforcement is
disabled, and `AuthGate` preserves a locally stored login user so an existing local
account can switch roles/preview Admin Console. This is a local UI convenience only:
production still fails closed when auth is disabled and all production rules above
remain unchanged.
The temp admin/trader live smoke completed 19/19 checks in commit `2139d785`.

## Verification in this slice

- `tests/test_production_auth_enablement.py`: **9 passed** (preflight read-only
  and failure modes, weak password, existing-admin path, production config API
  guards, token-expiry bounds, CORS parser, WebSocket auth allow/deny).
- `tests/test_auth_governance.py`: **12 passed** (existing auth policy and
  bootstrap tests).
- Preflight CLI: local report `ready: true`, `existing_users: 2`, exit 0;
  production + auth-disabled report `ready: false`, exit 1, DB mtime unchanged,
  `auth_config.json` unchanged.
