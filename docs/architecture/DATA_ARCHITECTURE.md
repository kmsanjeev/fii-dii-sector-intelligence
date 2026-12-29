# DATA ARCHITECTURE

## Project

FII/DII Capital Flow Intelligence Platform

---

# Purpose

This document defines the complete data architecture of the platform.

It governs:

* Data Sources
* Data Storage
* Data Lifecycle
* Cache Management
* Validation Framework
* Update Framework
* Processing Strategy

All future data engines must comply with this architecture.

---

# Data Philosophy

## Principle 1

Raw Data Never Modified

Raw datasets are the permanent source of truth.

---

## Principle 2

Everything Must Be Rebuildable

Derived outputs must always be capable of regeneration.

---

## Principle 3

Process Only What Is Required

Avoid unnecessary processing.

---

## Principle 4

Cache Only What Is Valuable

Do not pre-build datasets without a business need.

---

## Principle 5

Storage Is Cheap

Processing Time Is Expensive

Optimize for reduced processing time.

---

# Data Layers

```text
RAW DATA
    ↓
CACHE
    ↓
INTELLIGENCE
    ↓
SIGNALS
    ↓
REPORTS
```

---

# Layer 1

## Raw Data Layer

### Purpose

Permanent storage of source data.

---

## Location

```text
data/NSE/
```

---

## Folder Structure

```text
data/

└── NSE/

    ├── institutional/

    ├── bhavcopy/

    │   ├── equity/
    │   │
    │   │   ├── 1995/
    │   │   ├── 1996/
    │   │   └── ...
    │   │
    │   └── f&o/
    │
    ├── corporate_actions/

    ├── equity_master/

    ├── holidays/

    ├── results/

    ├── shareholding/

    └── announcements/
```

---

# Equity Bhavcopy Architecture

## Structure

```text
data/NSE/bhavcopy/equity/

    2025/
        bhavcopy_20250101.csv
        bhavcopy_20250102.csv

    2026/
        bhavcopy_20260101.csv
        bhavcopy_20260102.csv
```

---

## Naming Standard

```text
bhavcopy_YYYYMMDD.csv
```

Mandatory.

---

## Source Policy

Primary:

nselib

Fallback:

NSE API

Secondary Fallback:

Alternative Sources

Last Resort:

yFinance

---

# F&O Architecture

## Structure

```text
data/NSE/bhavcopy/f&o/

    2025/
    2026/
```

---

## Contents

* Futures
* Options
* Open Interest
* Contract Data

---

# Institutional Architecture

## Structure

```text
data/NSE/institutional/
```

---

## Contents

* FII/DII Cash Flow
* Participant OI
* Participant Volume
* FII Derivatives

---

# Equity Master Architecture

## Structure

```text
data/NSE/equity_master/
```

---

## Master Dataset

```text
equity_master.csv
```

---

## Critical Fields

Symbol

Company Name

Series

Industry

Sector

Theme

Listing Date

Status

---

## Importance

The Equity Master becomes the authoritative source for:

* Listing Dates
* Active Symbols
* Delisted Symbols
* Sector Mapping
* Theme Mapping

---

# Listing-Date-Aware Processing

## Rule

Never process data before a stock was listed.

---

## Workflow

```text
Symbol Request
        ↓
Equity Master
        ↓
Fetch Listing Date
        ↓
Process Only Relevant Files
```

---

## Example

KPIT

Listing Date:

2019

Processing:

2019+
Only

Not:

1995+
Present

---

# Company Universe

## Estimated Size

Approximately:

4500+ Listed Companies

---

## Design Implication

All engines must assume:

4500+
symbols

and optimize accordingly.

---

# Cache Layer

## Purpose

Reduce repetitive processing.

---

## Location

```text
data/cache/
```

---

# Cache Philosophy

Generate only when required.

Do not pre-build all company datasets.

---

# Stock Cache Architecture

## Example

```text
data/cache/stock_history/

    KPIT.csv

    TCS.csv

    RELIANCE.csv
```

---

## Workflow

```text
Request Stock
      ↓
Cache Exists?
      ↓
YES
      ↓
Load Cache

NO
      ↓
Build Cache
      ↓
Save Cache
      ↓
Return Data
```

---

# Cache Refresh Policy

## Market Hours

Read Only

No heavy processing.

---

## After Market Hours

Allowed:

* Cache Creation
* Cache Refresh
* Rebuilding

---

## Weekends

Preferred For:

* Large Rebuilds
* Integrity Validation
* Historical Reprocessing

---

# Maintenance Engines

## Purpose

Background optimization.

---

## Examples

Stock Cache Maintenance

Sector Cache Maintenance

Theme Cache Maintenance

Portfolio Cache Maintenance

---

# Intelligence Layer

## Location

```text
data/intelligence/
```

---

## Characteristics

Derived

Rebuildable

Version Independent

---

## Examples

Institutional Regime

Sector Rotation

Theme Rotation

Stock Accumulation

Fundamental Intelligence

---

# Signals Layer

## Location

```text
data/signals/
```

---

## Examples

Watchlists

Trade Candidates

Alerts

Opportunity Rankings

---

# Reports Layer

## Location

```text
data/reports/
```

---

## Outputs

Daily Reports

Weekly Reports

Monthly Reports

Research Reports

Infographics

---

# Validation Framework

Every data engine must implement:

---

## Schema Validation

Verify columns.

---

## Data Type Validation

Verify datatypes.

---

## Completeness Validation

Verify missing data.

---

## Integrity Validation

Verify expected record counts.

---

## Historical Validation

Verify continuity.

---

# Data Lifecycle

## Raw Data

Retain Permanently

---

## Cache

Rebuild Anytime

---

## Intelligence

Regenerate Anytime

---

## Signals

Regenerate Anytime

---

## Reports

Archive Permanently

---

# Performance Strategy

## Rule 1

Avoid full-universe scans whenever possible.

---

## Rule 2

Use listing-date-aware processing.

---

## Rule 3

Prefer cached access.

---

## Rule 4

Perform heavy workloads after market hours.

---

## Rule 5

Optimize for 4500+ listed companies.

---

# Future Scalability

The architecture must support:

* 30+ Years Historical Data
* 4500+ Companies
* AI Agents
* Broker Integrations
* Portfolio Analytics
* Backtesting
* Mobile Applications

without requiring redesign.

---

# Long-Term Objective

Create a scalable, efficient, and maintainable market data ecosystem capable of powering:

Capital Flow Intelligence

Fundamental Intelligence

Artificial Intelligence

Portfolio Intelligence

Execution Intelligence

while preserving data integrity and minimizing processing overhead.

---

# 2026-12-28 — PostgreSQL Source-of-Truth Layer (Phases 1/2)

- Governed PostgreSQL database layer is now in place on `veda-postgres`
  (`127.0.0.1:5433`). The unrelated PostgreSQL instance on port `5432` is never used
  by this project.
- Phases 1/2 of the DB migration are complete; pipeline run `20261227_211645`
  completed 56/56 stages DONE.
- Raw market blobs under `data/NSE/bhavcopy/**` and `data/NSE/adjusted_equity/**`
  remain file-backed at this time; migrating them into PostgreSQL is a pending job.
- Classification v5 is canonical: `data/reference/company_classification_v5.csv`
  (3,119 rows; 446 stocks + 370 ETFs resolved from the old `OTHER` bucket), with an
  ETF registry and v5 sector engine excluding ETFs from stock attribution.
- REIT/InvIT price series (`RR`/`IV`) are retained alongside `EQ`
  (`HISTORY_SERIES = {"EQ", "RR", "IV"}`); 2026 raw+adjusted bhavcopy (252 sessions)
  and 19 trust parquet histories were backfilled on 2026-12-28.

---

# 2026-12-29 - Trade Desk Paper Book, Replay Store & Local Derived Files

- **Intraday replay store (disposable/rebuildable):**
  `data/intraday/futures/<SYMBOL>/<interval>.parquet` with canonical columns
  `timestamp` (IST wall-clock naive), `symbol`, `date`, `interval`, `open`,
  `high`, `low`, `close`, `volume`, `oi`, `rel_volume`, `source`, `ingested_at`.
  Written by `engines/backtest/intraday_store.py` (upsert/coverage/derived
  time-of-day relative volume) and `backend/services/intraday_ingest.py`
  (broker-MCP chain; currently `equity_proxy` cash candles until a futures feed
  is connected). On 2026-12-29 HDFC Sky (`hdfc-sky`) backfill completed for all
  **218 F&O symbols: 993,011 5m `equity_proxy` bars, 63 sessions (2026-09-28..2026-12-29),
  26 MB** (217 symbols at 63 sessions, ICICILIFE 46; `failed=0`); real futures
  contract bars + OI remain pending. Full 218-symbol replay is negative
  (-0.063R expectancy, PF 0.85) — strategy redesign/calibration required.
- **Paper Book persistence:** `data/execution/playbook_paper_trades.json`
  (atomic writes) stores armed/open/closed paper trades with plan snapshot,
  lifecycle status, costs breakdown, net P&L/R, MTM/MFE/MAE and price source;
  `data/execution/playbook_paper_journal.json` stores EOD day snapshots
  (`GET/POST /api/futures-playbook/paper/journal[/snapshot]`).
- **Replay output:** `data/execution/playbook_replay_last.json` persists the
  latest ORB+VWAP replay result mapped to Paper Book lifecycle statuses; replay
  never writes the live Paper Book.
- **Cost/risk policy:** `backend/services/paper_costs.py` defines editable
  estimates (slippage 3 bps/side, brokerage ₹20/order, STT 0.02% sell, exchange
  0.00173%, SEBI 0.0001%, stamp 0.002% buy, GST 18%); paper guards are 5
  trades/day, 5 open, ₹25,000 open risk, -₹10,000 daily kill switch, 13:00 IST
  entry cutoff. Costs/margin remain estimates pending broker verification.
- **Old archive cleanup (2026-12-29):** old standalone `D:\Projects\rsi-cross`
  removed after native RSI Cross parity; native data lives under
  `data/rsi_cross/` (DuckDB `rsi_cross.duckdb`, saved screens SQLite, cache).
