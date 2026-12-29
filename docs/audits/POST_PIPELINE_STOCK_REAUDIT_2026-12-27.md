# Post-Pipeline Stock Page Re-Audit — 2026-12-27

**Pipeline run:** `20261227_171529` — DONE at 18:05:37 IST (56 stages, ~50 min total)
**Fixed-stage validation before audit:**
- `18A_announcements`: exit 0, 105.6s, 464k+ announcements refreshed (Brotli fix verified)
- `F1_news_sentiment`: exit 0, 47.2s, 27 symbol signals refreshed (pandas-Arrow fix verified)
- `R1_portfolio_risk`: rerun exit 0; 209 positions, 11 excluded; VaR/ES snapshot written

**Audit scope:** fresh live API on 8001 after DataLoader reload; 3 symbols × 30 checks = 90 checks; 83 PASS.

| Symbol | PASS/30 | Non-PASS |
|---|---:|---|
| 360ONE | 27 | valuation `FAIL_MISSING` (ROCE/OPM null for financial services), news `MISSING`, insights harness false-positive |
| PAGEIND | 28 | news `MISSING`, insights harness false-positive |
| POWERINDIA | 28 | news `MISSING`, insights harness false-positive |

All data freshness checks now pass for the three symbols: price/volume vs NSE bhavcopy, technical recompute, momentum, scores, F&O, corporate actions, fundamentals (2026-09-30), valuation (except 360ONE financial-sector nulls), shareholding Q2FY27, holding trends, key levels, consensus, AGM, corporate-confidence date, and data_status coverage.

**Remaining non-PASS items are the previously tracked items:**
1. Explicit “no recent news” / source-unavailable state on the stock page (RSS has no recent mention for these symbols).
2. Audit-harness insights check false-positive (`"Valuation:"` line latch) — insights cite fresh inputs.
3. Financial-sector ROCE/OPM null policy (360ONE: ROCE/OPM unavailable while Screener shows bank/financial ratios).

**Evidence:** `docs/audits/post_pipeline_stock_reaudit_2026-12-27/stock_page_audit_*_post_pipeline_20261227.csv`
