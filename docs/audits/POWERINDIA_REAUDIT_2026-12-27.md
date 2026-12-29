# Out-of-Sample Stock Page Re-Audit — POWERINDIA (2026-12-27)

**Purpose:** Validate another stock page outside the previously audited 150-stock set and PAGEIND, using the same trusted-source audit protocol.

**Sample selection:** From Nifty500 constituents outside the 150 audited stocks and PAGEIND, with local history + F&O coverage (130 eligible), one was chosen randomly with Python `SystemRandom`: **POWERINDIA — Hitachi Energy India Ltd.** (Capital Goods).

**Trusted sources used:** NSE EOD bhavcopy 2026-12-24; NSE adjusted equity history; NSE F&O bhavcopy `fo_20261224.csv`; NSE official corporate-actions master; NSE Integrated Filing XBRL and shareholding XBRL; Screener.in (quarterly results, ratios, shareholding, 26-Dec-2026).

**Overall verdict:** **FAIL as found → trustworthy after symbol refresh**, with two remaining non-data items: **news missing** (external RSS coverage) and the known audit-harness **insights false-positive**. The stale fundamentals/valuation/shareholding/holding-trends sections were caused by the same **full-universe Phase 1 coverage gap** found on PAGEIND (only 150 + PAGEIND refreshed before this audit), not by parser failures.

## 1. As-found audit

9/30 checks non-PASS:

| Area | As-found POWERINDIA | Trusted source | Root cause |
|---|---|---|---|
| Fundamentals | latest QR 2024-12-31 Standalone; missing Q2FY26–Q2FY27; TTM revenue 6,196.53 | Screener Sep-2026 (2026-09-30), TTM sales ~10,326 | Symbol outside refreshed 150/PAGEIND set |
| Valuation | P/E 414.7; ROE/ROCE/BV null; OPM 9.08; ext_as_of 2024-12-31 | Screener P/E 110.0; ROE 21.9%; ROCE 29.4%; BV 1,291; OPM 15.0 | Stale QR/extended artifacts |
| Shareholding | Q4FY26 (Mar-2026); public_pct 28.69 (100−promoter proxy) | Screener Q2FY27: 71.31 / 11.96 / 6.54 / public 10.19 | Symbol outside refreshed set |
| Holding trends | latest Q4FY26; missing Q1FY27/Q2FY27 | Q2FY27 present | Stale SHP source |
| News | MISSING (file mtime 2026-07-03) | recent news or explicit source-unavailable | News engine not refreshed in this pass |
| Insights | FAIL_STALE_INPUTS | fresh Sep-2026 + Q2FY27 | Harness false-positive (flags any "Valuation:" line) |

Already fresh as found: price/volume, technicals, momentum returns, price/Bull Run/ML scores, F&O, corporate actions, key levels, consensus, AGM, corporate confidence, `data_status` (17 datasets).

## 2. Refresh actions (existing engines, no per-stock patch)

- `financial_results_engine.py --windows 8 --symbols POWERINDIA` → QR 22 rows, latest 2026-09-30 (`nse_integrated_xbrl`)
- `shareholding_engine.py --windows 8 --symbols POWERINDIA --refresh` → Q2FY27 holdings refreshed
- `extended_financials_engine.py --symbols POWERINDIA` → OPM/ROCE/BV rebuilt from integrated XBRL sidecar
- `valuation_engine.py` → P/E, ROE, score recomputed
- `holding_trend_engine.py` → 8-quarter trends incl. Q1FY27/Q2FY27

## 3. Post-refresh validation

**28/30 checks PASS.** Validated values:

- **Price/volume 2026-12-24:** close 30,700; prev 30,840; 1D −0.45%; volume 69,539 → exact NSE match.
- **Technicals:** 0 API mismatches vs independent recompute from adjusted history.
- **Momentum:** 30D +1.52%, 90D −1.08%, 365D +66.67% → exact calendar-day returns (FIX-17/18 confirmed on another symbol).
- **Scores:** price_score 76.48; bull_run 50.75 (WATCHLIST); ML bull 59.42; accumulation 1.2701; forward prob 0.6497 → 0 arithmetic mismatches.
- **F&O:** expiry 2026-12-29; OI 215,950; 1D −91,900; 5D −185,275; close 30,645; LONG_UNWINDING → exact NSE F&O match.
- **Corporate actions:** 5 supported actions match NSE official master.
- **Fundamentals:** as_of 2026-09-30 Standalone; TTM revenue 10,326.46 vs Screener 10,327.0; EPS 270.24 vs 270.23; 4 contiguous quarters Q3FY26–Q2FY27.
- **Valuation/extended:** P/E 113.6 vs Screener 110.0 (+3.27%); ROE 20.93% vs 21.9% (−0.97pp); ROCE 24.66% vs 29.4% (−4.74pp); BV 1,290.49 vs 1,291 (−0.04%); OPM 14.83% vs 15.0% (−0.17pp); score 53.49 MODERATE. ROCE difference is period-end vs Screener normalised basis.
- **Shareholding:** Q2FY27 promoter 71.31, FII 11.96, DII 6.54, public 10.19 → exact 0.00pp match vs Screener; actual public float, not proxy.
- **Holding trends:** 8 quarters, latest Q2FY27, 0 bad dates; FII delta −0.48, DII +0.21.
- **Key levels:** as_of 2026-12-24; S1 30,250.85 < CMP 30,700 < R1 31,334.08; entry 30,186.35–31,008.19; stop 29,797.09; ATR 1,027.3.
- **Consensus/AGM/corporate confidence/data_status:** consensus NEUTRAL 50.0 (fresh 2026-12-27, no malformed tokens); AGM 2026-08-28 matches NSE official AGM announcements; corporate confidence as_of 2026-12-27 (score 0.5, 1 dividend); data_status EOD 2026-12-24, 17 datasets covering stale sections.

### Remaining non-PASS (not data derivation bugs)
1. **News MISSING:** POWERINDIA has no current RSS mention and `news_signals.csv` was last refreshed 2026-07-03. F1 news stage is wired into daily pipeline; full RSS/LLM refresh and explicit no-recent-news/source-unavailable state remain pending.
2. **Insights FAIL_STALE_INPUTS (false positive):** insights cite fresh P/E 113.6, ROE 20.9%, ROCE 24.7%, OPM 14.8% and Q2FY27 ownership; harness fails because a line starts with `"Valuation:"` (known baseline latch).

## 4. Evidence artifacts
- `docs/audits/POWERINDIA_REAUDIT_FINDINGS_2026-12-27.csv`
- `docs/audits/POWERINDIA_REAUDIT_AS_FOUND_CHECKS_2026-12-27.csv` / `..._SUMMARY_...` / `..._RAW_...`
- `docs/audits/POWERINDIA_REAUDIT_AFTER_REFRESH_CHECKS_2026-12-27.csv` / `..._SUMMARY_...` / `..._RAW_...`

## 5. Required next actions
1. Run the full-universe Phase 1 backfill so arbitrary stocks (currently only 151/2,351 fresh before this refresh) do not need manual symbol refreshes.
2. Run/refresh news sentiment stage and expose explicit no-recent-news/source-unavailable state.
3. Fix the audit harness insights check (false positive).
