# Migration verification — Phase 5 Engine 2: research fetch guards

Date: 2026-12-31
Engine: `engines/ai/research/platform/external_providers.py`
Companion: `engines/ai/research/platform/security.py`
Tests: `tests/test_research_fetch_ssrf_guard.py`, `tests/test_veda_yoga_dosha_research_p017_r1.py`

## Changes

- `security._is_private_host()` resolves hostnames via `socket.getaddrinfo` and rejects
  any target resolving to private/loopback/link-local/reserved/multicast/unspecified IP.
- `RequestsDirectRetrievalProvider.retrieve()`:
  - manual redirect loop with `allow_redirects=False`, `stream=True`; re-validates every
    redirect URL with `is_safe_uri`; enforces `VEDA_RESEARCH_FETCH_MAX_REDIRECTS`.
  - reads streamed chunks with hard `VEDA_RESEARCH_FETCH_MAX_BYTES` cap.
  - closes response/session in `finally`; metadata records final URL, redirect count,
    actual body length.
- DDGS `extract()` sanitizes snippet via `sanitize_external_text` before evidence passage.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 10 passed (6 new + 4 existing) | `py -3.11 -B -m pytest tests/test_research_fetch_ssrf_guard.py tests/test_veda_yoga_dosha_research_p017_r1.py -q` |
| DNS hostname -> private IP blocked | PASS | `test_hostname_resolving_to_private_ip_is_blocked` |
| Public resolved host allowed | PASS | `test_hostname_resolving_to_public_ip_is_allowed` |
| Literal private/unsafe schemes blocked | PASS | `test_literal_private_and_unsafe_schemes_blocked` |
| Redirect to private host blocked before 2nd request | PASS | `test_redirect_to_private_host_is_blocked` |
| Redirect limit enforced | PASS | `test_redirect_limit_is_enforced` |
| Streaming size cap + flags | PASS | `test_streaming_size_cap_and_request_flags` |
| Success metadata | PASS | `test_successful_streamed_fetch_records_metadata` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert both files + test |

## Residual

- DNS resolution is checked per hop but not pinned to the resolved IP between check and
  socket connect (full rebinding protection requires a custom requests adapter); redirects
  are re-validated per hop. Prompt-injection flagging in research platform service remains
  a separate Phase 5 migration.
