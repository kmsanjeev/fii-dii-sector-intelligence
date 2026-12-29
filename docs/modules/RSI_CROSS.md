# RSI CROSS

## Project

FII/DII Capital Flow Intelligence Platform

---

# Module Overview

Native research module rebuilding the standalone RSI Cross Screener inside the
platform. It computes TradingView-style RSI(14) and SMA(14) of RSI and detects
crosses for NSE cash equities and stock futures (EOD + live cash snapshot).

The old standalone Flask terminal (`D:\Projects\rsi-cross`) was deleted on
2026-12-29 after native parity (2.66 GB freed); no old app code or data is
imported and no runtime/data dependency remains. The native module is
authoritative.

---

# Status

PHASES 0-3 + CA DATA-QUALITY + AUTH HARDENING + BROKER MCP CONNECTIONS COMPLETE - 2026-12-25

| Phase | Scope | Status |
|-------|-------|--------|
| Phase 0 | Roles admin/trader, `mcp` dependency, config/data namespace, `.gitignore`, ADR-025, registry | DONE (2026-12-24) |
| Phase 1 | `engines/rsi_cross/`: futures builder, cash loader, indicators, DuckDB store, NSE MCP provider, FastAPI router, refresh stage, tests | DONE (2026-12-25) |
| Phase 2 | Dark React workspace `/rsi-cross`, shared chart + RSI pane, saved screens, CSV export UI, suspect-drop banner | DONE (2026-12-25) |
| Data-quality | CA acquisition Brotli/fail-loud fix, non-equity bonus parser fix, 2026 CA refresh, legacy pre-2016 split/combo parser backfill, full rebuilds | DONE (2026-12-25) |
| Auth hardening | Axios-only API access (67 raw fetch removed), AuthGate, 401 interceptor, logout revocation, authenticated SSE, public auth bootstrap | DONE (2026-12-25) |
| Phase 3 slice 1 | TTS prefetch lazy-gating; DataControl full-stage status + mount fix + RSI Cross data-quality card; Settings live provider health/config; Portfolio broker-sync strip | DONE (2026-12-25) |
| Phase 3 slice 2 / spike | Broker MCP/REST evaluation decision (ADR-026: Dhan-first REST/WebSocket entitlement-gated, no broker MCP, Zerodha fallback, HDFC Sky rejected, CSV/local/NSE MCP retained); production auth runbook/config hardening (preflight CLI, WS auth, config guards, configurable CORS) | DONE (2026-12-25) |
| Broker MCP addendum | Dhan MCP (OAuth 2.1 + PKCE + dynamic client registration), Zerodha Kite MCP (OAuth 2.1 + PKCE + DCR, no refresh grant, tool+mode guards) and HDFC Sky MCP (Login tool + 2FA, session verify) read-only broker connections; encrypted MCP auth store; sync engine + provider fabric + Settings/Broker/Portfolio integration (ADR-027; supersedes ADR-026's no-broker-MCP / HDFC-rejected points) | DONE (2026-12-25) |
| External operator follow-ups | Interactive broker login/2FA per account (Dhan OAuth, Zerodha Kite OAuth, HDFC Sky login + 2FA) to complete live MCP connection + post-login sync check; Dhan Data API entitlement activation (REST/intraday validation); production deployment env/HTTPS auth enablement (`VEDA_PUBLIC_BASE_URL` / `VEDA_FRONTEND_URL` for MCP OAuth) | OPERATOR ACTION |

---

# Phase 1 Delivered (2026-12-25)

**Engine (`engines/rsi_cross/`)**
- `indicators.py` - copied/adapted RSI(14) SMA-seeded Wilder RSI, SMA(14) of RSI,
  cross detection/age, weekly resample, shared screener row builder (roll-safe
  OI change, 52W position), chart payload/SVG helpers.
- `futures_builder.py` - NSE F&O bhavcopy parser for both legacy (`FUTSTK`) and
  UDiFF (`STF`) schemas; stock-futures only; nearest expiry > `roll_days` (3)
  with expiry-day fallback; ratio back-adjustment at rolls; split/bonus
  adjustment from platform derived corporate actions; suspicious drop detector.
- `cash_loader.py` - platform `stock_history` parquet reader (handles `M&M`
  symbol paths), classification loader (sector/theme/industry).
- `nifty.py` - Nifty 50 spot history cache (`data/rsi_cross/cache/nifty50_daily.parquet`)
  via NSE historical index API (`nselib`, Brotli workaround), yfinance fallback,
  local-cache fallback, SMA(200) regime (`Above SMA200` / `Below SMA200`).
- `nse_mcp.py` - copied NSE MCP read-only client (live quote, bulk quotes, cash
  screener, live snapshot) wired to `cfg.RSI_CROSS_NSE_MCP_CACHE_DIR`; added
  `raw_quotes()` for platform-history cash screening.
- `store.py` - DuckDB schema `rsi-cross-1.0` (7 tables: meta, futures_contracts,
  futures_bars, futures_snapshots, universe, cash_bars, nifty_daily),
  pre-write reconciliation validation, temp-file atomic replace, read helpers.
- `builder.py` - orchestrates full / incremental builds; writes `data/rsi_cross/rsi_cross.duckdb`;
  exposes `build_rsi_cross_db()` and CLI.
- `service.py` - DuckDB-backed futures screener/dashboard/detail/CSV, live cash
  screener from platform cash bars + NSE MCP raw quotes (EOD fallback on quote
  outage), lookup, status/info; lazy reload when the DB file changes.

**API (`backend/routers/rsi_cross.py`, registered in `backend/main.py`, all
routes `Depends(require_auth)`):**

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/rsi-cross/status` | build/store status, counts, Nifty regime, warnings, suspect drops |
| GET | `/api/rsi-cross/dashboard` | daily/weekly aggregates, tabs, buckets, signal rows |
| GET | `/api/rsi-cross/screener` | futures EOD / live cash screener (filters, sort, pagination) |
| GET | `/api/rsi-cross/export.csv` | CSV export (old columns + Sector, Theme) |
| GET | `/api/rsi-cross/symbols/{slug}` | futures continuous detail + chart payload/SVG |
| GET | `/api/rsi-cross/cash/rows` | live cash rows (formatted cells, `Cache-Control: no-store`) |
| GET | `/api/rsi-cross/cash/pulse` | compact live cash summary for dashboard |
| GET | `/api/rsi-cross/live-quotes` | bulk live NSE cash quotes |
| GET | `/api/rsi-cross/live/{slug}` | live NSE cash snapshot for one symbol |
| GET | `/api/rsi-cross/lookup` | symbol lookup -> slug/record |

**Refresh stage:** `1G_rsi_cross` added to `engines/orchestration/daily_refresh.py`
after `1F_stock_history` (module `engines.rsi_cross.builder`, timeout 900s,
incremental when the DB exists); DataControl sections/labels and
`/api/data/status` (`rsi_cross`) report the derived DuckDB.

**Real-data build (2026-12-24 data):**
- Full 5-year build: 1,256 F&O files -> 721,505 contract rows -> **249,615
  continuous bars** (307 historical symbols), **218 active F&O stock futures**
  -> **436 snapshots** (1D + 1W), **107,687 cash bars** (5-year window trimmed
  to 500 bars/symbol), **1,262 Nifty days**, all latest **2026-12-24**; runtime
  493.85s (`--years 5 --full`), output ~61 MB.
- Incremental rebuild: re-read 6 overlap files, same counts, meta `mode=incremental`.
- Nifty regime: **Above SMA200** (close 25,280.40, SMA200 24,019.26).
- Daily snapshot: **11 cross-ups / 13 cross-downs**; futures-vs-cash daily
  return correlation over 216 active symbols: median 0.975, min 0.883.
- Real NSE MCP live quote call verified (RELIANCE 1,228.80 / TCS 2,474.90,
  market closed status, timestamp 24 Dec 2026 16:00 IST).
- Build command: `py -3.11 -m engines.rsi_cross.builder --years 5 --full`
  (incremental default when DB exists; `--skip-nifty-fetch` uses cache only).

**Data-quality warning (historical, resolved 2026-12-25 for splits/bonus):**
platform `nse_corporate_actions_derived.csv` had ended at 2026-08-31, missing
recent actions (BOSCHLTD 2026-12-23 bonus+split, TECHM 2026-11-30 bonus, VEDL
2026-04-30 demerger, POLICYBZR 2026-09-24). Builder detects single-day
continuous-futures drops <= -25% and stores `suspect_drops` + a warning in
meta/status (14 events on 2026-12-24 data). See Data-Quality Refresh below:
BOSCHLTD and TECHM are now corrected and the list is down to 12 events.

**Tests:** 47 tests under `tests/rsi_cross/` (indicators/chart, legacy+UDiFF
parser, ratio roll back-adjust + CA, suspicious drop detector, DuckDB store
validation/idempotency/incremental, service filters/cash fallback/detail/dashboard,
NSE MCP live/snapshot/cache, FastAPI router + auth gate). Frontend tsc clean,
29 Vitest tests pass (DataControl stage label update).

---

# Phase 2 Delivered (2026-12-25)

**Shared chart (not KLineChart Pro):**
- Extracted the platform's in-page lightweight-charts chart from
  `frontend/src/pages/StocksPage.tsx` into
  `frontend/src/components/platform/SharedPriceChart.tsx` (7 timeframes
  5M/15M/1H/1D/1W/1M/3M, Reset, Snapshot, crosshair OHLCV footer, CA markers,
  Full Chart link). `StocksPage` now renders the shared component unchanged in
  behaviour; RSI Cross uses the same component.
- `mode="rsi_futures"` hides intraday buttons and adds an RSI(14) +
  SMA(14-of-RSI) lower pane (lightweight-charts pane 1, 30/50/70 guides) and
  the most recent 10 cross arrows; footer shows RSI/MA values; no `/fullchart`
  link in RSI workspace mode.
- `GET /api/charts/ohlcv?mode=rsi_futures` reads `data/rsi_cross/rsi_cross.duckdb`
  continuous futures, resamples 1D/1W/1M/3M, computes RSI/SMA/cross flags and
  returns bars with `rsi`, `rsi_ma`, `cross_up`, `cross_dn`; cash mode unchanged.
  Intraday futures request returns 400; missing DB returns 503.

**React workspace (parent dark theme, inside AppShell):**
- `frontend/src/api/rsiCross.ts` — typed axios client for all `/api/rsi-cross/*`
  endpoints + CSV download helper.
- `frontend/src/pages/rsi-cross/shared.tsx` — tokens, header/tabs/status chips,
  warning banner, formatters, market-hours helper (`09:00–15:45 IST`), saved
  screen summary helpers.
- `/rsi-cross` (`DashboardPage.tsx`) — Market Desk landing: context strip with
  NSE cash status / IST loaded time / Nifty regime / lookup; 5-cell ribbon;
  Signals tabs + enriched top-5 table; market breadth; async live cash pulse
  (auto-refresh 20s only during equity hours); saved screens; data-quality
  warning banner.
- `/rsi-cross/screener` (`ScreenerPage.tsx`) — Live cash / Futures EOD toggle,
  1D/1W, search, sector, signal/trend, RSI range, sortable columns, pagination,
  futures Cash LTP via live quotes, volume arrows with % tooltips, OI/ΔOI%
  (roll supported), 52W range, suspect-row badges, CSV export, saved-screen
  select/apply/delete/save; live cash auto-refresh gated to market hours and
  backend fallback notice.
- `/rsi-cross/symbol/:slug` (`SymbolPage.tsx`) — futures metrics header
  (RSI/MA/gap/change, signal/age, OI/ΔOI%, volume, 52W, Nifty regime), shared
  chart in RSI futures mode, recent crosses table, recent EOD bars table,
  symbol-specific corporate-action warning.
- AppShell nav entry **RSI Cross**; routes `/rsi-cross`, `/rsi-cross/screener`,
  `/rsi-cross/symbol/:slug`.

**Saved screens backend:** `engines/rsi_cross/saved_screens.py` (SQLite at
`data/rsi_cross/saved_screens.sqlite3`, per-user owner isolation, name 2–80
chars, single-line query <= 1000 chars, duplicate name 409). Endpoints:
`GET /api/rsi-cross/screens`, `POST /api/rsi-cross/screens`,
`DELETE /api/rsi-cross/screens/{id}` (all require auth).

**Verification:** backend `tests/rsi_cross` **51 passed**; frontend tsc clean,
**9 files / 36 tests passed**; Playwright E2E verified dashboard (218 live cash
pulse, tabs/ribbon/lookup), screener (cash 218, futures 218, filters/sort/weekly,
saved create/apply/delete, CSV download), symbol page (shared chart canvas, RSI
pane, 1W 79 bars, recent crosses/bars), StocksPage chart regression, zero
horizontal overflow at 1514×723 and 1366×768; one pre-existing StocksPage React
key warning observed (not from RSI Cross).

**Known follow-ups:** 12 remaining suspect-drop symbols (demergers/schemes or
events without a clean NSE ratio; see Data-Quality Refresh below); Phase 3
DataControl/Settings/Portfolio revamp and auth hardening; broker MCP/REST
evaluation for intraday + portfolio.

---

# Phase 3 Delivered — Slice 1 (2026-12-25)

**Veda TTS prefetch lazy-gating**
- Removed module-import `/voice/tts` greeting/filler prefetch from `vedaStore.ts` (the two expected 401s on the public login page when auth is enabled). Prefetch is armed only after `refreshCapabilities()` succeeds and is skipped when `voice_enabled === false`; language switches prefetch only after bootstrap.
- Tests: `vedaStore.test.ts` 11 passed (lazy before bootstrap, prefetch after capabilities, disabled-voice skip/resume, language switch).

**DataControl**
- `GET /api/pipeline/status` now merges the current 44-stage registry (`STAGES` + `STAGE_SECTIONS` from `engines/orchestration/daily_refresh.py`) with the saved run snapshot: stages added after the snapshot (e.g. `1G_rsi_cross`) appear as `PENDING` with `label` / `section` / `order` / `timeout_s`; retired saved stages remain at the end under `Other`.
- DataControl renders all stages and sections dynamically from the API (previously a hardcoded 29-stage subset hid FPI, 7B, WL1, AF, KU, R1–R4, SA1 and V2 stages); removed misleading proxy status mappings for `13B_faiss_indexer` / `20_portfolio`.
- Removed the mount-time `POST /api/data/kill` that could terminate a running engine just by opening DataControl; backup target fallback no longer shows a hardcoded drive path; added an **RSI Cross Data Quality** card (latest bar, active symbols/bars, Nifty regime, suspect drops, build mode/schema, workspace link).

**Settings functional revamp**
- New `GET /api/chat/providers` returns the ordered Veda provider chain (name, model, env var name, base URL, configured flag, auth mode, primary) without any secret values.
- `SettingsPage` now uses live queries: `/api/health`, `/api/auth/me`, `/api/broker/status`, `/api/broker/providers`, `/api/chat/providers`, `/api/chat/capabilities`, `/api/pipeline/status`.
- Replaced stale hardcoded content (Groq `llama-3.3-70b-versatile`, 100k tokens/day, Anthropic sentiment, localhost:8001, “10 alert types”, static “API ONLINE”) with actual platform/session/auth state, live provider chain (OpenCodeGo primary → Nvidia → …), provider-fabric table with connection/entitlement states, a capability resolver (`POST /api/broker/providers/resolve`), manifest-only broker cards (Zerodha Kite / HDFC Sky shown as manifest-only instead of “Coming soon”), Dhan encrypted auth flow, Veda capability-policy badges, pipeline schedule and environment-managed alert note. No secrets are returned or displayed.

**Portfolio**
- Added a broker sync strip driven by `/api/broker/status`: shows connected broker/client/holdings/last-sync; when connected, **Sync Holdings + Trades** calls `POST /api/broker/sync-trades` and invalidates portfolio/transactions queries; when disconnected, links to `/settings` and `/broker` while CSV import remains in-page.

**Verification**
- Backend: `tests/test_phase3_platform_revamp.py` **5 passed**; `tests/test_auth_governance.py` 12 + Veda provider/chat tests 25 + RSI Cross **51 passed**; `py_compile` clean.
- Frontend: **13 files / 59 tests passed** (`SettingsPage.test.tsx` 3, `DataControlPage.test.tsx` 3, `PortfolioPage.test.tsx` 2, `vedaStore.test.ts` 11, plus existing suites); `tsc -p tsconfig.app.json --noEmit` clean; targeted `oxlint` on changed files exit 0. (Repo-wide `npm run lint` still scans `node_modules.pre-npm-ci-*` and exits 1 — pre-existing.)
- Live on 8001 after backend restart: `/api/pipeline/status` → 200, **44 stages**, `1G_rsi_cross` = `PENDING` (`Daily Acquisition`, order 7); `/api/chat/providers` → 200, **10/10 configured**, primary `OpenCodeGo`; `/settings`, `/data`, `/portfolio` rendered real data in the browser with **zero console errors** and confirmed content (OpenCodeGo/DhanHQ/fabric, RSI Cross Data Quality card, 1G stage, Event Calendar stage, Portfolio sync bar).

**Remaining Phase 3** — delivered in Slice 2 below.

---

# Phase 3 Delivered — Slice 2 (2026-12-25)

**Broker MCP/REST evaluation decision — `docs/decisions/ADR-026-Broker-MCP-REST-Evaluation.md`**

- Reviewed existing provider-fabric / intraday-provider-access RX1 docs plus live read-only state on 2026-12-25:
  - Dhan: `authenticated: true`, `data_plan: DEACTIVE`, `data_validity: NA`, `runtime_health: ENTITLEMENT_BLOCKED`; all historical/quote/options probes `DATA_ENTITLEMENT_REQUIRED`; `live_stream: LIVE_SESSION_VALIDATION_PENDING`; `orders_called: false`.
  - Resolver live: `INTRADAY_HISTORY` / `LIVE_QUOTE` / `LIVE_LTP` → `AUTHORIZED_LIVE_PROVIDER_REQUIRED`; `HOLDINGS` / `POSITIONS` / `FUNDS` / `TRADES` → `NO_CONFIGURED_PROVIDER`; `PORTFOLIO_IMPORT` → `local-governed` (alt `csv-import`); `ORDER_EXECUTE` → none.
  - Credential split: `DhanAuthManager` keyring enrollment vs `sync_engine` `broker_auth.json` (fabric shows Dhan CONNECTED while `/api/broker/status` reports disconnected when only keyring is enrolled).
- **Decision:** reject broker MCP servers for this cycle (no official/validated broker MCP in the fabric; community MCP servers unvetted); use the direct **Dhan REST/WebSocket** adapter through the provider fabric first, strictly entitlement-gated. **Zerodha Kite** = fallback adapter candidate only after Dhan path validated; **HDFC Sky** rejected for now (`POLICY_REVIEW_REQUIRED`, zero advertised capabilities); CSV import stays as interim portfolio path; local-governed EOD + NSE MCP remain RSI Cross research/EOD authorities. No orders; `ORDER_EXECUTE` stays unresolvable. No new adapter/MCP code in this slice.
- Next external actions: activate Dhan Data API plan → rerun `scripts/validate_intraday_provider_access_rx1.py` + bounded live-session validation → unify Dhan keyring/`broker_auth.json` credential lifecycle before calling portfolio sync broker-backed; only then enable intraday timeframes in shared chart.

**Production auth enablement runbook/config — `docs/modules/PRODUCTION_AUTH_ENABLEMENT.md`**

- Added `backend/auth/preflight.py` (`py -3.11 -m backend.auth.preflight`): read-only preflight printing a secret-free JSON report; exits 0 when runtime auth policy passes, 1 otherwise; does not create `data/auth/users.db`.
- Hardened auth config/startup:
  - `validate_token_expiry_days` enforces integer 1–90; `validate_runtime_auth_policy` validates production token expiry before user/bootstrap checks (optional `user_count_override` for read-only preflight).
  - `PUT /api/auth/config`: rejects invalid `token_expiry_days`; rejects `enabled: false` in production via API (deployment config/restart required).
  - WebSocket `/ws/live`: now requires a valid session/API key when auth is enabled (`?token=`, `?api_key=`, Authorization Bearer or X-API-Key), else closes with `1008`; handled dynamically in the endpoint because `/ws/live` is a WebSocket scope; removed `/ws/` from HTTP `_is_public`.
  - CORS allowlist configurable via `VEDA_CORS_ORIGINS` (`cfg.parse_cors_origins()`), defaults to local dev ports (`localhost:3000/5173/5174`); same-origin tunnel/reverse-proxy deployments need no override.
- Runbook covers env table (`VEDA_RUNTIME_ENV=production`, `VEDA_AUTH_ENABLED=true`, `ADMIN_EMAIL`/strong `ADMIN_PASSWORD`, optional `VEDA_CORS_ORIGINS`), first-boot admin bootstrap + removing `ADMIN_PASSWORD` after boot, read-only preflight examples, HTTPS/reverse-proxy start, post-enable smoke matrix (API/browser/WS/TTS), rollback/incident handling, and local stays `enabled: false`.

**Verification (Slice 2)**
- `tests/test_production_auth_enablement.py`: **9 passed** (preflight read-only/failure/weak-password/existing-admin, production config-API guards, token-expiry bounds, CORS parser, WS auth allow/deny); `tests/test_auth_governance.py`: **12 passed**; `py_compile` clean.
- Preflight CLI local: `ready: true`, `existing_users: 2`, exit 0, `auth_config.json` unchanged + DB mtime unchanged; production + auth-disabled: `ready: false`, policy error, exit 1, no DB mutation.

---

# Broker MCP Connections — Post-Phase 3 Addendum (2026-12-25)

Owner request: add HDFC Sky in broker and connect brokers through **HDFC Sky MCP** and **Dhan MCP**,
then extend the same read-only MCP connection to **Zerodha Kite** (official hosted Kite MCP).
Decision recorded in `docs/decisions/ADR-027-Broker-MCP-Connections.md` (supersedes ADR-026's
no-broker-MCP / HDFC-rejected points for read-only MCP); operations guide in
`docs/modules/BROKER_MCP_CONNECTIONS.md`.

**Backend**
- New `engines/broker/mcp_broker.py`: encrypted MCP auth store (`data/portfolio/broker_mcp_auth.json`,
  Fernet via existing broker key / `VEDA_BROKER_CREDENTIAL_SECRET`), minimal Streamable-HTTP MCP
  client (JSON + SSE), shared **OAuth 2.1** flow (dynamic client registration → `/authorize` PKCE
  S256 + state → public callback → token exchange) for **Dhan** (refresh tokens supported) and
  **Zerodha Kite MCP** (`https://mcp.kite.trade/mcp`, scope `default`, no OAuth refresh grant —
  expiry marks reauth; callback validates `session(mode=status)` authenticated), **HDFC Sky MCP**
  (no transport auth; `Login` tool returns HDFC Sky Open API login URL with `api_key`/`token_id`,
  same `mcp-session-id` becomes authorised after browser login + 2FA; `verify` calls read-only
  `fetchHoldings`), holdings/trade normalizers, `McpBrokerAdapter`.
- Read-only allowlists enforced before network calls: Dhan allows `portfolio_agent_tool`,
  `orderbook_agent_tool`, `tradebook_agent_tool`, `margin_agent_tool`, `market_data_agent_tool`,
  `historical_data_agent_tool`, `search_agent_tool`; blocks `trading_agent_tool` and
  `alerts_agent_tool`. HDFC Sky allows `fetchHoldings`, `fetchPositions`, `fetchOrders`,
  `fetchMargin`, `fetchLTP`, `getCandleData`, `search`, research/quant tools; blocks
  `createPriceAlert`; `Login` is connect-internal only. Zerodha Kite guards tool **and** `mode`:
  `portfolio` (profile/margins/holdings/positions), `orders` (list/history/trades/all_trades only),
  `gtt` (list only), `market` (read modes), `mutual_funds` (holdings), `session` (status only),
  `help` (key only); blocks `alerts`, `open_kite_view`, and order/GTT/session-logout modes.
- `backend/routers/broker.py`: `GET /api/broker/mcp/status`, `POST /api/broker/mcp/{provider}/connect`
  (`dhan` / `zerodha-kite` / `hdfc-sky`), `POST /api/broker/mcp/hdfc-sky/verify`,
  `DELETE /api/broker/mcp/{provider}`, `GET /api/broker/mcp/dhan/callback` and
  `GET /api/broker/mcp/zerodha-kite/callback` (both added to auth `_PUBLIC`, protected by
  single-use state + PKCE); OAuth callbacks redirect to `/settings?broker=<provider>&mcp=...`.
- `engines/broker/sync_engine.py`: `/api/broker/status` adds `connection_mode`
  (`mcp`/`rest`), `mcp_active_provider`, `mcp_connections`; sync/trades prefer the active MCP
  connection and fall back to legacy REST credentials only when no MCP connection is active;
  provider fabric upserts `mcp-dhan`/`mcp-hdfc-sky`/`mcp-zerodha-kite` connections; `hdfc-sky`
  manifest is `PROVIDER_REVIEWED` with 6 documented-unvalidated capabilities (`HOLDINGS`,
  `POSITIONS`, `FUNDS`, `ORDER_HISTORY`, `LIVE_LTP`, `INTRADAY_HISTORY`); `zerodha-kite` manifest
  is `Kite Connect API / Kite MCP` with `MCP_OAUTH_PKCE` added; Kite sync uses paginated
  `portfolio(mode=holdings, type=full)` and `orders(mode=list)`; `ORDER_EXECUTE` remains
  unresolvable.
- Config: `VEDA_PUBLIC_BASE_URL` (default `http://127.0.0.1:8001`, OAuth redirect URIs for
  Dhan/Kite) and `VEDA_FRONTEND_URL` (default `http://localhost:5173`, OAuth return redirect).

**Frontend**
- Settings broker connections: Dhan card (`Connect with Dhan MCP` OAuth flow, callback banner,
  auto-refresh, reconnect/disconnect), Zerodha Kite card (`Connect with Zerodha Kite MCP` OAuth
  flow, callback banner, auto-refresh, reconnect/disconnect) and HDFC Sky card (`Connect with
  HDFC Sky MCP` opens login/2FA page, `Verify login` + 4s auto-poll, reconnect/disconnect); old
  Dhan REST token form removed; manifest-only list no longer needed (all three brokers have MCP
  cards; unknown future broker manifests still fall back to a card). Broker page and Portfolio
  sync strip copy updated for Dhan/Zerodha Kite/HDFC Sky MCP; existing sync buttons work through
  the active MCP connection.

**Verification (2026-12-25)**
- Backend: `tests/test_broker_mcp.py` **18 passed** (HDFC login→verify→sync→disconnect + expiry
  reauth; Dhan PKCE/state/callback/refresh/sync + blocked tools/actions + action-based text
  holdings/tradebook parsing + UTF-8 SSE decoding + tool-failure/unparseable handling;
  Zerodha Kite PKCE/state/callback/paginated holdings+orders sync/blocked tools+modes/expiry
  reauth without refresh/session-expired reauth; encrypted-store assertions; normalizers;
  router + public callback contract); `tests/test_broker_holdings_portfolio.py` **5 passed**
  (overlay `confidence_score_12m` tolerance, strict-JSON `/api/broker/holdings`, broker
  snapshot merge into Portfolio without double counting, snapshot LTP fallback, empty
  snapshot, NaN-safe `/api/portfolio`); plus `test_broker_security.py` 3,
  `test_production_auth_enablement.py` 9, `test_auth_governance.py` 12,
  `test_phase3_platform_revamp.py` 5, `test_veda_opencode_nvidia_providers.py` 16 →
  **68 passed**; `py_compile` clean.
- Frontend: **13 files / 64 tests passed** (SettingsPage 8 incl. Dhan MCP connect/OAuth open,
  Zerodha Kite MCP connect/OAuth open + callback banner, HDFC connect+verify, callback banner,
  connected/disconnect); `tsc -p tsconfig.app.json --noEmit` clean; targeted `oxlint` exit 0.
- Live on 8001 after restart: `POST /api/broker/mcp/hdfc-sky/connect` → 200 real
  `developer.hdfcsky.com/oapi/v1/login` URL (`api_key` + `token_id` present); verify before login
  → `{connected:false,pending:true}` on real MCP session; `POST /api/broker/mcp/dhan/connect` →
  200 real `mcp.dhan.co/authorize` URL with PKCE `S256`, state and redirect URI; Zerodha Kite
  `POST /api/broker/mcp/zerodha-kite/connect` → 200 real `mcp.kite.trade/authorize` URL from
  dynamic client registration (PKCE `S256`, state, `resource=https://mcp.kite.trade/mcp`,
  `scope=default`); Dhan/Kite deny callbacks → 302
  `/settings?broker=<provider>&mcp=error&reason=oauth_denied`; unsupported provider → 400;
  `/api/broker/providers` shows HDFC Sky 6 capabilities and Kite `MCP_OAUTH_PKCE`; browser
  `/settings` renders all three MCP connect buttons with zero console errors.

**Post-login live fixes (2026-12-25 evening — owner connected Dhan + HDFC Sky)**
- HDFC Sky sync produced 40 holdings with values matching local NSE EOD closes, but Broker
  `/api/broker/holdings` returned 500 (`overlay_intelligence` expected `confidence_score` while
  the pipeline emits `confidence_score_12m`) and Portfolio showed 0 positions/₹0 because
  `portfolio_engine.rebuild()` only read `transactions.csv`. Dhan sync failed
  (`MCP_UNPARSEABLE_PORTFOLIO`) because Dhan's "agent" tools are action/payload based and
  return formatted text (plus SSE responses were decoded as ISO-8859-1, mangling `₹`/emoji).
- Fixes: Dhan action calls (`portfolio_agent_tool action=holdings`,
  `tradebook_agent_tool action=list`) with read-only action guards, text holdings/trades
  parsers and local-cache LTP enrichment; UTF-8 SSE decoding; Dhan `❌` text treated as
  `MCP_TOOL_ERROR`; schema-tolerant overlays + strict-JSON `/api/broker/holdings`;
  `portfolio_engine.rebuild()` merges `broker_holdings.csv` snapshot positions for symbols not
  in the transactions ledger using snapshot LTP fallback; `/api/portfolio` NaN-safe strict
  JSON; trade notes use the real broker prefix.
- Live verified: `POST /api/broker/sync-trades` (active Dhan) → `DONE`, `holdings_count: 184`,
  `trades_imported: 0` (~8.9 s); `/api/broker/holdings` 200 (184 rows, 178 with LTP, value
  ₹35.25L, P&L +₹1.94L); `/api/portfolio` 200 (184 positions, invested ₹33.31L, value ₹35.25L,
  P&L +₹1.94L / +5.82%, avg bull score 48.7); browser `/broker` and `/portfolio` render the
  tables (6 Dhan REIT/InvIT holdings absent from local cache are valued at cost with 0 P&L).
- **Remaining operator action:** HDFC Sky was later disconnected in the runtime store — reconnect
  from Settings to sync HDFC Sky again; complete Zerodha Kite OAuth and test its sync; Dhan
  non-empty tradebook text format is parsed best-effort until a trading day with fills is
  observed.

**Multi-broker books, MTF/F&O positions & UI redesign (2026-12-25, ADR-028)**
- Owner connected both Dhan + HDFC Sky; sync previously pulled only the last-connected broker
  and overwrote the single `broker_holdings.csv`. Fixed: `sync_engine.run()` syncs every
  connected broker independently → `broker_holdings_<provider>.csv` /
  `broker_positions_<provider>.csv` plus combined snapshots rebuilt from all connected brokers;
  result status `DONE`/`PARTIAL`/`FAILED` with `providers` rows; `active_provider` is
  display-only.
- HDFC holdings now use `net_holding_quantity` (free + pledged/MTF shares): 56 securities
  instead of 40 (e.g. ACC 28, ITC 214, EQUITASBNK 684), with 3× retry on HDFC's intermittent
  null-holdings response. Zero-net rows (27) remain excluded.
- Open positions support added for all providers (`portfolio_agent_tool positions`,
  HDFC `fetchPositions(historical|live)`, Kite `portfolio(mode=positions, view=net)`), stored
  and exposed via `/api/broker/positions?broker=…` and `/api/portfolio` `brokers[].open_positions`;
  positions failures are non-fatal (`positions_error`). Both accounts currently report 0 open
  positions, so non-empty F&O parsing is unit-tested but not live-observed.
- `/api/portfolio` now returns `brokers` (separate Dhan / HDFC Sky books with analytics,
  positions, open_positions) + `ledger` + combined `analytics`; `/api/broker/status` adds
  `brokers` and `positions_count`; `/api/broker/holdings?broker=` filters one book.
- Redesign (design skills `redesign-existing-projects` + `frontend-design`): Broker page =
  compact broker status strip + tab/toolbar row (Sync All Brokers, Sync + Import Trades, CSV
  toggle) + dense per-book table + F&O/MTF positions table. Portfolio page = compact 5-card
  KPI summary across all books + broker tabs (Dhan, HDFC Sky) + Ledger tab (manual
  transactions/CSV/history) + separate per-book tables + collapsed «Show risk & analytics».
  Shared compact styles in `index.css`, formatting helpers in `frontend/src/format.ts`.
- Live verified: `POST /api/broker/sync-trades` → DONE, multi, 240 holdings (Dhan 184 + HDFC
  56), 0 positions, 0 trades (~15.9 s); `/api/broker/holdings?broker=dhan` 184 and
  `?broker=hdfc-sky` 56; `/api/portfolio` → 2 broker tabs + ledger, combined 220 unique
  symbols, invested ₹57.97L, value ₹54.37L, P&L -₹3.60L (-6.21%); browser `/broker` and
  `/portfolio` render tabs and separate books with zero app console errors.
- Tests: `test_broker_mcp.py` 19 passed, `test_broker_holdings_portfolio.py` 9 passed →
  combined backend 73 passed; frontend 24 tests re-checked (new `BrokerPage.test.tsx`,
  expanded `PortfolioPage.test.tsx`), tsc + oxlint clean.
- Note: during live debugging Dhan's stored refresh token was consumed; the current Dhan
  access token works until expiry and Dhan will then show REAUTH REQUIRED — reconnect Dhan
  MCP from Settings (one OAuth click).

---

# Data-Quality Refresh Delivered (2026-12-25)

**Root cause:** NSE corporate-actions acquisition failed silently since
2026-08-03 with a Brotli decode error (`content-encoding: br`). `fetch_year`
caught the exception, returned an empty frame, and the CLI exited 0, so
`1C_corp_actions` reported DONE while `2026.csv` stayed frozen at 2026-08-31.

**Acquisition + parser fixes:**
- Added shared `engines/common/nselib_compat.py` (`disable_brotli()`) and used
  it from the corporate-actions fetcher (Nifty helper now delegates to it).
- `fetch_year` now raises `CorporateActionsFetchError` on fetch failure or an
  empty response; `main()` exits 1, so the pipeline stage fails loudly instead
  of reporting DONE on stale data.
- Current-year snapshots are written atomically with `replace=True`: NSE
  returns the full calendar year, so revised/removed rows no longer linger
  (removed 12 stale 2026 rows, e.g. revised TRENT dividend).
- Non-equity bonuses (`Bonus Ncrps`, `Bonus Preference Shares`, `Bonus
  Debentures`) are no longer classified as equity `BONUS`; they do not adjust
  equity/futures prices. Also fixed `BONUS_SPLIT` `price_impact` /
  `volume_adjustment` flags in derived output.
- Added `tests/test_corporate_actions_refresh.py` (**23 tests**) covering
  Brotli headers, fail-loud fetch/CLI, authoritative replacement, same-day
  bonus+split parsing, non-equity exclusions and derived flags.

**Data refresh + rebuilds (local runtime data):**
- 2026 raw rows **1,085 -> 2,099**; master/derived **42,317 -> 43,331** rows;
  derived max ex-date **2026-12-30**; adjustable actions **1,139 -> 1,161**
  (new 2026 splits/bonuses added; 7 existing + 3 newly fetched non-equity
  bonus rows excluded, including TVSMOTOR, ZEEL, NTPC, DRREDDY, COROMANDEL,
  RADIOCITY, TVSHLTD, SIYSIL).
- `price_adjustment_engine --full`: **7,953 files adjusted, 0 errors**
  (removed false bonus de-adjustments and applied BOSCHLTD bonus 3:1 +
  FV split 10->2, TECHM bonus 1:1 across all history).
- `stock_history_builder --full`: **5,548 symbols**, latest **2026-12-24**.
- `engines.rsi_cross.builder --years 5` incremental: **63.9s**, counts
  unchanged (721,505 contracts / 249,615 continuous bars / 218 active F&O /
  436 snapshots / 107,687 cash bars / 1,262 Nifty days), Nifty Above SMA200.

**Verification:**
- BOSCHLTD cash: 2026-12-22 **2,736.75** -> 2026-12-23 **3,270.00** (+19.5%),
  no -94% drop; futures 2026-12-22 **2,772.50** -> 2026-12-23 **2,915.00**.
- TECHM cash: 2026-11-27 **906.95** -> 2026-11-30 **950.50** (+4.8%), no
  -47.6% drop; futures 2026-11-27 **912.85** -> 2026-11-30 **931.20**.
- TVSMOTOR: 2025-08-22 **3,294.60** -> 2025-08-25 **3,284.70** (-0.3%); the
  false +403% jump (NCRPS bonus misclassification) is gone. NTPC 2015 and ZEEL
  2014 historical series are smooth too.
- RSI DB: consecutive-day >+30% jumps **0**; <=-25% drops **12**.
- Suspect list **14 -> 12** (BOSCHLTD and TECHM cleared). Remaining:
  ABFRL 2025-05-22 (-66.4%, demerger), VEDL 2026-04-30 (-64.7%, demerger),
  PEL 2022-08-30 (-44.3%, demerger), SIEMENS 2025-04-07 (-42.7%, demerger),
  TATAMOTORS 2025-10-14 (-40.0%, demerger), POLICYBZR 2026-09-24 (-35.1%, no
  NSE CA row), ZEEL 2024-01-23 (-32.8%), IEX 2025-07-24 (-28.9%), ADANIENT
  2023-02-01 (-28.2%) & 2023-02-02 (-26.6%), INDUSINDBK 2025-03-11 (-27.1%),
  RECLTD 2024-06-04 (-25.3%). Demergers/schemes are intentionally not
  auto-adjusted (no clean ratio); all remain flagged in UI/status.
- Live API `/api/rsi-cross/status` auto-reloads the new DuckDB and reports 12
  suspect drops; BOSCHLTD symbol/screener responses serve the corrected values.

**Legacy pre-2016 parser backfill (2026-12-25, DONE):**
- Expanded `parse_adjustment_factor` split regex to recognise old NSE wordings
  (`Fv Split Rs.10/- To Rs.2/`, `Face Value Split From Rs.10/- To Re.1/-`,
  `Fv Split Rs.10 To Rs.5`, `Agm/Fv Split Rs10 To Rs2`,
  `Fv Split-Rs10/-To Rs.2/-`, `Fv Split-Rs10/- To Re.1/-`,
  `Face Value Split From 10/- To Face Value 2/-`, `Split-Rs.10tors.2/...`,
  optional `PER SHARE` / `PER` / `EACH`, missing spaces and `Rs10` forms), while
  keeping current wording. Non-equity/unit schemes stay unadjusted
  (`Split Us 64 Into 2 Parts`, `Bonus 1 Dvr : 10 Eq Share`, NCRPS/preference/
  debentures).
- Derived transitions vs previous file: **243** `NA -> SPLIT`, **18**
  `BONUS -> BONUS_SPLIT`, **4** `DIVIDEND -> SPLIT` (EMAMILTD, KCP, TATASTLBSL,
  UNICHEMLAB — real splits previously hidden by dividend wording), **0**
  regressions. Adjustable actions **1,161 -> 1,408** (`SPLIT` 690, `BONUS` 687,
  `BONUS_SPLIT` 31, `DIVIDEND` 24,188, `NaN` 15,851; non-equity adjustable 0).
  Only `Split Us 64 Into 2 Parts` remains as an unparsed split-like mutual-fund
  scheme.
- Validation: all **209** legacy events whose old ticker exists in raw bhavcopy
  matched their expected raw ex-date/previous-day price ratio (zero >40%
  deviation); 52 are renamed/delisted old tickers absent under today's symbol.
  Hidden splits verified raw: EMAMILTD 2.04x, KCP 9.84x, UNICHEMLAB 2.40x.
- Rebuilt: `price_adjustment_engine --full` **7,953 files, 0 errors**;
  `stock_history_builder --full` **5,548 symbols** through 2026-12-24; RSI Cross
  incremental build counts unchanged and **12 suspects unchanged** (legacy
  ex-dates <= 2015-03-23, outside the 5-year RSI window).
- Verified smooth pre-2016 series: DPSCLTD 2011-12-14 **11.4067** -> 12-15
  **12.5000** (+9.58%, previously -89%); TITAN 2011-06-22 **214.62** -> 06-23
  **228.90** (+6.65%); ONGC -5.55%, SBIN +2.08%, M&M +2.43%, KCP +1.61%,
  EMAMILTD -1.91%, UNICHEMLAB +4.16%, HINDZINC -2.62%, DEEPAKNTR +6.38%,
  CORPBANK -4.34%.
- `tests/test_corporate_actions_refresh.py` now **66 tests** (+39 legacy
  split/bonus+split cases).

---

# Architecture (ADR-025)

- Native placement in platform layers: `engines/rsi_cross/`,
  `backend/routers/rsi_cross.py`, `frontend/src/pages/rsi-cross/`,
  `frontend/src/api/rsiCross.ts`, `tests/rsi_cross/`.
- Parent dark theme and AppShell; charts reuse the in-page shared
  lightweight-charts component (`SharedPriceChart`, extracted from StocksPage)
  with an RSI(14) + SMA(14-of-RSI) lower pane in RSI mode — KLineChart Pro /
  `/fullchart` is not used by the RSI Cross workspace.
- Research-only semantics: no broker orders, no secrets in logs/responses.
- Live refresh is gated to equity market hours (09:00-15:45 IST); stale cache
  is served with a warning outside market hours or on provider failure.

---

# Data Contract

## Inputs (existing platform data, read-only)

| Dataset | Location | RSI Cross use |
|---------|----------|---------------|
| F&O bhavcopy (legacy + UDiFF) | `data/NSE/bhavcopy/fno/YYYY/fo_YYYYMMDD.csv` | Continuous stock futures, OI, roll, expiry, lot size |
| Adjusted equity history | `data/NSE/nsecache/stock_history/<SYMBOL>.parquet` | Cash RSI series, Chg 1D/5D, volume delta, 52W range |
| Adjusted equity bhavcopy | `data/NSE/adjusted_equity/YYYY/` | Richer cash fallback (delivery, VWAP, turnover) |
| Raw equity bhavcopy | `data/NSE/bhavcopy/equity/YYYY/` | Cash source / reconciliation |
| Sector / theme tags | `data/NSE/equity_master/` | Universe labels |

## Derived outputs (`data/rsi_cross/`, gitignored)

| Path | Purpose |
|------|---------|
| `data/rsi_cross/rsi_cross.duckdb` | Derived DuckDB store: continuous futures, bars, indicators, Nifty history, signals |
| `data/rsi_cross/cache/` | Nifty spot history (`nifty50_daily.parquet`) and rebuildable caches |
| `data/rsi_cross/cache/nse_mcp/` | NSE MCP live/history cache |
| `data/rsi_cross/saved_screens.sqlite3` | Per-user saved screens (SQLite, separate from analytics DB) |

Config constants live in `engines/common/config.py`: `RSI_CROSS_DIR`,
`RSI_CROSS_CACHE_DIR`, `RSI_CROSS_DB`, `RSI_CROSS_SAVED_SCREENS_DB`,
`RSI_CROSS_NIFTY_HISTORY`, `RSI_CROSS_NSE_MCP_CACHE_DIR`.

## Database guardrails (DuckDB pilot)

- Raw archives stay immutable and are never written by RSI Cross.
- Versioned schema migrations; explicit column/dtype/date contracts.
- Validation before write; atomic, idempotent loads.
- Reconciliation vs sources: row counts, min/max dates, duplicates, nulls.
- Single-writer builder process; API reads via read-only connections.
- Backup/restore drill before any raw archive pruning.
- User/auth and saved-screen state stay in SQLite, not the analytics DB.

---

# Roles (Admin + Trader)

| Capability | Admin | Trader |
|------------|-------|--------|
| View RSI Cross workspace, screener, charts, lookup | Yes | Yes |
| Export CSV | Yes | Yes |
| Live refresh polling (market-hours gated) | Yes | Yes |
| Save/delete own saved screens | Yes | Yes |
| Platform user management, API keys, auth config | Yes | No |
| DataControl pipeline / backups / Settings | Yes | No |

`analyst` and `viewer` are retired. `init_db()` maps legacy `analyst` rows to
`trader`; middleware rejects unsupported roles. `VALID_ROLES` lives in
`backend/auth/store.py`.

---

# Planned Layout

```text
engines/common/nselib_compat.py  # shared no-Brotli patch for nselib/NSE requests [DONE]
engines/acquisition/nse_corporate_actions_acquisition_engine.py
                      # fail-loud CA fetch, non-equity bonus exclusion [DONE]
engines/rsi_cross/
  futures_builder.py   # F&O bhavcopy (legacy + UDiFF) -> continuous futures + OI/roll
  cash_loader.py       # stock_history parquet + classification loader
  indicators.py        # RSI(14), SMA(14) of RSI, crosses, gap, RSI Chg, cross age, charts
  nifty.py             # Nifty 50 history fetch/cache + SMA(200) regime
  nse_mcp.py           # NSE MCP live quotes / daily history / cash pulse
  store.py             # DuckDB derived store + validation guardrails
  builder.py           # full/incremental build orchestration + CLI
  service.py           # screener, dashboard, cash live, detail orchestration
  saved_screens.py     # per-user SQLite saved screens [DONE Phase 2]
backend/routers/rsi_cross.py   # /api/rsi-cross/* (require_auth) + /screens [DONE]
backend/routers/charts.py      # /api/charts/ohlcv?mode=rsi_futures [DONE]
frontend/src/components/platform/SharedPriceChart.tsx  # shared chart + RSI pane [DONE]
frontend/src/api/rsiCross.ts   # axios api client [DONE]
frontend/src/pages/rsi-cross/  # Dashboard, Screener, Symbol, shared [DONE]
tests/rsi_cross/               # 51 unit + guardrail + API tests [DONE]
tests/test_corporate_actions_refresh.py  # 66 CA acquisition/parser regressions [DONE]
```

---

# Phase 0 Checklist

- [x] Roles narrowed to `admin` + `trader`; store/router/middleware validation
- [x] Legacy `analyst` -> `trader` migration in `init_db()` + tests
- [x] Admin UI role dropdowns and AppShell badge maps updated
- [x] `mcp>=1.27.2,<2.0.0` added to `requirements.txt`
- [x] RSI Cross config constants + directories in `engines/common/config.py`
- [x] `data/rsi_cross/` added to `.gitignore`
- [x] ADR-025 + module registry entry + changelog
- [x] Phase 1: futures builder, indicators, DuckDB store, Nifty cache, NSE MCP adapter, FastAPI router, refresh stage, 47 tests
- [x] Phase 2: React workspace (Dashboard/Screener/Symbol), shared chart + RSI pane, saved screens, CSV UI, suspect warning banner; 51 backend + 36 frontend tests
- [x] Data-quality refresh: CA acquisition Brotli/fail-loud fix, non-equity bonus parser fix, 2026 refresh, full rebuilds; suspects 14 -> 12
- [x] Legacy pre-2016 CA parser backfill: 243 splits + 18 bonus+split + 4 hidden dividend+split rows corrected; adjustable 1,161 -> 1,408; full rebuilds done
- [x] Auth hardening: axios-only API client (67 raw fetch removed), AuthGate, 401 interceptor, logout token revocation, authenticated SSE; public `/api/auth/me` + `/api/auth/logout`; 12 auth backend + 47 frontend tests
- [x] Phase 3 slice 1: TTS prefetch lazy-gating + DataControl/Settings/Portfolio functional revamp (auth hardening done separately)
- [x] Phase 3 slice 2: broker MCP/REST evaluation decision (ADR-026) + production auth preflight/runbook/config hardening
- [x] Broker MCP addendum (ADR-027): Dhan MCP OAuth-PKCE + Zerodha Kite MCP OAuth-PKCE + HDFC Sky MCP Login/2FA read-only connections; encrypted auth store, allowlists (Kite tool+mode guards), sync engine/fabric/UI integration
- [x] Broker MCP live-sync fixes: Dhan action-based text parsing + UTF-8 SSE + local LTP enrichment; overlay `confidence_score_12m` 500 fix; Portfolio broker-snapshot merge + NaN-safe JSON; live Dhan 184-holding sync and browser tables verified
- [ ] External operator follow-ups: reconnect HDFC Sky for a fresh live sync (disconnected in runtime store); complete Zerodha Kite OAuth + post-login sync check; Dhan Data API entitlement activation (REST/intraday); production deployment env/HTTPS auth enablement

---

# References

- `docs/decisions/ADR-025-RSI-Cross-Native-Integration.md`
- `docs/modules/AUTH_HARDENING.md`
- `docs/governance/MODULE_REGISTRY.md` (Module 20)
- `docs/governance/CHANGELOG.md`

---

# Review Protocol (standing, after every phase)

Every phase hand-off will include a review pack with:

1. Branch, scope, and proof that unrelated dirty files were untouched.
2. Diff summary by area (file, purpose, risk).
3. Data/contract/migration changes and guardrail checks.
4. Verification evidence: exact commands, observed results, and anything not run.
5. Rollback notes and stale-cache/failure behavior.
6. Open decisions needed before the next phase.
7. Step-by-step reviewer checklist with expected outputs and sign-off; commits
   must stage only phase paths (never `git add -A` while unrelated dirty files
   exist).
