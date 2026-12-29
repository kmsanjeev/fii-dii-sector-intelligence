# Top-12 Indian Broker Integrations (Settings → Broker Integration)

**Updated 2026-12-28.** Settings → Broker Integration pre-lists the top 12 Indian broking firms A–Z.
Every row now has an official read-only integration except SBIcap Securities, which has no
public API or MCP and remains CSV-import only. No community wrapper is used anywhere.

## Matrix

| # | Firm (legal entity) | Provider id | Official source | Auth flow | Holdings / positions read | Read-only guard |
|---|---|---|---|---|---|---|
| 1 | Angel One (Angel One Ltd.) | `angel-one` | SmartAPI REST (`apiconnect.angelone.in`) — no official MCP exists | API key + client code + PIN + current TOTP (PIN/TOTP never stored; daily session) | `GET /rest/secure/angelbroking/portfolio/v1/getHolding`, `GET /rest/secure/angelbroking/order/v1/getPosition` | Read-only endpoints only; `-EQ` suffix stripped from symbols |
| 2 | Dhan (Raise Securities) | `dhan` | Dhan MCP (`mcp.dhan.co`) | OAuth 2.1 + PKCE + refresh | `portfolio_agent_tool` holdings/positions | tool + action allowlist; trading/alerts tools blocked |
| 3 | Groww (Groww Invest Tech) | `groww` | Groww MCP (`mcp.groww.in`) | OAuth 2.1 + PKCE via `api.groww.in`; DCR client redirects to local callback `localhost:52155` (temporary local listener in backend); session ~1 day, no refresh | Dynamic `tools/list` discovery → first working holdings/positions tool | Name-based read-only guard (`is_allowed_read_tool`): order/modify/GTT/alert/invest/redeem names rejected before any call |
| 4 | HDFC Securities (HDFC Securities Ltd.) | `hdfc-sky` | HDFC Sky MCP (`api.hdfcsky.com/mcp`) — Sky platform, separate from InvestRight | MCP `Login` tool → HDFC Sky login + 2FA | `fetchHoldings`, `fetchPositions` | tool allowlist; `createPriceAlert` blocked |
| 5 | ICICI Securities (ICICI Securities Ltd.) | `icici-securities` | Breeze REST (`api.icicidirect.com/breezeapi/api/v1`) — no official MCP exists | AppKey + SecretKey + API session token → `customerdetails` exchange; SHA256 checksum headers | `GET portfolioholdings`, `GET portfoliopositions` | Read-only GETs only; returns ICICI stock codes (mapping to NSE symbol not yet applied) |
| 6 | INDmoney (Indstocks Pvt. Ltd.) | `indmoney` | INDmoney MCP (`mcp.indmoney.com`) | OAuth 2.1 + PKCE + refresh; `portfolio:read` scope; `client_secret_post` | Dynamic discovery (`networth_holdings` with `asset_class=IND_STOCK` when schema exposes it) | Server is read-only by design; mutating-name guard also applied |
| 7 | Kotak Securities (Kotak Securities Ltd.) | `kotak-neo` | Kotak Neo MCP (`neo.kotaksecurities.com/mcp-server/mcp`) | 5-char UCC → `get_login` link → QR scan in Kotak Neo app → `validate_login` | `get_holdings`, `get_positions` | Static allowlist; `get_logout` blocked; server exposes no order tools |
| 8 | Motilal Oswal (Motilal Oswal Financial Services Ltd.) | `motilal-oswal` | MO MCP (`mcp.motilaloswal.com/mcp/`, `mosl-openapi-mcp-server`) | `initiate_login` link → browser login → `check_auth_status` | `mosl_get_holdings`, `mosl_get_positions`, `mosl_get_tradebook` | Strict static allowlist; `mosl_place_order`, `mosl_modify_order`, `mosl_cancel_order`, `mosl_position_conversion`, `mosl_logout` blocked |
| 9 | Paytm Money (Paytm Money Ltd.) | `paytm-money` | Paytm Money Open API (`developer.paytmmoney.com`) — no official MCP exists | API key + API secret + request token → `POST /accounts/v2/gettoken` (secret/request token discarded; daily JWT) | `GET /holdings/v1/get-user-holdings-data`, `GET /data/v1/position` | Read-only GETs only; only issued JWTs + API key stored encrypted |
| 10 | SBIcap Securities (SBIcap Securities Ltd.) | — | None (no public API or MCP published) | — | Portfolio → Dashboard → Open manual ledger CSV upload | CSV import only |
| 11 | Upstox (Upstox Securities Pvt. Ltd.) | `upstox` | Upstox MCP (`mcp.upstox.com`) | OAuth 2.1 + PKCE + refresh; daily re-authorization | Dynamic discovery (`holdings`, `positions`) | Server is read-only by design; mutating-name guard also applied |
| 12 | Zerodha (Zerodha Broking Ltd.) | `zerodha-kite` | Kite MCP (`mcp.kite.trade`) | OAuth 2.1 + PKCE | `portfolio(mode=holdings|positions)` | tool + mode allowlist; order/GTT/alert mutations blocked |

## Backend wiring

- MCP providers live in `engines/broker/mcp_broker.py` (`SUPPORTED_PROVIDERS` = 8 MCP ids).
  `OAUTH_PROVIDERS` holds Dhan / Kite / Groww / Upstox / INDmoney. Login-link flows:
  HDFC Sky, Kotak Neo (`begin_kotak_connect` / `verify_kotak_connection`), Motilal Oswal
  (`begin_mosl_connect` / `verify_mosl_connection`).
- Official Open API providers live in `engines/broker/rest_brokers.py`
  (`SUPPORTED_PROVIDERS` = `angel-one`, `icici-securities`, `paytm-money`), stored encrypted in
  `data/portfolio/broker_api_auth.json` (same Fernet key as broker auth).
- Secrets live only in the encrypted stores (`broker_mcp_auth.json` / `broker_api_auth.json`),
  are never returned by `/api/broker/status` / `/api/broker/mcp/status` / `/api/broker/providers`,
  and are never logged. PIN, TOTP, API secrets and request tokens used to obtain a daily
  session are not persisted at all.
- Sessions expire daily for Groww (no refresh), Upstox (daily re-auth), Kotak/Motilal/HDFC
  (server-controlled), Angel One / ICICI Breeze / Paytm Money (midnight IST). Expired
  connections are marked `requires_reauth` and surface as **REAUTH REQUIRED** in Settings.
- `sync_engine.run()` merges connected MCP and official-API providers, syncs each
  independently, and rebuilds the combined snapshot; `connection_mode` is `mcp`,
  `official_api`, or `mcp+api`.
- Provider fabric manifests added in `engines/providers/fabric.py` for all 8 new connectable
  providers (read-only capabilities only; `ORDER_EXECUTE` remains unresolvable).

## API endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/broker/mcp/{provider}/connect` | Start OAuth (Dhan, Kite, Groww, Upstox, INDmoney) or login-link flow (HDFC Sky, Kotak Neo with `{"ucc"}`, Motilal Oswal) |
| POST | `/api/broker/mcp/{provider}/verify` | Verify pending login-link flow (HDFC Sky, Kotak Neo, Motilal Oswal) |
| GET | `/api/broker/mcp/{provider}/callback` | OAuth redirect for Groww / Upstox / INDmoney (existing explicit Dhan/Kite callbacks unchanged) |
| POST | `/api/broker/official-api/{provider}/connect` | Connect Angel One SmartAPI / ICICI Breeze / Paytm Money Open API with credentials body |
| DELETE | `/api/broker/official-api/{provider}` | Disconnect and forget stored tokens |
| DELETE | `/api/broker/mcp/{provider}` | Disconnect an MCP provider |

Groww OAuth detail: Groww's DCR endpoint returns a shared client whose registered redirect is
the documented local `mcp-remote` callback `http://localhost:52155/oauth/callback`. On Groww
connect the backend starts a daemon HTTP listener on `127.0.0.1:52155` that receives the code,
completes the PKCE token exchange in-process, renders a small confirmation page, and stays
available for reconnects. If port 52155 is occupied, connect returns a clear 409 error.

## Settings UI (2026-12-26)

`frontend/src/pages/SettingsPage.tsx` renders one row per firm with integration badge
(blue = official MCP, violet = official Open API, grey = CSV import only), live status
(`CONNECTED`, `AUTH PENDING`, `REAUTH REQUIRED`, `CSV IMPORT ONLY`), and an expandable panel:
- OAuth MCPs: connect button → provider consent page in a new tab; Settings polls status.
- Login-link MCPs (`HDFC Sky`, `Kotak Neo`, `Motilal Oswal`): connect opens login page, then
  "Verify login" (and automatic polling) completes the connection and reports holdings count.
- Official APIs (`Angel One`, `ICICI Securities`, `Paytm Money`): credential form with
  password-type inputs for secrets, one-shot connect, never displays secrets again, and
  Reconnect/Disconnect once connected.
- SBIcap Securities: `CSV IMPORT ONLY` badge with an **Import CSV** link to `/portfolio` (manual ledger fallback opened from Portfolio Dashboard).

## Verification (2026-12-26)

- `tests/test_broker_mcp_expanded.py` (7 passed): read-only guards, Groww OAuth + dynamic
  tool discovery + sync, INDmoney client_secret_post + asset class filter + refresh, Upstox
  OAuth, Kotak Neo UCC/QR flow, Motilal Oswal login flow + blocked order tools, expanded routes
  and status list.
- `tests/test_rest_brokers.py` (5 passed): Angel One connect/sync/expiry/secret safety,
  ICICI Breeze checksum + holdings/positions, Paytm Money token exchange + discarded secrets,
  official API routes/disconnect, login failure not echoing secrets.
- Existing `tests/test_broker_mcp.py`, `tests/test_broker_security.py`,
  `tests/test_broker_holdings_portfolio.py`, `tests/test_market_provider_fabric.py` pass.
- Frontend `SettingsPage.test.tsx`: 16 tests passed (all 12 rows, new OAuth/login/API flows,
  SBIcap CSV-only, API disconnect); `tsc --noEmit` and oxlint clean.
- Live network checks: Upstox AS metadata + DCR (201), INDmoney AS metadata + DCR (201),
  Groww DCR (200, shared client) + AS metadata, Motilal Oswal MCP initialize/tools-list (28
  tools; order tools identified and blocked), Kotak Neo MCP initialize/tools-list (13 tools).
  Actual account login/sync requires the owner's broker credentials and was not attempted.


## Multi-account rollout (2026-12-28)

- **Every provider now supports multiple accounts:** the 8 official read-only MCP providers
  and the 3 official read-only Open API providers use an account-keyed store. SBIcap remains
  CSV-only.
- **Identity:** immutable `account_key` (`provider` for primary/legacy account,
  `provider-<SHORTCODE>` for additional accounts), mutable `short_code` (2-6 uppercase
  letters/numbers, unique per broker) and optional `label`. Primary accounts keep provider
  keys (`dhan`, `hdfc-sky`, `angel-one`) for compatibility.
- **Connect flows:** connect endpoints accept `short_code`/`account_id`; initial login of a
  new account requires initials in Settings; additional-account UI shows an
  Incognito/Private-window warning + copyable login link (no auto `window.open` on normal
  browser). Pending retries reuse pending state and issue a fresh link. Duplicate initials are
  blocked only against committed accounts.
- **Account operations:** `GET /api/broker/status` returns account-keyed `accounts[]` plus
  aggregated provider summaries; `PATCH /api/broker/accounts/{account_key}` renames
  initials/label; `DELETE /api/broker/accounts/{account_key}` disconnects one account.
- **Snapshots & sync:** `broker_holdings_<account_key>.csv` / `broker_positions_<account_key>.csv`;
  combined CSVs include account key in `broker`; sync reports `provider`/`account_key`/`short_code`;
  `/api/portfolio` returns a book per connected account.
- **Live state (2026-12-28):** Dhan `PD` 184 holdings, Dhan `SKHUF` 42 holdings, HDFC Sky
  `MAIN` 83 holdings / 27 MTF.

## Caveats

- Groww / Upstox / INDmoney / Kotak / Motilal tool names/schemas are live-discovered after
  auth except Kotak/Motilal where they were probed on 2026-12-26; if a provider renames tools
  so no read-only holdings tool matches, sync raises `MCP_TOOL_UNAVAILABLE` and Settings shows
  the error rather than fabricating data.
- ICICI Breeze `portfolioholdings` returns ICICI `stock_code`s (e.g. `RELIND`) which may not
  match NSE trading symbols; mapping via the Breeze security master is a follow-up.
- Groww's OAuth client is shared across DCR callers and limited to its registered redirects;
  the local callback relay assumes the platform backend runs on the same machine as the
  browser (current local/dev deployment).
- Angel One / ICICI / Paytm Money day sessions require reconnecting after midnight IST.
- SBIcap Securities cannot be connected programmatically until it publishes an official
  API/MCP; CSV upload through Portfolio → Dashboard → Open manual ledger remains available.
