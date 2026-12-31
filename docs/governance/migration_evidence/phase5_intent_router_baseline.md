# Migration baseline — Phase 5 Engine 4: intent router KUNDLI/research routing

Date: 2026-12-31
Engine: `engines/ai/chatbot/intent_router.py`
Tests: `tests/test_intent_router_migration.py`, `tests/test_veda_conversational_access_configuration_001.py`

## Baseline defects (audit)

- `_contains_birth_info()` treated any message with a date AND `"from "`/city as birth
  info, so e.g. "FII flows from 01-02-2026" routed to KUNDLI.
- `_is_explicit_research_request()` returned True on any occurrence of "research" or
  "investigate", including past-tense narration/nouns.
- KUNDLI system prompt asserted "astronomically precise", "NEVER say you cannot generate
  a kundli", and "OUTPUT THAT TEXT VERBATIM", conflicting with safety/compliance guidance.
