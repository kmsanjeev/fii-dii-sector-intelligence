# SECTOR INTELLIGENCE

## Project

FII/DII Capital Flow Intelligence Platform

---

# Module Overview

Sector Intelligence is responsible for identifying where capital is flowing at the sector level.

This module acts as the bridge between:

Market Intelligence

and

Theme Intelligence

within the Capital Flow hierarchy.

---

# Capital Flow Hierarchy

```text
Market
    ↓
Sector
    ↓
Theme
    ↓
Stock
```

Sector Intelligence represents the first actionable layer of capital allocation analysis.

---

# Objective

Answer the following questions:

1. Which sectors are attracting capital?
2. Which sectors are losing capital?
3. Which sectors are strengthening?
4. Which sectors are weakening?
5. Which sectors are emerging as leaders?
6. Which sectors offer early opportunities?

---

# Why Sector Intelligence Matters

Institutional capital rarely appears at the stock level first.

Capital often rotates:

Market
→ Sector
→ Theme
→ Stock

before broad market participation recognizes the trend.

The objective of Sector Intelligence is to identify these rotations early.

---

# Data Sources

---

## Institutional Intelligence

Provides:

* Market Regime
* Institutional Trend
* Institutional Conviction

---

## NSE Market Data

Provides:

* Price
* Volume
* Delivery

---

## Equity Master

Provides:

* Sector Classification
* Industry Mapping

---

## Future Data Sources

F&O Bhavcopy

Corporate Actions

Shareholding Data

---

# Current Sector Universe

Current sectors include:

* IT
* Banking
* Financial Services
* Auto
* Pharma
* FMCG
* Realty
* Metal
* Energy
* Capital Goods
* Defence
* Power
* Infrastructure

and future sector classifications.

---

# Core Datasets

---

## Dataset 01

Sector History

Location:

```text
data/historical/sector/sector_history.csv
```

---

## Purpose

Master historical sector dataset.

---

## Contents

Date

Sector

Performance

Volume

Ranking

---

## Dataset 02

Sector Weekly Heatmap

Location:

```text
data/intelligence/sector_weekly_heatmap.csv
```

---

## Dataset 03

Sector BiWeekly Heatmap

Location:

```text
data/intelligence/sector_biweekly_heatmap.csv
```

---

## Dataset 04

Sector Monthly Heatmap

Location:

```text
data/intelligence/sector_monthly_heatmap.csv
```

---

# Engines

---

## Engine 01

Sector Heatmap Engine

---

### Purpose

Measure sector performance over multiple time horizons.

---

### Horizons

Weekly

BiWeekly

Monthly

---

### Outputs

Sector Ranking

Sector Performance

Leadership Detection

---

### Status

Complete

---

## Engine 02

Sector Persistence Engine

---

### Purpose

Measure sustainability of sector leadership.

---

### Questions Answered

How long has a sector remained strong?

How long has a sector remained weak?

---

### Status

Complete

---

## Engine 03

Sector Conviction Engine

---

### Purpose

Measure strength of sector participation.

---

### Questions Answered

Is leadership broad-based?

Is leadership weakening?

Is momentum accelerating?

---

### Status

Complete

---

## Engine 04

Leadership Duration Engine

---

### Purpose

Measure leadership longevity.

---

### Questions Answered

Temporary Strength?

Sustainable Leadership?

---

### Status

Complete

---

# Planned Engines

---

## Engine 05

Sector Rotation Engine

---

### Purpose

Identify capital movement between sectors.

---

### Examples

IT → Leadership

Pharma → Weakening

Power → Emerging

---

### Outputs

Rotation Score

Leadership Change

Emerging Leaders

---

### Status

Planned

---

## Engine 06

Sector Capital Flow Engine

---

### Purpose

Estimate sector-level capital movement.

---

### Inputs

Institutional Intelligence

Sector Performance

Volume Expansion

Delivery Expansion

---

### Outputs

Capital Flow Score

Accumulation Score

Distribution Score

---

### Status

Planned

---

## Engine 07

Sector Momentum Engine

---

### Purpose

Detect acceleration and deceleration.

---

### Outputs

Momentum Score

Acceleration Score

Trend Score

---

### Status

Planned

---

## Engine 08

Sector Opportunity Engine

---

### Purpose

Generate actionable sector opportunities.

---

### Example

Market:

Accumulation

Sector:

IT

Capital Flow:

Positive

Momentum:

Increasing

Result:

Opportunity Detected

---

### Status

Planned

---

# Current Outputs

---

## Sector Heatmaps

Weekly

BiWeekly

Monthly

---

## Sector Persistence

Leadership Duration

Consistency

---

## Sector Conviction

Participation Strength

---

# Future Outputs

---

## Sector Rotation Map

Shows movement of capital between sectors.

---

## Sector Capital Flow Map

Visual representation of accumulation and distribution.

---

## Sector Opportunity List

Ranks sectors by attractiveness.

---

## Sector Watchlist

Sectors requiring monitoring.

---

# AI Integration

---

## AI Sector Analyst

Future Agent

---

### Questions Answered

Why is a sector strengthening?

Why is a sector weakening?

What changed?

Which themes are driving performance?

---

### Outputs

Sector Reports

Sector Outlook

Sector Rankings

---

# Dashboard Integration

---

## Sector Dashboard

Future Components:

Sector Heatmap

Sector Ranking

Sector Rotation

Sector Conviction

Sector Capital Flow

Sector Opportunities

---

# Infographic Integration

---

## Sector Rotation Maps

---

## Leadership Maps

---

## Conviction Maps

---

## Capital Flow Maps

---

# Relationship To Theme Intelligence

Sector Intelligence identifies:

Where capital enters.

Theme Intelligence identifies:

Which narratives benefit.

Example:

Sector:

IT

↓

Theme:

Digital Engineering

↓

Stock:

KPIT

---

# Relationship To Stock Intelligence

Sector Intelligence identifies:

Sector Leadership

Stock Intelligence identifies:

Individual beneficiaries.

---

# Success Criteria

The module successfully identifies:

Emerging Sector Leaders

Weakening Sector Leaders

Sector Rotation

Sector Conviction

Capital Flow Direction

before broad market recognition.

---

# Current Completion

100% — COMPLETE (Phase 6A/6B/6C + Phase AF FPI — 2026-07-09)

---

# Completed Engines

1. sector_capital_flow_engine.py (6A) — 74269 rows, 29 sectors, FII/DII/PRO/CLIENT attribution
2. sector_flow_score_engine.py (6B) — rolling 5D/20D/60D scores per sector
3. sector_rotation_intelligence_engine.py (6C) — rotation_signal, combined_score, capital_flow_alignment
4. Sector FPI Fortnightly (Phase FPI) — 8690 rows sector-level FPI data
5. Sector Dashboard (Phase UI-S) — sectors + social pulse UI complete

---

# Outputs

data/intelligence/sector_capital_flows.csv (74269 rows, 2016-2026)
data/intelligence/sector_flow_scores.csv (74269 rows)
data/intelligence/sector_rotation_intelligence.csv (29 sectors snapshot)
data/intelligence/sector_rotation_history.csv (74269 rows time series)

---

# Long-Term Vision

Create a sector-level intelligence system capable of detecting:

Where capital is entering,

Where capital is exiting,

Which sectors are strengthening,

Which sectors are weakening,

and identifying opportunities before they become obvious to the broader market.

Sector Intelligence is the first actionable layer of the platform's Capital Flow framework and serves as the bridge between Institutional Intelligence and Theme Intelligence.


---

# 2026-12-28 — Sector Rotation & Classification v5 Hardening

- **Sanity-file exclusion bug fixed:** `sector_*` sanity outputs under
  `sanity/*_sanity.csv` are excluded from rotation inputs; 27/27 sectors restored.
- **Relative performance axis:** price axis is anchored for cross-sectional relative
  performance; visible rotation/sector fixes applied.
- **Classification v5:** canonical `data/reference/company_classification_v5.csv`
  (3,119 rows) resolves the 816 `OTHER` bucket into 446 stocks + 370 ETFs. Added ETF
  registry and `sector_capital_flow_engine.py` v5 with ETF exclusion. Evidence:
  `docs/audits/OTHER_BUCKET_816_SCREENER_VALIDATION_2026-12-28.md`.
- **Lifecycle grouping preserved intentionally:**
  `EARLY_ROTATION -> STRONG_ACCUMULATION -> PRICE_LED -> NEUTRAL -> DISTRIBUTION`.
- **Known limitations:** after the 2026-12-28 participant/sector refresh the sector snapshot is 21/27 NEUTRAL, 4 early rotation, 1 price led, 1 distribution under the +/-15 flow deadband;
  FII flow is market-level turnover-weighted proxy; composite renormalises missing FPI
  (15/27 sectors matched).
