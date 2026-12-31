from __future__ import annotations

from engines.ai.chatbot import intent_router as ir


def test_dated_market_message_does_not_route_to_kundli():
    intent = ir.detect_intent("FII flows from 01-02-2026 to 15-02-2026")
    assert intent.intent_type != "KUNDLI"


def test_birth_context_still_routes_to_kundli():
    assert ir.detect_intent("I was born on 12-05-1990 in Mumbai").intent_type == "KUNDLI"
    assert ir.detect_intent("Generate my Kundli for 12-05-1990 10:30 Mumbai").intent_type == "KUNDLI"


def test_explicit_research_requires_imperative_not_narration():
    assert ir._is_explicit_research_request("Please research Tata Motors acquisitions") is True
    assert ir._is_explicit_research_request("Can you investigate HDFC Bank NPA trends?") is True
    assert ir._is_explicit_research_request("research latest RBI policy") is True
    assert ir._is_explicit_research_request("I researched this last year") is False
    assert ir._is_explicit_research_request("What did the research say?") is False


def test_kundli_prompt_is_softened_and_non_deterministic():
    prompt = ir.get_system_prompt(ir.Intent("KUNDLI", None, 0.9))
    assert "computed values are astronomically precise" not in prompt
    assert "NEVER say you cannot generate" not in prompt
    assert "traditional Vedic interpretation" in prompt
    assert "Do not present medical, legal, financial, or death predictions" in prompt
