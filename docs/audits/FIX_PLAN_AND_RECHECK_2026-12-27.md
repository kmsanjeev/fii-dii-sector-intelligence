# Fix Plan & Recheck Protocol — Stock Page Data Integrity (150-stock audit baseline)

**Created:** 27-Dec-2026  
**Baseline evidence:** `FINAL_VERDICT_150_STOCKS_2026-12-27.csv`, `all_150_stock_audit_checks_2026-12-27.csv`, `all_150_stock_audit_summary_2026-12-27.csv`  
**Scope:** all NSE stock pages; 150-stock set is the acceptance gate, then full Nifty500 / platform universe.  
**Status:** PLAN ONLY — no code or data fixes applied yet. Task tracker: `FIX_PLAN_TASKS_2026-12-27.csv`.

## 1. Objective & Definition of Done

Restore trustworthy stock pages without rewriting the already-correct price/technical/F&O layers:

- **0/150 stocks** with unexplained high-severity failures in the 30-check audit; every displayed dataset has a valid `as_of`, source and freshness state.
- **No silent stale data:** if a source/engine is genuinely unavailable, the API/UI must show N/A or an explicit STALE/NOT AVAILABLE warning — never stale values presented as current.
- **Engine-level fix:** every NSE stock inherits the fix from the shared pipeline/engines/UI; no per-stock patches.
- **Durable:** pass the recheck after a full rebuild **and after two consecutive scheduled daily pipeline runs** with no manual intervention.

### Baseline to beat (150 stocks: Nifty50 50 + Midcap 50 + Smallcap 50)

| Check | Baseline before fix | Target after fix |
|---|---:|---:|
| Price vs NSE bhavcopy (covered) | 149/149 pass (BIRET 404) | 100% covered; BIRET supported or explicit N/A |
| Technicals vs independent recompute | 149/149 exact | 100% covered exact |
| F&O futures vs NSE bhavcopy | 85/85 listed pass (65 N/A) | 85/85 listed pass (keep N/A) |
| Fundamentals fresh (latest quarter) | **0/150** (131 stale + 19 missing) | 100% covered fresh or explicit out-of-scope with UI warning |
| TTM 4 contiguous quarters | 93/131 fail | **0 fail** |
| Standalone+Consolidated mixed | 116/131 | **0 mixed** |
| API TTM vs current local QR (>1%) | 121/131 fail | **0 fail** |
| API TTM vs Screener 4Q at as_of (>10%) | 130/131 fail | 0 unexplained; ≤2% or documented line-item mapping |
| P/E differs >10% vs Screener | 105/128 comparable | 0 unexplained; ≤2% or documented accounting difference |
| ROE == net margin | **131/131** | **0**; true ROE present and reconciled |
| Extended financials stale (2024-12-31) | **130/130** | 0 stale; all latest available quarter |
| Extended financials value anomalies | 60/130 | 0 unexplained |
| Valuation score NaN→100 bug | **131/131** | **0**; defaults explicit (neutral 50) |
| Valuation label flips (from NaN fix) | 57/131 | 0 unexplained after full recompute |
| Shareholding fresh | **0/150** | 100% latest filed quarter within SLA |
| public_pct matches actual public float | **0/146** | 100% comparable |
| holding_trends bad quarter dates | 26/150 | **0** |
| Key levels stale | 149/150 (1 missing) | **0** stale/missing for covered |
| Key levels wrong side of CMP | 135/150 | **0** |
| Corporate actions missing dividends | 58/150 | **0**; scope for Demerger/Interest explicit |
| Momentum CA distortion | 7/150 materially | **0** |
| News fresh / stale-or-missing | 0 fresh; 135 missing + 15 stale | Fresh within SLA or explicit source-unavailable badge |
| Consensus fresh / malformed pipes | 0 fresh; 93 missing + 57 stale; 5 malformed | Fresh or explicit badge; **0 malformed** |
| AGM actual AGM/EGM | **0/150** (38 misclassified, 112 missing) | Present only for real AGM/EGM with official date; otherwise explicit N/A |
| corporate_confidence future as_of | 131/131 populated | **0 future-dated** |
| data_status covers stale sections | **0/150** | 100% displayed datasets covered |
| Insights cite stale inputs | 147/150 | **0** |

## 2. Fix Principles

1. **Fix the pipeline, not the stock.** Every fix lands in shared engines/data contracts/schedulers/UI guards and is verified across 150 stocks + full Nifty500.
2. **One canonical snapshot.** `quarterly_results`, `valuation_scores`, `extended_financials`, `quarterly_shp`, `holding_trends`, `key_levels`, news/consensus/AGM/corporate confidence are regenerated together and stamped with the same pipeline `run_id`/version; API/UI must not mix generations.
3. **Fail closed.** Missing/invalid/stale data becomes null and an explicit freshness state, never a fallback to old values or zero.
4. **Don't touch verified layers.** Price, technical and F&O engines remain unchanged except tests/regression harness; any refactor must keep 149/149 exact and 85/85 F&O pass.
5. **Every displayed field has provenance:** `source`, `period_end`, `filed_at`, `retrieved_at`, `basis`, `as_of`, `freshness_state`.

## 3. Workstreams & Tasks

Priorities: **P0** = correctness/release blocker; **P1** = coverage/robustness; **P2** = monitoring/optimization. Task IDs match `FIX_PLAN_TASKS_2026-12-27.csv`.

### WS-1 Orchestration, Scheduling & Freshness Contract (P0)

| ID | Task | Primary files | Acceptance / gate |
|---|---|---|---|
| FIX-01 | Add missing stages to scheduler: financial results (weekly + event-triggered), valuation, extended financials, shareholding, holding trends, key levels (daily), news, consensus, AGM; add explicit timeout/retry; make overall pipeline FAIL if any critical stage fails/times out (currently 43/44 DONE with 1B TIMEOUT). | `engines/orchestration/daily_refresh.py` (STAGES lines 37-114), `engines/orchestration/refresh_scheduler.py`, `backend/routers/pipeline.py` | Full run has 0 failed/timed-out critical stages; last-run timestamps prove every artifact fresh; 2 consecutive daily runs pass |
| FIX-02 | Introduce artifact manifest/snapshot versioning and atomic publish; couple QR → valuation → extended → scores → API cache; block serving stale generation; enforce per-dataset SLA in `data_loader.freshness_for`. | `engines/common/config.py`/pipeline helpers, `backend/services/data_loader.py`, `backend/routers/stocks.py` | API shows per-section as_of; no mixed-generation values; stale artifact returns STALE/null not old values |
| FIX-03 | Fix `1B_bhavcopy_fno` 600s timeout/idempotency and pipeline reporting; add lock/partial-download guards. | `engines/acquisition/nse_fno_acquisition_engine.py`, `daily_refresh.py` | Stage completes within timeout on two runs; no false DONE on timeout |
| FIX-04 | Extend `data_status` registry to every displayed dataset and expose section-level freshness/limitations (`fundamentals`, `valuation`, `shareholding`, `holding_trends`, `key_levels`, `news`, `consensus`, `agm`, `corporate_confidence`). | `backend/services/data_loader.py`, `backend/routers/stocks.py`, freshness UI | 0/150 datasets silently stale; data_status lists all displayed datasets; UI stale badges tested |

### WS-2 Fundamentals & XBRL Normalization (P0)

| ID | Task | Primary files | Acceptance / gate |
|---|---|---|---|
| FIX-05 | Rebuild financial results ingestion: NSE XBRL master windows through current quarter (Q1/Q2FY27 and latest), backfill Sep-2025 gap; support bank/insurance XBRL taxonomies; include new listings; remove silent coverage gaps. | `engines/fundamentals/financial_results_engine.py`, `data/NSE/results/quarterly_results.csv` | Latest quarter present for all 150 covered; 0 stale vs expected quarter (or documented out-of-scope); 19 missing resolved or explicit N/A |
| FIX-06 | Normalize statement records: separate Consolidated/Standalone with explicit `basis`; canonical preference Consolidated; derive `window_label`, `date_start`, `filing_date` from period-end/XBRL context; dedupe; reject malformed rows/dates; stop yfinance fallback from injecting quarter-end filing dates and wrong `date_start`. | `financial_results_engine.py`, data-validation module | 116/131 mixed → 0 mixed; 0 bad labels/date_start/filing in fixtures; data schema tests pass |
| FIX-07 | Fix TTM contract: require 4 contiguous quarters (80–100 day gaps) ending latest period; add explicit `ttm_contiguous`, `ttm_basis`, `ttm_periods`; fail closed/null + stale when gaps; consistent attributable PAT/EPS/share count. | `engines/fundamentals/valuation_engine.py:100-156`, tests | 93/131 non-contiguous → 0; TCS/RELIANCE/BAJFINANCE fixtures correct; API TTM matches local QR 100% |
| FIX-08 | Rebuild extended financials from latest XBRL balance sheets; fix context/unit corruption; validate equity>0, capital employed>equity, sane ROCE/OPM/BV; null on invalid; backfill all universe. | `engines/fundamentals/extended_financials_engine.py` | 130/130 stale → 0 stale; INFY/BSE/TECHM/NESTLEIND/HINDALCO anomalies fixed or null; 0 unexplained anomalies vs Screener |
| FIX-09 | Coverage audit/health report for missing fundamentals (banks/insurers/new listings/REITs); explicit out-of-scope registry with API/UI warning; never a silent 404. | `financial_results_engine.py`, `valuation_engine.py`, `equity_master_engine.py` | Missing 19 → 0 unexplained; BIRET/others resolved or explicit out-of-scope |

### WS-3 Valuation Definitions & Scores (P0)

| ID | Task | Primary files | Acceptance / gate |
|---|---|---|---|
| FIX-10 | Remove mislabeled ROE: rename to `net_margin_pct`; compute true ROE = TTM attributable PAT / balance-sheet equity (period-end or average, documented); expose true ROE in API/stock_intelligence; recompute peer ROE medians (don't reuse net margin). | `valuation_engine.py:223-233, 254-256`; `backend/routers/stocks.py:1409-1421`; `stock_intelligence` legacy mapping | 131/131 ROE==net margin → 0; true ROE reconciles with Screener/balance sheet within tolerance; stock_intelligence no longer marks ROE untrusted |
| FIX-11 | Fix NaN handling in all scoring: `pd.isna` explicit default (growth 50 / neutral), require real growth; remove truthiness bug; recompute valuation_score/labels and recalibrate/document thresholds; rebuild `valuation_scores.csv`. | `valuation_engine.py:236-276`, `data/NSE/results/valuation_scores.csv`, tests | 131/131 growth bug → 0; 57 label flips reviewed; 0 label flips caused by NaN default |
| FIX-12 | P/E & valuation freshness: use current close/latest contiguous TTM; shares/PAT/EPS consistent; stamp as_of/price date; stale price → P/E marked STALE, not served as current; reconcile vs Screener line-item differences. | `valuation_engine.py`, `stocks.py`, `frontend/src/pages/StocksPage.tsx` | 105/128 P/E mismatch → 0 unexplained; ≤2% or documented basis difference; UI labels basis/as_of |
| FIX-13 | Update fundamental/valuation tiles & peer displays: corrected labels (ROE real, net margin separate, P/E basis), per-tile as_of/stale badge, no stale score presentation. | `frontend/src/pages/StocksPage.tsx` | Frontend tsc/vitest pass; visual/UX check confirms no mislabeled ROE and stale tiles watermarked |

### WS-4 Shareholding & Holding Trends (P0)

| ID | Task | Primary files | Acceptance / gate |
|---|---|---|---|
| FIX-14 | Fix shareholding ingestion: fetch latest Q1/Q2FY27 windows; parse true PublicShareholding (separate non-promoter); validate category percentages sum ~100; correct XBRL category/context mapping (DRREDDY/HINDALCO/GRASIM/ASTRAL/COLPAL); reject bad filings (MCX 2018, AFCONS 31-Oct-2024); latest quarter only when valid. | `engines/fundamentals/shareholding_engine.py:319-388`, `data/NSE/shareholding/quarterly_shp.csv` | 0/150 fresh → 100% latest filed quarter within SLA; 0/146 public_pct mismatch; same-quarter diff ≤0.2pp except documented rounding; 0 bad dates |
| FIX-15 | Fix holding trends: regenerate from clean `quarterly_shp`; quarter_end from period end (never filing/submission date); fix deltas/conviction; reject non-quarter timestamps; backfill Q1/Q2FY27. | `engines/management/holding_trend_engine.py`, `data/NSE/shareholding/holding_trends.csv` | 26/150 bad dates → 0; all 150 have Q2FY27; UI gap detector shows real missing quarters if any |
| FIX-16 | Update shareholding/ownership UI: display true Public %; fix holding trend table; add as_of/quarter; insights use latest quarter only. | `frontend/src/pages/StocksPage.tsx`, `stocks.py` | UI displays public float accurately; no stale Q4FY26 owner-flow text |

### WS-5 Market-Derived Signals: Momentum, Corporate Actions, Confidence, Key Levels (P0)

| ID | Task | Primary files | Acceptance / gate |
|---|---|---|---|
| FIX-17 | Fix momentum source: use `adjusted_equity`/`stock_history` adjusted closes (or apply corporate-action adjustment); never raw bhavcopy; recompute 30/60/90/365D, vol_ratio, percentiles, `price_score`, Bull Run, ML features/scores. | `engines/intelligence/price_momentum_engine.py` (raw reads, LOOKBACKS lines 41-42), downstream `bull_run_probability_engine.py`, `ml_scorer`, `feature_engineering.py` | 7 CA-distorted stocks (TECHM/KOTAKBANK/MCX/TDPOWERSYS/LICI/TRENT/ECLERX) → 0; returns match adjusted calendar series; recomputed scores snapshot |
| FIX-18 | Make return labels honest: compute calendar-day returns at exact target dates or explicitly rename to ~22/43/65/252 sessions; document in API/UI; tests for DST/holidays. | `price_momentum_engine.py`, `stocks.py`, UI labels | 123/143 >1pp warning → either 0 vs calendar or explicit session labels; no mislabeled 30D/90D/365D |
| FIX-19 | Fix corporate-action classification order: parse Dvidend/Bonus/Split/Buyback/Rights before AGM keyword; preserve AGM/Dividend as DIVIDEND with secondary `agm_flag`; decide/include DEMERGER/INTEREST/other types (or document exclusion in API/UI); keep dedupe by ex_date+type. | `engines/corporate/corporate_action_intelligence_engine.py:82-83`, `backend/routers/stocks.py` `/corporate-actions` endpoint | 58/150 missing old dividends → 0; all supported official actions match; TCS/APOLLOHOSP/INFY/HINDUNILVR/TITAN fixtures pass |
| FIX-20 | Fix `corporate_confidence` as_of: per-symbol run date or max action ex_date ≤ today; never global max future ex_date; backfill/rebuild. | `corporate_action_intelligence_engine.py:277`, `corporate_confidence_scores.csv` | 131/131 future-dated → 0; all as_of ≤ run date; pipeline temporal test |
| FIX-21 | Make key levels daily: schedule after technicals; validate ordering (S1<CMP<R1, entry near CMP); compute fresh ATR/swing/fib/pivot/VP; UI blocks/watermarks stale levels and hides action labels if not latest session. | `engines/intelligence/key_levels_engine.py`, `stocks.py:1377-1401`, `StocksPage.tsx` `KeyLevelsCard` | 149 stale → 0; 135 wrong-side → 0; UI displays only latest-session levels; stale fixture shows warning/hidden |

### WS-6 Events, News, Consensus, AGM, Insights & Trust UX (P0/P1)

| ID | Task | Primary files | Acceptance / gate |
|---|---|---|---|
| FIX-22 | Refresh/schedule news sentiment & signals; add source health check; hide/badge news card when stale; set SLA; document source coverage. | `engines/intelligence/news_sentiment_engine.py`, `news_signals.csv`, `news_sentiment.csv` | 0 fresh → fresh within SLA or explicit source-unavailable badge; never stale article shown as 7-day signal |
| FIX-23 | Fix consensus engine scheduling + join serialization: no empty token (`CONCALL||DEALS`), minimum signal coverage requirement, stale gating; rebuild. | `engines/intelligence/consensus_engine.py`, `consensus_scores.csv` | 5 malformed → 0; 0 fresh → fresh within SLA; labels rebuild |
| FIX-24 | Rebuild AGM intelligence: select actual AGM/EGM filings (outcome/proceedings/voting/chairman speech), store actual meeting date; empty fallback rather than latest governance announcement; schedule; backfill 2026. | `engines/intelligence/agm_intelligence_engine.py`, `agm_signals.csv` | 38 misclassified → 0; present AGM cards all actual AGM/EGM with official date (e.g., RELIANCE 2026-06-19); 112 missing handled as N/A |
| FIX-25 | Guard insights & thesis: `_generate_insights` / `_build_structured_thesis` cite only fresh validated fields, include data as_of/period, refuse stale inputs; fix management announcement_types representativeness. | `backend/routers/stocks.py` (`_generate_insights`, `_build_structured_thesis`), `management_sentiment_engine.py` | 147/150 stale-input insights → 0; snapshot test ensures every cited metric matches current API/snapshot |
| FIX-26 | UI trust workflow: section-level as_of/stale chips; disable/watermark stale key levels/valuation/shareholding/news/consensus/AGM/insights; show N/A for out-of-scope; no misleading universe counts. | `frontend/src/pages/StocksPage.tsx`, shared components | UX review passes; no stale actionable cards; e2e/Vitest tests |

### WS-7 Coverage, Index Masters & Edge Cases (P1)

| ID | Task | Primary files | Acceptance / gate |
|---|---|---|---|
| FIX-27 | Refresh index constituent masters from NSE regularly (local masters stale by 14 midcap/35 smallcap constituents); add pipeline stage + health check. | `data/NSE/indices/*`, index acquisition engine | Universe matches NSE live lists on daily check; sample universe reproducible |
| FIX-28 | Resolve REIT/InvIT/non-EQ coverage: BIRET 404 (no adjusted history, not in equity_master); either add dedicated trust-unit price/fundamental support or explicit out-of-scope state in API/UI/universe map. Add new-listing/scores gap handling (e.g., CMPDI). | `equity_master_engine.py`, `stock lookup/routers`, `data_loader.py`, universe map | 0 silent 404s for official index constituents; BIRET either full page or explicit N/A documented |

### WS-8 Verification Harness & Release Gates (P0)

| ID | Task | Primary files | Acceptance / gate |
|---|---|---|---|
| FIX-29 | Promote audit harness from temp scripts into repo `scripts/audit_stock_page.py` (deterministic universe config, offline/cache mode, official NSE + Screener fetch, fixture mode, CSV outputs same schema, baseline diff command). | new `scripts/audit_stock_page.py` + config/fixtures | Command reproduces baseline 150-stock report deterministically; runs in CI/nightly |
| FIX-30 | Add unit/regression tests for every repaired engine: TTM gaps, ROE definition, NaN score defaults, SHP public_pct/context/dates, momentum CA names, CA AGM/Dividend, cc as_of, AGM selection, consensus pipes, freshness gate, BIRET handling. | `tests/` (engine-specific + integration) | All tests green; each named historical bug has a failing-before/passing-after test |
| FIX-31 | Run full rebuild + recheck protocol below; produce before/after CSV/MD; repeat after 2 consecutive scheduled daily runs; release sign-off. | `docs/audits/RECHECK_*`, CI artifact | All gates in Section 4 pass; zero unexplained residual failures |

## 4. Execution Sequence (gates, not calendar estimates)

- **Phase 0 — Freeze & harness:** back up current artifacts; promote audit harness (FIX-29); capture baseline; implement failing tests for all known bugs (FIX-30).
- **Phase 1 — Core data correctness:** WS-2 fundamentals/XBRL + WS-3 valuation definitions + WS-4 shareholding/holding trends (FIX-05..FIX-16) → rerun engines locally; unit tests green; no API/UI rollout yet except stale guards.
- **Phase 2 — Market signals & scheduling:** WS-5 momentum/CA/confidence/key levels (FIX-17..FIX-21) + WS-1 scheduler/versioning/freshness (FIX-01..FIX-04) → full rebuild of all artifacts.
- **Phase 3 — Events, UX & coverage:** WS-6 news/consensus/AGM/insights/UI trust (FIX-22..FIX-26) + WS-7 index masters & REIT coverage (FIX-27..FIX-28).
- **Phase 4 — Recheck & sign-off:** FIX-31 full 150-stock recheck + full Nifty500 audit + 2 consecutive scheduled daily runs; only then mark stocks trustworthy. Rollback snapshots retained until sign-off.

## 5. Recheck Protocol (run once fixes are implemented)

### 5.1 Preconditions
1. Backup pre-fix data artifacts and export baseline CSVs; record git commit of the fix.
2. Run full pipeline from a clean state (not manual subset): corp actions → bhavcopy equity/F&O → price adjust → stock history → technical/F&O → financial results → extended financials → valuation → shareholding → holding trends → key levels → momentum → bull run → ML → news → consensus → AGM → corporate confidence → data_status/RAG. Verify no stage failed/timed out.
3. Restart FastAPI backend so `data_loader` caches reload; verify `/api/stocks/{symbol}` for smoke symbols (RELIANCE, TCS, TECHM, MCX, HDFCBANK, DRREDDY, BIRET, LICI).
4. Refresh external comparison pages/snapshots on the same audit date; use official NSE EOD/F&O/CA/announcements + Screener; keep screener basis notes (standalone fallback if consolidated blank/stale).

### 5.2 Recheck runs
1. **150-stock recheck (same symbols as baseline):** run `audit_stock_page.py --universe baseline_150 --as-of <date> --output docs/audits/RECHECK_150_STOCKS_<date>.csv`. Outputs per-stock summary, full checks and aggregate with per-universe counts.
2. **Full universe audit:** run same harness over full Nifty500 / platform equity universe + official index constituents; any stock failing a gate blocks release.
3. **Durability:** repeat the full pipeline on two consecutive trading days; compare artifact `as_of`, run IDs and checks; no manual triggers.
4. **Diff vs baseline:** generate before/after table from `FINAL_VERDICT_150_STOCKS_2026-12-27.csv` vs recheck CSV; every baseline failure line must show 0 unexplained cases.

### 5.3 Recheck pass/fail gates (all blocking)

| Gate | Recheck condition |
|---|---|
| G1 Core market data | Price 100% covered match NSE; technical 100% covered exact; F&O 100% listed pass, non-F&O N/A unchanged |
| G2 Corporate actions | 0 missing supported actions (58/150 → 0); AGM/Dividend reclassified as DIVIDEND; other types explicitly scoped |
| G3 Momentum | 0 CA distortions >1pp (7 → 0); returns match adjusted series; labels calendar-correct or explicitly session-labelled; recomputed scores |
| G4 Fundamentals | 100% covered fresh to latest quarter within SLA; 0 mixed basis; 0 non-contiguous TTM; 0 bad window/date_start/filing; API TTM matches local QR 100%; Screener 4Q difference ≤2% or documented mapping; stock page shows period/as_of |
| G5 Valuation | 0 ROE==net margin (131 → 0); true ROE reconciles; P/E mismatch >10% 0 unexplained; 0 stale extended financials; 0 value anomalies unexplained; 0 NaN growth bug; label changes explained |
| G6 Shareholding | 100% latest quarter within SLA; 0 public_pct mismatch; 0 >0.2pp same-quarter diff except documented rounding; 0 bad quarter dates; Q2FY27 present |
| G7 Key levels | 100% as_of latest trading session; 0 wrong-side S1/entry/stop/R1; stale fixture blocked/watermarked in UI |
| G8 News/consensus/AGM | Fresh within SLA or explicit source-unavailable badge; 0 malformed `||`; all present AGM cards actual AGM/EGM with official meeting date; 0 misclassified governance items |
| G9 Metadata/trust | 0 future-dated corporate_confidence; data_status covers 100% displayed datasets; 0 stale cards silently actionable; 0 stale-input insights (147 → 0) |
| G10 Coverage | 0 silent 404s for official index constituents; BIRET/REIT/new listings resolved or explicit N/A; index constituent masters match NSE live lists |
| G11 Overall/regression | 0/150 unexplained high-severity failures (150 → 0); full backend tests + frontend tsc/Vitest green; 2 consecutive daily pipeline runs pass with no manual intervention |

**Residual exception rule:** only documented, explicitly labelled exceptions allowed (e.g., Screener lacks consolidated figure → standalone basis shown; bank taxonomy line-item mapping difference; external source outage → card shows STALE/N/A). Any unlabelled stale/mismatched value = FAIL; release blocked until fixed or explicitly gated.

### 5.4 Recheck deliverables
- `docs/audits/RECHECK_150_STOCKS_<date>.csv` (+ checks CSV, aggregate CSV)
- `docs/audits/RECHECK_DIFF_vs_BASELINE_<date>.csv` — every baseline metric before/after with pass/fail
- `docs/audits/RECHECK_VERDICT_<date>.md` — signed gate table, residual exceptions, rollback decision
- Full-universe audit CSV + CI log link; task tracker updated with evidence per task.

## 6. Risks & Rollback

- **XBRL/Screener rate limits/availability:** retry/backoff, cached raw snapshots, run audit in cache mode; external failures do not silently fall back to stale values.
- **Bank/insurance taxonomy complexity:** first-class t1/t2 fields; if unsupported, explicit out-of-scope state, never zero-filled cells.
- **Score/definition change impact:** version `valuation_score` and `bull_run_score`, keep prior snapshot for comparison, document threshold changes; staged UI rollout after API gates pass.
- **Performance:** weekly fundamentals jobs heavy; run off-hours with stage timeouts/idempotent resume; reuse cached XBRL; 1B timeout fixed.
- **Rollback:** pre-fix artifact snapshot + git commit; if recheck fails, restore previous snapshot and keep stale warnings enabled until green.

## 7. Sign-off Checklist

- [ ] All P0 tasks in `FIX_PLAN_TASKS_2026-12-27.csv` completed with test evidence
- [ ] Full pipeline run clean (0 failed/timeout stages)
- [ ] Recheck 150-stock gates G1–G11 all PASS (0 unexplained)
- [ ] Full Nifty500/index-universe audit PASS
- [ ] 2 consecutive scheduled daily runs PASS without manual intervention
- [ ] Frontend/API smoke + backend/frontend test suites green
- [ ] Residual exceptions documented + labelled in UI
- [ ] Recheck verdict signed; task tracker updated
