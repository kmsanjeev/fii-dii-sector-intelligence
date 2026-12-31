# Migration baseline - Phase 5: research platform store concurrency

Date: 2026-12-31
Engine: `engines/ai/research/platform/store.py`
Tests: `tests/test_research_store_concurrency.py`

## Baseline defects (audit)

- `next_id()` did a read-modify-write (`SELECT value` then `INSERT ... ON CONFLICT`),
  so concurrent writers could mint duplicate IDs.
- `try_acquire_lease()` only serialized SQLite via `BEGIN IMMEDIATE`; on PostgreSQL
  the check-then-upsert had no row/transaction lock, allowing two owners to acquire
  the same expired/free lease.
- No store method existed to delete a core knowledge row, blocking DB rollback of a
  failed promotion.
