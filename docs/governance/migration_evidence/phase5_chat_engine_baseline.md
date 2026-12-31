# Migration baseline — Phase 5 Engine 5: chat engine Kundli verbatim bypass

Date: 2026-12-31
Engine: `engines/ai/chatbot/chat_engine.py`
Tests: `tests/test_chat_engine_kundli_safety.py`, `tests/test_veda_chat_engine.py`

## Baseline defect (audit)

`_run_turn()` returned the personal Kundli `formatted_report` with `"verbatim": True`, and
`chat()` skipped `sanitize_reply()` entirely for that result. Any prompt-leak pattern in
the report path was not checked/replaced; the bypass contradicted the global compliance
addendum.
