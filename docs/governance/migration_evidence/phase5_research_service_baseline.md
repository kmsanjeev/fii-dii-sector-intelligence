# Migration baseline — Phase 5 Engine 3: research platform preflight/budget

Date: 2026-12-31
Engine: `engines/ai/research/platform/service.py`
Tests: `tests/test_research_platform_budget_guard.py`, `tests/test_veda_research_promotion_p010.py`, `tests/test_veda_research_runtime_p009.py`

## Baseline defects (audit)

- `_run_budget_exhausted()` compared `budget_clock_at` (captured once at run start, equal to
  `started_at`) with `started_at`; elapsed was always ~0 so `max_runtime_seconds` never triggered.
- Promotion preflight P1 accepted candidates in `BLOCKED` state.
- P9/P10/P12 were hardcoded `True` regardless of candidate/core state.

## Addendum 2026-12-31 - second pass (DB+FS rollback, prompt injection)

- Promotion failure rolled back filesystem artifacts but left DB core-knowledge rows
  mutated.
- `_write_jsonl_docs()` / `_restore_text()` wrote non-atomically.
- Prompt-injection detection flagged and sanitized source content, but the flag was
  never checked during promotion preflight, so a candidate backed by such a source
  could still be promoted.
