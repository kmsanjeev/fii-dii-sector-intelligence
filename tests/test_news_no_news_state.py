"""No-news state contract for the market news endpoint."""
from __future__ import annotations

import asyncio

from backend.routers import news


def test_empty_feed_returns_explicit_no_news_state(monkeypatch):
    async def _empty():
        return []

    monkeypatch.setattr(news, "_get_news", _empty)
    payload = asyncio.run(news.get_news())
    assert payload["state"] == "NO_NEWS"
    assert payload["count"] == 0
    assert payload["items"] == []
    assert payload["message"]


def test_available_feed_returns_ok_state(monkeypatch):
    async def _items():
        return [{"title": "Nifty rises", "url": "https://example.test/1"}]

    monkeypatch.setattr(news, "_get_news", _items)
    payload = asyncio.run(news.get_news())
    assert payload["state"] == "OK"
    assert payload["count"] == 1
    assert payload["message"] is None
