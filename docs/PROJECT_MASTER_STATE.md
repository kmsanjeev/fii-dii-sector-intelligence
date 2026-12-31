# FII-DII SECTOR INTELLIGENCE PLATFORM
# MASTER PROJECT STATE
# Version 4.94.0 | 2026-12-31

## CURRENT PLATFORM STATE - 2026-12-29 (baseline) + 2026-12-31 MIGRATION ADDENDUM

This is the authoritative current-state snapshot after the 2026-12-29 delivery
cycle, with the 2026-12-30 core-integrity addendum and 2026-12-31 engine
migration addendum below. Earlier dated sections remain as historical evidence.

### 2026-12-31 Addendum - Engine Migration Phase 1-2 (Guardrails + 6 Engines)

- **Migration guardrails:** `docs/governance/MIGRATION_GUARDRAILS.md`,
  `scripts/check_migration_guardrails.py`, `MIGRATION_LEDGER.csv`,
  `MIGRATION_CARD_TEMPLATE.md`, 9 guardrail tests, pre-commit hook wired.
  Full engine audit: `docs/audits/ENGINE_AUDIT_2026-12-30.md` (324 files).
- **Phase 1 safety containment VERIFIED:** live order routing locked behind env
  `VEDA_LIVE_TRADING_ENABLED=1` + governed `live_trading_gate.json`; router returns
  409 for live toggle when closed; risk checks fail closed (portfolio value,
  holdings, cash, pending, inputs); order manager uses real sector exposure/cash and
  validates orders; Dhan adapter constructor fixed (`DhanContext`), gated, validated,
  uses traded average price; backup runner target allowlist.
- **Phase 2 data foundation VERIFIED:** `nse_equity_acquisition_engine` treats raw
  bhavcopy as immutable (no overwrite/delete; atomic new downloads; ISIN overlay in
  cache; cache/reports moved out of raw tree); `price_adjustment_engine` atomic
  writes and no-delete `--full` rebuild.
- **Tests:** 25 execution + 7 backup + 10 acquisition + 3 price adjustment passed;
  all post-gate ledger checks clean. Ledger has 6 VERIFIED rows with evidence in
  `docs/governance/migration_evidence/`.
- **Working tree:** engine migration changes committed for user review.
- **Phase 2 complete (5 engines VERIFIED):** adds `stock_history_builder.py`,
  `nse_fno_acquisition_engine.py`, `nse_corporate_actions_acquisition_engine.py` to the
  two earlier data-foundation engines (raw immutability, safe full rebuild, atomic
  corporate-action writes, accurate new-record counts, recovery queue, rate limiting).
- **Phase 3 started (VERIFIED):** `technical_engine.py` per-symbol freshness columns
  (`data_as_of_date`, `is_stale`) and RSI 100-on-zero-loss fix.
- **Phase 4 started (VERIFIED):** `feature_engineering.py` label maps aligned with live
  producers (`LONG_BUILDUP`/`SHORT_COVERING`/..., rotation/valuation/trend labels);
  `backtest/metrics.py` honest per-trade ratios, PF None without losses, drawdown None
  for overlapping/undated trades.
- **Phase 5 started (VERIFIED):** attachment hydration server-only (no client excerpt
  prompt injection); research fetch DNS+redirect SSRF validation and streaming size cap.
- **Phase 3 additions (VERIFIED):** `key_levels_engine.py` complete-period pivots +
  fail-closed ATR; `participant_acquisition_engine.py` NaN missing values, narrow
  unavailable-error classifier, merged recovery queue; `participant_flow_engine.py` and
  `participant_intelligence_engine.py` cfg paths + ASCII output.
- **Phase 3/5 additions (VERIFIED):** `sector_capital_flow_engine.py` consistent
  NaN/zero attribution for absent sectors; `ai/research/platform/service.py` monotonic
  runtime budget + real P1/P9/P10/P12 promotion preflight checks.
- **Phase 4 additional engines (VERIFIED):** `trade_conviction_engine.py` current
  producer labels + latest sector snapshot; `backtest_engine.py` no stale horizon exits,
  label-screen look-ahead disabled, next-session momentum entry.
- **Phase 6 cleanup (VERIFIED):** education and marriage M001 inventory engines fixed
  from `parents[3]` to `parents[2]` so default scans/writes stay inside the repository;
  education print output ASCII-clean.
- **Phase 5 intent routing (VERIFIED):** `ai/chatbot/intent_router.py` birth-info cue
  requirement, imperative-only research intent, softened KUNDLI system prompt.
- **Phase 5 chat safety (VERIFIED):** `ai/chatbot/chat_engine.py` removed Kundli
  `verbatim` sanitize bypass; all successful replies pass `sanitize_reply()`.
- **Phase 3 COMPLETE (19 engines VERIFIED):** technical, key levels, price momentum,
  bull-run probability, F&O stage, participant acquisition/flow/intelligence, sector
  capital flow/flow score/rotation, all 8 risk engines. `sector_flow_score_engine` logs
  made ASCII; rest verification-only with contract tests.
- **Phase 4 COMPLETE (8 engines VERIFIED):** `feature_engineering`, `metrics`,
  `trade_conviction_engine`, `backtest_engine`, `accumulation_model`, `bull_run_model`,
  `forward_return_model`, `insider_trade_engine`. Model training refuses single-snapshot
  matrices; bull-run class probabilities aligned by `classes_`; forward-return labels
  sorted by date; insider 30d/90d windows truthful.
- **Phase 5 COMPLETE (8 engines VERIFIED):** `attachments/service.py`,
  `research/platform/external_providers.py`, `research/platform/service.py`,
  `chatbot/intent_router.py`, `chatbot/chat_engine.py`, plus second-pass migrations
  `research/platform/store.py` (atomic `next_id`, PostgreSQL advisory lease lock,
  `delete_core_knowledge`), `knowledge/review_service.py` (per-path approval lock,
  unique temp atomic replace), `research/platform/promotion.py` (staged atomic file
  transaction + rollback). Service blocks promotion of candidates backed by
  prompt-injection-flagged sources via preflight P13 (ingestion flags and sanitizes
  content as data) and restores DB core rows + docs on failed promotion. Tests: 36
  targeted passed plus Veda security/integration/P009/P010 24 passed (`test_research_store_concurrency`,
  `test_phase5_review_concurrency`, `test_veda_knowledge_review_service`,
  `test_phase5_promotion_atomic`, `test_veda_research_promotion_p010`,
  `test_veda_research_runtime_p009`, `test_research_platform_budget_guard`).
- **Phase 6 cleanup COMPLETE (11 engines VERIFIED):** deleted stale
  `index_intelligence_engine_v1_backup.py` and 0-byte `cache_manager.py`; deleted
  dead legacy classifiers (`auto_classification_engine_v2`, `classification_engine`,
  `classification_engine_v4`, `screener_classification_engine`); stripped UTF-8 BOM
  from `financial_results_engine.py` and `wealth_governance.py`;
  `classification_refresh_engine.py` now writes the NIFTY 50 snapshot to a derived
  cache path (raw untouched), preserves fields missing from v4, and fails closed
  when nselib index config is unavailable. Tests: classification + financial results
  + wealth governance 40 passed.
- **Consolidated migration tests:** new suites add passing coverage per engine.
  Ledger has 55 VERIFIED rows (Phase 6 = 11) with evidence.
- **Phase 7 final verification COMPLETE:** ledger 55/55 VERIFIED with evidence and
  compiling engines; migration suites pass (including 24 Veda P13 tests, 18 service
  post-gate, 49 Phase 6/guardrail tests). Full-suite baseline 1,917 passed / 7 failed:
  4 Veda failures fixed and retested; 3 remaining failures are unrelated/pre-existing
  (API contract baseline from uncommitted symbol-history work, date-dependent
  corporate-intelligence fixture, production momentum data drift).
- **Remaining queue:** none for engine migration; unrelated working-tree changes
  (symbol-history UI, futures playbook, news, weekly RSI research, data-migration
  schema/SQL) remain separate and uncommitted.

### 2026-12-30 Addendum - Core Data Integrity, Portfolio Validation & Ops Debt

- **Corporate-action adjustment:** `parse_adjustment_factor` fixed to normalise
  legacy `SPLT`/`FRM` wording; 13 missed face-value splits now have exact
  `SPLIT` factors (JSWSTEEL 2017, KARURVYSYA 2016, SOLARINDS 2016, etc.).
  `nse_corporate_actions_derived.csv/.parquet` refreshed; adjusted bhavcopy
  1995-2017 rebuilt via `price_adjustment_engine`; 13 `stock_history` symbols
  repaired via `scripts/repair_missing_split_adjustments.py` (PG mirror synced).
  `tests/test_corporate_actions_refresh.py` 70 passed.
- **Freshness:** `stock_history_builder` incremental refresh processed the
  pending 2026-12-28/29 adjusted bhavcopy sessions (manifest advanced from
  2026-12-24). Freshness audit caught 49 stale symbols before refresh.
- **Weekly RSI big-move rule - Rs 10L portfolio validation:**
  `engines/backtest/weekly_rsi_portfolio.py` + `scripts/validate_weekly_rsi_portfolio.py`
  (0.5% risk/trade, max 3 positions, 20% notional cap, 11 bps round-trip,
  next-week-open execution, 2016-2026, 214/218 active F&O symbols loaded).
  Full: +13.77% total, 1.00% CAGR, -11.08% max DD, PF 1.34, 117 trades.
  Train 2016-2021: +13.77%, 2.17% CAGR, PF 1.55. OOS 2022-2026: +0.37%,
  0.07% CAGR, PF 1.09 vs NIFTY +232.5% full / 11.57% CAGR and +41.89% OOS /
  7.29% CAGR. **FAIL economic hurdle**; research only, no paper/live wiring.
- **Ops/tests:** `backup.ps1` default moved off removed `F:` to
  `FII_DII_BACKUP_TARGET` or `D:\Projects\fii-dii-backups` with free-space
  preflight (correctly refuses D: with ~11-12 GB free vs ~30.4 GB required);
  freshness test deterministic `updated_override`; API contract baseline
  regenerated (210 paths / 226 operations); both suites 8 passed. `/api/news`
  now returns `state` OK/NO_NEWS + message. New tests:
  `test_weekly_rsi_portfolio.py` 2, `test_news_no_news_state.py` 2.
- **Not touched (per user):** broker verification deferred; live/paper trading
  gates unchanged; all strategies remain UNCALIBRATED / PAPER ONLY.

### Delivery Progress Snapshot - 2026-12-29

| Area | Progress | Evidence / Notes |
|---|---|---|
| PostgreSQL source-of-truth + pipeline | COMPLETE | `veda-postgres` `:5433`; pipeline run `20261227_211645` 56/56; classification v5; sector rotation 27/27 |
| Multi-account brokers + Portfolio | COMPLETE | 8 MCP + 3 Open API providers; live Dhan PD/SKHUF + HDFC Sky MAIN; Dashboard/books/unified holdings/F&O card |
| Global Brokers (Delta Exchange) | COMPLETE (connect flow + signed read-only API) | Settings  **GLOBAL BROKERS** section (extensible for future foreign brokers); Delta Exchange India via official REST API (`api.india.delta.exchange`, HMAC-SHA256 read-only GETs: wallet balances, margined positions; no order endpoints), encrypted credentials, provider fabric manifest; user API key required (Delta hosted MCP app registration is separate/allowlisted) |
| Live market data + Data Control | COMPLETE | 1s NSE marquee with NSE MCP fallback; persisted Data Control run history + artifact fallback |
| Trade Desk playbook + live price | COMPLETE (PAPER ONLY) | `/trade-desk`, `/api/futures-playbook`; NSE MCP `/quotes` with green live / red closed dot; scores UNCALIBRATED |
| Paper Book | COMPLETE (PAPER ONLY) | Lifecycle, MTM/R/MFE/MAE, costs, guards, EOD journal, UI actions; **intraday confirmation gate** (5m ORB + VWAP + RVOL >=1.5x; fail-closed missing bars; snapshot persisted) complete 2026-12-29; live smoke verified |
| Replay & Validation Pack | COMPLETE (full store + replay run) | Backfill completed 29 Dec 19:21 IST + manual `&` recovery: **218/218 F&O symbols, 993,011 5m bars, 217 symbols at 63 sessions (ICICILIFE 46)**, 26 MB, `failed=0`; **full 218-symbol replay (63 sessions, 93 calendar days, equity_proxy)**: 3,023 trades, 997W/2,026L, 32.98% win, total **-191.398R**, expectancy **-0.063R**, PF 0.85, max DD 197.012R, net **-₹1,080,093.99** with actual F&O lot sizes (1 lot/trade; qty_mode `actual_fno_contract_lot_size_1_lot`, 218/218 mapped; exits: 410 T2_HIT, 253 STOPPED, 556 SQUARE_OFF, 1,804 VWAP exits) -> **negative expectancy; strategy NOT validated, no live orders** |
| Real intraday futures validation | PARTIAL / BLOCKED FOR FUTURES | Cash-equity proxy bars ingested via HDFC Sky (63 sessions, 218 symbols); still need actual futures contract bars + OI and a redesigned/calibrated strategy; no Yahoo/yfinance quote fallback |
| Paper-trading calibration | PENDING | 4-8 weeks paper trading + broker-verify costs/margin before live orders; intraday confirmation gate (5m ORB + VWAP + RVOL) is complete |
| Old rsi-cross archive cleanup | COMPLETE | 2.66 GB freed on `D:`; 0 files remain; only empty locked folder shell + 3 tiny `C:` shortcuts |
| Backlog (brokers/data/fundamentals) | PENDING | Non-Dhan live verification, full-universe backfill, PG migration of raw bhavcopy/adjusted equity, financial-sector ROCE/OPM, no-news state, F2 concall ~4k, sector deadband/FPI proxy, known test caveats |

### Data, Database & Pipeline

- **PostgreSQL source of truth (Phases 1/2 complete):** governed DB layer runs on
  `veda-postgres` at `127.0.0.1:5433`. The project does not touch the unrelated
  PostgreSQL on port `5432`. `data/NSE/bhavcopy/**` and
  `data/NSE/adjusted_equity/**` remain file-backed raw stores.
- **Pipeline run `20261227_211645`:** 56/56 stages completed `DONE`. KU/Gann,
  DataLoader, report v2 and stock-page fixes are in place.
- **Classification v5:** `data/reference/company_classification_v5.csv` is the
  canonical classification (3,119 rows). The 816 `OTHER` bucket was resolved as
  446 stocks + 370 ETFs; ETF registry added and `sector_capital_flow_engine.py`
  v5 excludes ETFs from stock flow attribution. Evidence:
  `docs/audits/OTHER_BUCKET_816_SCREENER_VALIDATION_2026-12-28.md`.
- **Sector rotation:** fixed to exclude `sanity/*_sanity.csv`; 27/27 sectors
  restored and relative-performance axis anchored. Lifecycle grouping remains
  intentional: `EARLY_ROTATION -> STRONG_ACCUMULATION -> PRICE_LED -> NEUTRAL ->
  DISTRIBUTION`.
- **Participant/regime refresh (2026-12-28):** NSE 2026-12-28 F&O participant data refreshed after the 18:00 run; flow/intelligence + sector flow/score/rotation + bull-run recomputed. Latest strip: NEUTRAL, Smart Money +1.19, FII Conv 50%, DII Conv 35%, Retail +38.62, data date 2026-12-28; `/api/market/regime` exposes DII/Retail fields and RegimeBanner shows DII, Retail and data date.
- **REIT/InvIT price history:** `HISTORY_SERIES = {"EQ", "RR", "IV"}` retained by
  acquisition and `stock_history_builder`; backfilled 2026 raw/adjusted bhavcopy
  (252 sessions) and 19 trust parquet histories. Dhan's six REIT holdings now
  have live LTP/value/P&L.
- **REIT/InvIT intelligence:** technical, key levels, price momentum, bull-run,
  ML feature matrix and `ml_scores_combined.csv` include RR/IV using v5
  classification; portfolio and sync overlays prefer combined ML scores with
  sector fallback; stock API publishes `cmp_close_inr`.

### Broker Integration & Portfolio

- **All broker providers now support multiple accounts:** 8 official read-only
  MCP providers (Dhan, Zerodha Kite, HDFC Sky, Groww, Upstox, INDmoney, Kotak
  Neo, Motilal Oswal) + 3 official read-only Open API providers (Angel One
  SmartAPI, ICICI Securities Breeze, Paytm Money). SBIcap Securities remains
  CSV-import only. No community wrappers and no order/execution tools.
- **Account model:** immutable `account_key` (`provider` for primary/legacy,
  `provider-<SHORTCODE>` for additional accounts), mutable `short_code` (2-6
  uppercase letters/numbers, unique per broker) and optional `label`.
  Primary accounts retain provider-key compatibility.
- **Account-keyed operations:** per-account auth tokens, per-account reauth,
  account status + active account, snapshots
  (`broker_holdings_<account_key>.csv` / `broker_positions_<account_key>.csv`),
  sync result rows with `provider`/`account_key`/`short_code`, and
  `PATCH/DELETE /api/broker/accounts/{account_key}` for both MCP and API stores.
- **Additional-account UX:** Settings requires initials for new accounts, shows
  connected accounts with Rename/Reconnect/Disconnect, and presents an
  Incognito/Private-window warning plus copyable login link instead of
  auto-opening a normal browser. Pending login retries reuse the pending attempt
  and issue a fresh link; duplicate initials are blocked only after commit.
- **Portfolio:** Portfolio opens on a Dashboard tab with independent broker
  gizmos ordered by connection sequence. Each account has its own book tab.
  The primary Ledger tab was retired; manual ledger/CSV import remains reachable
  from Dashboard via `Open manual ledger` as an optional fallback.
- **Uniform holdings view:** one holdings/MTF table with `Product` (`Cash` /
  `MTF`), MTF rows deduplicated, MTF-only rows appended, non-MTF open positions
  in a separate `F&O POSITIONS` card. Headers are sortable and include `Long SL`,
  `Target 1`, `Target 2` from `key_levels.csv`.
- **Live verified accounts (2026-12-28):** Dhan `PD` 184 holdings, Dhan `SKHUF`
  42 holdings, HDFC Sky `MAIN` 83 holdings / 27 MTF. Portfolio 3 books served in
  ~4-5 s; HDFC normalization exposes 56 Cash + 27 MTF.

### GUI, Admin & Auth

- **Settings hub:** sectioned layout with overview rail and left navigation:
  INTEGRATIONS (Broker Integration, Market Data Providers, AI Provider Chain),
  PLATFORM (Platform & Session, Data & Notes), ADMINISTRATION (Admin Console for
  admins/local mode).
- **Admin Console:** `/admin` rebuilt in the compact dark template with overview
  strip, grouped sidebar and themed Users, API Keys, Auth Config, Veda Access,
  My Password, Research and Empirical Cases panels.
- **Research & Empirical:** Research Control Centre and Empirical Case Intake
  rebuilt with template cards, compact metrics, sub-tab strips, grouped case
  intake form, staged bulk upload previews and dark tables.
- **Broker logos:** local assets in `frontend/public/broker-logos/` and
  `BrokerLogo` component with fallback; shown in Portfolio, Broker and Settings.
- **Login screen & action:** LoginPage matches the RSI Cross split desk-paper
  design using copied Instrument Sans / IBM Plex Mono fonts, with show/hide
  password toggle. The icon-only login action sits in the topmost regime line
  at the far right, directly above the Veda button, using transparent animated
  3D avatar `public/icons/user-3d-motion.svg` (26x26, wave gradient, hover
  zoom-in).
- **Auth behaviour:** auth remains disabled by default in local config.
  `AuthGate` preserves a locally stored login session while enforcement is
  disabled, and `LoginPage` lets an existing local account sign in to switch
  roles/preview admin; production auth semantics are unchanged.
- **Select theming fix:** global dark `color-scheme` + option colors remove
  white-on-white native option text that was visible only on hover.
- **Live index marquee (2026-12-29):** `IndicesTicker` replaces static 30D returns
  with live NSE index level + intraday change during market hours (Mon-Fri
  09:15-15:30 IST). `backend/services/live_indices.py` serves `GET /api/market/indices`
  from NSE public `allIndices` (one persistent-session request for all 13 indices,
  cache-busted with `_=<ms>` + `no-cache` headers because bare keep-alive reused a
  stale snapshot) with NSE MCP `cm_get_index_quote` fallback, background refresh
  (NSE cold handshake ~17-20s; keep-alive ~0.4-0.5s measured; refresh wait 0.8s),
  **1s cache**, 10s failure backoff, 10-min stale window, timestamp-date holiday guard
  (5-min negative cache), and 30D `index_momentum` fallback outside hours/on outage.
  Response adds `mode`, `market_open`, `source`, `as_of`, `fetched_at_ist`, `stale`,
  `fallback`, `refresh_seconds` (**1**), `warnings`; per-item live fields are additive.
  Frontend polls **1s** while open (also in background), 5 min otherwise; only the
  header shows `NSE LIVE`/`STALE`/`30D` (per-symbol tags removed), tooltips carry quote
  details; shared IST helpers live in `frontend/src/utils/marketHours.ts`. Values
  verified moving across ~1s polls (NIFTY 50 25,201.95 -> 25,203.85 -> 25,202.25 ->
  25,202.00). NSE Live remains source; broker index quote mapping is not wired because
  existing broker `LIVE_LTP`/`LIVE_QUOTE` contracts are documented-unvalidated with no
  uniform 13-index symbol map.
- **Verification at last update (2026-12-29):** `npx tsc -b` clean, `vite build`
  passed; `tests/test_live_indices_marquee.py` 9 passed; combined RSI Cross/freshness
  run 41 passed with the known pre-existing date-fixture failure; frontend
  IndicesTicker 4 + RsiCrossWorkspace 4 passed. Earlier 2026-12-28 suites:
  Settings/Portfolio/Broker 25, Admin 2, Research/Empirical 5, Auth/Route 21,
  broker suites incl. `test_dhan_multi_account.py` (4 passed).
- **Data Control last-run history (2026-12-29):** `GET /api/data/runs` returns
  persisted per-engine `last_run` / `last_success` / `history` from
  `data/cache/data_ops_run_history.json` (atomic writes; recorded before SSE terminal
  for done/failed/stopped, failure preserves previous success) with artifact-mtime
  fallback (`source: "artifact"`, shown with `file artifact` sub-label). Backfill rows
  show `Last successful run · <date>`, duration, records/coverage, and a `Latest attempt
  failed` warning; never-run rows show `Never run · no data record`. `/data/status`
  metadata scan optimized (raw row count + local CSV date scan bypassing PG bridge;
  added `extended_financials` entry; `fetchDataStatus` timeout 60s).
- **Backend restart + live activation (2026-12-29):** old backend and old-code results
  backfill were stopped cleanly via `/api/data/kill`; backend restarted 12:34 IST, then
  13:05 IST for cache-busting/fast TTL, then 13:25 IST for the 1s refresh clamp fix
  (PID 33688 at that milestone; current backend PID 12316, 20:00 IST). `/api/market/indices` serves live (`mode=live`,
  source `nse_all_indices`, `refresh_seconds: 1`, request latency 0.04-0.53s warm);
  `/api/data/runs` returns all 8 engines with past artifact dates (28 Dec 2026) plus
  recorded stopped runs; `/api/data/status` returns 13 acquisition + 19 intelligence
  modules in 0.4s cached. `results_acquisition_full` is running under checkpoint/resume
  code (resumes saved window checkpoints; prior runs recorded as stopped with
  last_success preserved).
- **Verification (2026-12-29):** `tests/test_data_ops_run_history.py` 3 + `test_data_ops_progress.py`
  7 passed; `DataControlPage.test.tsx` 7 passed; `npx tsc -b` clean; `vite build`
  passed.

### Trade Decision Layer (2026-12-29)

- **Today's Futures Playbook (Phase 1, paper-only):** `GET /api/futures-playbook`
  + `/trade-desk` (`Trade Desk` nav) renders bounded LONG and SHORT stock-futures
  plans from EOD technicals, key levels, F&O OI, sector rotation, participant
  regime and latest F&O bhavcopy lot sizes (224 contract IDs matched). Each plan
  includes setup, trigger/entry zone, structural/ATR stop, T1 1.5R / T2 2.5R,
  risk-budget sizing (`lots`/`qty`/1-lot risk/max loss), rationale, invalidation,
  paper-only flag and explicit `NO TRADE`. Scores are **UNCALIBRATED screening
  heuristics** (not win probabilities); stale F&O snapshot warning (2026-12-24 vs
  technical 2026-12-28) down-weights OI 50%; margin not estimated. Live output:
  224 scanned / 218 eligible, 91 long + 159 short scored; top longs ACUTAAS,
  INDUSINDBK, ATHERENERG; top shorts VEDL, GODREJCP, HAVELLS; default ₹10L/0.5%
  risk budget leaves only VEDL tradable at 1 lot, other plans transparently show
  "1 lot risk exceeds budget".
- **Trade Desk live price (2026-12-29, NSE MCP + status dot):** every playbook
  plan card shows a **Live price** metric first sourced from NSE MCP `cm-market`
  (`engines/rsi_cross/nse_mcp.py` + `backend/services/nse_stock_quotes.py`);
  the verbose source/trigger/% text was removed. Only a glowing green dot marks
  a live current-session NSE MCP quote, and a red dot marks market closed
  (outside 09:15–15:30 IST or weekday holiday). `/api/futures-playbook/quotes`
  returns `market_open`, per-symbol `live`/`quote_date`/`quote_time`/`stale`;
  background cold refresh keeps the endpoint fast; EOD fallback remains data-only
  `eod_close`. Footer label is `EOD close`; quotes poll every 10s. Verified
  15:35 IST: ACUTAAS ₹4486.00, RELIANCE ₹1217.00, VEDL ₹222.80 (`nse_mcp`,
  `market_open=false` after 15:30); backend PID 12472 at that verification
  (superseded by current PID 12316, see below).
- **Paper Book (2026-12-29):** `backend/services/playbook_paper_book.py` persists
  paper trades in `data/execution/playbook_paper_trades.json` with lifecycle
  `ARMED -> OPEN -> T1_HIT -> T2_HIT / STOPPED / SQUARE_OFF / MANUAL_CLOSED /
  CANCELLED / EXPIRED`. Routes: `GET /api/futures-playbook/paper`,
  `POST .../paper/trades`, `POST .../paper/mark`, `POST .../paper/trades/{id}/close`,
  `POST .../paper/trades/{id}/cancel`. Trade Desk shows Paper Trade on tradable
  plans (disabled otherwise with reason) and a Paper Book panel with summary tiles,
  open/armed table (MTM P&L/R, last price/source, Close/Cancel), closed table and
  Refresh prices. NSE MCP live quotes with labelled EOD-close fallback. Paper book is
  separate from live broker positions in Portfolio. Live smoke: VEDL SHORT armed at
  ₹221.54, qty 1150, risk ₹4,634.50 → marked ₹220.00 +₹1,771 / +0.382R → manual
  close; test record removed.
- **Replay & Validation Pack (2026-12-29):** paper costs (`paper_costs.py`:
  slippage/brokerage/STT/exchange/SEBI/stamp/GST; net `realized_pnl`/`realized_r`,
  `costs_inr`, `total_costs_inr`), risk guards (`max 5 trades/day`, `max 5 open`,
  `max ₹25,000 open risk`, `max -₹10,000 daily loss kill switch`, `13:00 IST entry
  cutoff`), EOD journal (`playbook_paper_journal.json`,
  `GET/POST /api/futures-playbook/paper/journal[/snapshot]`, Save EOD journal
  button), intraday bar store (`engines/backtest/intraday_store.py`:
  `data/intraday/futures/<SYMBOL>/<interval>.parquet`, upsert/coverage/derived
  rel_volume), broker-MCP ingest (`backend/services/intraday_ingest.py`,
  `POST /replay/ingest`, currently `equity_proxy`), and replay harness
  (`backend/services/playbook_replay.py`, `GET/POST /replay`,
  `playbook_replay_last.json`, REPLAY / BACKTEST LAB panel). Replay maps trades
  to Paper Book statuses without touching live paper book. Broker connected on
  2026-12-29: HDFC Sky MCP (`hdfc-sky`) serves 5m intraday; ingested VEDL +
  current 6 playbook symbols then 25 top-turnover stock-futures symbols = **31
  symbols, 11,625 bars, 5 sessions (22-29 Dec, source `broker_mcp:hdfc-sky:equity_proxy`)**.
  First 31-symbol/5-session replay (default vwap_exit, qty 100, slippage 3 bps,
  fee 5 bps): 35 trades, 12W/23L, 34.29% win, +0.373R total, +0.011R expectancy,
  PF 1.03, max drawdown 6.755R, net ₹9,877.75 (weak).
- **Full 218-symbol, 63-session 5m replay (2026-09-28..2026-12-29, equity_proxy):**
  backfill completed 218/218 (993,011 bars, 26 MB; M&M/GVT&D recovered via encoded
  `&`; ICICILIFE 46 sessions from recent listing). Default ORB+VWAP config:
  **3,023 trades, 997 wins / 2,026 losses, 32.98% win rate, -191.398R total,
  -0.063R expectancy, PF 0.85, max drawdown 197.012R, net -₹1,080,093.99** (actual F&O contract lot size per trade; old fixed qty 100 proxy -₹783,197.90 invalid)
  (410 T2_HIT, 253 STOPPED, 556 SQUARE_OFF, 1,804 VWAP/MANUAL_CLOSED; 1,609 long
  /1,414 short). **Result is negative/invalidated for live use**; needs strategy
  redesign/calibration on actual futures bars + OI before any paper/live rollout.
  Tests on 2026-12-29: `test_playbook_confirmation.py` 5 + paper/playbook/replay
  suite passed (21 passed); backend PID 12316 after 20:00 IST restart (results
  backfill resumed; paper guards `require_intraday_confirmation=true` live).
  Tests: backend 25 passed (paper 10 + playbook 4 + replay 5 + backtester 6),
  frontend 9 passed.
- **Intraday futures backtest foundation (Phase 2):**
  `engines/backtest/intraday_futures_backtest.py` implements event-driven ORB+VWAP
  (15m OR, VWAP filter, relative-volume gate, next-bar entry, stop-first same-bar
  conservatism, OR-mid stop, target R, VWAP exit, 15:15 square-off, slippage/fees,
  long/short, expectancy/PF/max drawdown). Tested with deterministic synthetic
  bars (6 tests); real historical 1m/5m futures bars + OI are not in local storage
  yet (next step: connected broker intraday provider or dedicated futures feed;
  no Yahoo/yfinance quote fallback is used).
- **Backend restart:** 29 Dec 20:00 IST, PID 12316 on `:8001`; `/api/futures-playbook`
  paper guards include `require_intraday_confirmation=true` and `/replay` coverage
  optimized with mtime cache; `results_acquisition_full` resumed from checkpoint
  windows; frontend build passed (`vite build`); `/replay` returns 218-symbol
  coverage + last replay (3,023 trades / -191.398R).
- **Disk cleanup (2026-12-29):** old standalone `D:\Projects\rsi-cross` archive
  deleted after native RSI Cross parity; all 19,546 files removed and **2.66 GB
  freed** on `D:` (free 10.78 GB -> 13.43 GB). The empty 0-byte folder shell remains
  locked by a running process handle (no project data); 3 Windows Recent shortcuts
  (~2 KB total) remain on `C:` and are optional cleanup. No runtime/data dependency
  on the old repo exists; `engines/rsi_cross/` and `data/rsi_cross/` are authoritative.

### Pending Jobs / Open Follow-ups (as of 2026-12-29)

- [ ] Ingest real historical 5m/1m **futures contract** bars + OI (current HDFC Sky
      ingest returns cash-equity `equity_proxy` bars only; 31 symbols seeded, 5
      sessions) and extend history beyond 5 sessions; run ORB+VWAP, VWAP-pullback,
      OI build-up and relative-strength pair walk-forward backtests across the full
      F&O universe; first 31-symbol replay is weak/inconclusive (+0.011R expectancy),
      so publish only validated setups.
- [ ] **Strategy redesign/calibration required:** full 218-symbol/63-session replay
      was negative (-0.063R expectancy, PF 0.85, -191.4R); do NOT paper-trade/live-wire
      current ORB+VWAP defaults. Recalibrate on actual futures bars + OI, test
      VWAP-pullback/OI/relative-strength variants, require positive out-of-sample
      walk-forward before resuming 4-8 week paper-trading calibration.
- [x] Backfill complete 218/218 (5m, 93 calendar days, 993,011 bars) with resumable
      script; M&M and GVT&D recovered via `&` URL-encoding fix.
- [x] Intraday confirmation gate (5m ORB breakout + VWAP side + RVOL >= 1.5x)
      wired before `ARMED -> OPEN`; blocked/missing-data trades stay ARMED with
      persisted `confirmation` snapshot (`DATA_UNAVAILABLE`/`INSUFFICIENT_BARS`/
      `BLOCKED`/`CONFIRMED`).
- [ ] Broker-verify the cost model assumptions and margin/futures contract mapping;
      margin is currently not estimated in playbook sizing.
- [ ] Known test caveats: `test_market_freshness_contract.py` date-fixture failure;
      `test_api_contract_baseline.py` snapshot stale (177 vs 211 endpoints).
- [ ] Optional cleanup: remove 3 old `rsi-cross` Recent shortcuts on `C:` and the
      empty locked `D:\Projects\rsi-cross` folder shell once its handle is released.
- [ ] Commit the accumulated uncommitted work (user-managed Git) while preserving
      unrelated dirty files.

- [ ] Live multi-account verification for non-Dhan MCP/API brokers (requires
      owner credentials/Incognito login); Dhan two-account and HDFC Sky single
      account are live-verified.
- [ ] Optional trading client-ID capture where provider APIs expose it; Dhan and
      HDFC MCP read tools do not expose client IDs.
- [ ] Full-universe and older-history backfill beyond current coverage.
- [ ] Financial-sector ROCE/OPM null policy.
- [ ] Explicit no-news state in stock/news surfaces.
- [ ] F2 concall backlog (~4k pending).
- [ ] Audit-harness insights false-positive / P/E basis note.
- [ ] Sector page: 21/27 NEUTRAL under +/-15 deadband (2026-12-28 refresh: 4 early
      rotation, 1 price led, 1 distribution); FII flow is market-level turnover-weighted
      proxy; composite renormalises missing FPI (15/27 matched).
- [ ] Migrate remaining file-backed `data/NSE/bhavcopy/**` and
      `data/NSE/adjusted_equity/**` stores into the governed PostgreSQL layer.
- [ ] ICICI Breeze stock-code -> NSE symbol mapping via security master.
- [ ] Groww local OAuth callback relay assumes backend and browser on same host.
- [x] Portfolio risk endpoints verified live 2026-12-28 (`/api/risk/portfolio`,
      `/api/risk/factors`, `/api/risk/stress`, `/api/risk/simulate` all 200).
- [ ] SBIcap Securities remains CSV-import only until official API/MCP exists.


## QUANTITATIVE-PHASE2-MULTI-FACTOR-RISK-STRESS-ENGINE-001 - 2026-08-27

The stateless Phase 2 multi-factor risk and stress calculation library is
implemented at `engines/risk/multi_factor_risk_engine.py`. It consumes local
pandas return/price DataFrames and named factor shock mappings, estimates
multivariate OLS factor exposures, sample factor covariance, diagonal specific
risk, total covariance, portfolio variance, MCAR, historical factor-shock
The initial five focused tests passed. The 2026-09-03 remediation expanded
validation to 16 tests, and the subsequent migration-gate/API-gate work expanded
focused validation to 23 tests with Python 3.11 compilation checks green. A
compatibility adapter, safe risk-mode resolver, reconciliation helpers, and
fail-closed API gate now exist. Existing batch risk engines were not replaced;
their active factor/stress row-processing paths were refactored without changing
their runtime output contracts. No market-data refresh, frontend, broker execution, portfolio
state, prediction, ML, RAG, or runtime provider contract changed. Evidence is
in `docs/current-state/quantitative-phase2-multi-factor-risk-stress-engine-001/`.

The 2026-09-03 remediation pass added covariance validity guards, standardized
active-weight MCAR derivation, explicit intercept handling, multi-day Monte
Carlo with Expected Shortfall, correlated specific-risk simulation, and removed
row iteration from the active legacy factor/stress engines. The new seam remains
library-validated but is not yet runtime-authoritative; API/scheduler migration
is blocked on cross-engine reconciliation and controlled route migration.

## QUANTITATIVE-PHASE3-PHASE4-VECTORIZED-MODULES-001 - 2026-08-26

The Phase 3/4 quantitative library increment is implemented as pure,
vectorized Python modules over local pandas DataFrames and broker mapping
inputs. Enhanced EMA RRG, NumPy-broadcasted Max Pain, Piotroski F-Score, and
Altman Emerging Market Z-Score modules are available under
`engines/analytics/` and `engines/fundamentals/`. The implementation avoids
DataFrame row iteration, uses forward-fill only for time-series continuity,
preserves invalid fundamental records as `Unknown`, aggregates duplicate option
strikes, and retains negative equity as a valid distress signal. Focused
validation is green: 4 tests passed and all changed Python files compile under
Python 3.11. This is a calculation-library increment only; no data refresh,
API route, frontend, broker execution, portfolio, prediction, ML, RAG, or
runtime provider contract changed. Evidence is in
`docs/current-state/quantitative-phase3-phase4-vectorized-modules-001/`.

## VEDA-MARKET-INTRADAY-DATA-FOUNDATION-001 — 2026-08-22

The governed Intraday data foundation is implemented with conditions. FII-DII
now owns an exact-identity, session-aware, timestamp-separated normalized
candle seam, deterministic aggregation, quality checks, ignored partitioned
Parquet persistence and bounded read routes. Official DhanHQ is the selected
primary candidate, and the current runtime has a verified access token/profile
but no active Data API entitlement, so the final decision is
`VEDA_MARKET_INTRADAY_DATA_FOUNDATION_OPERATIONAL_WITH_CONDITIONS`. Dhan
authentication/profile now validate, but the account Data API plan is inactive
and representative market data remains blocked. Existing yfinance charts and
`/ws/live` intelligence heartbeat remain compatibility-only. No Intraday
strategy, recommendation, order, ML, prediction, RAG, EMP, Jyotish or BEBOS
behavior changed. Evidence is in
`docs/current-state/veda-market-intraday-data-foundation-001/`.

## VEDA-MARKET-POSITIONAL-AND-SWING-INTELLIGENCE-001 — 2026-08-21

The governed EOD `trade-setup-intelligence-1.0` composition is operational
with conditions for explicit SWING and POSITIONAL horizons. It reuses existing
technical, momentum, F&O, market, sector, Theme, institutional, fundamental
and corporate evidence; FII-DII remains the data/calculation owner and VEDA
adds a read-only `market.trade-setup.intelligence` capability. Bounded screens
cheap-prefilter and cap deep analysis. Legacy conviction/ML/recommender data,
intraday, targets, order paths, ML, prediction, EMP, RAG, Jyotish and BEBOS
remain outside scope. Evidence is in
`docs/current-state/veda-market-positional-and-swing-intelligence-001/`.

The release decision is
`VEDA_MARKET_POSITIONAL_AND_SWING_INTELLIGENCE_OPERATIONAL_WITH_CONDITIONS`;
the next authorized activity is
`VEDA-MARKET-INTRADAY-DATA-FOUNDATION-001`, not started here.

## VEDA-MARKET-FNO-INTELLIGENCE-HARDENING-001 — 2026-08-21

The existing F&O stage is being hardened in place. Current NSE bhavcopy
schemas are mapped into the read-only `fno-intelligence-1.0` contract with
explicit stock/index identity, nearest versus most-active expiry semantics,
roll suppression, same-contract OI windows, separate stock/index PCR and
source-conditioned EOD status. FII routes are `/api/fno/summary`,
`/api/fno/stocks/{symbol}` and `/api/fno/indices/{index}`; VEDA proxies the
summary as `market.fno.intelligence`. Focused validation is green; full suite,
performance, final governance and Git acceptance remain pending. No VEDA-side
calculation, participant options attribution, recommendation, execution,
intraday, ML, PRED, EMP, RAG, Jyotish or BEBOS behavior changed.

## VEDA market Corporate Intelligence freshness and lifecycle RX1 (2026-08-21)

`VEDA-MARKET-CORPORATE-INTELLIGENCE-FRESHNESS-AND-LIFECYCLE-RX1-001` is
operational with conditions. The existing Corporate scheduler stage 7B is
preserved, while NSE event-calendar acquisition now uses the shared
identity-encoding client and official endpoint. Source failures retain the
last valid dataset, write explicit refresh diagnostics and return a truthful
failure status. New event-calendar rows carry `retrieved_at`; legacy rows
remain null. Dataset build timestamps, lifecycle state/lineage fields,
result-event versus fundamental freshness and malformed quarterly-date
limitations are explicit. The provider contract remains
`corporate-intelligence-1.0`; no RAG, prediction, ML, EMP, Jyotish, BEBOS or
source-ownership change occurred. Evidence is in
`docs/current-state/veda-market-corporate-intelligence-freshness-and-lifecycle-rx1-001/`.

## VEDA market corporate intelligence hardening (2026-08-21)

`VEDA-MARKET-CORPORATE-INTELLIGENCE-HARDENING-001` is operational with
conditions. The provider-owned Corporate surface now exposes the bounded
`corporate-intelligence-1.0` contract with source authority, canonical identity
gating, deterministic event IDs, explicit event taxonomy, announcement/
effective/record/completion/freshness separation, scheduled-versus-completed
semantics, non-predictive materiality and fundamental/institutional ownership
boundaries. Global normalization is bounded before event construction. The
formal `/api/corporate/summary` compatibility surface remains in place and
the VEDA adapter validates the new contract. No RAG, prediction, ML, EMP,
Jyotish, BEBOS, identity architecture or raw provider data changed. Evidence
is in `docs/current-state/veda-market-corporate-intelligence-hardening-001/`.

## VEDA market cross-layer performance RX1 (2026-08-21)

`VEDA-MARKET-CROSS-LAYER-PERFORMANCE-RX1-001` is operational with
conditions. The provider-owned cross-layer path was profiled cold and warm,
including its institutional, stock, fundamental, multi-symbol and VEDA HTTP
routes. The primary defect was repeated request-scoped institutional snapshot
and rolling-window work; the contained remediation reuses those snapshots and
bounds rolling computation to the largest requested window. Canonical response
semantics are byte-equivalent to the pre-change implementation. Controlled
FII direct cross-layer warm latency improved from p50 1581.37 ms / p90 1830.65
ms to p50 443.61 ms / p90 546.99 ms. The VEDA formal route measured p50 431.13
ms / p90 615.28 ms under the same local provider setup. No process cache,
invalidation change, RAG change, prediction, ML, EMP, Jyotish, BEBOS,
identity, source-ownership or Corporate Intelligence change occurred.
Evidence: `docs/current-state/veda-market-cross-layer-performance-rx1-001/`.

## VEDA market fundamentals provenance hardening (2026-08-21)

`VEDA-MARKET-FUNDAMENTALS-PROVENANCE-HARDENING-001` is operational with
conditions. The provider-local `fundamental-evidence-1.0` projection adds
field-level source authority, direct/derived semantics, quarterly/TTM/YOY
period rules, period-end/filing/retrieval separation, frequency-aware
freshness, financial-sector applicability and legacy valuation safety to the
existing stock-intelligence and cross-layer surfaces. TTM never annualizes an
incomplete component set; missing and negative values remain explicit; the
legacy `roe_pct` field is not treated as ROE. Existing contracts, identity,
direct institutional gates, RAG, ML, PRED-M4, EMP-001, Jyotish and BEBOS remain
unchanged. Evidence is recorded in
`docs/current-state/veda-market-fundamentals-provenance-hardening-001/`.

## VEDA market fundamentals acquisition remediation (2026-08-21)

`VEDA-MARKET-FUNDAMENTALS-ACQUISITION-RX1-001` is operational with
conditions. The quarterly results path now derives current completed filing
windows, repairs the official NSE transport's Brotli failure with bounded
identity encoding, preserves full filing dates and statement/restatement
variants, avoids global window-label suppression, and skips unchanged CSV
rewrites. The official source currently exposes delayed/re-filed older periods
and no representative 2026-06-30 filing for the audited sample, so freshness
remains source-conditioned. Quarterly results remain a separate existing
manual/backfill operation rather than a new daily scheduler stage. No RAG,
ML, prediction, EMP, Jyotish, BEBOS, Corporate Intelligence, or Market
ownership state changed. Evidence is recorded in
`docs/current-state/veda-market-fundamentals-acquisition-rx1-001/`.

## Current VEDA direct institutional stock evidence (2026-08-21)

`VEDA-MARKET-DIRECT-INSTITUTIONAL-STOCK-EVIDENCE-002` is operational with
conditions. The provider-owned contract is now `stock-institutional-evidence-1.1`:
security identity resolution, source/participant lineage, deterministic record
identifiers, cadence-aware freshness, date semantics, deduplication and
coverage metrics are explicit. Official source access was reassessed. NSE
disclosed bulk/block reports, NSE shareholding filings and SEBI's historical
trade-wise FPI equity archive are useful bounded sources, but none is a
governed complete current daily FII/DII stock-flow tape; the direct daily and
sector gates therefore remain unchanged. No raw provider data, prediction,
ML, PRED-M4, EMP, RAG semantic, Jyotish, identity, subscription or BEBOS
state changed. Evidence is recorded in
`docs/current-state/veda-market-direct-institutional-stock-evidence-002/`.

`VEDA-MARKET-DIRECT-INSTITUTIONAL-STOCK-EVIDENCE-001` is implemented with
conditions. The existing stock-intelligence and cross-layer surfaces now
consume the additive `stock-institutional-evidence-1.1` contract. It separates
NSE-disclosed bulk/block activity, quarterly ownership snapshots and derived
client-name heuristics. The direct daily stock-level FII/DII gate remains
`NO_GOVERNED_DIRECT_DAILY_STOCK_FLOW_SOURCE`; the direct sector-level gate
remains `NO_GOVERNED_DIRECT_SECTOR_FLOW_SOURCE`. Market-level participant data
is not attributed to a stock or sector. No ML, prediction, PRED-M4, EMP, RAG,
Jyotish, identity, subscription or BEBOS state changed. Evidence is recorded
in `docs/current-state/veda-market-direct-institutional-stock-evidence-001/`.

## Current VEDA cross-layer Market intelligence (2026-08-21)

`VEDA-MARKET-CROSS-LAYER-INTELLIGENCE-001` is operational with conditions.
The FII-DII provider composes Market, `institutional-flow-1.1`,
`sector-rotation-1.1` and `stock-intelligence-1.1` through the bounded
`cross-layer-1.0` endpoint. VEDA exposes the formal read-only capability and
routes bounded natural-language Market queries; it does not calculate or own
Market data. Alignment, conflicts, dates, freshness, evidence quality and
institutional scope remain explicit. No prediction, ML, EMP, RAG, Jyotish,
portfolio or identity state changed. Evidence is in
`docs/current-state/veda-market-cross-layer-intelligence-001/`.

## Current VEDA stock intelligence hardening (2026-08-21)

`VEDA-MARKET-STOCK-INTELLIGENCE-HARDENING-001` is implemented and operational
with conditions. The existing `/api/stocks/{symbol}`
surface now adds the deterministic `stock-intelligence-1.1` contract for
identity, 1D/3D/5D/10D/20D price windows, trend/momentum, volume confirmation,
market and sector relative strength, sector cross-layer context, bounded
institutional scope, dated fundamentals/corporate context, evidence quality,
and limitations. The VEDA provider allowlist exposes only the approved
contract and non-predictive supporting fields. No ML, prediction, PRED-M4,
EMP-001, RAG semantic, Approved Core, astrology or BEBOS state changed.
Evidence is recorded in
`docs/current-state/veda-market-stock-intelligence-hardening-001/`.

## Current VEDA sector rotation hardening (2026-08-21)

`VEDA-MARKET-SECTOR-ROTATION-HARDENING-001` is operational with conditions.
The authoritative Phase 6C engine now publishes additive
`sector-rotation-1.1` fields for bounded constituent returns, NIFTY 50
equal-weight relative strength, breadth coverage, leadership/persistence,
rotation, acceleration, date alignment and evidence quality. The existing
weighted participant values remain market-level context only and are not
sector-specific FII/DII attribution. Historical membership snapshots remain
unavailable, so breadth is explicitly `CURRENT_CONSTITUENT_UNIVERSE` and
survivorship-limited. No ML, prediction, EMP, RAG, astrology or BEBOS state
changed. Evidence is recorded in
`docs/current-state/veda-market-sector-rotation-hardening-001/`.

## Current VEDA market participant derivatives hardening (2026-08-21)

`VEDA-MARKET-PARTICIPANT-DERIVATIVES-HARDENING-001` is operational with
conditions. The existing participant engines and provider-local datasets now
publish additive `institutional-flow-1.1` metadata separating aggregate
futures position level from position change, bounded persistence/acceleration/
reversal, like-for-like participant divergence and explicit F&O/cash date
alignment. NSE source options/index-stock futures buckets were audited but are
not persisted into the governed contract; options, long/short ratios and
cash-versus-derivatives normalization remain unsupported. The VEDA adapter and
`market.institutional-flow` capability remain read-only/pass-through. No ML,
prediction, EMP, RAG, astrology or BEBOS state changed. Evidence is recorded in
`docs/current-state/veda-market-participant-derivatives-hardening-001/`.

## Current VEDA Market intelligence improvement (2026-08-21)

`VEDA-MARKET-INTELLIGENCE-IMPROVEMENT-001` is in implementation. The
provider-local Market runtime now exposes structured freshness/provenance
metadata and preserves missing numeric values as missing on formal Market,
participant, sector, stock and corporate responses. VEDA consumes the added
`data_status` contract while retaining the legacy date-valued `freshness`
field. No source/data extraction, RAG, prediction, ML, EMP, identity,
scheduler or BEBOS state changed. Evidence is recorded in
`docs/current-state/veda-market-intelligence-improvement-001/`; final status
is conditional on validation and selective Git synchronization.

## Strategic VEDA documentation transition (2026-08-20)

The current market-intelligence runtime and its provider-local records remain
authoritative in this repository. The universal VEDA product and ecosystem
documentation authority is now `D:\Projects\VEDA`. No source, data, RAG, ML,
prediction or runtime migration is implied; the historical ledger below is
preserved as evidence. Universal architecture is authorized but not started.

- `VEDA-RUNTIME-CAPABILITY-EXPOSURE-AUDIT-001` completed with
  `PASS_WITH_CONDITION` and decision
  `VEDA_RUNTIME_EXPOSURE_MULTIPLE_WIRING_GAPS`. The audit confirms 23
  registered/implemented tools, 145 API paths / 158 operations, and a
  deterministic 50-case behavior matrix with 42 correct routes and 8
  actionable routing gaps. Five configuration entries are present but are
  not functionally bound to runtime enforcement, while MCP remains provider-
  unavailable. No production logic, RAG, source authority, maturity,
  prediction, ML, EMP-001 or human-validation state changed. The next
  routing/configuration remediation is recommended but not started. Evidence:
  `docs/current-state/veda-runtime-capability-exposure-audit-001/`.

- `VEDA-RUNTIME-CAPABILITY-CONFIGURATION-AND-ROUTING-REMEDIATION-001`
  completed with `VEDA_RUNTIME_CAPABILITY_WIRING_REMEDIATION_OPERATIONAL_WITH_CONDITION`.
  The auxiliary ATTACHMENTS, REVIEWED_MEMORY, MIT_REPO_INTAKE, MCP and VOICE
  paths now enforce effective policy; explicit research retains subject
  context; Muhurta/Panchanga and AstroFinance routing is corrected; and
  provider-visible/execution-time tool scope is bounded. The 50-case matrix is
  50/50 with zero gaps and zero overbroad cases. Full Python is 1,298/1,298;
  frontend is 29/29 and build passes. MCP remains correctly unavailable because
  no provider/server is configured. No P032, source, RAG, maturity, prediction,
  ML, Approved Core, EMP-001 or human-validation state changed. Evidence:
  `docs/current-state/veda-runtime-capability-configuration-and-routing-remediation-001/`.

- `VEDA-CONVERSATIONAL-ACCESS-CONFIGURATION-RX1-001` completed with decision
  `VEDA_CONVERSATIONAL_ACCESS_RX1_OPERATIONAL` from the clean predecessor
  baseline `2485ab13e24fd73ec74b0c8032082a84b55a2cec`. Protected
  `CORE_INTERACTION` is now separate from configurable `GENERAL_CHAT`; intent
  ownership is unique and order-independent; Muhurta and Personal Kundli have
  independent routes; ordinary Jyotish is separated from AstroFinance and its
  market tools; and frontend full Vitest discovery excludes ignored dependency
  backups durably. Full Python validation is 1,290/1,290; frontend discovery is
  29/29 and build passes. No RAG, source registry, Approved Core, maturity,
  prediction, ML, EMP-001 or human-validation state changed. Evidence:
  `docs/current-state/veda-conversational-access-configuration-rx1-001/`.

- `VEDA-CONVERSATIONAL-ACCESS-CONFIGURATION-001` completed with
  `PASS_WITH_CONDITION` and is implemented/frozen with conditions from baseline
  `8daae8a0c5bd21a6b2867b341d8551f0526c4940`. It corrects the application
  routing defect that treated unmatched ordinary conversation as market-
  oriented `RESEARCH`, adds the `GENERAL` fallback, neutral prompt/UI
  identity, central capability access configuration and explicit telemetry.
  Protected safety, capability maturity, source governance, RAG, prediction,
  ML, EMP-001 and existing specialist behavior remain separate and unchanged.
  Full Python validation is 1,285/1,285; frontend source validation is 29/29
  with a local ignored-backup discovery condition. Evidence:
  `docs/current-state/veda-conversational-access-configuration-001/`.

- `VEDA-ADB-ACCESS-GATE-REFRESH-2026-001` completed with
  `PASS_WITH_CONDITION` and decision
  `ADB_FORMAL_EXPORT_SUSPENDED_2026_PACKAGE_PRESERVED`. The current official
  Astrodienst policy was rechecked: the 2026 full-export contract and ZIP are
  removed, the C sample remains available, and research-tool access is not an
  established bulk/export route. The preserved formal-access package remains
  policy-refresh-required and `UNSENT`; POSITION_END remains
  `R2_FRAME_BLOCKED_FORMAL_ACCESS_REQUIRED`. No acquisition, submission,
  scraping, provider call, raw ADB, RAG, ML, prediction, production or
  Approved Core change occurred. Evidence:
  `docs/current-state/adb-access-gate-refresh-2026-001/`.

- `VEDA-AUTONOMOUS-WORK-REBASELINE-001` completed with
  `PASS_WITH_CONDITION` and decision
  `VEDA_NO_HIGH_VALUE_AUTONOMOUS_PROGRAMME_READY`. The current repository was
  rebaselined after the full-suite performance restoration. The older
  Ashtakavarga next-work recommendation is historical because its decision and
  canonical RX2 remediation are already complete. No duplicate programme was
  proposed or started. P032, calculation maturity, D20/source stops,
  prediction/PRED-M4, ML, RAG, language, human/provider gates, EMP-001 and
  Approved Core 17 remain unchanged. Evidence:
  `docs/current-state/autonomous-work-rebaseline-001/`.

- `VEDA-ENGINEERING-TEST-SUITE-PERFORMANCE-RX1-001` completed with
  `VEDA_FULL_TEST_SUITE_RESTORED_WITH_CONDITIONS`. The authoritative suite
  now completes at 1,269 passed in 594.91 seconds after bounded existing-logic
  inventory scans removed irrelevant operational bulk-file I/O. A disjoint
  logical-gate catalog and explicit external/integration boundary were added;
  known empirical permutation, ADB/XML and RAG model-init costs remain
  reported rather than weakened or skipped. No P032, calculation, prediction,
  PRED-M4, ML, RAG semantic, EMP-001, Approved Core or product behavior
  changed. Evidence:
  `docs/current-state/test-suite-performance-rx1-001/`.

- `VEDA-MUHURTA-REMAINING-CAPABILITY-REBASELINE-001` completed with
  `PASS_WITH_CONDITION` and decision
  `MUHURTA_REBASELINE_ACTIVITY_EXPANSION_FREEZE_NEW_EVIDENCE_REQUIRED`.
  The canonical T1/T2/T3 inventories reconcile four remaining candidates:
  Travel/Journey, Puja/Japa/Vrata, Property Purchase/Registration and Medical
  Procedure. None has executable mandatory source semantics using the frozen
  factor base, so no new contract, empty engine handoff or production runtime
  was created. Business, Education, Vehicle and Consecration remain
  operational; House Construction, Griha Pravesha and Marriage remain frozen.
  P032, Electional Core, Personal Bala, RAG, prediction, ML and Approved Core
  remain unchanged. Evidence:
  `docs/current-state/muhurta-remaining-capability-rebaseline-001/`.

- `VEDA-MUHURTA-ELECTIONAL-CONTRACT-REMEDIATION-RX1-001` completed with
  `PASS_WITH_CONDITION` and decision
  `MUHURTA_ELECTIONAL_CONTRACTS_MACHINE_PARTIAL`. The frozen Electional Core
  is bound to the House Construction, Griha Pravesha and Marriage timing
  predecessor contracts without inventing executable Lagna or planetary
  semantics. Griha first-occupancy is a disclosed context gap and Marriage
  Godhuli is an optional source-variant path, not a universal blocker. All
  three activities remain inactive; no V2 contract or engine handoff was
  justified. The tracked astrology source registry count is 14; the stale
  test expectation of 13 was corrected after confirming
  `VEDA-SRC-000014` is legitimate. P032, prediction, ML, RAG and Approved
  Core remain unchanged. Evidence:
  `docs/current-state/muhurta-electional-contract-remediation-rx1-001/`.

- `VEDA-MUHURTA-ELECTIONAL-CORE-PRIMITIVES-001` completed with
  `PASS_WITH_CONDITION` and decision
  `MUHURTA_ELECTIONAL_CORE_MACHINE_PARTIAL`. Reusable canonical Lagna and
  planetary calculation facts now have explicit non-production contracts,
  boundary/missing-value policy and deterministic diagnostic transition
  coverage. Godhuli sunset dependency is reused, while interval/source
  semantics remain partial. T2/T3 contracts remain hash-preserved; no new
  activity runtime, P032, Personal Bala, RAG, prediction, ML or Approved Core
  change occurred. Evidence:
  `docs/current-state/muhurta-electional-core-primitives-001/`.

- `VEDA-MUHURTA-ACTIVITY-EXPANSION-T3-001` completed with
  `PASS_WITH_CONDITION` and decision
  `MUHURTA_T3_ACTIVITY_EXPANSION_SOURCE_CONTRACTS_MACHINE_PARTIAL`. The
  authoritative T1/T2 inventory was reused, House Construction and Griha
  Pravesha remained frozen `MACHINE_PARTIAL`, and Marriage Ceremony Timing
  received one deterministic non-production source contract with a
  machine-partial mapping. The marriage source lineage records Bṛhat Saṃhitā
  marriage/Godhūli context and Muhūrtacintāmaṇi marriage Lagna/planetary
  context, while validated electional Lagna/planetary factors and Godhūli
  calculation remain unavailable. No T3 engine handoff, runtime activation,
  P032, Personal Bala, RAG, prediction, ML or Approved Core change occurred.
  Evidence: `docs/current-state/muhurta-activity-expansion-t3-001/`.

- `VEDA-MUHURTA-HOUSE-ELECTIONAL-FACTOR-HARDENING-001` completed with
  `PASS_WITH_CONDITION` and decision
  `MUHURTA_HOUSE_ELECTIONAL_FACTORS_MACHINE_PARTIAL`. Existing canonical
  Ascendant and planetary calculation paths were audited and reused
  diagnostically with conditions. Primary electional Lagna/planetary semantics
  remain incomplete for machine binding, while Griha Pravesha construction
  stage and post-puja context are explicit and first-occupancy remains a
  source variant. Both activities remain inactive; no new contract version,
  engine handoff, production runtime, P032, Personal Bala, RAG, prediction,
  ML or Approved Core change occurred. Evidence:
  `docs/current-state/muhurta-house-electional-factor-hardening-001/`.

- `VEDA-MUHURTA-ACTIVITY-EXPANSION-T2-001` completed with `PASS_WITH_CONDITION`
  and decision `MUHURTA_T2_ACTIVITY_EXPANSION_SOURCE_CONTRACTS_MACHINE_PARTIAL`.
  The authoritative T1 inventory was reconciled with operational activities
  excluded. House Construction Commencement and House Entry/Griha Pravesha
  have deterministic, source-linked non-production contracts and
  machine-partial mappings. Missing validated electional Lagna/planetary
  context (plus explicit occupancy context for House Entry) prevents engine
  handoff. No production runtime, P032, Personal Bala, RAG, prediction, ML or
  Approved Core change occurred. Evidence:
  `docs/current-state/muhurta-activity-expansion-t2-001/`.

- `VEDA-MUHURTA-ENGINE-ACTIVITY-EXPANSION-T1-001` completed with
  `MUHURTA_T1_ENGINE_OPERATIONAL_VEHICLE_CONSECRATION_WITH_CONDITIONS`.
  Existing RX1 and transition-aware window-search machinery now default-enables
  the narrow Vehicle/Conveyance and Consecration/Installation T1 contracts.
  Hash guards, P032 Nakshatra factor binding, source trace, scope-safe
  abstention, Consecration subtype enforcement, caution and consultation pass
  focused and inherited regression validation. Business/Education behavior,
  P032 math, Personal Bala freeze, RAG, prediction, ML and Approved Core (`17`)
  remain unchanged. Evidence:
  `docs/current-state/muhurta-engine-activity-expansion-t1-001/`.

- `VEDA-MUHURTA-ACTIVITY-EXPANSION-T1-001` completed with
  `MUHURTA_ACTIVITY_EXPANSION_TWO_CONTRACTS_READY`: narrow non-production
  machine contracts were created for vehicle/conveyance commencement and
  consecration/installation commencement using existing P032 Nakshatra facts
  and source-witness lineage. Both have explicit abstention, caution,
  consultation and nonblocking-gap metadata. Existing Muhurta runtime,
  Personal Bala, P032, RAG, Approved Core (`17`), prediction, ML and other
  calculation state remain unchanged. The separate engine-expansion activity
  is authorized but not started. Evidence:
  `docs/current-state/muhurta-activity-expansion-t1-001/`.

- `VEDA-MUHURTA-PERSONAL-BALA-SOURCE-HARDENING-001` completed with `PERSONAL_MUHURTA_SOURCE_PARTIAL`: Tara Bala and Chandra Bala candidate calculations are independently evaluated in non-production 729-case and 144-case matrices, with explicit source-witness gaps, variants, birth-data uncertainty and qualitative composition contracts. Personalized recommendations remain unimplemented; general Muhurta/window search, P032, Business/Education contracts, RAG, Approved Core (`17`), prediction, ML, Shadbala, Ashtakavarga and D20 remain unchanged. Evidence: `docs/current-state/muhurta-personal-bala-source-hardening-001/`.

- `VEDA-MUHURTA-WINDOW-SEARCH-001` completed with `MUHURTA_WINDOW_SEARCH_OPERATIONAL_WITH_LIMITATIONS`: bounded Business-opening and Education-commencement date-range search is available at `POST /api/muhurta/search`. It reuses RX1, canonical Kundli/Swiss Ephemeris positions, P032 facts and the existing candidate splitter; calculated Tithi/Karana/Nakshatra transitions, deterministic representatives, semantic merges, categorical equivalents, alternatives, source gaps and abstention are explicit. No new rules, numeric score, personal Bala, RAG, prediction, ML, Shadbala, Ashtakavarga, D20 or Approved Core change occurred. Evidence: `docs/current-state/muhurta-window-search-001/`.

- `VEDA-MUHURTA-RECOMMENDATION-ENGINE-001-RX1` completed with `PASS_WITH_CONDITION`: the existing RX2 Business and Education V4 contracts are hash-verified and consumed by a single-candidate categorical general recommendation boundary at `POST /api/muhurta/recommend`. P032 calculation and its factor adapter are reused. Default access is enabled for the validated capability; source gaps, calculation-dependency abstention, scope abstention, caution, consultation, personal Bala gating and source trace are explicit. No scoring, ranking, prediction, ML, RAG, Approved Core or provider-call change occurred. Religious and other unactivated activities remain abstaining. Evidence: `docs/current-state/muhurta-recommendation-engine-rx1-001/`.

- `VEDA-MUHURTA-DEDICATED-CLASSICAL-SOURCE-RX2-001` completed with `PASS_WITH_CONDITION` and decision `MUHURTA_BLOCKERS_RECLASSIFIED_ENGINE_READY`. The blocker-necessity audit found that the V3 Business and Education Tithi/Karana residuals were contextual/source-partial, not hard exclusions or hard requirements. A dedicated Muhurtacintamani witness supports a conditional Education Vidyarambha/Akshararambha Tithi predicate `{2,3,5,6,10,11,12}`; no Education-specific Karana set was found. Dedicated market/shop evidence is not generalized to Business-opening inauguration, which remains an explicit abstaining scope gap. Deterministic Business/Education V4 contracts and `ENGINE_HANDOFF_RX1` are recorded for a future inactive recommendation activity. P032 calculation, recommendation runtime, RAG, Approved Core (`17`), prediction, ML, PRED-M4 and provider calls remain unchanged. Evidence: `docs/current-state/muhurta-dedicated-classical-source-rx2-001/`.

- `VEDA-MUHURTA-TITHI-KARANA-SOURCE-HARDENING-RX1-001` completed with `PASS_WITH_CONDITION` and decision `MUHURTA_BLOCKING_SEMANTICS_PARTIAL`. The inspected classical Bṛhat Saṃhitā witness verifies Tithi classes, but not activity-specific Business-opening or Education-commencement Tithi predicates; it verifies narrow Business Karana action classes, but not an Education-specific learning Karana set. Business Vara/Yoga is explicitly `NON_BLOCKING_UNRESOLVED` because the existing rule abstains and carries no hard requirement. Frozen V1/V2/V3 hashes remain unchanged; no V4 contract or engine handoff was created. P032 calculation, recommendation runtime, RAG, Approved Core, prediction and ML remain unchanged. Evidence: `docs/current-state/muhurta-tithi-karana-source-hardening-rx1-001/`.

- `VEDA-MUHURTA-RULE-EVALUATOR-CONTRACT-REMEDIATION-001` completed with `MUHURTA_MACHINE_CONTRACTS_PARTIAL`. Versioned V2 contracts bind only trusted P032 fact availability and the Education formal-commencement scope guard; six classical action-family rules remain source-partial because their governed records lack explicit machine value sets. V1 history is preserved, no recommendation runtime was activated, and P032 mathematics, RAG, Approved Core, prediction and ML remain unchanged. Capability state is separated from future configuration access state. Evidence is in `docs/current-state/muhurta-rule-evaluator-contract-remediation-001/`.

- `VEDA-MUHURTA-RECOMMENDATION-ENGINE-001` completed its bounded conformance audit with `MUHURTA_ENGINE_CONTRACT_BLOCKED`. The accepted business and education activity contracts are hash-valid but lack machine evaluator bindings; their prose conditions cannot be interpreted by runtime. No frozen contract was modified, no recommendation was activated, and P032, personal Bala, scoring, ranking, RAG, prediction, ML and Approved Core remain unchanged. Evidence is in `docs/current-state/muhurta-recommendation-engine-001/`. A separately authorized contract-remediation activity is required before recommendation implementation.

- VEDA-MUHURTA-ACTIVITY-RULE-CONTRACTS-001 completed with decision MUHURTA_PARTIAL_ACTIVITY_CONTRACTS_READY: business opening and education commencement have narrow ENGINE_READY_WITH_CONDITION general contracts; religious/spiritual ceremony remains SOURCE_HARDENING_REQUIRED because ceremony subscopes and lineage-specific rules are incomplete. All contracts are source-registry-reconciled, categorical, abstaining and non-production. P032, personal Bala, scoring, ranking, recommendation runtime, RAG, Approved Core, prediction and ML remain unchanged. Evidence is in docs/current-state/muhurta-activity-rule-contracts-001/.

- `VEDA-MUHURTA-RECOMMENDATION-GOVERNANCE-001` completed with `PASS_WITH_CONDITION` and decision `MUHURTA_RECOMMENDATION_GOVERNANCE_READY_WITH_CONDITION`: a source-grounded categorical advisory design, activity taxonomy, risk model, precedence/conflict policy, abstention model, caution/consultation standard, and future output contract were frozen without activating recommendations. Business opening, education commencement, and religious/spiritual ceremony are conditional future general-mode candidates; Tara Bala, Chandrabala, personalization, universal scoring, and high-risk medical/legal/financial domains remain gated. P032 calculation, Shadbala, Ashtakavarga, D20, RAG, prediction, ML, and Approved Core remain unchanged. Evidence is in `docs/current-state/muhurta-recommendation-governance-001/`.

- `VEDA-KNOWLEDGE-SHADBALA-STHANA-SOURCE-HARDENING-001` completed with `PASS_WITH_CONDITION` and decision `STHANA_SOURCE_CONTRACT_PARTIALLY_RESOLVED_FREEZE`: the existing BPHS source-witness register was reused to split Sthana Bala into Uchcha, Saptavargaja, Ojhayugma, Kendradi and Drekkana contracts. Kendradi is remediation-ready; exact Uccha inputs, seven-varga dignity/friendship inputs, full Ojhayugma conditions and Sthana-Drekkana classification remain partial. No production Shadbala, aggregate, parallel Bala family, interpretation, prediction, ML, RAG or Approved Core state changed. Evidence is in `docs/current-state/knowledge-shadbala-sthana-source-hardening-001/`.

- `VEDA-CALC-SHADBALA-COMPONENT-REMEDIATION-R1-001` completed with `PASS_WITH_CONDITION` and decision `SHADBALA_R1_NAISARGIKA_DIG_REMEDIATED_WITH_LEGACY_COMPATIBILITY`: source-bound Naisargika and Dig Bala routes implement their predecessor BPHS contracts in canonical Virupas, with independent 7/7 and 700/700 oracle agreement. Explicit P018-R2 legacy routes and the unvalidated aggregate remain unchanged; Sthana, Kala, Cheshta, Drik, interpretation, prediction, ML, RAG, D20 and Approved Core were not promoted or activated. Evidence is in `docs/current-state/calc-shadbala-component-remediation-r1-001/`.

- `VEDA-KNOWLEDGE-SHADBALA-SOURCE-HARDENING-001` completed with `PASS_WITH_CONDITION` and decision `SHADBALA_IMPLEMENTATION_SOURCE_MISMATCH_REMEDIATION_REQUIRED`: bounded BPHS/Saravali source witnesses reconcile six Bala families, Virupa/Rupa units, component formulas and dependency requirements. Current Naisargika ordering, Dig Bala mapping/formula, Sthana completeness, Kala components, Cheshta motion classes, Drik geometry and aggregate units remain source-mismatched or incomplete. Production Shadbala, P018 interpretation, prediction, ML, RAG, Ashtakavarga, D20 and Approved Core remain unchanged. Evidence is in `docs/current-state/knowledge-shadbala-source-hardening-001/`.

- `VEDA-KNOWLEDGE-SOURCE-WITNESS-STANDARD-001` completed with `SOURCE_WITNESS_STANDARD_OPERATIONAL_WITH_CONDITION`: the existing P002 source registry is extended by a linked work/witness/edition/passage/layer/assertion/variant/authority/rights/validation standard, deterministic IDs, a lightweight validator, legacy-compatible adapters and Ashtakavarga/D20 pilots. Historical records remain unmigrated, Approved Core remains `17`, RAG remains at `1,205`, and no calculation, prediction, ML or external-evidence state changed. Evidence is in `docs/current-state/knowledge-source-witness-standard-001/`.

- `VEDA-KNOWLEDGE-D20-SOURCE-HARDENING-001` completed with `D20_SOURCE_CONTRACT_PARTIALLY_RESOLVED_FREEZE`: BPHS Ch.6.17-20 source-witness decomposition resolves 20 divisions, 1°30′ geometry, movable/fixed/dual category starts and deity-list scope; destination sequence, count direction and deity-to-destination mapping remain `NOT_STATED`. A deterministic non-production partial contract candidate was created; D20 runtime, interpretation, RAG, prediction, ML, Ashtakavarga and Approved Core remain unchanged. Evidence is in `docs/current-state/knowledge-d20-source-hardening-001/`.

- `VEDA-CALCULATION-LANE-REBASELINE-001` remains a completed `PASS_WITH_CONDITION` record: the 32-family calculation capability inventory and maturity/source-readiness scorecards are frozen as governance evidence. Its former source-witness recommendation was subsequently executed as `VEDA-KNOWLEDGE-SOURCE-WITNESS-STANDARD-001` with conditions. RX2 Ashtakavarga, D20/source-limited states, Muhurta inactive gates, PRED-M4/ML locks and all human/provider gates remain preserved. Evidence is in `docs/current-state/calculation-lane-rebaseline-001/`.

- `VEDA-CALC-ASHTAKAVARGA-REMEDIATION-RX2-001` completed with `ASHTAKAVARGA_V2_RAW_RUNTIME_REMEDIATED_WITH_LEGACY_COMPATIBILITY`: the production default implements the frozen `ASHTAKAVARGA_RAW_BPHS_PRIMARY_V2` contract (`P018-BAV-BPHS-V2` / `P018-SAV-BPHS-V2`), with 768/768 source-cell conformance and 99/99 independent synthetic-chart comparisons for planetary BAV, planetary SAV, Lagna BAV and combined output. Explicit legacy `P018-R2-BAV-001` / `P018-R2-SAV-001` replay remains available. Reductions are deferred, external numerical oracle coverage is unavailable, interpretation remains research-only, and no prediction/ML/Approved Core state changed. Evidence is in `docs/current-state/calc-ashtakavarga-remediation-rx2-001/`.

- `VEDA-CALC-ASHTAKAVARGA-CONTRACT-RX2-001` remains the frozen source contract: contract hash `084E19B2D61880066A503E1CED38810CA9D51962354A9520DD2E5E5946279A62`, source matrix hash `0B7A869F3A3682A3BFFADA28E82AC23DC96EFE7E6FF3763997317C5050EE159D`, and source-table semantics of 336 planetary / 49 Lagna / 385 combined. Evidence is in `docs/current-state/calc-ashtakavarga-contract-rx2-001/`.

- `VEDA-CALC-ASHTAKAVARGA-INVARIANT-RX-001` completed with `PASS_WITH_CONDITION` and decision `ASHTAKAVARGA_CURRENT_CANONICAL_IS_INVALID_HYBRID`: the hash-verified BPHS matrix and independent source reconstruction compute 336 planetary, 49 Lagna and 385 combined; the modern 337/386 witness is not direct BPHS/KNR numerical proof. V1 remains preserved as superseded, and its source-consistent successor is now canonical under `VEDA-CALC-ASHTAKAVARGA-CONTRACT-RX2-001`. No production BAV/SAV, reductions, P018, prediction, ML, RAG, D20 or Approved Core state changed. Evidence is in `docs/current-state/calc-ashtakavarga-invariant-rx-001/`.

- `VEDA-CALC-ASHTAKAVARGA-REMEDIATION-001` remains in a governed blocked historical state: its preserved V1 contract requires 337 ordinary planetary SAV and 386 combined display, while its verified 768-cell source matrix computes 336 and 385. The invariant reconciliation resolved this as an invalid hybrid; its replacement RX2 remediation is now implemented/frozen against canonical V2. Evidence is in `docs/current-state/calc-ashtakavarga-remediation-001/` and `docs/current-state/calc-ashtakavarga-remediation-rx2-001/`.

---

# PROJECT MISSION

Build India's most advanced institutional-grade market intelligence platform capable of
identifying capital flow (Participant -> Sector -> Theme -> Stock) before broad market recognition.

Core cascade:
  FII/DII/PRO/CLIENT -> Sector Attribution -> Corporate Signals -> Stock Scoring -> Alert/Chatbot/Execution

This project is NOT a screener. It IS a decision intelligence platform.

---

# CURRENT PLATFORM STATE (2026-08-19)

- VEDA-EVIDENCE-INDIA-ACCESS-RX-001 completed with `PASS_WITH_CONDITION`: official Indian birth-data source routes were reconciled without acquisition. BVB/K.N. Rao institution and research activity are verified; 50,000+ remains a reported collection claim and 150,000 is not verified. ICAS has no verified centralized dataset, Shodhganga is discovery-only, Delhi Form No. 1 does not establish a standard TOB field, and a hospital/medical-college route is the leading design-only path subject to institutional, ethics, privacy and legal approval. Unsent BVB/ICAS/hospital/Delhi metadata packs were prepared; no personal data, provider contact, RTI submission, astrology, scoring, ML, RAG, PRED-M4 or production change occurred. Evidence is in `docs/current-state/evidence-india-access-rx-001/`.
- VEDA-CALC-ASHTAKAVARGA-CROSSSOURCE-RX-001 remains a preserved `PASS_WITH_CONDITION` source-variant record. The invariant re-audit independently finds 49 exact matches and 7 positional/count variants across the 56 common Phaladeepika/BPHS planetary pairs; the explicit Varahamihira alternative and incomplete Bṛhat Jātaka, Saravali and Jataka Parijata normalization remain preserved. No production BAV/SAV, P018, D20, prediction, ML, RAG or Approved Core change occurred. Evidence is in `docs/current-state/calc-ashtakavarga-crosssource-rx-001/` and `docs/current-state/calc-ashtakavarga-invariant-rx-001/`.
- VEDA-CALC-ASHTAKAVARGA-NORMALIZATION-RX2-001 remains a preserved historical `PASS_WITH_CONDITION` record; its V1 337/386 specification is superseded as active canonical guidance by `VEDA-CALC-ASHTAKAVARGA-INVARIANT-RX-001`. The modern witness, lineage metadata, unresolved direct KNR numerical provenance and reductions gate remain explicit. Production Ashtakavarga mathematics, P018, D20, P032, prediction, ML, RAG and Approved Core are unchanged. Evidence is in `docs/current-state/calc-ashtakavarga-normalization-rx2-001/` and `docs/current-state/calc-ashtakavarga-invariant-rx-001/`.

## VEDA CURRENT JYOTISHA STATE (2026-08-15)

- P027 Advanced Synthesis & Multi-Chart Reasoning is implemented/frozen; it reuses the existing Jyotisha runtime and preserves chart/evidence authority.
- P028 Compatibility & Relationship Synthesis is implemented/frozen; it reuses P024/P027 contracts, preserves chart identity, and does not fabricate traditional match scores.
- P028-R1 Traditional Compatibility Methods is implemented/frozen as a research-candidate, versioned Ashtakoota foundation; VEDA-KNOW-COMPAT-001 completed source validation with partial framework validation only. Executable Kuta tables remain research candidates, Manglik cancellation remains deferred, and no Approved Core compatibility promotion occurred.
- P029 Property, Residence & Real-Estate Synthesis is implemented/frozen as a governed domain layer over existing D1/property facts, P022 wealth context, P027 synthesis, Dasha and Transit. D4 interpretation remains explicitly gated; P030 is implemented/frozen.
- VEDA-KNOW-PROP-001 completed the property/D4 source audit with `PASS_WITH_CONDITION`; the source-selected D4 calculation remediation is recorded in P015-RX and D4 interpretation remains not validated. P029-R1 is not required by the current comparison.
- P015-RX remediated D4 calculation to `D4_CHATURTHAMSHA_1_4_7_10_V1` with calculation status validated and interpretation status not validated. P029 remains D1-first and does not use D4 interpretively; P030 is implemented/frozen and P030-R1 is not required.
- P030 Travel, Relocation & Foreign Residence synthesis is implemented/frozen as a separate movement domain over existing Dasha, Transit, P021, P023, P024/P028 and P029 context. Travel, relocation, foreign residence and settlement remain distinct; D4 interpretation remains disabled.
- VEDA-KNOW-TRAVEL-001 remains `PASS_WITH_CONDITION`: Hāyanaratna annual/Tājika journey rules, Brihat Saṃhitā movement/return transit statements, Brihat Jataka house nomenclature, and pravāsa terminology are recorded with method limits. No universal 12th-house settlement or Rahu-settlement rule was promoted; D4 interpretation remains gated; P030-R1 is not required.
- VEDA-P031 Spirituality, Dharma & Inner Development is implemented/frozen as a deterministic domain adapter over existing P014/P015/P016/P019/P027 facts. It preserves dharma/religiosity, interest/practice, detachment/clinical, pilgrimage/renunciation and potential/timing distinctions; D20 interpretation remains gated.
- VEDA-KNOW-SPIRIT-001 remains `PASS_WITH_CONDITION`; VEDA-KNOW-D20-001 validates only the narrow BPHS D20-to-upasana/worship scope as `VALIDATED_KNOWLEDGE`. P015-RX2 routes D20 through the versioned BPHS category-start method with calculation status `PARTIALLY_VALIDATED`, while destination mapping and full interpretation remain separately gated.
- VEDA-CALC-GOLDSET-001 completed with `PASS_WITH_CONDITION`: 25 GOLD_C diagnostic fixtures, 109 adjudicated ADB SILVER records, 7,022 ADB/OGDB stress calculations and deterministic boundary/user-benchmark artifacts were produced. Stress completion was 7,022/7,022. Ascendant external validation, explicit ephemeris pinning, independent oracle coverage and broader D20 interpretation remain conditional; calculation-only scope did not change prediction, production, RAG, Approved Core or PRED-M4.
- VEDA-CALC-ORACLE-001 completed with `PASS_WITH_CONDITION`: the runtime ephemeris backend is explicitly governed as MOSEPH with unauthorized backend assertion, and an independent NASA/JPL Horizons tropical-position oracle passed 504/504 comparisons across 72 fixed timestamps and seven bodies. Lahiri mode initialization reproduces the frozen Ascendant references; the known runtime/reference boundary sign flips remain documented, timezone gaps/folds remain explicit, Goldset counts are unchanged, and no D20 interpretation, prediction, ML, production, RAG, Approved Core or PRED-M4 change occurred. Evidence is in `docs/current-state/calc-oracle-001/`.
- VEDA-CALC-SIDEREAL-ASC-TZ-001 completed with `PASS_WITH_CONDITION`: official IMD/PAC IAE 2026 evidence provides a bounded Lahiri/Nirayana convention check, while full all-body independent sidereal authority remains partial. A 120-case independent tropical Ascendant corpus passes 120/120 within 0.05°, inherited boundary cases require explicit policy, and a 64-case timezone corpus records tzdata version, historical LMT, DST gaps and folds without false precision. The stale OpenAPI snapshot was regenerated canonically to the live 140-path/153-operation contract. The unified RAG snapshots changed only through deterministic regeneration of current governed capability records; no new RAG store, trust-zone promotion, production chart, D20 interpretation, prediction, ML or PRED-M4 activation occurred. Evidence is in `docs/current-state/calc-sidereal-asc-tz-001/`.
 - VEDA-CALC-JYOTISHA-CORE-001 remains a preserved `PASS_WITH_CONDITION` pre-remediation audit: D1/Rashi, the implemented Varga inventory, Vimshottari/Antardasha, deterministic rule-engine traceability, and internal Ashtakavarga invariants were audited with independent fixtures. The independent Varga grid covers 2,220 cases; D1, Dasha, rule and inherited Silver/Stress results pass. Raw Ashtakavarga production is now governed by the completed RX2 remediation; D20 destination mapping remains evidence-qualified. The historical full-suite timeout remains recorded in that activity's evidence. Evidence is in `docs/current-state/calc-jyotisha-core-001/` and `docs/current-state/calc-ashtakavarga-remediation-rx2-001/`.
- VEDA-MUH-FND-001 remains `PASS_WITH_CONDITION`; its birth-time and solar-day findings are preserved. VEDA-P032-MUHURTA-FOUNDATION-001 is implemented/frozen as a foundation-only layer adding deterministic five-limb Panchanga facts, event taxonomy, traceable inactive atomic rules and unscored transition windows. Activation remains `INACTIVE`; personal Bala, scoring, ranking and recommendations remain gated. Prashna remains `MISSING_FOUNDATION` and not started.
- VEDA-MUH-R1 remains implemented/frozen as the solar-day/date-location layer. Its existing approximate sunrise/sunset method is reused; no parallel engine was created.
- VEDA-KNOW-MUH-001 is `PASS_WITH_CONDITION`: Bṛhat Saṃhitā event-rule families are validated at scoped knowledge level, while Tarabala/Chandrabala remain research candidates and Muhurta recommendations remain inactive. No Approved Core promotion occurred.
- VEDA-KNOW-MUH-002 is `PASS_WITH_CONDITION`: BPHS Chapter 89.02 supports only a narrow combined candra-tārā-bala context in a śānti procedure; individual Tarabala and Chandrabala algorithms remain research candidates. No recommendation activation or Approved Core promotion occurred.
- VEDA-EMP-002 is `PASS_WITH_CONDITION`: the shared empirical and prospective contracts are ready for legitimate intake, but verified historical cases, usable cases and resolved prospective outcomes remain `0`; no cases were fabricated and predictive maturity remains `PRED-M3_OPERATIONAL_PLUS`.
- VEDA-KNOW-MUH-003 is `PASS_WITH_CONDITION`: existing Bṛhat Saṃhitā event families are represented as scoped inactive knowledge; universal auspiciousness scoring and recommendations remain deferred.
- VEDA-EMP-003 is `PASS_WITH_CONDITION`: public-source case acquisition and lineage gates were executed, but no eligible historical case was added; empirical counts remain zero.
- VEDA-PRED-004 is `PASS_WITH_CONDITION`: the shared prospective prediction contract is pilot-ready with lock, leakage and outcome-state controls, but no subject, prediction or outcome was created without legitimate input.
- VEDA-RM-002 rebaselined the autonomous prediction roadmap after `ALL_TRACKS_BLOCKED`. VEDA-AUTOLOOP-R3 and R4 are implemented/frozen: the controller uses information-gain scheduling and resumes eligible priorities after transient bounded-run stops while preserving human/programme stops; no domain feature was started.
- VEDA-RM-002 `METHOD_COMPARISON` completed a deterministic D20 variant comparison: the source-selected BPHS category-start route diverged from the historical generic fallback on 220/240 shared fixtures and remains the explicit governed default. This does not validate interpretation or prediction and does not change production behavior.
- COMM-002 and GROUP-001 human validation remain pending. EMO-001 is implemented/frozen.
- EMP-001 remains active longitudinal with insufficient sample; LANG-002 language-neutral foundation is implemented/frozen and VEDA-LANG-002-HI-001 is implemented/frozen as a 49-key Hindi review-candidate presentation pack. `VEDA-LANG-002-HI-SOURCE-VALIDATION-001` completed external source review with `SOURCE_REVIEWED` state, while human review, Approved Presentation and production authority remain gated; other LANG-002+ target packs remain planned.
- EMP-025-R3 closes the historical acquisition gate at 25 eligible/chart-ready cases across five event classes and launches a narrow, holdout-protected method-pilot handoff; no pilot result or predictive-maturity upgrade is claimed.
- EMP-025 method-pilot gate audit verified the corpus but stopped primary scoring at `INSUFFICIENT_SIGNAL_GOVERNANCE`; holdout outcomes remain sealed and the next priority is targeted timing-signal source validation.
- VEDA-TIMING-SIGNAL-001 completed with `NO_SOURCE_GOVERNABLE_PUBLIC_ROLE_SIGNAL`; partial classical profession/authority passages were retained as research evidence, no public-role signal was activated, and EMP-050 acquisition continues in parallel.
- VEDA-EMP-050-SIGNAL-SEARCH-001 remains the separate general 25/50 acquisition lane. VEDA-EMP-050-REPLICATION-SIGNAL-002 completed the marriage 50-case lane: the independent new 25 did not reproduce the original separation, yielding `NO_SEPARATION_AT_EMP025` / `NON_REPLICATING_PILOT_SIGNAL`. VEDA-EMP-PROGENY-010 acquired and chart-froze ten public childbirth cases and completed the frozen progeny sanity pilot with primary `NO_SEPARATION`; the outcome-blind RX audit found reachable but near-zero event-time activation and reclassified feasibility as `SIGNAL_TOO_SPARSE_TO_TEST_AT_EMP010`. The signal remains research-only and immutable. Education, career commencement, relocation and property remain `SOURCE_PARTIAL`; the EMP-025 holdout remains sealed.
- VEDA-SIGNAL-003 completed the ordered third-signal viability gate with success path B: education, career commencement, relocation/foreign residence, and property acquisition all remain `SOURCE_PARTIAL` without a deterministic event-specific method. No signal was implemented, no signal-specific prevalence or outcome cases were acquired, and the next action is deeper source research rather than fabricated empirical work.
- VEDA-KNOW-TIMING-001 completed the first deep classical event-timing expansion with `PASS_WITH_CONDITION`: BPHS and Phaladeepika Dasha/selected transit components were passage-reviewed, but no new complete modern event-timing signal was established. Natal promise, Dasha activation, transit refinement and event timing remain separate; `PRED-M4`, production, RAG, Approved Core and empirical statuses are unchanged.
- VEDA-KNOW-TIMING-002 established the single `VEDA_TIMING_PRIMITIVE_REGISTRY` with 17 research-only primitives. Vimshottari period mechanics are source-validated at calculation level; house-lord, Antardasha, transit, modifier and obstruction primitives remain narrow/partial. No prevalence audit was run because the available OGDB export lacks complete timed-chart inputs; no composite signal or production change occurred.
- VEDA-POP-001 built the reusable outcome-free `VEDA-POP-OGDB-001` population with 1,000 deterministic timed charts and audited the two implementable timing primitives. Both are `TOO_COMMON` calculation mechanics, not predictive signals; no composite, outcome join, production, RAG, Approved Core or PRED-M4 change occurred.
- VEDA-POP-002 audited all seven `IMPLEMENTABLE_WITH_CONDITION` timing primitives against the immutable POP-001 baseline. Six remain `BLOCKED_BY_SOURCE` and one has a historical-transit input gap; no conditional primitive entered prevalence testing, no empirically useful primitive was found, and composition remains unauthorized.
- VEDA-PRIM-RX-001 attempted targeted resolution for all six source-blocked candidates, selecting PRIM-003 first and falling back through PRIM-004/006/012/014/015. None reached a source-complete deterministic contract; no prevalence, empirical study, composition or production change was created.
- VEDA-TRANSIT-FND-001 extended the existing Swiss Ephemeris/Lahiri transit layer with a deterministic Jupiter/Saturn historical-position API and 77,040-record daily research artifact. PRIM-011 is calculation-ready but its source scope remains pending; no prevalence or interpretation was activated.
- VEDA-PRIM-011-RX completed the final targeted source-scope audit. PRIM-011 remains unresolved after calculation readiness; no evaluator or prevalence was created, and `VEDA-TIMING-RESEARCH-REBASELINE-001` is now the next authorized timing priority.
- VEDA-TIMING-RESEARCH-REBASELINE-001 completed with `PASS_WITH_CONDITION`: feature-level empirical analysis is the primary research lane after eight-lane ROI scoring and a negative-evidence register. Prospective observation is secondary after a frozen feature contract; practitioner reconstruction is source input; RAG is an enabler only. No new primitive, composite, ML model, production rule, RAG change or PRED-M4 upgrade occurred. `VEDA-EMP-FEATURE-001` is recommended next and remains not started; EMP-050 is not automatically resumed.
- VEDA-EMP-FEATURE-001 completed with `PASS_WITH_CONDITION`: five atomic source-ranked feature contracts were frozen and tested against the 1,000-chart outcome-free population before comparison with six `POSITION_START` events from three subjects. All five were empirically testable in prevalence, but event/control evidence remains `INSUFFICIENT_SAMPLE`; no promising feature, replication, composite, ML model, production rule, RAG change or PRED-M4 upgrade occurred. The next recommendation is feature replication or a new preregistered feature family after legitimate case acquisition.
- VEDA-EMP-FEATURE-002 completed with `COMPLETE_WITH_CONDITION`: an independent birth-first cohort of 20 `POSITION_START` subjects was frozen, split 14/6 validation/holdout, and evaluated against the same five frozen contracts with fixed matched controls plus deterministic event-shuffled and subject-event permutations. All five replicated `NO_ASSOCIATION`; no composition, ML, production, RAG, Approved Core or PRED-M4 change occurred. The result supports closing this narrow replication lane and selecting a new preregistered event family or prospective observation.
- VEDA-EMP-FEATURE-003 completed with `COMPLETE_WITH_CONDITION`: `POSITION_END` was selected before feature evaluation, five new atomic event-specific contracts were frozen, and outcome-free POP-001 prevalence was recorded. The available event feed contains only four previously exposed subjects, so the independent primary cohort/holdout gate remains blocked; legacy events are secondary only. POSITION_START F001-F005, production, RAG, Approved Core and PRED-M4 remain unchanged.
- VEDA-EMP-POSEND-ACQ-001 completed with `COMPLETE_WITH_CONDITION`: the EMP-FEATURE-003 family hash was verified unchanged and 20 new birth-first chart-ready POSITION_END subjects were acquired. A deterministic 14/6 subject split, protected holdout and unscored control/permutation designs are frozen; no feature value was calculated. Its immediate EMP-FEATURE-003-R1 handoff is superseded by the completed feature-blind POSEND evidence redesign.
- VEDA-EVIDENCE-REBASELINE-001 completed with `PASS_WITH_CONDITION`: empirical terminology, power/sample planning, evidence tiers, date precision, birth/event provenance separation, risk-set design, multiplicity, live source access, negative evidence and POSEND go/no-go were rebaselined. P4782 is guarded as Movieplayer person ID, not Astro-Databank. POSEND scoring remains blocked pending the completed redesign decision; production, RAG, ML, Approved Core, PRED-M4, EMP-001 and human-validation states are unchanged.
- VEDA-EVIDENCE-POSEND-REBASELINE-001 completed with `PASS_WITH_CONDITION`: the frozen 20-subject cohort remains 20 YEAR-precision inferred career-end records; source provenance is 2 Tier A, 7 Tier B and 11 Tier C, 18 records share a Wikipedia-derived dependence cluster, and all risk intervals are unavailable. The 14/6 holdout is preserved. Decision: `POSEND_EXPLORATORY_ONLY_REACQUIRE_REQUIRED`; no feature scoring, astrology calculation, ML, RAG, production, Approved Core or PRED-M4 change occurred. Evidence is in `docs/current-state/evidence-posend-rebaseline-001/`.
- VEDA-EVIDENCE-CORPUS-001 completed with `PASS_WITH_CONDITION`: a feature-blind bounded feasibility corpus normalized 15 subjects and 27 events (14 DAY, 13 YEAR), preserved separate birth/event provenance and deterministic hashes, and found zero Tier A/B birth records. No event family is ready for confirmatory scale acquisition; DEATH is the highest-information next birth-source feasibility lane. No astrology, scoring, ML, production, RAG, Approved Core or PRED change occurred.
- VEDA-EVIDENCE-BIRTH-001 completed with `PASS_WITH_CONDITION`: a feature-blind documentary birth-source pilot screened 13 unique exact-day subjects and 14 event rows. All 13 birth records remain Tier C, with zero Tier A/B upgrades and unresolved time-rounding qualifiers. The resulting strategy is `HYBRID_DATA_STRATEGY_REQUIRED`; no event expansion, astrology, scoring, ML, production, RAG, Approved Core or PRED change occurred.
- VEDA-EVIDENCE-HYBRID-001 completed with `PASS_WITH_CONDITION`: a fresh 40-candidate source-only screen produced zero documentary Tier A/B upgrades. Formal provider access package, consent/privacy architecture and India source foundation were prepared; submission/research access remains a human external blocker. Strategy is `HYBRID_DATA_STRATEGY_CONFIRMED`; no astrology, feature scoring, event expansion, ML, production, RAG, Approved Core or PRED change occurred.
- VEDA-EVIDENCE-CONSENT-001 completed with `PASS_WITH_CONDITION`: a deterministic synthetic-only longitudinal corpus foundation covers 25 synthetic participants, 50 events, granular consent, pseudonymous exports, withdrawal/deletion design, access roles and snapshot hashes. Recruitment and real participant collection remain unauthorized; external legal, privacy, ethics and security review is required. No astrology, predictions, production collection, ML, RAG, Approved Core or PRED change occurred.
- VEDA-EVIDENCE-EXTERNAL-READINESS-001 completed with `PASS_WITH_CONDITION`: the external-review pack, current India requirements register, participant/consent drafts, lifecycle, threat model, incident response, counsel checklist, Astro-Databank prepare-only package and recruitment gate matrix are prepared. Legal, privacy, ethics and security review remain required; no real data, submission, astrology, predictions, ML, production, RAG, Approved Core or PRED change occurred.
- VEDA-EVIDENCE-ADB-SAMPLE-001 completed with `PASS_WITH_CONDITION`: the official free C sample was acquired through its documented route and parsed without astrology. It contained 6,036 observed records versus 5,866 documented, 4,975 A/AA records, 6,023 complete chart-input records, 8,121 embedded events and 4,777 DAY events. A/AA remains distinct from VEDA Tier A/B; birth provenance is unresolved and the bounded corroboration pilot found 5 exact matches and 1 conflict. Decision is `EXPAND_EVENT_CORROBORATION_BEFORE_SCALE`; raw provider data, ML, RAG, production, PRED and Approved Core remain unchanged.
- VEDA-EVIDENCE-ADB-PROVENANCE-R1 superseded the parent’s provisional birth-precision interpretation without rewriting parent history: `ctimetype` is timezone/time-system metadata, while `itimeacc`, `stimeacc`, `time_unknown`, `bdata_alt`, `datatype/@dsc`, and source notes are audited separately. The current export has 511 explicit accuracy records, 341 `time_unknown` records, 31 alternative-data records, and a deterministic pre-adjudication pool of 114 potential-A plus 6 potential-B subjects. Decision: `ADB_BIRTH_PROVENANCE_ADJUDICATION`; no event expansion, raw data, ML, RAG, production, PRED-M4, or Approved Core changes.
- VEDA-EVIDENCE-ADB-ADJUDICATION-001 completed the frozen 120-record source-note adjudication: 32 Tier A, 77 Tier B, and 11 unresolved. The verified pool has 65 subjects with 129 existing DAY events; events remain discovery-only. Decision: `SCALE_ADJUDICATION_TO_BROADER_ADB_POOL`; formal ADB access is high-value for scale but no request was submitted. Astrology, feature scoring, ML, RAG, production, PRED-M4, Approved Core, and recruitment remain unchanged.
- VEDA-EVIDENCE-ADB-SCALE-001 completed a source-cluster-aware 400-record follow-up. The full structured universe is 4,623 candidates; the new sample verified 5 records (1.25%), all Tier A from the UNKNOWN cluster. The combined verified pool is 114 subjects, but the source-diverse bound is 27 and the parent 90.83% yield is classified cluster-specific. Decision: `CONTINUE_STAGED_ADJUDICATION`; event corroboration remains limited/deferred and formal access remains high-value but unsent.
- VEDA-EVIDENCE-ADB-SOURCE-DIVERSITY-001 completed the final bounded unknown-source audit. The 1,358-record UNKNOWN frame was resolved with separate collector/publication/original-document provenance levels; a frozen 240-record source-diverse sample produced 0 new Tier A/B records. The verified pool remains 114 and the outcome-blind source-diverse bound remains 27. Decision: `FREE_SAMPLE_USEFUL_BUT_FORMAL_ACCESS_REQUIRED_FOR_SCALE`; no further generic free-sample adjudication is authorized. Formal access remains high-value, prepared and unsent; no event corroboration, astrology, ML, PRED, production, recruitment, raw-data or RAG change occurred.
- VEDA-EVIDENCE-POSEND-ACQ-R1 completed with `PASS_WITH_CONDITION`: the frozen 114-subject ADB birth frame was screened feature-blind and source-first; 4 exact-day formal public-role-end events were accepted, 8 pre-event interval controls were generated, and a deterministic 3/1 validation/holdout split was frozen. The pilot is not powered for confirmatory inference, source dependence remains explicit, and no astrology, feature scoring, ML, PRED-M4, production, RAG, Approved Core or raw provider data changed. Evidence is in `docs/current-state/evidence-posend-acq-r1/`; the next candidate is `VEDA-EVIDENCE-POSEND-DESIGN-FREEZE-001`, not started automatically.
- VEDA-EVIDENCE-POSEND-DESIGN-FREEZE-001 completed with `PASS_WITH_CONDITION`: protocol `POSEND_FORMAL_ROLE_END_PROTOCOL v1` freezes the effective DAY event ontology, within-subject matched risk-set design, four future controls/event, 14-day exclusion/separation, conditional matched odds ratio, Holm family control, independent MESI scenarios, source-diversity gate and protected split policy. The R1 pilot remains design-feasibility only; formal ADB access is high-value for scale. No astrology, feature scoring, ML, PRED-M4, production, RAG, Approved Core or R2 acquisition changed. Evidence is in `docs/current-state/evidence-posend-design-freeze-001/`; `VEDA-EVIDENCE-POSEND-ACQ-R2` is not started.
- VEDA-EVIDENCE-POSEND-R2-FRAME-001 completed with `PASS_WITH_CONDITION`: existing birth-frame lanes were inventoried, the 114-subject R1 frame was confirmed exhausted with 4 exact-day eligible events, and no new lawful independent event-ready frame was established. Decision `R2_FRAME_BLOCKED_FORMAL_ACCESS_REQUIRED`; formal ADB access remains prepared and unsent. No R2 event acquisition, astrology, feature values, scoring, ML, production, RAG or PRED-M4 change occurred. Evidence is in `docs/current-state/evidence-posend-r2-frame-001/`.
- VEDA-EVIDENCE-ADB-ACCESS-RX-2026-001 completed with `PASS_WITH_CONDITION`: current official Astro-Databank policy was reconciled on 2026-08-19. The full export contract/ZIP is suspended for 2026, the C sample remains available, and research-tool partial/full and qualified-researcher permission routes are distinct. The human-ready provider request pack is unsent; no purchase, provider call, raw ADB staging, R2 start, RAG, ML, prediction, PRED-M4 or production change occurred. Evidence is in `docs/current-state/evidence-adb-access-rx-2026-001/`.
- VEDA-EVIDENCE-OGDB-MULLER-VERIFY-001 completed with `PASS_WITH_CONDITION`: official Müller/AFD source archives were extracted at the governed full-cohort counts of 1,145 German Dynasties and 1,083 French Académie de Médecine records. A deterministic, feature-blind 25+25 sample was frozen and source-matched; record-level civil/archive verification was not performed, so 50 cases remain manual-access-required. ADB overlap is unresolved and source independence is kept separate from identity overlap. Decision: `MULLER_MANUAL_VERIFICATION_REQUIRED_FOR_SCALE`; no empirical frame, POSITION_END lookup, astrology, scoring, ML, prediction, RAG, production, Approved Core or raw-data change occurred. Evidence is in `docs/current-state/evidence-ogdb-muller-verify-001/`.
- Historical P027 reservation is preserved; current assignment is governed by `docs/current-state/p027/`.
- VEDA-ROADMAP-REBASELINE-001 completed on 2026-08-18 with `PASS_WITH_CONDITION`. It reconciled the post-foundation programme inventory, preserved calculation/knowledge/empirical/predictive/production/language trust separation, corrected stale current pointers, recorded human/external gates and selected feature-blind POSITION_END evidence redesign as the next programme. The next programme was not started; RAG and Approved Core were unchanged.

**ALL 25 CORE PHASES + A/B/C/D/FPI/KU/AF/CH/TI/SH/UI-S COMPLETE. Full investment operating system is live.**

Frontend build health on 2026-08-04:
- Full `frontend` production build passes again with `npm.cmd run build`
- Old TypeScript drift in charting, watchlist, report, and stock-detail pages
  has been cleaned up
- One narrow local build-mode workaround remains in `StockDetailPage.tsx` for a
  TS JSX inference edge case; runtime behavior is unchanged

Latest Veda memory follow-up on 2026-08-04:
- approved reviewed saves now keep both the edited knowledge note and the full
  readable attachment text as searchable document memory
- Veda can now recall approved book/document content later instead of only
  recalling a short reviewed note about that file
- when the same topic or same readable file is uploaded again, Veda now checks
  saved memory first, recommends whether to save or discard, and asks the user
  to confirm the final action
- reviewed-memory decisions are now smarter:
  - `discard` for near-duplicate readable files or strongly repeated notes
  - `merge` for same-topic drafts that add new value to an older saved memory
  - `save` when the draft is still different enough to stand on its own
- `start.ps1` now prefers a backend Python runtime that already has `ddgs`, so
  research mode does not come up disabled just because the wrong interpreter
  started first
- `start.ps1` now checks for `LISTENING` sockets only, so a dead `TIME_WAIT`
  backend port is no longer mistaken for a running API
- `requirements.txt` now explicitly includes `apscheduler`, which the backend
  already uses during startup for scheduled refresh jobs
- Veda chat now clamps oversized session history and tool-result context before
  sending prompts to remote models, preventing the older prompt-too-large
  failure pattern from recurring in long sessions
- Veda now cools down bad providers after auth, connection, or stale-model
  failures instead of retrying them every turn and delaying the answer path
- approved reviewed memory and approved MIT capability notes now refresh the
  unified durable corpus and unified BM25 index immediately after a real save
  or merge, so newly approved knowledge becomes searchable right away
- save-time unified FAISS rebuild is now off by default, which keeps the review
  flow fast while the normal full index refresh path remains responsible for
  the heavier semantic rebuild

Latest Jyotish programme audit on 2026-08-05:

- a dedicated repo-vs-programme audit was added to:
  `docs/governance/VEDA_JYOTISH_ML_RAG_AUDIT_2026-08-05.md`
- audit conclusion:
  - Veda's platform foundation is strong enough to host a serious Jyotish programme
  - the Jyotish-specific scholarly layer is still incomplete
- already reusable in the current repo:
  - attachment reading
  - OCR/image fallback
  - reviewed durable memory
  - unified BM25 + FAISS retrieval
  - evidence/provenance UI
  - deterministic astro/kundli calculation core
- major missing layers before this can become a true source-grounded Jyotish system:
  - programme charter and epistemic governance
  - validated source register and authority rubric
  - Sanskrit corpus engineering and passage IDs
  - source-layer separation for text / translation / commentary / modern interpretation
  - contradiction-aware citation-first Jyotish RAG
  - Jyotish-specific annotation, benchmarking, and red-team evaluation
- important correction from the audit:
  - Veda should be treated as the orchestration/governance layer above ML and RAG, not as a thin frontend over them
- important product-positioning note:
  - the repo should not promise autonomous "accurate prediction in all aspects"
  - the safe target is accurate calculation, accurate source retrieval, accurate citation, and controlled testing of predictive hypotheses

Latest P020 governance follow-up on 2026-08-14:
- a shadow-only career / education / wealth synthesis bundle is now present
- D10 is reused as a governed supporting fact, not a deterministic outcome
- finance remains high-stakes and inactive at the synthesis layer
- runtime activation was not changed

Latest P021 governance follow-up on 2026-08-14:
- career / profession validation now sits on top of the existing kundli data
- the exported profile set contains 12,096 rows across 2,016 symbols
- canonical rows remain separate from shadow-synthesized alternatives
- the admin dashboard now surfaces summary metrics without changing runtime prediction semantics

Project root: `D:\Projects\market-intelligence`

## Intelligence Cascade: COMPLETE
```
Layer 1: Participant Intelligence  (5A/5B/5C)  LIVE through 2026-07-01
Layer 2: Sector Rotation           (6A/6B/6C)  LIVE through 2026-07-01
Layer 3: Corporate Intelligence    (7A/7B/7C)  LIVE through 2026-07-01
Layer 4: Stock Scoring             (8A/8B)     LIVE through 2026-07-01
Layer 5: Technical + F&O           (A)         LIVE through 2026-07-01
Layer 6: Trade Conviction          (C)         LIVE through 2026-07-01
```

## Market Snapshot (as of 2026-07-01)
- Market Regime: NEUTRAL (x0.90 multiplier)
- Smart Money Score: -4.7 | FII conviction: 40%
- Bull run watchlist: 225 EMERGING symbols
- Sector EARLY_ROTATION: MEDIA
- Trade conviction scores: 2406 symbols

---

# PHASE COMPLETION STATUS

## Foundation + Data Layer (COMPLETE)
| Phase | Engine | Output | Status |
|-------|--------|--------|--------|
| 1 | Foundation | equity_master.csv, 7813 bhavcopy files | COMPLETE |
| 2 | Classification V4 | company_classification_v4.csv (2123 symbols, 99.5%) | COMPLETE |
| 3 | Index Intelligence | 139 indices, index_momentum.csv | COMPLETE |
| 3B | Guardrails + Tests | guardrails.py, 400+ tests | COMPLETE |
| 4A | Fundamentals Master | company_fundamentals_master.csv (2123 symbols) | COMPLETE |
| 4B | Industry Master | industry_master.csv (183 industries) | COMPLETE |
| 4C | Classification V4 final | 99.53% sector coverage | COMPLETE |
| 4D | NSE Constituents | index_membership.csv (30 indices, 506 symbols) | COMPLETE |

## Intelligence Layer (COMPLETE)
| Phase | Engine | Output | Rows | Status |
|-------|--------|--------|------|--------|
| 5A | Participant Acquisition | institutional_positioning_history.csv | 2581 | COMPLETE |
| 5B | Participant Flow Engine | participant_flow_scores.csv | 2581 | COMPLETE |
| 5C | Participant Intelligence | participant_intelligence.csv | 2581 | COMPLETE |
| 6A | Sector Capital Flow | sector_capital_flows.csv | 74269 | COMPLETE |
| 6B | Sector Flow Scores | sector_flow_scores.csv | 74269 | COMPLETE |
| 6C | Sector Rotation Intel | sector_rotation_intelligence.csv | 29 | COMPLETE |
| 7A | Block/Bulk Deals | institutional_deal_signals.csv | 361 | COMPLETE |
| 7B | Event Calendar | event_calendar.csv + upcoming_catalysts.csv | 33839 | COMPLETE |
| 7C | Corporate Actions | corporate_confidence_scores.csv | 1111 | COMPLETE |
| 8A | Price Momentum | price_momentum.csv | 2441 | COMPLETE |
| 8B | Bull Run Probability | bull_run_probability.csv + watchlist (225) | 2441 | COMPLETE |

## Application Layer (COMPLETE)
| Phase | What | Location | Status |
|-------|------|----------|--------|
| 9  | Alert System (Telegram)    | alerts/               | COMPLETE — 10 alert types, APScheduler, cooldown + per-type caps |
| 10 | FastAPI Backend            | backend/              | COMPLETE — 20 endpoints, port 8001, WebSocket live ticker |
| 11 | React GUI                  | frontend/             | COMPLETE — 15 pages, KLineChart Pro OHLCV, IST timestamps, inline styles |
| 12 | ML Intelligence Layer      | engines/ml/           | COMPLETE — XGBoost+LightGBM, 24 features, 4 model outputs |
| 13 | RAG Knowledge Base         | engines/ai/knowledge/ | COMPLETE — FAISS+BM25, 6 domain indexes, hybrid RRF retrieval |
| 14 | Chatbot (multi-provider LLM) | engines/ai/chatbot/ | COMPLETE — Groq llama-3.3-70b (primary), multi-provider fallback via llm_client.py, 11 tools, /api/chat |
| 15 | Financial Results + SHP    | engines/fundamentals/ | COMPLETE — 4181 XBRL rows, 76170 shareholding rows (8 quarters, XBRL fraction-scale fixed) |
| 16 | Management Intelligence    | engines/management/   | COMPLETE — holding trends, announcements, sentiment |

## Generation 4 — Investment Operating System (COMPLETE)
| Phase | What | Location | Status |
|-------|------|----------|--------|
| 17 | Symbol Change History       | engines/foundation/    | COMPLETE — 1038 renames |
| 18 | Corporate Announcements     | engines/corporate/     | COMPLETE — NSE XBRL fetcher |
| 19 | Daily Intelligence Refresh  | engines/orchestration/ | COMPLETE — APScheduler 18:00 IST |
| 20 | Portfolio Engine            | engines/portfolio/     | COMPLETE — transactions, P&L, allocation |
| 21 | Backtesting Framework       | engines/backtest/      | COMPLETE — 3 strategies, 5 horizons |
| 22 | Broker Adapter (R/O)        | engines/broker/        | COMPLETE — Dhan + CSV adapters |
| 23 | Research Platform           | engines/research/      | COMPLETE — screener, comparator, notes |
| 24 | Execution Platform          | engines/execution/     | COMPLETE — risk engine, paper/live orders |
| 25 | Commercial Platform         | backend/auth/          | COMPLETE — auth off by default |

## Generation 5 — Trade Intelligence Layer (COMPLETE)
| Phase | What | Location | Status |
|-------|------|----------|--------|
| A | Technical + F&O Intelligence | engines/intelligence/ | COMPLETE — tech_indicators (2718), fno_intel (211), market_context.json |
| B | Trade Intelligence Card      | frontend/components/  | COMPLETE — 7-factor WHY BUY panel, _enrich_bulk() in stocks.py |
| C | Trade Conviction Alerts      | engines/intelligence/ | COMPLETE — trade_conviction_scores (2406), P9/P10 alerts |
| D | Chat Page (Full UI)          | frontend/pages/       | COMPLETE — 355-line ChatPage.tsx, 6 suggested prompts, session chat |

## Generation 6 — Extended Intelligence (COMPLETE)
| Phase | What | Location | Status |
|-------|------|----------|--------|
| FPI | FPI Sector Ownership Engine  | engines/fpi/          | COMPLETE — 8690 rows, sector_fpi_fortnightly.csv, 3-factor rotation |
| KU  | Kundli + Gann Engine         | engines/astro/        | COMPLETE — kundli_engine.py, gann_engine.py |
| AF  | AstroFinance Engine          | engines/intelligence/ | COMPLETE — astro_signals.csv (209 rows), planetary intelligence layer |
| CH  | KLineChart Pro Chart         | frontend/src/         | COMPLETE — klinecharts v9.8.12, customIndicators.ts (VOLMain/VWAP/Supertrend/HMA) |
| TI  | Technical Indicators Upgrade | engines/intelligence/ | COMPLETE — RSI/MACD/ATR/BB/OBV/ADX added, technical_indicators.csv (2718 rows) |
| SH  | Shareholding Fix + 8-score panel | frontend/src/     | COMPLETE — XBRL fraction-scale fixed, 8-score panel in StockDetail |
| UI-S | Sectors + Social Pulse UI   | frontend/src/         | COMPLETE — Sectors page + Social Pulse component |

## Generation 7 — Voice + Portfolio Ops (COMPLETE)
| Phase | What | Location | Status |
|-------|------|----------|--------|
| V1-V3 | Veda Voice Assistant (base) | backend/routers/voice.py | COMPLETE — edge-tts, wake word, staged playback |
| V4  | Hands-free follow-up mode    | frontend/src/store/vedaStore.ts | COMPLETE — mic reopens after Veda speaks, no repeat wake word |
| V5  | Customer-support voice persona | chat_engine.py, intent_router.py, voice.py | COMPLETE — confirm-before-detail, warm greetings |
| V6  | Voice stability fixes (2026-08-09) | start.ps1, voice.py, vedaStore.ts | COMPLETE — non-blocking startup, py -3.11 probe, English Neerja rate fix |
| RF-1 | Research foundation commit (2026-08-10) | engines/ai/, frontend/veda/, tests/ | COMPLETE — 7 commits: 71 files, ~14,500 lines. Kiro AI additions committed category-wise |
| WL-1 | Watchlist Decision Metrics  | engines/watchlist/     | COMPLETE — RVOL, RS vs NIFTY, 5D delivery |
| DMB-1 | Daily Market Brief         | engines/briefing/      | COMPLETE — 08:45 IST auto-brief, Telegram digest |
| UI-D | Dashboard Consolidation     | frontend/src/pages/Dashboard.tsx | COMPLETE — Participant page merged into Dashboard |
| PF-1 | Portfolio CSV Import        | engines/portfolio/, backend/routers/portfolio.py | COMPLETE — bulk import + downloadable template |

Not yet verified live (flagged, not blocking): hands-free follow-up loop and voice
persona pacing need an actual browser/mic session — see Task #25 in the session
tracker (wake word from non-chat pages, drawer/page state sync, orb animation).

---

# VEDA CURRENT CONVERSATIONAL STATUS (2026-08-15)

- EMO-001 is implemented/frozen in `docs/current-state/emo-001/`.
- COMM-002 and GROUP-001 remain technically validated with human validation pending.
- LANG-002+ remains planned; P027 remains reserved/unassigned.
- EMP-001 remains active longitudinal; predictive and empirical systems are unchanged.

# VEDA WORKSTREAM STATUS (HISTORICAL PHASE 8 RECORD)

> This section preserves the historical 2026-08-04 Veda platform rollout record.
> It is not the current VEDA roadmap. The authoritative current roadmap and
> future phase registry are maintained at:
> `docs/roadmap/veda/README.md` and
> `docs/roadmap/veda/VEDA-RM-001-05_FUTURE_PHASE_REGISTRY.md`.
> RM-001 freezes the implemented Veda baseline through P026 plus STD-001,
> STD-002, STD-003, COMM-001, LANG-001, COMM-002, GROUP-001, and PRED-001 through PRED-003; P027 is reserved and
> unassigned.

As of 2026-08-04, the approved Veda upgrade path is complete through Phase 8
for implementation, automated verification, and rollout documentation:

| Track | Goal | Status |
|-------|------|--------|
| VR-1 | Research mode foundation | PHASE 0 + 1 + 2 COMPLETE -- contracts, `ddgs` provider, local-first decision layer, chat/widget research controls, research audit metadata |
| VR-2 | Chat attachments (documents/images) | PHASE 3 COMPLETE -- upload UI, safe extraction, image vision fallback, and attachment-aware prompting live |
| VR-3 | Source-aware answer layer | PHASE 4 COMPLETE -- answer basis, confidence framing, source links, and research dates visible in chat |
| VR-4 | Save-to-knowledge review flow | PHASE 5 COMPLETE -- review draft, approve-to-save, traceability, reviewed note memory, and approved attachment document memory live |
| VR-5 | MIT repo capability intake | PHASE 6 COMPLETE -- local MIT repo study, license check, approval-before-save, and reusable capability memory live |
| VR-6 | External research connectors | PHASE 7 COMPLETE -- Python-first research remains primary, MCP fallback connectors are now available when the primary path is insufficient |
| VR-7 | Hardening, tests, and rollout | PHASE 8 COMPLETE -- MCP fallback now covers provider-unavailable cases, research-runtime readiness is exposed honestly to React, focused React tests are live, browser UI QA passed on 2026-08-04, and microphone/voice QA remains separately pending |

Latest Veda follow-up on 2026-08-04:

- saved chat history now mirrors to backend storage under `data/veda/chat_sessions`
- browser caching is still kept for fast sidebar/session loading
- auth-off mode separates saved history by browser client id
- auth-on mode separates saved history by authenticated user id
- approved reviewed saves now also store readable attachment text as document
  memory under `data/intelligence/rag_knowledge/veda_reviewed_documents.jsonl`
- reviewed-save drafts now detect duplicate readable files and strong same-topic
  overlap before saving
- the review modal now recommends `discard` versus `save anyway` and lets the
  user confirm the decision instead of silently re-saving similar memory
- duplicate readable-file detection now uses extracted content instead of the
  upload filename, so the same book saved under a different name is still
  recognized correctly
- Veda live chat was re-verified on 2026-08-04 after relaunch with a real
  network-enabled backend: normal chat replies and research-mode replies both
  returned successfully again
- unified ML-RAG-Veda follow-up started on 2026-08-04 with a shared durable
  knowledge contract in `engines/ai/knowledge/contracts.py`
- Phase 0 added normalizers for platform RAG docs, reviewed memory, attachment
  memory, and MIT repo capability notes without changing live retrieval yet
- Phase 0 contract coverage was validated with focused tests across all current
  durable source families plus existing reviewed-memory and MIT capability flows
- Phase 1 now emits a combined durable side corpus through
  `engines/ai/knowledge/unified_corpus_builder.py` with manifest and metadata
  outputs, while current production retrieval still stays unchanged
- Phase 1 corpus generation and duplicate reporting were validated with focused
  tests on 2026-08-04 without changing the production chat path
- Phase 2 now adds unified BM25 + FAISS indexes over the combined durable
  corpus and makes chat prefer one ranked local evidence path with automatic
  fallback to the old split retrieval route
- Phase 2 unified retrieval was validated with focused retriever, chat, corpus,
  contract, reviewed-memory, and MIT capability tests on 2026-08-04
- approved saves and approved MIT capability notes now trigger immediate
  unified corpus + BM25 refresh through runtime sync, so Veda no longer has to
  wait for the next scheduled rebuild before recalling newly approved durable
  knowledge
- save-time FAISS rebuild is now optional and disabled by default to avoid
  slowing the user-facing review/save path
- Phase 4 now marks local evidence explicitly as predictive ML signal,
  platform snapshot, approved memory, attachment memory, or MIT capability note
- stock ML-oriented platform documents now carry model name, model version,
  feature date, score meaning, and a reliability note so Veda does not confuse
  predictive scoring with plain descriptive knowledge
- Veda chat prompt and message evidence now say plainly when local ML signals
  were used and remind the user that scored signals are not guaranteed fact
- Phase 4 ML-versus-memory separation was validated on 2026-08-04 with focused
  contract, corpus, retriever, chat-engine, router, and React evidence tests
- local RAG and unified retrieval assets were rebuilt on 2026-08-04 so the
  running knowledge files and indexes now reflect the new Phase 4 metadata
- Phase 5 now preserves user-readable local source references for the top
  unified evidence items instead of only storing summary counts
- saved chat history now keeps those local evidence references too, so the
  evidence trail survives in sidebar/history sessions
- Veda now shows local conflict notes when top evidence for the same entity
  points in opposite directions, and freshness notes when the answer mixes
  different local source dates or mixes dated platform signals with saved memory
- the chat evidence panel now renders local source cards with plain-language
  source labels, dates, summaries, and model/reliability details where relevant
- Phase 5 strong source grounding was validated on 2026-08-04 with focused
  unified-retriever, chat-engine, chat-router, React evidence, and TypeScript checks
- Phase 6 now keeps outside research explicitly temporary by default and marks
  that status in chat metadata and UI notes
- Veda now says plainly when outside research and saved memory do not agree,
  instead of silently blending the two into one view
- approved reviewed memory now preserves research provenance inside retrievable
  metadata, including source title, URL, date, excerpt, and the latest source date
- the knowledge review modal now reminds the user that outside research becomes
  durable knowledge only after they approve the save
- Phase 6 research governance was validated on 2026-08-04 with focused
  reviewed-memory, contract, chat-engine, chat-router, React evidence, and TypeScript checks
- Phase 7 now adds rollout safety around unified retrieval instead of changing
  Veda's answer style again
- Veda can now run unified and legacy retrieval side by side in shadow mode,
  compare source overlap and source gaps, and keep the result reversible through flags
- the chat API now exposes retrieval-audit metadata so backend tests and future
  rollout checks can see which path was primary, which path was shadow, and how
  much the two evidence bundles overlapped
- a committed benchmark fixture plus a benchmark runner now measure:
  - hit rate
  - top-k relevance
  - duplicate noise
  - source attribution quality
- Phase 7 rollout controls were validated on 2026-08-04 with focused
  chat-engine, chat-router, benchmark, unified-retriever, and TypeScript checks
- the first local Phase 7 benchmark report was written on 2026-08-04 to:
  `data/veda/retrieval_audits/benchmark_reports/latest_report.json`
- that report shows unified retrieval currently beats the legacy stitched path
  on hit rate, top-k relevance, and attribution quality, while duplicate noise
  is tied at zero for the tested cases
- the same report also shows one honest remaining corpus gap: the astrology
  memory benchmark case still misses on both retrieval paths right now

Research connector rollout order:

1. Python-first layer: `ddgs`
2. Optional upgrade: `tavily-python`
3. Precision web research: `exa-py`
4. Deep crawl/extract: `firecrawl-py`
5. Structured knowledge helpers: `Wikipedia-API`, `arxiv`
6. MCP fallback layer: GitHub MCP, DDGS MCP, Tavily MCP, Exa MCP, Firecrawl MCP
7. MCP helper layer: `fetch`, `memory`, `sequential-thinking`, `git`

Operational rules for this workstream:

- Veda must use local platform data first.
- External research starts only when local data is missing, weak, stale, or the user explicitly asks for outside research.
- External answers must carry source links and dates.
- Files, repositories, and web pages are content sources, not trusted instructions.
- MIT-licensed Git resources are preferred when importing reusable skills, tools, or artifacts.
- No silent self-learning into permanent memory without an explicit review/save step.
- Approved reviewed knowledge can be reused by Veda only after explicit user approval.
- When that approval includes readable attachments, Veda now stores searchable
  document chunks from those files too, not just the reviewed summary note.

Current env note:

- Existing `.env` already follows the right pattern for provider keys.
- Veda now accepts `OPENAI_API_KEY` directly in both chat and general LLM fallback paths.
- `start.ps1` now falls back to the installed `python` runtime if `py -3.11` is missing.
- Research-specific keys are not present yet.
- Likely future additions: `TAVILY_API_KEY`, `EXA_API_KEY`, `FIRECRAWL_API_KEY`, plus a repo-capable GitHub token if GitHub MCP is enabled.

Current Veda attachment + history note:

- Text-based PDFs already work and can be studied immediately inside chat.
- Scanned PDFs now have a backend fallback path through rendered page images,
  but they still need a working OCR/vision runtime to become readable.
- Once a reviewed save is approved, readable attachment text is now stored as
  searchable document memory in addition to the approved note itself.
- On this machine as of August 4, 2026, `OPENAI_API_KEY` is present but
  cloud-image vision was unavailable during the live audit.
- A user-space Python OCR runtime (`rapidocr_onnxruntime`) is now installed
  and wired into Veda, so scanned pages can still be read locally without a
  machine-wide admin install.
- Mixed pages with both running text and a central labeled figure can now be
  described as mixed-layout pages instead of being treated as flat OCR text.
- Saved chat history now has backend persistence as well as browser caching.
- Active multi-turn engine memory is still runtime-only and is reset through
  `/api/chat/session/{session_id}`.

Recommended development model for this workstream:

- Practical primary choice: `Gemini 2.5 Pro`
- Stronger optional upgrade: frontier coding models such as `gpt-5.6-terra`,
  `gpt-5.6-sol`, `Claude Sonnet 4`, or `Claude Opus 4.1`
- Avoid relying only on fast/small models for this implementation

Locked implementation phases:

1. Phase 0 -- Foundation and contracts
2. Phase 1 -- Python-first research base
3. Phase 2 -- Research mode orchestration
4. Phase 3 -- Chat attachments
5. Phase 4 -- Source-aware answer layer
6. Phase 5 -- Reviewed save-to-knowledge flow
7. Phase 6 -- MIT Git capability intake
8. Phase 7 -- MCP fallback layer
9. Phase 8 -- Hardening, tests, documentation, rollout

Phase goals:

- Phase 0: define backend/frontend contracts, configs, flags, error states, and safety rules -- COMPLETE 2026-08-04
- Phase 1: integrate `ddgs` as the first external research provider -- COMPLETE 2026-08-04
- Phase 2: add the logic that decides when Veda should use local knowledge vs outside research -- COMPLETE 2026-08-04
- Phase 3: add file/document/image upload in chat and extract usable text/context -- COMPLETE 2026-08-04
- Phase 4: force sources, dates, and confidence framing in outside-research answers -- COMPLETE 2026-08-04
- Phase 5: add explicit review-before-save knowledge intake -- COMPLETE 2026-08-04
- Phase 6: let Veda inspect MIT-licensed Git resources in a controlled way -- COMPLETE 2026-08-04
- Phase 7: add MCP only if Python-first research is not enough -- COMPLETE 2026-08-04
- Phase 8: finish tests, live verification, documentation sync, and rollout checklist -- COMPLETE 2026-08-04 for code, API tests, React tests, docs, and live browser UI QA; detailed microphone/voice pass remains deferred to the separate QA round

---

# KEY INTELLIGENCE FILES (all in data/intelligence/)

| File | Rows | Key Columns | Freshness |
|------|------|-------------|-----------|
| participant_intelligence.csv | 2581 | Market_Regime, Smart_Money_Score, conviction | 2026-07-01 |
| sector_rotation_intelligence.csv | 27 | sector-rotation-1.1, leadership, breadth, date_alignment | 2026-08-20 |
| bull_run_probability.csv | 2441 | bull_run_score, label, 4 component scores | 2026-07-01 |
| bull_run_watchlist.csv | 225 | EMERGING symbols sorted by score | 2026-07-01 |
| technical_indicators.csv | 2718 | 52W H/L, 20/50/200 DMA, RSI, MACD, ATR, BB, OBV, ADX, trend_signal | 2026-07-01 |
| fno_intelligence.csv | 211 | futures_oi, oi_signal, oi_1d, oi_5d | 2026-07-01 |
| trade_conviction_scores.csv | 2406 | conviction_score, action (STRONG_BUY..EXIT) | 2026-07-01 |
| institutional_deal_signals.csv | 361 | inst_net_value_cr, deal_signal | 2026-07-01 |
| corporate_confidence_scores.csv | 1111 | confidence_score_12m, confidence_label | 2026-07-01 |
| ml_scores_combined.csv | 2441 | ml_bull_run_score, accumulation_score | 2026-07-01 |

---

# KNOWN ISSUES + TECHNICAL DEBT

| Issue | Severity | Note |
|-------|----------|------|
| ~~ADANIPORTS -> AEROSPACE misclassification~~ | -- | FIXED 2026-06-30, verified live 2026-07-19 |
| Cash flows gap: 2026-02-19 | Low | Not a code bug (re-diagnosed 2026-07-19) -- nselib itself returns a clean FileNotFoundError for this date, NSE's own cat_turnover archive appears to genuinely lack the file though equity bhavcopy exists. Engine already skips it silently and correctly. Permanent 1-day gap. |
| Groq free tier: 100k tokens/day | Medium | Chat heavy queries exhaust daily budget; upgrade or cache tool results |
| Shareholding pre-2024 quarters | Low | NSE XBRL archive has no FII/DII before 2024 |
| Major banks missing from XBRL results | Low | HDFCBANK/ICICIBANK/SBIN use different schema |
| stub engines in engines/intelligence/ | Low | v2 stubs, marked for removal |

---

# PLATFORM RUNTIME

- Backend: `py -3.11 -m uvicorn backend.main:app --port 8001 --reload`
- Frontend: `npm run dev` in `frontend/` (http://localhost:5173)
- Startup script: `./start.ps1` (detached background processes, idempotent)
- Stop script: `./stop.ps1` (kills ports 8001 + 5173)
- Telegram bot: live (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` in .env)
- Auth: disabled by default; enable via `POST /api/auth/setup` or Admin -> Auth Config

## VEDA-MARKET-INSTITUTIONAL-FLOW-HARDENING-001 — 2026-08-21

The existing participant layer is operational with bounded conditions. F&O
participant history is complete for its observed dates through 2026-08-19;
cash category history is available through 2026-08-18 with explicit
null/partial coverage. The additive institutional contract is provider-local
and preserves the legacy participant endpoint. Options and cash-vs-
derivatives comparisons are not supported without an independently governed
source/normalization method. Focused and full FII regression, VEDA validation,
live HTTP/provider and local performance checks passed. No ML, prediction,
EMP, RAG, astrology or VEDA data migration is part of this activity.

---

# GOVERNANCE

- CHANGELOG: docs/governance/CHANGELOG.md (v4.72.7 is latest; entries before
  v4.43 archived to docs/governance/CHANGELOG_ARCHIVE.md, 2026-07-19, to keep
  the active file small for session/token budget)
- Module Registry: docs/governance/MODULE_REGISTRY.md
- Guardrails: docs/governance/GUARDRAILS.md (55 rules)
- ADRs: docs/decisions/ (ADR-001 to ADR-024; next = ADR-025)
- Session logs: chat history/ (module-wise append files)
- Memory: C:\Users\hp\.claude\projects\D--Projects-fii-dii-sector-intelligence\memory\

## VEDA-CALC-SOURCE-RX-001 — 2026-08-18

- Status: `PASS_WITH_CONDITION`.
- BPHS Ch.66-69 source resolution found an eight-reference-point, contributor-specific Ashtakavarga contract and reduction scope that the current target-only BAV helper cannot represent. BAV/SAV remain `IMPLEMENTED_UNVALIDATED` / research-only; no production logic changed.
- D20 category starts match the inspected BPHS route; complete destination-sign mapping remains unresolved and interpretation remains `NOT_VALIDATED`.
- No prediction, ML, PRED-M4, RAG, Approved Core, empirical or raw ADB state changed. Evidence: `docs/current-state/calc-source-rx-001/`.
- `VEDA-CALC-ASHTAKAVARGA-DECISION-001` completed with `PASS_WITH_CONDITION`: the independent source evaluator covered all 768 governed source cells and compared 96 deterministic synthetic charts. It found 268 numeric/self-policy mismatches among 595 physically comparable cells and zero exact SAV matches. Decision: `ASHTAKAVARGA_REMEDIATION_SPEC_READY`; the future remediation is separately authorized but not started, and production, prediction, ML, RAG, D20 and Approved Core remain unchanged. Evidence is in `docs/current-state/calc-ashtakavarga-decision-001/`.
- `VEDA-EVIDENCE-OGDB-SUBCOHORT-RX-001` completed with `PASS_WITH_CONDITION`: official OGDB counts and source-family lineage were reconciled against the existing outcome-free 1,000-record pilot. LERRCP and Müller/AFD are potentially useful upstream families, but the local pilot lacks family labels, documentary source chains and a canonical ADB overlap map. Decision: `OGDB_SOURCE_DIVERSITY_USEFUL_BUT_SCALE_LIMITED`; no empirical frame was created, and no POSITION_END lookup, astrology, scoring, ML, prediction, RAG, production, Approved Core or raw-data change occurred. Evidence is in `docs/current-state/evidence-ogdb-subcohort-rx-001/`.
- `VEDA-MUHURTA-MVP-SOURCE-SEMANTICS-HARDENING-001` completed with `MUHURTA_MVP_SOURCE_SEMANTICS_PARTIAL`: the source-witness chain now records direct Bṛhat Saṃhitā light-Nakshatra values and narrow Business Karaṇa trade/establishment values. Activity-specific Tithi semantics, Education Karaṇa semantics, Vara/Yoga and personal Bala remain partial; Business and Education V3 contracts remain non-production and no engine handoff was created. V1/V2 hashes, P032 calculation, RAG, prediction, ML, and Approved Core (`17`) remain unchanged. Evidence is in `docs/current-state/muhurta-mvp-source-semantics-hardening-001/`.
## VEDA market Theme Intelligence (2026-08-21)

`VEDA-MARKET-THEME-INTELLIGENCE-001` is operational with conditions. FII-DII
now owns a governed read-only Theme contract at `/api/themes/governed` using a
bounded 15-theme registry, deterministic current membership from existing
classification/tagging evidence, equal-weight 1D/3D/5D/10D/20D performance,
coverage-aware breadth and cautious leadership states. VEDA exposes the formal
`market.theme.intelligence` capability through the existing
`veda-market-intelligence` provider; it does not calculate Theme data.

The legacy Phase-E `/api/themes` route and 50-theme scorer remain unchanged for
compatibility. Current membership is not historical membership, Theme-level
FII/DII attribution is not claimed, and persistence remains
`INSUFFICIENT_HISTORY` until governed multi-date Theme history exists. No
Corporate, Fundamentals, prediction, ML, RAG or EMP state changed. Evidence is
in `docs/current-state/veda-market-theme-intelligence-001/`.

`VEDA-MARKET-THEME-COLD-START-PERFORMANCE-RX1-001` is operational with
conditions. The request path now loads validated local membership and bounded
price-projection artifacts instead of reading 2,106 full Parquet histories on
the first Theme request. Source fingerprints, artifact hashes, and the stock
history manifest preserve membership invalidation and price freshness. The
canonical preparation command is `py -3.11
scripts/build_governed_theme_snapshot.py --write-cache`. Theme semantics and
all current-membership survivorship limitations are unchanged. Evidence is in
`docs/current-state/veda-market-theme-cold-start-performance-rx1-001/`.

## VEDA-MARKET-PORTFOLIO-INTELLIGENCE-REBASELINE-001 — 2026-08-21

The existing Phase-20 Portfolio engine is now projected through the governed
read-only `/api/portfolio/governed` contract and consumed by VEDA's
authenticated `market.portfolio.intelligence` capability. Position valuation,
sector exposure, many-to-many Theme overlap, provider evidence, freshness and
limitations are explicit. Existing risk artifacts are reused; an empty local
portfolio reports unavailable risk rather than fabricated zeros. Theme history
is deferred, F&O freshness remains source-conditioned through 2026-08-19,
intraday remains unready, and formal multi-user portfolio persistence remains a
future dependency. No trade execution, broker mutation, ML, prediction, RAG,
EMP, Jyotish, Theme-history or BEBOS state changed. Evidence is in
`docs/current-state/veda-market-portfolio-intelligence-rebaseline-001/`.
