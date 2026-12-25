# ADR-026 — Broker MCP/REST Evaluation for RSI Cross Intraday + Portfolio Sync

Status: Accepted — **superseded in part by ADR-027 (2026-12-25)**: read-only broker MCP connections for Dhan, HDFC Sky and Zerodha Kite are now implemented per owner request; ADR-026's entitlement, read-only, no-order and fallback guardrails remain in force.
Date: 2026-12-25
Related: ADR-025 (RSI Cross native integration), ADR-013 (broker independence),
`docs/current-state/veda-market-data-provider-fabric-001/`,
`docs/current-state/veda-market-intraday-provider-access-validation-rx1/`,
`docs/modules/RSI_CROSS.md`

## Context

ADR-025 scheduled a parallel spike: evaluate broker MCP/REST candidates for
**intraday candles** and **read-only portfolio sync** for RSI Cross, tested
before selection. Research-only scope is unchanged: no orders, no strategy
execution, and `ORDER_EXECUTE` remains prohibited.

The platform already provides:

- `engines/providers/fabric.py` — broker-agnostic manifests, capability
  vocabulary, sanitized connections and fail-closed resolution
  (`GET /api/broker/providers`, `POST /api/broker/providers/resolve`);
- `engines/broker/` — `BrokerAdapter` boundary, `DhanAdapter`, `CsvAdapter`,
  and `sync_engine.py` (encrypted `data/portfolio/broker_auth.json`,
  holdings/trade sync, portfolio rebuild);
- `engines/providers/dhan_auth.py` — Dhan TOTP/keyring enrollment,
  expiry-aware token cache and `data/intraday/provider_state.json` validation
  state;
- `engines/rsi_cross/nse_mcp.py` — read-only NSE live-cash research provider;
- local governed EOD stores and RSI Cross DuckDB.

### Evidence reviewed (2026-12-25, read-only, no secrets printed)

Existing evaluations:

- `veda-market-data-provider-fabric-001`: Dhan is the only implemented
  authenticated market-data adapter; Zerodha/Kite and HDFC Sky are manifest-only;
  yfinance is compatibility only; nselib/nsepython are research candidates;
  `ORDER_EXECUTE` is never resolved.
- `veda-market-intraday-provider-access-validation-rx1` (2026-08-22):
  Dhan TOTP auth/profile HTTP 200; Data API plan `Deactive`; historical
  equity/futures/OI, quote and option-chain probes blocked by
  `DATA_ENTITLEMENT_REQUIRED`; live stream `LIVE_SESSION_VALIDATION_PENDING`;
  no real candles accepted or persisted.

Live local state on 2026-12-25:

- `data/intraday/provider_state.json`: `authenticated: true`,
  `data_plan: DEACTIVE`, `data_validity: NA`,
  `runtime_health: ENTITLEMENT_BLOCKED`, all probes `BLOCKED`
  (`DATA_ENTITLEMENT_REQUIRED`), `live_stream: LIVE_SESSION_VALIDATION_PENDING`,
  `orders_called: false`.
- `GET /api/broker/providers`: Dhan connection has `auth_state: VALID`,
  `connection_state: CONNECTED`, `entitlement_state: ENTITLEMENT_REQUIRED`,
  `health: ENTITLEMENT_BLOCKED`.
- Capability resolver (`POST /api/broker/providers/resolve`):
  - `INTRADAY_HISTORY`, `LIVE_QUOTE`, `LIVE_LTP` → `selected_provider: null`,
    `reason: AUTHORIZED_LIVE_PROVIDER_REQUIRED`
  - `HOLDINGS`, `POSITIONS`, `FUNDS`, `TRADES` → `selected_provider: null`,
    `reason: NO_CONFIGURED_PROVIDER` (Dhan is rejected by the entitlement gate)
  - `PORTFOLIO_IMPORT` → `local-governed` with `csv-import` alternative
  - `ORDER_EXECUTE` → `selected_provider: null`
- Credential-path split observed: `DhanAuthManager` uses OS keyring (provider
  fabric shows Dhan `CONNECTED`), while `GET /api/broker/status` and
  `/api/broker/sync` use the separate encrypted `broker_auth.json`
  (`/api/broker/status` reports `connected: false` when only keyring
  enrollment exists).

## Options evaluated

| Option | Intraday candles / live | Read-only portfolio | Effort / risk | Decision |
|---|---|---|---|---|
| Broker-provided or community MCP servers | No broker MCP server is registered, tested or validated in the current fabric/research; community MCP servers are unvetted third parties with credential-exfiltration and availability risk | None validated | New trust boundary, secret-handling risk, no SLA | **Reject for this cycle** |
| **Dhan REST/WebSocket** (existing adapter, provider fabric) | Already implemented; auth works; **blocked only by inactive Data API entitlement** | Adapter exists; credential-path unification and entitlement gate required | Lowest incremental effort; account-plan action required | **Select #1 — gated** |
| Zerodha Kite Connect REST/WebSocket | Documented capabilities (candles, quotes, WebSocket, depth, futures/OI); adapter not implemented; OAuth redirect login | Documented; separate auth plumbing | Medium–high: OAuth callback, token lifecycle, new adapter + tests | **Fallback candidate only, after Dhan path validated** |
| HDFC Sky Open API | No capabilities advertised; `POLICY_REVIEW_REQUIRED` | Unknown | Policy/licensing scope unresolved | **Reject for now** |
| CSV import (`CsvAdapter`) | Not applicable | Works now; no broker credentials | None | **Keep as interim portfolio-import path** |
| local-governed EOD + NSE MCP | EOD + live cash research already used by RSI Cross | Not broker holdings | Existing | **Keep as research/EOD authority** |
| Upstox / Angel One / Fyers / others | Not in current fabric manifests; not evaluated | Not implemented | New manifest + adapter + policy review per broker | **Out of scope** |

## Decision

1. **Direct REST/WebSocket through the provider fabric, not broker MCP.**
   RSI Cross will not integrate broker MCP servers. If a broker later publishes
   an official MCP server with documented auth/entitlement and read-only scopes,
   it may be re-evaluated under a new ADR; community servers are not accepted.
2. **Dhan is the first and only implementation target, entitlement-gated.**
   Intraday/live and portfolio capabilities must continue to resolve through the
   provider fabric fail-closed policy. No data is fetched, cached, charted or
   claimed for RSI Cross until the enrolled account's Data API plan is active
   and the RX1 validation is rerun with real accepted responses.
3. **Immediate unblocking action is external:** activate the Dhan Data API plan
   on the enrolled account, then rerun the bounded access validation
   (`scripts/validate_intraday_provider_access_rx1.py`) and verify at minimum:
   historical 1m/5m/15m equity candles, futures/OI probe, batch quote, and one
   market-hours WebSocket subscribe/heartbeat/unsubscribe session. Only after
   that may RSI Cross expose intraday timeframes on `SharedPriceChart`
   (`rsi_futures` mode currently hides intraday buttons by design).
4. **Unify Dhan credential lifecycle before portfolio sync is promoted as
   broker-backed.** Today keyring enrollment (`DhanAuthManager`) and
   `broker_auth.json` (`sync_engine`) are separate; choose one source of truth
   (recommended: keyring enrollment via `DhanAuthManager`), make
   `/api/broker/status` and `sync_engine` consume it, require fabric
   `HOLDINGS`/`TRADES` entitlement + health, and keep `ORDER_EXECUTE`
   unresolvable. Until then, the Portfolio broker-sync strip remains gated on
   `/api/broker/status.connected`, and CSV import remains available.
5. **Zerodha Kite Connect is the fallback adapter candidate** if Dhan
   entitlement is not activated or multi-broker is later prioritized. Do not
   implement it until the Dhan path is validated or the product owner
   explicitly prioritizes multi-broker; when implemented, it must use the
   provider fabric, secure server-side OAuth token handling, contract tests and
   the same fail-closed resolver.
6. **HDFC Sky is rejected for now** — zero advertised capabilities and
   `POLICY_REVIEW_REQUIRED`; revisit only after official portal scope and
   licensing are validated.
7. **No order placement, no broker order endpoints, no silent fallback.**
   NSE MCP remains the RSI Cross live-cash research provider; local governed EOD
   remains the EOD authority. Broker/live data must never silently replace EOD
   or fabricate missing values.

## Consequences

- Phase 3 broker evaluation decision is closed; no new broker adapter or MCP
  client code is added in this slice.
- Blocked follow-ups (in order):
  1. Account owner activates Dhan Data API plan; rerun RX1 validation and
     record fresh evidence.
  2. Unify Dhan keyring/`broker_auth.json` credential lifecycle + tests.
  3. Enable RSI Cross intraday chart modes only after real intraday validation.
  4. Build Zerodha adapter only on explicit priority; leave HDFC Sky unimplemented.
- Existing `GET /api/broker/providers`, capability resolver, Settings provider
  fabric table and Portfolio sync strip remain the operator interface for
  connection/entitlement state.
