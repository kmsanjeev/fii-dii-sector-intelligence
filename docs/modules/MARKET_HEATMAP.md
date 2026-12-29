# Market Heat Map

EOD, evidence-first market heat map: **Stocks · Sectors · NIFTY 50**. Every tile is
clickable; sector drawers list the contributing stocks and their exact contribution to the
active metric. See `docs/decisions/ADR-029-Market-Heatmap-And-Data-Integrity.md`.

## Build / refresh sequence

```powershell
# 1. Data foundations (only when due)
py -3.11 -m engines.fpi.sector_fpi_engine
py -3.11 -m engines.fpi.fpi_sector_signal_engine
py -3.11 -m engines.analytics.classification_refresh_engine     # v5 + current NIFTY 50 constituents
py -3.11 -m engines.corporate.block_bulk_deal_engine            # gap-aware range backfill
py -3.11 -m engines.acquisition.delivery_history_engine --start 2026-10-15
py -3.11 -m engines.participant.sector_rotation_intelligence_engine

# 2. Raw bhavcopy full schema -> adjusted_equity -> stock_history
py -3.11 -m engines.acquisition.nse_equity_acquisition_engine --refresh-full-schema 2026
#   (re-downloads every 2026 session as UDiFF + legacy delivery merged; a 9-date
#    UDiFF archive gap has ISIN filled from sibling dates/NSE masters)
py -3.11 -m engines.analytics.price_adjustment_engine          # incremental latest year (2026)
py -3.11 -B engines/acquisition/stock_history_builder.py       # incremental from manifest date

# 3. Pre-plot checkpoints, then heat-map snapshot
py -3.11 -m engines.common.data_checkpoints
py -3.11 -m engines.analytics.heatmap_engine
```

Raw 2026 bhavcopy is the **full 16-column schema**: UDiFF gives ISIN, previous close,
turnover (converted from rupees to lakhs) and trade count; legacy `sec_bhavdata_full` /
`nselib.capital_market.bhav_copy_with_delivery` gives `AVG_PRICE`, `DELIV_QTY` and
`DELIV_PER`. Nine 2026 sessions have no UDiFF zip in the NSE archive (e.g. 2026-01-15,
2026-01-26); their ISIN is filled from sibling 2026 dates plus the NSE equity/fundamentals
masters (`--fill-isin 2026`, also run automatically at the end of a refresh). Pre-2026 raw
files keep their historical schema (legacy files have no ISIN; ISIN is not force-required
for older years).

`stock_history_builder` only scans year-partitioned `adjusted_equity/<YYYY>/` folders and
ignores `adjusted_equity/sanity/` anomaly extracts (those use raw/unadjusted values and
``*_sanity`` filenames, which would otherwise be picked up by incremental mtime fallback
and override adjusted rows).

The NIFTY 50 cache is refreshed by the RSI Cross builder (`engines/rsi_cross/nifty.py`) via
NSE MCP `get_index_history` (nselib fallback), with sidecar `nifty50_daily.meta.json`.
NSE MCP's Nifty 50 index cache has a finite look-back (~Oct 2024). When MCP returns only
newer rows, `refresh_nifty_cache` merges them over older cached/nselib sessions and records
`source`, `as_of`, `rows` and `merged_older_cache` in the sidecar; the older tail (e.g. the
documented 5-session difference at the 2021 boundary) is preserved and never replaced by a
synthetic proxy.

FPI legacy month-end dates are resolved through NSDL's published fortnight calendar: NSDL
labels the 31-Dec-2012 fortnight as `2012-12-30`, so `resolve_report_date` maps the
requested `2012-12-31` to the available `2012-12-30` report (within 3 days) instead of
leaving it in `fpi_recovery_queue.csv`.

## Outputs

| Path | Purpose |
|---|---|
| `data/intelligence/market_heatmap_snapshot.json` | Full 3-map snapshot incl. evidence and checkpoints |
| `data/intelligence/data_checkpoints.json` | Live pre-plot checks (bulk/block NSE parity, delivery, FPI, NIFTY, bhavcopy) |
| `data/reference/company_classification_v5.csv` + `_meta.json` | NSE-industry-enriched classification (v4 preserved) |
| `data/NSE/delivery/delivery_backfill_status.json` | Delivery backfill summary |

## API (`backend/routers/heatmap.py`)

| Endpoint | Returns |
|---|---|
| `GET /api/heatmap/overview` | as-of, periods, calendar windows, NIFTY benchmark, classification coverage, checkpoints |
| `GET /api/heatmap/stocks?period=1D|1W|1M` | Stock tiles + `top_liquid` (default top 500) + universe |
| `GET /api/heatmap/sectors?period=...` | Sector tiles (no evidence rows) |
| `GET /api/heatmap/sectors/evidence?sector=AUTO&period=1W` | Contributing stocks for the clicked sector + exact contribution fields |
| `GET /api/heatmap/nifty50?period=...` | Index return (official NSE MCP history) + 50 constituent tiles with impact proxy |
| `GET /api/heatmap/checkpoints` | Checkpoint list only |

Returns `503` with the build command when the snapshot is missing; invalid period → `400`.

## Frontend

* Route `/heatmap` → `frontend/src/pages/HeatMapPage.tsx`; nav label **Heat Map**.
* `/broker` redirects to `/portfolio`; broker export CSV upload lives via Portfolio → Dashboard → Open manual ledger.
* **Horizontal side-by-side layout at all widths:** `CURRENT | PRIOR` maps share identical
  tile layout, tile sizes (20D avg traded value) and one shared colour scale; narrow screens
  scroll horizontally instead of stacking vertically. Treemaps are laid out in real CSS pixels
  (ResizeObserver) so both panels fill their card without viewBox letterboxing.
* Controls: tabs (`Stocks` / `Sectors` / `NIFTY 50`), periods (`1D/1W/1M`, default `1W`),
  colour basis (`Return` / `Δ pp` toggle; Δ also shown as text on each tile), liquidity
  (`Top 500 non-ETF` / `All non-ETF`), sector metric (`Price return` / `Turnover-share` /
  `Directional turnover (CMF)`), symbol/sector filter. Theme monospace font, custom dark
  tooltip, lighter sector/tile separators.
* **Checkpoints:** collapsed to a one-line `Pass: x/y · Warn: z/y && Warnings (n)` button
  (expands WARN/FAIL details). A FAIL on `calendar_alignment` / `contribution_reconciliation`
  / `nifty50_constituents` blocks the affected map with an explicit message; WARN stays
  visible without blocking.

## Data definitions

* Windows: `1D` = 1 session, `1W` = 5 sessions, `1M` = 20 sessions; prior window is the
  immediately preceding equal-length window. Exact dates are shown in the header.
* Stock returns: `close[T]/close[T-k] - 1` on corporate-action-adjusted `stock_history`.
  Missing endpoint → `null` + `n/a_*` flag; relisting/gap series are never bridged.
* Sector price return: compounded equal-weight mean of daily constituent returns; stock
  contribution = daily `(ret_i/n_d)` scaled by later gross days (sums to sector return).
* Turnover share: sector average daily traded value / non-ETF universe average daily traded
  value; contribution per stock = share now − share prior (pp sums to sector Δ).
* CMF: sum(((close-low)-(high-close))/(high-low) × traded value) / sum(traded value), current
  vs prior window; **price-volume proxy only**, not FII/DII flow. Contributions are
  `stock numerator / sector denominator × 100` and sum to sector CMF Δ (pp).
* NIFTY 50 impact proxy = constituent return × 20D traded-value weight within the 50; official
  free-float weights are not available from NSE MCP/nselib and are not claimed.
* ETFs: excluded by shared `ETF_SYMBOL_RE`; unclassified non-ETF symbols remain in
  `OTHER` → **Others (unclassified)**. `etf_excluded` reports the **true ETF count** in the
  candidate universe (100 on 2026-12-24), not `universe − loaded`.
* History coverage: classification v5 includes 601 SME / other-series (`SM`/`ST`) or
  inactive symbols that never trade in the NSE EQ archive. They are reported separately as
  `outside_eq_universe_count` in `history_coverage` details (using the latest raw EQ
  bhavcopy symbol set) and are not treated as missing parquet; missing EQ-tradable symbols
  still fail the checkpoint with a WARN naming them.

## Verification (2026-12-26, post data-integrity backfill)

* Snapshot: as_of 2026-12-24; 2,788 non-ETF stocks loaded, 27 sectors (incl. Others), 50
  NIFTY 50 constituents; NIFTY 50 1W `-1.48%`, prior `-0.23%`, source `nse_mcp`.
* Checkpoints: **12/12 PASS** (`bhavcopy_schema` PASS on 2026-12-24 16-column raw file;
  `history_coverage` PASS with 2,788 loaded and 601 non-EQ/SME excluded; `fpi_nsdl_latest`
  PASS with 0 recovery dates; `classification_coverage` PASS with `etf_excluded` 100).
* Data backfill: 252/252 raw 2026 sessions refreshed to full 16 columns (ISIN 0 nulls after
  sibling/master fill; only 1 row overall lacks delivery fields); adjusted_equity 2026
  rebuilt (252/252, 0 errors); stock_history incremental rebuild from 270 adjusted files
  updated 3,075 symbols, manifest now `last_processed_date: 2026-12-24`, 5,548 total
  symbols; 2026 rows carry `prev_close`, `turnover`, `trades`, `isin` (0 nulls in sample).
* FPI: `2012-12-31` mapped to NSDL's published `2012-12-30` report; dataset **353 dates**,
  2012-04-15 → 2026-12-15; recovery queue cleared.
* Targeted tests: 23 passed (`test_heatmap_engine.py`, `test_data_checkpoints.py`,
  `test_nse_equity_acquisition_schema.py`, `test_fpi_engine.py`,
  `test_stock_history_builder_sanity.py`), covering UDiFF/legacy merge, ISIN gap fill,
  sanity-extract exclusion, true ETF exclusion and EQ-tradable missing-history WARN.
* Live: `/api/heatmap/overview` 200, as_of 2026-12-24, regenerated snapshot
  `2026-12-26T10:32:52+00:00`; all 12 checkpoints PASS.
