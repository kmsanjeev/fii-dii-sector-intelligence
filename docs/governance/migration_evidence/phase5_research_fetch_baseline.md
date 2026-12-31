# Migration baseline — Phase 5 Engine 2: research fetch SSRF/size guards

Date: 2026-12-31
Engine: `engines/ai/research/platform/external_providers.py`
Companion: `engines/ai/research/platform/security.py`
Tests: `tests/test_research_fetch_ssrf_guard.py`, `tests/test_veda_yoga_dosha_research_p017_r1.py`

## Baseline defects (audit)

- `RequestsDirectRetrievalProvider.retrieve()` validated only the initial URL;
  `requests.get(allow_redirects=True)` followed redirects to private/internal hosts
  without revalidation.
- `security._is_private_host()` only blocked literal IPs/localhost; hostnames resolving
  to private IPs (DNS rebinding/SSRF) passed.
- Response size capped after non-streaming `requests.get()` downloaded whole body.
- DDGS `extract()` placed raw snippet directly into evidence `passage`.
