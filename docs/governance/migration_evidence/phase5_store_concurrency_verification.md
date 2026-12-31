# Migration verification - Phase 5: research platform store concurrency

Date: 2026-12-31
Engine: `engines/ai/research/platform/store.py`
Tests: `tests/test_research_store_concurrency.py` (3 passed)

## Changes

- `next_id()` is a single atomic `INSERT ... ON CONFLICT(kind) DO UPDATE SET
  value = counters.value + 1 RETURNING value`.
- `try_acquire_lease()` serializes PostgreSQL lease acquisition with
  `pg_advisory_xact_lock(hashtext(state_key))`; SQLite keeps `BEGIN IMMEDIATE`.
- Added `delete_core_knowledge(core_id)` for promotion DB rollback.

## Verification

- `test_next_id_is_unique_under_concurrency`: 4 threads x 10 IDs -> 40 unique IDs.
- `test_try_acquire_lease_allows_only_one_owner`: two threads -> exactly one true.
- `test_release_then_reacquire_lease`: release then re-acquire works.
- Guardrail post gate PASS; rollback = revert store.py + test.
