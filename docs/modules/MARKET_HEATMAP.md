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

# 2. Pre-plot checkpoints, then heat-map snapshot
py -3.11 -m engines.common.data_checkpoints
py -3.11 -m engines.analytics.heatmap_engine
```

The NIFTY 50 cache is refreshed by the RSI Cross builder (`engines/rsi_cross/nifty.py`) via
NSE MCP `get_index_history` (nselib fallback), with sidecar `nifty50_daily.meta.json`.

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
* `/broker` redirects to `/portfolio`; broker export CSV upload lives in Portfolio → Ledger.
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
  `OTHER` → **Others (unclassified)**.

## Verification (2026-12-26)

* Snapshot: as_of 2026-12-24; 2,788 non-ETF stocks, 27 sectors (incl. Others), 50 NIFTY 50
  constituents; NIFTY 50 1W `-1.48%`, prior `-0.23%`, source `nse_mcp`.
* Checkpoints: 10 PASS / 2 WARN (`history_coverage`, `bhavcopy_schema`); one-line summary
  renders `Pass: 10/12 · Warn: 2/12 && Warnings (2)`.
* Backend tests: targeted suite passed (49 passed + 1 pre-existing date-string assertion in
  `test_financial_results_acquisition.py`) + 58 RSI Cross tests passed; new
  `tests/test_data_ops_progress.py` (7 passed, incl. subprocess SSE aggregation).
* Frontend: `tsc --noEmit` clean, oxlint clean on changed files; Vitest 15 files / 76 tests
  passed (new `HeatMapPage.test.tsx`, updated `SettingsPage.test.tsx`,
  `DataControlPage.test.tsx`).
* Live: backend 8001 + Vite 5173; `/api/heatmap/overview` 200 (as_of 2026-12-24, 12
  checkpoints), `/api/data/run/shp_acquisition` SSE emits `overall_progress` start/marker/done
  frames; live browser check confirmed horizontal side-by-side treemaps, 12-row Settings
  catalog, and no console errors.
