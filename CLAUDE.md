# CAPITAL FLOW INTELLIGENCE PLATFORM — CLAUDE CONTEXT

## IDENTITY
**Repo:** fii-dii-sector-intelligence | **Domain:** India institutional market intelligence
**Mission:** Identify capital flow (Participant -> Sector -> Theme -> Stock) before broad market recognition.
This is a **decision intelligence platform**, not a screener.

## AI OPERATING MODE
Act as: Senior System Architect + Lead Python Developer + Quant Research Engineer.
This is development-agent guidance only; it does not restrict the Veda runtime.
At runtime, Veda is a broad conversational assistant with market, Jyotish,
research, and other specialist capabilities available as additive domains.

## VEDA provider boundary (2026-08-20)

The universal VEDA documentation authority is `D:\Projects\VEDA`. This
repository remains the authoritative market-intelligence provider and current
runtime host. This transition does not authorize source migration, a
monolith, or changes to provider-local runtime ownership.

## MANDATORY CODING RULES (NON-NEGOTIABLE)
1. Deliver COMPLETE copy-paste-ready files — never partial snippets or patches
2. Provide `git add / git commit / git push` commands after every code change
3. Freeze architecture with user before writing any code
4. Use incremental processing with recovery mechanisms
5. Handle 4500+ symbol universe in every engine — never assume small dataset
6. Listing-date-aware processing: never process data before a stock's listing date
7. Raw data is IMMUTABLE — never modify files under `data/bhavcopy/` or `data/NSE/`
8. Cache is DISPOSABLE — never treat it as source of truth
9. Python environment: always use `py -3.11` — system Python 3.14 lacks pandas/nselib
10. Windows cp1252 terminal: never use Unicode chars (arrows, boxes) in print() — use ASCII

## DATA ACQUISITION PRIORITY (always enforce)
1. nselib (primary)  2. NSE API  3. Alternative sources  4. yFinance (last resort)

## CANONICAL DATA PATHS (from engines/common/config.py — authoritative)
```
data/
|-- NSE/                          <- Structured NSE data (USE THIS)
|   |-- bhavcopy/equity/YYYY/     <- Target for imported bhavcopy
|   |-- bhavcopy/fno/YYYY/
|   |-- equity_master/            <- equity_master.csv + company_fundamentals_master.csv
|   |-- indices/                  <- index constituent CSVs + index_membership.csv
|   |-- corporate_actions/        <- 1999-2026, 28 YYYY.csv files (COMPLETE)
|   |-- results/                  <- quarterly_results.csv (Phase 15 COMPLETE: 4181 rows)
|   `-- shareholding/             <- quarterly_shp.csv (4 quarters Q2FY25-Q1FY26, 7228 rows)
|-- (data/bhavcopy REMOVED)       <- legacy dir consolidated into data/NSE/bhavcopy (verified 2026-07-09)
|-- BSE/                          <- Future, no engines yet
|-- cache/stock_history/          <- Per-symbol OHLCV parquet (config: STOCK_HISTORY_CACHE)
|-- historical/institutional/     <- positioning history + cash flows (LIVE)
|-- intelligence/                 <- Derived outputs — all rebuilt by engines (REBUILDABLE)
`-- reference/                    <- sector/theme/classification CSVs
```
**WARNING:** `data/NSE Data/` (with space) does NOT exist — fix any engine referencing it.
**NOTE:** legacy `data/bhavcopy/` no longer exists — full archive lives in `data/NSE/bhavcopy/` (15,952 files, 17.6 GB).
**BACKUP:** `backup.ps1` mirrors raw dirs to `F:\Projects\fii-dii-backup` weekly (Task Scheduler, Sun 08:00). Run manually after large acquisitions.

## INTELLIGENCE OUTPUTS (current as of 2026-07-09)
```
data/intelligence/
|-- participant_flow_scores.csv          2581 rows  FII/DII/PRO/CLIENT OI+Volume z-scores
|-- participant_intelligence.csv         2581 rows  regime, conviction, smart money, divergence
|-- sector_capital_flows.csv            74269 rows  sector turnover-weighted participant attribution
|-- sector_flow_scores.csv              74269 rows  rolling flow scores + sector weights
|-- sector_rotation_intelligence.csv       29 rows  snapshot: rotation_signal, combined_score
|-- sector_rotation_history.csv         74269 rows  time-series of above
|-- price_momentum.csv                   2441 rows  ret_30d/60d/90d/365d, vol_ratio, price_score
|-- bull_run_probability.csv             2441 rows  4-factor score, label, regime-adjusted
|-- bull_run_watchlist.csv                225 rows  EMERGING symbols only
|-- block_bulk_deals.csv                12467 rows  institutional deal history (6M)
|-- institutional_deal_signals.csv        361 rows  30D net institutional flow per symbol
|-- corporate_action_signals.csv        40517 rows  classified actions 1999-2026
|-- corporate_confidence_scores.csv      1111 rows  12M rolling confidence per symbol
|-- event_calendar.csv                  33839 rows  board meetings + results 2023-2026
|-- upcoming_catalysts.csv                 12 rows  next 60D events with catalyst score
|-- index_momentum.csv + others                     various index intelligence outputs
|-- ml_features/feature_matrix.parquet   2441 rows  24 ML features (Phase 12)
|-- ml_accumulation_scores.csv           2441 rows  XGBoost binary scores (Phase 12)
|-- ml_bull_run_scores.csv               2441 rows  LGB+XGB ensemble scores (Phase 12)
|-- ml_scores_combined.csv               2441 rows  daily combined ML output (Phase 12)
|-- quarterly_results.csv                4181 rows  NSE XBRL P&L, 2084 symbols (Phase 15)
|-- valuation_scores.csv                 2084 rows  P/E, ROE, valuation_label (Phase 15)
`-- management_sentiment.csv              471 rows  Claude tone score, label (Phase 16)
|-- technical_indicators.csv             2717 rows  52W H/L, 20/50/200 DMA, trend_signal (Phase A)
|-- fno_intelligence.csv                  211 rows  per-stock futures OI + oi_signal (Phase A)
|-- market_context.json                             market PCR + regime pulse (Phase A)
|-- trade_conviction_scores.csv          2406 rows  7-factor conviction score + action (Phase C)
|-- portfolio_risk.csv                              VaR 95/99, ES, vol, beta, maxDD per run date (Phase R1)
|-- portfolio_risk_components.csv                   per-position component VaR + risk contribution (Phase R1)
|-- portfolio_stress.csv + _detail.csv              crisis replay + shock scenario P&L (Phase R2)
|-- factor_returns.csv                   250 rows   daily sector+style factor returns, NIFTY 500 (Phase R2)
|-- factor_model_summary.csv                        fit + systematic/idio decomposition per run (Phase R2)
|-- portfolio_factor_exposure.csv                   per-factor exposure + variance contribution (Phase R2)
|-- portfolio_mc_var.csv                            MC VaR/ES per run date x horizon, seeded (Phase R3)
|-- portfolio_mc_distribution.csv                   60-bin simulated P&L histogram (Phase R3)
|-- tca_report.csv                                  per-fill slippage vs arrival/VWAP/close (Phase R4)
|-- tca_summary.csv                                 TCA aggregates per run date (Phase R4)
|-- signal_efficacy.csv                             IC/decile/hit-rate per factor x horizon (Phase SA-1)
|-- conviction_screener.csv              1572 rows  efficacy-weighted invest candidates + evidence (SA-1)
`-- history/scores_history.parquet                  daily point-in-time score archive, 17 cols (SA-1)
data/NSE/shareholding/
|-- quarterly_shp.csv                    7228 rows  Q2FY25-Q1FY26 FII/DII/promoter % (Phase 15C)
|-- holding_trends.csv                              QoQ promoter/FII/DII deltas (Phase 16)
`-- board_announcements.csv               527 rows  classified board announcements (Phase 16)
```

## PHASE STATUS (2026-07-09)
| Phase | Name                          | Status           | Notes |
|-------|-------------------------------|------------------|-------|
| 1     | Foundation Layer              | COMPLETE 100%    | bhavcopy import, equity master |
| 2     | Classification Engine         | COMPLETE 99.5%   | 2123 symbols, 27 sectors, 10 OTHER remain |
| 3     | Index Intelligence            | COMPLETE 100%    | 139 indices, index_membership.csv |
| 3B    | Guardrails + Test Suite       | COMPLETE 100%    | 55 rules, 400+ tests |
| 4A    | Company Fundamentals Master   | COMPLETE 100%    | 2123 symbols |
| 4B    | Industry Master Engine        | COMPLETE 100%    | 183 industries, 96.7% sector coverage |
| 4C    | Classification V4             | COMPLETE 100%    | 99.53% coverage |
| 4D    | NSE Constituents Downloader   | COMPLETE 100%    | 30 indices, 506 symbols |
| 5A    | Participant Acquisition       | COMPLETE 100%    | F&O 2016-2026, Cash 2024-2026 |
| 5B    | Participant Flow Engine       | COMPLETE 100%    | 2581 rows, OI delta + z-scores |
| 5C    | Participant Intelligence      | COMPLETE 100%    | regime=NEUTRAL, Smart Money=-4.7 |
| 6A    | Sector Capital Flow           | COMPLETE 100%    | 74k rows, 2016-2026, 29 sectors |
| 6B    | Sector Flow Scores            | COMPLETE 100%    | rolling 5D/20D/60D weights |
| 6C    | Sector Rotation Intelligence  | COMPLETE 100%    | rotation_signal + combined_score |
| 7A    | Block/Bulk Deal Engine        | COMPLETE 100%    | 12467 deals, 361 signals |
| 7B    | Event Calendar Engine         | COMPLETE 100%    | 33839 events 2023-2026 |
| 7C    | Corporate Action Intelligence | COMPLETE 100%    | 40517 actions, 1111 confidence scores |
| 8A    | Price Momentum Engine         | COMPLETE 100%    | 2441 symbols, 5 lookbacks |
| 8B    | Bull Run Probability Engine   | COMPLETE 100%    | 225 EMERGING, regime NEUTRAL x0.90 |
| 9     | Alert System (Telegram)       | COMPLETE 100%    | 10 alert types (P1-P10), APScheduler, cooldown + per-type caps |
| 10    | FastAPI Backend               | COMPLETE 100%    | 20 endpoints, port 8001, WebSocket live ticker |
| 11    | React GUI                     | COMPLETE 100%    | 15 pages incl. FullChart (KLineChart Pro), Stocks 8-score panel, Sectors FII badge |
| 12    | ML Intelligence Layer         | COMPLETE 100%    | XGBoost+LightGBM, 24 features, 4 model outputs |
| 13    | RAG Knowledge Base            | COMPLETE 100%    | FAISS+BM25, 6 domain indexes, hybrid RRF retrieval |
| 14    | Chatbot (Claude API)          | COMPLETE 100%    | 4 agents, tool registry, /api/chat endpoint |
| 15    | Financial Results + SHP       | COMPLETE 100%    | 4181 XBRL rows, 2084 symbols; 8 quarters shareholding (76,170 rows) |
| 15B   | Extended Financials Engine    | COMPLETE 100%    | OPM%, ROCE%, Book Value/share, Sales Growth CAGR; engine: extended_financials_engine.py; output: extended_financials.csv |
| 16    | Management Intelligence       | COMPLETE 100%    | 3 engines: holding trends, announcements, sentiment |
| 17    | Symbol Change History         | COMPLETE 100%    | 1038 symbol renames; engines/foundation/symbol_change_engine.py |
| 18    | Corporate Announcements       | COMPLETE 100%    | engines/corporate/; NSE XBRL announcement fetcher |
| 19    | Daily Intelligence Refresh    | COMPLETE 100%    | engines/orchestration/refresh_scheduler.py; APScheduler |
| 20    | Portfolio Engine              | COMPLETE 100%    | engines/portfolio/; transactions.csv, P&L, allocation |
| 21    | Backtesting Framework         | COMPLETE 100%    | engines/backtest/; 3 strategies, 5 horizons, Sharpe metrics |
| 22    | Broker Adapter (R/O)          | COMPLETE 100%    | engines/broker/; Dhan + CSV adapters; broker sync engine |
| 23    | Research Platform             | COMPLETE 100%    | engines/research/; 2406-symbol screener, comparator, notes |
| 24    | Execution Platform            | COMPLETE 100%    | engines/execution/; risk engine, paper/live orders, signal recommender |
| 25    | Commercial Platform           | COMPLETE 100%    | backend/auth/; SQLite sessions, roles, API keys; auth off by default |
| A     | Technical + F&O Intelligence  | COMPLETE 100%    | engines/intelligence/technical_engine.py + fno_engine.py; market pulse dashboard |
| B     | Trade Intelligence Card       | COMPLETE 100%    | frontend/.../TradeIntelligenceCard.tsx; 7-factor entry/exit synthesis |
| C     | Trade Conviction Alerts       | COMPLETE 100%    | engines/intelligence/trade_conviction_engine.py (server-side score port); alerts P9/P10 |
| CH    | KLineChart Pro Chart          | COMPLETE 100%    | /fullchart/:symbol; KLineChart Pro v0.1.1; VWAP/Supertrend/HMA/VOLMain; watchlist; settings |
| TI    | Technical Indicators Upgrade  | COMPLETE 100%    | RSI, MACD, ATR, BB, OBV, ADX added to technical_engine.py + StocksPage 3-layer card |
| SH    | Shareholding History Fix      | COMPLETE 100%    | XBRL fraction-scale auto-detect; 76,170 rows; 8-quarter trend cards in StocksPage |
| UI-S  | Sectors + Social Pulse UI     | COMPLETE 100%    | Relative cross-sectional score, FII regime badge, heatmap dual-score fix, X/Nitter card |
| R1    | Portfolio Risk Foundation     | COMPLETE 100%    | engines/risk/portfolio_risk_engine.py; VaR/ES/component risk; /api/risk; Portfolio RISK panel; D1 backup COMPLETE (backup.ps1 -> F:, weekly Sun 08:00) |
| R2    | Stress Testing + Factor Model | COMPLETE 100%    | stress_test_engine.py (2008/2013/2018/2020 replay + shocks); factor_model_engine.py (Barra-lite, NIFTY 500); test suite repaired 267/267 |
| R3    | Monte Carlo Simulation        | COMPLETE 100%    | monte_carlo_engine.py; 100k correlated paths ~5s; antithetic + seeded; orchestrator/worker seam for future distributed grid; /api/risk/simulate |
| R4    | Execution Quality (TCA)       | COMPLETE 100%    | tca_engine.py + order_slicer.py; arrival price on all orders; ADV participation warning; ExecutionPage TCA tab; risk roadmap COMPLETE |
| SA-1  | Signal Accuracy Platform      | COMPLETE 100%    | signal_efficacy (IC/decile/hit-rate), score_snapshot archive, conviction_screener (efficacy-weighted + liquidity gates), P12 BULL_CYCLE alert, Research Conviction tab |
| V1-V3 | Veda Voice Assistant          | COMPLETE 100%    | backend/routers/voice.py (edge-tts hi-IN-Swara default); wake word Veda/Adya + barge-in; staged playback + fillers + browser fallback; conversation_log + chat_analytics engine; docs/modules/VOICE_PLATFORM.md |
| WL-1  | Watchlist Decision Metrics    | COMPLETE 100%    | watchlist_metrics_engine.py (RVOL, RS vs NIFTY, 5D delivery via nselib); WatchlistPage action triggers |
| DMB-1 | Daily Market Brief            | COMPLETE 100%    | engines/briefing/; 08:45 IST auto-brief, 24/31 sections, Telegram digest + document |
| UI-D  | Dashboard Consolidation       | COMPLETE 100%    | Participant page merged into Dashboard (interpretation, history charts, cash flows); 5x2 sector grid + expand; deals card field fix; /participant redirects to / |

## CURRENT PLATFORM STATUS (2026-07-09)
**ALL 25 CORE PHASES + A/B/C/CH/TI/SH/UI-S COMPLETE.** Full investment operating system is live.
- Backend: `py -3.11 -m uvicorn backend.main:app --port 8001 --reload`
- Frontend: `npm run dev` in `frontend/` (Vite at http://localhost:5173)
- Startup: Run `./start.ps1` to launch both servers as detached background processes
- Telegram bot: Live and tested (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` in `.env`)
- Auth: disabled by default; enable via `POST /api/auth/setup` or Admin -> Auth Config

## COMPLETED FULL STACK
```
Intelligence:  Participant (5A/5B/5C) -> Sector (6A/6B/6C) -> Corporate (7A/7B/7C) -> Stock (8A/8B)
Application:   Alert System (9) -> FastAPI Backend (10) -> React GUI (11)
AI/ML:         ML Models (12) -> RAG Knowledge Base (13) -> Claude Chatbot (14)
Fundamentals:  Financial Results (15) -> Shareholding (15C) -> Management Intel (16)
Gen4 Ops:      Symbol History (17) -> Announcements (18) -> Refresh (19) -> Portfolio (20)
Gen4 Trade:    Backtesting (21) -> Broker R/O (22) -> Research (23) -> Execution (24) -> Auth (25)
```

## FILES MARKED FOR REMOVAL (confirm before deleting)
- `engines/index_intelligence_engine_v1_backup.py` — backup copy, redundant
- `engines/intelligence/index_intelligence_engine_v2.py` — 80-line stub
- `engines/intelligence/leadership_persistence_engine_v2.py` — 30-line stub
- `engines/fundamentals/security_master_engine.py` — superseded by v2
- `engines/classification_engine.py` — v1, superseded by v4

## KNOWN BUGS
- ~~ADANIPORTS classifies as AEROSPACE~~ — FIXED 2026-06-30 via manual_override.csv
  (LOGISTICS / PORTS AND SHIPPING); verified live in `/api/stocks/ADANIPORTS`
  on 2026-07-19. Entry kept struck through as a paper trail; remove on next edit.
- Cash market flows: 2026-02-19 has no row in cash_market_flows_history.csv.
  RE-DIAGNOSED 2026-07-19: reproduced directly against nselib
  (`capital_market.category_turnover_cash('19-02-2026')`) — raises a clean
  `FileNotFoundError: No data available`, not a tz-aware/naive comparison
  error (that description was stale, likely from an older nselib version).
  NSE's own `cat_turnover_190226.xls` archive file appears to genuinely not
  exist for that date even though equity bhavcopy exists (market was open,
  a Thursday). `_fetch_cash_day()` already matches "no data"/"available" in
  the exception message and skips it silently, which is correct behavior —
  no crash, no bad data written. Treat as a permanent one-day upstream gap,
  same class as the documented zero-volume/circuit-halt edge cases — not a
  pipeline bug, no fix pending.

## MANDATORY GUARDRAILS (enforce in every engine)
Full spec: `docs/governance/GUARDRAILS.md`

| ID | Rule | How |
|----|------|-----|
| G-D-01 | Raw data IMMUTABLE | Raise if target path exists before writing raw file |
| G-D-02 | Atomic writes | Write to `.tmp`, then `shutil.move()` — never direct write |
| G-D-03 | No empty DataFrames | Check `df.empty` before any file write |
| G-D-04 | Schema validation | Validate required columns + nulls before saving |
| G-D-05 | No duplicate dates | `safe_append()` — deduplicate by date before concat |
| G-A-01 | Rate limiting | `time.sleep(cfg.API_DELAY)` between every nselib call |
| G-A-02 | Retry + backoff | 3 retries with exponential delay on every API call |
| G-A-03 | Recovery queue | Write failed items to `NSE/recovery_queue.csv` |
| G-A-04 | Market hours guard | No heavy batch ops during 09:15-15:30 IST |
| G-S-01 | EQ series only | `df = df[df["series"] == "EQ"]` at universe entry |
| G-S-02 | Listing date aware | Filter files by listing_date before reading |
| G-S-04 | Universe size check | Raise if equity_master has < 1800 EQ symbols |
| G-C-01 | No null sectors | `fillna("UNCATEGORIZED")` then log to review queue |
| G-C-02 | Manual override frozen | Always apply manual_override.csv last, immutably |
| G-P-01 | No negative prices | Drop rows where Open/High/Low/Close <= 0 |
| G-P-02 | OHLC consistency | High >= Low >= 0; High >= Open/Close |
| G-I-01 | Min 5 sessions | Return `None` (not 0) if data < 5 trading days |
| G-I-04 | NaN handling | Never `fillna(0)` on price/volume/flow — masks real gaps |
| G-SYS-01 | Env var guard | Check all required env vars at module startup |
| G-SYS-02 | Git security | No data CSVs, no credentials ever committed |

## KEY EDGE CASES (quick reference)
- **Weekend dates:** Not missing — NSE closed Sat/Sun. Skip silently.
- **Mahurat trading:** 1-hour Diwali session — real data, low volume, process normally. Auto-detected every year + Budget Day (Feb 1, weekend, 2026+) via `holiday_engine.py` (ADR-023) — the daily acquisition pipeline backfills these automatically, no manual date-hunting needed.
- **Circuit breaker halt:** Partial day — bhavcopy still exists, not a gap
- **Zero volume day:** Log warning, do not drop — may be valid circuit limit hit
- **F&O expiry (last Thu):** Higher volume expected — not anomalous
- **ISIN duplicates (merger):** Keep active symbol, flag retired one as DELISTED
- **Conglomerates:** Use primary revenue segment for classification (ITC -> FMCG)
- **T+1 institutional lag:** FII/DII data may arrive next day — wait until 18:00 IST
- **Pre-2016 OI data:** Not available — do not backfill participant OI before 2016
- **ETFs/REITs in bhavcopy:** Filter out using EXCLUDE_KEYWORDS before classification
- **Windows terminal:** Never use Unicode arrows/boxes in print() — cp1252 will crash

## MODULE LOCATIONS (ALL BUILT)
```
alerts/                  <- Phase 9:  alert_engine.py, alert_store.py, telegram_bot.py, daily_digest.py, alert_scheduler.py
backend/                 <- Phase 10: main.py (port 8001), routers/, services/, ws/
backend/auth/            <- Phase 25: store.py, middleware.py, router.py (SQLite sessions + API keys)
frontend/                <- Phase 11: React 18 + TypeScript + Vite (port 5173), 14 pages
engines/ml/              <- Phase 12: feature_engineering.py, accumulation_model.py, bull_run_model.py, ml_scorer.py
engines/ai/knowledge/    <- Phase 13: document_builder.py, faiss_indexer.py, bm25_indexer.py, retriever.py
engines/ai/chatbot/      <- Phase 14: intent_router.py, chat_engine.py, tools/
engines/fundamentals/    <- Phase 15: financial_results_engine.py, valuation_engine.py, shareholding_engine.py
engines/management/      <- Phase 16: holding_trend_engine.py, announcement_fetcher.py, management_sentiment_engine.py
engines/foundation/      <- Phase 17: symbol_change_engine.py (1038 symbol renames)
engines/corporate/       <- Phase 18: announcement_fetcher.py, corporate_announcements_engine.py
engines/orchestration/   <- Phase 19: refresh_scheduler.py (APScheduler daily pipeline)
engines/portfolio/       <- Phase 20: portfolio_engine.py, transaction_loader.py
engines/backtest/        <- Phase 21: backtest_engine.py, metrics.py (3 strategies, 5 horizons)
engines/broker/          <- Phase 22: base.py, dhan_adapter.py, csv_adapter.py, sync_engine.py
engines/research/        <- Phase 23: screener_engine.py (2406 symbols, 15 filters), notes_engine.py
engines/execution/       <- Phase 24: risk_engine.py, order_manager.py, signal_recommender.py, dhan_order_adapter.py
start.ps1                <- Launch both servers as detached background processes (idempotent)
stop.ps1                 <- Kill both servers by port (8001 + 5173)
```

## PACKAGES INSTALLED
```bash
python-telegram-bot==21.11.1, APScheduler==3.11.3     # Phase 9
fastapi==0.138.2, uvicorn[standard]                   # Phase 10
xgboost==3.2.0, lightgbm==4.6.0, scikit-learn==1.9.0 # Phase 12
faiss-cpu==1.14.3, sentence-transformers==5.6.0       # Phase 13
anthropic==0.113.0                                     # Phase 14
```

## ENV VARS (in .env — never hardcode)
```
TELEGRAM_BOT_TOKEN    Phase 9  (live and tested)
TELEGRAM_CHAT_ID      Phase 9  (live and tested)
ANTHROPIC_API_KEY     Phase 14, 16
MISTRAL_API_KEY       Phase KU-2 (optional; free 1B tok/mo at console.mistral.ai)
GITHUB_MODELS_TOKEN   Phase KU-2 (optional; GitHub PAT w/ models:read scope)
SAMBANOVA_API_KEY     Phase KU-2 (optional; free Llama 3.3 70B at cloud.sambanova.ai)
ADMIN_EMAIL           Phase 25 (optional; default: admin@localhost)
ADMIN_PASSWORD        Phase 25 (optional; default: admin123 — change before enabling auth in prod)
```

## ARCHITECTURE REFERENCE
Full guide: `docs/CLAUDE_MASTER_DEV_GUIDE.md`
Guardrails: `docs/governance/GUARDRAILS.md` (55 rules)
Module specs: `docs/modules/`
ADR decisions: `docs/decisions/` (ADR-001 through ADR-029; ADR-025 RSI Cross, ADR-026 broker MCP/REST evaluation, ADR-027 MCP connections, ADR-028 multi-broker books, ADR-029 heatmap/data integrity)

## CURRENT DELIVERY SNAPSHOT (2026-12-28)
- PostgreSQL source-of-truth Phases 1/2 complete on `veda-postgres` (127.0.0.1:5433 only; never touch port 5432); pipeline run `20261227_211645` 56/56 DONE. Raw `data/NSE/bhavcopy/**` and `data/NSE/adjusted_equity/**` remain file-backed.
- Classification v5 (`data/reference/company_classification_v5.csv`, 3,119 rows; 446 stocks + 370 ETFs) is canonical; sector rotation sanity-file bug fixed (27/27 sectors). Lifecycle grouping remains intentional: EARLY_ROTATION -> STRONG_ACCUMULATION -> PRICE_LED -> NEUTRAL -> DISTRIBUTION.
- REIT/InvIT (`RR`/`IV`) price history + intelligence fixed (252-session bhavcopy + 19 trust parquet backfill; Dhan 6 REITs live valued).
- Multi-account broker platform live for all 8 MCP + 3 official REST providers: account_key/short_code/label, per-account snapshots/auth/rename/disconnect, Incognito guidance. Live accounts: Dhan PD 184, Dhan SKHUF 42, HDFC Sky MAIN 83/27 MTF.
- Portfolio Dashboard is first tab with per-account broker gizmos; one book per account; unified Cash/MTF holdings + separate F&O card; broker logos; primary Ledger tab retired to Dashboard fallback.
- Settings hub (Broker Integration default), Admin Console, Research Control Centre, Empirical Case Intake, RSI Cross-style split LoginPage, top status-line animated 3D login avatar, select dark-theme fix delivered.
- See `docs/PROJECT_MASTER_STATE.md` and `docs/governance/MASTER_CHECKLIST.md` Sections 29-31 for full completed/pending job list.
