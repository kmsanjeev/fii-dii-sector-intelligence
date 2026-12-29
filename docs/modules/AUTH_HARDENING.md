# AUTH HARDENING (Frontend Axios + AuthGate)

## Project

FII/DII Capital Flow Intelligence Platform

---

# Status

COMPLETE - 2026-12-25, updated 2026-12-28 (auth remains disabled by default in local config)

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
  - auth disabled -> renders the app and preserves a locally stored login user
    (no server-side enforcement; allows local role switching/preview);
  - auth enabled + valid user -> renders the app and syncs stored user;
  - auth enabled + no/expired session -> redirects to `/login` preserving the
    intended path in location state;
  - network/5xx verification failure -> fail-closed error state with Retry.
- `/login` is a public full-page route outside `AppShell`; when auth is enabled,
  logged-in users redirect to the preserved `from` path. When auth enforcement is
  disabled, the login form remains available so an existing local account can
  sign in and switch roles; the page shows a helper note instead of auto-redirecting.
- The login screen uses the RSI Cross split desk-paper layout (dark visual rail +
  warm paper form panel, Instrument Sans / IBM Plex Mono fonts) and a show/hide
  password toggle. The topmost regime status line carries an icon-only login
  action aligned above the Veda button when signed out (transparent animated 3D
  user avatar `public/icons/user-3d-motion.svg`).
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
  all converted pages render real content without 401s. (Historical note: at the
  time `/login` redirected to `/`; from 2026-12-28 the local login page remains
  available for local account/role switching.)

## Live auth-enabled smoke (2026-12-25, PASSED)

Run against the live backend (8001) + frontend (5173) with temporary smoke
admin/trader users; auth was temporarily enabled and then restored.

- **19/19 checks passed:** anonymous `/api/auth/me` returns
  `{enabled:true,user:null}`; anonymous protected `/api/rsi-cross/status` -> 401;
  browser `/rsi-cross/screener` unauthenticated -> `/login`; UI login returns to
  intended `/rsi-cross/screener` and loads real data; session stored; Admin page
  + `/api/auth/users` 200 with admin token; Sign out -> `/login`, local session
  cleared, old token now 401; after logout `/portfolio` redirects to `/login`;
  login returns to `/portfolio`; server-side session deletion while page is open
  -> next SPA API 401 cleared session and redirected to `/login`; trader login
  200, RSI status 200, admin users route 403, logout 200 + token revoked 401.
- Expected 401s only: pre-login veda TTS prefetch (2 requests fired at module
  import before login) and the deliberate revoked-session research call; no page
  errors.
- Cleanup verified: temp users/sessions removed (`user_count 2 -> 2`) and
  `data/auth/auth_config.json` restored to `{"enabled": false}`.
- Minor follow-up: lazy-gate Veda TTS prefetch until after auth is ready to remove
  the two expected 401 console warnings on the login page. **DONE 2026-12-25
  (Phase 3 slice 1):** prefetch now arms only after `refreshCapabilities()`
  succeeds, and is skipped when `voice_enabled === false`
  (`vedaStore.ts`, `vedaStore.test.ts` 11 passed).

## Local vs production

- Local `data/auth/auth_config.json` remains `{"enabled": false}` (gitignored);
  `data/auth/users.db` has only its original users after smoke cleanup.
- Auth-enabled flow is now verified by backend `TestClient` tests, frontend
  axios-adapter unit tests, and the live auth-enabled browser/API smoke above.
  Production enablement requires deployment config/env (`VEDA_RUNTIME_ENV=production`,
  `VEDA_AUTH_ENABLED=true`), first-boot admin bootstrap credentials, and
  HTTPS/tunnel exposure — see the step-by-step runbook in
  `docs/modules/PRODUCTION_AUTH_ENABLEMENT.md` (Phase 3 slice 2, 2026-12-25),
  including the read-only `py -3.11 -m backend.auth.preflight` CLI,
  WebSocket `/ws/live` token auth, production config-API guards and
  `VEDA_CORS_ORIGINS`.

## Remaining follow-ups

- DataControl / Settings / Portfolio functional revamp slice (provider
  health/config UI, dynamic pipeline stages, Portfolio broker-sync strip):
  **DONE 2026-12-25 (Phase 3 slice 1)** — see `docs/modules/RSI_CROSS.md`.
- [DONE 2026-12-25 Phase 3 slice 2] Broker MCP/REST evaluation decision
  (`docs/decisions/ADR-026-Broker-MCP-REST-Evaluation.md`) and production auth
  enablement runbook/config hardening (`docs/modules/PRODUCTION_AUTH_ENABLEMENT.md`,
  `backend/auth/preflight.py`, WebSocket auth, config-API guards,
  `VEDA_CORS_ORIGINS`); only operator deployment activation remains.
- [DONE 2026-12-25] Lazy-gate Veda TTS prefetch for an unauth login page
  (cosmetic 401 console warnings).
- Legacy pre-existing `/api/health` indicator is now wired via `/api/health`.

## 2026-12-28 — Login UI & Local Role Switch

- **Login page redesigned** to the RSI Cross split desk-paper auth screen; fonts copied
  to `frontend/public/fonts/` and loaded as Auth Instrument Sans / Auth IBM Plex Mono.
  Show/hide password toggle added; error alert, submit loading state and `from` redirect
  preserved.
- **Login action relocated** to the topmost status line (`RegimeBanner`) at the far right
  above the Veda button; icon-only, transparent animated 3D user asset, hover zoom-in.
  Shown when signed out; signed-in users keep role/email/Sign out in header.
- **Auth-disabled local mode:** `LoginPage` no longer redirects when `/auth/me` returns
  `enabled:false`; `AuthGate` keeps a locally stored `cfip_user` when enforcement is off.
  Existing local account can sign in to switch role/preview Admin Console. Backend
  production auth policy and auth-enabled semantics are unchanged.
- **Verification:** `AuthHardening.test.tsx` + `AppRouteBaseline.test.tsx` 21 passed;
  broader frontend auth/settings run 38 passed; `npx tsc -b` clean; `vite build` passed.
