# Migration baseline - Phase 5: knowledge review service concurrency

Date: 2026-12-31
Engine: `engines/ai/knowledge/review_service.py`
Tests: `tests/test_phase5_review_concurrency.py`, `tests/test_veda_knowledge_review_service.py`

## Baseline defects (audit)

- `approve()` / `_approve_by_merge()` performed unlocked read-modify-write on the
  shared `approved_docs.jsonl`, so concurrent approvals could lose one another's docs.
- `_upsert_approved_docs()` staged through a fixed `.tmp` filename; parallel writers
  could clobber the same temp file before replace.
