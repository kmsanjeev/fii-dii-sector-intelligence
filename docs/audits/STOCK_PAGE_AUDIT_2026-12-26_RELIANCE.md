# Stock Page Data Audit — RELIANCE (26 Dec 2026)

**Scope:** `/api/stocks/RELIANCE` live payload, local datasets under `data/`, engine code, and trusted sources: NSE bhavcopy/F&O/CA/announcements, official local NSE-derived masters, and Screener.in consolidated (secondary cross-check).

**Market context:** Saturday 26 Dec 2026; last NSE session 24 Dec 2026 (25 Dec holiday).

## Verdict

| Section | Status | Severity |
|---|---|---|
| Price, 52W range, chart history, technical indicators | PASS | — |
| F&O futures OI / signal | PASS | — |
| Corporate actions | PASS | — |
| Bull Run / ML score arithmetic | PASS internally (inherits some stale inputs) | — |
| Market header (Smart Money / FII Conviction) | PASS (market-wide, not stock-specific) | — |
| Key support/resistance + entry/stop | **FAIL — stale 6 months; levels above CMP** | **High** |
| Fundamentals / TTM / growth | **FAIL — missing FY27 quarters, non-contiguous TTM, mislabeled rows** | **High** |
| Valuation (P/E, ROE, ROCE, BV, score) | **FAIL — stale + ROE misdefined + score bug** | **High** |
| Shareholding / holding trends | **FAIL — stale 2 quarters, wrong public_pct, bogus quarter** | **High** |
| News / consensus / AGM | **FAIL — stale ~6 months / misclassified** | **High** |
| Corporate confidence / data_status | **FAIL — future-dated as_of, freshness blind spots** | Medium |
| Analyst insights | FAIL — inherits stale fundamentals/ownership | Medium |
| Return window labels | Approximate (trading-day vs calendar) | Low |
| Astro / Kundli / Gann | PASS — heuristic disclaimers present | Info |
| Daily pipeline health | 1 stage TIMEOUT; fundamentals/news stages not scheduled | Medium |

**Bottom line:** price, technicals, F&O and corporate actions are trustworthy. Fundamental, valuation, ownership, news/consensus and trade-level data are stale or misdefined and should not drive decisions until refreshed. The page's overall freshness indicator hides these stale sections.

---

## 1. Verified correct

### Price & chart
- Close **₹1,228.8**, 1D **−0.50%**, prev close **₹1,235.0**, volume **88,46,107** — matches official `data/NSE/bhavcopy/equity/2026/bhavcopy_20261224.csv`.
- 52W high/low **₹1,611.8 / ₹1,152.2** — matches NSE; `high_52w`/`low_52w` in technical indicators match.
- Adjusted history **7,952 bars**, 1995-01-02 → 2026-12-24, consistent with raw bhavcopy tail.
- 30 Oct 2026 close **₹1,164.9** → 2 Nov 2026 close **₹1,300.0 (+11.6%)**, volume 8.81 Cr, is real and not a split/bonus artifact (only Rs 6 dividend ex-date 2026-06-05 in 2026; latest bonus was 2024-10-28). It followed Q2FY27 board results dated 2026-10-30.
- Intraday chart currently uses yfinance fallback and labels source accurately while no broker is connected (separate broker-MCP workstream).

### Technical indicators (independently recomputed from adjusted `stock_history/RELIANCE.parquet` — exact match)
DMA20/50/200 **1296.75 / 1287.48 / 1308.06**; RSI **29.51**; MACD **−23.5874 / −13.3879 / −10.1995**; ATR14 **24.0981**; Bollinger **1405.09 / 1296.75 / 1188.41** (%B 18.64, width 16.71); ADX **35.76**, +DI **10.82**, −DI **29.59**; OBV **DISTRIBUTING**; trend **DOWNTREND**.

### F&O (official `fo_20261224.csv` — exact match)
- Near future contract **59097**, expiry **2026-12-29**, close **₹1,227.0**, OI **72,323,500**, ChgOI **−35,437,000**, 5D OI **−75,100,500** (17 Dec OI 147,424,000), volume **78,707** → `LONG_UNWINDING` (price −6.7% with OI down).
- Stock option totals on 24 Dec (not shown in the stock F&O card): Call OI **7,217,539,749**, Put OI **4,038,980,112**, PCR **0.5596**; nearest expiry 2026-12-29 CE 103,742,000 / PE 45,803,500.
- Page F&O card displays nearest-futures metrics only; all displayed values are correct as of 2026-12-24.

### Corporate actions (matches `nse_corporate_actions_derived.csv`)
6 actions in 5Y: **Rs 6** ex 2026-06-05; **Rs 5.5** ex 2025-08-14; **Bonus 1:1** ex 2024-10-28; **Rs 10** ex 2024-08-19; **Rs 9** ex 2023-08-21; **Rs 8** ex 2022-08-18. Total dividends 38.5; Screener dividend yield 0.49% consistent.

### Scores
- **Price score 36.83** verified: 35%×30D pct (18.88) + 25%×90D pct (66.24) + 20%×365D pct (35.03) + 15%×sector-rel pct (25.98) + 5%×vol pct (55.12) = 36.83.
- **Bull Run 40.18 WATCHLIST** verified: 0.25×36.83 + 0.20×52.48 + 0.20×48.12 + 0.20×47.44 + 0.15×38.89 = 44.65 base × 0.90 NEUTRAL = 40.18.
- **ML scores** match `ml_scores_combined.csv`: ml_bull_run_score 22.08, accumulation_score 0.027471, forward_return_score 42.2 / prob 0.4225. Outputs internally consistent; model accuracy not audited.
- Insights flag **"FII exit −0.42%, DII buying +0.37%"** equals Q4FY26 vs Q3FY26 deltas (stale but arithmetic correct).

### Header metrics
- **Smart Money −7.4** and **FII Conv 45%** are the global market banner from `/api/market/regime`, sourced from `participant_intelligence.csv` dated **2026-12-24**: FII flow score −21.82, PRO +7.07 → avg = −7.38; FII_conviction = 45% (share of last 20D with positive OI delta). Correct and fresh, but **market-wide, not RELIANCE-specific**.

### Astro / Kundli / Gann
- Astro payload explicitly marks `evidence_class: INTERNAL_HEURISTIC`, `source_status: UNVERIFIED`, `actionability: NON_ACTIONABLE_HEURISTIC` with boundary note. Kundli/Gann card works (`/api/stocks/RELIANCE/kundli?include_gann=true`, Gann price 1228.8 as of 2026-12-26) and shows "Astrology-derived heuristic only". Minor: interpretation `source_status` is `LEGACY_UNSOURCED`.

---

## 2. Findings

### F1 — Key levels stale for 6 months; S1/entry/stop sit above current price (High)
Payload: `as_of_date: 2026-06-30`, `close: 1293.9` vs CMP 1228.8; `conf_sup_1: 1260.97` (labelled Support / S1, **+2.6% above CMP**); `conf_res_1: 1341.76`; entry zone **1280.69–1301.83**, stop **1242.06** — both above CMP; targets 1320.32/1346.74 based on the June close.
- Source `data/intelligence/key_levels.csv` mtime **2026-07-04 20:47 IST**.
- `engines/intelligence/key_levels_engine.py` is **not in `daily_refresh.STAGES`** and is **not a `data_ops` job** — it only runs via manual CLI.
- UI `KeyLevelsCard` displays "as of 2026-06-30" only as a tiny 9px caption; entry/stop/targets are shown as current trade levels. The chart/NOW marker uses live 1228.8 against stale S1/R1, so S1 appears above the current price while still labelled "S1".

### F2 — Fundamentals stale, incomplete and inconsistent (High)
- `data/NSE/results/quarterly_results.csv` has 21 RELIANCE rows, latest `date_end 2026-03-31` (Q4FY26). **Missing Q2FY26 (Sep-2025), Q1FY27 (Jun-2026) and Q2FY27 (Sep-2026).**
- Official NSE announcements (`company_announcements.csv`, refreshed to 2026-12-23) confirm Q1FY27 results in Jul 2026 and Q2FY27 board results on **30 Oct 2026**; latest quarters are public.
- **TTM is not a true trailing 4 quarters:** `valuation_engine._compute_ttm` filters Consolidated rows then takes `tail(4)`, which resolves to **Mar-2025, Jun-2025, Dec-2025, Mar-2026** (Sep-2025 absent). Revenue TTM **1,063,984** vs latest TTM **1,199,033** (Screener, Sep-2026) — understated **11.3%**. Profit TTM **82,017** is attributable PAT and coincidentally close to Screener EPS-implied attributable TTM (60.68 × 1,353.35 ≈ 82,120), but the quarter set is wrong/stale, and Screener's 95,625 net profit includes minority interest.
- **Growth metrics stale/contradictory:** top-level `yoy_revenue_pct`/`yoy_profit_pct` are null; `stock_intelligence` evidence instead reports **41.24% / 43.70%** as AVAILABLE from the same broken row set. Latest reported Q2FY27 vs Q2FY26 (Screener consolidated): Sales **330,601 vs 254,623 (+29.8%)**, Net Profit **29,550 vs 22,092 (+33.8%)**, EPS **18.88 vs 13.42 (+40.7%)**.
- UI tiles `Qtr Sales Growth +12.5%` / `Qtr Profit Growth −12.6%` are actually **Q4FY26 vs Q4FY25** (294,059 vs 261,388; 16,971 vs 19,407) — two quarters stale and no period shown.
- **Mixed statement types / mislabeled labels:** standalone rows (Mar-2024, Jun-2024) mixed with consolidated; window labels shifted (e.g., Apr-Jun 2022 labelled **Q4FY22**, Apr-Jun 2023 labelled **Q4FY23**, Jan-Mar 2024 labelled **Q3FY24**, Apr-Jun 2024 labelled **Q4FY24**); yfinance rows use `filing_date = quarter end` and wrong `date_start` (Jun-2025 row starts 2025-03-31).
- Systemic: `quarterly_results.csv` latest windows contain only **6 symbols for Q4FY26**, **6 for Q3FY26**, and **zero rows for Q1FY27/Q2FY27**. Pipeline doesn't schedule the fundamentals engines; they are manual `data_ops` jobs only (`backend/routers/data_ops.py` lines 177–216), and the NSE XBRL bulk path appears to have stopped well before FY27.

### F3 — Valuation stale, misdefined and score inflated (High)
- **P/E 21.35 vs Screener 20.2:** `valuation_scores.csv` mtime **2026-07-03**; P/E was computed with the ~30-Jun-2026 close (₹1,293.9). At CMP 1,228.8 and current TTM EPS 60.68, P/E ≈ **20.25**. Page simultaneously shows fresh market cap ₹16,62,996 Cr (CMP × 1,353.35 Cr shares) and stale P/E → inconsistent inputs.
- **ROE 7.71% is actually net margin.** `valuation_engine.py:232` explicitly does `df["roe_pct"] = margin_list  # labelled roe_pct for API compat; actually net margin`; 82,017 / 1,063,984 = 7.71%. `stock_intelligence` already marks `roe_pct` **UNTRUSTED_SOURCE** and withholds its value, yet legacy top-level API/UI displays it as ROE 7.7%. Real ROE is ~**8.91%** (Screener). Peer `sector_roe 9.3%` is median of the same net-margin column (`stocks.py:1409–1421`), so the stock-vs-peer ROE comparison is mislabeled on both sides; `sector_roce` is not populated.
- **ROCE 8.51%, Book Value ₹668.04, OPM 19.68%, total equity ₹9,04,030 Cr** all come from `extended_financials.csv` with `as_of_date 2024-12-31` (**725 days stale**, 20 quarters). Current Screener Sep-2026: ROCE **10.3%**, Book Value **₹698** (equity capital 13,533 + reserves 930,871 = 944,404 Cr), TTM OPM **16%** (latest Q 17%).
- **valuation_score 64.72 FAIR_VALUE is invalid arithmetic on top of bad inputs:**
  - `0.4 × pe_score 80.95 + 0.4 × roe_score 30.84 + 0.2 × growth_score 100 = 64.72`.
  - `yoy_profit_pct` is NaN, but `lambda v: max(0, min(100, 50 + v)) if v else 50` treats NaN as truthy; `min(100, 50+NaN)` returns **100** instead of the intended default 50. Correct default yields **54.72 → MODERATE**, not FAIR_VALUE (threshold 55). Verified in Python: `min(100, float("nan")) == 100`.
  - `roe_score 30.84` uses the net-margin proxy, not ROE. Also `growth_score` uses profit growth only and was null→100.
- `company_fundamentals_master.csv` (reference conflicted source) is also stale: mtime 2026-07-08, `LAST_UPDATED 2026-06-09`, PE 22.44, market cap 17,47,050, ROCE 10.26, div yield 0.46 — flagged by `source_conflicts` as non-authoritative.

### F4 — Shareholding stale; public_pct wrong; bogus quarter row (High)
- API latest is **Q4FY26 (31-Mar-2026)**: promoter 50.00, FII 18.67, DII 20.55. **Missing Q1FY27 (Jun-2026) and Q2FY27 (Sep-2026).** Screener: Jun-2026 **50.48 / 17.19 / 21.10** (+ Govt 0.17, Public 11.05); Sep-2026 **50.44 / 16.67 / 21.62** (Govt 0.17, Public 11.08).
- `quarterly_shp.csv` mtime **2026-07-08**, latest window Q4FY26 (1,950 rows); no Q1/Q2FY27 windows. Shareholding engine is manual-only (not in daily pipeline).
- **`public_pct` is defined as 100 − promoter** (e.g., 50.00 for Mar-2026), not actual public shareholding **10.70%** (Mar-2026) / **11.08%** (Sep-2026). It is stored that way in `quarterly_shp.csv` / `holding_trends.csv` and returned by the API. Frontend trend table omits Public, so it is mostly latent in UI but wrong for API consumers.
- **`holding_trends.csv` contains a fake quarter:** `Q3FY25` with `quarter_end_date 29-OCT-2024`, promoter 50.24, FII 20.17, DII 18.31 (submission 08-NOV-2024). Real Dec-2024 (Screener) is **50.13 / 19.16 / 19.02**; the actual Dec-2024 row is absent from `quarterly_shp.csv`. Because the fake row is labelled Q3FY25, the UI's period-gap detector does not flag it.
- Minor: platform DII values run ~0.08–0.09 pp above Screener for recent quarters (20.33 vs 20.25, 20.18 vs 20.10, 20.55 vs 20.46); promoter/FII match.
- Analyst insight ownership flow is therefore Q4FY26, not latest; latest deltas would be FII **−0.52 pp**, DII **+0.52 pp** (Sep-2026 vs Jun-2026).

### F5 — News, consensus, AGM stale and/or misclassified (High)
- **News:** `news_signals.csv` / `news_sentiment.csv` mtime **2026-07-03**; RELIANCE latest article **2026-07-02** (only 1 article, BEARISH). No current news despite official announcements through 2026-12-23.
- **Consensus:** `consensus_scores.csv` mtime **2026-07-03**, `as_of_date 2026-07-03`, score **39.46 SELL**, `signals_used NEWS|DEALS` only (concall/insider null). Inputs: news_norm 0.0 (1 stale article), deal_norm 47.28 (neutral). `institutional_deal_signals.csv` shows 0 institutional deals in last 30D (2 total deals, last 2026-12-24). A SELL verdict built on a single stale bearish article + neutral deals is not a current multi-signal conclusion.
- **AGM:** card shows `date 2026-07-01`, `announcement_type ACQUISITION`, key decision *"Reliance Welfare Association submitted disclosure under SEBI Takeover Regulations."* — a SEBI takeover disclosure, **not an AGM item**. Official NSE announcements confirm the **49th AGM was held 2026-06-19** (proceedings gist 2026-06-19, voting results 2026-06-20, Chairman's statement 2026-06-19). `agm_signals.csv` mtime 2026-07-03 and is not scheduled daily.
- Management is fresh (2026-12-25) but `announcement_types` = `DIVIDEND` (the single 2026 dividend announcement), while 2026 has 159 RELIANCE announcements dominated by PRESS_RELEASE (75), ANALYST_MEET (35), OTHER (16), CREDIT_RATING (9), REGULATORY (9), ACQUISITION (6), etc. Misleading summary of recent filing activity.

### F6 — Future-dated corporate confidence & incomplete data_status (Medium)
- `corporate_confidence.as_of_date` = **2026-12-30** (4 days in the future). Root cause: `corporate_action_intelligence_engine.py:277` sets every row's `as_of_date` to the **global max `ex_date`** in `corporate_action_signals.csv`; the max is IOC 2026-12-30 / CANFINHOME 2026-12-29 (legitimate upcoming ex-dates). RELIANCE's own last action is 2026-06-05 (Rs 6 dividend), count 1, score 0.5 — consistent.
- This triggers `data_status.limitations: "Latest dataset date is in the future relative to provider runtime date."`
- `data_status` overall reports **EOD as_of 2026-12-24** but only covers 7 datasets (bull_run, deal_signals, corporate_confidence, technical, fno, sector_rotation, announcements). It omits stale fundamentals (Mar-2026 / Dec-2024), shareholding (Mar-2026), valuation (Jul-2026), key levels (Jun-2026), news/consensus/AGM (Jul-2026). Page looks fresh while half of it is not.

### F7 — Return windows use trading-day lookbacks with calendar labels (Low)
`price_momentum_engine.py:41–42`: 22/43/65/252 trading days labelled 30d/60d/90d/365d. Example: `ret_90d −1.49%` is as of 21-Sep-2026 vs calendar 90D (25-Sep) ≈ **+0.23%**; `ret_365d −21.75%` is as of 31-Dec-2025 vs calendar 365D ≈ **−21.1%** (Screener 1Y −21%); `ret_30d −9.05%` matches 23-Nov. Should be relabelled as trading-day returns or computed on calendar dates.

### F8 — Pipeline health & unscheduled engines (Medium)
- `data/pipeline_status.json`: state **DONE 43/44**, `1B_bhavcopy_fno` **TIMEOUT** (600.6s, 2026-12-25 15:07→15:17 IST) even though `fo_20261224.csv` and F&O intelligence are fresh; pipeline status does not fail the run.
- `daily_refresh.STAGES` (lines 37–114) omits all fundamentals/shareholding/news/consensus/AGM/key-levels engines. Their last successful runs are Jul 2026. `data_ops.py` exposes manual endpoints for results/valuation/extended financials/shareholding, but nothing schedules them and key_levels/news/consensus/AGM are not even in `data_ops`.
- `company_fundamentals_master.csv` not refreshed since 2026-07-08.

### F9 — Analyst insights inherit stale data (Medium)
Generated insights quote P/E 21.4x, ROE 7.7%, ROCE 8.5%, OPM 19.7%, ownership "Q4FY26 FII −0.42%, DII +0.37%" — all stale/misdefined. Technical sentences (200DMA 1308, 50DMA 1287, 52W low 1152; F&O Long Unwinding) are fresh and correct. Confident prose mixing fresh and stale inputs is a trust risk.

---

## 3. Root causes (code/file)

1. **Scheduling gap:** `engines/orchestration/daily_refresh.py` has 44 stages; none refresh financial results, valuation, extended financials, shareholding, holding trends, key levels, news sentiment/signals, consensus, or AGM signals. Manual-only jobs in `backend/routers/data_ops.py` are never invoked by the scheduler.
2. **XBRL bulk ingestion gaps:** `financial_results_engine.py` latest output lacks FY27 windows entirely (0 rows Q1/Q2FY27; only 6 symbols Q3/Q4FY26 via yfinance fallback); window labels and statement basis are not normalized; yfinance fallback rows have wrong dates. `shareholding_engine.py` similarly hasn't ingested latest quarters; public_pct parser falls back to master non-promoter value (100−promoter).
3. **TTM construction:** `valuation_engine.py:100–156` takes `tail(4)` of filtered rows without checking quarter continuity/completeness, so gaps silently produce a non-contiguous TTM; `yoy_*` null when <8 rows.
4. **Valuation definitions/bugs:** `roe_pct` is net margin (line 232); `growth_score` NaN→100 (lines 259–261); stale score artifact; `stocks.py` uses same wrong field for sector peers.
5. **AGM classification:** `agm_intelligence_engine.py` ranks governance announcements by date/type and lands on SEBI takeover `ACQUISITION`; 49th AGM `REGULATORY` filing is not selected; stale cache.
6. **Future as_of:** `corporate_action_intelligence_engine.py:277` global max ex_date.
7. **Freshness contract:** `data_status` source list excludes fundamental/ownership/levels/news datasets; no stale-section watermark in UI.
8. **Key levels:** manual-only engine (mtime 2026-07-04), UI renders stale levels with only a 9px "as of" caption.

---

## 4. Recommended fixes (priority order)

**P0 — restore trust in existing page**
1. Refresh and schedule: run NSE XBRL financial results for missing Q2FY26, Q1FY27, Q2FY27; refresh shareholding Q1/Q2FY27 + rebuild `holding_trends.csv`; re-run valuation, extended financials, key levels, news sentiment/signals, consensus, AGM; refresh `company_fundamentals_master`.
2. Add all engine stages (or a weekly-fundamentals + daily-key-levels schedule) to the orchestration pipeline; make pipeline state FAIL if any stage fails/times out; add freshness guard.
3. Fix key levels: gate/hide KeyLevelsCard (or watermark "STALE — as of …") unless `as_of_date == latest trading date`; recompute daily after technical stage.
4. Fix valuation engine: true contiguous 4-quarter TTM (validate quarter sequence); actual ROE from balance-sheet equity and TTM PAT (or rename field to `net_margin_pct` and add real `roe_pct`); fix NaN defaults in scoring (use `pd.isna` check → default 50); update peer valuation to use correct fields; recompute valuation_score/labels.
5. Fix shareholding: fetch latest XBRL SHP; parse true public float (not 100−promoter); rebuild holding trends; correct/remove 29-Oct-2024 bogus quarter; verify DII context vs Screener.
6. Fix AGM engine: select actual AGM/EGM filings (e.g., 2026-06-19 REGULATORY gist / 2026-06-20 voting results) and store actual AGM date; do not label SEBI takeover disclosures as AGM. Refresh news/consensus feeds; show signal data dates and stale badges.
7. Fix corporate confidence `as_of_date`: per-symbol last action or run date; never global future ex_date. Expand `data_status` to all displayed datasets and surface stale sections in UI.

**P1 — correctness & UX**
8. Make momentum returns calendar-aligned or relabel as 22/43/65/252 trading-day returns; ensure ret_90d/ret_365d names documented.
9. Fix `financial_results_engine`: normalize statement basis (prefer consolidated, keep standalone separately), correct window labels/filing dates, stop yfinance fallback from overwriting quarter dates; add tests for latest two quarters.
10. Add per-tile `as_of` / stale badges on fundamentals, valuation, shareholding, news, consensus, AGM; add qtr period label to growth tiles; make insights refuse to cite stale fields or include their as-of dates.
11. Rerun `1B_bhavcopy_fno` to clear TIMEOUT; investigate why it hit 600s despite file completion; consider increasing timeout/idempotent skip.

**P2 — tests to prevent regression**
- TTM must have 4 contiguous quarters (unit test with gaps like RELIANCE).
- `valuation_score` NaN defaults (growth_score = 50 when missing) and ROE ≠ net margin.
- `public_pct` = actual public shareholding (10.70 / 11.08), not 100−promoter.
- key_levels freshness gate, AGM 2026-06-19 classification, per-symbol corporate confidence as_of ≤ today.
- data_status includes every rendered dataset and flags stale/future dates.

---

## 5. Evidence snapshots (as audited)

- API payload cached: `C:\Users\hp\AppData\Local\Temp\opencode\reliance_stock_detail.json` (from live `:8001`, 2026-12-26).
- Screener.in consolidated: `C:\Users\hp\AppData\Local\Temp\opencode\screener_reliance.html` (fetched 2026-12-26; latest quarter Sep-2026).
- Official local sources: `data/NSE/bhavcopy/equity/2026/bhavcopy_20261224.csv`, `data/NSE/bhavcopy/fno/2026/fo_20261224.csv`, `data/NSE/equity_master/nse_corporate_actions_derived.csv`, `data/intelligence/company_announcements.csv`.
- Stale artifacts: `data/NSE/results/quarterly_results.csv` (mtime 2026-12-25 but missing FY27 windows), `data/NSE/results/valuation_scores.csv` (2026-07-03), `data/NSE/results/extended_financials.csv` (2026-07-05; RELIANCE as_of 2024-12-31), `data/NSE/shareholding/quarterly_shp.csv` (2026-07-08), `data/NSE/shareholding/holding_trends.csv` (2026-07-08), `data/intelligence/key_levels.csv` (2026-07-04), `data/intelligence/news_signals.csv` / `consensus_scores.csv` / `agm_signals.csv` (2026-07-03), `data/intelligence/corporate_confidence_scores.csv` (as_of 2026-12-30).
