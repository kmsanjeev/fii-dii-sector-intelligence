# Out-of-Sample Stock Page Re-Audit — NYKAA (2026-12-27)

**Purpose:** Verify the stock page on a new random Nifty500 stock outside the audited 150-stock set and outside Nifty50, PAGEIND, POWERINDIA, and 360ONE.

**Selection:** Randomly chosen with Python `secrets.SystemRandom` from 128 eligible Nifty500 constituents outside the audited set/Nifty50 with EQ master + local stock history + F&O coverage.

**Stock:** NYKAA — FSN E-Commerce Ventures Ltd. (Retail)

**Trusted sources:** NSE EOD bhavcopy 2026-12-24; NSE adjusted equity history; NSE F&O bhavcopy 2026-12-24; NSE corporate-actions master; NSE Integrated Filing XBRL; NSE shareholding-pattern XBRL; Screener.in (Consolidated, 26-Dec-2026); independent recomputation from raw history.

## Verdict

**27/30 checks PASS. Data delivered by the stock page is correct and fresh; remaining non-PASS items are explicit missing-state/harness items.**

| Area | Result | Values / verification |
|---|---|---|
| Price/volume | PASS | Close 375.75, prev 377.75, -0.53%, vol 2,691,642 — exact NSE bhavcopy match |
| Technicals | PASS | Independent recompute from adjusted history: 0 mismatches / max diff 0.0 |
| Momentum | PASS | 30D +5.25%, 90D +12.6%, 365D +45.67% — exact calendar-day returns |
| Scores | PASS | Price score 85.76; Bull Run 60.34 (BULL_RUN); ML bull 79.93; accumulation 99.31 — arithmetic clean |
| F&O | PASS | Expiry 2026-12-29; OI 23,243,750; 1D -8,365,625; 5D -13,628,125; close 375.3; LONG_UNWINDING — exact NSE match |
| Corporate actions | PASS | 1 supported action: Bonus 5:1 ex 10-Nov-2022 — matches NSE master |
| Fundamentals | PASS | As of 2026-09-30 Consolidated; 4 contiguous quarters Q3FY26–Q2FY27; TTM revenue 11,309.47 vs Screener 11,309.0; TTM EPS 1.12 exact; qtr sales growth 28.1% vs 28.0%; profit growth 206.8% vs 206.06% |
| Valuation | PASS | P/E 335.49 vs Screener 324 (+3.55%); ROE 19.49% vs 15.3% (period-end attributable PAT/equity basis); ROCE 22.82% vs 17.2%; BV 5.78 exact; OPM 8.41% vs 8.0%; score 51.18 MODERATE; no NaN growth bug |
| Shareholding | PASS | Q2FY27: promoter 52.07, FII 15.65, DII 22.35, public 9.93 vs Screener 52.07/15.65/22.35/9.92 (max diff 0.01pp); public is actual float, not proxy |
| Holding trends | PASS | 8 quarters Q3FY25–Q2FY27, no bad dates; Q2FY27 FII delta +1.92, DII delta -1.73 |
| Key levels | PASS | As of 2026-12-24, fresh (0 stale days); S1 370.11 < CMP; R1 384.42 > CMP; entry/stop consistent |
| Consensus / AGM / management | PASS | Consensus NEUTRAL fresh 2026-12-27; AGM 2026-08-25 matches NSE official; management NEUTRAL fresh |
| Data status | PASS | EOD 2026-12-24, 17 datasets, covers stale/card sections |

## Non-PASS checks (3)

1. **News — MISSING:** No NYKAA mention in the current 7-day RSS window; `/api/stocks/NYKAA` returns `news: {}`. This is source absence, not a wrong number; explicit “no recent news” state remains pending.
2. **Corporate confidence — MISSING:** NYKAA’s only corporate action in the master is the 2022 bonus, outside the rolling 12-month corporate-confidence window, so `corporate_confidence: {}` is expected. Explicit “no recent corporate actions” empty state remains pending.
3. **Insights — FAIL_STALE_INPUTS (harness false positive):** Insights cite fresh Sep-2026 fundamentals and Q2FY27 ownership (P/E 335.5, ROE 19.5%, ROCE 22.8%, OPM 8.4%, FII +1.92/DII -1.73) but the harness flags the `"Valuation:"` line prefix; previously known false positive.

Evidence: `docs/audits/post_pipeline_stock_reaudit_2026-12-27/stock_page_audit_*_NYKAA_20261227.csv`
