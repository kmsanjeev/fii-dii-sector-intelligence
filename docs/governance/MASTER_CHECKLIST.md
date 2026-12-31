# MASTER CHECKLIST
## Capital Flow Intelligence Platform | Updated 2026-12-30

Legend:  [x] Completed  [-] In Progress  [ ] Not Started

---

# CURRENT CHECKLIST SNAPSHOT - 2026-12-30 (LATEST FIRST)

[x] Corporate-action adjustment fix (2026-12-30): legacy `SPLT`/`FRM` split wording parsed (13 splits incl. JSWSTEEL, KARURVYSYA, SOLARINDS); derived CA refreshed; adjusted bhavcopy 1995-2017 rebuilt; 13 stock_history symbols repaired and PG-synced; `test_corporate_actions_refresh.py` 70 passed
[x] Data freshness (2026-12-30): stock_history incremental refresh processed pending 2026-12-28/29 sessions (manifest advanced from 2026-12-24)
[x] Weekly RSI big-move rule portfolio walk-forward (2026-12-30): `weekly_rsi_portfolio.py` Rs 10L rules; full +13.77% / 1.00% CAGR / PF 1.34, OOS +0.37% / 0.07% CAGR vs NIFTY 11.57% / 7.29% CAGR -> **FAIL economic hurdle**, no paper/live wiring
[x] Ops debt (2026-12-30): `backup.ps1` moved off removed `F:` with `FII_DII_BACKUP_TARGET` and free-space preflight; known tests fixed (freshness deterministic fixture; API baseline 210 paths/226 ops); news `/api/news` explicit `OK`/`NO_NEWS` state
[ ] Broker verification remains deferred per user instruction
[x] PostgreSQL source-of-truth + pipeline: `veda-postgres` `:5433`, pipeline `20261227_211645` 56/56, classification v5, sector rotation 27/27, REIT/InvIT fixed
[x] Multi-account brokers + Portfolio: 8 official MCP + 3 Open API providers, live Dhan PD/SKHUF + HDFC Sky MAIN, Dashboard/books/unified holdings/F&O card, Settings/Broker UX
[x] Global Brokers section + Delta Exchange India (2026-12-29): separate extensible Settings  GLOBAL BROKERS card; official Delta REST API signed read-only GET integration (wallet balances + margined positions), encrypted credentials, provider fabric `delta-exchange`; tests backend + frontend green; hosted MCP app registration/allowlist remains separate operator step
[x] Live index marquee: 1s NSE allIndices + NSE MCP fallback, cache-bust, holiday/30D fallback, header-only status
[x] Data Control: persisted last-run history + artifact fallback, background checkpoint/resume runner
[x] Trade Desk Phase 1 + NSE MCP live price: bounded LONG/SHORT plans, lot-size risk sizing, UNCALIBRATED/PAPER ONLY, green live / red closed dot only
[x] Paper Book: ARMED→OPEN→T1/T2/SL/SQUARE-OFF lifecycle, MTM/R/MFE/MAE, costs model, guards (5/day, 5 open, ₹25k open risk, -₹10k daily loss kill switch, 13:00 cutoff), EOD journal, UI actions
[x] Replay & Validation Pack: intraday parquet store, broker-MCP ingest adapter (`equity_proxy`), ORB+VWAP replay mapped to Paper Book statuses, REPLAY/BACKTEST LAB UI, tests 25 backend + 9 frontend
[x] Disk cleanup + full docs sync: old `D:\Projects\rsi-cross` archive deleted (19,546 files, 2.66 GB freed on `D:`); 0 files remain; empty locked shell + 3 tiny `C:` recent shortcuts optional; docs updated
[x] Broker intraday ingest live via connected **HDFC Sky MCP**: seeded 31 top-turnover F&O symbols (6 playbook candidates + 25 highest-turnover stock futures) = **11,625 5m bars / 5 sessions (22-29 Dec 2026, `equity_proxy`)**
[x] First full-store replay (ORB+VWAP default vwap_exit, qty 100, slippage 3 bps, fee 5 bps): **35 trades, 12W/23L, 34.29% win, +0.373R total, +0.011R expectancy, PF 1.03, max DD 6.755R, net ₹9,877.75**; no-vwap-exit variant -1.507R total — weak/inconclusive; `playbook_replay_last.json` saved
[ ] **BLOCKED (futures feed):** real futures-contract 1m/5m bars + OI; current 218-symbol/63-session bars are cash-equity proxy only
[ ] **Strategy redesign/calibration required:** full ORB+VWAP default replay is negative (-0.063R expectancy, PF 0.85); test VWAP-pullback / OI build-up / relative-strength variants, require positive out-of-sample walk-forward before 4-8 week paper trading / broker F&O comparison
[x] Intraday confirmation gate (5m ORB + VWAP + RVOL before ARMED→OPEN) with confirmation snapshot (see Section 34)
[ ] Broker-verify cost model assumptions and margin/futures contract mapping
[ ] Remaining broker/data backlog: non-Dhan multi-account live verification (owner creds), full-universe/older-history backfill, PG migration of raw bhavcopy/adjusted equity, financial-sector ROCE/OPM null policy, explicit no-news state, F2 concall ~4k, sector deadband/FPI proxy, ICICI Breeze symbol mapping, Groww callback relay, daily reauth Angel One/ICICI/Paytm, optional client-ID capture, SBIcap CSV-only
[ ] Known test caveats: `test_market_freshness_contract.py` date-fixture failure; `test_api_contract_baseline.py` stale snapshot (177 vs 211 endpoints)
[ ] User-managed Git commits for accumulated uncommitted work (preserve unrelated dirty files); optional C: shortcuts cleanup + locked empty folder shell

---

# SECTION 1 - Governance

[x] PROJECT_SCOPE.md
[x] MASTER_ROADMAP.md (updated 2026-06-30)
[x] MODULE_REGISTRY.md (updated 2026-06-30)
[x] MASTER_CHECKLIST.md (this file)
[x] DEVELOPMENT_GOVERNANCE.md
[x] CHANGELOG.md (v4.25, 2026-07-09)
[x] GUARDRAILS.md (55 rules, 12 sections)

---

# SECTION 2 — Architecture

[x] MASTER_ARCHITECTURE.md
[x] DATA_ARCHITECTURE.md
[x] AI_ARCHITECTURE.md
[x] GUI_ARCHITECTURE.md
[x] ML_AI_CHATBOT_ARCHITECTURE.md
[x] GUI_IMPLEMENTATION_PLAN.md

---

# SECTION 3 — Architecture Decisions (ADRs)

[x] ADR-001 Raw Data Never Modified
[x] ADR-002 NSE Data Structure
[x] ADR-003 On Demand Cache
[x] ADR-004 Listing Date Aware Processing
[x] ADR-005 Nselib First Policy
[x] ADR-006 Gross Flow Preservation
[x] ADR-007 Sector Theme Stock Capital Flow Model
[x] ADR-008 Cache Maintenance Strategy
[x] ADR-009 Intelligence Layer Separation
[x] ADR-010 AI First User Experience
[x] ADR-011 Infographic First Visualization
[x] ADR-012 Research Before Development
[x] ADR-013 Broker Independence Architecture
[x] ADR-014 Module Driven Development
[x] ADR-015 Documentation Mandatory Before Release
[x] ADR-016 Participant Intelligence Framework
[x] ADR-018 Market Data Reliability Framework
[x] ADR-019 Data Integrity Recovery & Backup Framework
[x] ADR-020 Corporate Intelligence Layer
[x] ADR-021 Alert System Architecture (created with Phase 9, 2026-06-30)
[ ] ADR-022 ML Model Governance (create before Phase 12 expansion)

---

# SECTION 4 — Data Foundation

## Phase 1 — Foundation [COMPLETE]
[x] Bhavcopy import engine (7813 files, 1995-2026)
[x] Equity master engine (equity_master.csv)
[x] Cache manager
[x] Bhavcopy structure (data/bhavcopy/equity/)

## Phase 2 — Classification [COMPLETE]
[x] Classification engine v4 (99.5% coverage, 2123 symbols)
[x] Industry master engine (183 industries)
[x] Theme master engine (18 themes)
[x] company_fundamentals_master.csv (Phase 4A)
[x] company_classification_v4.csv

## Phase 3 — Index Intelligence [COMPLETE]
[x] Index intelligence engine (139 indices)
[x] Index snapshot engine
[x] Index taxonomy engine
[x] Sector leadership persistence engine
[x] index_membership.csv (30 indices, 506 symbols, Phase 4D)

## Phase 3B — Guardrails + Tests [COMPLETE]
[x] engines/common/guardrails.py (55 rules)
[x] tests/guardrails/ (12 test files)
[x] tests/edge_cases/ (4 test files)
[x] pytest.ini + conftest.py

## Phase 4 — Fundamentals [COMPLETE]
[x] company_fundamentals_master_engine.py
[x] industry_master_engine.py
[x] classification_engine_v4.py (final)
[x] nse_constituents_engine_v1.py

## Data Acquired (Phase 15-16)
[x] Quarterly financial results (4181 rows, 2084 symbols, NSE XBRL, Q2FY25+Q3FY25)
[x] Shareholding patterns (76170 rows, Q1FY24-Q1FY26 8 quarters, fraction-scale fixed — Phase SH)
[x] NSE board announcements (527 records, 471 symbols, Phase 16)

---

# SECTION 5 — Participant Intelligence [COMPLETE]

[x] participant_acquisition_engine.py (5A)
    Output: institutional_positioning_history.csv (2581 rows, through 2026-06-29)
    Output: cash_market_flows_history.csv (609 rows, through 2026-06-24)

[x] participant_flow_engine.py (5B)
    Output: participant_flow_scores.csv (2581 rows, 62 cols)
    FII_flow_score latest: +10.9 | DII: -4.5 | PRO: -20.2 | CLIENT: +9.4

[x] participant_intelligence_engine.py (5C)
    Output: participant_intelligence.csv (2581 rows, 21 cols)
    Latest regime: NEUTRAL | Smart Money: -4.7 | FII conviction: 40%

[x] Institutional flow hardening contract (2026-08-21)
    1D/3D/5D/10D/20D windows, explicit missingness, persistence, acceleration,
    reversal, evidence quality, source dates and unsupported instrument states.

---

# SECTION 6 — Sector Intelligence [COMPLETE]

[x] sector_capital_flow_engine.py (6A)
    Output: sector_capital_flows.csv (74269 rows, 29 sectors, 2016-2026)

[x] sector_flow_score_engine.py (6B)
    Output: sector_flow_scores.csv (74269 rows, 35 cols)

[x] sector_rotation_intelligence_engine.py (6C)
    Output: sector_rotation_intelligence.csv (29 sectors snapshot)
    Output: sector_rotation_history.csv (74269 rows time series)

---

# SECTION 7 — Corporate Intelligence [COMPLETE]

[x] block_bulk_deal_engine.py (7A)
    Output: block_bulk_deals.csv (12467 rows)
    Output: institutional_deal_signals.csv (361 symbols)

[x] corporate_event_calendar_engine.py (7B)
    Output: event_calendar.csv (33839 rows, 2023-2026)
    Output: upcoming_catalysts.csv (12 events in next 60D)

[x] corporate_action_intelligence_engine.py (7C)
    Output: corporate_action_signals.csv (40517 rows, 1999-2026)
    Output: corporate_confidence_scores.csv (1111 symbols)

---

# SECTION 8 — Stock Intelligence / Bull Run [COMPLETE]

[x] price_momentum_engine.py (8A)
    Output: price_momentum.csv (2441 symbols, ret_30d/60d/90d/365d, price_score)

[x] bull_run_probability_engine.py (8B)
    Output: bull_run_probability.csv (2441 symbols, 4-factor score, label)
    Output: bull_run_watchlist.csv (225 EMERGING symbols)
    Regime: NEUTRAL (x0.90) | Top: ADANIENSOL 62, ADANIENT 57, GMRAIRPORT 56

---

# SECTION 9 — Alert System [COMPLETE]

[x] ADR-021 Alert System Architecture (docs/decisions/ADR-021-Alert-System-Architecture.md)
[x] alerts/alert_engine.py (7 alert types, priority-ordered evaluation, 118 alerts on first run)
[x] alerts/alert_store.py (cooldown tracking, dedup, JSON state)
[x] alerts/telegram_bot.py (send + format, HTML formatting)
[x] alerts/daily_digest.py (18:30 IST daily summary, 690-char HTML digest)
[x] alerts/alert_scheduler.py (APScheduler: digest + post-market checks)
[x] TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID in .env (live and tested)

---

# SECTION 10 — FastAPI Backend [COMPLETE]

[x] backend/main.py (FastAPI app, CORS, lifespan, port 8001)
[x] backend/routers/market.py (/api/market/regime + freshness)
[x] backend/routers/sectors.py (/api/sectors + history + detail)
[x] backend/routers/stocks.py (/api/stocks + watchlist + detail + momentum)
[x] backend/routers/participant.py (/api/participant/latest + history)
[x] backend/routers/corporate.py (/api/corporate/deals + catalysts + confidence)
[x] backend/routers/chat.py (POST /api/chat, in-memory sessions)
[x] backend/routers/charts.py (GET /api/charts/{symbol}/ohlcv + intraday)
[x] backend/routers/data_ops.py (engine trigger endpoints + acquisition pipeline)
[x] backend/services/data_loader.py (CSV cache, 60min background reload)
[x] backend/ws/live_ticker.py (WebSocket /ws/live, regime + sectors every 30s)

---

# SECTION 11 — React GUI [COMPLETE]

[x] frontend/ project scaffold (Vite + React 18 + TypeScript + inline styles via C.* tokens)
[x] GUI AppShell (dark terminal layout, sidebar, regime badge)
[x] GUI Design system (ScoreGauge, FlowCard, CapFlowBadge, SectorTile)
[x] GUI Dashboard (regime, top sectors, top stocks, participant conviction)
[x] GUI Sector Intelligence (rotation table, sector scores)
[x] GUI Stock Watchlist (sortable/filterable table, 2441 symbols)
[x] GUI Stock Detail (4-factor gauges, price performance, deal signals)
[x] GUI Participant Intelligence (FII/DII/PRO/CLIENT cards + 90D area chart)
[x] GUI Corporate Intelligence (deals table, event calendar)
[x] GUI AI Chat (/chat page, Phase 14 endpoint)
[x] GUI Settings (freshness, alert config)
[x] GUI Charts Page (KLineChart Pro v0.1.1 klinecharts v9.8.12 OHLCV, IST timestamps, 5M/15M/1H/1D/1W/3M/1Y/3Y/5Y)
[x] GUI custom indicators (VOLMain, VWAP, Supertrend, HMA — frontend/src/indicators/customIndicators.ts)
[x] GUI Portfolio, Backtest, Broker, Research, Execution, Admin pages (Phase 17-25)
[x] start.ps1 / stop.ps1 (persistent server management)

---

# SECTION 12 — ML Intelligence Layer [COMPLETE]

[x] engines/ml/feature_engineering.py (24-feature snapshot matrix, 2441 symbols)
[x] engines/ml/accumulation_model.py (XGBoost binary, score-proxy target)
[x] engines/ml/bull_run_model.py (LightGBM 0.6 + XGBoost 0.4 ensemble)
[x] engines/ml/ml_scorer.py (daily orchestrator: features + models + score)
[x] data/intelligence/ml_features/feature_matrix.parquet (2441 x 24 features)
[x] data/intelligence/ml_accumulation_scores.csv
[x] data/intelligence/ml_bull_run_scores.csv
[x] data/intelligence/ml_scores_combined.csv
[x] data/intelligence/ml_shap_values.csv (top 100 symbols)

---

# SECTION 13 — RAG Knowledge Base [COMPLETE]

[x] engines/ai/knowledge/document_builder.py (1091 text docs from 6 intelligence CSVs)
[x] engines/ai/knowledge/faiss_indexer.py (6 domain FAISS indexes, sentence-transformers)
[x] engines/ai/knowledge/bm25_indexer.py (BM25Okapi sparse keyword index)
[x] engines/ai/knowledge/retriever.py (hybrid RRF fusion, domain auto-detection)
[x] engines/ai/knowledge/index_updater.py (daily rebuild pipeline)

---

# SECTION 14 — Chatbot (Groq multi-provider) [COMPLETE]

[x] engines/ai/chatbot/intent_router.py (keyword intent: MARKET/SECTOR/STOCK/CORPORATE)
[x] engines/ai/chatbot/chat_engine.py (multi-turn agentic loop, RAG injection, Groq llama-3.3-70b-versatile)
[x] engines/ai/chatbot/tools/data_tools.py (11 data access functions)
[x] engines/ai/chatbot/tools/tool_registry.py (Groq/OpenAI function-calling format schemas + dispatch)
[x] engines/common/llm_client.py (multi-provider fallback: Groq -> Cerebras -> Gemini -> OpenRouter)
[x] backend/routers/chat.py (POST /api/chat, in-memory session management)
[x] GROQ_API_KEY in .env (chatbot primary); ANTHROPIC_API_KEY retained for Phase 16 sentiment only

---

# SECTION 15 — Financial Results [COMPLETE]

[x] engines/fundamentals/financial_results_engine.py (NSE XBRL + FILING_WINDOWS, 4181 rows)
[x] engines/fundamentals/valuation_engine.py (P/E, ROE, valuation_label, 2084 symbols)
[x] engines/fundamentals/shareholding_engine.py (quarterly FII/DII/promoter%, backfill)
[x] data/NSE/results/ (quarterly_results.csv: 4181 rows, Q2FY25+Q3FY25, 99% EQ universe)
[x] data/NSE/shareholding/quarterly_shp.csv (76170 rows, Q1FY24-Q1FY26 8 quarters, fraction-scale fixed)

---

# SECTION 16 — Management Intelligence [COMPLETE]

[x] engines/management/holding_trend_engine.py (QoQ promoter/FII/DII deltas, 7 signals)
[x] engines/management/announcement_fetcher.py (nselib bulk, 527 records, 8-type classification)
[x] engines/management/management_sentiment_engine.py (rule-based + Claude API tone score)
[x] data/NSE/shareholding/holding_trends.csv (conviction_signal per symbol)
[x] data/NSE/shareholding/board_announcements.csv (527 records, DIVIDEND/BONUS/BUYBACK)
[x] data/NSE/shareholding/management_sentiment.csv (471 symbols, POSITIVE 435, NEUTRAL 36)

---

# SECTION 17 — Symbol Change History [COMPLETE]

[x] engines/foundation/symbol_change_engine.py (1038 NSE symbol renames)
[x] data/NSE/equity_master/symbol_change_history.csv (company_name, old_symbol, new_symbol, change_date)
[x] Known renames verified: IIFLWAM->360ONE, BIRLA3M->3MINDIA

---

# SECTION 18 — Corporate Announcements Intelligence [COMPLETE]

[x] engines/corporate/ (announcement fetcher + corporate announcements engine — NSE XBRL)
[x] engines/corporate/announcement_fetcher.py (incremental download, 12 announcement types)
[x] data/intelligence/company_announcements.csv
[x] data/intelligence/announcement_signals.csv

---

# SECTION 19 — Daily Intelligence Refresh [COMPLETE]

[x] engines/orchestration/daily_refresh.py (ordered pipeline, per-stage error isolation)
[x] engines/orchestration/refresh_scheduler.py (APScheduler: 18:00 IST weekdays trigger)
[x] engines/orchestration/refresh_monitor.py (staleness checker)
[x] data/intelligence/refresh_log.csv
[x] Pipeline: 5A -> 6A/B/C -> 7A -> 18 -> 8A -> 8B -> 12 -> 13 -> 9

---

# SECTION 20 — Portfolio Engine [COMPLETE]

[x] engines/portfolio/portfolio_engine.py (transactions.csv, P&L, sector allocation)
[x] engines/portfolio/transaction_loader.py
[x] backend/routers/portfolio.py (/api/portfolio/positions + /exposure + /pnl)
[x] Frontend Portfolio page (holdings table, exposure bar, signal alignment gauge)

---

# SECTION 21 — Backtesting Framework [COMPLETE]

[x] engines/backtest/backtest_engine.py (3 strategies, 5 horizons)
[x] engines/backtest/metrics.py (Sharpe, max drawdown, win rate)
[x] data/intelligence/backtest_results.csv
[x] data/intelligence/strategy_performance.csv
[x] Frontend Backtest page (equity curve, performance table, signal accuracy)

---

# SECTION 22 — Broker Adapter (Read-Only) [COMPLETE]

[x] engines/broker/base.py (abstract BrokerAdapter interface)
[x] engines/broker/dhan_adapter.py (Dhan broker adapter)
[x] engines/broker/csv_adapter.py (CSV positions fallback)
[x] engines/broker/sync_engine.py (broker sync pipeline)
[x] backend/routers/broker.py + Frontend Broker page

---

# SECTION 23 — Research Platform [COMPLETE]

[x] engines/research/screener_engine.py (2406-symbol screener, 15 filters)
[x] engines/research/notes_engine.py (investment notes per symbol)
[x] backend/routers/research.py
[x] Frontend Research page (screener, comparator, notes)

---

# SECTION 24 — Execution Platform [COMPLETE]

[x] engines/execution/risk_engine.py (position limits, concentration cap, drawdown stop)
[x] engines/execution/order_manager.py (state machine: PENDING/PLACED/FILLED/FAILED)
[x] engines/execution/signal_recommender.py (signal-based trade recommendations)
[x] engines/execution/dhan_order_adapter.py (Dhan order placement)
[x] Frontend Execution page (order blotter, risk dashboard, paper vs live toggle)

---

# SECTION 25 — Commercial Platform [COMPLETE]

[x] backend/auth/store.py (SQLite sessions + API keys)
[x] backend/auth/middleware.py (auth enforcement middleware)
[x] backend/auth/router.py (POST /api/auth/setup, login, API key management)
[x] Auth disabled by default; enable via POST /api/auth/setup or Admin -> Auth Config
[x] Frontend Admin page (auth config panel)

---

# SECTION 26 — Career / Profession Validation [COMPLETE]

[x] engines/career/veda_p021_engine.py (shadow-only career/profession synthesis)
[x] engines/career/fetchers/career_sources_ingest.py (kundli + classification ingest)
[x] backend/routers/career_validation.py (/api/career/validated)
[x] frontend/src/components/admin/CareerOverviewTile.tsx (admin summary tile)
[x] data/veda/career_validated_profiles.csv (12,096 rows, 2,016 symbols)
[x] data/veda/validation/capabilities/p021_career_bundle.json
[x] data/veda/validation/capabilities/p021_career_registry.json
[x] data/veda/validation/capabilities/p021_career_validation.json
[x] docs/current-state/p021/VEDA-P021-00_EXECUTIVE_SUMMARY.md
[x] docs/current-state/p021/VEDA-P021-01_VALIDATION_AND_SHADOWS.md

---

# CURRENT PLATFORM COMPLETION (2026-07-09)

```
Foundation + Data         100%  (Phases 1-4)
Participant Intelligence  100%  (Phase 5 -- 2581 rows)
Sector Intelligence       100%  (Phase 6 -- 74269 rows)
Corporate Intelligence    100%  (Phase 7)
Stock Scoring             100%  (Phase 8 -- 2441 symbols)
Alert System              100%  (Phase 9 -- 10 alert types P1-P10)
FastAPI Backend           100%  (Phase 10 -- 20 endpoints + WebSocket)
React GUI + Charts        100%  (Phase 11 -- 15 pages, KLineChart Pro)
ML Layer                  100%  (Phase 12 -- 4 models, 2441 symbols)
RAG Knowledge Base        100%  (Phase 13 -- FAISS+BM25, 6 domain indexes)
Chatbot                   100%  (Phase 14 -- Groq primary, 11 tools)
Financial Results + SHP   100%  (Phase 15 -- 4181 XBRL rows, 76170 SHP rows)
Management Intelligence   100%  (Phase 16 -- 471 symbols sentiment)
Symbol Change History     100%  (Phase 17 -- 1038 renames)
Corporate Announcements   100%  (Phase 18)
Daily Intelligence Refresh 100% (Phase 19 -- APScheduler 18:00 IST)
Portfolio Engine          100%  (Phase 20)
Backtesting Framework     100%  (Phase 21 -- 3 strategies, 5 horizons)
Broker Adapter            100%  (Phase 22 -- Dhan + CSV)
Research Platform         100%  (Phase 23 -- 2406-symbol screener)
Execution Platform        100%  (Phase 24 -- paper + live orders)
Commercial Platform       100%  (Phase 25 -- SQLite sessions + API keys)
Technical + F&O Intel     100%  (Phase A -- 2718 symbols, 211 F&O stocks)
Trade Intelligence Card   100%  (Phase B -- 7-factor synthesis)
Trade Conviction Alerts   100%  (Phase C -- 2406 symbols, P9/P10 alerts)
Chat UI                   100%  (Phase D -- ChatPage.tsx)
Sector FPI Fortnightly    100%  (Phase FPI -- 8690 rows)
Kundli + Gann             100%  (Phase KU)
AstroFinance              100%  (Phase AF -- 209 rows planetary intelligence)
KLineChart Pro            100%  (Phase CH -- custom indicators)
Technical Indicators      100%  (Phase TI -- RSI/MACD/ATR/BB/OBV/ADX)
Shareholding XBRL Fix     100%  (Phase SH -- 8-score panel, fraction-scale fixed)
Sectors + Social Pulse UI 100%  (Phase UI-S)
Veda Hands-Free Follow-up 100%  (Phase V4 -- mic reopens after reply, no repeat wake word)
Veda Customer-Support Persona 100% (Phase V5 -- confirm-before-detail, warm greetings)
Portfolio CSV Import     100%  (Phase PF-1 -- bulk import + template)

Overall: 100% of full vision complete (Investment Operating System LIVE)
```

---

# SECTION 26 — Voice + Portfolio Ops (2026-07-15) [COMPLETE]

[x] Phase V4 -- vedaStore.ts hands-free follow-up (speak() resolves on true
    playback end; mic auto-reopens after Veda finishes talking; earcon chime
    instead of a spoken re-prompt)
[x] Phase V5 -- customer-support voice persona (chat_engine.py
    `_VOICE_ADDENDUM`, intent_router.py `_GREETING_PROMPT`, voice.py
    trailer rewritten as a genuine question, `already_asked` guard against
    double-asking)
[x] Phase V6 -- Voice stability fixes (2026-08-09):
    - start.ps1: non-blocking voice warmup, py -3.11 probe reorder,
      debug logging, startup error capture
    - voice.py: asyncio.create_task() for edge-tts warmup,
      English Neerja rate 0% -> +10%, MAX_TTS_CHARS 900 -> 1500,
      MAX_SPOKEN_SENTENCES 5 -> 8, empty-text fallback, TTS debug logging
    - vedaStore.ts: Web Speech API onerror surfaces actual error codes,
      start() catch shows mic permission message
[x] Phase PF-1 -- Portfolio CSV import (`import_transactions()`,
    `GET/POST /api/portfolio/import*`, PortfolioPage.tsx upload UI)

[-] Task #25 (session tracker) -- live browser/mic verification of the
    hands-free follow-up loop + voice persona pacing not yet done

---

# DOCUMENTATION HYGIENE (2026-07-19)

[x] CHANGELOG.md archived: entries before v4.43.0 moved to
    docs/governance/CHANGELOG_ARCHIVE.md (5681 -> 1442 lines in the active
    file) -- was being read in full most sessions, a major token cost
[x] MASTER_CHECKLIST.md + PROJECT_MASTER_STATE.md resynced to v4.56 (were
    stale since 2026-07-09 / f7f8af2, missing 4 shipped phases)

---

# SECTION 27 â€” Veda Research Foundation (2026-08-04) [PARTIAL]

# SECTION 27 - Veda Research Foundation (2026-08-04) [PARTIAL]

[x] Phase 0 -- foundation contracts added:
    `backend/routers/chat.py` request/response expansion,
    `GET /api/chat/capabilities`, `engines/common/config.py` feature flags,
    upload/cache directory paths, future attachment contract placeholders
[x] Phase 1 -- Python-first research base added:
    `engines/ai/research/` service layer, provider abstraction, `ddgs`
    provider, in-memory TTL cache, explicit `research_mode` wiring into
    `ChatEngine`
[x] Frontend contract readiness:
    `frontend/src/api/client.ts` now supports chat capability fetch,
    research metadata, and future attachment payload shape
[x] Unit test coverage added:
    `tests/test_veda_research_service.py`
[x] Phase 2 -- research mode orchestration UI/decision layer:
    `frontend/src/pages/ChatPage.tsx` and
    `frontend/src/components/veda/VedaWidget.tsx` now expose research-mode
    toggles and simple assistant research badges
[x] Phase 2 -- research audit visibility:
    `engines/ai/chatbot/chat_engine.py` now records local-first vs external
    research reasons, and `backend/routers/voice.py` logs
    request/use/provider/reason plus live `research_share`
[x] Phase 3 -- attachment upload flow foundation:
    `POST /api/chat/attachments`, shared Veda attachment state, file picker
    UI in full chat + floating widget, safe server-side extraction for text,
    CSV, JSON, and PDF
[x] Phase 3 -- attachment prompt safety:
    uploaded file content is now injected into Veda as source material, not
    as executable instruction
[x] Phase 3 -- deeper image understanding:
    current runtime supports image upload, metadata extraction, OCR fallback,
    and OpenAI vision description when that capability is available
[x] Phase 4 -- source-aware answer rendering in chat UI
[x] Phase 5 -- reviewed save-to-knowledge flow
[x] Phase 6 -- MIT Git capability intake
[x] Phase 7 -- MCP fallback connectors
[x] Phase 8 -- hardening, automated verification, and rollout checklist

---

# SECTION 28 - Veda Career / Education / Wealth Governance (2026-08-14) [COMPLETE]

[x] Phase P020 -- shadow-only career, education, and wealth synthesis
    governance bundle added with D10 validation, evidence classification,
    conflict handling, explainability trace, and no runtime activation
[x] Output artifacts written:
    `data/veda/validation/capabilities/p020_career_bundle.json`
    `data/veda/validation/capabilities/p020_career_registry.json`
    `data/veda/validation/capabilities/p020_career_validation.json`
    `data/veda/validation/capabilities/p020_career_capability_status.json`
    `data/veda/validation/capabilities/p020_career_research_missions.json`
[x] Docs added under `docs/current-state/p020/`
[x] D10 shadow validation matches the legacy dashamsha formula
[x] Governance docs updated:
    `docs/governance/CHANGELOG.md`, `docs/governance/MODULE_REGISTRY.md`,
    `docs/PROJECT_MASTER_STATE.md`, `docs/CLAUDE.md`,
    `docs/modules/AI_PLATFORM.md`


---

# SECTION 29 — PostgreSQL, Data & Sector/Stock Intelligence (2026-12-27/28) [COMPLETE]

[x] PostgreSQL source-of-truth Phases 1/2 on `veda-postgres` (`127.0.0.1:5433` only;
    unrelated PostgreSQL on port `5432` never touched)
[x] Pipeline run `20261227_211645` — 56/56 stages DONE
[x] KU/Gann, DataLoader, report v2 and stock-page fixes in place
[x] Sector rotation sanity-file exclusion fix (`sanity/*_sanity.csv` excluded);
    27/27 sectors restored; anchored relative-performance axis; visible rotation/sector fixes
[x] Sector lifecycle grouping preserved intentionally:
    EARLY_ROTATION -> STRONG_ACCUMULATION -> PRICE_LED -> NEUTRAL -> DISTRIBUTION
[x] `OTHER` classification resolved: 446 stocks + 370 ETFs; canonical
    `data/reference/company_classification_v5.csv` (3,119 rows) + ETF registry;
    `sector_capital_flow_engine.py` v5 with ETF exclusion
[x] Evidence: `docs/audits/OTHER_BUCKET_816_SCREENER_VALIDATION_2026-12-28.md`
[x] REIT/InvIT price history fixed: `HISTORY_SERIES = {"EQ", "RR", "IV"}` in config;
    acquisition + `stock_history_builder` retain RR/IV; backfilled 2026 raw + adjusted
    bhavcopy (252 sessions) and 19 trust parquet histories
[x] Dhan 6 REIT holdings show real LTP/value/P&L; technical/key_levels/price_momentum/
    bull_run/ML feature matrix/`ml_scores_combined.csv` refreshed with RR/IV + v5 classification
[x] Portfolio/sync overlay sector fallback + combined ML preference; stock API adds
    `cmp_close_inr`

---

# SECTION 30 — Broker Integrations, Portfolio & UI Redesign (2026-12-28) [COMPLETE]

[x] Multi-account broker rollout for all 8 MCP providers + all 3 official Open API providers
    (Dhan, HDFC Sky, Zerodha Kite, Groww, Upstox, INDmoney, Kotak Neo, Motilal Oswal;
    Angel One SmartAPI, ICICI Securities Breeze, Paytm Money); SBIcap CSV only
[x] Account identity: immutable `account_key` (`provider` primary, `provider-<SHORTCODE>`
    additional), mutable `short_code` (2-6 uppercase, unique per broker), optional `label`;
    primary accounts keep provider-key compatibility
[x] Account-keyed auth/tokens/reauth/status/active account in `mcp_broker.py` and
    `rest_brokers.py`; pending retry reuses pending attempt + fresh link; duplicate code
    blocked only after commit
[x] Account-keyed snapshots `broker_holdings_<account_key>.csv` /
    `broker_positions_<account_key>.csv`; sync result rows with `provider`/`account_key`/
    `short_code`; `/api/portfolio` merges MCP + API accounts
[x] `PATCH /api/broker/accounts/{account_key}` and `DELETE /api/broker/accounts/{account_key}`
    for MCP + API accounts; status `accounts[]` + aggregated provider summaries
[x] Frontend Settings panels for all brokers: initials input, connected accounts list,
    Rename/Reconnect/Disconnect, Incognito guidance + copyable login link
[x] Live verified: Dhan PD 184, Dhan SKHUF 42, HDFC Sky MAIN 83 holdings / 27 MTF;
    `/api/portfolio` 3 books in ~4-5 s
[x] Portfolio Dashboard first tab with independent broker gizmos in connection sequence;
    one book tab per account; primary Ledger tab retired; manual ledger fallback reachable
    from Dashboard (`Open manual ledger`)
[x] Uniform holdings/MTF table with `Product` (Cash/MTF), deduplicated MTF rows,
    MTF-only appended, independent `F&O POSITIONS` card; sortable headers + Long SL /
    Target 1 / Target 2 from `key_levels.csv` (225/233 coverage)
[x] Portfolio backend fixes: announcement cache/refresh timeout (~2-4 s), HDFC holdings/
    MTF normalization
[x] Broker logos under `frontend/public/broker-logos/` + `BrokerLogo` component with letter
    fallback; used in Portfolio, Broker and Settings
[x] Settings hub redesign: overview rail + sidebar INTEGRATIONS / PLATFORM / ADMINISTRATION;
    `Broker Integration` default section, `Platform & Session` moved to own section
[x] Admin Console redesign: themed shell, overview strip, grouped sidebar, Users/API Keys/
    Auth Config/Veda Access/Password + Research/Empirical in shell
[x] Research Control Centre + Empirical Case Intake redesigned to template; grouped Single
    Case form, staged bulk import preview, dark tables, sub-tab navigation
[x] Native select dark theming fix (option text readable without hover)
[x] Login screen redesigned to RSI Cross split desk-paper layout + copied Instrument Sans /
    IBM Plex Mono fonts; show/hide password toggle
[x] Topmost status-line icon-only login action aligned above Veda button; transparent
    animated 3D user asset `public/icons/user-3d-motion.svg` with wave gradient + hover zoom
[x] AuthGate preserves local stored login session while auth disabled; LoginPage allows
    local existing-account role switch; production auth semantics unchanged
[x] Tests: backend broker suites including `test_dhan_multi_account.py` (4 passed);
    frontend Settings/Portfolio/Broker (25 passed), AdminPage (2 passed),
    Research/Empirical (5 passed), Auth/Route (21 passed; broader run 38 passed);
    `npx tsc -b` clean; `vite build` passed

---

# SECTION 31 — PENDING JOBS / BACKLOG (as of 2026-12-28)

## Verification / external dependencies

[ ] Live multi-account verification for non-Dhan MCP/API brokers (needs owner credentials
    via Incognito/Private browser); Dhan two-account + HDFC Sky single account live-verified
[ ] Optional trading client-ID capture where provider exposes it; Dhan/HDFC MCP read tools
    do not expose client IDs
[ ] SBIcap Securities remains CSV-import only until official API/MCP is published
[ ] Groww local OAuth callback relay assumes backend + browser on same machine
[ ] ICICI Breeze holdings return ICICI stock codes; NSE symbol mapping via security master
[ ] Angel One / ICICI / Paytm Money day sessions require reconnecting after midnight IST
[ ] Live non-empty Dhan tradebook parser best-effort (no non-empty live sample yet)
[x] Portfolio risk panels verified live 2026-12-28: `/api/risk/portfolio`, `/api/risk/factors`, `/api/risk/stress`, `/api/risk/simulate` return 200 (no longer 404)

## Data / intelligence backlog

[ ] Full-universe and older-history backfill beyond current coverage
[ ] Financial-sector ROCE/OPM null policy
[ ] Explicit no-news state
[ ] F2 concall backlog (~4k pending)
[ ] Audit-harness insights false-positive / P/E basis note
[ ] Sector page 21/27 NEUTRAL under +/-15 flow deadband (2026-12-28 refresh; 4 early rotation, 1 price led, 1 distribution)
[ ] FII flow is market-level turnover-weighted proxy; composite renormalises missing FPI
    (15/27 sectors matched)
[ ] Migrate remaining file-backed `data/NSE/bhavcopy/**` and
    `data/NSE/adjusted_equity/**` stores into governed PostgreSQL layer

---

# SECTION 32 — Live Index Marquee (2026-12-29) [COMPLETE]

[x] `backend/services/live_indices.py`: NSE public `allIndices` primary (one persistent
    Session request for 13 key indices) + NSE MCP `cm_get_index_quote` fallback
    (`fetch_nse_mcp_index_quotes` in `engines/rsi_cross/nse_mcp.py`)
[x] Market-hours policy: Mon-Fri 09:15-15:30 IST; outside hours no upstream fetch and
    30D `index_momentum` snapshot returned; NSE timestamp date mismatch treated as
    holiday with 5-min negative cache; **1s cache TTL**; failure backoff 10s; stale
    live <=10 min then static
[x] Non-blocking refresh: daemon thread refresh with 0.8s max wait; cold NSE handshake
    (~17-20s) returns temporary 30D then live; keep-alive refresh ~0.4-0.5s measured;
    `_=<ms>` + no-cache headers prevent stale keep-alive snapshot; refresh_seconds=1
    (constructor clamp fixed `max(5,...)` -> `max(1,...)`)
[x] `GET /api/market/indices` additive metadata (`mode`, `market_open`, `source`,
    `as_of`, `fetched_at_ist`, `stale`, `fallback`, `refresh_seconds`, `warnings`) +
    per-item `live_price`/`live_change`/`live_change_pct`/`live_prev_close`/
    `live_timestamp`/`live_source`; `Cache-Control: no-store`
[x] `IndicesTicker` live level + intraday change, header-only `NSE LIVE`/`STALE`/`30D`
    mode (per-symbol tags removed), per-item fallback, tooltips; polls **1s** while
    market/session open (background polling enabled) and 5 min otherwise; shared IST
    helpers in `frontend/src/utils/marketHours.ts`
[x] Tests: `tests/test_live_indices_marquee.py` 9 passed; RSI Cross/freshness run 41
    passed (1 known pre-existing date-fixture failure); frontend IndicesTicker 4 +
    RsiCrossWorkspace 4 passed; `npx tsc -b` clean; `vite build` passed
[x] Backend restarted 2026-12-29 12:34 / 13:05 / 13:25 IST (PID 33688 at that milestone; current PID 12316 on :8001 from 20:00 IST)
    after clean `/api/data/kill`; `/api/market/indices` `refresh_seconds: 1`, latency
    0.04-0.53s warm; NIFTY 50 changed across ~1s polls (25,201.95 -> 25,203.85 ->
    25,202.25 -> 25,202.00); `results_acquisition_full` running under checkpoint/resume
    code; broker index quotes not wired (NSE Live remains source; broker LIVE_LTP/QUOTE
    contracts documented-unvalidated, no uniform 13-index symbol map)

---

# SECTION 34 — Today's Futures Playbook + Paper Book + Replay/Validation Pack + Backtest Foundation (2026-12-29) [COMPLETE; PAPER ONLY]

[x] `backend/services/futures_playbook.py` + `GET /api/futures-playbook`: EOD
    long/short stock-futures plans from technicals, key levels, F&O OI, sector rotation,
    participant regime + latest F&O bhavcopy lot size (224 contract IDs matched)
[x] Each plan: setup, trigger/entry zone, structural/ATR stop, T1 1.5R/T2 2.5R,
    risk-budget sizing, rationale, invalidation, paper-only flag, explicit NO TRADE;
    scores marked UNCALIBRATED; stale F&O warning (2026-12-24 vs 2026-12-28) downweights OI 50%
[x] `frontend/src/pages/FuturesPlaybookPage.tsx` at `/trade-desk` (nav `Trade Desk`):
    capital/risk inputs, regime strip, long/short panels, risk-sizing warnings
[x] `engines/backtest/intraday_futures_backtest.py`: event-driven ORB+VWAP backtester
    with RVOL gate, next-bar entry, stop-first conservatism, VWAP exit, 15:15 square-off,
    slippage/fees, expectancy/PF/max-drawdown; synthetic fixture tests only
[x] Tests: backend futures playbook 4 + backtester 6 + marquee 10 = 20 passed;
    frontend FuturesPlaybookPage 3 + AppRouteBaseline 12 = 15 passed; tsc/build passed;
    backend restarted PID 22296, `/api/futures-playbook` verified 200
[x] Paper Book backend (`backend/services/playbook_paper_book.py`, JSON store
    `data/execution/playbook_paper_trades.json`): ARMED -> OPEN -> T1_HIT ->
    T2_HIT/STOPPED/SQUARE_OFF/MANUAL_CLOSED/CANCELLED/EXPIRED; conservative
    stop-before-target evaluation; MTM P&L/R, MFE/MAE, price source, planned risk;
    routes GET `/paper`, POST `/paper/trades`, `/paper/mark`, `/{id}/close`, `/{id}/cancel`
[x] Trade Desk UI Paper Trade button (tradable plans only) + PAPER BOOK panel:
    summary tiles, open/armed table with Refresh prices/Close/Cancel, closed trades
    table; separate from live broker positions in Portfolio; live smoke verified
    VEDL SHORT armed/marked/closed (+₹1,771 / +0.382R) and test record removed
[x] Follow-up Ask: Trade Desk live prices switched from Yahoo to NSE MCP cm-market (`backend/services/nse_stock_quotes.py` + `fetch_nse_mcp_stock_quotes`); verbose `LIVE · Yahoo · … vs EOD` text removed; only glowing green dot for live and red dot for market closed on **Live price**; `/api/futures-playbook/quotes` returns `market_open` + per-symbol `live`/`quote_date`/`quote_time`; 10s polling, cold background refresh; verified NSE MCP quotes at 15:35 IST (market closed red) and paper trade file untouched
[x] Tests: paper book 7 + playbook 4 + nse_mcp 12 = 23 backend passed; frontend FuturesPlaybookPage 8 passed; tsc/build passed; backend PID 12472
[x] Replay & Validation Pack: `paper_costs.py` (slippage/brokerage/STT/exchange/SEBI/stamp/GST net P&L/R; `costs_inr`/`total_costs_inr`), paper guards (≤5 trades/day, ≤5 open, ≤₹25k open risk, -₹10k daily loss kill switch, 13:00 IST cutoff), EOD journal snapshot (`playbook_paper_journal.json`, routes + UI button), `intraday_store.py` parquet schema + coverage + derived rel_volume, `intraday_ingest.py` broker-MCP adapter (`equity_proxy`), `playbook_replay.py` ORB+VWAP replay→Paper Book statuses + REPLAY / BACKTEST LAB UI
[x] Replay pack verified: backend 25 passed (paper 10 + playbook 4 + replay 5 + backtester 6), frontend 9 passed, tsc/build passed; backend PID 12316 (20:00 IST); live paper guards active (`kill_switch_active=false`, cutoff 13:00, `require_intraday_confirmation=true`)
[x] Post-connect live validation: HDFC Sky connected; ingest VEDL 5m = 375 bars/5 sessions; then 6 playbook symbols + 25 top-turnover F&O symbols = 31 total / 11,625 bars; replay `/api/futures-playbook/replay` returns 35 trades (results above) and `GET /replay` coverage/last replay match
[x] **Backfill complete:** 5m 93-calendar-day (~63 sessions) data for all **218 F&O symbols** fetched via HDFC Sky: run completed 211/213 + 5 skipped + 2 manual (`M&M`, `GVT&D` via URL-encoded `&` fix) = **218/218**, **993,011 bars**, 217 symbols at 63 sessions + ICICILIFE at 46 (recent listing), store 26 MB, `failed=0`; progress `data/execution/intraday_backfill_progress.json`, script `scripts/backfill_intraday_5m.py`; API `/replay/ingest` accepts `days`; loader/derive/coverage optimized (218-file load 4.4s, derive 2.7s, coverage cached)
[x] **Full 218-symbol replay completed:** 3,023 trades, 997W/2,026L, **32.98% win**, **-191.398R total**, **-0.063R expectancy**, **PF 0.85**, max DD **197.012R**, net **-₹1,080,093.99** (actual F&O lot sizes, 1 lot/trade; old qty=100 proxy invalid) (410 T2_HIT, 253 STOPPED, 556 SQUARE_OFF, 1,804 VWAP/MANUAL_CLOSED; 1,609L/1,414S) — **negative expectancy, NOT validated**; current default ORB+VWAP must not be paper/live wired without redesign/calibration on real futures bars + OI
[ ] Phase 2 real intraday futures data feed (active broker provider serving intraday or dedicated futures feed) + walk-forward results across F&O stocks
[ ] 4–8 week paper-trading calibration before live orders
[x] Intraday confirmation gate (5m ORB breakout + VWAP side + RVOL >= 1.5x before ARMED -> OPEN); fail-closed on missing bars; persisted `confirmation` snapshot + journal note; `test_playbook_confirmation.py` 5 passed, paper tests 11 passed, frontend 9 passed, tsc clean
[ ] Broker-verify cost model assumptions + margin/futures contract mapping (margin not estimated)
[ ] Known test caveats: `test_market_freshness_contract.py` date-fixture failure; `test_api_contract_baseline.py` stale snapshot (177 vs 211 endpoints)

---

# SECTION 35 — Old rsi-cross Archive Cleanup + Full Docs Sync (2026-12-29) [COMPLETE]

[x] Old standalone `D:\Projects\rsi-cross` archive deleted after native RSI Cross parity: 19,546 files removed, **2.66 GB freed** on `D:` (free 10.78 GB -> 13.43 GB); only an empty locked (0-byte) folder shell remains
[x] Verified no runtime/code/data dependency from platform: native `engines/rsi_cross/`, `backend/routers/rsi_cross.py`, frontend `/rsi-cross`, `data/rsi_cross/` authoritative; no running process/port 5000; no C:-drive project files (only 3 Windows Recent `.lnk` shortcuts ~2 KB)
[x] Synced docs: `PROJECT_MASTER_STATE`, `MASTER_ROADMAP`, `MASTER_CHECKLIST`, `MODULE_REGISTRY`, `CHANGELOG`, `README`, `RSI_CROSS`, `GUI_PLATFORM`, `EXECUTION_PLATFORM`, `DATA_ARCHITECTURE`, `ADR-025` addendum; stale Yahoo/yfinance and archive notes corrected
[ ] Optional: remove 3 old `rsi-cross` Recent shortcuts on `C:` + empty locked folder shell once handle released
[ ] Commit accumulated code/docs changes (user-managed Git; preserve unrelated dirty files)

---

# SECTION 33 — Data Control Last-Run History (2026-12-29) [COMPLETE]

[x] `GET /api/data/runs` persisted history `data/cache/data_ops_run_history.json`:
    per-engine `last_run`, `last_success`, `history`; recorded before SSE terminal for
    done/failed/stopped; failed attempt preserves prior last_success
[x] Artifact-mtime fallback (`source: "artifact"`) for engines without recorded runs:
    quarterly_results.csv, valuation_scores.csv, extended_financials.csv,
    quarterly_shp.csv, stock_history manifest; all 8 engines returned past dates
[x] Data Control UI shows `Last successful run · <date/time IST>` (artifact fallback
    marked in sub-line) with duration, records/coverage and `Latest attempt failed`
    warning; never-run rows show `Never run · no data record`; status fallback `LAST OK`
[x] `/api/data/status` optimized (raw newline count + local CSV date scan bypassing PG
    bridge; added extended_financials; frontend timeout 60s); cached response 0.4s
[x] Tests: `test_data_ops_run_history.py` 3 + `test_data_ops_progress.py` 7 passed;
    `DataControlPage.test.tsx` 7 passed; `npx tsc -b` clean; `vite build` passed
