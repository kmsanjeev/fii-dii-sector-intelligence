# Out-of-Sample Stock Page Re-Audit — BHARATFORG (2026-12-27)

**Requested symbol:** BHARATFORG — Bharat Forge Ltd. (Nifty500, Automobile & Auto Components; not Nifty50)
**Trusted sources:** NSE EOD bhavcopy 2026-12-24; NSE adjusted equity history; NSE F&O bhavcopy 2026-12-24; NSE corporate-actions master; NSE Integrated Filing XBRL; NSE shareholding-pattern XBRL; Screener.in (Consolidated + Standalone, fetched live); independent recomputation from raw history.

## Verdict

**27/30 checks PASS. Nothing materially incorrect in price, technicals, momentum, scores, F&O, corporate actions, fundamentals, shareholding, key levels, consensus, AGM, or corporate confidence.** The 3 non-PASS checks are:
1. P/E vs Screener difference — **basis mismatch, not a bad consolidated number** (details below).
2. News card `MISSING` — no recent RSS mention for BHARATFORG in the 7-day window.
3. Insights `FAIL_STALE_INPUTS` — known audit-harness false positive (`"Valuation:"` prefix latch); prose cites fresh Sep-2026 / Q2FY27 data.

## Verified values

| Area | Result | Values / verification |
|---|---|---|
| Price/volume | PASS | Close ₹1,840.90, prev ₹1,893.50, -2.78%, vol 513,465 — exact NSE bhavcopy match |
| Technicals | PASS | 0 mismatches vs independent recompute from adjusted history (max diff 0.0) |
| Momentum | PASS | 30D +6.90%, 90D -8.32%, 365D +26.91% — exact calendar-day returns; no bonus/split in last 366d |
| Scores | PASS | Price score 74.06; Bull Run 50.53 (`WATCHLIST`); ML bull 61.12 — arithmetic exact |
| F&O | PASS | Expiry 2026-12-29; OI 3,499,000; 1D OI -2,486,500; 5D -3,953,500; fut close 1,838.20; basis -2.70; `LONG_UNWINDING` — exact NSE F&O match |
| Corporate actions | PASS | 0 missing vs NSE master; 2 dividends in last 12M; latest 2026-07-03; corporate confidence 1.0 `MODERATE` |
| Fundamentals | PASS | Latest 2026-09-30 Consolidated; 4 contiguous quarters Q3FY26–Q2FY27; TTM revenue ₹18,380.88 cr vs Screener ₹18,381 cr (0.0% diff); TTM EPS 14.28 vs Screener 14.16 (₹0.12 difference from Q2FY27 EPS reported 5.77 in XBRL vs 5.65 displayed by Screener; net profit matches ₹278.7 cr vs ₹279 cr) |
| Shareholding | PASS | Q2FY27: promoter 43.12, FII 15.20, DII 33.04, public 8.64 vs Screener 43.12 / 15.20 / 33.04 / 8.63 (max diff 0.01pp); public is real float; 8 quarters Q3FY25–Q2FY27 |
| Holding trends | PASS | Q2FY27 deltas: FII +0.16pp, DII +0.85pp, promoter -0.95pp (matches Screener); no bad/missing quarters |
| Key levels | PASS | As of 2026-12-24; close 1,840.90; S1 1,807.19 < CMP; entry 1,814.63–1,856.66; stop 1,780.08; R1 1,922.61 > CMP |
| Consensus / AGM / management | PASS | Consensus NEUTRAL (as_of 2026-12-27); AGM 2026-08-11 matches NSE filing; management NEUTRAL (holding signal FII_DII_DIVERGENCE) |
| Data status | PASS | EOD 2026-12-24, covers stale/card sections; valuation/extended-financials notes correctly flag older dated evidence |
| Valuation (excluding P/E basis) | PASS | Book value ₹235.43 vs Screener ₹235 (0.2%); OPM 16.35% vs 16.0%; valuation score 12.18 `EXPENSIVE_OR_WEAK`; no NaN growth bug |

## Note on the P/E discrepancy (only numeric mismatch)

- **API P/E:** 128.91 = CMP ₹1,840.90 / consolidated TTM EPS ₹14.28 (NSE XBRL sum of Q3FY26 5.53 + Q4FY26 4.86 + Q1FY27 -1.88 + Q2FY27 5.77).
- **Screener displayed P/E:** 89.8 on its consolidated page. However Screener's own consolidated quarterly table shows TTM EPS **14.16** (Q3FY26 5.53 + Q4FY26 4.86 + Q1FY27 -1.88 + Q2FY27 5.65), which implies **~130x** at ₹1,841, and Screener's own meta says Profit ₹695 Cr with Mkt Cap ₹89,959 Cr (also ~129x). 89.8 implies earnings of ~₹1,002 Cr (~₹20.5 EPS), which matches neither the consolidated TTM table nor the standalone page (standalone P/E shown separately as 69.0).
- **Conclusion:** the API's 128.91x is the mathematically correct consolidated TTM P/E from NSE filings. Screener's top-line P/E appears to use a normalized/annualized earnings basis (or lags the TTM exceptional items); this is a basis difference rather than stale platform data. The audit's `valuation_status` also remains PASS; the verdict's `failed_sections` omitted valuation (harness aggregation quirk).
- **ROE/ROCE difference:** API ROE 5.94% = TTM attributable PAT ₹682.92 Cr / period equity ₹11,505.81 Cr; ROCE 10.42% on TTM EBIT. Screener ROE 12.0% / ROCE 12.6% are annual-average-equity / FY26-based. TTM profit was hit by exceptional items (Q1FY27 -₹358 Cr, Q4FY26 -₹98.7 Cr, Q3FY26 -₹55.7 Cr); hence trailing ROE/P/E look much worse than Screener's normalized figures. Basis labels are exposed in the API (`TTM_ATTRIBUTABLE_PAT/PERIOD_EQUITY`, `PRICE/TTM_EPS_ADJUSTED`).

## Non-PASS checks (3)

1. **Valuation / P/E — FAIL (basis artifact):** API 128.91 vs Screener 89.8 (+43.55%); reconciled above to consolidated TTM EPS.
2. **News — MISSING:** No BHARATFORG mention in the current 7-day RSS window; `/api/stocks/BHARATFORG` returns `news: {}`. Explicit "no recent news" state remains pending.
3. **Insights — FAIL_STALE_INPUTS (harness false positive):** 6 insights cite fresh data — P/E 128.9, ROE 5.9%, ROCE 10.4%, OPM 16.4%, Q2FY27 ownership (FII +0.16, DII +0.85, promoter -0.95). Harness latches on the `"Valuation:"` line prefix. Minor copy artifact: "1Y return: +27% (below Nifty if <15%)" template text is awkward.

**Evidence:** `docs/audits/post_pipeline_stock_reaudit_2026-12-27/stock_page_audit_*_BHARATFORG_20261227.csv`
