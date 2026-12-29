"""Multi-account Dhan support: short codes, separate pending OAuth flows, snapshots, tabs."""

from __future__ import annotations

import json
import time
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engines.broker import mcp_broker, sync_engine
from engines.broker.base import Holding


@pytest.fixture
def isolated_broker_storage(monkeypatch, tmp_dir):
    from engines.portfolio import portfolio_engine

    portfolio_dir = tmp_dir / "portfolio"
    auth_dir = tmp_dir / "auth"
    monkeypatch.setattr(sync_engine, "PORTFOLIO_DIR", portfolio_dir)
    monkeypatch.setattr(sync_engine, "BROKER_AUTH", portfolio_dir / "broker_auth.json")
    monkeypatch.setattr(sync_engine, "BROKER_HOLDINGS", portfolio_dir / "broker_holdings.csv")
    monkeypatch.setattr(sync_engine, "BROKER_POSITIONS", portfolio_dir / "broker_positions.csv")
    monkeypatch.setattr(sync_engine, "TRANSACTIONS_CSV", portfolio_dir / "transactions.csv")
    monkeypatch.setattr(sync_engine, "SYNC_LOG", portfolio_dir / "broker_sync_log.csv")
    monkeypatch.setattr(sync_engine, "BROKER_KEY", auth_dir / "broker_credentials.key")
    monkeypatch.setattr(portfolio_engine, "PORTFOLIO_DIR", portfolio_dir)
    monkeypatch.setattr(portfolio_engine, "TRANSACTIONS_CSV", portfolio_dir / "transactions.csv")
    monkeypatch.setattr(portfolio_engine, "BROKER_HOLDINGS_CSV", portfolio_dir / "broker_holdings.csv")
    monkeypatch.setattr(portfolio_engine, "BROKER_POSITIONS_CSV", portfolio_dir / "broker_positions.csv")
    monkeypatch.setattr(portfolio_engine, "POSITIONS_CSV", portfolio_dir / "positions.csv")
    monkeypatch.setattr(portfolio_engine, "INTEL_CSV", portfolio_dir / "portfolio_intelligence.csv")
    monkeypatch.delenv("VEDA_BROKER_CREDENTIAL_SECRET", raising=False)
    monkeypatch.setenv("VEDA_PUBLIC_BASE_URL", "http://127.0.0.1:8001")
    monkeypatch.setenv("VEDA_FRONTEND_URL", "http://localhost:5173")
    return sync_engine


class _FakeResponse:
    def __init__(self, status_code: int, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def _text_result(text: str, *, error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": error}


def _dhan_holdings_text(symbol: str, qty: int) -> str:
    return (
        f"📊 Holdings (1 securities)\n\n"
        f"{symbol} (ALL)\n"
        f"  Qty: {qty} (avail {qty}, T1 0)\n"
        f"  Avg Cost: ₹100.00 | Invested: ₹{qty * 100:.2f}\n"
    )


def _install_fake_dhan_network(monkeypatch):
    registers = {"n": 0}
    token_for_code: dict[str, str] = {}

    def fake_post(url, **kwargs):
        if url == mcp_broker.DHAN_OAUTH_REGISTER:
            registers["n"] += 1
            return _FakeResponse(201, {
                "client_id": f"dhan-client-{registers['n']}",
                "redirect_uris": ["http://127.0.0.1:8001/api/broker/mcp/dhan/callback"],
            })
        if url == mcp_broker.DHAN_OAUTH_TOKEN:
            data = kwargs.get("data") or {}
            if data.get("grant_type") == "authorization_code":
                code = str(data.get("code") or "")
                tok = token_for_code.get(code, f"access-{code}")
                return _FakeResponse(200, {
                    "access_token": tok,
                    "refresh_token": f"refresh-{code}",
                    "expires_in": 3600,
                    "token_type": "Bearer",
                })
            return _FakeResponse(200, {"access_token": "refreshed", "expires_in": 3600})
        raise AssertionError(f"unexpected POST {url}")

    class FakeDhanMcpClient:
        def __init__(self, url, *, headers=None, **_kwargs):
            self.url = url
            self.headers = headers or {}

        def list_tools(self):
            return [
                {"name": "portfolio_agent_tool", "inputSchema": {"type": "object"}},
                {"name": "tradebook_agent_tool", "inputSchema": {"type": "object"}},
            ]

        def call_tool(self, name, arguments=None):
            token = self.headers.get("Authorization", "")
            if name == "portfolio_agent_tool" and (arguments or {}).get("action") == "holdings":
                if token.endswith("access-SK"):
                    return _text_result(_dhan_holdings_text("RELIANCE", 10))
                if token.endswith("access-PD"):
                    return _text_result(_dhan_holdings_text("INFY", 5))
            if name == "portfolio_agent_tool" and (arguments or {}).get("action") == "positions":
                return _text_result("📈 No open positions.")
            if name == "tradebook_agent_tool":
                return _text_result("📜 No trades executed today.")
            raise AssertionError(f"unexpected Dhan tool call {name} {arguments}")

    monkeypatch.setattr(mcp_broker.requests, "post", fake_post)
    monkeypatch.setattr(mcp_broker, "MCPHttpClient", FakeDhanMcpClient)
    monkeypatch.setattr(mcp_broker, "_local_ltp", lambda sym: {"RELIANCE": 110.0, "INFY": 210.0}.get(sym, 0.0))
    return token_for_code


def test_dhan_two_accounts_short_codes_pending_rename_and_disconnect(monkeypatch, isolated_broker_storage):
    _install_fake_dhan_network(monkeypatch)

    # Start both OAuth flows before either callback: each pending flow must
    # remain addressable by its own state and target the right account key.
    first = mcp_broker.begin_dhan_connect(short_code="SK", label="Self")
    second = mcp_broker.begin_dhan_connect(short_code="PD", label="HUF")
    assert first["account_key"] == "dhan"
    assert second["account_key"] == "dhan-PD"
    qs_first = parse_qs(urlparse(first["auth_url"]).query)
    qs_second = parse_qs(urlparse(second["auth_url"]).query)
    assert qs_first["state"][0] != qs_second["state"][0]

    store = mcp_broker._load_store()
    assert set(store["pending"]) == {"dhan", "dhan-PD"}
    assert store["pending"]["dhan"]["short_code"] == "SK"
    assert store["pending"]["dhan-PD"]["short_code"] == "PD"

    # Retrying an account whose OAuth flow is still pending replaces the
    # pending attempt with a fresh link instead of falsely reporting "taken".
    retried = mcp_broker.begin_dhan_connect(short_code="SK", label="Self")
    assert retried["account_key"] == "dhan"
    qs_first_retry = parse_qs(urlparse(retried["auth_url"]).query)
    assert qs_first_retry["state"][0] != qs_first["state"][0]
    store = mcp_broker._load_store()
    assert set(store["pending"]) == {"dhan", "dhan-PD"}
    assert store["pending"]["dhan"]["state"] == qs_first_retry["state"][0]

    # Invalid initials are rejected before OAuth starts.
    with pytest.raises(mcp_broker.MCPBrokerError) as exc:
        mcp_broker.begin_dhan_connect(short_code="X")
    assert exc.value.code == "MCP_ACCOUNT_CODE_INVALID"

    # Complete PD first, then SK: state matching must select the right pending flow.
    connected_pd = mcp_broker.complete_dhan_callback("code-PD", qs_second["state"][0])
    connected_sk = mcp_broker.complete_dhan_callback("code-SK", qs_first_retry["state"][0])
    assert connected_pd["account_key"] == "dhan-PD" and connected_pd["short_code"] == "PD"
    assert connected_sk["account_key"] == "dhan" and connected_sk["short_code"] == "SK"

    connected = mcp_broker.get_connected_connections()
    assert set(connected) == {"dhan", "dhan-PD"}
    assert connected["dhan"]["provider"] == "dhan" and connected["dhan"]["short_code"] == "SK"
    assert connected["dhan-PD"]["provider"] == "dhan" and connected["dhan-PD"]["short_code"] == "PD"

    summary = mcp_broker.get_status_summary()
    assert summary["providers"]["dhan"]["connected"] is True
    assert summary["providers"]["dhan"]["account_count"] == 2
    assert {a["short_code"] for a in summary["accounts"]} == {"SK", "PD"}
    assert summary["active_provider"] == "dhan"
    assert summary["active_account"] == "dhan"

    # Now that SK is a committed account, trying to add it again is rejected.
    with pytest.raises(mcp_broker.MCPBrokerError) as exc:
        mcp_broker.begin_dhan_connect(short_code="SK")
    assert exc.value.code == "MCP_ACCOUNT_CODE_TAKEN"

    # Renaming changes only the display/persistent short code, not the account key/snapshot.
    updated = mcp_broker.update_account("dhan-PD", short_code="HUF")
    assert updated["short_code"] == "HUF"
    assert mcp_broker.get_connected_connections()["dhan-PD"]["short_code"] == "HUF"
    with pytest.raises(mcp_broker.MCPBrokerError) as exc:
        mcp_broker.update_account("dhan-PD", short_code="SK")
    assert exc.value.code == "MCP_ACCOUNT_CODE_TAKEN"

    # Disconnect one account; the other Dhan account stays connected and active.
    result = mcp_broker.disconnect_provider("dhan-PD")
    assert result["status"] == "DISCONNECTED"
    assert result["provider"] == "dhan"
    remaining = mcp_broker.get_connected_connections()
    assert set(remaining) == {"dhan"}
    assert remaining["dhan"]["short_code"] == "SK"
    assert mcp_broker.get_active_connection()["account_key"] == "dhan"


def test_official_api_supports_multiple_accounts(monkeypatch, isolated_broker_storage):
    from engines.broker import rest_brokers

    def fake_connect(creds, meta=None):
        return rest_brokers._save_connection(
            "angel-one",
            {"api_key": creds.get("api_key", "")},
            [Holding("RELIANCE", "NSE", "INE002A01018", 1, 100.0, 110.0, 110.0, 10.0, 10.0)],
            meta=meta,
        )

    monkeypatch.setitem(rest_brokers._CONNECTORS, "angel-one", fake_connect)
    first = rest_brokers.connect_provider("angel-one", {"api_key": "k1", "short_code": "SK"})
    second = rest_brokers.connect_provider("angel-one", {"api_key": "k2", "short_code": "PD"})
    assert first["account_key"] == "angel-one" and first["short_code"] == "SK"
    assert second["account_key"] == "angel-one-PD" and second["short_code"] == "PD"
    connected = rest_brokers.get_connected_connections()
    assert set(connected) == {"angel-one", "angel-one-PD"}
    assert connected["angel-one-PD"]["provider"] == "angel-one"
    with pytest.raises(rest_brokers.MCPBrokerError) as exc:
        rest_brokers.connect_provider("angel-one", {"api_key": "k3", "short_code": "SK"})
    assert exc.value.code == "API_ACCOUNT_CODE_TAKEN"
    summary = rest_brokers.get_status_summary()
    assert summary["providers"]["angel-one"]["account_count"] == 2
    assert {a["short_code"] for a in summary["accounts"]} == {"SK", "PD"}
    renamed = rest_brokers.update_account("angel-one-PD", short_code="HUF")
    assert renamed["short_code"] == "HUF"
    rest_brokers.disconnect_provider("angel-one-PD")
    assert set(rest_brokers.get_connected_connections()) == {"angel-one"}


def test_hdfc_login_link_supports_multiple_accounts(monkeypatch, isolated_broker_storage):
    sessions = {"n": 0, "logged_in": True}

    class FakeHdfcClient:
        def __init__(self, session_id=None, initialized=False, **_kwargs):
            self.session_id = session_id
            self._initialized = initialized

        def initialize(self):
            if not self.session_id:
                sessions["n"] += 1
                self.session_id = f"sess-hdfc-{sessions['n']}"
            return self

        def list_tools(self):
            return [{"name": "Login"}, {"name": "fetchHoldings"}]

        def call_tool(self, name, arguments=None):
            if name == "Login":
                return _text_result(
                    "login using https://developer.hdfcsky.com/oapi/v1/login?api_key=pubkey&token_id=tok123"
                )
            if name == "fetchHoldings":
                if not sessions["logged_in"]:
                    return _text_result("session expired", error=True)
                symbol = "RELIANCE" if self.session_id == "sess-hdfc-1" else "INFY"
                return _text_result(json.dumps({
                    "status": "success",
                    "data": {"holdings": [{"symbol": symbol, "exchange": "NSE", "quantity": 2, "avgPrice": 100, "ltp": 110}]},
                }))
            raise AssertionError(f"unexpected HDFC tool {name}")

    monkeypatch.setattr(
        mcp_broker, "_hdfc_client",
        lambda session_id=None, initialized=False: FakeHdfcClient(session_id, initialized),
    )

    first = mcp_broker.begin_hdfc_connect(short_code="SK", label="Self")
    second = mcp_broker.begin_hdfc_connect(short_code="HUF")
    assert first["account_key"] == "hdfc-sky" and first["short_code"] == "SK"
    assert second["account_key"] == "hdfc-sky-HUF" and second["short_code"] == "HUF"
    store = mcp_broker._load_store()
    assert set(store["pending"]) == {"hdfc-sky", "hdfc-sky-HUF"}

    # Verify each pending login independently; both sessions are stored separately.
    v_huf = mcp_broker.verify_hdfc_connection(account_id="hdfc-sky-HUF")
    v_sk = mcp_broker.verify_hdfc_connection(account_id="hdfc-sky")
    assert v_huf["connected"] and v_huf["account_key"] == "hdfc-sky-HUF" and v_huf["holdings_count"] == 1
    assert v_sk["connected"] and v_sk["account_key"] == "hdfc-sky" and v_sk["holdings_count"] == 1

    connected = mcp_broker.get_connected_connections()
    assert set(connected) == {"hdfc-sky", "hdfc-sky-HUF"}
    assert connected["hdfc-sky"]["short_code"] == "SK"
    assert connected["hdfc-sky-HUF"]["short_code"] == "HUF"
    assert connected["hdfc-sky"]["session_id"] == "sess-hdfc-1"
    assert connected["hdfc-sky-HUF"]["session_id"] == "sess-hdfc-2"

    renamed = mcp_broker.update_account("hdfc-sky-HUF", short_code="FAM")
    assert renamed["short_code"] == "FAM"
    summary = mcp_broker.get_status_summary()
    assert summary["providers"]["hdfc-sky"]["account_count"] == 2
    assert {a["short_code"] for a in summary["accounts"] if a["provider"] == "hdfc-sky"} == {"SK", "FAM"}

    removed = mcp_broker.disconnect_provider("hdfc-sky-HUF")
    assert removed["provider"] == "hdfc-sky"
    assert set(mcp_broker.get_connected_connections()) == {"hdfc-sky"}


def test_dhan_accounts_sync_separate_snapshots_and_portfolio_tabs(monkeypatch, isolated_broker_storage):
    from backend.routers import broker as broker_router, portfolio as portfolio_router

    store = mcp_broker._load_store()
    for key, code, token in (("dhan", "SK", "access-SK"), ("dhan-PD", "PD", "access-PD")):
        store["connections"][key] = {
            "provider": "dhan",
            "account_key": key,
            "short_code": code,
            "label": "",
            "mode": "mcp",
            "connected": True,
            "connected_at": "2026-12-28T10:00:00",
            "oauth": {
                "client_id": f"client-{code}",
                "access_token": token,
                "refresh_token": f"refresh-{code}",
                "expires_at": time.time() + 3600,
            },
        }
    store["active_account"] = "dhan-PD"
    store["active_provider"] = "dhan"
    mcp_broker._save_store(store)

    # Real adapter path for the second account (exercises _require_connection/_oauth_call).
    monkeypatch.setattr(mcp_broker, "_local_ltp", lambda sym: {"RELIANCE": 110.0, "INFY": 210.0}.get(sym, 0.0))
    _install_fake_dhan_network(monkeypatch)
    adhoc = mcp_broker.get_connected_connections()
    assert adhoc["dhan-PD"]["short_code"] == "PD"
    adapter = mcp_broker.McpBrokerAdapter(adhoc["dhan-PD"])
    pd_holdings = adapter.get_holdings()
    assert [(h.symbol, h.qty) for h in pd_holdings] == [("INFY", 5)]
    sk_holdings = mcp_broker.McpBrokerAdapter(adhoc["dhan"]).get_holdings()
    assert [(h.symbol, h.qty) for h in sk_holdings] == [("RELIANCE", 10)]

    # Sync uses account-keyed snapshots while reporting provider=dhan + short_code.
    result = sync_engine.run(import_trades=True, from_date="2026-12-01", to_date="2026-12-31")
    assert result["status"] == "DONE", result
    assert result["holdings_count"] == 2
    assert result["brokers"] == ["dhan", "dhan-PD"]
    rows = result["providers"]
    assert [(r["provider"], r["account_key"], r["short_code"]) for r in rows] == [
        ("dhan", "dhan", "SK"),
        ("dhan", "dhan-PD", "PD"),
    ]
    sk_file = pd.read_csv(sync_engine.broker_holdings_path("dhan"))
    pd_file = pd.read_csv(sync_engine.broker_holdings_path("dhan-PD"))
    assert set(sk_file["symbol"]) == {"RELIANCE"}
    assert set(pd_file["symbol"]) == {"INFY"}
    combined = pd.read_csv(sync_engine.BROKER_HOLDINGS)
    assert len(combined) == 2

    status = sync_engine.get_status()
    assert {a["account_key"] for a in status["accounts"]} == {"dhan", "dhan-PD"}
    assert {a["short_code"] for a in status["accounts"]} == {"SK", "PD"}
    assert status["active_account"] == "dhan-PD"

    app = FastAPI()
    app.include_router(broker_router.router)
    app.include_router(portfolio_router.router)
    client = TestClient(app)
    body = client.get("/api/portfolio").json()
    tabs = {b["account_key"]: b for b in body["brokers"]}
    assert set(tabs) == {"dhan", "dhan-PD"}
    assert tabs["dhan"]["provider"] == "dhan" and tabs["dhan"]["short_code"] == "SK"
    assert tabs["dhan-PD"]["provider"] == "dhan" and tabs["dhan-PD"]["short_code"] == "PD"
    assert {p["symbol"] for p in tabs["dhan"]["positions"]} == {"RELIANCE"}
    assert {p["symbol"] for p in tabs["dhan-PD"]["positions"]} == {"INFY"}
