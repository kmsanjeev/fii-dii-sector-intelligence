# AUTH HARDENING (Frontend Axios + AuthGate)

## Project

FII/DII Capital Flow Intelligence Platform

---

# Status

COMPLETE - 2026-12-25 (auth remains disabled by default in local config)

---

# Scope

Platform-wide frontend auth hardening before enabling production
authentication. Research-only semantics unchanged; no broker order changes.

- All 67 raw `fetch()` calls across 12 page/store files converted to the
  shared axios client (`frontend/src/api/client.ts`, base URL `/api`).
- Removed the obsolete global `window.fetch` monkeypatch in
  `frontend/src/main.tsx`.
- Shared auth session helpers: `getStoredToken`, `getStoredAuthUser`,
  `storeAuthSession`, `clearAuthSession`, `fetchAuthMe`, `loginRequest`,
  `logoutRequest`, `getApiErrorDetail`.
- 401 response interceptor on both `api` and `chatApi`: clears
  `cfip_token`/`cfip_user` and dispatches `cfip:auth-expired` for any 401
  outside `/auth/login`, `/auth/setup`, `/auth/me`.
- `AuthGate` (`frontend/src/components/auth/AuthGate.tsx`):
  - calls `GET /api/auth/me` on mount;
  - auth disabled -> renders the app (clears stale local session);
  - auth enabled + valid user -> renders the app and syncs stored user;
  - auth enabled + no/expired session -> redirects to `/login` preserving the
    intended path in location state;
  - network/5xx verification failure -> fail-closed error state with Retry.
- `/login` is now a public full-page route outside `AppShell`; logged-in users
  and auth-disabled environments redirect to `/` or the preserved `from` path.
- Logout now sends the stored Bearer token through axios so backend sessions
  are actually revoked (previously raw fetch omitted the Authorization header),
  clears local session, and notifies `AuthGate`/`AppShell`.
- `AppShell` listens to custom auth/storage events and shows the signed-in
  user/role when auth is enabled.
- React Query global retry skips 401/403 responses.

## Backend bootstrap contract

`backend/auth/middleware.py` `_PUBLIC` now includes:

- `GET /api/auth/me` — public bootstrap: auth disabled -> `{enabled:false,user:null}`;
  auth enabled + valid Bearer token -> `{enabled:true,user:{...}}`; auth enabled
  without a token -> `{enabled:true,user:null}` (HTTP 200, avoids a 401 loop).
- `POST /api/auth/logout` — public; revokes the Bearer session token when
  provided. Protected routes still return 401 when auth is enabled and no valid
  token is supplied.

## Auth-enabled-safe downloads & streams

- Portfolio CSV template downloads through `api.get(..., {responseType:'blob'})`
  instead of a plain `<a href>` (which cannot carry Bearer auth).
- DataControl backfill/backup SSE streams use `streamSse()` over the
  authenticated axios client instead of `EventSource` (EventSource cannot send
  Authorization headers).
- Added `/api/health` alias in `backend/main.py` for the Vite-proxied Settings
  health card (`/health` remains public).

## Tests / Verification

- Backend: `tests/test_auth_governance.py` **12 passed** (includes public
  `/api/auth/me` with auth enabled, authenticated `/api/auth/me`, logout token
  revocation, auth-disabled `/api/auth/me`).
- Frontend: `npx tsc -p tsconfig.app.json --noEmit` clean; `npm test`
  **10 files / 47 tests passed**, including new `AuthHardening.test.tsx`
  (AuthGate allow/redirect/valid session, 401 clear + redirect, failed-login
  isolation, Bearer header on logout, SSE parser, login flow + error detail)
  and updated route/veda mocks.
- Raw `fetch(` calls in `frontend/src` production files: **0**;
  `EventSource` usages: **0**; global `window.fetch` wrapper removed.
- Live browser check (auth disabled locally, `auth/me -> {enabled:false,user:null}`):
  13 routes load with no auth/session errors and no failed `/api` calls;
  `/login` redirects to `/`; all converted pages render real content without
  401s.

## Local vs production

- Local `data/auth/auth_config.json` remains `{"enabled": false}` (gitignored);
  `data/auth/users.db` untouched by verification.
- Auth-enabled behavior is verified by backend `TestClient` auth-enabled tests
  and frontend axios-adapter/unit tests; before production enablement still
  perform a live auth-enabled smoke test with a real admin/trader account,
  enable auth in config/env, and confirm `/login` redirect + logout revocation.

## Remaining follow-ups

- DataControl / Settings / Portfolio functional revamp (provider health/config
  UI) and broker MCP/REST evaluation remain separate Phase 3 items.
- Legacy pre-existing `/api/health` indicator is now wired via `/api/health`.
