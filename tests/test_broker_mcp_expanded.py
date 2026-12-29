"""Tests for expanded official broker MCP integrations.

Covers:
- Groww / Upstox / INDmoney OAuth 2.1 + PKCE flows with dynamic read-only tool discovery
- Kotak Neo UCC + QR login-link MCP flow
- Motilal Oswal login-link MCP flow with strict read-only allowlist
- Security: mutating tools are blocked before network; secrets never stored plaintext
"""

from __future__ import annotations

import json
import time
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engines.broker import mcp_broker, rest_brokers, sync_engine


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


def _text_result(text: str, *, error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": error}


class _FakeResponse:
    def __init__(self, status_code: int, payload=None):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload) if payload is not None else ""

    def json(self):
        return self._payload


def test_read_only_tool_guards_block_mutating_tools():
    for provider in ("groww", "upstox", "indmoney"):
        assert mcp_broker.is_allowed_read_tool(provider, "get_holdings")
        assert mcp_broker.is_allowed_read_tool(provider, "holdings")
        assert mcp_broker.is_allowed_read_tool(provider, "networth_holdings")
        assert mcp_broker.is_allowed_read_tool(provider, "positions")
        for blocked in (
            "place_order", "modify_order", "cancel_order", "place_equity_order",
            "create_gtt_order", "create_alert", "holdings_sell", "exit_position",
            "invest_in_fund", "redeem", "watchlist_add",
        ):
            assert not mcp_broker.is_allowed_read_tool(provider, blocked), (provider, blocked)

    for tool in ("get_holdings", "get_positions", "get_limits", "get_quote"):
        assert mcp_broker.is_allowed_read_tool("kotak-neo", tool)
    for blocked in ("get_logout", "place_order", "modify_order", "get_login"):
        assert not mcp_broker.is_allowed_read_tool("kotak-neo", blocked)

    for tool in ("mosl_get_holdings", "mosl_get_positions", "mosl_get_profile", "mosl_get_tradebook"):
        assert mcp_broker.is_allowed_read_tool("motilal-oswal", tool)
    for blocked in (
        "mosl_place_order", "mosl_modify_order", "mosl_cancel_order",
        "mosl_position_conversion", "mosl_logout", "initiate_login",
    ):
        assert not mcp_broker.is_allowed_read_tool("motilal-oswal", blocked)


def test_groww_oauth_connect_callback_dynamic_holdings_and_sync(monkeypatch, isolated_broker_storage):
    network_calls: list[tuple[str, dict]] = []

    def fake_post(url, **kwargs):
        network_calls.append((url, kwargs))
        if url == mcp_broker.GROWW_OAUTH_REGISTER:
            return _FakeResponse(200, {
                "client_id": "groww-client-1",
                "client_secret": "groww-secret-1",
                "redirect_uris": [mcp_broker.GROWW_LOCAL_REDIRECT_URI],
                "grant_types": ["authorization_code"],
                "token_endpoint_auth_method": "client_secret_basic",
            })
        if url == mcp_broker.GROWW_OAUTH_TOKEN:
            return _FakeResponse(200, {
                "access_token": "groww-access-1", "token_type": "Bearer", "expires_in": 86400,
            })
        raise AssertionError(f"unexpected POST {url}")

    monkeypatch.setattr(mcp_broker.requests, "post", fake_post)
    monkeypatch.setattr(mcp_broker, "_ensure_groww_local_callback", lambda: None)

    tool_calls: list[tuple[str, dict]] = []

    class FakeGrowwClient:
        def __init__(self, url, *, headers=None, **_kwargs):
            self.url = url
            self.headers = headers or {}

        def list_tools(self):
            schema = {"type": "object", "properties": {}}
            return [
                {"name": "get_holdings", "inputSchema": schema},
                {"name": "get_positions", "inputSchema": schema},
                {"name": "get_equity_portfolio_holdings", "inputSchema": schema},
                {"name": "place_order", "inputSchema": schema},
                {"name": "modify_order", "inputSchema": schema},
                {"name": "create_gtt_order", "inputSchema": schema},
            ]

        def call_tool(self, name, arguments=None):
            tool_calls.append((name, dict(arguments or {})))
            assert self.url == mcp_broker.GROWW_MCP_URL
            assert self.headers.get("Authorization") == "Bearer groww-access-1"
            if name in ("get_holdings", "get_equity_portfolio_holdings"):
                if name == "get_holdings":
                    # Simulate a blocked/erroring first candidate so the next safe tool is used.
                    return _text_result("holdings endpoint deprecated", error=True)
                return _text_result(json.dumps({"holdings": [
                    {"tradingsymbol": "INFY", "exchange": "NSE", "quantity": 3,
                     "average_price": 1500, "ltp": 1600, "pnl": 300},
                ]}))
            if name == "get_positions":
                return _text_result(json.dumps({"positions": [
                    {"tradingsymbol": "NIFTY24DECFUT", "exchange": "NFO", "netqty": 25,
                     "avgnetprice": 25000, "ltp": 25100, "producttype": "NRML"},
                ]}))
            raise AssertionError(f"mutating or unexpected Groww tool called: {name}")

    monkeypatch.setattr(mcp_broker, "MCPHttpClient", FakeGrowwClient)

    started = mcp_broker.begin_groww_connect()
    assert started["provider"] == "groww" and started["mode"] == "oauth" and started["connected"] is False
    parsed = urlparse(started["auth_url"])
    assert parsed.scheme == "https" and parsed.netloc == "groww.in" and parsed.path == "/oauth/authorize"
    qs = parse_qs(parsed.query)
    assert qs["client_id"] == ["groww-client-1"]
    assert qs["redirect_uri"] == [mcp_broker.GROWW_LOCAL_REDIRECT_URI]
    assert qs["code_challenge_method"] == ["S256"] and qs["state"][0]
    state = qs["state"][0]

    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    assert "groww-secret-1" not in raw and state not in raw

    with pytest.raises(mcp_broker.MCPAuthError) as exc:
        mcp_broker.complete_oauth_callback("groww", "code-1", "bad-state")
    assert exc.value.code == "MCP_STATE_INVALID"

    connected = mcp_broker.complete_oauth_callback("groww", "code-1", state)
    assert connected["connected"] is True and connected["provider"] == "groww"
    token_calls = [c for c in network_calls if c[0] == mcp_broker.GROWW_OAUTH_TOKEN]
    assert len(token_calls) == 1
    assert token_calls[0][1]["auth"] == ("groww-client-1", "groww-secret-1")
    assert token_calls[0][1]["data"]["grant_type"] == "authorization_code"
    assert token_calls[0][1]["data"]["redirect_uri"] == mcp_broker.GROWW_LOCAL_REDIRECT_URI

    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    for secret in ("groww-access-1", "groww-secret-1", "groww-client-1", state):
        assert secret not in raw
    status = mcp_broker.get_status_summary()
    assert status["providers"]["groww"]["connected"] is True
    assert "groww-access-1" not in json.dumps(status)

    # Sync through adapter: first holdings candidate fails safely, second (equity portfolio) is used.
    sync_engine.TRANSACTIONS_CSV.parent.mkdir(parents=True, exist_ok=True)
    sync_engine.TRANSACTIONS_CSV.write_text("date,symbol,action,qty,price,notes\n", encoding="utf-8")
    result = sync_engine.run(import_trades=False)
    assert result["status"] == "DONE", result
    assert result["connection_mode"] == "mcp"
    assert result["holdings_count"] == 1 and result["positions_count"] == 1
    assert ("get_equity_portfolio_holdings", {}) in tool_calls
    assert not any(name in ("place_order", "modify_order", "create_gtt_order") for name, _ in tool_calls)

    # Groww has no refresh grant: expiry marks reauth.
    store = mcp_broker._load_store()
    store["connections"]["groww"]["oauth"]["expires_at"] = time.time() - 5
    mcp_broker._save_store(store)
    with pytest.raises(mcp_broker.MCPAuthError) as exc:
        mcp_broker._oauth_access_token("groww", mcp_broker.get_connected_connections()["groww"])
    assert exc.value.code == "MCP_REAUTH_REQUIRED"
    assert mcp_broker.get_status_summary()["providers"]["groww"]["requires_reauth"] is True


def test_indmoney_oauth_client_secret_post_scope_and_asset_class_filter(monkeypatch, isolated_broker_storage):
    network_calls: list[tuple[str, dict]] = []

    def fake_post(url, **kwargs):
        network_calls.append((url, kwargs))
        if url == mcp_broker.INDMONEY_OAUTH_REGISTER:
            return _FakeResponse(201, {
                "client_id": "ind-client-1", "client_secret": "ind-secret-1",
                "token_endpoint_auth_method": "client_secret_post",
                "redirect_uris": [mcp_broker.oauth_redirect_uri("indmoney")],
            })
        if url == mcp_broker.INDMONEY_OAUTH_TOKEN:
            grant = kwargs["data"].get("grant_type")
            if grant == "authorization_code":
                return _FakeResponse(200, {
                    "access_token": "ind-access-1", "refresh_token": "ind-refresh-1",
                    "token_type": "Bearer", "expires_in": 3600,
                })
            return _FakeResponse(200, {
                "access_token": "ind-access-2", "refresh_token": "ind-refresh-2",
                "token_type": "Bearer", "expires_in": 3600,
            })
        raise AssertionError(f"unexpected POST {url}")

    monkeypatch.setattr(mcp_broker.requests, "post", fake_post)
    tool_calls: list[tuple[str, dict]] = []

    class FakeIndClient:
        def __init__(self, url, *, headers=None, **_kwargs):
            self.url = url
            self.headers = headers or {}

        def list_tools(self):
            return [
                {
                    "name": "networth_holdings",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "asset_class": {"type": "string", "enum": ["MF", "US_STOCK", "IND_STOCK"]},
                            "broker": {"type": "string"},
                        },
                        "required": ["asset_class"],
                    },
                },
                {"name": "networth_snapshot", "inputSchema": {"type": "object", "properties": {}}},
                {"name": "redeem", "inputSchema": {"type": "object", "properties": {}}},
            ]

        def call_tool(self, name, arguments=None):
            tool_calls.append((name, dict(arguments or {})))
            assert self.headers.get("Authorization", "").startswith("Bearer ind-access-")
            if name == "networth_holdings":
                assert arguments == {"asset_class": "IND_STOCK"}
                return _text_result(json.dumps({"data": [
                    {"symbol": "TCS", "exchange": "NSE", "quantity": 2,
                     "avg_price": 3000, "ltp": 3200, "pnl": 400},
                    {"symbol": "INFY", "exchange": "NSE", "quantity": 5,
                     "avg_price": 1400, "ltp": 1500, "pnl": 500},
                ]}))
            raise AssertionError(f"unexpected INDmoney tool {name} {arguments}")

    monkeypatch.setattr(mcp_broker, "MCPHttpClient", FakeIndClient)

    started = mcp_broker.begin_indmoney_connect()
    qs = parse_qs(urlparse(started["auth_url"]).query)
    assert urlparse(started["auth_url"]).netloc == "mcp.indmoney.com"
    assert qs["scope"] == ["portfolio:read"]
    state = qs["state"][0]

    connected = mcp_broker.complete_oauth_callback("indmoney", "code-ind", state)
    assert connected["connected"] is True
    token_calls = [c for c in network_calls if c[0] == mcp_broker.INDMONEY_OAUTH_TOKEN]
    assert token_calls[0][1]["data"]["client_secret"] == "ind-secret-1"
    assert token_calls[0][1]["data"]["client_id"] == "ind-client-1"
    assert "auth" not in token_calls[0][1]

    adapter = mcp_broker.McpBrokerAdapter(mcp_broker.get_connected_connections()["indmoney"])
    holdings = adapter.get_holdings()
    assert {h.symbol for h in holdings} == {"TCS", "INFY"}
    assert tool_calls == [("networth_holdings", {"asset_class": "IND_STOCK"})]

    # Refresh uses client_secret_post with stored client_secret.
    store = mcp_broker._load_store()
    store["connections"]["indmoney"]["oauth"]["expires_at"] = time.time() - 5
    mcp_broker._save_store(store)
    token = mcp_broker._oauth_access_token("indmoney", mcp_broker.get_connected_connections()["indmoney"])
    assert token == "ind-access-2"
    refresh_call = [c for c in network_calls if c[0] == mcp_broker.INDMONEY_OAUTH_TOKEN][-1]
    assert refresh_call[1]["data"]["grant_type"] == "refresh_token"
    assert refresh_call[1]["data"]["client_secret"] == "ind-secret-1"
    assert refresh_call[1]["data"]["refresh_token"] == "ind-refresh-1"


def test_upstox_oauth_refresh_and_read_only_tools(monkeypatch, isolated_broker_storage):
    network_calls: list[tuple[str, dict]] = []

    def fake_post(url, **kwargs):
        network_calls.append((url, kwargs))
        if url == mcp_broker.UPSTOX_OAUTH_REGISTER:
            return _FakeResponse(201, {"client_id": "up-client-1", "redirect_uris": [mcp_broker.oauth_redirect_uri("upstox")]})
        if url == mcp_broker.UPSTOX_OAUTH_TOKEN:
            return _FakeResponse(200, {
                "access_token": "up-access-1", "refresh_token": "up-refresh-1",
                "token_type": "Bearer", "expires_in": 86400,
            })
        raise AssertionError(f"unexpected POST {url}")

    monkeypatch.setattr(mcp_broker.requests, "post", fake_post)
    tool_calls: list[str] = []

    class FakeUpClient:
        def __init__(self, url, *, headers=None, **_kwargs):
            self.url = url
            self.headers = headers or {}

        def list_tools(self):
            return [
                {"name": "holdings", "inputSchema": {"type": "object", "properties": {}}},
                {"name": "positions", "inputSchema": {"type": "object", "properties": {}}},
                {"name": "place_order", "inputSchema": {"type": "object", "properties": {}}},
            ]

        def call_tool(self, name, arguments=None):
            tool_calls.append(name)
            assert self.headers.get("Authorization") == "Bearer up-access-1"
            if name == "holdings":
                return _text_result(json.dumps({"data": [
                    {"tradingsymbol": "RELIANCE", "exchange": "NSE", "quantity": 4,
                     "average_price": 2500, "last_price": 2600},
                ]}))
            if name == "positions":
                return _text_result(json.dumps({"data": []}))
            raise AssertionError(f"unexpected Upstox tool {name}")

    monkeypatch.setattr(mcp_broker, "MCPHttpClient", FakeUpClient)

    started = mcp_broker.begin_upstox_connect()
    parsed = urlparse(started["auth_url"])
    assert parsed.netloc == "mcp.upstox.com" and parsed.path == "/authorize"
    qs = parse_qs(parsed.query)
    assert qs["client_id"] == ["up-client-1"]
    connected = mcp_broker.complete_oauth_callback("upstox", "code-up", qs["state"][0])
    assert connected["connected"] is True

    adapter = mcp_broker.McpBrokerAdapter(mcp_broker.get_connected_connections()["upstox"])
    holdings = adapter.get_holdings()
    assert len(holdings) == 1 and holdings[0].symbol == "RELIANCE"
    assert adapter.get_positions() == []
    assert tool_calls == ["holdings", "positions"]
    assert "up-access-1" not in mcp_broker._auth_path().read_text(encoding="utf-8")


def test_kotak_neo_login_link_flow_and_tool_guard(monkeypatch, isolated_broker_storage):
    state = {"logged_in": False, "calls": []}

    class FakeKotakClient:
        session_id = None

        def initialize(self):
            return self

        def list_tools(self):
            return [{"name": n} for n in (
                "get_login", "validate_login", "get_logout", "get_holdings",
                "get_positions", "get_limits", "get_quote",
            )]

        def call_tool(self, name, arguments=None):
            args = dict(arguments or {})
            state["calls"].append((name, args))
            if name == "get_login":
                assert args == {"ucc": "AB12C"}
                return _text_result(json.dumps({
                    "login_url": "https://neo.kotaksecurities.com/web/login?token=abc123",
                    "sessionid": "ksess-123456",
                }))
            if name == "validate_login":
                assert args == {"sessionid": "ksess-123456"}
                if not state["logged_in"]:
                    return _text_result(json.dumps({"authenticated": False, "status": "pending"}))
                return _text_result(json.dumps({"authenticated": True, "status": "success"}))
            if name == "get_holdings":
                assert args.get("sessionid") == "ksess-123456"
                return _text_result(json.dumps({"data": [
                    {"tradingsymbol": "HDFCBANK", "exchange": "NSE", "quantity": 10,
                     "averageprice": 1600, "ltp": 1700},
                    {"tradingsymbol": "ITC", "exchange": "NSE", "quantity": 20,
                     "averageprice": 400, "ltp": 420},
                ]}))
            if name == "get_positions":
                return _text_result(json.dumps({"data": []}))
            if name == "get_limits":
                return _text_result(json.dumps({"data": {"available_cash": 1000}}))
            raise AssertionError(f"unexpected Kotak tool {name} {args}")

    monkeypatch.setattr(mcp_broker, "_kotak_client", lambda: FakeKotakClient())

    with pytest.raises(mcp_broker.MCPAuthError):
        mcp_broker.begin_kotak_connect("ABC")

    started = mcp_broker.begin_kotak_connect("ab12c")
    assert started["provider"] == "kotak-neo" and started["mode"] == "login_link"
    assert started["auth_url"] == "https://neo.kotaksecurities.com/web/login?token=abc123"
    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    assert "ksess-123456" not in raw and "abc123" not in raw

    waiting = mcp_broker.verify_kotak_connection()
    assert waiting["connected"] is False and waiting.get("pending") is True
    state["logged_in"] = True
    done = mcp_broker.verify_kotak_connection()
    assert done["connected"] is True and done["holdings_count"] == 2
    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    assert "ksess-123456" not in raw
    status = mcp_broker.get_status_summary()
    assert status["providers"]["kotak-neo"]["connected"] is True
    assert "ksess-123456" not in json.dumps(status)

    conn = mcp_broker.get_connected_connections()["kotak-neo"]
    adapter = mcp_broker.McpBrokerAdapter(conn)
    holdings = adapter.get_holdings()
    assert {h.symbol for h in holdings} == {"HDFCBANK", "ITC"}
    assert adapter.get_positions() == []
    assert adapter.ping() is True

    calls_before = len(state["calls"])
    for blocked in ("get_logout", "place_order", "modify_order"):
        with pytest.raises(mcp_broker.MCPBrokerError) as exc:
            mcp_broker._kotak_call(conn, blocked, {})
        assert exc.value.code == "MCP_TOOL_BLOCKED"
    assert len(state["calls"]) == calls_before

    disconnected = mcp_broker.disconnect_provider("kotak-neo")
    assert disconnected["providers"]["kotak-neo"]["connected"] is False


def test_motilal_oswal_login_link_flow_and_blocked_order_tools(monkeypatch, isolated_broker_storage):
    state = {"authenticated": False, "calls": []}

    class FakeMoslClient:
        session_id = None

        def initialize(self):
            return self

        def list_tools(self):
            return [{"name": n} for n in (
                "initiate_login", "check_auth_status", "mosl_get_holdings", "mosl_get_positions",
                "mosl_get_profile", "mosl_get_tradebook", "mosl_place_order", "mosl_modify_order",
                "mosl_cancel_order", "mosl_position_conversion", "mosl_logout",
            )]

        def call_tool(self, name, arguments=None):
            args = dict(arguments or {})
            state["calls"].append((name, args))
            if name == "initiate_login":
                return _text_result(json.dumps({
                    "login_url": "https://invest.motilaloswal.com/openapi/login?session=abc",
                    "session_id": "mosl-sess-987654",
                }))
            if name == "check_auth_status":
                assert args == {"session_id": "mosl-sess-987654"}
                return _text_result(json.dumps({"authenticated": state["authenticated"]}))
            if name == "mosl_get_holdings":
                assert args.get("session_id") == "mosl-sess-987654"
                return _text_result(json.dumps({"data": [
                    {"scripname": "RELIANCE", "dpquantity": 7, "buyavgprice": 2400,
                     "ltp": 2600, "unrealized_profit": 1400},
                    {"scripname": "TCS", "dpquantity": 2, "buyavgprice": 3000,
                     "ltp": 3100, "unrealized_profit": 200},
                ]}))
            if name == "mosl_get_positions":
                return _text_result(json.dumps({"data": []}))
            if name == "mosl_get_profile":
                return _text_result(json.dumps({"data": {"clientcode": "X1234"}}))
            raise AssertionError(f"unexpected MO tool {name} {args}")

    monkeypatch.setattr(mcp_broker, "_mosl_client", lambda: FakeMoslClient())

    started = mcp_broker.begin_mosl_connect()
    assert started["provider"] == "motilal-oswal" and started["mode"] == "login_link"
    assert started["auth_url"] == "https://invest.motilaloswal.com/openapi/login?session=abc"
    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    assert "mosl-sess-987654" not in raw

    waiting = mcp_broker.verify_mosl_connection()
    assert waiting["connected"] is False and waiting.get("pending") is True
    state["authenticated"] = True
    done = mcp_broker.verify_mosl_connection()
    assert done["connected"] is True and done["holdings_count"] == 2
    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    assert "mosl-sess-987654" not in raw

    conn = mcp_broker.get_connected_connections()["motilal-oswal"]
    adapter = mcp_broker.McpBrokerAdapter(conn)
    holdings = adapter.get_holdings()
    assert {h.symbol for h in holdings} == {"RELIANCE", "TCS"}
    rel = [h for h in holdings if h.symbol == "RELIANCE"][0]
    assert rel.qty == 7 and rel.avg_cost == 2400 and rel.ltp == 2600 and rel.pnl == 1400
    assert adapter.ping() is True

    calls_before = len(state["calls"])
    for blocked in (
        "mosl_place_order", "mosl_modify_order", "mosl_cancel_order",
        "mosl_position_conversion", "mosl_logout",
    ):
        with pytest.raises(mcp_broker.MCPBrokerError) as exc:
            mcp_broker._mosl_call(conn, blocked, {})
        assert exc.value.code == "MCP_TOOL_BLOCKED"
    assert len(state["calls"]) == calls_before


def test_expanded_routes_and_status_list_all_providers(monkeypatch, isolated_broker_storage):
    from backend.routers import broker as broker_router

    app = FastAPI()
    app.include_router(broker_router.router)
    client = TestClient(app)

    called = {}

    def fake_begin_kotak(ucc, *, force=False):
        called["kotak"] = (ucc, force)
        return {
            "provider": "kotak-neo", "connected": False, "mode": "login_link",
            "auth_url": "https://neo.kotaksecurities.com/web/login?x=1", "message": "open",
        }

    def fake_complete(provider, code, state):
        called["oauth"] = (provider, code, state)
        return {"provider": provider, "connected": True}

    monkeypatch.setattr(mcp_broker, "begin_kotak_connect", fake_begin_kotak)
    monkeypatch.setattr(mcp_broker, "complete_oauth_callback", fake_complete)

    res = client.post("/api/broker/mcp/kotak-neo/connect", json={"ucc": "ab12c"})
    assert res.status_code == 200 and res.json()["mode"] == "login_link"
    assert called["kotak"] == ("ab12c", False)

    res = client.get("/api/broker/mcp/groww/callback?code=abc&state=xyz", follow_redirects=False)
    assert res.status_code == 302
    assert "/settings?broker=groww&mcp=connected" in res.headers["location"]
    assert called["oauth"] == ("groww", "abc", "xyz")

    status = client.get("/api/broker/mcp/status").json()
    for provider in (
        "dhan", "hdfc-sky", "zerodha-kite", "groww", "upstox", "indmoney",
        "kotak-neo", "motilal-oswal", "angel-one", "icici-securities", "paytm-money",
    ):
        assert provider in status["providers"], provider
        assert status["providers"][provider]["connected"] is False
