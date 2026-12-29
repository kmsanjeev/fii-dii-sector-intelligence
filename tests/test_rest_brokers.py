"""Tests for official read-only Open API adapters (Angel One, ICICI Breeze, Paytm Money)."""

from __future__ import annotations

import hashlib
import json
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engines.broker import rest_brokers, sync_engine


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
        self.text = json.dumps(payload) if payload is not None else ""

    def json(self):
        return self._payload


def test_angel_one_connect_read_sync_expiry_and_secret_safety(monkeypatch, isolated_broker_storage):
    calls: list[tuple[str, str, dict]] = []

    def fake_post(url, **kwargs):
        calls.append(("POST", url, kwargs))
        assert url.endswith("/rest/auth/angelbroking/user/v1/loginByPassword")
        headers = kwargs["headers"]
        assert headers["X-PrivateKey"] == "akey-123"
        assert headers["X-UserType"] == "USER" and headers["X-SourceID"] == "WEB"
        assert kwargs["json"] == {"clientcode": "A123456", "password": "1234", "totp": "654321"}
        return _FakeResponse(200, {
            "status": True,
            "data": {"jwtToken": "angel-jwt-1", "refreshToken": "angel-refresh-1", "feedToken": "feed-1"},
        })

    def fake_get(url, **kwargs):
        calls.append(("GET", url, kwargs))
        headers = kwargs["headers"]
        assert headers["Authorization"] == "Bearer angel-jwt-1"
        assert headers["X-PrivateKey"] == "akey-123"
        if url.endswith("/portfolio/v1/getHolding"):
            return _FakeResponse(200, {"status": True, "data": [
                {"tradingsymbol": "TATASTEEL-EQ", "exchange": "NSE", "isin": "INE081A01020",
                 "quantity": 2, "averageprice": 111.87, "ltp": 130.15,
                 "profitandloss": 36.56, "pnlpercentage": 16.34},
                {"tradingsymbol": "TCS", "exchange": "NSE", "quantity": 1,
                 "averageprice": 3000, "ltp": 3100},
                {"tradingsymbol": "ZEROQTY", "exchange": "NSE", "quantity": 0, "averageprice": 10, "ltp": 11},
            ]})
        if url.endswith("/order/v1/getPosition"):
            return _FakeResponse(200, {"status": True, "data": [
                {"tradingsymbol": "NIFTY24DECFUT", "exchseg": "NFO", "netqty": "25",
                 "avgnetprice": "25000", "ltp": "25100", "unrealised": "2500", "producttype": "NRML"},
            ]})
        raise AssertionError(f"unexpected GET {url}")

    monkeypatch.setattr(rest_brokers.requests, "post", fake_post)
    monkeypatch.setattr(rest_brokers.requests, "get", fake_get)

    connected = rest_brokers.connect_provider("angel-one", {
        "api_key": "akey-123", "client_id": "a123456", "pin": "1234", "totp": "654321",
    })
    assert connected["connected"] is True and connected["mode"] == "official_api"
    assert connected["holdings_count"] == 2

    summary = rest_brokers.get_status_summary()
    status_json = json.dumps(summary)
    assert summary["providers"]["angel-one"]["connected"] is True
    for secret in ("akey-123", "angel-jwt-1", "1234", "654321", "angel-refresh-1"):
        assert secret not in status_json
    raw = rest_brokers._auth_path().read_text(encoding="utf-8")
    for secret in ("akey-123", "angel-jwt-1", "1234", "654321"):
        assert secret not in raw

    conn = rest_brokers.get_connected_connections()["angel-one"]
    adapter = rest_brokers.RestBrokerAdapter(conn)
    holdings = adapter.get_holdings()
    assert {h.symbol for h in holdings} == {"TATASTEEL", "TCS"}
    tata = [h for h in holdings if h.symbol == "TATASTEEL"][0]
    assert tata.qty == 2 and tata.avg_cost == pytest.approx(111.87) and tata.ltp == pytest.approx(130.15)
    positions = adapter.get_positions()
    assert len(positions) == 1
    assert positions[0].symbol == "NIFTY24DECFUT" and positions[0].qty == 25
    assert positions[0].avg_cost == pytest.approx(25000) and positions[0].pnl == pytest.approx(2500)
    assert adapter.ping() is True

    # Full sync through sync_engine uses the official API adapter and combined snapshot.
    sync_engine.TRANSACTIONS_CSV.parent.mkdir(parents=True, exist_ok=True)
    sync_engine.TRANSACTIONS_CSV.write_text("date,symbol,action,qty,price,notes\n", encoding="utf-8")
    result = sync_engine.run(import_trades=False)
    assert result["status"] == "DONE", result
    assert result["connection_mode"] == "official_api"
    assert result["brokers"] == ["angel-one"]
    assert result["holdings_count"] == 2 and result["positions_count"] == 1

    # Missing fields fail fast before any network call.
    with pytest.raises(rest_brokers.MCPBrokerError) as exc:
        rest_brokers.connect_provider("angel-one", {"api_key": "akey-123"})
    assert exc.value.code == "API_FIELDS_REQUIRED"

    # Daily expiry marks reauth and removes the provider from connected connections.
    store = rest_brokers._load_store()
    store["connections"]["angel-one"]["expires_at"] = time.time() - 10
    rest_brokers._save_store(store)
    assert "angel-one" not in rest_brokers.get_connected_connections()
    with pytest.raises(rest_brokers.MCPAuthError) as exc:
        rest_brokers._require_connection("angel-one")
    assert exc.value.code == "API_REAUTH_REQUIRED"
    assert rest_brokers.get_status_summary()["providers"]["angel-one"]["requires_reauth"] is True

    disconnected = rest_brokers.disconnect_provider("angel-one")
    assert disconnected["providers"]["angel-one"]["connected"] is False


def test_icici_breeze_connect_checksum_holdings_positions(monkeypatch, isolated_broker_storage):
    requests_seen: list[dict] = []

    def fake_get(url, **kwargs):
        requests_seen.append({"method": "GET", "url": url, **kwargs})
        if url.endswith("/customerdetails"):
            payload = json.loads(kwargs["data"])
            assert payload == {"SessionToken": "api-session-1", "AppKey": "app-key-1"}
            return _FakeResponse(200, {"Success": {"session_token": "breeze-token-1"}, "Status": 200, "Error": None})
        raise AssertionError(f"unexpected GET {url}")

    def fake_request(method, url, **kwargs):
        requests_seen.append({"method": method, "url": url, **kwargs})
        headers = kwargs["headers"]
        assert headers["X-AppKey"] == "app-key-1"
        assert headers["X-SessionToken"] == "breeze-token-1"
        assert headers["X-Timestamp"].endswith(".000Z")
        expected = hashlib.sha256(
            (headers["X-Timestamp"] + kwargs["data"] + "secret-key-1").encode("utf-8")
        ).hexdigest()
        assert headers["X-Checksum"] == "token " + expected
        if url.endswith("/portfolioholdings"):
            assert method == "GET"
            return _FakeResponse(200, {"Success": [
                {"stock_code": "RELIND", "exchange_code": "NSE", "quantity": "5",
                 "average_price": "2400", "current_market_price": "2600",
                 "unrealized_profit": "1000", "product_type": "Cash"},
                {"stock_code": "INFY", "exchange_code": "NSE", "quantity": "0",
                 "average_price": "0", "current_market_price": "1500"},
            ], "Status": 200, "Error": None})
        if url.endswith("/portfoliopositions"):
            return _FakeResponse(200, {"Success": [
                {"stock_code": "RELIND", "exchange_code": "NSE", "quantity": "5",
                 "average_price": "2400", "current_market_price": "2600",
                 "unrealized_profit": "1000", "product_type": "Cash"},
            ], "Status": 200, "Error": None})
        raise AssertionError(f"unexpected {method} {url}")

    monkeypatch.setattr(rest_brokers.requests, "get", fake_get)
    monkeypatch.setattr(rest_brokers.requests, "request", fake_request)

    connected = rest_brokers.connect_provider("icici-securities", {
        "app_key": "app-key-1", "secret_key": "secret-key-1", "session_token": "api-session-1",
    })
    assert connected["connected"] is True and connected["holdings_count"] == 1
    # SecretKey and session token never appear in plaintext on disk.
    raw = rest_brokers._auth_path().read_text(encoding="utf-8")
    for secret in ("secret-key-1", "breeze-token-1", "api-session-1"):
        assert secret not in raw
    status = rest_brokers.get_status_summary()
    assert status["providers"]["icici-securities"]["connected"] is True
    assert "breeze-token-1" not in json.dumps(status)

    conn = rest_brokers.get_connected_connections()["icici-securities"]
    adapter = rest_brokers.RestBrokerAdapter(conn)
    holdings = adapter.get_holdings()
    assert len(holdings) == 1
    assert holdings[0].symbol == "RELIND" and holdings[0].qty == 5
    assert holdings[0].avg_cost == 2400 and holdings[0].ltp == 2600 and holdings[0].pnl == 1000
    positions = adapter.get_positions()
    assert len(positions) == 1 and positions[0].symbol == "RELIND" and positions[0].qty == 5

    with pytest.raises(rest_brokers.MCPBrokerError) as exc:
        rest_brokers.connect_provider("icici-securities", {"app_key": "app-key-1"})
    assert exc.value.code == "API_FIELDS_REQUIRED"

    rest_brokers.disconnect_provider("icici-securities")
    assert rest_brokers.get_status_summary()["providers"]["icici-securities"]["connected"] is False


def test_paytm_money_token_exchange_discards_secrets_and_reads_holdings(monkeypatch, isolated_broker_storage):
    calls: list[tuple[str, str, dict]] = []

    def fake_post(url, **kwargs):
        calls.append(("POST", url, kwargs))
        assert url.endswith("/accounts/v2/gettoken")
        assert kwargs["json"] == {
            "api_key": "pm-key", "api_secret_key": "pm-secret", "request_token": "pm-request",
        }
        return _FakeResponse(200, {
            "access_token": "pm-access", "read_access_token": "pm-read",
            "public_access_token": "pm-public",
        })

    def fake_get(url, **kwargs):
        calls.append(("GET", url, kwargs))
        assert kwargs["headers"]["x-jwt-token"] == "pm-read"
        if url.endswith("/holdings/v1/get-user-holdings-data"):
            return _FakeResponse(200, {"data": [
                {"nse_symbol": "INFY", "exchange": "NSE", "quantity": "3",
                 "cost_price": "1400", "last_traded_price": "1500", "display_name": "Infosys"},
            ]})
        if url.endswith("/data/v1/position"):
            return _FakeResponse(200, {"data": [
                {"nse_symbol": "INFY", "exchange": "NSE", "net_qty": 3, "net_avg": 1400,
                 "last_traded_price": 1500, "product": "CNC"},
            ]})
        raise AssertionError(f"unexpected GET {url}")

    monkeypatch.setattr(rest_brokers.requests, "post", fake_post)
    monkeypatch.setattr(rest_brokers.requests, "get", fake_get)

    connected = rest_brokers.connect_provider("paytm-money", {
        "api_key": "pm-key", "api_secret": "pm-secret", "request_token": "pm-request",
    })
    assert connected["connected"] is True and connected["holdings_count"] == 1
    raw = rest_brokers._auth_path().read_text(encoding="utf-8")
    # API secret, request token and issued JWTs are not stored in plaintext.
    for secret in ("pm-key", "pm-secret", "pm-request", "pm-access", "pm-read", "pm-public"):
        assert secret not in raw
    stored = rest_brokers._load_store()["connections"]["paytm-money"]["credentials"]
    assert "api_secret" not in stored and "request_token" not in stored
    assert "pm-read" not in json.dumps(rest_brokers.get_status_summary())

    conn = rest_brokers.get_connected_connections()["paytm-money"]
    adapter = rest_brokers.RestBrokerAdapter(conn)
    holdings = adapter.get_holdings()
    assert len(holdings) == 1 and holdings[0].symbol == "INFY" and holdings[0].qty == 3
    assert holdings[0].avg_cost == 1400 and holdings[0].ltp == 1500
    positions = adapter.get_positions()
    assert len(positions) == 1 and positions[0].symbol == "INFY" and positions[0].qty == 3


def test_official_api_routes_and_disconnect(monkeypatch, isolated_broker_storage):
    from backend.routers import broker as broker_router

    app = FastAPI()
    app.include_router(broker_router.router)
    client = TestClient(app)

    called = {}

    def fake_connect(provider, creds):
        called["connect"] = (provider, creds)
        return {
            "provider": provider, "display_name": "Paytm Money Open API", "connected": True,
            "requires_reauth": False, "connected_at": "2026-12-26T12:00:00", "validated_at": "2026-12-26T12:00:00",
            "mode": "official_api", "active": True, "last_error": None, "holdings_count": 4,
        }

    def fake_disconnect(provider):
        called["disconnect"] = provider
        return {"provider": provider, "status": "DISCONNECTED", "providers": {}, "active_provider": None}

    monkeypatch.setattr(rest_brokers, "connect_provider", fake_connect)
    monkeypatch.setattr(rest_brokers, "disconnect_provider", fake_disconnect)

    res = client.post("/api/broker/official-api/paytm-money/connect", json={
        "api_key": "k", "api_secret": "s", "request_token": "r",
    })
    assert res.status_code == 200 and res.json()["connected"] is True
    assert called["connect"] == ("paytm-money", {"api_key": "k", "api_secret": "s", "request_token": "r"})

    res = client.delete("/api/broker/official-api/paytm-money")
    assert res.status_code == 200 and res.json()["status"] == "DISCONNECTED"
    assert called["disconnect"] == "paytm-money"

    res = client.post("/api/broker/official-api/unknown/connect", json={})
    assert res.status_code == 400


def test_delta_exchange_connect_signed_readonly_sync_and_secret_safety(monkeypatch, isolated_broker_storage):
    calls: list[tuple[str, dict]] = []

    def fake_get(url, **kwargs):
        headers = kwargs["headers"]
        calls.append((url, headers))
        ts = headers["timestamp"]
        path = url.split("https://api.india.delta.exchange", 1)[1]
        expected = rest_brokers.hmac.new(
            b"dsecret", f"GET{ts}{path}".encode("utf-8"), hashlib.sha256
        ).hexdigest()
        assert headers["signature"] == expected
        assert headers["api-key"] == "dkey"
        assert headers["User-Agent"]
        if url.endswith("/v2/wallet/balances"):
            return _FakeResponse(200, {
                "success": True,
                "meta": {"net_equity": "1000"},
                "result": [{"asset_symbol": "USDT", "balance": "1000", "available_balance": "900"}],
            })
        if url.endswith("/v2/positions/margined"):
            return _FakeResponse(200, {"success": True, "result": [{
                "product_symbol": "BTCUSD", "product_id": 27, "size": 2,
                "entry_price": "50000", "mark_price": "51000",
                "unrealized_pnl": "2000", "contract_type": "perpetual_futures",
                "product": {"contract_type": "perpetual_futures"},
            }]})
        raise AssertionError(f"unexpected GET {url}")

    monkeypatch.setattr(rest_brokers.requests, "get", fake_get)

    connected = rest_brokers.connect_provider("delta-exchange", {
        "api_key": "dkey", "api_secret": "dsecret", "environment": "india_prod",
    })
    assert connected["connected"] is True and connected["mode"] == "official_api"
    assert connected["holdings_count"] == 0 and connected["positions_count"] == 1
    assert len(calls) >= 2

    raw = rest_brokers._auth_path().read_text(encoding="utf-8")
    for secret in ("dkey", "dsecret"):
        assert secret not in raw
        assert secret not in json.dumps(rest_brokers.get_status_summary())
    stored = rest_brokers._load_store()["connections"]["delta-exchange"]["credentials"]
    assert stored["environment"] == "india_prod"

    conn = rest_brokers.get_connected_connections()["delta-exchange"]
    adapter = rest_brokers.RestBrokerAdapter(conn)
    assert adapter.get_holdings() == []
    positions = adapter.get_positions()
    assert len(positions) == 1
    pos = positions[0]
    assert pos.symbol == "BTCUSD" and pos.exchange == "DELTA" and pos.qty == 2
    assert pos.avg_cost == pytest.approx(50000) and pos.ltp == pytest.approx(51000)
    assert pos.pnl == pytest.approx(2000) and pos.product == "PERPETUAL_FUTURES"
    assert pos.segment == "CRYPTO_DERIVATIVES"
    assert adapter.ping() is True

    sync_engine.TRANSACTIONS_CSV.parent.mkdir(parents=True, exist_ok=True)
    sync_engine.TRANSACTIONS_CSV.write_text("date,symbol,action,qty,price,notes\n", encoding="utf-8")
    result = sync_engine.run(import_trades=False)
    assert result["status"] == "DONE", result
    assert result["connection_mode"] == "official_api"
    assert result["brokers"] == ["delta-exchange"]
    assert result["holdings_count"] == 0 and result["positions_count"] == 1

    # Missing credentials fail fast and unsupported environment is rejected.
    with pytest.raises(rest_brokers.MCPBrokerError) as exc:
        rest_brokers.connect_provider("delta-exchange", {"api_key": "dkey"})
    assert exc.value.code == "API_FIELDS_REQUIRED"
    with pytest.raises(rest_brokers.MCPBrokerError) as exc:
        rest_brokers.connect_provider("delta-exchange", {
            "api_key": "dkey", "api_secret": "dsecret", "environment": "global_prod",
        })
    assert exc.value.code == "API_FIELDS_REQUIRED"


def test_angel_one_login_failure_does_not_echo_secrets(monkeypatch, isolated_broker_storage):
    def fake_post(url, **kwargs):
        return _FakeResponse(200, {"status": False, "message": "Invalid credentials", "data": None})

    monkeypatch.setattr(rest_brokers.requests, "post", fake_post)
    with pytest.raises(rest_brokers.MCPAuthError) as exc:
        rest_brokers.connect_provider("angel-one", {
            "api_key": "secret-api-key", "client_id": "A123456", "pin": "9876", "totp": "111222",
        })
    message = str(exc.value)
    assert "Invalid credentials" in message
    for secret in ("secret-api-key", "9876", "111222"):
        assert secret not in message
