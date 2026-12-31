# Migration verification — Phase 5 Engine 1: attachment hydration trust

Date: 2026-12-31
Engine: `engines/ai/attachments/service.py`
Tests: `tests/test_attachment_hydration_guard.py`, `tests/test_veda_attachment_service.py`

## Changes

- `_hydrate_stub()` only hydrates from server-stored metadata via `load(storage_key)`.
- Client `excerpt`/`extracted_text` is never used as extracted content; missing/unknown
  `storage_key` returns an empty body with warning "re-upload required".
- Server-stored attachment content takes precedence over any tampered client excerpt.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 10 passed (3 new + 7 existing attachment service) | `py -3.11 -B -m pytest tests/test_attachment_hydration_guard.py tests/test_veda_attachment_service.py -q` |
| Empty storage_key cannot inject prompt text | PASS | `test_client_excerpt_without_storage_key_is_not_injected` |
| Unknown storage_key cannot inject prompt text | PASS | `test_unknown_storage_key_does_not_trust_client_excerpt` |
| Server-stored content wins over tampered excerpt | PASS | `test_server_stored_attachment_wins_over_tampered_client_excerpt` |
| Existing extraction/upload behavior | PASS | `tests/test_veda_attachment_service.py` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test |

## Note

Clients that previously relied on sending inline `excerpt` without uploading must now
upload via `/api/chat/attachments` (or the UI attachment flow) to get content context.
