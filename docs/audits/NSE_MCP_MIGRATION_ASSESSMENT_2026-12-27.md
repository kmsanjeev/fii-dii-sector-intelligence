# NSE MCP vs nselib — Data Acquisition Migration Assessment

**Date:** 27-Dec-2026  
**Question:** Can engines fetch data via NSE MCP instead of nselib? Can all engines be migrated to NSE MCP?  
**Method:** live `tools/list` inventory + read-only live calls to both official NSE MCP servers, cross-checked against every engine currently importing/using nselib or NSE endpoints.

## 1. Live NSE MCP inventory (verified 27-Dec-2026)

| Server | Endpoint | Tools | Actual coverage |
|---|---|---:|---|
| cm-market | `https://mcp.nseindia.in/cmmkt/mcp` | 18 | **Current-session live snapshots only**: `cm_get_stock_quote`, `cm_get_equity_stocks` (prefix filter, limit 500), indices quotes, gainers/losers/movers, open/close bell, market wrap, SME/bonds/call-auction snapshots, data status. Delayed 1–3 min; stale outside session; no history. |
| nse-bhavcopy | `https://mcp.nseindia.in/bhavcopy/cm/mcp` | 25 | **Daily EOD cash + indices + derived tools**: `get_stock_history` (max 3 months/call, chain via `next_end_date`), `get_bulk_quote`, `get_ltp_by_date`, `get_corporate_actions` (per symbol), `get_index_history`/`snapshot`/`performance`/`valuation`/`movers`/`compare_indices`, `search_symbols`/`nse_lookup_symbol`, and derived tools (`get_price_performance`, `get_52_week_high_low`, `moving_average`, `get_volatility`, `get_volume_analysis`, `compare_stocks`, `get_stock_vs_index`, top movers/volume/breadth/market mood, cache status). |

**No tools exist** for: financial results/XBRL, balance sheets, shareholding patterns, F&O/futures/options/OI, participant flows, block/bulk deals, corporate announcements, board-meeting/event calendar, full equity master/ISIN/series, index constituents/weights, trading-holiday calendar, delivery data, or bulk all-stocks-single-date bhavcopy.

### Live live-call findings

- `get_cache_status`: **3,458,185 records**, **7,210 symbols**, **1,233 dates**, cache range **2021-12-27 → 2026-12-24**, retention **5 years**, 3-month chunking via `next_end_date`.
- `get_stock_history("RELIANCE", 3, "2026-12-24")`: 62 rows, OHLCV + series/volume/turnover; **unadjusted** (RELIANCE 2024-10-28 close 1334.35 vs prev 2655.70 after 1:1 bonus); `deliveryQty` returned **0** on sampled rows (RELIANCE/APOLLOHOSP) — no usable delivery data.
- `get_corporate_actions("APOLLOHOSP", ...)`: count 9, `Annual General Meeting/Dividend` rows correctly typed `DIVIDEND`; RELIANCE/HINDUNILVR include Demerger as `OTHER`. Required args: symbol, fromDate, toDate (per-symbol only; no bulk list); fields exDate, actionType, purpose, adjustmentFactor (no record date/structured dividend amount/ratio fields).
- `get_index_history("Nifty 50", 12, "2026-12-24")`: 246 rows from 2025-12-24; `endDate 2019-12-31` returns error/no data (finite cache; older history needs nselib/local cache).
- `cm_get_stock_quote("RELIANCE")`: current-day snapshot (last trade 2026-12-24 16:00:28; updatedAt 2026-12-26); `cm_get_equity_stocks(limit=2, symbolFilter="RELI")` works prefix-filtered, current-day only.

## 2. Engine-by-engine compatibility

| Engine / module | Data needed today | Current source | NSE MCP equivalent | Verdict |
|---|---|---|---|---|
| `engines/acquisition/nse_equity_acquisition_engine.py` | Daily all-stock EQ bhavcopy + delivery report (1995→today) | nselib + NSE archives | `get_stock_history` only per-symbol, 5Y max, 3M chunks, **unadjusted**, `deliveryQty=0`; no bulk date/all-stock tool | **NO — keep bulk ETL; optional per-symbol validation/fallback only** |
| `engines/acquisition/delivery_history_engine.py` | Deliverable qty/percentage history | nselib | None (deliveryQty=0) | **NO** |
| `engines/acquisition/nse_fno_acquisition_engine.py` | F&O futures/options bhavcopy, OI, expiry | nselib derivatives + archive | No F&O tools at all | **NO** |
| `engines/acquisition/nse_corporate_actions_acquisition_engine.py` | All-symbol 5Y+ corporate actions, record dates, dividends/bonus/split | nselib + archives | `get_corporate_actions` per-symbol, 5Y, limited fields; no bulk endpoint | **PARTIAL — validation/fallback/on-demand only; not primary bulk** |
| `engines/fundamentals/financial_results_engine.py` | Quarterly XBRL results for all symbols | nselib/NSE XBRL master | No financial-results/XBRL tools | **NO** |
| `engines/fundamentals/extended_financials_engine.py` | Balance-sheet XBRL (equity, capital employed, PBT, finance cost, depreciation) | nselib/NSE XBRL archive | No balance-sheet tools | **NO** |
| `engines/fundamentals/shareholding_engine.py` | Promoter/FII/DII/public SHP XBRL | nselib/NSE XBRL archive | No shareholding tools | **NO** |
| `engines/participant/participant_acquisition_engine.py` | FII/DII/Pro/Client cash + F&O participant flows/OI | nselib derivatives/capital_market | No participant tools | **NO** |
| `engines/corporate/block_bulk_deal_engine.py` | Block/bulk deals history | nselib + NSE API | No deal tools | **NO** |
| `engines/corporate/corporate_event_calendar_engine.py` | Board meeting/results/AGM calendar | nselib + NSE API | No event-calendar tools | **NO** |
| `engines/corporate/announcement_intelligence_engine.py` | Corporate announcements history | NSE API bulk endpoint | No announcement tools | **NO** |
| `engines/equity_master_engine.py` | Full EQ master (symbol/ISIN/series/listing) | nselib | Only symbol lookup/search, no master/ISIN | **NO (partial lookup only)** |
| `engines/analytics/classification_refresh_engine.py` / constituents | NSE index constituent lists | nselib indices/archives | Index history/snapshot/performance/valuation exist but **no constituents/weights** | **NO** |
| `engines/common/holiday_engine.py` | Trading-holiday calendar | nselib | No holiday tool | **NO** |
| `engines/rsi_cross/nifty.py`, heatmap, sector rotation | Recent index history/snapshot | NSE MCP first + nselib fallback | `get_index_history`/`get_index_snapshot`/`get_index_performance` | **YES for recent window; keep nselib/local for older history** |
| Live quote paths (RSI Cross live screener) | Current-session cash quotes | NSE MCP `cm-market` already | `cm_get_stock_quote`, `cm_get_equity_stocks`, `get_bulk_quote` | **YES (already using MCP); live-snapshot only** |
| Technical/F&O/key-levels/momentum/valuation engines | Local computation from stored data | Local files | Not data sources; MCP derived tools are unadjusted/partial | **NO (do not replace local computation)** |

## 3. Answer

**Can data be fetched via NSE MCP instead of nselib?** Yes for a limited set: live current-session quotes, recent per-symbol daily OHLCV (last 5 years, 3-month chunks, unadjusted, no delivery), recent index history/snapshot/performance/valuation, per-symbol corporate actions (last 5 years), and symbol search.

**Can ALL engines be migrated to NSE MCP?** **No.**
- 10+ engines cannot be migrated at all because equivalent MCP tools do not exist (fundamentals/XBRL, balance sheets, shareholding, F&O, participant flows, block/bulk deals, event calendar, announcements, equity master/ISIN, index constituents/weights, trading holidays, delivery history).
- Even for covered data, MCP cannot replace the bulk primary ETL: per-symbol calls vs one daily all-stock bhavcopy; 5-year cache retention; 3-month chunk chaining; unadjusted prices; no delivery; limited corporate-action fields; unknown rate limits/SLA; current-day-only `cm-market`.
- Replacing nselib/archives with MCP for covered engines would introduce new gaps (history cutoff, unadjusted prices, no delivery, missing bulk snapshots) and would not fix the stock-page root causes (those are scheduling, XBRL/normalization, formula bugs, freshness contract, UI gating).

## 4. Recommended architecture

**Do not do a full migration. Use a hybrid, capability-based provider policy:**

1. **Primary bulk/history/regulatory ingestion:** keep nselib + NSE archive/direct API for equity EOD bhavcopy+delivery, F&O, financial results/XBRL, extended financials, shareholding, participant, deals, event calendar, announcements, equity master, index constituents, holidays. Fix these engines per `FIX_PLAN_AND_RECHECK_2026-12-27.md`.
2. **NSE MCP as official validation/fallback layer:**
   - Use `nse-bhavcopy` `get_corporate_actions` to validate/cross-check corporate-action classification (it already returns AGM/Dividend correctly as DIVIDEND) — add to audit/checkpoints and optional on-demand fallback.
   - Use `get_index_history`/`get_index_snapshot`/`get_index_performance` for recent index/benchmark parity (existing RSI Cross/heatmap pattern).
   - Use `get_stock_history` selectively for recent per-symbol validation/gap-fill of raw OHLCV (not for adjusted technicals/momentum; remember unadjusted + no delivery).
   - Use `cm-market` live quotes only for live snapshot use cases, not ETL.
3. **No MCP-only migration for any current nselib engine**; add a provider-capability registry and per-domain provider chain (`primary → fallback → validation`) rather than hard-coding one source globally.
4. **Update ADR-005 policy** to document provider roles: nselib/direct NSE archives remain primary for bulk/regulatory; NSE MCP is official read-only live/recent validation source (this is consistent with existing ADR-029/RSI Cross behavior).

## 5. Suggested additions to fix plan

- Add audit check(s): use NSE MCP `get_corporate_actions` to independently verify corporate-action lists for a sample (e.g., RELIANCE/APOLLOHOSP/HINDUNILVR) and verify Nifty/indices via `get_index_history`.
- Add a generic `engines/common/nse_mcp_client.py` (or reuse `engines/rsi_cross/nse_mcp.py` low-level transport) if scheduled validation jobs are added; keep read-only guardrails and timeouts/retries.
- Do **not** block the engine fixes on MCP migration. Implement the planned engine fixes first; then optionally add MCP validation as a secondary source in the recheck harness.
