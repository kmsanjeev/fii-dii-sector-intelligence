# ADR-029: Evidence-First Market Heat Map and Data-Integrity Remediation

**Status:** Accepted (2026-12-26)
**Branch:** `feat/broker-mcp-connections`
**Supersedes/relates:** ADR-025 (RSI Cross NSE MCP provider), ADR-028 (Broker books)

## Context

The multi-broker/portfolio redesign left the Broker page ~80–90% duplicate of Portfolio.
Meanwhile the platform lacked a market-wide stock/sector comparison view, and deep data
checks exposed several "leakages" where stale or proxy inputs were feeding live UI numbers.
All heat-map data must be evidence-driven: clicking any tile must list the stocks impacting
that heat, and failing checks must stop plotting rather than silently display stale numbers.

## Decisions

### 1. Market Heat Map (three maps, EOD only)

* **Stocks:** all non-ETF universe symbols in `stock_history` (top 500 by 20D average traded
  value default; All toggle). Colour = current return / Δ vs prior / prior window; tile size
  = 20D average traded value (`close × volume`).
* **Sectors:** platform sectors from `company_classification_v5.csv`; non-ETF symbols without
  a mapped sector remain in **Others (unclassified)** and stay visible. Metric switcher:
  price return, turnover-share Δ, directional turnover (CMF Δ, explicitly a price-volume
  proxy, not FII/DII flow).
* **NIFTY 50:** current official NIFTY 50 constituents + official index return from NSE MCP;
  contributor ranking uses a transparent traded-value impact proxy because official
  free-float weights are not available from NSE MCP/nselib.
* **Windows:** `1D` = 1 session, `1W` = 5 sessions, `1M` = 20 sessions; current vs prior
  equal-length window. Calendar-aligned endpoints from the official NIFTY 50 cache; a
  missing endpoint yields `null` + flag (relisting gaps such as TANFACIND are never bridged).
* **Sector return:** compounded equal-weight mean of daily constituent returns, matching the
  existing sector rotation convention (fixed to **adjusted** equity history).
* **Evidence drawers:** sector tile opens `/api/heatmap/sectors/evidence` listing all
  constituents ranked by contribution to the active metric; contributions telescope to the
  tile value (enforced by a build-time reconciliation checkpoint). Stock tiles open a stock
  evidence card; NIFTY 50 header opens contributor ranking.
* **Snapshot/API/performance:** `engines/analytics/heatmap_engine.py` builds
  `data/intelligence/market_heatmap_snapshot.json` once per session; `backend/routers/heatmap.py`
  serves `/api/heatmap/overview|stocks|sectors|sectors/evidence|nifty50|checkpoints`.
  Sectors/evidence are separated so the UI never downloads the full 6 MB snapshot.
* **Navigation:** `/heatmap` replaces Broker in the nav. `/broker` redirects to `/portfolio`;
  broker export CSV upload (holdings + optional trades) moved into Portfolio → Ledger
  (manual CSV import remains). `BrokerPage.tsx` is no longer routed.

### 2. FPI NSDL repair (bug, not a stale-data gate)

* **Root cause:** engine requested `https://www.fpi.nsdl.co.in/.../FIIInvestSector_December152026.html`
  (www host + full month spelling), which NSDL answers with an HTTP 200 “Request Rejected”
  WAF page. NSDL's selection page dropdown (on `fpi.nsdl.co.in`) lists current files with
  abbreviated month tokens (e.g. `FIIInvestSector_Dec152026.html`) and full names for older
  years.
* **Fix:** `sector_fpi_engine` now loads the selection page with a requests session, parses
  `ddlfortnighly` options into `date -> absolute URL`, fetches using session cookies +
  Referer, rejects WAF/boilerplate bodies, falls back to corrected host/month candidates,
  and retries the recovery queue each run.
* **Verified:** NSDL reports parse to 23 raw sectors (18 normalized); Dec 15 2026 total AUC
  ₹74.03 lakh crore, net +₹94,197 crore; Jun 30 2026 parse reproduces existing totals exactly.
  Backfill brought the dataset to **352 dates, 2012-04-15 → 2026-12-15**. The one legacy
  date (2012-12-31) was resolved by `resolve_report_date`: NSDL labels that fortnight's
  report as `2012-12-30` (nearest report within 3 days), so the requested month-end date is
  mapped to the published `2012-12-30` report (31 sectors) and the recovery queue is now
  cleared — **353 dates, 0 recovery**.
* **NSDL reuse:** the same FPI Monitor site exposes daily FPI investment trends (Latest /
  Current Month / Archive), AUC country-wise/category-wise/custodian-wise and quarterly/
  yearly net investment reports (all accessible; candidates for later context layers).

### 3. NIFTY 50 official history; no yfinance

* Provider chain in `engines/rsi_cross/nifty.py`: **NSE MCP `get_index_history`** (official
  `https://mcp.nseindia.in/bhavcopy/cm/mcp`, one MCP session chained across ≤12-month windows)
  → nselib official NSE historical index API → cache with explicit warning. `yfinance` is
  removed from the Nifty path.
* NSE MCP's Nifty 50 index cache has a finite look-back (~Oct 2024). When MCP returns newer
  rows only, `refresh_nifty_cache` merges them over older cached sessions and writes a
  provenance sidecar `nifty50_daily.meta.json` (`source`, `as_of`, `rows`, `merged_older_cache`).
* Official Nifty 50 was verified at 2026-12-24 close 25,280.40; 1W -1.48%, prior 1W -0.23%.
* Chart timeframes: added **`1m` (minute, lowercase)**; `1M` (uppercase) remains 1 Month and
  is displayed as `1Mo` in UI to avoid collision. **Implemented 2026-12-26:** intraday
  `1m/5M/15M/1H` now use connected broker MCP candles first (Zerodha Kite → INDmoney →
  HDFC Sky; see `docs/modules/INTRADAY_CHART_DATA.md`) and fall back to yfinance when no
  broker is connected or all connected providers fail. yfinance is kept as the explicit
  fallback, not removed. 1D/1W/1M/3M remain local bhavcopy resamples.

### 4. Classification v5 + constituents refresh

* `engines/analytics/classification_refresh_engine.py` fetches all NSE index constituent
  lists via nselib, takes the majority `Industry` per symbol and maps it with a reviewed
  conservative table (`Services` / `Consumer Services` intentionally stay OTHER).
* Result: v4 2,123 → v5 **2,795 symbols**; +672 new, +562 mapped, +110 remaining OTHER;
  100/106 index lists fetched (6 unavailable indices recorded). ETF pattern symbols are
  excluded. `data/NSE/indices/nifty_50_constituents.csv` refreshed (50 current members;
  BSE added, WIPRO removed).

### 5. Leakage fixes

* **Rotation engine:** reads adjusted bhavcopy (fixes bonus/split distortions such as TECHM
  1:1); benchmark is official NIFTY 50 close return (not equal-weight proxy); price momentum
  is current cross-sectional 5D relative return (legacy MW-All-Indices momentum kept only for
  traceability); `combined_score` renormalises weights over available components with **no
  `fillna(0)`**; `rotation_signal` uses current FII-flow proxy + current price momentum.
* **Bulk/block engine:** gap-aware download start from missing NSE sessions, split into
  ≤30-day chunks (NSE range limit), retries, reclassifies every run; keyword fallback is
  **UNCLASSIFIED** (was misleadingly RETAIL). Live backfill: 31,258 rows, 236 dates, all
  months Jan–Dec 2026 populated, 845/845 last-5-session parity verified against NSE.
* **Delivery history:** new `engines/acquisition/delivery_history_engine.py` backfills
  missing NSE delivery sessions with validation against raw bhavcopy; 44 sessions fetched
  (Oct 15–Dec 24), now 40/40 sessions available for the 1M prior window.
* **Bhavcopy schema (resolved):** `nse_equity_acquisition_engine.enforce_schema` no longer
  drops the full UDiFF columns (PREV_CLOSE, turnover, trades, delivery, ISIN); UDiFF column
  names are mapped and turnover is converted from rupees to lakhs. `fetch_from_nselib` and
  the archive fallback merge UDiFF rows (ISIN/prev close/turnover/trades) with the legacy
  `sec_bhavdata_full` / `bhav_copy_with_delivery` rows (`AVG_PRICE`, `DELIV_QTY`,
  `DELIV_PER`). `--refresh-full-schema 2026` re-downloaded all 252/252 2026 sessions into
  the 16-column raw schema; 9 sessions lack a UDiFF zip in the NSE archive (2026-01-15,
  2026-01-26, 2026-03-03, 2026-03-26, 2026-03-31, 2026-04-03, 2026-04-14, 2026-05-01,
  2026-05-28), so `--fill-isin 2026` filled ISIN from sibling 2026 dates plus the NSE
  equity/fundamentals masters (21,919 rows; 0 ISIN nulls). Pre-2026 historical files keep
  their original schema (no ISIN; not force-required). `adjusted_equity` 2026 was rebuilt
  (252 files, 0 errors) and `stock_history_builder` incrementally merged 270 adjusted files
  (3,075 symbols touched; manifest `2026-12-24`; 5,548 symbols total) so 2026 history rows
  now carry `prev_close`, `turnover`, `trades`, `isin`. The builder also skips the
  `adjusted_equity/sanity/` anomaly extracts, which previously could override adjusted rows
  via incremental mtime fallback. 3D/20D heat-map turnover still uses `close × volume` for a
  single consistent unit across all years.
* **Stale legacy files:** `data/aggregated/*_heatmap.csv` and `sector_history.csv` (May 2026)
  remain unused by the heat map; new snapshot is the sole UI source.

### 6. Pre-plot data checkpoints

`engines/common/data_checkpoints.py` writes `data/intelligence/data_checkpoints.json`, merged
into the heat-map snapshot and rendered as checkpoint chips. FAIL blocks the affected layer
in the UI; WARN is surfaced.

| Checkpoint | Verified result (2026-12-26 run) |
|---|---|
| `bulk_block_nse_parity` | PASS — 845/845 rows exact vs NSE for last 5 sessions (₹34,214.15 cr) |
| `delivery_nse_parity` | PASS — 2026-12-24: 2,814 EQ rows, close/volume exact |
| `delivery_coverage` | PASS — 40/40 sessions in 1M prior window |
| `fpi_nsdl_latest` | PASS — local latest 2026-12-15 == NSDL latest published; 0 recovery dates |
| `nifty50_nse_parity` | PASS — cache tail matches NSE MCP 2026-12-24 close 25,280.40 |
| `bhavcopy_schema` | PASS — raw 2026-12-24 file has full 16-column UDiFF+delivery schema |
| `history_coverage` | PASS — 2,788 EQ-tradable universe symbols loaded; 601 non-EQ/SME/inactive symbols excluded separately; true `etf_excluded` = 100 |
| `contribution_reconciliation` | PASS — price/turnover/CMF contributions reconcile for all sectors/periods |

All 12 snapshot checkpoints report **PASS** after the 2026-12-26 backfill.

## Consequences / open items

* Raw 2026 bhavcopy full-schema backfill, `adjusted_equity` 2026 rebuild and `stock_history`
  merge are **done** (checkpoints PASS). Pre-2026 raw files retain their historical schema
  (legacy rows have no ISIN; 7 compact 8-column dates remain in 2025 adjusted history and
  are not force-required).
* `history_coverage` now distinguishes NSE EQ-tradable symbols (must load) from 601
  SME/other-series (`SM`/`ST`) or inactive classification names (reported as
  `outside_eq_universe_count`); `etf_excluded` reports the true ETF count in the candidate
  universe, not `universe − loaded`.
* Intraday chart provider migration is **implemented** (2026-12-26): broker MCP primary
  chain Kite → INDmoney → HDFC Sky with yfinance fallback; see
  `docs/modules/INTRADAY_CHART_DATA.md`. Live broker-success validation (candles/latency)
  still requires owner reconnect on a trading day; Dhan MCP remains gated until the stored
  OAuth session is reconnected and its historical agent-tool schema is verified. NSE MCP
  was rechecked: it exposes live snapshots (1–3 min delayed) and daily EOD only, no
  historical intraday candles, so it is not an intraday-chart provider.
* FPI legacy date 2012-12-31 is resolved via month-end alias to NSDL's published 2012-12-30
  report; recovery queue is empty (353 dates, 2012-04-15 → 2026-12-15).
* NIFTY 50 official cache continues to use NSE MCP + merged older nselib/cache history.
  NSE MCP's index history has a finite look-back (~Oct 2024); `refresh_nifty_cache` merges
  newer MCP rows over older cached/nselib sessions and records `merged_older_cache` in the
  sidecar `nifty50_daily.meta.json`, which documents the 5-session difference at the 2021
  tail. No equal-weight or yfinance proxy is used.
