# Migration verification — Phase 5 Engine 5: chat engine Kundli safety

Date: 2026-12-31
Engine: `engines/ai/chatbot/chat_engine.py`
Tests: `tests/test_chat_engine_kundli_safety.py`, `tests/test_veda_chat_engine.py`

## Changes

- Removed `"verbatim": True` from the `generate_personal_kundli` direct-return path.
- `chat()` always runs `sanitize_reply()` on successful provider/tool replies; a
  `prompt_leak` classification replaces the reply with `SAFE_FALLBACK_REPLY` and sets
  `last_flag` for audit. Normal Kundli reports pass unchanged unless they trip leak markers.
- Existing provider fallback/history/attachment behaviour unchanged.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 3 new + existing chat engine suite (12 passed combined) | `py -3.11 -B -m pytest tests/test_chat_engine_kundli_safety.py tests/test_veda_chat_engine.py -q` |
| Prompt leak sanitized even with old verbatim flag | PASS | `test_prompt_leak_is_sanitized_even_if_result_requests_verbatim` |
| Normal Kundli report passes | PASS | `test_normal_kundli_report_passes_through_unchanged` |
| No `"verbatim"` bypass key remains | PASS | `test_chat_engine_has_no_verbatim_bypass_remaining` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test |

## Note

`sanitize_reply` only replaces `prompt_leak` replies (leak markers or refusals are
classified, refusals left intact); a legitimate Kundli report containing none of the
markers is returned unchanged.
