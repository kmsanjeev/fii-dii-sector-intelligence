# fii-dii-sector-intelligence
The objective is to create an institutional-flow intelligence engine that continuously monitors NSE sectors and their constituent stocks, tracks money-flow behavior, identifies possible institutional activity, and generates actionable insights.

## VEDA relationship (current transition)

This repository remains the authoritative market-intelligence provider and
current host of its working runtime. VEDA's universal product and ecosystem
documentation authority is `D:\Projects\VEDA`; no source or data migration is
claimed. The provider boundary and transition record are documented in
`docs/governance/VEDA-INDEPENDENCE-TRANSITION.md`.

## Current state (updated 2026-12-29)

- **Data:** PostgreSQL source-of-truth Phases 1/2 on `veda-postgres` (`127.0.0.1:5433`); pipeline run `20261227_211645` 56/56 DONE. Canonical classification v5 (3,119 rows), sector rotation 27/27 restored, REIT/InvIT price history + intelligence fixed. Raw `data/NSE/bhavcopy/**` and `data/NSE/adjusted_equity/**` remain file-backed.
- **Brokers & Portfolio:** all 8 official read-only MCP providers + 3 official read-only Open API providers support multi-account identity (`account_key`, initials `short_code`, label), per-account auth/snapshots/rename/disconnect, and Portfolio books. Portfolio opens on a Dashboard with independent broker gizmos, unified Cash/MTF holdings and separate F&O positions; manual ledger is a Dashboard fallback.
- **Trade Desk (paper only):** Today's Futures Playbook (`/trade-desk`) with bounded LONG/SHORT plans, risk sizing, rationale/invalidation, NO TRADE state and explicit UNCALIBRATED/PAPER ONLY boundary. Plan cards show NSE MCP live price via a glowing green live dot / red market-closed dot. Paper Book supports ARMED→OPEN→T1/T2/SL/SQUARE-OFF lifecycle, Indian futures costs (slippage/brokerage/STT/exchange/SEBI/stamp/GST), risk guards (5/day, 5 open, ₹25k open risk, -₹10k daily loss kill switch, 13:00 IST cutoff) and EOD journal snapshots. Replay/Backtest Lab runs ORB+VWAP on stored intraday bars and maps trades to Paper Book lifecycle statuses. HDFC Sky backfill completed for all **218 F&O symbols, 993,011 5m `equity_proxy` bars, 63 sessions (2026-09-28..2026-12-29, 26 MB)**; full replay is **negative** (3,023 trades, 32.98% win, -0.063R expectancy, PF 0.85, -191.398R total, max DD 197.012R) so the default strategy is **NOT validated** and must be redesigned/calibrated on real futures bars + OI before paper/live rollout. Intraday confirmation gate (5m ORB + VWAP + RVOL >=1.5x before ARMED→OPEN) is implemented fail-closed with persisted snapshot.
- **UI & Auth:** Settings hub (Broker Integration default), themed Admin Console, restyled Research Control Centre and Empirical Case Intake, broker logos, RSI Cross-style split login screen, top status-line animated login avatar, dark native select fix.
- **Disk cleanup (2026-12-29):** old standalone `D:\Projects\rsi-cross` archive deleted after native RSI Cross parity; 2.66 GB freed on `D:`; no files/data remain on `C:` except 3 tiny recent shortcuts.
- **Docs:** see `docs/PROJECT_MASTER_STATE.md`, `docs/governance/MASTER_CHECKLIST.md` (Sections 32-35 incl. pending jobs), `docs/governance/MASTER_ROADMAP.md`, and `docs/governance/CHANGELOG.md`.
