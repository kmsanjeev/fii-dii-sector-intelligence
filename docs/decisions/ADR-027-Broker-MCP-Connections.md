# ADR-027 — Read-Only Broker MCP Connections (Dhan MCP + HDFC Sky MCP + Zerodha Kite MCP)

Status: Accepted — **superseded in part by ADR-028 (2026-12-25)**: sync now pulls every
connected broker into separate per-broker books (with open positions) instead of only the
active/last-connected broker; the read-only MCP connection, auth and guardrail decisions
remain in force.
Date: 2026-12-25
Related: ADR-026 (BROKER-MCP/REST evaluation — superseded in part by this ADR per owner request), ADR-025,
`docs/modules/BROKER_MCP_CONNECTIONS.md`

## Context

The owner requested adding **HDFC Sky** to the broker layer, connecting brokers via
**HDFC Sky MCP** and **Dhan MCP**, and then extending the same read-only MCP connection to
**Zerodha Kite**. ADR-026 had deferred broker MCP and rejected HDFC Sky while only
REST/Open API docs were evaluated. Direct verification on 2026-12-25 showed three official
broker-hosted MCP servers:

| Provider | MCP endpoint | Auth model observed | Read surfaces |
|---|---|---|---|
| **Dhan** | `https://mcp.dhan.co/mcp` | OAuth 2.1: `/.well-known/oauth-authorization-server` with dynamic client registration (`/register`), authorization code + PKCE (`S256`), refresh tokens, public client (`token_endpoint_auth_method: none`). | Action/payload read tools (live-verified: SSE responses, `action` + JSON-string `payload`): `portfolio_agent_tool` (`holdings`/`positions`/`funds`/`trades`), `orderbook_agent_tool` (`list`/`get`/`super_list`), `tradebook_agent_tool` (`list`/`by_order`), `margin_agent_tool`, `market_data_agent_tool`, `historical_data_agent_tool`, `search_agent_tool`; **`trading_agent_tool`** (place/modify/cancel) and **`alerts_agent_tool`** (alerts that can place orders) are excluded. Holdings text omits LTP/P&L, so LTP is enriched from the local NSE price cache |
| **Zerodha Kite** | `https://mcp.kite.trade/mcp` | OAuth 2.1 (Kite MCP v0.4.0): RFC 8414 metadata (`/register`, `/authorize`, `/token`) with mandatory PKCE `S256`, public client, resource binding `https://mcp.kite.trade/mcp`, bearer JWT access tokens. **No OAuth refresh grant**; grants last at most 7 days, process-local, then re-login is required. | Grouped modes: `portfolio` (profile/margins/holdings/positions), `orders` (list/history/trades/all_trades read; place/modify/cancel mutating), `gtt` (list read; place/modify/delete mutating), `market` (quote/ltp/ohlc/historical/search/option_chain), `mutual_funds` (holdings), `session` (status; logout), `help`; **`alerts`** (can create alert-to-order baskets) and `open_kite_view` are excluded |
| **HDFC Sky** | `https://api.hdfcsky.com/mcp` | MCP transport itself reports “requires no authentication”; the **`Login` tool** returns a HDFC Sky Open API login URL (`developer.hdfcsky.com/oapi/v1/login?api_key=…&token_id=…`) and the **same MCP session id** becomes authorised after browser login + 2FA. Until then tools return `"Your session has expired. Please login again using the login tool"`. | 18 tools observed: `fetchHoldings`, `fetchPositions`, `fetchOrders` (type), `fetchMargin`, `fetchLTP`, `getCandleData`, `search`, `fetchPopularStocks`, `fetchPriceAlerts`, research/quant-score tools; `Login` (connect only); `createPriceAlert` (mutating, excluded) |

The platform remains research-only: no orders, no alert creation, no silent fallback, and
`ORDER_EXECUTE` stays unresolvable.

## Decision

1. **Add official broker-hosted MCP connections for Dhan, Zerodha Kite and HDFC Sky** in
   `engines/broker/mcp_broker.py`, integrated with the existing broker layer, sync engine and
   provider fabric. No third-party/community MCP wrappers.
2. **Dhan MCP and Zerodha Kite MCP** share the same OAuth 2.1 authorization-code + PKCE +
   dynamic client registration flow. The backend starts the flow
   (`POST /api/broker/mcp/{dhan|zerodha-kite}/connect`), opens the provider's OAuth page in
   the browser, and completes the exchange on the public callback
   `GET /api/broker/mcp/{dhan|zerodha-kite}/callback` (redirect URI built from
   `VEDA_PUBLIC_BASE_URL`, default `http://127.0.0.1:8001`). The single-use `state` and PKCE
   `code_verifier` are stored encrypted with a 15-minute TTL; each callback is in auth
   `_PUBLIC` but protected by state/PKCE. Dhan tokens refresh automatically when near expiry;
   Kite MCP has no refresh grant, so expiry marks `requires_reauth` and the user signs in
   again. Kite callback validation calls `session(status)` to confirm the Kite MCP session is
   authenticated.
3. **HDFC Sky MCP** uses the `Login` tool flow: `POST /api/broker/mcp/hdfc-sky/connect`
   initialises an MCP session, calls `Login`, returns the HDFC Sky login URL to open in the
   browser (login + 2FA), and keeps the MCP session pending. `POST /api/broker/mcp/hdfc-sky/verify`
   calls read-only `fetchHoldings` with the same session id; on success the encrypted session
   becomes an active connection. Expired HDFC sessions are marked `requires_reauth` and the
   user reconnects.
4. **Read-only allowlists are mandatory.** Calls outside the provider allowlist (or inside
   the explicit blocklist) are rejected with `403 MCP_TOOL_BLOCKED` before any network call.
   - Dhan: `trading_agent_tool`, `alerts_agent_tool` blocked.
   - HDFC Sky: `createPriceAlert` blocked; `Login` is internal to the connect flow and never
     exposed through generic calls.
   - Zerodha Kite: tool **and mode** are guarded — `alerts` and `open_kite_view` blocked;
     `orders` allows only `list`/`history`/`trades`/`all_trades` (blocks `place`/`modify`/
     `cancel`/`approval_status`/`permissions`); `gtt` allows only `list`; `session` allows
     only `status` (blocks `logout`); `help` accepts only `key`.
5. **Active single broker + encrypted storage.** MCP credentials/tokens/session ids/login
   URLs live only in gitignored, Fernet-encrypted `data/portfolio/broker_mcp_auth.json`
   (same local key as broker credentials, or `VEDA_BROKER_CREDENTIAL_SECRET` in production).
   Status/API responses return only booleans, timestamps and sanitized errors. The most
   recently connected provider becomes the active sync broker; all three providers may stay
   stored, and Disconnect removes one provider's encrypted state.
6. **Sync engine integration.** `engines/broker/sync_engine.py` prefers the active MCP
   connection and falls back to the legacy encrypted REST credential flow when no MCP
   connection exists. Holdings/trades from HDFC `fetchHoldings` / `fetchOrders(completed)`,
   Dhan `portfolio_agent_tool(action="holdings")` / `tradebook_agent_tool(action="list")`
   (formatted-text responses parsed into holdings/trades; holdings LTP enriched from the
   local NSE parquet cache), and Zerodha Kite paginated `portfolio(mode=holdings, type=full)`
   / `orders(mode=list)` are normalized into the existing `Holding` / `Trade` models and
   persisted to `broker_holdings.csv` / `transactions.csv` (CSV import and local governed
   EOD remain unchanged). `engines/portfolio/portfolio_engine.py` rebuilds positions from the
   transactions ledger plus broker-synced snapshot rows for symbols not covered by the
   ledger, so the Portfolio page shows synced holdings and totals when `transactions.csv` is
   empty; the snapshot LTP is used as price fallback for symbols missing from the local cache.
7. **Provider fabric truth.** `hdfc-sky` is `PROVIDER_REVIEWED` with MCP-observed
   capabilities (`HOLDINGS`, `POSITIONS`, `FUNDS`, `ORDER_HISTORY`, `LIVE_LTP`,
   `INTRADAY_HISTORY`, marked `DOCUMENTED_UNVALIDATED`); `zerodha-kite` source authority is
   now `Kite Connect API / Kite MCP` with auth modes `REDIRECT_REQUEST_TOKEN` +
   `MCP_OAUTH_PKCE` and limitations noting read-only Kite MCP blocking. Connected MCP
   sessions upsert sanitized `ProviderConnection` records (`mcp-dhan` / `mcp-hdfc-sky` /
   `mcp-zerodha-kite`), so capability resolution for portfolio capabilities selects the
   validated session; unconnected or reauth-required providers resolve to none (fail-closed).
8. **Configuration:** `VEDA_PUBLIC_BASE_URL` (backend public origin for OAuth redirect URIs)
   and `VEDA_FRONTEND_URL` (post-OAuth browser redirect target) default to local dev
   `http://127.0.0.1:8001` and `http://localhost:5173`. Production/HTTPS deployments must set
   both public HTTPS origins; if the redirect URI changes, dynamic client registration for
   Dhan/Kite is refreshed automatically.

## Consequences / limitations

- **Interactive login is required once per provider account**: Dhan OAuth (browser
  login/consent), Zerodha Kite OAuth (consent + Kite login), and HDFC Sky login + 2FA.
  Automated tests use fakes; live end-to-end sync after login is an operator-verified action
  and cannot be completed without account owner credentials/2FA.
- **Dhan MCP read tools are action/payload based and return formatted text.** The adapter
  calls explicit read actions (`holdings`, `list`), parses the text blocks, and enriches
  holdings LTP/P&L from the local NSE EOD cache because Dhan's holdings text omits LTP.
  Unparseable holdings or tradebook text fails visibly (`MCP_UNPARSEABLE_PORTFOLIO` /
  `MCP_UNPARSEABLE_TRADES`) rather than fabricating rows. Dhan exposes only today's trades;
  the live no-trades response is verified, while non-empty trade text parsing is best-effort
  until observed live. Holdings not present in the local equity cache (e.g. REITs/InvITs)
  are valued at cost with 0 P&L. Live holdings sync verified 2026-12-25 (184 holdings, 178
  priced from the local cache).
- **Kite MCP grants expire** (server restarts, logout, or up to 7 days) and cannot be
  refreshed via OAuth; the user reconnects from Settings (`REAUTH REQUIRED`). Kite orders
  cover the current trading day, matching the other providers' orderbook sync.
- **HDFC Sky sessions expire** and are not refreshable via OAuth; users reconnect from
  Settings. HDFC holdings/order response field names are normalized tolerantly (common
  Open-API/MCP shapes) and verified live after login.
- **Still no order execution or trading via MCP tools**; only read-only research/portfolio
  APIs are reachable. ADR-026's no-broker-MCP/HDFC-rejected points are superseded by this
  ADR for read-only MCP connections; its entitlement/tooling findings remain valid context.

## Verification (2026-12-25)

- `tests/test_broker_mcp.py`: **18 passed** — HDFC Login → verify → sync → disconnect, expiry
  reauth; Dhan PKCE start/state rejection/callback/refresh/sync/blocked tools+actions,
  action-based text holdings/tradebook parsing, UTF-8 SSE decoding, tool-failure and
  unparseable-response handling; Zerodha Kite PKCE start/state rejection/callback/paginated
  sync/blocked tools+modes/expiry reauth without refresh/session-expired reauth; encryption
  assertions for all providers; normalizers; router + public callbacks.
- `tests/test_broker_holdings_portfolio.py`: **5 passed** — confidence_score_12m overlay
  tolerance, `/api/broker/holdings` strict-JSON response, broker snapshot merge into
  Portfolio without double counting, snapshot LTP fallback, empty snapshot, `/api/portfolio`
  NaN-safe serialization. Combined backend suite **68 passed**
  (`test_broker_mcp` 18 + `test_broker_holdings_portfolio` 5 + broker security 3 +
  production auth 9 + auth governance 12 + phase 3 5 + Veda 16); frontend 64 tests passed
  (13 files) and tsc/oxlint clean.
- Live server checks: HDFC Sky `connect` returns a real `https://developer.hdfcsky.com/oapi/v1/login?...`
  URL from the live MCP `Login` tool; Dhan `connect` returns a real
  `https://mcp.dhan.co/authorize?...` URL from dynamic client registration; Zerodha Kite
  `connect` returns a real `https://mcp.kite.trade/authorize?...` URL from dynamic client
  registration; status endpoints remain fail-closed until browser login completes.
- Post-login live verification (owner completed HDFC Sky login+2FA and Dhan OAuth):
  HDFC Sky sync produced 40 holdings (LTP matching local EOD closes; later reverted to
  disconnected in the runtime store). Dhan `POST /api/broker/sync-trades` →
  `{"status":"DONE","broker":"dhan","connection_mode":"mcp","holdings_count":184,"trades_imported":0}`
  in 8.9s; `/api/broker/holdings` 200 (184 rows, 178 with LTP, current value ₹35.25L, P&L
  +₹1.94L); `/api/portfolio` 200 (184 positions, invested ₹33.31L, current value ₹35.25L,
  P&L +₹1.94L / +5.82%); browser `/broker` and `/portfolio` render the holdings/positions
  tables. Zerodha Kite post-login sync remains pending owner OAuth.

## Addendum (2026-12-29): Global Brokers section

Settings -> Broker Integration now includes a separate **GLOBAL BROKERS** section
for international / crypto-derivatives venues (extensible for future foreign
brokers). Delta Exchange India is integrated via its official read-only REST API
(`api.india.delta.exchange`, optional testnet) using HMAC-SHA256 signed GET
requests only (`/v2/wallet/balances`, `/v2/positions/margined`); credentials are
stored encrypted in `broker_api_auth.json` with no daily expiry and no secret is
returned by status APIs. Delta's hosted MCP (`mcp.delta.exchange/mcp`) is a
separate AI-app OAuth connector whose client-metadata app registration is
allowlisted by Delta; it is not used by this read-only integration. Delta docs
note account read endpoints may require a key with account-read/Trading
permission; create a dedicated key and whitelist your IP. No order/cancel/
transfer endpoint exists in the module.
