# Nifty 50 Stock Page Audit — Evidence Report (26 Dec 2026)

**Status:** Nifty 50 sample evidence only — not a final verdict (pending 25 midcap + 25 smallcap sample).  
**Audit date:** 26-Dec-2026 (market closed; last NSE session 24-Dec-2026).  
**Universe:** `data/NSE/indices/nifty_50_constituents.csv` (50 symbols, downloaded 26-Dec-2026).  
**Method:** live `/api/stocks/{symbol}` payloads + local datasets vs official NSE EOD/F&O/corporate-action/announcement data and Screener.in consolidated pages (fetched 26-Dec-2026). Independent technical recomputation from last 252 adjusted parquet files.

## CSV deliverables
- **`nifty50_stock_audit_2026-12-26.csv`** — one row per stock, section statuses + key values (main summary, 50 rows).
- **`nifty50_stock_audit_checks_2026-12-26.csv`** — long format: 30 checks × 50 symbols = 1,500 rows, with API value, verified value, difference, evidence source and root cause.
- **`nifty50_stock_audit_aggregate_2026-12-26.csv`** — 30-row aggregate across the 50 symbols (pass/fail/warn/missing counts, examples, root cause).

## What passed (50/50)
| Check | Result |
|---|---|
| Close, prev close, 1D%, volume vs NSE bhavcopy 24-Dec | 50/50 PASS |
| Technicals (DMA20/50/200, RSI, MACD, ATR, Bollinger, ADX, OBV, 52W) vs independent recompute | 50/50 PASS exact; API matches recompute 50/50 |
| F&O futures contract/OI/1D OI/5D OI/close/expiry/signal vs NSE F&O bhavcopy | 50/50 PASS |
| Price score, Bull Run composite, ML output math | 50/50 PASS (but 3 momentum inputs CA-corrupted) |
| Management sentiment as_of freshness | 50/50 as_of 2026-12-25 |

## Key findings from the 50-stock sample
1. **Corporate actions — 17/50 incomplete.** `Annual General Meeting/Dividend` entries are classified `AGM_EGM` and dropped by the stock corporate-actions endpoint (missing 2-3 older annual dividends; e.g., APOLLOHOSP, BEL, INFY, TITAN). 33/50 match official master.
2. **Momentum — raw bhavcopy corrupts bonus/split stocks.** `price_momentum_engine` reads raw bhavcopy (unadjusted): TECHM (Bonus 1:1, 30-Nov-2026) 30D return -49.89% vs +0.22% adjusted, 90D -42.85% vs +15.08%; KOTAKBANK (split Jan-2026) 365D -76.83% vs +17.85%; TRENT (bonus Jun-2026) 365D -24.96% vs +12.28%. Separately, 37/50 have >1pp calendar-vs-trading-day label differences (22/43/65/252 sessions labelled 30/60/90/365D).
3. **Fundamentals — stale, partial and inconsistent (50/50 fail).**
   - 42/50 have any fundamentals; 0/50 fresh vs Screener Sep-2026; 42/50 stale by 6–24 months (median 21 months): 40 latest QR = 2024-12-31, 2 = 2026-03-31, 8 absent (AXISBANK, ETERNAL, HDFCBANK, HDFCLIFE, KOTAKBANK, SBILIFE, SBIN, TMPV).
   - Local QR lacks Sep-2026 for 50/50 and the last 5 quarters for 48/50; 41/42 rows mix Standalone + Consolidated; 29/42 TTM tails are non-contiguous.
   - API TTM vs current local QR last-4: 39/42 differ >1% (valuation_scores.csv mtime 2026-07-03 predates QR mtime 2026-12-25). Examples: TCS 128,232 vs 250,537; INFY 41,764 vs 158,218; HCLTECH 25,889 vs 88,894.
   - API TTM vs Screener 4Q at API's own as_of: 41/42 differ >10% (only RELIANCE 0.64% within); HINDALCO 46,038 vs 321,187 (-80%).
4. **Valuation — stale + definitional bugs.**
   - P/E: 31/41 comparable differ >10% from Screener (median +20.5%); ADANIENT 10,842.86 vs 96.30; BAJFINANCE 3.66 vs 31.20; HINDALCO 31.66 vs 8.87.
   - **ROE is net margin**: 42/42 populated rows have `roe_pct == profit_ttm/revenue_ttm` (TCS 19.03 vs Screener ROE 51.8; NESTLEIND 14.39 vs 74.2; RELIANCE 7.71 vs 8.91). `valuation_engine.py:232`.
   - Extended financials: 41/41 rows as_of 2024-12-31 (725 days stale) with anomalies (INFY BV 2.42 vs 244, ROCE 3,254.89% vs 40%; TECHM BV 334.41 vs 151; BSE ROCE 13.28 vs 60).
   - **Valuation score NaN bug**: 42/42 populated rows have yoy_profit_pct=null → growth_score=100 (NaN truthy) instead of default 50 (+10 pts); corrected label flips for 17/42 (INFY 80.70 CHEAP_QUALITY→70.70 FAIR_VALUE; RELIANCE 64.72 FAIR_VALUE→54.72 MODERATE).
5. **Shareholding — stale + wrong public_pct + quarter-date bugs.**
   - 48/50 latest Q4FY26 (Mar-2026, ~6 months behind); ADANIENT Q1FY14 and TRENT Q3FY13 are broken. FII stake moved median -1.18pp (max abs 12.78pp) since API snapshot; 45/48 moved >0.2pp FII.
   - `public_pct` matches actual public float in **0/48**; 48/48 match non-promoter proxy (~100−promoter): AXISBANK 91.86 vs 6.44; HDFCBANK 100 vs 15.64; ITC 100 vs 15.96; RELIANCE 50.0 vs 10.70.
   - Same-quarter values match Screener within 0.2pp in 41/48; 7/48 fail (DRREDDY FII 33.08 vs 21.14; HINDALCO 34.13 vs 29.96; GRASIM 17.18 vs 14.91).
   - holding_trends: 9/50 have non-quarter-end dates mistaken as quarter ends (RELIANCE 29-OCT-2024, HDFCBANK 28-AUG-2025, JIOFIN 21-APR-2026, SHRIRAMFIN 08-APR-2026); all missing Sep-2026, 47 missing Jun-2026.
6. **Key levels — 50/50 stale 6 months** (as_of 2026-06-30, 177 days). Relative to live CMP: S1 above CMP 14/50, entry-low above CMP 19/50, stop above CMP 14/50, R1 below CMP 21/50 (e.g., RELIANCE S1 1260.97 > 1228.8).
7. **News / consensus / AGM — stale or misclassified.**
   - News: 38/50 missing; 12/50 stale ~Jul-2026 (TCS 2026-07-02, RELIANCE 2026-07-02, TITAN 2026-06-26).
   - Consensus: 23/50 missing; 27/50 as_of 2026-07-03; 3 malformed signals_used (`CONCALL||DEALS`: BEL, LT, M&M); labels 22 NEUTRAL, 4 BUY, 1 SELL.
   - AGM: 32/50 empty; 18/50 present but 0 are AGM/EGM (MANAGEMENT_CHANGE 9, ACQUISITION 5, CAPEX_EXPANSION 2, FUNDRAISE 1, BOARD_OUTCOME 1); 0/50 dates match official NSE 2026 AGM announcements (all 50 have official AGM-related announcements). RELIANCE card shows 2026-07-01 ACQUISITION vs 49th AGM 2026-06-19.
8. **Corporate confidence / data_status — future date & blind spots.**
   - corporate_confidence as_of 2026-12-30 (+4 days) in 48/50 (global max future ex_date IOC 2026-12-30/CANFINHOME 2026-12-29); missing 2 (ETERNAL, INDIGO). data_status future limitation 50/50.
   - data_status reports EOD 2026-12-24 but covers only 7 fresh datasets; none covers fundamentals, valuation, shareholding, holding_trends, key_levels, news, consensus, AGM (0/50).
9. **Analyst insights** — 50/50 cite stale fundamentals/ownership (42 quote stale P/E-ROE-ROCE-OPM; 44 quote Q4FY26, 6 quote bogus Q1FY27).

## Root-cause summary (all evidenced in checks CSV)
- Scheduling gap: `engines/orchestration/daily_refresh.py` has 44 stages but **none** refresh financial results, valuation, extended financials, shareholding, holding_trends, key levels, news/consensus/AGM; `key_levels_engine` is not even a `data_ops` job.
- XBRL/normalization: `financial_results_engine` latest data for Nifty50 stops at 2024-12-31 (except 2 symbols at 2026-03-31); window labels, date_start, filing dates, and Standalone/Consolidated basis are mixed; banks/insurers/new listings have no rows.
- `valuation_engine._compute_ttm` uses `tail(4)` without continuity check; `roe_pct` is net margin; NaN→growth_score 100; stale `valuation_scores.csv` artifact.
- `extended_financials` stale and has context/unit anomalies (INFY etc.).
- `shareholding_engine` stores non-promoter as public_pct; XBRL context mismatches (DRREDDY/HINDALCO/GRASIM); holding_trends quarter_end parsing errors.
- `price_momentum_engine` reads raw bhavcopy (ignores bonus/split) and labels trading-day lookbacks as 30/60/90/365D.
- `corporate_action_intelligence_engine` misclassifies AGM/Dividend as AGM_EGM; `corporate_confidence` stamps global max future ex_date; `agm_intelligence_engine` picks latest governance announcement, not AGM.
- `stocks.py`/`data_loader.py` freshness contract includes only 7 datasets, so page-level data_status hides stale sections.

**Caveats:** Screener is a secondary cross-check (consolidated pages; SBILIFE page is standalone and lacks ratios; INDIGO is loss-making so P/E is N/A; for JIOFIN/TECHM Screener shows newer interim shareholding periods Oct/Dec-2026). Official NSE data verified price/technical/F&O/CA/announcements. No code/data fixes were applied in this audit.
