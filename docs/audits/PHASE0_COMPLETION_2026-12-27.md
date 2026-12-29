# Phase 0 Completion — Freeze & Audit Harness (2026-12-27)

Status: **Phase 0 complete** (pre-fix snapshot frozen, audit harness promoted to repo, baseline reproduced and diffed, known-bug regression tests added as strict xfail). No engine logic, API behaviour, data artifacts, or frontend files were changed in Phase 0. Phase 1 not started.

Related evidence:
- `docs/audits/PHASE0_BASELINE_MANIFEST_2026-12-27.md` (+ `.json`)
- `docs/audits/PHASE0_BASELINE_REPRO_EVIDENCE_2026-12-27.json`
- `docs/audits/PHASE0_BASELINE_REPRO_DIFF_2026-12-27.csv`
- `docs/audits/FIX_PLAN_AND_RECHECK_2026-12-27.md`, `docs/audits/FIX_PLAN_TASKS_2026-12-27.csv`

## 1. Baseline freeze / rollback snapshot

- Backed up 42 pre-fix artifacts (28 data/pipeline files + 15 audit deliverables; 32.4 MB) to external `D:\Projects\fii-dii-backups\phase0_2026-12-27` with size/mtime/SHA256 manifest.
- Manifest JSON copied into repo: `docs/audits/PHASE0_BASELINE_MANIFEST_2026-12-27.json` (SHA256 `99b07f5d6c90d8510cdac0b9b43f6b5c70c96801590b84b436d0334f70cc1954`).
- Freeze git state recorded: branch `feat/broker-mcp-connections`, HEAD `8dd418377c9c38e3b29efbff302de8808bb8d274`.
- Snapshot covers fundamentals/valuation/shareholding/intelligence equity-master/index/pipeline artifacts and the baseline CSV/MD audit deliverables. Retention/rollback steps are in the manifest doc.

## 2. FIX-29 — Promoted audit harness (`scripts/audit_stock_page.py`)

Added `scripts/audit_stock_page.py` (single-file CLI, 1,924 lines) promoted from the temp 150-stock audit scripts, plus deterministic universe config `scripts/audit_data/stock_page_audit_universe_150.csv` (identical to `docs/audits/sample_universe_150_2026-12-27.csv`; 150 disjoint symbols: 50 NIFTY50 + 50 MIDCAP50 + 50 SMALLCAP50).

Capabilities:
- **Deterministic universe/input**: `--universe-file` (default 150-symbol CSV), `--audit-date`/`--as-of`, `--trade-date` (auto-detects latest adjusted_equity bhavcopy date when omitted).
- **`run --mode offline`**: zero network I/O; requires complete cached `api_*.json`, `ca_*.json`, `screener_*.html`; verifies cache presence and fails fast listing missing files; does not mutate cache or repo data.
- **`run --mode live`**: fetches missing/stale API payloads and corporate-actions snapshots from local backend (`--api-base`, default `http://127.0.0.1:8001`), fetches Screener consolidated pages with standalone fallback, retry/backoff and 429 handling; writes only into `--cache-dir` (plus outputs to `--output-dir`). `--refresh` forces re-fetch; `--screener-delay` configures pacing. Official NSE comparisons use the pipeline's local EOD artifacts (bhavcopy equity/F&O, adjusted_equity, NSE CA master) read-only.
- **`run` outputs** (same schemas as baseline): raw per-stock rows, long-format 30-check rows (4,500 at 150 symbols), summary (116 cols), per-universe summaries, 35-metric verdict CSV, and optional `--baseline-verdict` diff CSV. Screener source basis (`CONSOLIDATED` / `STANDALONE_FALLBACK`) is derived from cached HTML (`data-consolidated="true"` presence), reproducing baseline 11-fallback basis notes without a hard-coded per-symbol list.
- **`diff --baseline ... --current ... --output ...`**: before/after metric diff with `IMPROVED` / `REGRESSED` / `UNCHANGED` status and per-universe deltas.
- **`fixtures`**: offline self-check of parser/date/numeric/diff contracts (4 contracts + diff).

Commands verified:
```
py -3.11 -B scripts/audit_stock_page.py fixtures
py -3.11 -B scripts/audit_stock_page.py run --mode offline \
  --cache-dir C:\Users\hp\AppData\Local\Temp\opencode\phase0_combined_cache \
  --output-dir C:\Users\hp\AppData\Local\Temp\opencode\phase0_repro_final \
  --tag baseline_repro --as-of 2026-12-26 --trade-date 2026-12-24 \
  --baseline-verdict docs/audits/FINAL_VERDICT_150_STOCKS_2026-12-27.csv
```
For Phase 4 recheck: `run --mode live --cache-dir data/cache/stock_page_audit --output-dir docs/audits --tag RECHECK_150_STOCKS_<date> --baseline-verdict docs/audits/FINAL_VERDICT_150_STOCKS_2026-12-27.csv` (reusing cached pages unless stale/`--refresh`).

## 3. Baseline reproduction evidence

Offline reproduction against the frozen baseline cache (`C:\Users\hp\AppData\Local\Temp\opencode\phase0_combined_cache`, 462 files / 58.3 MB, not committed):

| Check | Result |
|---|---|
| Universe / raw / checks | 150 stocks / 150 rows / 4,500 checks, 30 categories; schema identical to baseline |
| Summary | 150 x 116, same columns, **all values equal** to `all_150_stock_audit_summary_2026-12-27.csv` under pandas CSV semantics |
| Checks | 4,500 x 10, same columns, **all values equal** to `all_150_stock_audit_checks_2026-12-27.csv` under pandas CSV semantics |
| Verdict | 35 metrics, identical `metric_id` order and all `*_problem_pct` values |
| Baseline diff | **35/35 `UNCHANGED`**, 0 improved, 0 regressed (`PHASE0_BASELINE_REPRO_DIFF_2026-12-27.csv`) |
| Determinism | Repeated offline runs byte-identical across raw/summary/checks/verdict/diff CSVs |
| Offline purity | Cache dir hashes unchanged after run; no files created/mutated in cache or repo |
| Known representation delta | Explicit `N/A` for 65 non-F&O checks (legacy baseline CSV round-tripped through pandas, coercing `N/A` to blank/NaN). Harness now writes explicit `N/A`, so summary/checks CSV text differs only in those cells, and verdict `fno_match` N/A counts are corrected: midcap 0 -> 20, smallcap 0 -> 45, all_150 0 -> 65. `pass=85`, `fail=0`, `problem_pct=0.0` unchanged. |

`diff` currently gives every baseline metric 100% problem percentages matching `FINAL_VERDICT_150_STOCKS_2026-12-27.csv` (35/35 UNCHANGED); this diff file is the before-state reference for Phase 4.

## 4. FIX-30 — Known-bug regression tests

Added two test files:
- `tests/test_audit_stock_page_harness.py` (7 tests): fixture mode, window/numeric helpers, Screener usability/period parsing, source-basis HTML detection, offline cache complete/required/no-network/no-writes contract, diff status classification, deterministic 150 universe.
- `tests/test_phase0_known_bugs.py` (18 tests, `pytest.mark.xfail(strict=True)` pending each fix): every test asserts the intended post-fix contract and currently fails on the known bug (verified with `pytest --runxfail --tb=line` — all 18 fail on their target assertion). Removing each marker is part of the corresponding fix task; an unexpected pass fails CI (`XPASS(strict)`).

| Test (FIX) | Contract asserted |
|---|---|
| `test_fix07_ttm_rejects_non_contiguous_quarters` (FIX-07) | Non-contiguous 4-quarter slices are not presented as valid TTM (contiguous fixture still sums to 400) |
| `test_fix07_valuation_scores_latest_period_fresh` (FIX-07/12) | `valuation_scores.csv` max `as_of_date` >= 2026-06-30 |
| `test_fix08_extended_financials_fresh_and_sane` (FIX-08) | Extended financials fresh (>= 2026-06-30); INFY BV/ROCE no unit corruption |
| `test_fix10_roe_comes_from_equity_not_net_margin` (FIX-10) | `roe_pct` = profit/equity (25%), not net margin (20%) |
| `test_fix11_growth_score_nan_defaults_neutral_50` (FIX-11) | NaN YoY growth yields neutral `growth_score=50`, not 100 |
| `test_fix14_shareholding_public_pct_matches_actual_public` (FIX-14) | RELIANCE Mar-2026 `public_pct` ~ 10.70% actual public float (not 50% non-promoter proxy) |
| `test_fix14_shareholding_quarters_fresh_and_valid_dates` (FIX-14) | 150-universe SHP dates valid quarter ends and latest >= 2026-09-30 |
| `test_fix15_holding_trends_quarter_end_dates_valid` (FIX-15) | Holding-trend quarter dates are Mar/Jun/Sep/Dec month-end (no filing dates) |
| `test_fix17_momentum_bonus_split_uses_adjusted_prices` (FIX-17) | TECHM 30D, KOTAKBANK/MCX/LICI 365D match adjusted calendar returns within 1pp |
| `test_fix19_ca_agm_dividend_classified_as_dividend` (FIX-19) | `AGM/Dividend - Rs ...` classifies as `DIVIDEND`; pure AGM stays `AGM_EGM` |
| `test_fix19_corporate_action_signal_keeps_agm_dividend_amount` (FIX-19) | APOLLOHOSP 2023-08-18 action is `DIVIDEND` with Rs 9 amount |
| `test_fix20_corporate_confidence_as_of_not_future` (FIX-20) | No `as_of_date` after today (baseline was 2026-12-30) |
| `test_fix21_key_levels_fresh_to_latest_session` (FIX-21) | All key-level `as_of_date` equal latest session (2026-12-24) |
| `test_fix21_key_levels_support_resistance_around_close` (FIX-21) | `conf_sup_1 < close < conf_res_1` for all stocks with levels |
| `test_fix23_consensus_signals_no_empty_tokens` (FIX-23) | No malformed `||` / leading/trailing pipe in `signals_used` |
| `test_fix24_agm_signals_are_actual_agm_or_egm` (FIX-24) | AGM advance signals contain only actual AGM/EGM filing types |
| `test_fix04_data_status_covers_all_displayed_datasets` (FIX-04) | RELIANCE `data_status.datasets` includes fundamentals/valuation/extended/SHP/trends/key levels/news/consensus/AGM/corporate confidence |
| `test_fix28_biret_has_full_page_or_explicit_out_of_scope_state` (FIX-28) | BIRET detail either returns a page or an explicit REIT/out-of-scope/N-A response, never silent "not found" |

Test run:
```
py -3.11 -B -m pytest tests/test_audit_stock_page_harness.py tests/test_phase0_known_bugs.py -o addopts="" -q -o log_cli=false
# 7 passed, 18 xfailed (strict) in ~11s
```
`ruff check --select F,E9` on the three new Python files: clean. The full existing backend/frontend suite was not re-run in Phase 0 because no engine/API/UI code changed; full-suite green remains a Phase 4 / G11 gate.

## 5. Files added / updated in Phase 0

New files (all unstaged; user commits):
- `scripts/audit_stock_page.py`
- `scripts/audit_data/stock_page_audit_universe_150.csv`
- `tests/test_audit_stock_page_harness.py`
- `tests/test_phase0_known_bugs.py`
- `docs/audits/PHASE0_BASELINE_MANIFEST_2026-12-27.md`
- `docs/audits/PHASE0_BASELINE_MANIFEST_2026-12-27.json`
- `docs/audits/PHASE0_BASELINE_REPRO_EVIDENCE_2026-12-27.json`
- `docs/audits/PHASE0_BASELINE_REPRO_DIFF_2026-12-27.csv`
- `docs/audits/PHASE0_COMPLETION_2026-12-27.md`

Updated:
- `docs/audits/FIX_PLAN_TASKS_2026-12-27.csv` — FIX-29 marked Completed with evidence; FIX-30 marked In Progress (Phase 0 baseline tests added as strict xfail; markers cleared per fix); added `completion_evidence` column.

Untouched: all pre-existing dirty engine/data/docs files; backend/frontend/engine code unchanged. No `git add` / commit performed.

## 6. Next phase (not started)

Phase 1 — Core data correctness (FIX-05..FIX-16): financial-results ingestion/backfill + basis/window normalization (FIX-05/06), contiguous TTM (FIX-07), extended financials rebuild (FIX-08), missing-coverage handling (FIX-09), true ROE/net-margin and NaN score fix (FIX-10/11), P/E freshness (FIX-12), shareholding ingestion/public_pct/dates (FIX-14), holding trends (FIX-15), plus updating/removing the corresponding strict xfail markers as each fix lands.
