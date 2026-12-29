"""Tests for per-user saved screens store + FastAPI endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.auth.middleware import AuthMiddleware
from backend.routers import rsi_cross as rsi_cross_router
from engines.rsi_cross.saved_screens import SavedScreenExists, SavedScreensStore
from engines.rsi_cross.service import RsiCrossService


def test_saved_screens_store_crud_validation_and_isolation(tmp_path):
    store = SavedScreensStore(tmp_path / "saved_screens.sqlite3")
    assert store.list("user-a") == []

    a1 = store.create("user-a", "  My daily crosses  ", "?source=futures&timeframe=1D", "1D")
    assert a1["name"] == "My daily crosses" and a1["query_string"] == "source=futures&timeframe=1D"
    assert a1["timeframe"] == "1D" and a1["user_id"] == "user-a" and a1["id"] > 0
    a2 = store.create("user-a", "Weekly", "timeframe=1W", "1W")
    b1 = store.create("user-b", "My daily crosses", "q=AAA", "1D")

    listed = store.list("user-a")
    assert [s["name"] for s in listed] == ["Weekly", "My daily crosses"]  # newest first
    assert [s["id"] for s in store.list("user-b")] == [b1["id"]]

    with pytest.raises(SavedScreenExists):
        store.create("user-a", "My daily crosses", "q=BBB", "1D")
    with pytest.raises(ValueError, match="between 2 and 80"):
        store.create("user-a", "x", "q=AAA", "1D")
    with pytest.raises(ValueError, match="single line"):
        store.create("user-a", "Bad", "q=AAA\npage=2", "1D")
    with pytest.raises(ValueError, match="at most 1000"):
        store.create("user-a", "Too long", "q=" + "a" * 1001, "1D")

    # New store instance persists rows; delete is owner-scoped.
    reopened = SavedScreensStore(tmp_path / "saved_screens.sqlite3")
    assert len(reopened.list("user-a")) == 2
    assert reopened.delete("user-b", a1["id"]) is False
    assert reopened.delete("user-a", a1["id"]) is True
    assert [s["id"] for s in reopened.list("user-a")] == [a2["id"]]
    assert reopened.delete("user-a", a1["id"]) is False
    # Duplicate name is allowed after deleting the old one.
    again = reopened.create("user-a", "My daily crosses", "q=CCC", "1D")
    assert again["name"] == "My daily crosses"


def _client(service, store):
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(rsi_cross_router.router)
    app.dependency_overrides[rsi_cross_router.get_service] = lambda: service
    app.dependency_overrides[rsi_cross_router.get_saved_screens_store] = lambda: store
    return TestClient(app)


def test_saved_screens_router_endpoints(built_dataset, service, tmp_path):
    store = SavedScreensStore(tmp_path / "saved_router.sqlite3")
    client = _client(service, store)

    empty = client.get("/api/rsi-cross/screens")
    assert empty.status_code == 200 and empty.json() == {"screens": []}

    created = client.post(
        "/api/rsi-cross/screens",
        json={"name": "Daily cross-ups", "query_string": "source=futures&timeframe=1D&signal=cross_up", "timeframe": "1D"},
    )
    assert created.status_code == 200
    screen = created.json()
    assert screen["name"] == "Daily cross-ups" and screen["id"] > 0
    assert screen["timeframe"] == "1D"

    listing = client.get("/api/rsi-cross/screens").json()["screens"]
    assert len(listing) == 1 and listing[0]["id"] == screen["id"]

    duplicate = client.post(
        "/api/rsi-cross/screens",
        json={"name": "Daily cross-ups", "query_string": "q=AAA", "timeframe": "1D"},
    )
    assert duplicate.status_code == 409
    invalid = client.post("/api/rsi-cross/screens", json={"name": "x", "query_string": "", "timeframe": "1D"})
    assert invalid.status_code == 400
    newline = client.post("/api/rsi-cross/screens", json={"name": "Bad", "query_string": "a\nb", "timeframe": "1D"})
    assert newline.status_code == 400

    # A screen owned by another user cannot be deleted through this user's API.
    other = store.create("someone-else", "Other user screen", "q=BBB", "1D")
    hidden = client.delete(f"/api/rsi-cross/screens/{other['id']}")
    assert hidden.status_code == 404

    deleted = client.delete(f"/api/rsi-cross/screens/{screen['id']}")
    assert deleted.status_code == 200 and deleted.json()["ok"] is True
    assert client.get("/api/rsi-cross/screens").json()["screens"] == []
    assert client.delete(f"/api/rsi-cross/screens/{screen['id']}").status_code == 404
