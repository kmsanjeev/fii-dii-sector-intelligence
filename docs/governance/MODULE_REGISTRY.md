# MODULE REGISTRY

## Project

Capital Flow Intelligence Platform

---

# Purpose

The Module Registry serves as the master inventory of all platform modules.

It provides:

* Module Ownership
* Module Scope
* Module Status
* Completion Percentage
* Dependencies
* Development Priority
* Roadmap Visibility

This document acts as the authoritative reference for platform development planning.

---

# Recent Module Updates (2026-12-30)

| Module | Change | Completion | Evidence |
|---|---|---|---|
| Corporate Actions Acquisition / Derived adjustment | Legacy SPLT/FRM split wording parsed; 13 missed splits fixed | 100% | `engines/acquisition/nse_corporate_actions_acquisition_engine.py`; 70 tests passed |
| Price Adjustment / Stock History cache | Adjusted bhavcopy 1995-2017 rebuilt; 13 symbols repaired; incremental refresh to 2026-12-29 | 100% | `scripts/repair_missing_split_adjustments.py`; `data/execution/split_adjustment_repair_report.json` |
| Weekly RSI Portfolio Validation (new) | Rs 10L walk-forward validator for weekly RSI big-move champion rule | 100% (validator); strategy FAIL economic hurdle | `engines/backtest/weekly_rsi_portfolio.py`; `data/execution/weekly_rsi_portfolio_validation/summary.json` |
| Ops / Backup | `backup.ps1` off removed `F:` with free-space preflight | 100% | `backup.ps1` |
| News API | Explicit OK / NO_NEWS state + shorter empty-feed retry | 100% | `backend/routers/news.py`; `tests/test_news_no_news_state.py` |
| Test Baseline | Freshness fixture deterministic; API contract baseline refreshed | 100% | `tests/test_market_freshness_contract.py`, `tests/test_api_contract_baseline.py`, fixture 210 paths/226 ops |

---

# Module Classification Framework

---

## ADVANCED

Completion:

75% – 100%

Production-grade foundation completed.

---

## ACTIVE DEVELOPMENT

Completion:

40% – 74%

Core functionality exists and is expanding.

---

## FOUNDATION COMPLETE

Completion:

10% – 39%

Architecture and documentation complete.

Implementation largely pending.

---

## PLANNED

Completion:

0% – 9%

Research and planning stage.

---

# Core Intelligence Modules

---

# Module 01

Participant Intelligence

---

## Category

Core Intelligence

---

## Status

ACTIVE — PHASE 6 COMPLETE

---

## Completion

100%

---

## Priority

Very High

---

## Purpose

Analyze behavior of:

* FII
* DII
* PRO
* CLIENT

and identify:

* Participation
* Conviction
* Divergence
* Smart Money Activity
* Retail Sentiment

---

## Outputs

Participant Flow Scores (data/intelligence/participant_flow_scores.csv)

Participant Intelligence (data/intelligence/participant_intelligence.csv)

Institutional Flow Contract (`backend/routers/participant.py`)

`GET /api/participant/institutional` — provider-local participant/cash windows,
descriptive flow state, freshness and evidence-quality contract. Options and
cash-vs-derivatives normalization remain explicitly unsupported.

Cash Market Flows History (data/historical/institutional/cash_market_flows_history.csv)

---

## Engines (Phase 5 + Phase 6 — COMPLETE)

participant_acquisition_engine.py — 5A: incremental downloader for F&O + cash market data

participant_flow_engine.py — 5B: OI delta, rolling 5D/20D/60D sums, z-score flow scores

participant_intelligence_engine.py — 5C: conviction, smart money, divergence, market opportunity, regime

sector_capital_flow_engine.py — 6A: weight-allocate FII/DII/PRO/CLIENT flows to 29 sectors via bhavcopy turnover weights

sector_flow_score_engine.py — 6B: rolling 5D/20D/60D sums + z-score scores per sector per participant

sector_rotation_intelligence_engine.py — 6C: rotation signal, capital flow alignment, combined rank (snapshot + history)

---

## Dependencies

Institutional Intelligence

---

# Module 02

Institutional Intelligence

---

## Category

Core Intelligence

---

## Status

COMPLETE — Phase 5 (2026-06-30)

---

## Completion

100%

---

## Priority

Very High

---

## Purpose

Generate institutional positioning intelligence.

---

## Existing Engines

Historical Engine

Backfill Engine

Integrity Engine

Regime Engine

Trend Engine

---

## Future Engines

Flow Engine

Conviction Engine

Participant Integration Layer

---

# Module 03

Sector Intelligence

---

## Category

Core Intelligence

---

## Status

COMPLETE — Phase 6 (2026-06-30)

---

## Completion

100%

---

## Priority

Very High

---

## Purpose

Identify sector-level capital movement.

---

## Completed Engines (Phase 6)

sector_capital_flow_engine.py — 6A: turnover-weighted FII/DII attribution to 29 sectors, 74269 rows 2016-2026

sector_flow_score_engine.py — 6B: rolling 5D/20D/60D scores per sector

sector_rotation_intelligence_engine.py — 6C: rotation_signal, combined_score, capital_flow_alignment

---

## Earlier Engines

Sector Heatmap, Sector Persistence, Sector Conviction, Leadership Duration

---

## Dependencies

Participant Intelligence

Institutional Intelligence

---

# Module 04

Theme Intelligence

---

## Category

Core Intelligence

---

## Status

FOUNDATION COMPLETE

---

## Completion

35%

---

## Priority

High

---

## Purpose

Identify thematic capital movement.

---

## Existing Engines

Theme Heatmap

Theme Persistence

---

## Planned Engines

Theme Rotation Engine

Theme Capital Flow Engine

Theme Momentum Engine

Theme Leadership Engine

Theme Opportunity Engine

---

## Dependencies

Sector Intelligence

---

# Module 05

Stock Intelligence

---

## Category

Core Intelligence

---

## Status

COMPLETE — Phase 8 + Phase A + Phase TI (2026-07-09)

---

## Completion

100%

---

## Priority

Very High

---

## Purpose

Identify stock-level beneficiaries of capital flow.

---

## Completed Engines (Phase 8 + A + TI)

price_momentum_engine.py — 8A: per-symbol returns (30D/60D/90D/365D), volume ratio, sector-relative strength, percentile-ranked price_score (0-100), 2441 symbols

bull_run_probability_engine.py — 8B: multi-factor bull run score combining price (30%) + sector flow (25%) + institutional deal (25%) + corporate confidence (20%); market regime multiplier; STRONG_CANDIDATE / EMERGING / WATCHLIST / NEUTRAL / AVOID labels

---

## Outputs (Phase 8)

data/intelligence/price_momentum.csv — 2441 symbols, price_score + returns + vol_ratio + sector_rel

data/intelligence/bull_run_probability.csv — 2441 symbols, bull_run_score + component scores + label

data/intelligence/bull_run_watchlist.csv — STRONG_CANDIDATE + EMERGING symbols only
data/intelligence/technical_indicators.csv — 2718 symbols, RSI/MACD/ATR/BB/OBV/ADX (Phase TI)
data/intelligence/fno_intelligence.csv — 211 stocks, per-stock futures OI + oi_signal (Phase A)
data/intelligence/trade_conviction_scores.csv — 2406 symbols, 7-factor score + action (Phase C)

---

## Remaining Engines

None. All planned engines complete.

---

## Dependencies

Fundamental Intelligence (Phase 4 — complete)

Participant Intelligence (Phase 5 — complete)

Sector Rotation Intelligence (Phase 6 — complete)

Corporate Intelligence (Phase 7 — complete)

---

# Module 06

Fundamental Intelligence

---

## Category

Core Intelligence

---

## Status

COMPLETE (Phases 15/15B/16, 2026-07-09)

---

## Completion

100%

---

## Priority

High

---

## Purpose

Explain why capital is moving.

---

## Completed Engines (Phase 15+16)

financial_results_engine.py -- Phase 15A: 4181 rows NSE XBRL P&L, 2084 symbols
valuation_engine.py -- Phase 15B: P/E, ROE, valuation_label scoring
shareholding_engine.py -- Phase 15C/SH: quarterly_shp.csv, 76170 rows (8 quarters Q1FY24-Q1FY26), fraction-scale fixed
extended_financials_engine.py -- Phase 15B: OPM%, ROCE%, Book Value/share, Sales Growth CAGR
holding_trend_engine.py -- Phase 16: QoQ deltas, 7 conviction signals
announcement_fetcher.py -- Phase 16: 527 board announcements, 8-type classification
management_sentiment_engine.py -- Phase 16: Anthropic API tone scoring, 471 symbols

## Remaining (future enhancements)

Order Book Intelligence (not yet built)
Concall audio/transcript AI analysis (not yet built)
Extended shareholding backfill pre-Q1FY24 (NSE XBRL archive limited availability)

---

## Dependencies

Stock Intelligence

---

# Platform Modules

---

# Module 07

AI Platform

---

## Category

Platform

---

## Status

COMPLETE — Phases 12/13/14/D (2026-07-09)

---

## Completion

100%

---

## Priority

High

---

## Purpose

Provide AI-powered analysis and interaction.

---

## Implemented (Phases 12-14 + D)

Phase 12 ML: XGBoost+LightGBM, 24 features, 4 outputs (accumulation/bull_run/combined scores)
Phase 13 RAG: FAISS+BM25 hybrid, 6 domain indexes, RRF retrieval
Phase 14 Chatbot: Groq llama-3.3-70b-versatile (primary), multi-provider fallback via llm_client.py; 11 tools; /api/chat endpoint
Phase D Chat UI: ChatPage.tsx, session-aware, 6 suggested prompts
Phase P020: shadow-only career/education/wealth governance bundle with D10 validation and no runtime activation

Agents: intent_router.py, chat_engine.py, tools/ registry; tool calling in OpenAI/Groq format

---

# Module 08

GUI Platform

---

## Category

Platform

---

## Status

COMPLETE — Phases 10/11/B/CH (2026-07-09)

---

## Completion

100%

---

## Priority

Medium

---

## Purpose

Provide visualization and user interaction.

---

## Architecture

Full spec: `docs/architecture/GUI_IMPLEMENTATION_PLAN.md` (FULLY IMPLEMENTED)

Stack: React 18 + TypeScript + Vite + Inline styles (C.* token objects) + TanStack Query v5 + Zustand + React Router v6
Charts: Recharts (flows) + KLineChart Pro v0.1.1 klinecharts v9.8.12 (OHLCV)
Custom indicators: VOLMain, VWAP, Supertrend, HMA in frontend/src/indicators/customIndicators.ts
Backend: FastAPI + Uvicorn (port 8001)
Frontend dir: frontend/ (port 5173)
Real-time: WebSocket live flow ticker

All build phases GUI-1 through GUI-14+ COMPLETE.

---

## Implemented Components (15 pages)

Dashboard Framework (Capital Flow Cascade, Regime Card, Flow Cards) — COMPLETE
Sector Heatmap (Treemap + rotation signals) — COMPLETE
OHLCV Charts (KLineChart Pro with custom indicator overlay panes) — COMPLETE
Capital Flow Cascade (Participant -> Sector -> Theme -> Stock) — COMPLETE
AI Chat Interface (Groq-powered analyst modes, session-aware) — COMPLETE
Portfolio Dashboard (sector/theme exposure, P&L, risk matrix) — COMPLETE
Backtesting Page (3 strategies, 5 horizons, Sharpe metrics) — COMPLETE
Research Page (2406-symbol screener, comparator, notes) — COMPLETE
Execution Page (order blotter, risk dashboard, signal recommender) — COMPLETE
Admin Page (auth config, system health) — COMPLETE
Broker Page (Dhan sync, positions) — COMPLETE

---

# Module 09A

Symbol Change History (Phase 17)

---

## Category

Platform — Foundation

---

## Status

COMPLETE — Phase 17 (2026-07-09)

---

## Completion

100%

---

## Priority

Very High (data integrity prerequisite for all backtesting)

---

## Purpose

Download and maintain NSE historical symbol rename records. 1038 renames on file
(e.g., IIFLWAM -> 360ONE, BIRLA3M -> 3MINDIA). Without this, historical bhavcopy
lookups for renamed symbols return empty data, causing silent errors in backtesting.

---

## Files

engines/foundation/symbol_change_engine.py
data/NSE/equity_master/symbol_change_history.csv (company_name, old_symbol, new_symbol, change_date)

## Source

NSE archives open endpoint — no auth required. ~1038 records.

---

# Module 09B

Corporate Announcements Intelligence (Phase 18)

---

## Category

Platform — Corporate Intelligence

---

## Status

COMPLETE — Phase 18 (2026-07-09)

---

## Completion

100%

---

## Priority

Very High

---

## Purpose

Download and classify NSE corporate announcements (entirely separate from corporate actions).
Provides qualitative management signals: Press Releases, Analyst/FII Meet outcomes,
Board Meeting outcomes, SEBI Takeover + Insider Trading disclosures, Trading Window closures.
Scale: RELIANCE=3313, TCS=3321, HDFCBANK=2306 announcements each.

---

## Files

engines/corporate/announcement_intelligence_engine.py
data/intelligence/company_announcements.csv (50,000+ rows expected)
data/intelligence/announcement_signals.csv (per-symbol scores)

## Source

NSE API: GET /api/corporate-announcements?index=equities&symbol={symbol}

---

# Module 09

Daily Intelligence Refresh (Phase 19)

---

## Category

Platform — Orchestration

---

## Status

COMPLETE — Phase 19 (2026-07-09)

---

## Completion

100%

---

## Priority

Very High (blocker for all Gen4 portfolio/backtest modules)

---

## Purpose

Run all intelligence engines automatically every market day after 18:00 IST.
Transforms the platform from a static report into a live capital flow radar.

---

## Engine Pipeline (in order)

5A participant_acquisition -> 6A/6B/6C sector flows -> 7A block/bulk deals
-> 18 announcement_intelligence -> 8A price_momentum -> 8B bull_run_probability
-> 12 ml_scorer -> 13 RAG index_updater -> 9 alert_engine

## Files

engines/orchestration/daily_refresh.py -- ordered pipeline, per-stage error isolation
engines/orchestration/refresh_scheduler.py -- APScheduler 18:00 IST weekday trigger
engines/orchestration/refresh_monitor.py -- staleness checker, refresh_log.csv output

---

# Generation 4 Modules

---

# Module 10

Portfolio Engine (Phase 20)

---

## Category

Platform — Investment

---

## Status

COMPLETE — Phase 20 (2026-07-09)

---

## Completion

100%

---

## Priority

High

---

## Purpose

Track real positions against intelligence signals. Sector/theme exposure analysis
and unrealised P&L from bhavcopy parquet cache prices.

---

## Files

engines/portfolio/position_engine.py
engines/portfolio/exposure_engine.py
engines/portfolio/pnl_engine.py
backend/routers/portfolio.py
data/portfolio/positions.csv, portfolio_snapshot.csv
Frontend Portfolio page

---

# Module 11

Backtesting Framework (Phase 21)

---

## Category

Platform — Validation

---

## Status

COMPLETE — Phase 21 (2026-07-09)

---

## Completion

100%

---

## Priority

High (gate before live execution)

---

## Purpose

Replay historical bull_run signals against actual returns. Quantify signal quality
before any real capital is deployed. Hard prerequisite for Phase 22.

---

## Files

engines/backtest/signal_backtester.py
engines/backtest/strategy_engine.py
engines/backtest/performance_engine.py
data/intelligence/backtest_results.csv, strategy_performance.csv
Frontend Backtest page

---

# Module 12

Broker Adapter — Read-Only (Phase 22)

---

## Category

Platform — Integration

---

## Status

COMPLETE — Phase 22 (2026-07-09)

---

## Completion

100%

---

## Priority

High

---

## Purpose

Sync live Zerodha positions into portfolio engine. Abstract adapter interface
(BrokerAdapter base class) ensures Dhan/Upstox can plug in later.

---

## Files

engines/broker/base_adapter.py
engines/broker/zerodha_adapter.py (Kite Connect)
engines/broker/position_sync.py
Env: ZERODHA_API_KEY, ZERODHA_API_SECRET, ZERODHA_ACCESS_TOKEN

---

# Module 13

Research Platform (Phase 23)

---

## Category

Platform — Research

---

## Status

COMPLETE — Phase 23 (2026-07-09)

---

## Completion

100%

---

## Priority

Medium

---

## Purpose

Investment thesis library. Record reasoning per position, auto-validate quarterly
against financial results, shareholding changes, and management signals.

---

## Files

engines/research/thesis_engine.py
engines/research/thesis_validator.py
engines/research/report_engine.py (weekly Telegram digest + PDF)
data/research/theses.csv, thesis_scores.csv
Frontend Research page

---

# Module 14 (was Execution Platform — renamed for Gen4)

Execution Platform — Live Trading (Phase 24)

---

## Category

Platform — Execution

---

## Status

COMPLETE — Phase 24 (2026-07-09)

---

## Completion

100%

---

## Priority

Medium

---

## Purpose

Place real orders via broker adapter. Paper mode must run 4 weeks (Sharpe > 0.8)
before live_trader.py is enabled by LIVE_TRADE_MODE=true.

---

## Files

engines/execution/paper_trader.py
engines/execution/order_manager.py (state machine)
engines/execution/risk_engine.py (limits, concentration, drawdown stop)
engines/execution/live_trader.py (gate: LIVE_TRADE_MODE=true)
Frontend Execution page (order blotter, risk dashboard)

---

# Module 15 (was Commercial Platform — renumbered for Gen4)

Commercial Platform (Phase 25)

---

## Category

Platform — Commercial

---

## Status

COMPLETE — Phase 25 (2026-07-09)

---

## Completion

100%

---

## Priority

Low (last phase)

---

## Purpose

Multi-user productization: JWT auth, plan tiers, per-user data isolation, payments.

---

## Files

backend/auth/ (JWT, bcrypt, user CRUD)
backend/subscriptions/ (Free/Pro/Institutional tiers, feature gates)
frontend/auth/ (login, subscription management)
Stripe or equivalent payment integration

---

# Module 14

ML Intelligence Layer

---

## Category

AI / ML

---

## Status

COMPLETE (Phase 12, 2026-06-30)

---

## Completion

100%

---

## Priority

High

---

## Purpose

Replace heuristic scoring with trained ML models for accumulation detection, sector rotation prediction, bull run probability, company classification, and anomaly detection.

---

## Planned Models

Accumulation Detection Model (XGBoost + LightGBM ensemble)

Sector Rotation Prediction Model (LightGBM multi-class, 29 sectors)

Bull Run Probability Model (Ensemble: XGBoost + LightGBM + Logistic)

Anomaly Detection Model (Isolation Forest + Z-Score)

Company Classification Model (NLP via sentence-transformers + cosine similarity)

Feature Engineering Pipeline (shared across all models)

---

## Key Features (Accumulation Model)

volume_ratio_20d, delivery_pct, fii_net_5d, dii_net_5d, pro_net_5d, rsi_14, rs_vs_nifty50_20d, oi_change_pct, pcr

Target: price_up_10pct_in_20d (binary)

---

## Planned Engines

engines/ml/accumulation_model.py

engines/ml/sector_rotation_model.py

engines/ml/bull_run_model.py

engines/ml/anomaly_detector.py

engines/ml/classification_model.py

engines/ml/feature_engineering.py

engines/ml/model_registry.py

---

## Build Phases

ML-1: Feature engineering pipeline (after Phase 4A)

ML-2: Accumulation detection model

ML-3: Company classification model (NLP)

ML-4: Sector rotation prediction model

ML-5: Bull run probability model (ensemble)

ML-6: Anomaly detection model

---

## Data Paths

data/intelligence/ml_features/ — pre-computed features (Parquet, date-partitioned)

data/intelligence/ml_models/ — trained model artifacts (.pkl)

data/intelligence/scores/ — daily ML scores per symbol

---

## Dependencies

Fundamental Intelligence (Module 06)

Stock Intelligence (Module 05)

Phase 4A must be complete before ML-1 can start

---

## Architecture Reference

docs/architecture/ML_AI_CHATBOT_ARCHITECTURE.md (Section 2)

---

# Module 15

AI Knowledge Base (RAG)

---

## Category

AI / ML

---

## Status

COMPLETE (Phase 13, 2026-06-30)

---

## Completion

100%

---

## Priority

High

---

## Purpose

Index all platform intelligence outputs into a FAISS vector store with hybrid retrieval (dense + BM25) so AI agents can retrieve verified, platform-specific context before generating answers.

---

## Planned Components

FAISS Vector Indexer (6 domain indexes: market, sectors, themes, stocks, fundamentals, research)

Sentence-transformers Embedder

Hybrid Retriever (Dense + BM25 → Reciprocal Rank Fusion)

Context Builder (assembles retrieved chunks into LLM prompts)

Document Chunker (splits intelligence outputs by type and frequency)

---

## Indexed Sources

Daily institutional flow summaries

Sector / theme heatmaps and scores

Stock accumulation scores

Quarterly financial results

Corporate action events

Market regime history (rolling 90-day window)

Research reports

---

## Build Phases

RAG-1: FAISS indexer + embedder

RAG-2: Hybrid retriever (dense + BM25)

RAG-3: Context builder + prompt assembly

---

## Data Paths

data/intelligence/rag/ — FAISS indexes (market.faiss, sectors.faiss, themes.faiss, stocks.faiss, fundamentals.faiss, research.faiss)

---

## Dependencies

All intelligence engines (Modules 01–06)

ML Intelligence (Module 14) — ML scores indexed here

RAG-1 can start after Phase 3B outputs exist (available now)

---

## Engines Directory

engines/ai/knowledge/

---

## Architecture Reference

docs/architecture/ML_AI_CHATBOT_ARCHITECTURE.md (Section 3)

---

# Module 16

Chatbot Platform

---

## Category

AI / ML

---

## Status

COMPLETE (Phase 14, 2026-06-30)

---

## Completion

100%

---

## Priority

High

---

## Purpose

Conversational AI interface that routes user queries to specialized agents backed by live data tools, platform RAG, and Groq llama-3.3-70b-versatile (multi-provider fallback via llm_client.py).

---

## Planned Components

Intent Router (regex + LLM-based classification → agent mapping)

7 Specialized Agents (Market, Sector, Theme, Stock, Portfolio, Research, Dev CTO)

Tool Registry (live data access mid-conversation: sector flows, stock scores, market regime)

Conversation Memory (short-term: last 20 turns; long-term: user preferences)

WebSocket Session Management (/ws/chat/{session_id})

React Chat UI (GUI-9 in GUI plan)

Groq LLM Integration (llama-3.3-70b-versatile primary; Cerebras/Gemini/OpenRouter fallback via llm_client.py)

---

## 2026-08-04 Extension Addendum

Veda research foundation has started without replacing the existing chatbot
stack:

- Phase 0 complete -- chat contracts, capability discovery endpoint,
  research/attachment/MCP feature flags, future upload/cache paths
- Phase 1 complete -- new `engines/ai/research/` layer with pluggable
  provider abstraction, `ddgs` as the first provider, TTL cache, and
  explicit `research_mode` support in `ChatEngine`
- Phase 2 complete -- full chat and floating widget now expose a research
  toggle, Veda shows when outside research was used, and research trigger
  reasons are logged for analytics/audit
- Phase 3 complete -- chat now supports attachment upload, server-side file
  extraction, safe prompt injection, and image vision fallback when the
  runtime supports it
- Phase 4 complete -- both chat surfaces now show answer basis, confidence,
  and outside-source links/dates in the actual message UI
- Phase 5 complete -- reviewed save-to-knowledge flow now requires explicit
  approval, stores traceable records, and makes approved memory immediately
  reusable by Veda
- Phase 6 complete -- Veda can now inspect local MIT-licensed repos in a
  controlled review flow, keep license evidence visible, and save only
  approved capability notes back into reusable memory
- Phase 7 complete -- Veda now keeps Python-first research as the default path
  but can fall back to configured MCP research servers through a lightweight
  stdio client when the primary provider cannot return a usable answer
- Phase 8 implementation complete -- fallback hardening is in place, chat API
  coverage is wider, frontend capability sync is tighter, and the rollout
  checklist for the later human browser/mic QA round is now documented
- Phase 8 audit follow-up complete -- research runtime readiness now reaches the
  frontend honestly, the research toggle shows a true unavailable state when
  outside lookup is down, and focused React coverage now exists for the shared
  store, evidence layer, and both Veda chat surfaces
- The currently approved Veda research rollout plan is now fully implemented

## 2026-08-09 Voice Stability Fixes

Veda voice platform stability fixes applied after Kiro AI tool incident:

- **start.ps1**: Non-blocking voice warmup, py -3.11 probe reorder, debug
  logging, startup error capture — backend now starts reliably
- **voice.py**: `asyncio.create_task()` for edge-tts warmup (no more startup
  hang), English Neerja rate 0% -> +10%, MAX_TTS_CHARS 900 -> 1500,
  MAX_SPOKEN_SENTENCES 5 -> 8, empty-text fallback, TTS debug logging
- **vedaStore.ts**: Web Speech API `onerror` surfaces actual error codes,
  `start()` catch shows mic permission message

Affected code paths:

- `backend/routers/chat.py`
- `backend/routers/voice.py`
- `engines/ai/attachments/`
- `engines/ai/chatbot/chat_engine.py`
- `engines/ai/capabilities/service.py`
- `engines/ai/knowledge/review_service.py`
- `engines/ai/research/`
- `engines/ai/research/mcp_client.py`
- `engines/ai/research/providers/mcp_provider.py`
- `engines/common/config.py`
- `engines/common/llm_client.py`
- `frontend/src/api/client.ts`
- `frontend/src/components/veda/KnowledgeReviewPanel.tsx`
- `frontend/src/components/veda/MessageEvidence.tsx`
- `frontend/src/components/veda/RepoCapabilityReviewPanel.tsx`
- `frontend/src/components/veda/VedaWidget.tsx`
- `frontend/src/pages/ChatPage.tsx`
- `frontend/src/store/vedaStore.ts`
- `requirements.txt`
- `start.ps1`
- `docs/governance/VEDA_PHASE8_ROLLOUT.md`
- `tests/test_veda_chat_router.py`
- `tests/test_veda_mcp_provider.py`

---

## Example Interactions

"Which sectors are seeing FII accumulation this week?" → sector_agent → RAG + live tool call

"Why is RELIANCE moving up?" → stock_agent → accumulation score + FII flow + corporate events

"Review my portfolio: RELIANCE×100, HDFCBANK×200, TCS×50" → portfolio_agent → exposure analysis

---

## Build Phases

CB-1: Intent router + base agent

CB-2: All 7 specialized agents

CB-3: Tool registry (live data)

CB-4: Conversation memory

CB-5: WebSocket session management

CB-6: React chat UI integration (GUI-9)

---

## Dependencies

AI Knowledge Base (Module 15)

GUI Platform (Module 08, GUI-9)

GROQ_API_KEY env var for chatbot; ANTHROPIC_API_KEY retained for Phase 16 sentiment only

---

## Engines Directory

engines/ai/chatbot/

---

## Architecture Reference

docs/architecture/ML_AI_CHATBOT_ARCHITECTURE.md (Section 4)

---

# Current Development Priority (2026-07-09)

**ALL PHASES COMPLETE.** The Investment Operating System is live.

Platform is in incremental improvement mode. Next priorities:
- Theme Intelligence expansion (currently 35% — rotation engines not yet built)
- Concall transcript AI analysis (Phase 16 gap)
- Order Book Intelligence
- ADR-022 (next architecture decision)

---

# Current Platform Completion (2026-07-09)

Intelligence Cascade (Phases 1-8):           100%
Application + AI Layer (Phases 9-16):        100%
Investment Operating System (Phases 17-25):  100%
Gen6 Phases (FPI/KU/AF/CH/TI/SH/UI-S):      100%
Platform Overall:                            100% of full vision complete

---

# Current Focus

The platform delivers the full capital flow cascade:

```text
Participant (FII/DII/PRO/CLIENT)
    ↓
Sector (29 sectors, 74k rows)
    ↓
Theme (35% — rotation engines planned)
    ↓
Stock (2441 symbols, ML scores)
    ↓
Portfolio + Execution (live orders via Dhan)
```

All development efforts target incremental intelligence improvements.

---

# Long-Term Vision

Build a complete Capital Flow Intelligence Platform capable of:

Tracking Capital

↓

Identifying Opportunities

↓

Explaining Opportunities

↓

Managing Portfolios

↓

Executing Trades

↓

Monitoring Outcomes

through a unified AI-powered investment operating system.

---

# Module 17

Alert System

---

## Category

Application Layer

---

## Status

COMPLETE (Phase 9, 2026-06-30)

---

## Completion

100%

---

## Priority

Very High

---

## Purpose

Push distilled intelligence to the user as Telegram notifications without requiring app access.
7 alert types covering regime changes, bull run signals, block deals, sector rotation, catalysts, and daily digest.

---

## Planned Engines

alerts/alert_engine.py — evaluate 7 alert conditions, generate alert objects with priority

alerts/alert_store.py — JSON cooldown tracking, dedup by (symbol, alert_type), 48h cooldown

alerts/telegram_bot.py — send + format messages, handle /mute /watchlist /regime commands

alerts/daily_digest.py — build daily summary at 18:30 IST (regime + sectors + stocks)

alerts/alert_scheduler.py — APScheduler: digest at 18:30, signal checks at 19:00 IST

---

## Alert Types (Priority Order)

P1 CRITICAL: Market regime change (DISTRIBUTION -> NEUTRAL etc.)

P2 HIGH: New STRONG_CANDIDATE (bull_run_score >= 65)

P3 HIGH: Large block/bulk deal (inst_net_value_cr > 100Cr)

P4 MEDIUM: Sector rotation signal (EARLY_ROTATION or STRONG_ACCUMULATION)

P5 MEDIUM: Upcoming catalyst (event within 24h)

P6 MEDIUM: Smart money vs retail divergence (> 40)

P7 LOW: Daily digest (18:30 IST, market days only)

---

## Packages

python-telegram-bot==21.*, APScheduler==3.*

---

## Env Vars

TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

---

# Module 18

FastAPI Backend + React GUI

---

## Category

Application Layer

---

## Status

COMPLETE (Phase 10+11, 2026-07-02)

---

## Completion

100%

---

## Priority

High

---

## Purpose

Serve all intelligence data as REST + WebSocket API. Required before GUI can display real data.
Also exposes tool endpoints for the Chatbot tool registry.

---

## Planned Routes

GET /api/v1/market/regime — latest regime + participant scores

GET /api/v1/market/history?days=30 — regime time series

GET /api/v1/sectors/ — all 29 sectors + rotation signals

GET /api/v1/sectors/{sector}/flow — sector capital flow history

GET /api/v1/stocks/watchlist?label=EMERGING — filtered watchlist

GET /api/v1/stocks/{symbol} — full intelligence snapshot

GET /api/v1/stocks/{symbol}/history — OHLCV from bhavcopy

GET /api/v1/participant/flows?days=90 — FII/DII/PRO/CLIENT flow scores

GET /api/v1/corporate/deals?min_cr=50 — institutional deal signals

GET /api/v1/corporate/events?days=30 — upcoming catalysts

POST /api/v1/chat/ — proxy to chatbot engine

WS /ws/live — push regime/sector changes, new signals

---

## Architecture

FastAPI app + Uvicorn ASGI

In-memory CSV cache reloaded every 60 min via APScheduler

Pydantic v2 response models

No database — intelligence files are the source of truth

---

## Packages

fastapi, uvicorn[standard], pydantic

---

## Directory

backend/

---

# Module 19

AstroFinance / Vedic Intelligence Layer

---

## Category

Intelligence Layer

---

## Status

ACTIVE (Phase AF-2/KU-1/KU-2/KU-3 built pre-2026-07; Phase ASTRO-FIX
correctness pass 2026-07-15 — see ADR-022)

---

## Completion

70% (core engines complete and correctness-fixed; Bhava Phal, Ashtakavarga,
Shadbala, signal validation, and Trade Conviction integration are open —
see ADR-022 roadmap)

---

## Priority

Medium (experimental signal layer, not yet in the core recommendation path)

---

## Purpose

Apply Vedic/Parashari astrology and W.D. Gann price-time analysis to two
distinct signal types: (1) a daily sector-wide planetary transit signal,
and (2) a per-stock natal ("Kundli") chart cast for the stock's own
listing/IPO moment, treated as a mundane-astrology "birth". A third path
computes personal natal charts for the chatbot's Kundli feature, sharing
the same calculation core as the stock path since Phase ASTRO-FIX.

---

## Engines

**AstroEngine** (`engines/intelligence/astro_engine.py`) — daily sector
transit signal. Swiss Ephemeris FLG_SIDEREAL (Lahiri), True Node, planet
dignity + aspects + Moon phase + eclipse proximity -> `astro_signals.csv`
(31 sectors) + `market_astro_context.json`. This is the "Astro" score
shown in the 8-gauge stock header — identical for every stock in a sector.

**KundliEngine** (`engines/intelligence/kundli_engine.py`) — per-stock,
per-human, and per-country natal charts. Swiss Ephemeris, exact Lahiri
ayanamsha, Whole Sign houses, 12 divisional charts (vargas), 3-level
Vimshottari Dasha, 8 classical yogas, financial house reinterpretation
(2H/5H/8H/10H/11H). Stock charts use listing date + 10:00 IST (NSE's
documented Special Pre-Open Session end time, not an arbitrary guess —
see ADR-022) + exchange city as the "birth". This is the canonical
calculation core — `kundli_calculator.py` (below) now delegates to it.

**GannEngine** (`engines/intelligence/gann_engine.py`) — W.D. Gann Square
of 9, Gann Fan angles, planetary price lines, time cycles. Numerology
riding on planetary longitude, not astrology proper. Depends on
`kundli_signals.csv` + `price_momentum.csv` -> `gann_signals.csv`.

**KundliInterpretator** (`engines/intelligence/kundli_interpretator.py`)
— narrative layer over KundliEngine's raw chart; optional LLM-generated
summary via `engines/common/llm_client.py`.

**kundli_calculator.py** (`engines/ai/chatbot/tools/`) — personal Kundli
for the chat tool (Panchang, doshas, Lal Kitab remedies, city geocoding,
functional-nature/yogakaraka analysis, full formatted report). Since
Phase ASTRO-FIX, its position/Ascendant/ayanamsha math delegates directly
to `KundliEngine` rather than a separate PyEphem pipeline — the two
calculators can no longer disagree on the same chart.

---

## Data Paths

data/intelligence/astro_signals.csv — 31 sectors, regenerated daily

data/intelligence/market_astro_context.json — market-wide pulse + ayanamsha used

data/intelligence/kundli_signals.csv — 2,053 NSE stocks (bulk-run 2026-07-15)

data/intelligence/kundli/{symbol}_kundli.json — per-symbol chart cache

data/intelligence/gann_signals.csv — 2,052 stocks

data/intelligence/rag_knowledge/faiss/faiss_ASTRO.index.retired — orphaned
index (source PDFs unavailable), retired not deleted; see ADR-022

---

## Known Gaps (tracked, not yet built — see ADR-022)

No Bhava Phal (full 12-house prediction) for stocks — only 5 houses feed
the score today. No Ashtakavarga or Shadbala (planetary strength). No
Varshphal (annual chart). Not wired into `trade_conviction_engine.py` —
zero influence on the platform's actual recommendations as of this entry.
`retriever.py`'s `DOMAIN_KEYWORDS` never routes to the ASTRO RAG domain
even when repopulated — a separate small fix needed alongside any
re-ingestion.

---

## Dependencies

pyswisseph, ephem (both in requirements.txt since Phase ASTRO-FIX)

equity_master.csv (listing dates), price_momentum.csv (Gann prices)

---

## Engines Directory

engines/intelligence/ (astro_engine.py, kundli_engine.py, gann_engine.py,
kundli_interpretator.py), engines/ai/chatbot/tools/ (kundli_calculator.py,
kundli_life_guide.py, kundli_interpreter.py)

---

## Architecture Reference

docs/modules/ASTRO.md, docs/decisions/ADR-022-AstroFinance-Vedic-Intelligence-Layer.md

---

# Module 20

RSI Cross (native research module)

---

## Category

Platform - Research

---

## Status

PHASES 0-3 + CA DATA-QUALITY + AUTH HARDENING + BROKER MCP ADDENDUM COMPLETE - 2026-12-25 (Phases 0-1 completed 2026-12-24/25; external operator follow-ups listed below)

---

## Completion

100% phase scope (engine + DuckDB store + NSE MCP live layer + FastAPI API +
refresh stage + native React workspace + shared lightweight-charts chart with
RSI pane + saved screens + CA acquisition/parser refresh + legacy pre-2016
split/combo backfill rebuilding all platform price history + axios-only auth
hardening (AuthGate/401/logout/SSE) + Phase 3 slice 1: TTS prefetch
lazy-gating + DataControl dynamic 44-stage status/no mount kill/RSI Cross
data-quality card + Settings live provider health/config + Portfolio
broker-sync strip + Phase 3 slice 2: ADR-026 broker evaluation decision
(Dhan-first REST/WebSocket entitlement-gated, no broker MCP) + production auth
preflight/runbook/config hardening + broker MCP addendum (ADR-027: Dhan MCP
OAuth 2.1 PKCE + Zerodha Kite MCP OAuth 2.1 PKCE + HDFC Sky MCP Login/2FA
read-only connections, encrypted auth store, allowlists incl. Kite tool+mode
guards, sync engine/fabric/UI integration) + broker live-sync fixes (Dhan
action-based text parsing + UTF-8 SSE + local LTP enrichment, overlay
confidence_score_12m 500 fix, Portfolio broker-snapshot merge + NaN-safe JSON,
live Dhan 184-holding sync verified) + multi-broker books/positions/redesign
(ADR-028: sync all connected brokers into per-broker holdings + positions
snapshots, HDFC net_holding_quantity incl. pledged/MTF shares, F&O/intraday
position ingestion for all providers, aggregated all-books summary with broker
tabs + Ledger tab, dense Broker/Portfolio redesign; live verified Dhan 184 +
HDFC Sky 56 = 240 holdings, 220 unique combined symbols, ₹54.37L value); 51 RSI
backend / 66 CA regression / 12 auth-governance / 9 production-auth / 19
broker-mcp / 9 broker-holdings-portfolio / 69 frontend tests; operator
follow-ups: reconnect Dhan MCP when current access token expires (refresh token
consumed during debugging), complete Zerodha Kite OAuth + sync check (HDFC Sky
live verified; both accounts report 0 open positions so non-empty F&O position
parsing is unit-tested only), Dhan Data API activation (REST/intraday),
production deployment env/HTTPS auth enablement)

---

## Priority

High

---

## Purpose

Native rebuild of the standalone RSI Cross Screener inside the platform:
TradingView-style RSI(14) + SMA(14) of RSI crosses for NSE cash equities and
stock futures (EOD + market-hours-gated live cash snapshot). Read-only research
semantics; no broker orders. Old standalone Flask repo at `D:\Projects\rsi-cross`
was deleted on 2026-12-29 after native parity (2.66 GB freed); no old data is
imported and no runtime/data dependency remains. Native module is authoritative.

---

## Phase 1 Delivered (2026-12-25)

- `engines/rsi_cross/` package: `indicators.py`, `futures_builder.py` (legacy
  `FUTSTK` + UDiFF `STF`, nearest expiry > 3 days, ratio back-adjustment,
  split/bonus adjustment from platform derived corporate actions, suspicious
  drop detector), `cash_loader.py`, `nifty.py` (nselib + yfinance fallback,
  SMA200 regime), `nse_mcp.py` (read-only live client), `store.py` (DuckDB
  schema `rsi-cross-1.0`, reconciliation validation, atomic replace),
  `builder.py` (full/incremental CLI), `service.py`.
- `backend/routers/rsi_cross.py` registered in `backend/main.py` with
  `Depends(require_auth)`: `/api/rsi-cross/{status,dashboard,screener,export.csv,
  symbols/{slug},cash/rows,cash/pulse,live-quotes,live/{slug},lookup}`.
- Refresh stage `1G_rsi_cross` wired into `engines/orchestration/daily_refresh.py`
  after `1F_stock_history` (incremental when DB exists); DataControl labels and
  `/api/data/status` (`rsi_cross`) updated.
- Real-data full build (2026-12-24): 1,256 F&O files -> 721,505 contracts ->
  249,615 continuous bars (307 historical symbols), 218 active F&O stock
  futures, 436 snapshots (1D/1W), 107,687 cash bars, 1,262 Nifty days; runtime
  493.85s full / incremental re-read 6 overlap files; Nifty Above SMA200;
  11 daily cross-ups / 13 cross-downs. Real NSE MCP live quote verified.
- Data-quality guardrail: builder flags one-day futures drops <= -25% after
  corporate-action adjustment (`suspect_drops` + warning in meta/status; 14
  events on current data) because platform corporate-actions derived data ends
  2026-08-31 and misses recent splits/bonus/demergers. No raw data edited; refresh
  corporate actions (or verified overrides) and rebuild to correct affected
  symbols.
- Tests: 47 passed under `tests/rsi_cross/`; `py_compile` clean; frontend
  tsc + 29 Vitest tests pass.

---

## Phase 2 Delivered (2026-12-25)

- Extracted the StocksPage in-page lightweight-charts chart into
  `frontend/src/components/platform/SharedPriceChart.tsx`; StocksPage and RSI
  Cross share it (7 timeframes, Reset, Snapshot, OHLCV footer, markers).
  RSI mode adds RSI(14)/SMA(14) pane + recent cross arrows, hides intraday
  buttons and has no KLineChart Pro/fullchart link.
- `/api/charts/ohlcv?mode=rsi_futures` reads the RSI Cross DuckDB continuous
  futures for 1D/1W/1M/3M and returns bars with RSI/SMA/cross flags; cash mode
  unchanged.
- Native dark React workspace at `/rsi-cross` (Market Desk dashboard),
  `/rsi-cross/screener` (Live cash / Futures EOD, filters, sort, pagination,
  Cash LTP, CSV export, saved screens), `/rsi-cross/symbol/:slug` (metrics,
  shared chart + RSI pane, recent crosses/bars). AppShell nav entry **RSI Cross**.
- Saved screens: SQLite `data/rsi_cross/saved_screens.sqlite3` (per-user,
  admin/trader) + GET/POST/DELETE `/api/rsi-cross/screens`.
- Data-quality warning banner + suspect badges surfaced in dashboard, screener
  and symbol pages (no auto-adjust, no exclusion).
- Verified: backend `tests/rsi_cross` 51 passed; frontend tsc clean + 9 files /
  36 Vitest tests pass; Playwright E2E dashboard/screener/symbol/shared-chart
  regression with zero horizontal overflow at 1514x723 and 1366x768.
- Remaining: 12 suspect-drop symbols (demergers/schemes or no CA row; flagged);
  Phase 3 DataControl/Settings/Portfolio functional revamp; broker MCP/REST
  spike.

---

## Data-Quality Refresh (2026-12-25)

- Root cause fixed: `1C_corp_actions` silently swallowed a Brotli decode error
  since 2026-08-03 and exited 0. Added `engines/common/nselib_compat.py`
  (`disable_brotli()`, shared with RSI Nifty helper), made `fetch_year` raise
  `CorporateActionsFetchError` on failure/empty, made `main()` exit 1, and made
  current-year snapshots atomically replace stale rows.
- Parser fix: non-equity bonuses (`Bonus Ncrps`, `Bonus Preference Shares`,
  `Bonus Debentures`) are no longer equity `BONUS`; `BONUS_SPLIT` flags fixed.
  This removed false adjustments for TVSMOTOR (false +403% jump on 2025-08-25),
  ZEEL, NTPC, DRREDDY, COROMANDEL, RADIOCITY, TVSHLTD and excluded new SIYSIL
  and TVSHLTD NCRPS rows.
- Refreshed platform CA data: 2026 raw rows 1,085 -> 2,099; master/derived
  42,317 -> 43,331; max ex-date 2026-12-30; adjustable actions 1,139 -> 1,161
  (BOSCHLTD bonus 3:1 + FV split 10->2, TECHM bonus 1:1 added).
- Rebuilt: `price_adjustment_engine --full` 7,953 files / 0 errors;
  `stock_history_builder --full` 5,548 symbols through 2026-12-24; RSI Cross
  incremental build 63.9s with same counts (721,505 contracts / 249,615 bars /
  218 active / 436 snapshots / 107,687 cash bars / 1,262 Nifty days; Above SMA200).
- Verified: BOSCHLTD 2026-12-22 2,736.75 -> 2026-12-23 3,270.00 (+19.5%);
  TECHM 2026-11-27 906.95 -> 2026-11-30 950.50 (+4.8%); TVSMOTOR 2025-08-22
  3,294.60 -> 2025-08-25 3,284.70 (-0.3%). RSI DB consecutive-day >+30% jumps
  0; suspect drops 14 -> 12 (BOSCHLTD/TECHM cleared). Remaining 12 are
  demergers/schemes or events without a clean NSE ratio (ABFRL, VEDL, PEL,
  SIEMENS, TATAMOTORS, POLICYBZR, ZEEL, IEX, ADANIENT x2, INDUSINDBK, RECLTD),
  still flagged in status/UI (no auto-adjust/exclusion).
- Tests: 23 new regression tests in `tests/test_corporate_actions_refresh.py`;
  live `/api/rsi-cross/status` auto-reloads the rebuilt DB and reports 12
  suspect drops.
- Legacy pre-2016 parser backfill (2026-12-25): expanded split regex for old
  NSE wordings (Fv Split Rs.10/- To Rs.2/, optional PER/PER SHARE/EACH, spaced/
  dotted Rs forms, missing spaces); non-equity/unit schemes remain unadjusted.
  Derived transitions: 243 NA -> SPLIT, 18 BONUS -> BONUS_SPLIT, 4 DIVIDEND ->
  SPLIT (EMAMILTD, KCP, TATASTLBSL, UNICHEMLAB), 0 regressions; adjustable
  actions 1,161 -> 1,408. All 209 events checkable in raw bhavcopy matched
  expected price ratios (0 >40% deviation). Rebuilt price adjustment (7,953
  files, 0 errors), stock history (5,548 symbols, 2026-12-24) and RSI Cross
  (counts and 12 suspects unchanged; legacy ex-dates <= 2015-03-23 are outside
  the 5-year window). Verified smooth DPSCLTD (+9.58% on 2011-12-15 vs -89%),
  TITAN (+6.65%), ONGC, SBIN, KCP, EMAMILTD, UNICHEMLAB, M&M, HINDZINC.
  Parser tests now 66 in `tests/test_corporate_actions_refresh.py`.

---

## Auth Hardening (Platform-wide, 2026-12-25)

- Converted all **67** raw `fetch()` calls (12 page/store files) to the shared
  axios `api` client and removed the obsolete global `window.fetch` wrapper in
  `main.tsx`; `chatApi` shares the same auth interceptor.
- Added AuthGate (`frontend/src/components/auth/AuthGate.tsx`): bootstraps via
  `GET /api/auth/me`, allows through when auth is disabled, redirects
  unauthenticated users to `/login` preserving `from`, fails closed with Retry
  on verification errors. `/login` is public/outside AppShell; logged-in and
  auth-disabled visits redirect appropriately.
- 401 interceptor clears `cfip_token`/`cfip_user`, emits `cfip:auth-expired`
  for non-auth endpoints, and drives AuthGate redirect; React Query skips retry
  on 401/403. Logout now sends the Bearer token via axios (backend revokes the
  session) and clears local state.
- Backend `_PUBLIC` adds `/api/auth/me` and `/api/auth/logout`; `/api/auth/me`
  returns `{enabled:true,user:null}` with auth enabled + no token (HTTP 200)
  and `{enabled:false,user:null}` when auth is off. Added `/api/health` alias
  for the Vite-proxied Settings health card.
- Auth-enabled-safe downloads/streams: Portfolio CSV template via axios blob;
  DataControl backfill/backup SSE via authenticated axios `streamSse` instead
  of EventSource (cannot send Authorization headers).
- Verified: backend `tests/test_auth_governance.py` **12 passed**; frontend
  tsc clean + **10 files / 47 tests passed** (new AuthHardening tests cover
  AuthGate allow/redirect/session, 401 clear+redirect, failed-login isolation,
  logout Bearer header, SSE parsing, login flow/error detail); raw `fetch(` 0
  and EventSource 0 in production src; live browser check auth-disabled across
  13 routes with no auth/session errors or failed `/api` calls; `/login`
  redirects to `/`.
- Live auth-enabled smoke (2026-12-25, **19/19 checks passed**): temp admin +
  trader users created, auth temporarily enabled, then restored. Verified
  anonymous `/api/auth/me` enabled/user-null, anonymous protected API 401,
  browser protected-route redirect -> `/login`, UI login returning to intended
  route (`/rsi-cross/screener`), Admin page/users API 200, Sign out clearing
  session and revoking old token (401), post-logout redirect, login returning to
  `/portfolio`, live session revocation causing SPA API 401 -> session cleared +
  redirect to `/login`, and trader role restrictions (RSI status 200, admin
  users 403, logout revokes token). Expected 401s only (pre-login TTS prefetch +
  deliberate revoked-session call); no page errors. Cleanup: user count 2 -> 2,
  auth config restored to `enabled:false`.
- Docs: `docs/modules/AUTH_HARDENING.md`. Local `data/auth/auth_config.json`
  remains `enabled:false`; temp smoke users/sessions removed from
  `data/auth/users.db`.

---

## Planned Phases

Phase 1: DONE (see above).

Phase 2: DONE (see above).

Auth hardening: DONE (see above; `docs/modules/AUTH_HARDENING.md`); live
auth-enabled smoke passed 2026-12-25.

Phase 3 slice 1: DONE (2026-12-25 — TTS prefetch lazy-gating; DataControl
dynamic full-stage status + mount-kill removal + RSI Cross data-quality card;
Settings live provider health/config + safe `/api/chat/providers`; Portfolio
broker-sync strip; see `docs/modules/RSI_CROSS.md`).

Phase 3 slice 2: DONE (2026-12-25 — broker MCP/REST evaluation decision in
`docs/decisions/ADR-026-Broker-MCP-REST-Evaluation.md` [Dhan-first REST/WebSocket
entitlement-gated; no broker MCP; Zerodha fallback candidate; HDFC Sky rejected
for now; CSV/local-governed/NSE MCP retained]; production auth enablement
runbook/config in `docs/modules/PRODUCTION_AUTH_ENABLEMENT.md` +
`backend/auth/preflight.py`, token-expiry/config-API guards, `/ws/live` auth,
`VEDA_CORS_ORIGINS`; 9 production-auth tests).

Broker MCP addendum (2026-12-25, post-Phase 3, ADR-027): DONE — Dhan MCP
OAuth 2.1 PKCE + refresh, Zerodha Kite MCP OAuth 2.1 PKCE (official
`mcp.kite.trade`, no refresh grant, tool+mode guards blocking order/GTT/alert/
session-logout modes) and HDFC Sky MCP Login tool/2FA read-only broker
connections; encrypted `data/portfolio/broker_mcp_auth.json`; allowlists block
Dhan trading/alerts tools, HDFC createPriceAlert, Kite alerts/open_kite_view
and mutating modes; sync engine prefers active MCP connection; provider fabric
adds `mcp-dhan`/`mcp-hdfc-sky`/`mcp-zerodha-kite`, HDFC Sky is
`PROVIDER_REVIEWED` with 6 capabilities and Kite adds `MCP_OAUTH_PKCE`;
Settings/Broker/Portfolio UI flows; `VEDA_PUBLIC_BASE_URL` +
`VEDA_FRONTEND_URL`; 18 broker-mcp + 5 broker-holdings-portfolio tests,
64 frontend tests; live connect URLs verified (HDFC login URL + pending verify,
Dhan authorize PKCE URL, Kite authorize PKCE URL).

Broker live-sync fixes (2026-12-25 evening, after owner connected Dhan + HDFC
Sky): Dhan MCP read tools are action/payload based and return formatted text →
action guards, holdings/tradebook text parsers, local-cache LTP enrichment, UTF-8
SSE decoding; `confidence_score_12m` overlay tolerance + strict-JSON
`/api/broker/holdings`; `portfolio_engine.rebuild()` merges broker snapshot
positions for symbols not in the transactions ledger (snapshot LTP fallback);
`/api/portfolio` NaN-safe strict JSON. Live verified: Dhan `sync-trades` → DONE
184 holdings / 0 trades (~8.9 s), `/api/broker/holdings` 200 (178 priced),
`/api/portfolio` 200 (184 positions, invested ₹33.31L, value ₹35.25L, P&L
+₹1.94L/+5.82%), browser Broker/Portfolio tables render.

Multi-broker books, positions & redesign (2026-12-25, ADR-028; supersedes
ADR-027's single active-sync-broker rule in part): DONE — `sync_engine.run()`
syncs every connected MCP broker into `broker_holdings_<provider>.csv` /
`broker_positions_<provider>.csv` with combined snapshots rebuilt from connected
brokers; HDFC holding qty uses `net_holding_quantity` (free + pledged/MTF; 56
vs 40 securities) with retry on transient null payload; positions ingestion for
Dhan `portfolio_agent_tool(positions)`, HDFC `fetchPositions(historical|live)`
and Kite `portfolio(mode=positions, view=net)` exposed via
`/api/broker/positions?broker=` and `/api/portfolio.brokers[].open_positions`;
`/api/portfolio` adds per-broker `brokers` + `ledger`, combined summary
aggregated by symbol; `/api/broker/status` adds `brokers`/`positions_count`;
Broker page = 2-line status/toolbar + broker tabs + dense tables + positions
table + collapsible CSV; Portfolio page = compact KPI rail + broker tabs +
Ledger tab + collapsed risk/analytics. Live: `sync-trades` → DONE multi, 240
holdings (Dhan 184 + HDFC Sky 56), 0 positions (both accounts report none),
0 trades (~15.9 s); per-broker endpoints 200; `/api/portfolio` 220 unique
symbols, invested ₹57.97L, value ₹54.37L, P&L -₹3.60L (-6.21%); browser
`/broker` + `/portfolio` verified. Tests: 19 broker-mcp + 9
broker-holdings-portfolio = combined backend 73 passed; frontend 24 tests
re-checked (new BrokerPage.test.tsx); tsc + oxlint clean. Docs: ADR-028,
ADR-027 partial-supersede note, BROKER_MCP_CONNECTIONS, RSI_CROSS.

External operator follow-ups: (1) reconnect Dhan MCP when the current access
token expires (refresh token was consumed during live debugging) and complete
Zerodha Kite OAuth + post-login sync check; non-empty F&O position payloads
unverified live (both accounts report no open positions; Dhan positions text
parser best-effort; 6 Dhan REIT/InvIT holdings absent from local cache valued at
cost; Dhan non-empty tradebook text best-effort); (2) activate Dhan Data API
plan and rerun RX1 validation; (3) set production deployment env/HTTPS
(including `VEDA_PUBLIC_BASE_URL`/`VEDA_FRONTEND_URL`) per the auth runbook
(local stays auth-disabled).

Global Brokers addendum (2026-12-29): DONE - Settings  Broker Integration adds
a separate **GLOBAL BROKERS** section for international / crypto-derivatives
venues (extensible list). Delta Exchange India is integrated in
`engines/broker/rest_brokers.py` (`delta-exchange`) via official read-only
HMAC-signed GET endpoints (`/v2/wallet/balances`, `/v2/positions/margined`;
`api.india.delta.exchange` / testnet), encrypted credentials in
`broker_api_auth.json` with no daily expiry, provider fabric manifest
`delta-exchange` (`POSITIONS`, `FUNDS`), existing multi-broker sync/snapshot
pipeline reused. Limitations: Delta hosted MCP requires allowlisted
client-metadata app registration; REST account reads may need account-read /
Trading permission per Delta docs (dedicated key + IP whitelist recommended);
no holdings/wallet shown as equity holdings (positions only). Tests:
`tests/test_rest_brokers.py` 6 passed (including signed GET + secret safety +
sync); `frontend/src/test/SettingsPage.test.tsx` 18 passed; `tsc -b` clean.

Existing fabric docs: `docs/current-state/veda-market-data-provider-fabric-001/`
and `docs/current-state/veda-market-intraday-provider-access-validation-rx1/`.

---

## Inputs (read-only)

data/NSE/bhavcopy/fno/YYYY/fo_YYYYMMDD.csv

data/NSE/nsecache/stock_history/<SYMBOL>.parquet

data/NSE/adjusted_equity/YYYY/

data/NSE/bhavcopy/equity/YYYY/

---

## Outputs (derived, gitignored)

data/rsi_cross/rsi_cross.duckdb

data/rsi_cross/cache/nifty50_daily.parquet

data/rsi_cross/cache/nse_mcp/

data/rsi_cross/saved_screens.sqlite3 (Phase 2)

---

## Dependencies

mcp>=1.27.2,<2.0.0, duckdb>=1.0.0, pandas, pyarrow, nselib, yfinance, fastapi (existing)

---

## Architecture Reference

docs/modules/RSI_CROSS.md, docs/decisions/ADR-025-RSI-Cross-Native-Integration.md

---

# RECENT DELIVERY UPDATE — 2026-12-29

| Module | Status / Completion | Latest delivery |
|---|---|---|
| Live Index Marquee | COMPLETE (2026-12-29) | `backend/services/live_indices.py` + `GET /api/market/indices`: live NSE allIndices levels/change for 13 indices during 09:15-15:30 IST with NSE MCP fallback, background refresh, stale/holiday guards, 30D fallback, cache-busted `_=<ms>` + no-cache headers, 1s cache, 0.8s refresh wait, 10s failure backoff; `IndicesTicker` 1s polling (background enabled), header-only `NSE LIVE`/`STALE`/`30D` (per-symbol tags removed); PID 22296 at that milestone (current backend PID 12316, 20:00 IST), NIFTY values moving across ~1s polls verified; 10 backend + 4 frontend live tests passed, `vite build` passed; NSE Live source, broker index feeds not wired |
| Today's Futures Playbook | COMPLETE Phase 1 + Paper Book (2026-12-29; PAPER ONLY) | `backend/services/futures_playbook.py` + `GET /api/futures-playbook` + `FuturesPlaybookPage` (`/trade-desk`): EOD long/short plans with trigger/entry zone, ATR/structural stop, T1 1.5R/T2 2.5R, lot-size risk sizing, invalidation, NO TRADE state, uncalibrated boundary, stale F&O warning; `playbook_paper_book.py` + `data/execution/playbook_paper_trades.json` lifecycle ARMED→OPEN→T1_HIT→T2_HIT/STOPPED/SQUARE_OFF/MANUAL_CLOSED/CANCELLED/EXPIRED with Paper Book UI, MTM P&L/R, Refresh prices/Close/Cancel; VEDL SHORT live smoke verified; live **Live price** metric on each plan card via `GET /api/futures-playbook/quotes` sourced from **NSE MCP cm-market** (`backend/services/nse_stock_quotes.py`, 8s TTL + background refresh); only glowing green dot for live / red dot for market closed (no verbose source text), 10s polling, EOD fallback labelled in data; costs/guards/EOD journal (`paper_costs.py`, `playbook_paper_journal.json`); intraday store + broker ingest + replay lab (`intraday_store.py`, `intraday_ingest.py`, `playbook_replay.py`, `GET/POST /replay`, REPLAY / BACKTEST LAB UI); HDFC Sky backfill completed 2026-12-29: 218/218 F&O symbols, 993,011 5m `equity_proxy` bars, 63 sessions (26 MB); full replay 3,023 trades, 32.98% win, -0.063R expectancy, PF 0.85, -191.398R total, max DD 197.012R (negative / NOT validated; real futures bars+OI and strategy redesign pending); intraday confirmation gate (5m ORB+VWAP+RVOL >=1.5x, fail-closed) implemented; backend PID 12316 (20:00 IST) |
| Intraday Futures Backtest | COMPLETE foundation (2026-12-29) | `engines/backtest/intraday_futures_backtest.py`: event-driven 5m ORB+VWAP+RVOL, next-bar fill, stop-first conservatism, VWAP exit, 15:15 square-off, slippage+fees, expectancy/PF/max drawdown; 6 synthetic tests passed; real intraday futures data ingestion pending |
| Data Control Last-Run History | COMPLETE (2026-12-29) | `GET /api/data/runs` persisted history (`data/cache/data_ops_run_history.json`) + artifact mtime fallback; backfill rows show `Last successful run` past date, duration, records/coverage, failed-attempt warning, `Never run` only when none; `/api/data/status` scan optimized + extended_financials; tests 3+7 backend + 7 frontend passed; `results_acquisition_full` restarted under checkpoint PID 3920 at that milestone (current backend PID 12316, 20:00 IST) |
| PostgreSQL Data Layer | Phases 1/2 COMPLETE (2026-12-28) | Governed DB on `veda-postgres` (`127.0.0.1:5433`; port 5432 untouched); pipeline run `20261227_211645` 56/56 DONE; bhavcopy/adjusted_equity remain file-backed pending migration |
| Classification / Sector Intelligence | COMPLETE — v5 | `company_classification_v5.csv` 3,119 rows; 816 OTHER -> 446 stocks + 370 ETFs; ETF registry + sector engine v5 ETF exclusion; sanity-file rotation bug fixed; 27/27 sectors restored; lifecycle grouping intentional |
| Stock Intelligence (REIT/InvIT) | COMPLETE update | `RR`/`IV` retained in history; 252-session bhavcopy + 19 trust parquet backfill; technical/key levels/momentum/bull-run/ML refreshed with v5; six Dhan REITs live valued |
| Broker Integrations | COMPLETE — all 11 connectable providers multi-account | 8 MCP + 3 official REST providers account-keyed (`account_key`, `short_code`, `label`); per-account auth/reauth/snapshots/rename/disconnect; Incognito guidance; SBIcap CSV-only |
| Portfolio Engine / UI | COMPLETE update | Dashboard first tab with independent broker gizmos in connection sequence; one book per account; unified Cash/MTF table + separate F&O card; sortable headers + Long SL/Target1/Target2; Ledger tab retired to Dashboard fallback |
| Broker Assets | COMPLETE | `frontend/public/broker-logos/` (12 firms) + `BrokerLogo` component used in Portfolio/Broker/Settings |
| GUI Platform / Settings | COMPLETE — redesign | Settings hub sidebar (Broker Integration default, Platform & Session, AI Provider Chain, Data & Notes, Admin Console link); select dark-theme fix |
| Admin Console / Research / Empirical | COMPLETE — redesign | Compact dark theme shell for `/admin`; Research Control Centre and Empirical Case Intake restyled with template cards, metric tiles, sub-tabs, grouped case form, staged bulk preview |
| Auth / Login UI | COMPLETE — updated | RSI Cross split login screen + copied fonts; top status-line animated 3D login avatar aligned above Veda; local role switch while auth disabled; production auth semantics unchanged |
| Verification | PASS at 2026-12-28 | Backend broker suites incl. `test_dhan_multi_account.py` 4 passed; frontend Settings/Portfolio/Broker 25 passed, AdminPage 2 passed, Research/Empirical 5 passed, Auth/Route 21 passed (broader run 38); `npx tsc -b` clean; `vite build` passed; live 3 broker books |

See `docs/PROJECT_MASTER_STATE.md`, `docs/governance/MASTER_CHECKLIST.md` (Sections 29-31),
`docs/governance/CHANGELOG.md`, `docs/modules/BROKER_INTEGRATIONS_TOP12.md`,
`docs/modules/BROKER_MCP_CONNECTIONS.md`, `docs/modules/GUI_PLATFORM.md`,
`docs/modules/SECTOR_INTELLIGENCE.md`, `docs/modules/STOCK_INTELLIGENCE.md`, and
`docs/modules/AUTH_HARDENING.md` for details.
