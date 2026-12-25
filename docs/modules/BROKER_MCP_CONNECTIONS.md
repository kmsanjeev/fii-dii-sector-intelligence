# BROKER MCP CONNECTIONS (Dhan MCP + Zerodha Kite MCP + HDFC Sky MCP)

Status: implemented 2026-12-25 (`feat/broker-mcp-connections`, ADR-027).
Scope: read-only holdings/trade sync into the existing Portfolio/Broker pipeline.
No orders, no alert creation, no trading tools.

## User flow (Settings → Broker Connections)

### Dhan
1. Click **Connect with Dhan MCP**.
2. A new tab opens Dhan's OAuth page (`https://mcp.dhan.co/authorize?...` with PKCE +
   state via dynamic client registration).
3. Complete Dhan login/consent. Dhan redirects to
   `GET /api/broker/mcp/dhan/callback`, which exchanges the code for tokens, validates the
   read-only MCP tool list, stores tokens encrypted, and redirects the browser to
   `/settings?broker=dhan&mcp=connected` (the original tab also updates via polling).
4. Card shows **CONNECTED · read-only MCP · ACTIVE SYNC BROKER**; use **Reconnect Dhan MCP**
   or **Disconnect**.

### Zerodha Kite
1. Click **Connect with Zerodha Kite MCP**.
2. A new tab opens Kite's OAuth consent page (`https://mcp.kite.trade/authorize?...` with
   PKCE `S256`, state, `resource=https://mcp.kite.trade/mcp`, `scope=default`, via dynamic
   client registration). The consent page names the client and shows the registered callback;
   approve it, then sign in on Kite's own login page (Zerodha password/TOTP stays on Kite).
3. Kite redirects to `GET /api/broker/mcp/zerodha-kite/callback`, which exchanges the
   one-use code + PKCE verifier for an MCP bearer token, lists tools, checks
   `session(mode=status)` → `authenticated: true`, stores the token encrypted, and redirects
   to `/settings?broker=zerodha-kite&mcp=connected` (the original tab also polls status).
4. Card shows **CONNECTED · read-only MCP · ACTIVE SYNC BROKER**; use **Reconnect Zerodha
   Kite MCP** or **Disconnect**.
5. Kite MCP has **no OAuth refresh grant**; grants last up to 7 days (or less on server
   restart/logout). When expired, the card shows **REAUTH REQUIRED** and the user signs in
   again.

### HDFC Sky
1. Click **Connect with HDFC Sky MCP**.
2. Backend starts an HDFC Sky MCP session and calls its `Login` tool; the returned
   `https://developer.hdfcsky.com/oapi/v1/login?...` URL opens in a new tab. **Reopen login
   page** is available while the pending session lives (15 minutes).
3. Log in with HDFC Sky Client ID / mobile / email + 2FA in the browser tab.
4. Click **Verify login** (or wait for the 4-second auto-poll). Backend calls read-only
   `fetchHoldings` using the same MCP session id; success stores the session encrypted,
   marks HDFC Sky active, and shows holdings count.
5. Card shows **CONNECTED**; sessions expire server-side — reconnect when
   **REAUTH REQUIRED** appears.

### Sync
- Settings → Broker page → **Sync Holdings** / **Sync + Import Trades**, and Portfolio's
  **Sync Holdings + Trades** strip use the active MCP connection automatically
  (`POST /api/broker/sync`, `/api/broker/sync-trades`). Legacy encrypted REST credentials
  (`/api/broker/auth`) still work as a fallback when no MCP connection is active.
- Per-provider read calls used by sync:
  - Dhan: `portfolio_agent_tool` (JSON-prompted holdings), `tradebook_agent_tool` (trades).
  - Zerodha Kite: `portfolio(mode=holdings, type=full)` paginated (limit 500) and
    `orders(mode=list)` paginated (today's orders; rejected/cancelled/open filtered out).
  - HDFC Sky: `fetchHoldings`, `fetchOrders(type=completed)`.
- CSV import remains available on Broker/Portfolio pages.

## Endpoints (all under `/api/broker`, auth-protected except the OAuth callbacks)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/broker/status` | Existing status + `connection_mode` (`mcp`/`rest`), `mcp_active_provider`, `mcp_connections` (secret-free) |
| GET | `/api/broker/mcp/status` | Secret-free MCP status for Dhan, HDFC Sky and Zerodha Kite |
| POST | `/api/broker/mcp/{provider}/connect?force=true` | Start connect flow (`provider` = `dhan`, `hdfc-sky` or `zerodha-kite`); returns `auth_url` + `mode` (`oauth` / `login_link`) |
| POST | `/api/broker/mcp/hdfc-sky/verify` | Check pending HDFC Sky browser login via same-session `fetchHoldings` |
| DELETE | `/api/broker/mcp/{provider}` | Disconnect/forget one provider |
| GET | `/api/broker/mcp/dhan/callback` | Public Dhan OAuth redirect (single-use state + PKCE protected); redirects to `/settings?broker=dhan&mcp=connected|error` |
| GET | `/api/broker/mcp/zerodha-kite/callback` | Public Kite OAuth redirect (single-use state + PKCE protected); redirects to `/settings?broker=zerodha-kite&mcp=connected|error` |

Provider fabric (`GET /api/broker/providers`, `POST /api/broker/providers/resolve`) includes
HDFC Sky capabilities and connected MCP sessions (`mcp-dhan`, `mcp-hdfc-sky`,
`mcp-zerodha-kite`). Its capability resolver selects a connected MCP provider only for the
read-only capabilities validated for that connection (`HOLDINGS`, `POSITIONS`, `FUNDS`,
`ORDER_HISTORY`; Dhan and Kite also `TRADES`). `ORDER_EXECUTE` remains unresolvable.

## Security guardrails

- **Read-only tool allowlists** in `engines/broker/mcp_broker.py` (enforced before any
  network call; violation → `403 MCP_TOOL_BLOCKED`):
  - **Dhan** allowed: `portfolio_agent_tool`, `orderbook_agent_tool`, `tradebook_agent_tool`,
    `margin_agent_tool`, `market_data_agent_tool`, `historical_data_agent_tool`,
    `search_agent_tool`. Blocked: `trading_agent_tool`, `alerts_agent_tool`.
  - **Zerodha Kite** allowed tool+mode pairs: `portfolio` (`profile`, `margins`, `holdings`,
    `positions`), `orders` (`list`, `history`, `trades`, `all_trades` only — `place`,
    `modify`, `cancel`, `approval_status`, `permissions` blocked), `gtt` (`list` only —
    `place`, `modify`, `delete` blocked), `market` (`quote`, `ltp`, `ohlc`, `historical`,
    `search`, `option_chain`), `mutual_funds` (`holdings`), `session` (`status` only —
    `logout` blocked), `help` (`key` only). Blocked tools: `alerts`, `open_kite_view`.
  - **HDFC Sky** allowed: `fetchHoldings`, `fetchPositions`, `fetchOrders`, `fetchMargin`,
    `fetchLTP`, `getCandleData`, `search`, `fetchPopularStocks`, `fetchPriceAlerts`,
    research/quant tools. Blocked: `createPriceAlert`. `Login` is internal to connect only.
- **Encrypted storage:** `data/portfolio/broker_mcp_auth.json` (gitignored via
  `data/portfolio/`) is Fernet-encrypted; the key is `VEDA_BROKER_CREDENTIAL_SECRET` if set,
  otherwise `data/auth/broker_credentials.key` (shared with existing broker credentials).
  Tokens, session ids, state/verifiers and login URLs never appear in logs or API responses.
- **CSRF/replay protection:** OAuth providers use random state + PKCE S256 with 15-minute TTL
  and constant-time state comparison. Callbacks are public by necessity (browser redirect
  carries no Bearer token) but only act on a valid pending state.
- **No secrets in status:** `get_status_summary()` returns only provider name, connected /
  requires_reauth / active flags, timestamps and sanitized last error.
- **No fallback to EOD/market data:** if MCP auth expires, sync fails and marks
  `requires_reauth`; no fabricated rows. HDFC browser login URL contains a short-lived
  `token_id`; OAuth `auth_url` contains the state/PKCE challenge; treat them as sensitive
  and don't share logs.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `VEDA_PUBLIC_BASE_URL` | `http://127.0.0.1:8001` | Backend public origin used for OAuth `redirect_uri` (`<base>/api/broker/mcp/<provider>/callback`, providers `dhan` / `zerodha-kite`). Production/tunnel: set to public HTTPS origin; DCR client re-registers if this changes. |
| `VEDA_FRONTEND_URL` | `http://localhost:5173` | Where OAuth callbacks redirect the browser (`/settings?broker=<provider>&mcp=...`). Set to production frontend origin. |
| `VEDA_BROKER_CREDENTIAL_SECRET` | unset | If set, derives the Fernet key for broker credentials + MCP auth instead of local key file. Use in production. |

Existing Dhan REST env vars (`DHAN_CLIENT_ID`, `DHAN_PIN`, `DHAN_TOTP_SECRET`) remain for
the legacy REST adapter; the MCP path uses browser OAuth instead.

## Limitations / follow-ups

- Interactive login/consent/2FA is required once per account; live post-login sync was not
  completed without the account owner (tests use fake MCP clients; live connect endpoints
  return real login/authorize URLs).
- Dhan MCP portfolio/tradebook tools are agent-style tools; the adapter prompts for JSON and
  fails visibly if the response is not parseable (`MCP_UNPARSEABLE_PORTFOLIO`).
- Kite MCP OAuth grants cannot be refreshed; expiry/logout requires reconnecting. Kite
  orders sync covers the current trading day only. Kite DCR is rate limited (10/min,
  100/hour per IP); the client registration is cached encrypted and reused while the
  redirect URI is unchanged.
- HDFC session lifetime is controlled by HDFC Sky; expired sessions require reconnect.
- HDFC Sky and Kite market-data/research MCP tools are allowlisted for future read-only use
  but RSI Cross intraday charting remains gated on data validation per ADR-026/ADR-027.
