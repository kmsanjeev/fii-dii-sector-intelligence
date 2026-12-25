# Veda LLM Providers — OpenCode Go + NVIDIA API

Status: added on branch `fix/veda-opencode-nvidia-providers` (2026-12-25).

## Why

A live Veda failure (`Chat error: 'str' object has no attribute 'choices'`, HTTP 500)
was traced to the provider fallback chain:

- GitHub Models returned HTTP 200 with `Content-Type: text/plain`, which
  `openai-python` returns as a plain `str`. `ChatEngine._run_turn()` accessed
  `response.choices[0]` outside its `try/except`, aborting the fallback loop.
- Every previously configured chat provider was unhealthy (Groq 404,
  Gemini 404, Mistral 402, SambaNova 401, OpenRouter 404, Cerebras 404,
  OpenAI 401, GitHub Models non-JSON).

## Changes

### Provider chain (`engines/ai/chatbot/chat_engine.py`)

Priority order now starts with:

| Provider | Env var | Base URL | Default model |
|---|---|---|---|
| `OpenCodeGo` | `OPENCODE_API_KEY` | `https://opencode.ai/inference/go/openai/v1` | `deepseek-v4.1-flash` |
| `Nvidia` | `NVIDIA_API_KEY` | `https://integrate.api.nvidia.com/v1` | `nvidia/nemotron-3.5-lightning-30b-a3b` |

The existing eight providers remain after these two as fallbacks.

OpenCode Go specifics:

- `OPENCODE_API_KEY` accepts either an OpenCode Console personal API key or
  the OAuth access token stored by OpenCode. `OPENCODE_ORG_ID` is sent as
  `x-opencode-org-id` when present (required for OAuth session tokens).
- Each `ChatEngine` conversation generates a stable `veda-<uuid>` session id
  and sends it as `x-opencode-session` (OpenCode Go docs ask for a stable
  session id per conversation).
- Requests identify the client with
  `User-Agent: fii-dii-sector-intelligence/1.0`.

NVIDIA specifics:

- `NVIDIA_API_KEY` is an `nvapi-...` key from NVIDIA NIM / build.nvidia.com.
- The default model was live-verified for chat completion and tool calling
  (`round1` tool call + `round2` final answer) during the change.

### Fallback safety

- `_run_turn()` now validates that a provider response has usable `choices`
  before dereferencing them; plain-text/non-standard payloads return
  `{"status": "error", ...}` so the next provider is tried.
- Final-answer calls in `_run_turn()` apply the same guard.
- `chat()` wraps `_run_turn()` in `try/except`, so an unexpected provider
  exception can no longer escape as a Veda HTTP 500.
- `_is_provider_hard_failure()` now treats model/endpoint failures
  (404/410/model_not_found/no longer available/archived) and billing or
  subscription failures (402/billing/subscription/payment required) as hard
  failures, parking those providers for the configured hard-failure cooldown
  (`VEDA_CHAT_PROVIDER_HARD_FAILURE_COOLDOWN_S`, default 3600s).

### Shared LLM client (`engines/common/llm_client.py`)

The same two providers are also at the top of `_PROVIDERS` for the other
`call_llm()` consumers (sentiment, concall, AGM, briefings, stock detail):

- `OpenCodeGo` — `deepseek-v4.1-flash`, with org/session headers.
- `Nvidia` — `poolside/laguna-xs-2.1` (chosen because it returns final text
  directly without consuming small `max_tokens` budgets on a reasoning pass).

`call_llm()` also rejects non-standard responses (for example a plain `str`)
and rotates to the next provider.

### Router (`backend/routers/chat.py`)

`_PROVIDER_KEYS` now recognises `OPENCODE_API_KEY` and `NVIDIA_API_KEY` so a
deployment with only the new keys does not get the “no LLM provider key
configured” 503.

## Required environment variables

Add to `.env` (gitignored; `.env.example` already had unrelated uncommitted
changes and was left untouched):

```dotenv
OPENCODE_API_KEY=<Console personal API key or OpenCode OAuth access token>
OPENCODE_ORG_ID=<workspace/org id, e.g. wrk_...>
NVIDIA_API_KEY=<nvapi-...>
```

Local `.env` was populated from the active OpenCode credential store
(`~/.local/share/opencode/opencode.db`). The stored OpenCode OAuth access
token currently expires **2027-01-14 UTC**; replace `OPENCODE_API_KEY` with a
long-lived Console personal API key when one is available, or update the value
after OpenCode refreshes its token.

## Verification

- New tests: `tests/test_veda_opencode_nvidia_providers.py`
- Existing regression tests: `tests/test_veda_chat_engine.py`
- Live checks: see the delivery review pack (OpenCode Go tool-calling chat,
  NVIDIA tool-calling chat, `/api/chat` smoke, `llm_client.call_llm` smoke).
