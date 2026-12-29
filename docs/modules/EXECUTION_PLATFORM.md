# EXECUTION PLATFORM

## Project

FII/DII Capital Flow Intelligence Platform

---

# Module Overview

The Execution Platform is the final action layer of the system.

Its purpose is to convert intelligence into executable investment decisions while maintaining strict portfolio controls and risk management.

The Execution Platform sits downstream from all intelligence modules and serves as the bridge between research and action.

---

# Capital Flow Framework

```text
Market
    ↓
Sector
    ↓
Theme
    ↓
Stock
    ↓
Portfolio
    ↓
Execution
```

---

# Mission

Enable users to:

Discover Opportunities

Validate Opportunities

Manage Risk

Execute Trades

Monitor Results

within a single integrated platform.

---

# Execution Philosophy

---

## Principle 1

Intelligence First

Execution follows intelligence.

---

## Principle 2

Human Approval Required

No trade shall execute automatically without explicit authorization.

---

## Principle 3

Risk Before Execution

Every trade must pass risk validation.

---

## Principle 4

Broker Independence

Execution must remain broker-agnostic.

---

## Principle 5

Full Auditability

Every decision and action must be traceable.

---

# Platform Responsibilities

The Execution Platform is responsible for:

Portfolio Management

Risk Management

Order Management

Trade Management

Broker Connectivity

Execution Tracking

Trade Journaling

Performance Tracking

---

# Platform Components

---

## Component 01

Portfolio Management System

---

### Purpose

Manage holdings and capital allocation.

---

### Features

Portfolio Tracking

Allocation Analysis

Exposure Monitoring

Sector Exposure

Theme Exposure

Performance Tracking

---

### Outputs

Portfolio Score

Risk Score

Health Score

Opportunity Score

---

# Component 02

Risk Management System

---

### Purpose

Protect capital.

---

### Risk Controls

Position Size Limits

Sector Exposure Limits

Theme Exposure Limits

Portfolio Exposure Limits

Cash Allocation Rules

Drawdown Controls

---

### Outputs

Risk Score

Risk Alerts

Risk Reports

---

# Component 03

Order Management System

---

### Purpose

Manage trade lifecycle.

---

### Functions

Create Order

Modify Order

Cancel Order

Track Order

Monitor Order

---

### Outputs

Order Status

Execution Status

Trade Logs

---

# Component 04

Trade Journal System

---

### Purpose

Capture decision history.

---

### Data Captured

Date

Symbol

Quantity

Price

Strategy

Reason

Outcome

Notes

---

### Benefits

Performance Analysis

Strategy Improvement

Learning Repository

---

# Component 05

Performance Analytics System

---

### Purpose

Evaluate execution quality.

---

### Metrics

Portfolio Return

Benchmark Return

Alpha

Drawdown

Win Rate

Risk Adjusted Return

---

### Outputs

Performance Reports

Attribution Reports

Risk Reports

---

# Component 06

Broker Integration Layer

---

### Purpose

Connect execution platform to brokers.

---

### Supported Brokers

Phase 1

Zerodha

Dhan

Upstox

Angel One

Fyers

---

### Future

Interactive Brokers

ICICI Direct

Kotak Neo

Motilal Oswal

Groww

---

# Broker Adapter Architecture

Every adapter shall implement:

```python
authenticate()

get_positions()

get_holdings()

place_order()

modify_order()

cancel_order()

get_order_status()

get_funds()

logout()
```

---

# Order Lifecycle

```text
Signal
    ↓
Portfolio Review
    ↓
Risk Validation
    ↓
Order Draft
    ↓
User Approval
    ↓
Broker Submission
    ↓
Execution
    ↓
Portfolio Update
```

---

# Trading Styles Supported

---

## Long-Term Investing

Holding Period

Years

---

## Positional Trading

Holding Period

Weeks to Months

---

## Swing Trading

Holding Period

Days to Weeks

---

## Future

Intraday Trading

Algorithmic Trading

---

# Strategy Framework

---

## Sector Rotation Strategy

---

## Theme Rotation Strategy

---

## Institutional Accumulation Strategy

---

## Momentum Strategy

---

## Portfolio Rebalancing Strategy

---

## AI Assisted Strategy

---

# AI Integration

---

## AI Portfolio Manager

Purpose

Portfolio Intelligence

---

### Questions Answered

What is my exposure?

What is my risk?

What should I review?

---

### Outputs

Portfolio Reviews

Allocation Suggestions

Risk Reviews

---

## AI Trade Assistant

Purpose

Trade Decision Support

---

### Questions Answered

Why should I enter?

Why should I exit?

What risks exist?

---

### Outputs

Trade Analysis

Risk Analysis

Execution Notes

---

# Alert Framework

---

## Market Alerts

---

## Sector Alerts

---

## Theme Alerts

---

## Stock Alerts

---

## Portfolio Alerts

---

## Risk Alerts

---

## Execution Alerts

---

# Reporting Framework

---

## Daily Reports

Portfolio Status

Risk Status

Opportunity Status

---

## Weekly Reports

Performance Review

Risk Review

Execution Review

---

## Monthly Reports

Portfolio Review

Strategy Review

Performance Attribution

---

# Mobile Integration

---

## Phase 1

Monitoring

Alerts

Reports

---

## Phase 2

Portfolio Management

AI Interaction

---

## Phase 3

Execution

Order Approval

Broker Connectivity

---

# Security Framework

---

## Requirements

Encrypted Credentials

Secure Sessions

Token Management

Audit Logs

Role-Based Access

---

# User Roles

---

## Research User

Research Only

---

## Investor User

Portfolio Access

Manual Execution

---

## Trader User

Advanced Execution

Advanced Risk Controls

---

## Administrator

Full Platform Access

---

# Dependencies

Institutional Intelligence

Sector Intelligence

Theme Intelligence

Stock Intelligence

Fundamental Intelligence

AI Platform

GUI Platform

Portfolio Platform

---

# Success Criteria

The platform successfully enables users to:

Discover Opportunities

Evaluate Opportunities

Manage Risk

Execute Trades

Track Results

through a single integrated workflow.

---

# Current Completion

100% — COMPLETE (Phases 20-24 — 2026-07-09)

---

# Completed Milestones

1. Portfolio Engine (Phase 20) — engines/portfolio/: portfolio_engine.py, transaction_loader.py
2. Backtesting Framework (Phase 21) — engines/backtest/: 3 strategies, 5 horizons, Sharpe metrics
3. Broker Adapter (Phase 22) — engines/broker/: Dhan adapter, CSV adapter, sync engine
4. Research Platform (Phase 23) — engines/research/: 2406-symbol screener, comparator, notes
5. Execution Platform (Phase 24) — engines/execution/: risk_engine.py, order_manager.py, signal_recommender.py, dhan_order_adapter.py
6. Commercial Platform (Phase 25) — backend/auth/: SQLite sessions, roles, API keys

Frontend: Portfolio, Backtest, Broker, Research, Execution, Admin pages — ALL COMPLETE

---

# Long-Term Vision

Create a broker-independent execution ecosystem capable of transforming market intelligence into disciplined investment action.

The Execution Platform becomes the final layer of the Capital Flow framework, enabling users to move seamlessly from:

Research

↓

Intelligence

↓

Portfolio Management

↓

Risk Management

↓

Execution

↓

Performance Review

within a unified investment operating system.

---

# 2026-12-29 - Trade Desk Paper Book & Replay Lab (PAPER ONLY)

- **Today's Futures Playbook (`/trade-desk`, `GET /api/futures-playbook`):**
  read-only EOD screening into bounded LONG/SHORT stock-futures plans with
  trigger/zone, structural/ATR stop, T1 1.5R/T2 2.5R, lot-size risk sizing,
  rationale, invalidation and explicit NO TRADE. Scores are UNCALIBRATED
  screening heuristics; stale F&O snapshot down-weights OI 50%; margin is not
  estimated. Live plan-card prices come from NSE MCP cm-market (`GET /quotes`)
  with green live / red market-closed dot only.
- **Paper Book (`playbook_paper_book.py`):** persistent paper trades in
  `data/execution/playbook_paper_trades.json`; lifecycle ARMED -> OPEN ->
  T1_HIT -> T2_HIT/STOPPED/SQUARE_OFF/MANUAL_CLOSED/CANCELLED/EXPIRED;
  conservative stop-before-target evaluation; MTM P&L/R, MFE/MAE, gross P&L,
  costs breakdown, net P&L/R, and plan snapshot. Routes:
  `GET /api/futures-playbook/paper`, `POST /paper/trades`, `/paper/mark`,
  `/{id}/close`, `/{id}/cancel`, plus `GET/POST /paper/journal[/snapshot]`.
- **Costs & guards:** `paper_costs.py` estimates Indian futures round-trip costs
  (slippage 3 bps/side, brokerage ₹20/order, STT 0.02% sell, exchange 0.00173%,
  SEBI 0.0001%, stamp 0.002% buy, GST 18%); paper-only guards enforce max 5
  trades/day, max 5 open, max ₹25,000 open planned risk, -₹10,000 daily loss
  kill switch and 13:00 IST entry cutoff. Cost/margin assumptions remain
  estimates pending broker verification.
- **Replay / Validation Lab (`playbook_replay.py`, `intraday_store.py`,
  `intraday_ingest.py`):** local parquet intraday store
  `data/intraday/futures/<SYMBOL>/<interval>.parquet`; broker-MCP ingest adapter
  (currently cash-equity `equity_proxy`); ORB+VWAP replay maps trades to Paper
  Book lifecycle statuses with costs, R and metrics; UI panel at `/trade-desk`;
  `GET/POST /api/futures-playbook/replay`, `POST /replay/ingest`. Replay never
  writes the live Paper Book. Broker connected 2026-12-29: HDFC Sky MCP serves 5m
  intraday; seeded 31 top-turnover F&O symbols = 11,625 bars / 5 sessions
  (`equity_proxy` cash candles). Backfill completed for all **218 F&O symbols,
  993,011 5m bars, 63 sessions (26 MB)**. Full replay: **3,023 trades, 32.98% win,
  -191.398R total, -0.063R expectancy, PF 0.85, max DD 197.012R, net -₹1,080,093.99** (actual F&O lot sizes; 1 lot/trade)
  — **negative expectancy / NOT validated**. `POST /replay/ingest` accepts optional
  `days`; resumable script `scripts/backfill_intraday_5m.py`. Futures-contract bars
  + OI and strategy redesign/calibration remain blocked/pending. Intraday
  confirmation gate (5m ORB + VWAP + RVOL >=1.5x, fail-closed) is enforced before
  ARMED -> OPEN and the snapshot is persisted on each paper trade.
- **Paper only:** live order placement is not wired; 4-8 weeks of paper-trading
  calibration and walk-forward validation are required before any live execution
  work. Old standalone rsi-cross archive was deleted 2026-12-29 (2.66 GB freed);
  this module has no dependency on it.

Tests (2026-12-29): backend 25 passed (`test_futures_playbook_paper.py` 10,
`test_futures_playbook.py` 4, `test_playbook_replay.py` 5,
`test_intraday_futures_backtest.py` 6); frontend `FuturesPlaybookPage.test.tsx`
9 passed; `npx tsc -b` clean; `vite build` passed.
