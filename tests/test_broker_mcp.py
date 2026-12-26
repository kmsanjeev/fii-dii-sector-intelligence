"""Broker MCP connection tests (Dhan OAuth-PKCE + HDFC Sky Login tool, read-only sync)."""

from __future__ import annotations

import json
import time
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engines.broker import mcp_broker, sync_engine
from engines.broker.base import Holding, Trade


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
    # Keep portfolio rebuild side effects inside the temp dir as well.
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
    def __init__(self, status_code: int, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        return self._payload


# ── Normalizers / payload helpers ────────────────────────────────────────────

def test_parse_json_payload_handles_fences_and_prose():
    assert mcp_broker.parse_json_payload("```json\n{\"a\": 1}\n```") == {"a": 1}
    assert mcp_broker.parse_json_payload('Here is data: [{"x": 1}] done') == [{"x": 1}]
    assert mcp_broker.parse_json_payload("not json") is None


def test_normalize_holdings_computes_missing_value_pnl_and_skips_zero_qty():
    payload = {
        "status": "success",
        "data": [
            {"symbol": "reliance", "exchange": "NSE_EQ", "quantity": "10",
             "avgPrice": "2,500.00", "ltp": "2600", "isin": "ine002a01018"},
            {"tradingSymbol": "TCS", "exchangeSegment": "BSE_EQ", "qty": 5,
             "avg_cost": 3000, "lastPrice": 3100, "currentValue": 15500, "pnl": 500, "pnlPct": 3.33},
            {"symbol": "ZEROQTY", "qty": 0, "ltp": 100},
        ],
    }
    holdings = mcp_broker.normalize_holdings(payload)
    assert [h.symbol for h in holdings] == ["RELIANCE", "TCS"]
    rel = holdings[0]
    assert rel.exchange == "NSE" and rel.isin == "INE002A01018"
    assert rel.qty == 10 and rel.avg_cost == 2500.0 and rel.ltp == 2600.0
    assert rel.current_value == 26000.0 and rel.pnl == 1000.0 and rel.pnl_pct == 4.0
    tcs = holdings[1]
    assert tcs.exchange == "BSE" and tcs.current_value == 15500.0 and tcs.pnl == 500.0


def test_normalize_holdings_flattens_exchange_keyed_rows():
    payload = {"data": [{"NSE_EQ": {"symbol": "INFY", "quantity": 3, "avgPrice": 1400, "ltp": 1500}}]}
    holdings = mcp_broker.normalize_holdings(payload)
    assert len(holdings) == 1
    assert holdings[0].symbol == "INFY" and holdings[0].exchange == "NSE"
    assert holdings[0].current_value == 4500.0 and holdings[0].pnl == 300.0


def test_normalize_trades_maps_actions_filters_status_and_dates():
    payload = {
        "data": [
            {"orderId": "O1", "tradingSymbol": "INFY", "exchange": "NSE", "transactionType": "B",
             "filledQty": "2", "averagePrice": "1500", "orderDate": "2026-12-24 10:15:00", "status": "COMPLETE"},
            {"orderId": "O2", "symbol": "TCS", "transactionType": "SELL", "quantity": 1,
             "tradePrice": 3200, "tradeDate": "2026-12-25", "status": "COMPLETE"},
            {"orderId": "O3", "symbol": "WIPRO", "transactionType": "BUY", "quantity": 1,
             "price": 500, "date": "2026-12-24", "status": "REJECTED"},
            {"orderId": "O4", "symbol": "ITC", "transactionType": "BUY", "quantity": 1,
             "price": 400, "date": "2026-01-01", "status": "COMPLETE"},
        ]
    }
    trades = mcp_broker.normalize_trades(payload, "2026-12-01", "2026-12-31")
    assert [(t.symbol, t.action, t.qty, t.price, t.date, t.order_id) for t in trades] == [
        ("INFY", "BUY", 2, 1500.0, "2026-12-24", "O1"),
        ("TCS", "SELL", 1, 3200.0, "2026-12-25", "O2"),
    ]


# ── HDFC Sky MCP flow ────────────────────────────────────────────────────────

class _HdfcFakeState:
    def __init__(self):
        self.session_id = "sess-hdfc-live-1"
        self.logged_in = False
        self.initialized = 0
        self.calls: list[tuple] = []
        self.tools = [{"name": n} for n in (
            "Login", "fetchHoldings", "fetchPositions", "fetchOrders", "fetchMargin",
            "fetchLTP", "createPriceAlert",
        )]
        self.holdings = [
            {"symbol": "RELIANCE", "exchange": "NSE", "quantity": 10, "avgPrice": 2500,
             "ltp": 2600, "isin": "INE002A01018"},
            {"symbol": "TCS", "exchange": "NSE", "quantity": 5, "avgPrice": 3000, "ltp": 3100},
        ]
        self.orders = [
            {"orderId": "H1", "tradingSymbol": "RELIANCE", "exchange": "NSE",
             "transactionType": "BUY", "filledQty": 10, "averagePrice": 2500,
             "orderDate": "2026-12-24", "status": "COMPLETE"},
        ]


def _install_fake_hdfc(monkeypatch) -> _HdfcFakeState:
    state = _HdfcFakeState()

    class FakeHdfcClient:
        def __init__(self, session_id=None, initialized=False, **_kwargs):
            self.session_id = session_id
            self._initialized = initialized

        def initialize(self):
            state.initialized += 1
            if not self.session_id:
                self.session_id = state.session_id
            return self

        def list_tools(self):
            return state.tools

        def call_tool(self, name, arguments=None):
            state.calls.append((self.session_id, name, arguments or {}))
            if name == "Login":
                return _text_result(
                    "you can now login using https://developer.hdfcsky.com/oapi/v1/login?"
                    "api_key=pubkey&token_id=tok123, I will wait until you login."
                )
            if name == "fetchHoldings":
                if not state.logged_in:
                    return _text_result("Your session has expired. Please login again using the login tool", error=True)
                return _text_result(json.dumps({"data": state.holdings}))
            if name == "fetchOrders":
                if not state.logged_in:
                    return _text_result("Your session has expired. Please login again using the login tool", error=True)
                return _text_result(json.dumps({"data": state.orders}))
            if name == "fetchMargin":
                return _text_result(json.dumps({"data": {"available": 1000}}))
            if name == "fetchPositions":
                if not state.logged_in:
                    return _text_result("Your session has expired. Please login again using the login tool", error=True)
                return _text_result(json.dumps({"status": "success", "message": "", "data": []}))
            raise AssertionError(f"unexpected HDFC tool call {name}")

    monkeypatch.setattr(mcp_broker, "_hdfc_client", lambda session_id=None, initialized=False: FakeHdfcClient(session_id, initialized))
    return state


def test_hdfc_connect_verify_sync_and_disconnect(monkeypatch, isolated_broker_storage):
    state = _install_fake_hdfc(monkeypatch)

    started = mcp_broker.begin_hdfc_connect()
    assert started["provider"] == "hdfc-sky" and started["mode"] == "login_link"
    assert started["auth_url"] == "https://developer.hdfcsky.com/oapi/v1/login?api_key=pubkey&token_id=tok123"
    assert state.initialized == 1 and state.calls[0][1] == "Login"

    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    assert "ciphertext" in raw
    assert "sess-hdfc-live-1" not in raw and "token_id=tok123" not in raw

    # Before browser login the verify check stays pending and does not mark connected.
    pending = mcp_broker.verify_hdfc_connection()
    assert pending["connected"] is False and pending["pending"] is True
    assert mcp_broker.get_active_connection() is None

    # After browser login the same MCP session passes fetchHoldings validation.
    state.logged_in = True
    verified = mcp_broker.verify_hdfc_connection()
    assert verified["connected"] is True and verified["provider"] == "hdfc-sky"
    assert verified["holdings_count"] == 2
    conn = mcp_broker.get_active_connection()
    assert conn is not None and conn["provider"] == "hdfc-sky"
    assert conn["session_id"] == "sess-hdfc-live-1"
    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    assert "sess-hdfc-live-1" not in raw

    # Blocked / non-allowlisted tools cannot be called through the adapter helpers.
    for blocked in ("createPriceAlert", "Login", "placeOrder"):
        with pytest.raises(mcp_broker.MCPBrokerError) as exc:
            mcp_broker._hdfc_call(conn, blocked, {})
        assert exc.value.code == "MCP_TOOL_BLOCKED"

    # Status + sync engine use the active MCP connection.
    status = sync_engine.get_status()
    assert status["connected"] is True
    assert status["broker"] == "hdfc-sky"
    assert status["connection_mode"] == "mcp"
    assert status["mcp_connections"]["hdfc-sky"]["connected"] is True
    assert status["mcp_connections"]["hdfc-sky"]["active"] is True

    sync_engine.TRANSACTIONS_CSV.parent.mkdir(parents=True, exist_ok=True)
    sync_engine.TRANSACTIONS_CSV.write_text("date,symbol,action,qty,price,notes\n", encoding="utf-8")
    result = sync_engine.run(import_trades=True, from_date="2026-12-01", to_date="2026-12-31")
    assert result["status"] == "DONE" and result["connection_mode"] == "mcp"
    assert result["broker"] == "hdfc-sky" and result["holdings_count"] == 2
    assert result["trades_imported"] == 1
    saved = pd.read_csv(sync_engine.BROKER_HOLDINGS)
    assert set(saved["symbol"]) == {"RELIANCE", "TCS"}

    # Provider fabric advertises HDFC Sky and resolves HOLDINGS to the connected MCP session.
    fabric = sync_engine.get_provider_fabric()
    hdfc_manifest = next(m for m in fabric.manifests() if m.provider_id == "hdfc-sky")
    assert "HOLDINGS" in {c.value for c in hdfc_manifest.capabilities}
    assert "INTRADAY_HISTORY" in {c.value for c in hdfc_manifest.capabilities}
    assert any(c.connection_id == "mcp-hdfc-sky" and c.connection_state == "CONNECTED" for c in fabric.connections())
    resolution = sync_engine.resolve_provider("HOLDINGS")
    assert resolution["selected_provider"] == "hdfc-sky"

    disconnected = mcp_broker.disconnect_provider("hdfc-sky")
    assert disconnected["status"] == "DISCONNECTED"
    assert mcp_broker.get_active_connection() is None
    assert disconnected["providers"]["hdfc-sky"]["connected"] is False


def test_hdfc_expired_session_marks_reauth(monkeypatch, isolated_broker_storage):
    state = _install_fake_hdfc(monkeypatch)
    mcp_broker.begin_hdfc_connect()
    state.logged_in = True
    mcp_broker.verify_hdfc_connection()
    # Simulate the server expiring the logged-in session.
    state.logged_in = False

    adapter = mcp_broker.McpBrokerAdapter(mcp_broker.get_active_connection())
    with pytest.raises(mcp_broker.MCPAuthError) as exc:
        adapter.get_holdings()
    assert exc.value.code == "MCP_REAUTH_REQUIRED"
    status = mcp_broker.get_status_summary()
    assert status["providers"]["hdfc-sky"]["connected"] is False
    assert status["providers"]["hdfc-sky"]["requires_reauth"] is True
    assert status["active_provider"] is None
    assert mcp_broker.get_active_connection() is None


# ── Dhan MCP OAuth flow ──────────────────────────────────────────────────────

def _dhan_holdings_text() -> str:
    return (
        "📊 Holdings (2 securities)\n\n"
        "HDFCBANK (ALL)\n"
        "  Qty: 4 (avail 4, T1 0)\n"
        "  Avg Cost: ₹1,600.00 | Invested: ₹6,400.00\n\n"
        "INFY (ALL)\n"
        "  Qty: 2 (avail 2, T1 0)\n"
        "  Avg Cost: ₹1,400.00 | Invested: ₹2,800.00\n"
    )


def _dhan_trades_text() -> str:
    return (
        "📜 Trades Executed Today (1 trade)\n\n"
        "INFY\n"
        "  Order ID: D1\n"
        "  Trade: BUY 2 @ ₹1,400.00\n"
        "  Time: 2026-12-24 10:15:00\n"
    )


def test_dhan_oauth_pkce_connect_callback_refresh_and_sync(monkeypatch, isolated_broker_storage):
    network_calls: list[tuple[str, dict]] = []
    token_responses = [
        _FakeResponse(200, {"access_token": "dhan-access-1", "refresh_token": "dhan-refresh-1",
                            "expires_in": 3600, "token_type": "Bearer"}),
        _FakeResponse(200, {"access_token": "dhan-access-2", "refresh_token": "dhan-refresh-2",
                            "expires_in": 3600, "token_type": "Bearer"}),
    ]

    def fake_post(url, **kwargs):
        network_calls.append((url, kwargs))
        if url == mcp_broker.DHAN_OAUTH_REGISTER:
            return _FakeResponse(201, {"client_id": "dhan-client-1", "redirect_uris": ["http://127.0.0.1:8001/api/broker/mcp/dhan/callback"]})
        if url == mcp_broker.DHAN_OAUTH_TOKEN:
            return token_responses.pop(0)
        raise AssertionError(f"unexpected POST {url}")

    monkeypatch.setattr(mcp_broker.requests, "post", fake_post)

    tool_calls: list[tuple[str, dict]] = []

    class FakeDhanMcpClient:
        def __init__(self, url, *, headers=None, **_kwargs):
            self.url = url
            self.headers = headers or {}
            self.session_id = None

        def list_tools(self):
            schema = {"type": "object", "properties": {"action": {"type": "string"}, "payload": {"type": "string"}}, "required": ["action"]}
            return [
                {"name": "portfolio_agent_tool", "inputSchema": schema},
                {"name": "tradebook_agent_tool", "inputSchema": schema},
                {"name": "trading_agent_tool", "inputSchema": schema},
                {"name": "alerts_agent_tool", "inputSchema": schema},
            ]

        def call_tool(self, name, arguments=None):
            tool_calls.append((name, dict(arguments or {})))
            assert self.headers.get("Authorization", "").startswith("Bearer dhan-access-")
            if name == "portfolio_agent_tool":
                action = (arguments or {}).get("action")
                if action == "holdings":
                    return _text_result(_dhan_holdings_text())
                if action == "positions":
                    return _text_result("📈 No open positions.")
                raise AssertionError(f"unexpected Dhan portfolio action {action}")
            if name == "tradebook_agent_tool":
                assert (arguments or {}).get("action") == "list"
                return _text_result(_dhan_trades_text())
            raise AssertionError(f"unexpected Dhan tool call {name} {arguments}")

    monkeypatch.setattr(mcp_broker, "MCPHttpClient", FakeDhanMcpClient)
    monkeypatch.setattr(mcp_broker, "_local_ltp", lambda sym: {"HDFCBANK": 1700.0, "INFY": 1500.0}.get(sym, 0.0))

    started = mcp_broker.begin_dhan_connect()
    assert started["mode"] == "oauth" and started["connected"] is False
    parsed = urlparse(started["auth_url"])
    assert parsed.scheme == "https" and parsed.netloc == "mcp.dhan.co" and parsed.path == "/authorize"
    qs = parse_qs(parsed.query)
    assert qs["response_type"] == ["code"]
    assert qs["client_id"] == ["dhan-client-1"]
    assert qs["redirect_uri"] == ["http://127.0.0.1:8001/api/broker/mcp/dhan/callback"]
    assert qs["code_challenge_method"] == ["S256"] and len(qs["code_challenge"][0]) >= 40
    assert qs["resource"] == [mcp_broker.DHAN_MCP_URL]
    state = qs["state"][0]
    assert network_calls[0][0] == mcp_broker.DHAN_OAUTH_REGISTER

    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    assert "ciphertext" in raw and state not in raw and "dhan-client-1" not in raw

    # Invalid state is rejected before token exchange.
    with pytest.raises(mcp_broker.MCPAuthError) as exc:
        mcp_broker.complete_dhan_callback("auth-code", "wrong-state")
    assert exc.value.code == "MCP_STATE_INVALID"

    connected = mcp_broker.complete_dhan_callback("auth-code", state)
    assert connected["connected"] is True and connected["provider"] == "dhan"
    token_calls = [c for c in network_calls if c[0] == mcp_broker.DHAN_OAUTH_TOKEN]
    assert len(token_calls) == 1
    assert token_calls[0][1]["data"]["grant_type"] == "authorization_code"
    assert token_calls[0][1]["data"]["code"] == "auth-code"
    assert token_calls[0][1]["data"]["code_verifier"]

    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    for secret in ("dhan-access-1", "dhan-refresh-1", "dhan-client-1", state):
        assert secret not in raw
    assert mcp_broker.get_active_connection()["provider"] == "dhan"

    conn = mcp_broker.get_active_connection()
    for blocked in ("trading_agent_tool", "alerts_agent_tool"):
        with pytest.raises(mcp_broker.MCPBrokerError) as exc:
            mcp_broker._dhan_call(conn, blocked, {})
        assert exc.value.code == "MCP_TOOL_BLOCKED"
    # Read-only action guard: unknown/mutating actions are rejected before network.
    for tool, args in (
        ("portfolio_agent_tool", {"action": "place"}),
        ("portfolio_agent_tool", {}),
        ("tradebook_agent_tool", {"action": "delete"}),
        ("orderbook_agent_tool", {"action": "modify"}),
    ):
        with pytest.raises(mcp_broker.MCPBrokerError) as exc:
            mcp_broker._dhan_call(conn, tool, args)
        assert exc.value.code == "MCP_TOOL_BLOCKED", (tool, args)
    assert tool_calls == []

    # Sync via read-only action-based portfolio/tradebook tools (text output).
    sync_engine.TRANSACTIONS_CSV.parent.mkdir(parents=True, exist_ok=True)
    sync_engine.TRANSACTIONS_CSV.write_text("date,symbol,action,qty,price,notes\n", encoding="utf-8")
    result = sync_engine.run(import_trades=True, from_date="2026-12-01", to_date="2026-12-31")
    assert result["status"] == "DONE", result
    assert result["broker"] == "dhan" and result["connection_mode"] == "mcp"
    assert result["holdings_count"] == 2 and result["trades_imported"] == 1
    assert result["positions_count"] == 0
    assert tool_calls == [
        ("portfolio_agent_tool", {"action": "holdings", "payload": "{}"}),
        ("portfolio_agent_tool", {"action": "positions", "payload": "{}"}),
        ("tradebook_agent_tool", {"action": "list", "payload": "{}"}),
    ]
    saved = pd.read_csv(sync_engine.BROKER_HOLDINGS)
    assert set(saved["symbol"]) == {"HDFCBANK", "INFY"}
    hdfcbank = saved[saved["symbol"] == "HDFCBANK"].iloc[0]
    assert int(hdfcbank["qty"]) == 4 and float(hdfcbank["avg_cost"]) == 1600.0
    assert float(hdfcbank["ltp"]) == 1700.0 and float(hdfcbank["current_value"]) == 6800.0
    assert float(hdfcbank["pnl"]) == 400.0
    # Portfolio rebuild picks up broker-synced holdings (transactions.csv is empty).
    from engines.portfolio import portfolio_engine
    intel = portfolio_engine.load_intelligence()
    assert set(intel["symbol"]) == {"HDFCBANK", "INFY"}
    assert float(intel[intel["symbol"] == "INFY"].iloc[0]["current_value"]) == 3000.0

    # Simulate expiry: next call refreshes the token and updates encrypted store.
    store = mcp_broker._load_store()
    store["connections"]["dhan"]["oauth"]["expires_at"] = time.time() - 10
    mcp_broker._save_store(store)
    refreshed = mcp_broker._dhan_access_token(mcp_broker.get_active_connection())
    assert refreshed == "dhan-access-2"
    refresh_calls = [c for c in network_calls if c[0] == mcp_broker.DHAN_OAUTH_TOKEN]
    assert refresh_calls[-1][1]["data"]["grant_type"] == "refresh_token"
    assert refresh_calls[-1][1]["data"]["refresh_token"] == "dhan-refresh-1"
    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    assert "dhan-access-2" not in raw and "dhan-refresh-2" not in raw


def test_dhan_refresh_failure_marks_reauth(monkeypatch, isolated_broker_storage):
    monkeypatch.setattr(mcp_broker.requests, "post", lambda url, **kwargs: _FakeResponse(400, {"error": "invalid_grant"}))
    store = mcp_broker._load_store()
    store["connections"]["dhan"] = {
        "provider": "dhan", "mode": "mcp", "connected": True, "connected_at": "2026-12-25T00:00:00",
        "oauth": {"client_id": "c1", "access_token": "old", "refresh_token": "r1",
                  "expires_at": time.time() - 5, "token_endpoint": mcp_broker.DHAN_OAUTH_TOKEN},
    }
    store["active_provider"] = "dhan"
    mcp_broker._save_store(store)

    with pytest.raises(mcp_broker.MCPAuthError) as exc:
        mcp_broker._dhan_access_token(mcp_broker.get_active_connection())
    assert exc.value.code == "MCP_REAUTH_REQUIRED"
    summary = mcp_broker.get_status_summary()
    assert summary["providers"]["dhan"]["connected"] is False
    assert summary["providers"]["dhan"]["requires_reauth"] is True
    assert summary["active_provider"] is None


# ── Router / callback contract ───────────────────────────────────────────────

def test_broker_mcp_api_routes_and_public_oauth_callback(monkeypatch, isolated_broker_storage):
    from backend.auth import middleware as auth_middleware
    from backend.routers import broker as broker_router

    assert "/api/broker/mcp/dhan/callback" in auth_middleware._PUBLIC

    app = FastAPI()
    app.add_middleware(auth_middleware.AuthMiddleware)
    app.include_router(broker_router.router)
    client = TestClient(app)

    monkeypatch.setattr(mcp_broker, "begin_hdfc_connect", lambda force=False: {"provider": "hdfc-sky", "mode": "login_link", "auth_url": "https://developer.hdfcsky.com/oapi/v1/login?x=1"})
    monkeypatch.setattr(mcp_broker, "verify_hdfc_connection", lambda: {"provider": "hdfc-sky", "connected": True})
    monkeypatch.setattr(mcp_broker, "disconnect_provider", lambda p: {"provider": p, "status": "DISCONNECTED"})
    monkeypatch.setattr(mcp_broker, "begin_dhan_connect", lambda force=False: {"provider": "dhan", "mode": "oauth", "auth_url": "https://mcp.dhan.co/authorize?x=1"})

    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")
    monkeypatch.delenv("VEDA_RUNTIME_ENV", raising=False)

    # Protected API routes still require auth when auth is enabled.
    assert client.get("/api/broker/mcp/status").status_code == 401

    # OAuth callback is public (no Bearer token on browser redirect) and redirects to the frontend.
    monkeypatch.setattr(mcp_broker, "complete_dhan_callback", lambda code, state: {"connected": True})
    callback = client.get("/api/broker/mcp/dhan/callback", params={"code": "c", "state": "s"}, follow_redirects=False)
    assert callback.status_code == 302
    assert callback.headers["location"] == "http://localhost:5173/settings?broker=dhan&mcp=connected"

    monkeypatch.setattr(mcp_broker, "complete_dhan_callback", lambda code, state: (_ for _ in ()).throw(mcp_broker.MCPAuthError("bad", code="MCP_STATE_INVALID", status_code=400)))
    failed = client.get("/api/broker/mcp/dhan/callback", params={"code": "c", "state": "bad"}, follow_redirects=False)
    assert failed.status_code == 302
    assert failed.headers["location"] == "http://localhost:5173/settings?broker=dhan&mcp=error&reason=mcp_state_invalid"

    denied = client.get("/api/broker/mcp/dhan/callback", params={"error": "access_denied", "error_description": "user cancelled"}, follow_redirects=False)
    assert denied.status_code == 302
    assert denied.headers["location"] == "http://localhost:5173/settings?broker=dhan&mcp=error&reason=oauth_denied"


# ── Zerodha Kite MCP OAuth flow ──────────────────────────────────────────────

def _kite_tools() -> list[dict]:
    return [
        {"name": "portfolio"}, {"name": "orders"}, {"name": "gtt"}, {"name": "market"},
        {"name": "mutual_funds"}, {"name": "session"}, {"name": "help"},
        {"name": "alerts"}, {"name": "open_kite_view"}, {"name": "open_kite_app"},
    ]


def _kite_holdings_pages() -> dict[int, dict]:
    return {
        0: {
            "data": [
                {"tradingsymbol": "HDFCBANK", "exchange": "NSE", "isin": "INE040A01034", "quantity": 4,
                 "average_price": 1600, "last_price": 1700, "pnl": 400},
                {"tradingsymbol": "INFY", "exchange": "NSE", "quantity": 2,
                 "average_price": 1400, "last_price": 1500},
            ],
            "pagination": {"from": 0, "total": 3, "returned": 2, "has_more": True},
        },
        2: {
            "data": [
                {"tradingsymbol": "TCS", "exchange": "BSE", "quantity": 1,
                 "average_price": 3000, "last_price": 3100, "pnl": 100},
            ],
            "pagination": {"from": 2, "total": 3, "returned": 1, "has_more": False},
        },
    }


def test_kite_oauth_pkce_connect_callback_sync_and_blocked_modes(monkeypatch, isolated_broker_storage):
    network_calls: list[tuple[str, dict]] = []

    def fake_post(url, **kwargs):
        network_calls.append((url, kwargs))
        if url == mcp_broker.KITE_OAUTH_REGISTER:
            return _FakeResponse(201, {
                "client_id": "kite-client-1",
                "redirect_uris": ["http://127.0.0.1:8001/api/broker/mcp/zerodha-kite/callback"],
            })
        if url == mcp_broker.KITE_OAUTH_TOKEN:
            return _FakeResponse(200, {
                "access_token": "kite-access-1", "token_type": "Bearer", "expires_in": 3600, "scope": "default",
            })
        raise AssertionError(f"unexpected POST {url}")

    monkeypatch.setattr(mcp_broker.requests, "post", fake_post)

    tool_calls: list[tuple[str, dict]] = []
    pages = _kite_holdings_pages()
    orders = [
        {"order_id": "K1", "exchange": "NSE", "tradingsymbol": "INFY", "transaction_type": "BUY",
         "filled_quantity": 2, "average_price": 1400, "order_timestamp": "2026-12-24 10:15:00", "status": "COMPLETE"},
        {"order_id": "K2", "exchange": "NSE", "tradingsymbol": "TCS", "transaction_type": "SELL",
         "filled_quantity": 1, "average_price": 1500, "order_timestamp": "2026-12-25 11:00:00", "status": "COMPLETE"},
        {"order_id": "K3", "exchange": "NSE", "tradingsymbol": "WIPRO", "transaction_type": "BUY",
         "filled_quantity": 0, "average_price": 500, "order_timestamp": "2026-12-24 09:20:00", "status": "REJECTED"},
        {"order_id": "K4", "exchange": "NSE", "tradingsymbol": "ITC", "transaction_type": "BUY",
         "filled_quantity": 0, "average_price": 0, "order_timestamp": "2026-12-25 09:20:00", "status": "OPEN"},
    ]

    class FakeKiteMcpClient:
        def __init__(self, url, *, headers=None, **_kwargs):
            self.url = url
            self.headers = headers or {}

        def list_tools(self):
            return _kite_tools()

        def call_tool(self, name, arguments=None):
            args = dict(arguments or {})
            assert self.url == mcp_broker.KITE_MCP_URL
            assert self.headers.get("Authorization") == "Bearer kite-access-1"
            tool_calls.append((name, args))
            if name == "session":
                return _text_result(json.dumps({"authenticated": True, "status": "connected"}))
            if name == "portfolio" and args.get("mode") == "holdings":
                page = dict(pages[int(args.get("from") or 0)])
                page["pagination"] = {**page["pagination"], "limit": args.get("limit", 100)}
                return _text_result(json.dumps(page))
            if name == "portfolio" and args.get("mode") == "positions":
                return _text_result(json.dumps({
                    "data": [], "pagination": {"from": 0, "limit": 500, "total": 0, "returned": 0, "has_more": False},
                }))
            if name == "orders" and args.get("mode") == "list":
                return _text_result(json.dumps({
                    "data": orders,
                    "pagination": {"from": 0, "limit": 500, "total": len(orders), "returned": len(orders), "has_more": False},
                }))
            if name == "market" and args.get("mode") == "ltp":
                return _text_result(json.dumps({"data": {"NSE:INFY": {"last_price": 1500}}}))
            raise AssertionError(f"unexpected Kite tool call {name} {args}")

    monkeypatch.setattr(mcp_broker, "MCPHttpClient", FakeKiteMcpClient)

    started = mcp_broker.begin_kite_connect()
    assert started["provider"] == "zerodha-kite" and started["mode"] == "oauth" and started["connected"] is False
    parsed = urlparse(started["auth_url"])
    assert parsed.scheme == "https" and parsed.netloc == "mcp.kite.trade" and parsed.path == "/authorize"
    qs = parse_qs(parsed.query)
    assert qs["response_type"] == ["code"]
    assert qs["client_id"] == ["kite-client-1"]
    assert qs["redirect_uri"] == ["http://127.0.0.1:8001/api/broker/mcp/zerodha-kite/callback"]
    assert qs["code_challenge_method"] == ["S256"] and len(qs["code_challenge"][0]) >= 40
    assert qs["resource"] == [mcp_broker.KITE_MCP_URL]
    assert qs["scope"] == ["default"]
    state = qs["state"][0]
    assert network_calls[0][0] == mcp_broker.KITE_OAUTH_REGISTER
    reg_payload = network_calls[0][1]["json"]
    assert reg_payload["redirect_uris"] == ["http://127.0.0.1:8001/api/broker/mcp/zerodha-kite/callback"]
    assert "grant_types" not in reg_payload  # Kite DCR accepts redirect_uris + client_name only

    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    assert "ciphertext" in raw and state not in raw and "kite-client-1" not in raw

    with pytest.raises(mcp_broker.MCPAuthError) as exc:
        mcp_broker.complete_kite_callback("auth-code", "wrong-state")
    assert exc.value.code == "MCP_STATE_INVALID"

    connected = mcp_broker.complete_kite_callback("auth-code", state)
    assert connected["connected"] is True and connected["provider"] == "zerodha-kite"
    token_calls = [c for c in network_calls if c[0] == mcp_broker.KITE_OAUTH_TOKEN]
    assert len(token_calls) == 1
    token_data = token_calls[0][1]["data"]
    assert token_data["grant_type"] == "authorization_code"
    assert token_data["code"] == "auth-code"
    assert token_data["code_verifier"]
    assert token_data["resource"] == mcp_broker.KITE_MCP_URL
    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    for secret in ("kite-access-1", "kite-client-1", state):
        assert secret not in raw
    conn = mcp_broker.get_active_connection()
    assert conn is not None and conn["provider"] == "zerodha-kite"

    # Blocked tools and mutating modes never reach the MCP server.
    calls_before = len(tool_calls)
    blocked_calls = [
        ("alerts", {"mode": "get", "uuids": []}),
        ("alerts", {"mode": "create", "uuids": [], "alert_type": "ato"}),
        ("open_kite_view", {"view": "holdings"}),
        ("orders", {"mode": "place", "exchange": "NSE", "tradingsymbol": "INFY",
                    "transaction_type": "BUY", "quantity": 1, "product": "CNC", "order_type": "MARKET"}),
        ("orders", {"mode": "modify", "order_id": "1", "order_type": "LIMIT"}),
        ("orders", {"mode": "cancel", "order_id": "1"}),
        ("orders", {"mode": "permissions"}),
        ("orders", {}),
        ("gtt", {"mode": "place"}),
        ("gtt", {"mode": "modify"}),
        ("gtt", {"mode": "delete"}),
        ("session", {"mode": "logout"}),
        ("portfolio", {"mode": "bogus"}),
    ]
    for tool, args in blocked_calls:
        with pytest.raises(mcp_broker.MCPBrokerError) as exc:
            mcp_broker._kite_call(conn, tool, args)
        assert exc.value.code == "MCP_TOOL_BLOCKED", (tool, args)
    assert len(tool_calls) == calls_before
    assert mcp_broker.KITE_BLOCKED_MODES["orders"].isdisjoint(mcp_broker.KITE_ALLOWED_TOOL_MODES["orders"])
    assert mcp_broker.KITE_BLOCKED_MODES["gtt"].isdisjoint(mcp_broker.KITE_ALLOWED_TOOL_MODES["gtt"])
    assert mcp_broker.KITE_BLOCKED_MODES["session"].isdisjoint(mcp_broker.KITE_ALLOWED_TOOL_MODES["session"])

    # Allowed mode is normalized and reaches the server.
    _, text = mcp_broker._kite_call(conn, "market", {"mode": "LTP", "instruments": ["NSE:INFY"]})
    assert json.loads(text)["data"]["NSE:INFY"]["last_price"] == 1500
    assert tool_calls[-1] == ("market", {"mode": "ltp", "instruments": ["NSE:INFY"]})

    # Sync pulls paginated holdings and today's completed orders/trades.
    sync_engine.TRANSACTIONS_CSV.parent.mkdir(parents=True, exist_ok=True)
    sync_engine.TRANSACTIONS_CSV.write_text("date,symbol,action,qty,price,notes\n", encoding="utf-8")
    tool_calls.clear()
    result = sync_engine.run(import_trades=True, from_date="2026-12-01", to_date="2026-12-31")
    assert result["status"] == "DONE", result
    assert result["broker"] == "zerodha-kite" and result["connection_mode"] == "mcp"
    assert result["holdings_count"] == 3 and result["trades_imported"] == 2
    assert [c[0] for c in tool_calls] == ["portfolio", "portfolio", "portfolio", "orders"]
    assert [c[1]["mode"] for c in tool_calls] == ["holdings", "holdings", "positions", "list"]
    assert tool_calls[0][1]["from"] == 0 and tool_calls[1][1]["from"] == 2
    assert result["positions_count"] == 0
    saved = pd.read_csv(sync_engine.BROKER_HOLDINGS)
    assert set(saved["symbol"]) == {"HDFCBANK", "INFY", "TCS"}
    tcs = saved[saved["symbol"] == "TCS"].iloc[0]
    assert tcs["exchange"] == "BSE" and int(tcs["qty"]) == 1 and float(tcs["ltp"]) == 3100.0
    txn = pd.read_csv(sync_engine.TRANSACTIONS_CSV)
    assert set(zip(txn["symbol"], txn["action"])) == {("INFY", "BUY"), ("TCS", "SELL")}

    assert mcp_broker.McpBrokerAdapter(conn).ping() is True

    # Fabric advertises Kite MCP auth + a connected session; HOLDINGS resolves to it.
    fabric = sync_engine.get_provider_fabric()
    kite_manifest = next(m for m in fabric.manifests() if m.provider_id == "zerodha-kite")
    assert "MCP_OAUTH_PKCE" in kite_manifest.auth_modes
    assert any(c.connection_id == "mcp-zerodha-kite" and c.connection_state == "CONNECTED" for c in fabric.connections())
    assert sync_engine.resolve_provider("HOLDINGS")["selected_provider"] == "zerodha-kite"

    disconnected = mcp_broker.disconnect_provider("zerodha-kite")
    assert disconnected["status"] == "DISCONNECTED"
    assert mcp_broker.get_active_connection() is None
    assert disconnected["providers"]["zerodha-kite"]["connected"] is False


def test_kite_expiry_marks_reauth_without_refresh(monkeypatch, isolated_broker_storage):
    def fail_post(url, **kwargs):
        raise AssertionError(f"Kite MCP has no OAuth refresh grant; unexpected POST {url}")

    monkeypatch.setattr(mcp_broker.requests, "post", fail_post)
    store = mcp_broker._load_store()
    store["connections"]["zerodha-kite"] = {
        "provider": "zerodha-kite", "mode": "mcp", "connected": True, "connected_at": "2026-12-25T00:00:00",
        "validated_at": "2026-12-25T00:00:00",
        "oauth": {"client_id": "c1", "resource": mcp_broker.KITE_MCP_URL, "access_token": "old-kite-token",
                  "refresh_token": "", "expires_at": time.time() - 5},
    }
    store["active_provider"] = "zerodha-kite"
    mcp_broker._save_store(store)

    with pytest.raises(mcp_broker.MCPAuthError) as exc:
        mcp_broker._oauth_access_token("zerodha-kite", mcp_broker.get_active_connection())
    assert exc.value.code == "MCP_REAUTH_REQUIRED"
    summary = mcp_broker.get_status_summary()
    assert summary["providers"]["zerodha-kite"]["connected"] is False
    assert summary["providers"]["zerodha-kite"]["requires_reauth"] is True
    assert summary["active_provider"] is None


def test_kite_tool_session_error_marks_reauth(monkeypatch, isolated_broker_storage):
    store = mcp_broker._load_store()
    store["connections"]["zerodha-kite"] = {
        "provider": "zerodha-kite", "mode": "mcp", "connected": True,
        "connected_at": "2026-12-25T00:00:00", "validated_at": "2026-12-25T00:00:00",
        "oauth": {"client_id": "c1", "resource": mcp_broker.KITE_MCP_URL, "access_token": "kite-live",
                  "expires_at": time.time() + 3600},
    }
    store["active_provider"] = "zerodha-kite"
    mcp_broker._save_store(store)

    class ExpiredKiteClient:
        def __init__(self, url, *, headers=None, **_kwargs):
            self.url = url
            self.headers = headers or {}

        def call_tool(self, name, arguments=None):
            if name == "session":
                return _text_result(json.dumps({"authenticated": False, "status": "logged_out"}))
            return _text_result("session has expired", error=True)

    monkeypatch.setattr(mcp_broker, "MCPHttpClient", ExpiredKiteClient)
    conn = mcp_broker.get_active_connection()
    with pytest.raises(mcp_broker.MCPAuthError) as exc:
        mcp_broker._kite_call(conn, "portfolio", {"mode": "holdings", "type": "full"})
    assert exc.value.code == "MCP_REAUTH_REQUIRED"
    summary = mcp_broker.get_status_summary()
    assert summary["providers"]["zerodha-kite"]["requires_reauth"] is True
    assert summary["active_provider"] is None


def test_kite_mcp_connect_and_public_callback_routes(monkeypatch, isolated_broker_storage):
    from backend.auth import middleware as auth_middleware
    from backend.routers import broker as broker_router

    assert "/api/broker/mcp/zerodha-kite/callback" in auth_middleware._PUBLIC

    monkeypatch.setattr(
        mcp_broker, "begin_kite_connect",
        lambda force=False: {"provider": "zerodha-kite", "mode": "oauth", "auth_url": "https://mcp.kite.trade/authorize?x=1"},
    )
    app = FastAPI()
    app.add_middleware(auth_middleware.AuthMiddleware)
    app.include_router(broker_router.router)
    client = TestClient(app)

    monkeypatch.setenv("VEDA_AUTH_ENABLED", "false")
    res = client.post("/api/broker/mcp/zerodha-kite/connect")
    assert res.status_code == 200 and res.json()["provider"] == "zerodha-kite"
    assert res.json()["auth_url"].startswith("https://mcp.kite.trade/authorize")

    monkeypatch.setenv("VEDA_AUTH_ENABLED", "true")
    monkeypatch.delenv("VEDA_RUNTIME_ENV", raising=False)
    assert client.get("/api/broker/mcp/status").status_code == 401

    monkeypatch.setattr(mcp_broker, "complete_kite_callback", lambda code, state: {"connected": True})
    ok = client.get("/api/broker/mcp/zerodha-kite/callback", params={"code": "c", "state": "s"}, follow_redirects=False)
    assert ok.status_code == 302
    assert ok.headers["location"] == "http://localhost:5173/settings?broker=zerodha-kite&mcp=connected"

    monkeypatch.setattr(
        mcp_broker, "complete_kite_callback",
        lambda code, state: (_ for _ in ()).throw(mcp_broker.MCPAuthError("bad", code="MCP_STATE_INVALID", status_code=400)),
    )
    failed = client.get("/api/broker/mcp/zerodha-kite/callback", params={"code": "c", "state": "bad"}, follow_redirects=False)
    assert failed.status_code == 302
    assert failed.headers["location"] == "http://localhost:5173/settings?broker=zerodha-kite&mcp=error&reason=mcp_state_invalid"

    denied = client.get("/api/broker/mcp/zerodha-kite/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert denied.status_code == 302
    assert denied.headers["location"] == "http://localhost:5173/settings?broker=zerodha-kite&mcp=error&reason=oauth_denied"


# ── Dhan text parsing / SSE decoding / tool error handling ───────────────────

def test_multi_broker_sync_pulls_all_connected_brokers(monkeypatch, isolated_broker_storage):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from engines.portfolio import portfolio_engine
    from backend.routers import broker as broker_router, portfolio as portfolio_router

    store = mcp_broker._load_store()
    store["connections"]["dhan"] = {
        "provider": "dhan", "mode": "mcp", "connected": True, "connected_at": "2026-12-25T10:00:00",
        "oauth": {"client_id": "c1", "access_token": "a", "refresh_token": "r", "expires_at": time.time() + 3600},
    }
    store["connections"]["hdfc-sky"] = {
        "provider": "hdfc-sky", "mode": "mcp", "connected": True, "connected_at": "2026-12-25T10:05:00",
        "session_id": "s1",
    }
    store["active_provider"] = "hdfc-sky"
    mcp_broker._save_store(store)

    class FakeAdapter:
        def __init__(self, connection):
            self.provider = str(connection.get("provider"))

        def get_holdings(self):
            if self.provider == "dhan":
                return [
                    mcp_broker.Holding("RELIANCE", "NSE", "INE002A01018", 10, 2500.0, 2600.0, 26000.0, 1000.0, 4.0),
                    mcp_broker.Holding("INFY", "NSE", "INE009A01021", 5, 1400.0, 1500.0, 7500.0, 500.0, 7.14),
                ]
            return [
                mcp_broker.Holding("RELIANCE", "NSE", "INE002A01018", 4, 2000.0, 2600.0, 10400.0, 2400.0, 30.0),
                mcp_broker.Holding("HDFCBANK", "NSE", "INE040A01034", 2, 1600.0, 1700.0, 3400.0, 200.0, 6.25),
            ]

        def get_positions(self):
            if self.provider == "dhan":
                return []
            return [mcp_broker.Position("NIFTY26DECFUT", "NFO", 50, 24000.0, 24100.0, 250000.0, "NRML", "Derivatives")]

        def get_trade_history(self, from_date, to_date):
            if self.provider == "hdfc-sky":
                return []
            return [mcp_broker.Trade("2026-12-24", "INFY", "NSE", "BUY", 5, 1400.0, "D9")]

    monkeypatch.setattr(mcp_broker, "McpBrokerAdapter", FakeAdapter)

    result = sync_engine.run(import_trades=True, from_date="2026-12-01", to_date="2026-12-31")
    assert result["status"] == "DONE" and result["connection_mode"] == "mcp"
    assert result["broker"] == "multi" and result["brokers"] == ["dhan", "hdfc-sky"]
    assert [row["provider"] for row in result["providers"]] == ["dhan", "hdfc-sky"]
    assert result["holdings_count"] == 4 and result["positions_count"] == 1 and result["trades_imported"] == 1
    dhan_row, hdfc_row = result["providers"]
    assert dhan_row["holdings_count"] == 2 and hdfc_row["holdings_count"] == 2
    assert hdfc_row["positions_count"] == 1 and dhan_row["positions_count"] == 0

    dhan_file = pd.read_csv(sync_engine.broker_holdings_path("dhan"))
    hdfc_file = pd.read_csv(sync_engine.broker_holdings_path("hdfc-sky"))
    assert set(dhan_file["symbol"]) == {"RELIANCE", "INFY"} and set(dhan_file["broker"]) == {"dhan"}
    assert set(hdfc_file["symbol"]) == {"RELIANCE", "HDFCBANK"} and set(hdfc_file["broker"]) == {"hdfc-sky"}
    combined = pd.read_csv(sync_engine.BROKER_HOLDINGS)
    assert len(combined) == 4 and set(combined["broker"]) == {"dhan", "hdfc-sky"}
    pos = pd.read_csv(sync_engine.broker_positions_path("hdfc-sky"))
    assert len(pos) == 1 and pos.iloc[0]["symbol"] == "NIFTY26DECFUT"
    combined_pos = pd.read_csv(sync_engine.BROKER_POSITIONS)
    assert len(combined_pos) == 1 and combined_pos.iloc[0]["segment"] == "Derivatives"

    # Aggregated overall portfolio: RELIANCE qty sums across brokers (10+4), weighted avg cost.
    intel = portfolio_engine.load_intelligence().set_index("symbol")
    assert set(intel.index) == {"RELIANCE", "INFY", "HDFCBANK"}
    assert float(intel.loc["RELIANCE", "qty"]) == 14.0
    assert float(intel.loc["RELIANCE", "avg_cost"]) == round((10 * 2500 + 4 * 2000) / 14, 2)
    assert float(intel.loc["RELIANCE", "current_value"]) == 36400.0

    # Status exposes every connected broker with its own counts/last sync.
    status = sync_engine.get_status()
    assert status["connected"] is True and status["connection_mode"] == "mcp"
    assert status["broker"] == "hdfc-sky"  # active = most recently connected (display only)
    assert status["holdings_count"] == 4 and status["positions_count"] == 1
    by_broker = {b["provider"]: b for b in status["brokers"]}
    assert by_broker["dhan"]["holdings_count"] == 2 and by_broker["hdfc-sky"]["holdings_count"] == 2
    assert by_broker["hdfc-sky"]["positions_count"] == 1 and by_broker["hdfc-sky"]["active"] is True
    assert by_broker["dhan"]["connected"] is True and by_broker["dhan"]["active"] is False
    assert by_broker["dhan"]["last_synced"] and by_broker["hdfc-sky"]["last_synced"]

    # API: per-broker holdings/positions + portfolio tabs payload + aggregated summary.
    app = FastAPI()
    app.include_router(broker_router.router)
    app.include_router(portfolio_router.router)
    client = TestClient(app)

    bh = client.get("/api/broker/holdings", params={"broker": "hdfc-sky"})
    assert bh.status_code == 200 and bh.json()["total"] == 2
    assert {h["symbol"] for h in bh.json()["holdings"]} == {"RELIANCE", "HDFCBANK"}
    bd = client.get("/api/broker/holdings", params={"broker": "dhan"})
    assert bd.status_code == 200 and {h["symbol"] for h in bd.json()["holdings"]} == {"RELIANCE", "INFY"}
    bp = client.get("/api/broker/positions", params={"broker": "hdfc-sky"})
    assert bp.status_code == 200 and bp.json()["total"] == 1
    assert bp.json()["positions"][0]["symbol"] == "NIFTY26DECFUT"

    pf = client.get("/api/portfolio")
    assert pf.status_code == 200, pf.text
    body = pf.json()
    tabs = {b["provider"]: b for b in body["brokers"]}
    assert set(tabs) == {"dhan", "hdfc-sky"}
    assert {p["symbol"] for p in tabs["dhan"]["positions"]} == {"RELIANCE", "INFY"}
    assert {p["symbol"] for p in tabs["hdfc-sky"]["positions"]} == {"RELIANCE", "HDFCBANK"}
    assert tabs["hdfc-sky"]["open_positions"][0]["symbol"] == "NIFTY26DECFUT"
    assert tabs["hdfc-sky"]["analytics"]["num_positions"] == 2
    assert tabs["dhan"]["analytics"]["num_positions"] == 2
    assert body["analytics"]["num_positions"] == 3  # RELIANCE (agg), HDFCBANK, ledger INFY
    assert body["ledger"]["provider"] == "ledger" and body["ledger"]["holdings_count"] == 1
    assert {p["symbol"] for p in body["ledger"]["positions"]} == {"INFY"}


def test_parse_dhan_holdings_text_with_ltp_lookup_and_fallbacks():
    text = (
        "📊 Holdings (4 securities)\n\n"
        "RELIANCE (ALL)\n"
        "  Qty: 15 (avail 15, T1 0)\n"
        "  Avg Cost: ₹1,417.05 | Invested: ₹21,255.69\n\n"
        "MAHKTECH (ALL)\n"
        "  Qty: 72 (avail 72, T1 0)\n"
        "  Avg Cost: ₹21.77 | Invested: ₹1,567.44\n\n"
        "NOCOST (NSE)\n"
        "  Qty: 5 (avail 5, T1 0)\n"
        "  Invested: ₹1,000.00\n\n"
        "ZEROQTY (ALL)\n"
        "  Qty: 0 (avail 0, T1 0)\n"
        "  Avg Cost: ₹100.00 | Invested: ₹0.00\n"
    )
    lookup = {"RELIANCE": 1500.0, "NOCOST": 250.0}
    holdings = mcp_broker.parse_dhan_holdings_text(text, ltp_lookup=lambda s: lookup.get(s, 0.0))
    assert [h.symbol for h in holdings] == ["RELIANCE", "MAHKTECH", "NOCOST"]
    rel = holdings[0]
    assert rel.qty == 15 and rel.avg_cost == 1417.05 and rel.ltp == 1500.0
    assert rel.current_value == 22500.0 and rel.pnl == 1244.25 and rel.pnl_pct == 5.85
    # No LTP available: value falls back to invested, P&L 0 (not fabricated).
    mkt = holdings[1]
    assert mkt.ltp == 0.0 and mkt.current_value == 1567.44 and mkt.pnl == 0.0
    # Avg cost derived from invested when Avg Cost is missing; exchange honoured.
    nocost = holdings[2]
    assert nocost.avg_cost == 200.0 and nocost.exchange == "NSE"
    assert nocost.ltp == 250.0 and nocost.current_value == 1250.0 and nocost.pnl == 250.0


def test_parse_dhan_holdings_json_shape():
    payload = json.dumps({"data": [{"symbol": "INFY", "qty": 2, "avg_cost": 1400, "ltp": 1500}]})
    holdings = mcp_broker.parse_dhan_holdings_text(payload, ltp_lookup=lambda s: 0.0)
    assert len(holdings) == 1 and holdings[0].symbol == "INFY" and holdings[0].pnl == 200.0


def test_parse_dhan_trades_text_formats():
    assert mcp_broker.parse_dhan_trades_text("📜 No trades executed today.") == []
    assert mcp_broker.parse_dhan_trades_text("📋 No orders found for today.") == []
    assert mcp_broker._dhan_is_no_trades_text("📜 No trades executed today.") is True
    assert mcp_broker._dhan_is_no_trades_text("random output") is False

    json_trades = json.dumps([{"orderId": "J1", "tradingSymbol": "TCS", "transactionType": "SELL",
                               "filledQty": 1, "averagePrice": 3200, "orderDate": "2026-12-24", "status": "COMPLETE"}])
    parsed = mcp_broker.parse_dhan_trades_text(json_trades, "2026-12-01", "2026-12-31")
    assert [(t.symbol, t.action, t.qty, t.price) for t in parsed] == [("TCS", "SELL", 1, 3200.0)]

    text = (
        "📜 Trades Executed Today (2 trades)\n\n"
        "RELIANCE\n"
        "  Order ID: A1\n"
        "  Side: BUY | Qty: 10 | Price: ₹1,420.50\n"
        "  Time: 2026-12-24 10:15:00\n\n"
        "INFY\n"
        "  orderId: A2\n"
        "  SELL 5 @ 1,500.00\n"
        "  Date: 25/12/2026\n"
    )
    parsed = mcp_broker.parse_dhan_trades_text(text, "2026-12-01", "2026-12-31")
    assert [(t.symbol, t.action, t.qty, t.price, t.date, t.order_id) for t in parsed] == [
        ("RELIANCE", "BUY", 10, 1420.5, "2026-12-24", "A1"),
        ("INFY", "SELL", 5, 1500.0, "2026-12-25", "A2"),
    ]
    assert mcp_broker.parse_dhan_trades_text(text, "2026-12-25", "2026-12-31") == [parsed[1]]


def test_mcp_http_sse_decodes_utf8_rupee_and_emoji():
    class FakeSseResponse:
        headers = {"content-type": "text/event-stream; charset=utf-8"}
        encoding = "ISO-8859-1"

        def iter_lines(self, decode_unicode=False):
            assert decode_unicode is False
            payload = {"jsonrpc": "2.0", "id": 7, "result": {"content": [{"type": "text", "text": "📊 ₹1,417.05"}]}}
            yield b"event: message"
            yield ("data: " + json.dumps(payload, ensure_ascii=False)).encode("utf-8")
            yield b""

    msg = mcp_broker.MCPHttpClient._read_jsonrpc(FakeSseResponse(), 7)
    assert msg["result"]["content"][0]["text"] == "📊 ₹1,417.05"


def test_dhan_tool_failure_text_and_unparseable_responses(monkeypatch, isolated_broker_storage):
    store = mcp_broker._load_store()
    store["connections"]["dhan"] = {
        "provider": "dhan", "mode": "mcp", "connected": True, "connected_at": "2026-12-25T00:00:00",
        "oauth": {"client_id": "c1", "access_token": "dhan-live-1", "refresh_token": "r1",
                  "expires_at": time.time() + 3600},
    }
    store["active_provider"] = "dhan"
    mcp_broker._save_store(store)

    replies: list[dict] = []

    class FakeDhanClient:
        def __init__(self, url, *, headers=None, **_kwargs):
            self.url = url
            self.headers = headers or {}

        def call_tool(self, name, arguments=None):
            return replies.pop(0)

    monkeypatch.setattr(mcp_broker, "MCPHttpClient", FakeDhanClient)
    conn = mcp_broker.get_active_connection()

    # Dhan failures are isError=false text starting with ❌ → visible tool error.
    replies.append(_text_result("❌ Portfolio Agent failed: Unknown action: 'x'."))
    with pytest.raises(mcp_broker.MCPBrokerError) as exc:
        mcp_broker._dhan_action_call(conn, "portfolio_agent_tool", "holdings")
    assert exc.value.code == "MCP_TOOL_ERROR"

    # Unparseable holdings/tradebook text must fail loudly, not fabricate rows.
    replies.append(_text_result("some unexpected prose without blocks"))
    with pytest.raises(mcp_broker.MCPBrokerError) as exc:
        mcp_broker.McpBrokerAdapter(conn).get_holdings()
    assert exc.value.code == "MCP_UNPARSEABLE_PORTFOLIO"

    replies.append(_text_result("unrecognized trades output 123"))
    with pytest.raises(mcp_broker.MCPBrokerError) as exc:
        mcp_broker.McpBrokerAdapter(conn).get_trade_history("2026-12-01", "2026-12-31")
    assert exc.value.code == "MCP_UNPARSEABLE_TRADES"


def test_dhan_connect_registers_fresh_client_every_attempt(monkeypatch, isolated_broker_storage):
    """Dhan DCR client_ids expire server-side; a cached id gave invalid_client."""
    register_calls = 0

    def fake_post(url, **kwargs):
        nonlocal register_calls
        if url == mcp_broker.DHAN_OAUTH_REGISTER:
            register_calls += 1
            return _FakeResponse(201, {"client_id": f"dhan-fresh-{register_calls}"})
        raise AssertionError(f"unexpected POST {url}")

    monkeypatch.setattr(mcp_broker.requests, "post", fake_post)
    first = mcp_broker.begin_dhan_connect()
    second = mcp_broker.begin_dhan_connect()
    first_qs = parse_qs(urlparse(first["auth_url"]).query)
    second_qs = parse_qs(urlparse(second["auth_url"]).query)
    assert first_qs["client_id"] == ["dhan-fresh-1"]
    assert second_qs["client_id"] == ["dhan-fresh-2"]
    assert first_qs["redirect_uri"] == ["http://127.0.0.1:8001/api/broker/mcp/dhan/callback"]
    assert second_qs["redirect_uri"] == ["http://127.0.0.1:8001/api/broker/mcp/dhan/callback"]
    assert register_calls == 2
    # Pending state is encrypted at rest and references only the latest client.
    store = mcp_broker._load_store()
    assert store["clients"]["dhan"]["client_id"] == "dhan-fresh-2"
    assert store["pending"]["dhan"]["client_id"] == "dhan-fresh-2"
    raw = mcp_broker._auth_path().read_text(encoding="utf-8")
    assert "dhan-fresh-2" not in raw
