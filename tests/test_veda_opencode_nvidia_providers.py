from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from engines.ai.chatbot import chat_engine as ce
from engines.ai.chatbot.chat_engine import ChatEngine
from engines.common import config as cfg
from engines.common import llm_client


def _provider(name: str, model: str = "gpt-4o-mini") -> dict:
    return {
        "name": name,
        "env_var": "OPENAI_API_KEY",
        "base_url": "https://api.openai.com/v1",
        "model": model,
        "extra_headers": {},
    }


def test_chat_provider_chain_starts_with_opencode_go_and_nvidia():
    names = [p["name"] for p in ce._CHAT_PROVIDERS]
    assert names[:2] == ["OpenCodeGo", "Nvidia"]

    opencode = ce._CHAT_PROVIDERS[0]
    assert opencode["env_var"] == "OPENCODE_API_KEY"
    assert opencode["base_url"] == "https://opencode.ai/inference/go/openai/v1"
    assert opencode["model"] == "deepseek-v4.1-flash"
    assert opencode["header_env"] == {"x-opencode-org-id": "OPENCODE_ORG_ID"}
    assert opencode["session_header"] == "x-opencode-session"

    nvidia = ce._CHAT_PROVIDERS[1]
    assert nvidia["env_var"] == "NVIDIA_API_KEY"
    assert nvidia["base_url"] == "https://integrate.api.nvidia.com/v1"
    assert nvidia["model"] == "nvidia/nemotron-3.5-lightning-30b-a3b"


def test_llm_client_provider_chain_starts_with_opencode_go_and_nvidia():
    names = [p["name"] for p in llm_client._PROVIDERS]
    assert names[:2] == ["OpenCodeGo", "Nvidia"]
    assert llm_client._PROVIDERS[0]["base_url"] == "https://opencode.ai/inference/go/openai/v1"
    assert llm_client._PROVIDERS[1]["base_url"] == "https://integrate.api.nvidia.com/v1"
    assert llm_client._PROVIDERS[1]["model"] == "poolside/laguna-xs-2.1"


def test_opencode_go_client_headers_are_built_per_conversation(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("OPENCODE_API_KEY", "test-opencode")
    monkeypatch.setenv("OPENCODE_ORG_ID", "wrk_test_org")

    engine = ChatEngine()
    captured: list[dict] = []

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured.append(kwargs)

    engine._OpenAI = FakeOpenAI
    opencode = ce._CHAT_PROVIDERS[0]

    engine._get_client(opencode)
    engine._get_client(opencode)

    first, second = captured
    assert first["api_key"] == "test-opencode"
    assert first["base_url"] == "https://opencode.ai/inference/go/openai/v1"
    assert first["default_headers"]["x-opencode-org-id"] == "wrk_test_org"
    assert first["default_headers"]["x-opencode-session"].startswith("veda-")
    assert first["default_headers"]["x-opencode-session"] == second["default_headers"]["x-opencode-session"]
    assert "fii-dii-sector-intelligence" in first["default_headers"]["User-Agent"]

    other_engine = ChatEngine()
    assert other_engine._provider_session_id != engine._provider_session_id

    monkeypatch.delenv("OPENCODE_ORG_ID", raising=False)
    headers = engine._provider_headers(opencode)
    assert "x-opencode-org-id" not in headers
    assert headers["x-opencode-session"] == engine._provider_session_id


@pytest.mark.parametrize(
    "bad_response",
    [
        "OK\r\n",
        SimpleNamespace(choices=[]),
        SimpleNamespace(choices=["not-a-choice"]),
        SimpleNamespace(),
    ],
)
def test_run_turn_treats_non_chat_completion_responses_as_provider_errors(monkeypatch, bad_response):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("OPENCODE_API_KEY", "test-opencode")
    engine = ChatEngine()
    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kwargs: bad_response))
    )

    result = engine._run_turn(fake_client, "test-model", "system", "hello", use_tools=False)

    assert result["status"] == "error"
    assert result["error"]


def test_chat_falls_back_when_first_provider_returns_plain_string(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("OPENCODE_API_KEY", "test-opencode")
    engine = ChatEngine()
    engine._cooldowns.clear()
    providers = [_provider("StringProvider", "string-model"), _provider("Backup", "backup-model")]
    monkeypatch.setattr(engine, "_active_providers", lambda: providers)
    monkeypatch.setattr(engine, "_get_rag_context", lambda *args, **kwargs: "")
    monkeypatch.setattr(engine, "_get_external_research_context", lambda *args, **kwargs: "")

    good_response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Recovered via fallback.", tool_calls=None))]
    )

    def fake_get_client(provider):
        result = "OK\r\n" if provider["name"] == "StringProvider" else good_response
        return SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kwargs: result))
        )

    monkeypatch.setattr(engine, "_get_client", fake_get_client)

    reply = engine.chat("hello")

    assert reply == "Recovered via fallback."
    assert engine.last_generation["provider"] == "Backup"


def test_chat_survives_unexpected_exception_inside_run_turn(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("OPENCODE_API_KEY", "test-opencode")
    engine = ChatEngine()
    engine._cooldowns.clear()
    providers = [_provider("Broken", "broken-model"), _provider("Backup", "backup-model")]
    monkeypatch.setattr(engine, "_active_providers", lambda: providers)
    monkeypatch.setattr(engine, "_get_client", lambda provider: object())
    monkeypatch.setattr(engine, "_get_rag_context", lambda *args, **kwargs: "")
    monkeypatch.setattr(engine, "_get_external_research_context", lambda *args, **kwargs: "")

    calls: list[str] = []

    def fake_run_turn(client, model, system_prompt, user_message, use_tools=True, voice_mode=False):
        calls.append(model)
        if model == "broken-model":
            raise AttributeError("'str' object has no attribute 'choices'")
        return {"status": "ok", "reply": "Recovered after crash."}

    monkeypatch.setattr(engine, "_run_turn", fake_run_turn)

    reply = engine.chat("hello")

    assert reply == "Recovered after crash."
    assert calls == ["broken-model", "backup-model"]
    assert engine.last_generation["provider"] == "Backup"


@pytest.mark.parametrize(
    "error_text",
    [
        "Error code: 404 - {'code': 'model_not_found'}",
        "Error code: 402 - You need a subscription to access this API.",
        "Error code: 410 - model retired",
        "Error code: 401 - Incorrect API key provided",
        "Error code: 403 - forbidden",
    ],
)
def test_chat_engine_cools_down_hard_failed_model_or_billing_provider(monkeypatch, error_text):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("OPENCODE_API_KEY", "test-opencode")
    monkeypatch.setattr(cfg, "VEDA_CHAT_PROVIDER_HARD_FAILURE_COOLDOWN_S", 3600)
    engine = ChatEngine()
    engine._cooldowns.clear()
    providers = [_provider("DeadProvider", "dead-model"), _provider("Backup", "backup-model")]
    monkeypatch.setattr(engine, "_active_providers", lambda: providers)
    monkeypatch.setattr(engine, "_get_client", lambda provider: object())
    monkeypatch.setattr(engine, "_get_rag_context", lambda *args, **kwargs: "")
    monkeypatch.setattr(engine, "_get_external_research_context", lambda *args, **kwargs: "")

    def fake_run_turn(client, model, system_prompt, user_message, use_tools=True, voice_mode=False):
        if model == "dead-model":
            return {"status": "error", "error": error_text}
        return {"status": "ok", "reply": "Backup answered."}

    monkeypatch.setattr(engine, "_run_turn", fake_run_turn)

    assert engine.chat("hello") == "Backup answered."
    assert engine._cooldowns["DeadProvider"] > time.time()


def test_non_configuration_errors_do_not_trigger_hard_failure_cooldown():
    assert not ce._is_provider_hard_failure("Error code: 400 - tool_use_failed")
    assert not ce._is_provider_hard_failure("temporary upstream connection reset")


def test_llm_client_rotates_past_plain_string_and_sends_session_header(monkeypatch):
    for provider in llm_client._PROVIDERS:
        monkeypatch.delenv(provider["env_var"], raising=False)
    monkeypatch.setenv("OPENCODE_API_KEY", "test-opencode")
    monkeypatch.setenv("OPENCODE_ORG_ID", "wrk_test_org")
    monkeypatch.setenv("NVIDIA_API_KEY", "test-nvidia")
    monkeypatch.setattr(llm_client, "_PROVIDER_COOLDOWN", {})

    calls: list[tuple[str, dict, dict]] = []

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.chat = SimpleNamespace(completions=self)

        def create(self, **kwargs):
            calls.append((kwargs["model"], self.kwargs.get("default_headers") or {}, self.kwargs))
            if kwargs["model"] == "deepseek-v4.1-flash":
                return "OK\r\n"
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="NVIDIA fallback text"))])

    import openai

    monkeypatch.setattr(openai, "OpenAI", FakeOpenAI)

    text = llm_client.call_llm("system", "user", max_tokens=50)

    assert text == "NVIDIA fallback text"
    assert [call[0] for call in calls] == ["deepseek-v4.1-flash", "poolside/laguna-xs-2.1"]
    opencode_model, opencode_headers, opencode_kwargs = calls[0]
    assert opencode_kwargs["base_url"] == "https://opencode.ai/inference/go/openai/v1"
    assert opencode_headers["x-opencode-org-id"] == "wrk_test_org"
    assert opencode_headers["x-opencode-session"].startswith("veda-")
    assert "fii-dii-sector-intelligence" in opencode_headers["User-Agent"]
    nvidia_model, nvidia_headers, nvidia_kwargs = calls[1]
    assert nvidia_kwargs["base_url"] == "https://integrate.api.nvidia.com/v1"
    assert "x-opencode-session" not in nvidia_headers
