# Out-of-Sample Stock Page Re-Audit — PAGEIND (2026-12-27)

**Purpose:** Re-audit a random Nifty500 stock outside the previously audited 150-stock set (`Nifty50 50 + Midcap50 50 + Smallcap50 50`) and validate the stock page against NSE, Screener and independent recomputation from raw data.

**Sample selection:** From Nifty500 constituents outside the 150-stock audit set with local history and F&O coverage (131 eligible), one was chosen randomly with Python `SystemRandom`: **PAGEIND — Page Industries Ltd.** (Textiles & Apparels, ISIN INE761H01022, F&O STF listed).

**Trusted sources used:** NSE EOD bhavcopy 2026-12-24; NSE adjusted equity history (252 sessions); NSE F&O bhavcopy `fo_20261224.csv`; NSE corporate-actions derived master; NSE Integrated Filing XBRL (Q4FY25-Q2FY27); NSE shareholding-pattern XBRL (8 quarters); Screener.in (ratios, quarterly table, profit-loss TTM, shareholding table); independent pandas/Wilder recomputation from raw history.

**Overall verdict:** **FAIL as found and after data refresh for the whole page** — the Phase 1 data layers (price, technicals, scores, F&O, corporate actions, fundamentals, valuation, shareholding) are genuine and reconcile after refreshing PAGEIND, but the page still has **stale/wrong key levels, missing news/consensus/AGM cards, future-dated corporate confidence, incomplete data_status and label-mismatched momentum windows**. Additionally, the audit exposed a **systemic Phase 1 coverage gap**: the Phase 1 rebuild had only refreshed 150/2,351 symbols, so PAGEIND (and ~2,200 other non-150 symbols) was stale until refreshed for this audit.

## 1. As-found audit (before refreshing PAGEIND)

Initial offline/live audit against fresh backend (port 8002) found PAGEIND was stale outside the 150-stock set:

| Area | As-found PAGEIND | Trusted source | Root cause |
|---|---|---|---|
| Fundamentals | latest QR 2024-12-31, Standalone; revenue TTM 4,832.19; as_of 2024-12-31 | Screener/NSE latest Sep-2026 (Q2FY27), TTM sales ~5,499 | Phase 1 integrated/XBRL refresh was run with `--symbols-file` 150-stock universe |
| Valuation | P/E 48.87; ROE, ROCE, BV null; ext as_of 2024-12-31 | Screener P/E 41.7; ROE 54.3%; ROCE 64.4%; BV 1,352 | Derived from stale QR/extended artifacts |
| Shareholding | latest Q4FY26 (Mar-2026); public_pct 57.11 = 100 - promoter | Screener Sep-2026: promoter 42.89, FII 18.79, DII 32.93, public 5.40 | Shareholding engine had only refreshed 150-symbol universe |
| Holding trends | Q1/Q2FY27 missing | Screener latest Sep-2026 | Rebuilt from stale SHP |

Evidence: `docs/audits/PAGEIND_REAUDIT_AS_FOUND_CHECKS_2026-12-27.csv` and `..._AS_FOUND_SUMMARY_2026-12-27.csv`.

Universe-wide quantification after Phase 1:

| Dataset | All symbols (2,351) | Nifty500 outside 150 (355) |
|---|---|---|
| QR latest >= 2026-06-30 | 150 (6.4%) — 149 audited + PAGEIND | 1/355 (PAGEIND after refresh); 298/355 still latest 2024 |
| SHP latest Q2FY27 | 150 | 1/355 (before PAGEIND refresh: 0/355) |
| Extended / Valuation fresh >= 2026-03/06 | 150 | 1/355 |

This is a **coverage gap, not a parser bug**: the engines work on a new symbol, but the full-universe backfill still needs to run before the platform can be called trustworthy for arbitrary stocks.

## 2. Actions applied for this audit

Using the existing engines (no per-stock code patches), PAGEIND was refreshed from official sources and the backend used for audit was restarted on port 8002:

- `financial_results_engine.py --windows 7 --symbols PAGEIND` → 7 integrated quarters Q4FY25..Q2FY27 added; QR now 24 rows for PAGEIND (latest 2026-09-30, Standalone, zero mixed basis).
- `shareholding_engine.py --windows 8 --symbols PAGEIND` → 8 official SHP XBRL quarters refreshed (Q3FY25..Q2FY27); Q2FY27 promoter 42.89, FII 18.79, DII 32.92, public 5.41.
- `extended_financials_engine.py --agg-only` + `valuation_engine.py` → PAGEIND extended/valuation recomputed (BV 1,351.98, ROCE 69.50%, OPM 21.23%, P/E 43.09, ROE 50.64%, score 70.11 FAIR_VALUE).
- `holding_trend_engine.py` → PAGEIND Q2FY27 and 8-quarter trends present, 0 bad dates.

The other ~2,200 non-150 symbols remain stale; they were not refreshed in this single-stock audit.

## 3. Post-refresh validation against trusted sources

### Passing / validated
| Area | Platform | Trusted reference | Result |
|---|---|---|---|
| Price/volume 2026-12-24 | close 29,500; prev 29,600; 1D -0.34%; vol 38,921 | NSE bhavcopy: same | **PASS (0 diffs)** |
| Technical indicators | DMA20 31,012.25; DMA50 32,730.5; DMA200 36,160; RSI(14) 28.79; MACD -800.76/-729.96/-70.80; ATR(14) 728.25 (Wilder); ADX 32.33 (+DI 11.48/-DI 35.88); BB 32,625.85/29,398.65; 52W high/low 43,855/28,800; vol20 avg 24,723 | independent recompute from 4,876-session adjusted history: exact match (BB uses sample std ddof=1; ATR uses Wilder EWM) | **PASS** |
| Scores | price_score 45.28; bull_run_score 41.75 (components 45.28/34.54/49.13/50/55.56 × 0.9); ML bull 22.21, accumulation 0.0812, forward prob 0.4997 | formula recompute + `ml_scores_combined.csv` | **PASS** |
| F&O futures | expiry 2026-12-29; close 29,580; OI 119,120; 1D -61,620; 5D -187,620; LONG_UNWINDING | NSE `fo_20261224.csv` STF row: close 29,580, underlying 29,500, OI 119,120, ChngInOI -61,620; prior row matches 5D | **PASS (0 diffs)** |
| Corporate actions (5Y) | 20 supported actions, all dividends 2022-2026 (latest 18-Nov-2026 Rs 150) | NSE official corporate-actions master: 20 matching actions, dates/amounts exact | **PASS** |
| Fundamentals (post-refresh) | as_of 2026-09-30 Standalone; TTM revenue 5,499.41; PAT 763.62; EPS 684.62; qtr sales growth +11.5% vs Screener +12.0%; profit +4.0% vs +4.1% | Screener 4Q to Sep-2026: sales ~5,500, EPS 684.62; NSE XBRL corroborated | **PASS** (revenue -0.01%, EPS 0.00%) |
| Valuation (post-refresh) | P/E 43.09; ROE 50.64%; ROCE 69.50%; BV 1,351.98; OPM 21.23%; net margin 13.89%; P/B 21.82; score arithmetic clean | Screener: P/E 41.7 (+3.33%, within 10%), ROE 54.3% (-3.66pp, period-end vs normalised), ROCE 64.4% (+5.1pp), BV 1,352 (0%), OPM 21% (+0.23pp) | **PASS** |
| Shareholding (post-refresh) | Q2FY27: promoter 42.89, FII 18.79, DII 32.92, public 5.41 | Screener Sep-2026: 42.89 / 18.79 / 32.93 / 5.40 | **PASS** (max diff 0.01pp; actual public float, not proxy) |
| Holding trends | Q2FY27 and prior 7 quarters; deltas Q4FY26 -1.72/+1.72, Q1FY27 -0.09/+0.43, Q2FY27 -0.12/-0.01 (FII/DII) | Screener quarter-wise holdings | **PASS** (0 bad dates) |
| Sector peer valuation | TEXTILES: 100 peers; P/E 15.7; ROE 9.2; ROCE 9.5 | medians recomputed from `valuation_scores.csv`: match | **PASS** |
| Insights content | 5 insights: P/E 43.1, ROE 50.6%, ROCE 69.5%, OPM 21.2%, FII/DII deltas Q2FY27, 200DMA/50DMA/52W levels, F&O long unwinding, management neutral | all cited values match refreshed artifacts | **PASS substantively** (harness check false-positive — see below) |

### Failing / incomplete
1. **Support & resistance / key levels — FAIL (critical).** `key_levels.csv` is stale at **2026-06-30** (177 days old) and uses old close 41,370: displayed S1 40,764.58, entry 40,809.64-41,706.21, stop 40,153.11, R1 41,869.34 are all above current CMP 29,500 (wrong side). Independent fresh computation from 24-Dec-2026 history gives support 28,830.56 (W-S2/52W low/round) and 27,985 (M-S1); resistance 29,923 (swing low/prev-month low/round) and 32,568.5 (prev-week high/M-pivot/50DMA); entry 29,181.43-29,691.14; stop 28,398.10; targets 30,137.14/30,774.29. Root cause: key-levels engine not scheduled/updated since June (FIX-21). Note: engine `_atr` uses simple mean (637.14) vs technical_indicators Wilder ATR (728.25) — align methods before next rebuild.
2. **Momentum return labels — WARN.** API 30D -1.99%, 90D -17.94%, 365D -18.16%; calendar-day returns -1.99%, -21.74%, -19.41% (90D diff 3.8pp; 365D diff 1.25pp). `price_momentum_engine.py` uses trading-session lookbacks `{"30d":22,"60d":43,"90d":65,"365d":252}` (90D reference 2026-09-21 vs calendar 2026-09-25; 365D 2025-12-31 vs 2025-12-24) and reads raw bhavcopy rather than adjusted prices (FIX-17). For PAGEIND no bonus/split in window, so only label/window mismatch; `price_score` inherits these windows.
3. **News card — MISSING.** `news_signals.csv` latest 2026-07-03, only 54 symbols; PAGEIND absent (FIX-22).
4. **Consensus — MISSING.** `consensus_scores.csv` latest 2026-07-03, 540 symbols; PAGEIND absent (FIX-23).
5. **AGM card — MISSING.** `agm_signals.csv` latest 2026-07-03, 400 symbols; PAGEIND absent even though official NSE 2026 AGM-related announcements exist on 2026-07-16 and 2026-08-13 (FIX-24).
6. **Corporate confidence as_of — FAIL_FUTURE_ASOF.** PAGEIND as_of_date 2026-12-30 (3 days in future relative to audit date 2026-12-27); score 2.0 and 4 dividend actions are otherwise consistent with the 4 dividends in the last 12 months. Root cause: global max future ex_date used for every symbol (FIX-20).
7. **data_status coverage — FAIL.** Only 7 datasets exposed (bull_run, deal_signals, corporate_confidence, technical, fno, sector_rotation, announcements); missing fundamentals/valuation/extended/shareholding/holding_trends/key_levels/news/consensus/AGM, and it reports the future-dated limitation. Root cause: FIX-04 data-status registry.
8. **Audit harness insights check — false positive.** Check marks FAIL if any insight starts with `"Valuation:"` (baseline Phase-0 latch); current insights cite fresh values and Q2FY27 ownership, so this is not a data defect.

## 4. Evidence artifacts
- `docs/audits/PAGEIND_REAUDIT_FINDINGS_2026-12-27.csv` — findings/remediation matrix
- `docs/audits/PAGEIND_REAUDIT_AS_FOUND_CHECKS_2026-12-27.csv` / `..._AS_FOUND_SUMMARY_2026-12-27.csv`
- `docs/audits/PAGEIND_REAUDIT_AFTER_REFRESH_CHECKS_2026-12-27.csv` / `..._AFTER_REFRESH_SUMMARY_2026-12-27.csv`
- Raw NSE inputs: `data/NSE/bhavcopy/equity/`, `data/NSE/bhavcopy/fno/2026/fo_20261224.csv`, `data/NSE/equity_master/nse_corporate_actions_derived.csv`, `data/NSE/nsecache/xbrl_integrated/xml`, `data/NSE/nsecache/xbrl_shp`.

## 5. Required next actions before sign-off
1. **Run full-universe Phase 1 backfill** (financial results + extended + valuation + shareholding + holding trends) for all symbols, not only the 150-stock audit set; only 150/2,351 symbols are current today.
2. Fix/refresh **key levels** (FIX-21) and align ATR method.
3. Close Phase 2/3 items: momentum label/adjusted-price fix (FIX-17), corporate confidence as_of (FIX-20), data_status coverage (FIX-04), news (FIX-22), consensus (FIX-23), AGM (FIX-24).
4. Restart the production API process after artifact refreshes so in-memory `data_loader` caches serve fresh data.
