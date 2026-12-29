# BROKER MCP CONNECTIONS (Dhan MCP + Zerodha Kite MCP + HDFC Sky MCP)

> **Expanded 2026-12-29:** Settings -> Broker Integration now has a separate
> **GLOBAL BROKERS** section (separate from the Indian broker table, ready for
> future foreign venues). It currently lists **Delta Exchange India** (crypto
> derivatives: perpetuals, futures, options), connected via the official Delta
> REST API (`api.india.delta.exchange`, HMAC-SHA256 signed read-only GETs:
> wallet balances + margined positions; no order/cancel/transfer endpoint).
> Credentials live encrypted in `broker_api_auth.json`; no daily expiry (API
> key/secret are long-lived). Provider fabric manifest `delta-exchange`
> (capabilities `POSITIONS`, `FUNDS`). Notes: Delta's hosted MCP
> (`mcp.delta.exchange/mcp`) is a separate AI-app connector requiring a
> client-metadata/allowlisted app registration (not used here); Delta docs note
> account read endpoints may require account-read/Trading permission on the
> user's API key, so create a dedicated key and whitelist your IP. Tests:
> `test_delta_exchange_connect_signed_readonly_sync_and_secret_safety` +
> Settings global-broker UI test.
>
> **Expanded 2026-12-28:** Settings → Broker Integration supports multi-account
> connections across all 8 MCP providers and 3 official Open API providers.
> **Expanded 2026-12-26:** Settings → Broker Integration now also integrates Groww, Upstox, INDmoney,
> Kotak Neo and Motilal Oswal via their official read-only MCPs, plus Angel One SmartAPI,
> ICICI Securities Breeze and Paytm Money Open API via official read-only REST APIs.
> SBIcap Securities has no public API/MCP and stays CSV-import only. See
> [`BROKER_INTEGRATIONS_TOP12.md`](BROKER_INTEGRATIONS_TOP12.md) for the full 12-broker matrix.

Status: implemented 2026-12-25 (`feat/broker-mcp-connections`, ADR-027).
Scope: read-only holdings/trade sync into the existing Portfolio/Broker pipeline, plus
read-only broker-MCP market data for intraday charts (Kite → INDmoney → HDFC Sky, with
yfinance fallback; see [`INTRADAY_CHART_DATA.md`](INTRADAY_CHART_DATA.md)).
No orders, no alert creation, no trading tools.

## User flow (Settings → Broker Connections)

### Dhan
1. Click **Connect with Dhan MCP**. (Each attempt registers a fresh Dhan DCR client:
   Dhan server-side client IDs expire/invalidate, and a stale cached ID fails at
   `/authorize` with `{"error":"invalid_client"}`. Old Dhan OAuth tabs with a previous
   client ID must be closed and re-opened from Settings.)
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

### Sync (multi-broker books — ADR-028)
- Sync pulls **every connected broker** independently (`get_connected_connections`), not just
  the last-connected/active broker; `active_provider` is display-only. Broker page
  (**Sync All Brokers** / **Sync + Import Trades**) and Portfolio's **Sync Holdings + Trades**
  strip call `POST /api/broker/sync` / `/api/broker/sync-trades`, which return `status`
  (`DONE` / `PARTIAL` / `FAILED`), `brokers`, totals (`holdings_count`, `positions_count`,
  `trades_imported`) and per-provider `providers` rows. Legacy encrypted REST credentials
  (`/api/broker/auth`) remain a fallback only when no MCP broker is connected.
- Storage (gitignored under `data/portfolio/`):
  - `broker_holdings_<provider>.csv` — one broker's holdings snapshot (with `broker` column).
  - `broker_positions_<provider>.csv` — one broker's open positions (F&O / intraday / MTF).
  - `broker_holdings.csv` / `broker_positions.csv` — combined snapshots rebuilt from all
    currently connected brokers' latest files after each sync; disconnected brokers drop out
    of the combined books while their cached file stays on disk.
- Per-provider read calls used by sync:
  - Dhan: action/payload tools — `portfolio_agent_tool` `{"action":"holdings"}`,
    `{"action":"positions"}`, `tradebook_agent_tool` `{"action":"list"}`. Responses are
    formatted text; holdings text omits LTP/P&L, so LTP is enriched from the local NSE EOD
    parquet cache (symbols missing locally fall back to invested value with 0 P&L).
    `No trades executed today.` → 0 trades; `No open positions.` → 0 positions. Unparseable
    holdings/tradebook text fails visibly (`MCP_UNPARSEABLE_PORTFOLIO` /
    `MCP_UNPARSEABLE_TRADES`); a positions parse failure is reported as `positions_error`
    without failing the holdings sync.
  - Zerodha Kite: paginated `portfolio(mode=holdings, type=full)`,
    `portfolio(mode=positions)` (`view=net` rows only) and `orders(mode=list)` (today's
    orders; rejected/cancelled/open filtered out).
  - HDFC Sky: `fetchHoldings` (retried up to 3× on the transient null-holdings response;
    holding quantity = `net_holding_quantity`, i.e. free + pledged/MTF shares),
    `fetchPositions(type=historical|live)` deduped, `fetchOrders(type=completed)`.
- Portfolio engine: `rebuild()` combines the transaction ledger (authoritative for symbols it
  mentions) with the combined broker snapshot aggregated by symbol (summed qty, weighted avg
  cost) for the overall summary; `broker_portfolio(provider)` builds each separate broker book
  with the intelligence overlay; `ledger_portfolio()` builds the manual Ledger book.
  `GET /api/portfolio` returns `analytics` (all books combined), `positions` (compat merged),
  `brokers` (per connected broker: positions, open_positions, analytics) and `ledger`.
- UI: Broker page is a 2-line command bar (status strip + tab/toolbar row) with one tab per
  connected broker, per-book summary line, dense holdings table, F&O/MTF positions table when
  present and collapsible one-line CSV import. Portfolio page uses a compact KPI rail for the
  combined summary, one tab per connected broker plus a `Ledger` tab (manual transactions/CSV
  moved there), per-book dense tables, and a collapsed «Show risk & analytics» section.
- CSV import remains available on Broker/Portfolio pages (in Portfolio it writes a `csv` book
  and is merged into the combined snapshot).
- `GET /api/broker/holdings`, `GET /api/broker/positions` and `GET /api/portfolio` emit strict
  JSON (NaN → null).

## Endpoints (all under `/api/broker`, auth-protected except the OAuth callbacks)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/broker/status` | Status + `connection_mode` (`mcp`/`rest`), `mcp_active_provider`, `mcp_connections`, `positions_count`, and `brokers` (per-broker connected/reauth/active, holdings/positions counts, last sync) — secret-free |
| GET | `/api/broker/holdings?broker=<id\|all>` | Holdings + intelligence overlay for one broker book (or combined when omitted/`all`) |
| GET | `/api/broker/positions?broker=<id\|all>` | Open positions (F&O / intraday / MTF) for one broker or combined |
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

## Live verification (2026-12-25, owner-connected accounts)

- **HDFC Sky** (owner login + 2FA): sync produced 40 holdings; symbol/ISIN/quantity/avg-cost
  data and LTP values matched the platform's NSE EOD closes (39/40 in the local cache). The
  holding was later removed from the runtime store (disconnected), so reconnect from Settings
  to sync HDFC Sky again.
- **Dhan** (owner OAuth): `POST /api/broker/sync-trades` → `DONE`, `broker: "dhan"`,
  `connection_mode: "mcp"`, `holdings_count: 184`, `trades_imported: 0` (~8.9 s);
  `GET /api/broker/holdings` → 200 (184 rows, 178 with local LTP, current value ₹35.25L,
  P&L +₹1.94L); `GET /api/portfolio` → 200 (184 positions, invested ₹33.31L, current value
  ₹35.25L, P&L +₹1.94L / +5.82%, avg bull score 48.7). Broker and Portfolio pages render the
  tables in the browser with no app errors.
- **Zerodha Kite**: live OAuth connect URL verified; post-login sync awaits owner OAuth.
- **Multi-broker sync (ADR-028, both Dhan + HDFC Sky connected):**
  `POST /api/broker/sync-trades` → `DONE`, `broker: "multi"`, `brokers: ["dhan","hdfc-sky"]`,
  `holdings_count: 240` (Dhan 184 + HDFC Sky 56), `positions_count: 0`, `trades_imported: 0`
  (~15.9 s); per-broker files written and combined rebuilt. HDFC Sky now returns 56 securities
  including 26 pledged/MTF rows (ACC 28, ITC 214, EQUITASBNK 684, …) vs 40 earlier.
  `/api/broker/holdings?broker=dhan` → 184 rows (178 with local LTP); `?broker=hdfc-sky` → 56
  rows (all with LTP); `/api/broker/positions?broker=…` → 0 rows for both (accounts currently
  report no open F&O/intraday positions). `GET /api/portfolio` → 200 with `brokers` tabs
  (Dhan 184, HDFC Sky 56, both with open_positions=[]), `ledger`, and combined summary:
  220 unique symbols after symbol aggregation, invested ₹57.97L, current value ₹54.37L,
  P&L -₹3.60L (-6.21%). Browser `/broker` and `/portfolio` show both broker tabs with
  separate books, compact strips/KPI rail, pledged/MTF note and zero console errors.

## Limitations / follow-ups

- Interactive login/consent/2FA is required once per account; tests use fake MCP clients.
- Dhan MCP read tools are action/payload based and return formatted text. Holdings parsing is
  live-verified; the tradebook parser handles the live no-trades message plus best-effort
  text/JSON shapes (non-empty Dhan trade text not observed live yet). The 6 Dhan REIT/InvIT
  holdings absent from the local NSE equity cache (EMBASSY, MINDSPACE, BIRET, NXST, KRT,
  BAGMANE) are valued at cost with 0 P&L until a price source is wired. Dhan's tradebook covers
  today's fills only.
- Kite MCP OAuth grants cannot be refreshed; expiry/logout requires reconnecting. Kite
  orders sync covers the current trading day only. Kite DCR is rate limited (10/min,
  100/hour per IP); the client registration is cached encrypted and reused while the
  redirect URI is unchanged.
- HDFC session lifetime is controlled by HDFC Sky; expired sessions require reconnect.
- HDFC Sky and Kite market-data/research MCP tools are allowlisted for read-only use.
  Intraday charts use connected broker MCP (`market(historical)` on Kite,
  `get_indian_stocks_ohlc` on INDmoney, `getCandleData` on HDFC Sky) through
  `mcp_broker.call_readonly_tool`, with yfinance as the explicit fallback; see
  [`INTRADAY_CHART_DATA.md`](INTRADAY_CHART_DATA.md). Live candle/latency validation still
  requires reconnecting a broker session in Settings on a trading day; Dhan historical MCP
  stays gated until its session is reconnected and its agent-tool schema is verified.
- Portfolio risk panels now call live risk endpoints (`/api/risk/portfolio`, `/api/risk/factors`, `/api/risk/stress`, `/api/risk/simulate` verified 200 on 2026-12-28); earlier 404 caveat is resolved.


## Multi-account expansion (2026-12-28)

- All 8 MCP providers and all 3 official REST providers now support account-keyed
  multi-account connections: `account_key` (primary `provider`, additional
  `provider-<SHORTCODE>`), mutable `short_code` (2-6 uppercase, unique per broker),
  optional label, per-account auth/reauth, per-account snapshots and per-account disconnect.
- Pending OAuth/login-link retries reuse the pending attempt and return a fresh link;
  duplicate `short_code` is blocked only after an account is committed.
- Settings → Broker Integration now shows all connected accounts per provider with
  Rename / Reconnect / Disconnect and Incognito/Private-window guidance + copyable login
  link for additional accounts.
- Dhan six REIT/InvIT holdings (EMBASSY, MINDSPACE, BIRET, NXST, KRT, BAGMANE) now have
  live LTP/value/P&L after the 2026-12-28 RR/IV price-history backfill; earlier cost-fallback
  caveat is resolved.
- Live verified accounts: Dhan `PD` (184 holdings), Dhan `SKHUF` (42), HDFC Sky `MAIN`
  (83 holdings / 27 MTF). Snapshot files are
  `data/portfolio/broker_holdings_<account_key>.csv` / `broker_positions_<account_key>.csv`.
