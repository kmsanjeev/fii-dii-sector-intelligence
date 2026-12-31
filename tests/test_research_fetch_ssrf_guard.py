from __future__ import annotations

import socket

import pytest

from engines.ai.research.platform import external_providers as ep
from engines.ai.research.platform import security
from engines.ai.research.platform.contracts import EvidenceType
from engines.ai.research.platform.providers import ProviderDocument, ResearchProviderTemporaryError
from engines.common import config as cfg


def _doc(uri: str) -> ProviderDocument:
    return ProviderDocument(
        source_uri=uri, source_title="Test", source_type=EvidenceType.WEB_REFERENCE,
        metadata={},
    )


def test_hostname_resolving_to_private_ip_is_blocked(monkeypatch):
    monkeypatch.setattr(
        security.socket, "getaddrinfo",
        lambda host, port: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 0))],
    )
    safe, reason = security.is_safe_uri("https://internal.example/path")
    assert safe is False and reason == "unsafe_host"


def test_hostname_resolving_to_public_ip_is_allowed(monkeypatch):
    monkeypatch.setattr(
        security.socket, "getaddrinfo",
        lambda host, port: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))],
    )
    safe, reason = security.is_safe_uri("https://public.example/path")
    assert safe is True and reason is None


def test_literal_private_and_unsafe_schemes_blocked():
    assert security.is_safe_uri("http://127.0.0.1/x")[0] is False
    assert security.is_safe_uri("http://169.254.169.254/latest")[0] is False
    assert security.is_safe_uri("file:///etc/passwd")[0] is False


class FakeResponse:
    def __init__(self, status_code=200, location=None, chunks=None, content_type="text/plain"):
        self.status_code = status_code
        self.headers = {}
        if location is not None:
            self.headers["location"] = location
        if content_type is not None:
            self.headers["content-type"] = content_type
        self._chunks = chunks or []
        self.closed = False

    def iter_content(self, chunk_size=8192):
        for chunk in self._chunks:
            yield chunk

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.closed = False

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.responses.pop(0)

    def close(self):
        self.closed = True


def _provider(monkeypatch):
    provider = ep.RequestsDirectRetrievalProvider()
    monkeypatch.setattr(provider, "is_available", lambda: True)
    return provider


def test_redirect_to_private_host_is_blocked(monkeypatch):
    provider = _provider(monkeypatch)
    session = FakeSession([FakeResponse(status_code=302, location="http://127.0.0.1/secret")])
    monkeypatch.setattr(ep.requests, "Session", lambda: session)

    with pytest.raises(ResearchProviderTemporaryError) as exc:
        provider.retrieve(_doc("https://public.example/start"))
    assert "unsafe_host" in str(exc.value)
    assert len(session.calls) == 1
    assert session.closed is True


def test_redirect_limit_is_enforced(monkeypatch):
    provider = _provider(monkeypatch)
    responses = [FakeResponse(status_code=302, location="https://public.example/next") for _ in range(5)]
    session = FakeSession(responses)
    monkeypatch.setattr(ep.requests, "Session", lambda: session)
    monkeypatch.setattr(ep, "is_safe_uri", lambda uri, allowed_schemes=None: (True, None))
    monkeypatch.setattr(cfg, "VEDA_RESEARCH_FETCH_MAX_REDIRECTS", 2)

    with pytest.raises(ResearchProviderTemporaryError) as exc:
        provider.retrieve(_doc("https://public.example/start"))
    assert "redirect_limit_exceeded" in str(exc.value)
    assert len(session.calls) == 3


def test_streaming_size_cap_and_request_flags(monkeypatch):
    provider = _provider(monkeypatch)
    session = FakeSession([FakeResponse(status_code=200, chunks=[b"12345", b"67890", b"X"])])
    monkeypatch.setattr(ep.requests, "Session", lambda: session)
    monkeypatch.setattr(ep, "is_safe_uri", lambda uri, allowed_schemes=None: (True, None))
    monkeypatch.setattr(cfg, "VEDA_RESEARCH_FETCH_MAX_BYTES", 10)

    with pytest.raises(ResearchProviderTemporaryError) as exc:
        provider.retrieve(_doc("https://public.example/file"))
    assert "response_too_large" in str(exc.value)
    url, kwargs = session.calls[0]
    assert kwargs["stream"] is True
    assert kwargs["allow_redirects"] is False
    assert session.closed is True


def test_successful_streamed_fetch_records_metadata(monkeypatch):
    provider = _provider(monkeypatch)
    session = FakeSession([FakeResponse(status_code=200, chunks=[b"hello ", b"world"])])
    monkeypatch.setattr(ep.requests, "Session", lambda: session)
    monkeypatch.setattr(ep, "is_safe_uri", lambda uri, allowed_schemes=None: (True, None))
    monkeypatch.setattr(cfg, "VEDA_RESEARCH_FETCH_MAX_BYTES", 1000)

    doc = _doc("https://public.example/file")
    text = provider.retrieve(doc)
    assert text == "hello world"
    assert doc.metadata["content_length"] == 11
    assert doc.metadata["final_url"] == "https://public.example/file"
    assert doc.metadata["redirect_count"] == 0
    assert doc.metadata["http_status"] == 200
