# Migration baseline — Phase 5 Engine 1: attachment hydration trust

Date: 2026-12-31
Engine: `engines/ai/attachments/service.py`
Tests: `tests/test_attachment_hydration_guard.py`, `tests/test_veda_attachment_service.py`

## Baseline defect (audit)

`_hydrate_stub()` trusted client-supplied `attachment.excerpt` as `extracted_text` whenever
`storage_key` was missing or not found on disk. `build_prompt_context()` embeds that text
into the chat system prompt, allowing a crafted `/api/chat` request to inject arbitrary
"attachment" content without uploading a file.
