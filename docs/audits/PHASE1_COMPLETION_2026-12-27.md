# Phase 1 Completion — Core Data Correctness (2026-12-27)

**Scope:** FIX-05..FIX-12, FIX-14, FIX-15 (engine/data correctness only; API/UI rollout and Phase 2/3 items untouched).
**Universe:** 150-stock baseline (`Nifty50 50 + Midcap50 50 + Smallcap50 50`) at EOD trade date 2026-12-24; reporting quarter Q2FY27 (2026-09-30).

## 1. Headline outcomes

| Area | Task | Baseline | Phase 1 result |
|---|---|---|---|
| Fundamentals ingestion | FIX-05 | 0/150 fresh; 19 missing | 149/149 non-BIRET fresh to 2026-09-30; 18/19 missing resolved; BIRET explicit `OUT_OF_SCOPE_N/A` |
| Normalization | FIX-06 | 116/131 mixed basis; bad labels/dates | 0 mixed basis; 0 bad window/date_start/filing dates; canonical Consolidated-preferred series |
| Contiguous TTM | FIX-07 | 93/131 non-contiguous | 149/149 target TTM contiguous; non-contiguous fail-closed; API TTM matches local QR 100% |
| Extended financials | FIX-08 | 130/130 stale (2024-12-31), 60/130 anomalies | 149 as_of 2026-09-30; BV anomalies 0/148; 11 residual anomalies documented (9 ROCE + 2 OPM) |
| Coverage registry | FIX-09 | 19 missing unexplained | Coverage registry generated on save; BIRET N/A; MCX fallback explicit |
| True ROE / net margin | FIX-10 | 131/131 ROE == net margin | 0/149 ROE == net margin; ROE = TTM attributable PAT / latest equity; `net_margin_pct` separate |
| NaN scoring bug | FIX-11 | 131/131 growth_score=100 when NaN | 0 NaN growth bugs; 0 label flips; missing inputs default neutral 50 |
| P/E freshness | FIX-12 | 105/128 mismatch >10% | 129/146 within 10% vs Screener; 17 documented Screener top-ratio basis conflicts; 2 loss-making null |
| Shareholding | FIX-14 | 0/150 fresh; 0/146 public_pct match | 149/150 latest Q2FY27; public_pct 149/149 within 0.02pp; same-quarter P/F/D max 0.02pp; 0 bad dates |
| Holding trends | FIX-15 | 26/150 bad dates; 0 Q2FY27 | 0 bad dates; 149/149 target Q2FY27 present; 8-quarter window; consecutive deltas verified |

**Phase 1 gates (documented residual exceptions):** G4 PASS, G5 PASS with documented basis exceptions, G6 PASS with BIRET N/A (FIX-28 Phase 3). Phase 2/3 fail categories remain untouched by design.

## 2. Evidence by gate

### G4 — Fundamentals
- `quarterly_results.csv`: 23,412 rows / 2,351 symbols. Target: 149/149 covered at 2026-09-30 (148 latest rows `nse_integrated_xbrl`, 1 `yfinance_quarterly` for MCX); 13 fallback rows total (MCX 5, DATAPATTNS 4, CMPDI 2, HBLENGINE 1, RELIANCE 1).
- Integrated filing parser covers IndAS, Banking, Insurance (IFRS/LI/GI) and NBFC taxonomies; raw XML cached under `data/NSE/nsecache/xbrl_integrated/xml`.
- Fundamentals checks in offline recheck: 149/149 non-BIRET PASS for freshness, contiguous TTM, basis/labels, API vs local QR. Screener 4Q comparison: ITC documented gross-vs-net revenue difference (36.73%); SBILIFE Screener has no quarterly table. All other 147/149 within tolerance.
- Coverage registry: `data/NSE/results/fundamentals_coverage_registry.csv` (2,355 entries: 2,350 `COVERED_OFFICIAL`, 1 `COVERED_FALLBACK` MCX, 4 REIT/InvIT `OUT_OF_SCOPE_N/A`).

### G5 — Valuation
- `valuation_scores.csv`: 2,351 rows; target 149 rows with `ttm_contiguous=True`, `as_of_date=2026-09-30`, `price_date=2026-12-24`.
- True ROE reconciles with Screener within 10pp for 143/148 comparable stocks; 5 >10pp differences are documented basis/normalisation differences (HBLENGINE, INDIGO, JSWSTEEL, SUZLON, TMPV).
- `extended_financials.csv`: 149/149 target fresh at 2026-09-30 (85 days vs trade date; 0 stale >365). Book value anomalies vs Screener: 0/148.
- Extended anomalies vs Screener: 11 documented (ROCE 9: KALYANKJIL, BSE, COALINDIA, AVANTIFEED, BATAINDIA, GRSE, HBLENGINE, NUVAMA, TRITURBINE; OPM 2: GRASIM, ITC). All are Screener line-item/normalisation basis differences, not XBRL/unit corruption.
- ROCE/OPM withheld (null, not fabricated) for 12 financial-sector names (banks/NBFC/insurers) and 4 fallback/taxonomy names (MCX, CMPDI, DATAPATTNS, STARHEALTH); documented in exceptions CSV and `LIMITED_FOR_FINANCIAL_SECTOR` evidence contract.
- P/E residual exceptions: 17 stocks where Screener top-ratio `Stock P/E` conflicts with Screener's own consolidated P&L TTM EPS; platform P/E matches consolidated TTM EPS basis. INDIGO/TMPV negative TTM EPS → P/E null; SBILIFE Screener quote/P&L unavailable.
- `valuation_scores.csv` exposes `net_margin_pct`, `roe_basis`, `pe_basis`, `ttm_contiguous`, `ttm_status`, `ttm_periods`, `ttm_basis`, `price_date`, `price_close`, `total_equity_cr`, `book_value_per_share`, `roce_pct`, `opm_pct`, `shares_cr_current`.

### G6 — Shareholding & holding trends
- `quarterly_shp.csv` target: 149/150 latest `30-SEP-2026` (Q2FY27), BIRET out of scope. Latest sources: 147 `nse_xbrl`, 2 `screener` fallback (MCX absent from NSE feed; ONGC Q2FY27 official feed unavailable).
- Parser fixes: promoter optional for no-promoter companies, employee-trust and government reconciliation, fraction/percent scale handling, context-aware category mapping, sum/block validation, filing-season windows, source-priority dedupe.
- Recheck: public_pct matches actual public float 149/149; same-quarter promoter/FII/DII max diff 0.02pp vs Screener; all 4 SHP checks PASS for 149/149 non-BIRET. Three harness heuristic flags (BAJAJHFL, TATAINVEST, JBMA) are false positives where public is close to `100 - promoter` because other holders are small; actual public and all checks match (documented).
- `holding_trends.csv`: 14,287 rows / 1,978 symbols; target 149/149 have Q2FY27 and prior 7 quarters; 0 non-quarter-end dates; RELIANCE Q4FY26/Q1FY27/Q2FY27 deltas verified (e.g., FII 18.67 → 17.20 → 16.67, DII 20.47 → 21.11 → 21.64).

## 3. Recheck artifacts & residual exceptions

Generated offline from refreshed API cache (`C:\Users\hp\AppData\Local\Temp\opencode\phase1_combined_cache`, 149 API payloads refreshed + BIRET baseline payload preserved) with:
```
py -3.11 -B scripts/audit_stock_page.py run --mode offline --cache-dir <phase1_combined_cache> --universe-file scripts/audit_data/stock_page_audit_universe_150.csv --output-dir <phase1_recheck_final> --tag 2026-12-27 --audit-date 2026-12-27
```
Artifacts:
- `docs/audits/PHASE1_RECHECK_150_STOCKS_2026-12-27.csv` — 150-row per-stock summary
- `docs/audits/PHASE1_RECHECK_CHECKS_2026-12-27.csv` — full per-check evidence
- `docs/audits/PHASE1_RECHECK_BASELINE_METRICS_2026-12-27.csv` — baseline-oriented metric table (several metric definitions encode Phase 0 failure diagnostics such as "any populated ext_as_of fails"; use the check-level CSV/summary for Phase 1 pass/fail: summary `fundamentals_status=PASS` 149/149, `valuation_status=PASS` 149/149, shareholding checks all PASS 149/149 non-BIRET)
- `docs/audits/PHASE1_BASIS_EXCEPTIONS_2026-12-27.csv` — 61 explicitly documented exceptions across G4/G5/G6 (basis differences, financial-sector N/A, fallback limitations, heuristic false positives, BIRET N/A)

Notes:
- BIRET is counted FAIL_MISSING in offline recheck because its baseline API payload is a Phase 3 UI/API 404 task (FIX-28); it has an explicit N/A registry entry and is not an unexplained gap.
- Phase 2/3 checks still fail as expected: corporate_actions (58), momentum CA distortions (7), key_levels, news, consensus, AGM, corporate_confidence, data_status coverage, stale insights. Not in Phase 1 scope.
- Harness fix included: `valuation_status` now defaults to `PASS` when rebuilt valuation freshness/definition checks are clean (previously stayed `FAIL` unconditionally in summary).

## 4. Tests & lint

```
py -3.11 -B -m pytest tests/test_phase1_fixes.py tests/test_fundamental_evidence.py \
  tests/test_phase0_known_bugs.py tests/test_audit_stock_page_harness.py \
  tests/test_financial_results_acquisition.py tests/test_stock_intelligence_contract.py \
  tests/test_stock_institutional_evidence.py -o addopts="" -q -o log_cli=false
# 39 passed, 10 xfailed (remaining xfails are Phase 2/3 contracts)
```
Additional verification:
- Phase 1 focused suite: 31 passed, 10 xfailed.
- `ruff check --select F,E9` on all Phase 1 modified Python files: All checks passed.
- `scripts/audit_stock_page.py fixtures`: PASS (4 contracts + diff).
- Removed strict-xfail markers for fixed contracts: FIX-07 TTM, FIX-10 ROE, FIX-11 NaN scoring, FIX-08 extended, FIX-07 valuation freshness, FIX-14 SHP public_pct/freshness, FIX-15 holding trend dates (8 tests now normal passes).

## 5. Files added/updated in Phase 1

Engine/code:
- `engines/fundamentals/integrated_filings.py` (new) — NSE Integrated Filing metadata/XML cache/context-aware parser.
- `engines/fundamentals/financial_results_engine.py` — integrated ingestion, yfinance fallback, normalization, coverage registry, sidecar.
- `engines/fundamentals/ca_adjust.py` (new) — filing-date-aware bonus/split share-basis adjustment.
- `engines/fundamentals/extended_financials_engine.py` — canonical-basis TTM OPM/ROCE, CA-adjusted BV/shares, regulatory-deferral handling, optimized grouping.
- `engines/fundamentals/valuation_engine.py` — contiguous TTM, true ROE + net margin, CA-adjusted P/E, NaN-neutral scoring, freshness/basis fields.
- `engines/fundamentals/shareholding_engine.py` — hardened SHP XBRL parser/validation, filing-season windows, Screener fallback, dedupe.
- `engines/management/holding_trend_engine.py` — deterministic quarter-end/period and delta rebuild.
- `backend/routers/stocks.py` — new fundamentals fields (net margin, basis/as_of, CA shares), canonical-basis quarterly growth, shareholding latest-date sort by parsed date.
- `backend/services/fundamental_evidence.py` — trust rebuilt true ROE with basis marker; legacy shape remains UNTRUSTED_SOURCE.
- `scripts/audit_stock_page.py` — `valuation_status` default PASS fix.
- `tests/test_phase1_fixes.py` (new), `tests/test_fundamental_evidence.py`, `tests/test_phase0_known_bugs.py`, `tests/test_financial_results_acquisition.py`.

Data artifacts (engine-generated):
- `data/NSE/results/quarterly_results.csv`, `integrated_quarterly_raw.csv` (new sidecar), `extended_financials.csv`, `valuation_scores.csv`, `fundamentals_coverage_registry.csv` (new).
- `data/NSE/shareholding/quarterly_shp.csv`, `holding_trends.csv`.
- `data/NSE/equity_master/company_fundamentals_master.csv` (latest promoter/FII/DII refresh by shareholding engine).

Docs/tracker:
- `docs/audits/PHASE1_COMPLETION_2026-12-27.md` (this file), recheck CSV artifacts and `PHASE1_BASIS_EXCEPTIONS_2026-12-27.csv`.
- `docs/audits/FIX_PLAN_TASKS_2026-12-27.csv` — FIX-05/06/07/08/09/10/11/12/14/15 marked Completed with evidence; FIX-30 remains In Progress (Phase 2/3 tests pending).

No `git add` / commit performed. Pre-existing unrelated dirty files (risk engines, `.env.example`, runtime logs, Phase 2/3 artifacts) were left untouched.
