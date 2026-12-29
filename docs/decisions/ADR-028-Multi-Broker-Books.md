# ADR-028 — Multi-Broker Books, MTF/F&O Positions and Dense Broker/Portfolio Tabs

Status: Accepted
Date: 2026-12-25
Related: ADR-027 (broker MCP connections — multi-broker sync supersedes its
single «active sync broker» rule in part), `docs/modules/BROKER_MCP_CONNECTIONS.md`

## Context

With both Dhan and HDFC Sky connected (HDFC Sky connected later), sync only pulled the
most recently connected broker because `sync_engine.run()` used
`mcp_broker.get_active_connection()`. Each provider wrote to the same
`broker_holdings.csv`, so one broker's book overwrote the other. Two data gaps were also
observed live:

- HDFC Sky returns `quantity` (free demat quantity) alongside `net_holding_quantity` and
  `pledge_quantity`; using only `quantity` dropped 16 fully pledged/MTF rows and truncated
  10 partially pledged rows (40 instead of 56 securities — e.g. EQUITASBNK 72 free of 684
  held, 612 pledged).
- Open positions (F&O / intraday / MTF) were ignored (`McpBrokerAdapter.get_positions()`
  returned `[]`), although all three providers expose read-only position data
  (`portfolio_agent_tool positions`, `fetchPositions`, `portfolio positions`).

The Broker and Portfolio pages also wasted most of the viewport on status banners, sync
controls and the manual transaction form, and the Portfolio page mixed every source in one
table with no per-broker view.

## Decision

1. **Sync every connected broker.** `sync_engine.run()` uses
   `mcp_broker.get_connected_connections()` and syncs each connected/healthy MCP provider
   independently. `active_provider` remains the most recently connected broker for display
   only. Result status is `DONE` (all succeeded), `PARTIAL` (some failed, with per-provider
   errors) or `FAILED`; legacy encrypted REST credentials remain a fallback only when no MCP
   broker is connected.
2. **Per-broker snapshots + combined snapshot.**
   - `data/portfolio/broker_holdings_<provider>.csv` — that broker's holdings (new `broker`
     column + existing `HOLDINGS_COLS`).
   - `data/portfolio/broker_positions_<provider>.csv` — that broker's open positions
     (`broker, symbol, exchange, product, segment, qty, avg_cost, ltp, pnl, last_synced`).
   - `data/portfolio/broker_holdings.csv` / `broker_positions.csv` — combined snapshots
     rebuilt from all currently connected providers' latest files after every sync (a
     disconnected broker drops out of the combined books; its cached file stays on disk).
3. **HDFC Sky uses `net_holding_quantity` as holding quantity** (free + pledged/MTF
   collateral), so pledged/MTF shares are included in holdings. HDFC `fetchHoldings` is
   retried up to 3 times on the intermittent `{"status":"","data":{"holdings":null}}`
   response instead of overwriting holdings with zero rows.
4. **Positions are pulled per provider** (without failing the holdings sync if a positions
   call fails — the error is reported as `positions_error`):
   - Dhan `portfolio_agent_tool` action `positions` (text parser; no-positions message
     live-verified, non-empty layout best-effort).
   - HDFC Sky `fetchPositions` netwise `historical` + `live`, deduped.
   - Zerodha Kite `portfolio(mode=positions)`, `view=net` rows only.
   Positions are stored/displayed separately from holdings (F&O/MTF/intraday section).
5. **Portfolio engine keeps books separate, aggregates only the summary.**
   `portfolio_engine.load_broker_snapshot(provider)` reads one broker's book; the combined
   snapshot is aggregated by symbol (summed qty, weighted avg cost) for the all-books summary
   and the `positions` compatibility payload. `broker_portfolio(provider)` and
   `ledger_portfolio()` expose per-book positions with the existing intelligence overlay.
   `GET /api/portfolio` adds `brokers: [...]` (one entry per connected broker, including
   `open_positions`) and `ledger`; the transaction ledger remains authoritative for symbols
   it mentions.
6. **API additions:** `GET /api/broker/holdings?broker=<id|all>`,
   `GET /api/broker/positions?broker=<id|all>`; `GET /api/broker/status` adds `brokers`
   (per-broker connected/reauth/active flags, holdings/positions counts, last sync) and
   `positions_count`; sync responses add `brokers`, `providers`, `positions_count`.
7. **UI redesign (dense institutional terminal):** Broker page collapses status, tabs and
   actions into two compact lines (broker strip + tab/toolbar row), shows separate broker
   tabs with per-book summary line and dense holdings table, an F&O/MTF positions table when
   present, and a collapsible one-line CSV import. Portfolio page uses a compact KPI rail
   for the combined summary, one tab per connected broker plus a `Ledger` tab (manual
   transactions/CSV/transaction history moved into the Ledger tab), per-book dense tables
   and a collapsible «Risk & analytics» section that lazy-mounts the existing risk panels.

## Consequences

- Both Dhan and HDFC Sky books now sync in one action; live verification 2026-12-25:
  `POST /api/broker/sync-trades` → 240 holdings (Dhan 184 + HDFC Sky 56) across 2 brokers,
  0 open positions (both accounts currently report none), 0 trades.
- HDFC Sky now shows 56 securities (including 26 pledged/MTF rows: ACC 28, ITC 214,
  EQUITASBNK 684, …) vs 40 before.
- Combined Portfolio summary: 220 unique symbols after symbol-level aggregation (240 broker
  rows minus 20 overlapping symbols), invested ₹57.97L, value ₹54.37L, P&L -₹3.60L (-6.21%).
- Position ingestion code paths are implemented and unit-tested for all providers, but live
  non-empty F&O/MTF position payloads were not available (both accounts returned no open
  positions); Dhan's non-empty positions text parser remains best-effort.
- HDFC raw `fetchHoldings` also returns 27 zero-net rows (quantity/net_holding = 0 with a
  non-zero `pms_quantity`); these are excluded as they are not current holdings.
