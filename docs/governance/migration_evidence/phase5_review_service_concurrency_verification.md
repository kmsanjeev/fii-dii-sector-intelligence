# Migration verification - Phase 5: knowledge review service concurrency

Date: 2026-12-31
Engine: `engines/ai/knowledge/review_service.py`
Tests: `tests/test_phase5_review_concurrency.py`, `tests/test_veda_knowledge_review_service.py`

## Changes

- Added process-wide per-path `threading.RLock` registry (`_approved_lock_for`).
- `approve()`, `_approve_by_merge()`, and `_upsert_approved_docs()` are serialized per
  approved-docs path via `@_serialized_approved_write`.
- Atomic replace uses a unique temp filename (`.name.<uuid>.tmp`).

## Verification

- `test_concurrent_approvals_do_not_lose_docs`: two services approving simultaneously
  -> both docs present (`approved_docs.jsonl` has 2 lines, 2 `.json` files, no `.tmp`).
- Existing knowledge review suite (11 tests) still passes.
- Guardrail post gate PASS; rollback = revert review_service.py + new test.
