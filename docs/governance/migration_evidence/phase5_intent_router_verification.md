# Migration verification — Phase 5 Engine 4: intent router

Date: 2026-12-31
Engine: `engines/ai/chatbot/intent_router.py`
Tests: `tests/test_intent_router_migration.py`, `tests/test_veda_conversational_access_configuration_001.py`

## Changes

- `_contains_birth_info()` now requires date + birth/kundli cue (born/birth/dob/janam/
  kundli/horoscope/rashi/nakshatra/lagna/etc.) + place; generic dates with "from " no
  longer route to KUNDLI.
- `_is_explicit_research_request()` only matches explicit research phrases or imperative
  forms (please/can you/could you/help me/I want you to/let's/do/run + research/investigate,
  or message starting with research/investigate); past-tense/noun uses return False.
- KUNDLI prompt rewritten: present computed tool values without changing dignities, describe
  as traditional Vedic interpretation/heuristic, no medical/legal/financial/death predictions;
  removed "astronomically precise"/"NEVER say you cannot generate" claims.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 4 new tests; existing conversational access suite also passed in combined run | `py -3.11 -B -m pytest tests/test_intent_router_migration.py tests/test_veda_conversational_access_configuration_001.py -q` |
| Dated market message not KUNDLI | PASS | `test_dated_market_message_does_not_route_to_kundli` |
| Birth context still KUNDLI | PASS | `test_birth_context_still_routes_to_kundli` |
| Imperative-only research intent | PASS | `test_explicit_research_requires_imperative_not_narration` |
| Softened KUNDLI prompt | PASS | `test_kundli_prompt_is_softened_and_non_deterministic` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test |

## Follow-up

- `chat_engine.py` still has a separate `verbatim=True` path that skips `sanitize_reply`
  for the personal Kundli tool; migrate that next.
