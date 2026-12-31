# Migration verification — Phase 5 Engine 3: research platform preflight/budget

Date: 2026-12-31
Engine: `engines/ai/research/platform/service.py`
Tests: `tests/test_research_platform_budget_guard.py`, `tests/test_veda_research_promotion_p010.py`, `tests/test_veda_research_runtime_p009.py`

## Changes

- `_execute_run()` records a monotonic wall-clock start and passes elapsed seconds to
  `_run_budget_exhausted()`; the method accepts `elapsed_seconds` and falls back to real
  wall clock (`utc_now() - started_at`) for direct callers.
- Promotion preflight P1 now accepts only `PROMOTION_READY` (not `BLOCKED`).
- P9 checks existing core matches belong to the candidate domain; P10 checks no matched
  core record is already superseded; P12 checks candidate domain plugin + non-empty claim.
- Existing promotion/runtime tests pass.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 18 passed (new budget guard + promotion + runtime suites) | `py -3.11 -B -m pytest tests/test_research_platform_budget_guard.py tests/test_veda_research_promotion_p010.py tests/test_veda_research_runtime_p009.py -q` |
| Runtime budget trips on real elapsed | PASS | `test_runtime_budget_uses_elapsed_clock_not_static_start_time` |
| Count budgets still enforced | PASS | `test_count_budgets_still_enforced` |
| Promotion P1/P9/P10/P12/P13 behaviour | PASS | `tests/test_veda_research_promotion_p010.py` |
| Runtime scheduler/run tests | PASS | `tests/test_veda_research_runtime_p009.py` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert service.py changes |

## Addendum 2026-12-31 - promotion DB+FS atomicity and prompt-injection blocking

Baseline defects (audit):

- A failure after core-knowledge upserts rolled back filesystem artifacts only; DB core
  rows (new CURRENT row + SUPERSEDED previous rows) stayed committed, diverging from files.
- `_write_jsonl_docs()` / `_restore_text()` wrote directly, not via temp+replace.
- External content flagged `prompt_injection_detected` was sanitized and kept as data,
  but the flag was not enforced at promotion preflight (a candidate backed by a flagged
  source could still be promoted).

Changes:

- `promote_candidate()` snapshots affected core-knowledge DB rows before upsert and
  restores/deletes them if any later step raises (uses new `store.delete_core_knowledge`).
- `_write_jsonl_docs()` and `_restore_text()` use unique temp + `os.replace`.
- `_process_document()` keeps the established flag-and-sanitize contract (source content
  is treated as data, injection lines stripped, `prompt_injection_detected` recorded on
  observation/evidence).
- Promotion preflight adds **P13**: any supporting observation/evidence flagged
  `prompt_injection_detected` blocks promotion until the source is removed or re-sourced.

Verification: `test_p010_promotion_failure_restores_core_db_and_files` (simulated
index-sync failure restores DB rows and docs byte-for-byte);
`test_p010_prompt_injection_flagged_source_blocks_promotion` (approve Synthetic Beta,
preflight returns BLOCKED with P13 BLOCKED); existing Veda security/integration/P009/P010
suites: 24 passed; combined targeted suites: 36 passed.
