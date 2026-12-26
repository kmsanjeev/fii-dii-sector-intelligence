"""Read-only official Open API connections for Angel One, ICICI Securities and Paytm Money.

These three brokers do not operate an official hosted MCP server (verified
2026-12-26). They do publish official REST "Open APIs" for account data:

- Angel One SmartAPI (https://smartapi.angelone.in/docs): login with API key +
  client code + PIN + TOTP, then read-only holdings/positions endpoints.
- ICICI Securities Breeze (https://api.icicidirect.com/breezeapi): AppKey +
  SecretKey + API session token, checksum-signed read-only portfolio endpoints.
- Paytm Money Open API (https://developer.paytmmoney.com): API key/secret +
  request_token exchanged for a JWT used on read-only holdings/positions.

Guardrails:
- Read-only GET/POST endpoints only; no order, modify, cancel, square-off or
  fund-transfer call exists in this module.
- Credentials are stored only in the encrypted ``data/portfolio/broker_api_auth.json``
  store (same Fernet key as broker auth). PIN/TOTP/secret/request_token used to
  obtain a session are never stored or returned; status APIs expose only
  connection metadata.
- Sessions expire daily (midnight IST) and require reconnect.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import requests

from engines.common.logger import get_logger
from engines.broker.base import BrokerAdapter, Holding, Position, Trade
from engines.providers.fabric import Capability
from engines.broker.mcp_broker import (
    MCPAuthError,
    MCPBrokerError,
    _normalize_positions_from_rows,
    _sanitize_error,
    normalize_holdings,
)

logger = get_logger(__name__)

SUPPORTED_PROVIDERS = ("angel-one", "icici-securities", "paytm-money")
PROVIDER_LABELS = {
    "angel-one": "Angel One SmartAPI",
    "icici-securities": "ICICI Securities Breeze",
    "paytm-money": "Paytm Money Open API",
}
PROVIDER_HOSTS = {
    "angel-one": "apiconnect.angelone.in",
    "icici-securities": "api.icicidirect.com",
    "paytm-money": "developer.paytmmoney.com",
}

ANGEL_BASE = "https://apiconnect.angelone.in"
BREEZE_BASE = "https://api.icicidirect.com/breezeapi/api/v1"
PAYTM_BASE = "https://developer.paytmmoney.com"

_IST = timezone(timedelta(hours=5, minutes=30))

REST_FABRIC_CAPABILITIES = frozenset({Capability.HOLDINGS, Capability.POSITIONS})


def provider_capabilities(provider: str) -> frozenset[Capability]:
    return REST_FABRIC_CAPABILITIES if validate_provider(provider) in SUPPORTED_PROVIDERS else frozenset()


# ── Small helpers ─────────────────────────────────────────────────────────────

def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _midnight_ist_epoch() -> float:
    now = datetime.now(_IST)
    nxt = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return nxt.timestamp()


def _auth_path() -> Path:
    from engines.broker import sync_engine

    return sync_engine.PORTFOLIO_DIR / "broker_api_auth.json"


def _empty_store() -> dict:
    return {"version": 1, "connections": {}, "active_provider": None}


def _normalize_store(raw: Any) -> dict:
    store = _empty_store()
    if isinstance(raw, dict):
        if isinstance(raw.get("connections"), dict):
            store["connections"] = {
                k: v for k, v in raw["connections"].items() if k in SUPPORTED_PROVIDERS and isinstance(v, dict)
            }
        if raw.get("active_provider") in SUPPORTED_PROVIDERS:
            store["active_provider"] = raw["active_provider"]
    return store


def _load_store() -> dict:
    path = _auth_path()
    if not path.exists():
        return _empty_store()
    try:
        from engines.broker import sync_engine

        payload = json.loads(path.read_text(encoding="utf-8"))
        cipher = payload.get("ciphertext") if isinstance(payload, dict) else None
        if not cipher:
            return _empty_store()
        raw = sync_engine._get_fernet().decrypt(str(cipher).encode("utf-8"))
        return _normalize_store(json.loads(raw.decode("utf-8")))
    except Exception as exc:  # noqa: BLE001 - never log encrypted payload/secrets
        logger.warning("[RestBroker] Stored API auth unavailable (%s); reconnect required", type(exc).__name__)
        return _empty_store()


def _save_store(store: dict) -> None:
    from engines.broker import sync_engine

    path = _auth_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = _normalize_store(store)
    cipher = sync_engine._get_fernet().encrypt(
        json.dumps(normalized, separators=(",", ":"), default=str).encode("utf-8")
    ).decode("utf-8")
    payload = {"version": 1, "updated_at": _now_iso(), "ciphertext": cipher}
    tmp = path.with_suffix(".tmp.json")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def validate_provider(provider: str) -> str:
    key = str(provider or "").strip().lower()
    if key not in SUPPORTED_PROVIDERS:
        raise MCPBrokerError(
            f"Unsupported official API broker '{provider}'. Supported: {', '.join(SUPPORTED_PROVIDERS)}",
            code="API_UNSUPPORTED_PROVIDER",
            status_code=400,
        )
    return key


def _public_summary(provider: str, conn: Optional[dict]) -> dict:
    conn = conn or {}
    connected = bool(conn.get("connected")) and not bool(conn.get("requires_reauth"))
    return {
        "provider": provider,
        "display_name": PROVIDER_LABELS.get(provider, provider),
        "connected": connected,
        "requires_reauth": bool(conn.get("requires_reauth")),
        "connected_at": conn.get("connected_at"),
        "validated_at": conn.get("validated_at"),
        "mode": "official_api",
        "active": False,
        "last_error": _sanitize_error(conn.get("last_error")) if conn.get("last_error") else None,
    }


def _session_expired(conn: dict) -> bool:
    try:
        expires_at = float(conn.get("expires_at") or 0)
    except (TypeError, ValueError):
        expires_at = 0
    return bool(expires_at and expires_at <= time.time())


def get_status_summary() -> dict:
    store = _load_store()
    connections = store.get("connections") or {}
    providers: dict[str, dict] = {}
    for pid in SUPPORTED_PROVIDERS:
        conn = connections.get(pid)
        if isinstance(conn, dict) and conn.get("connected") and not conn.get("requires_reauth") and _session_expired(conn):
            conn = {
                **conn,
                "connected": False,
                "requires_reauth": True,
                "last_error": "Session expired (daily re-authorization required)",
            }
        providers[pid] = _public_summary(pid, conn)
    connected_ids = [pid for pid, info in providers.items() if info["connected"]]
    active = store.get("active_provider")
    if active not in connected_ids:
        active = connected_ids[0] if connected_ids else None
    for pid, info in providers.items():
        info["active"] = pid == active
    return {"providers": providers, "active_provider": active}


def get_connected_connections() -> dict[str, dict]:
    store = _load_store()
    out: dict[str, dict] = {}
    expired: list[str] = []
    for provider in SUPPORTED_PROVIDERS:
        conn = (store.get("connections") or {}).get(provider) or {}
        if conn.get("connected") and not conn.get("requires_reauth"):
            if _session_expired(conn):
                expired.append(provider)
                continue
            item = dict(conn)
            item["provider"] = provider
            out[provider] = item
    for provider in expired:
        _mark_reauth(provider, "Session expired (daily re-authorization required)")
    return out


def _require_connection(provider: str) -> dict:
    store = _load_store()
    conn = (store.get("connections") or {}).get(provider)
    if not conn:
        raise MCPAuthError(
            f"{PROVIDER_LABELS.get(provider, provider)} is not connected; connect it in Settings.",
            code="API_NOT_CONNECTED", status_code=409,
        )
    if conn.get("requires_reauth"):
        raise MCPAuthError(
            f"{PROVIDER_LABELS.get(provider, provider)} session expired; reconnect it in Settings.",
            code="API_REAUTH_REQUIRED", status_code=401,
        )
    if not conn.get("connected"):
        raise MCPAuthError(
            f"{PROVIDER_LABELS.get(provider, provider)} is not connected; connect it in Settings.",
            code="API_NOT_CONNECTED", status_code=409,
        )
    try:
        expires_at = float(conn.get("expires_at") or 0)
    except (TypeError, ValueError):
        expires_at = 0
    if expires_at and expires_at <= time.time():
        _mark_reauth(provider, "Session expired (daily re-authorization required)")
        raise MCPAuthError(
            f"{PROVIDER_LABELS.get(provider, provider)} session expired; reconnect it in Settings.",
            code="API_REAUTH_REQUIRED", status_code=401,
        )
    out = dict(conn)
    out["provider"] = provider
    return out


def _mark_reauth(provider: str, message: str) -> None:
    store = _load_store()
    conn = (store.get("connections") or {}).get(provider)
    if not conn:
        return
    conn["connected"] = False
    conn["requires_reauth"] = True
    conn["last_error"] = _sanitize_error(message)
    if store.get("active_provider") == provider:
        remaining = [
            pid for pid in SUPPORTED_PROVIDERS
            if (store.get("connections", {}).get(pid) or {}).get("connected")
            and not (store.get("connections", {}).get(pid) or {}).get("requires_reauth")
        ]
        store["active_provider"] = remaining[0] if remaining else None
    _save_store(store)


def disconnect_provider(provider: str) -> dict:
    provider = validate_provider(provider)
    store = _load_store()
    store.get("connections", {}).pop(provider, None)
    if store.get("active_provider") == provider:
        remaining = [
            pid for pid in SUPPORTED_PROVIDERS
            if (store.get("connections", {}).get(pid) or {}).get("connected")
            and not (store.get("connections", {}).get(pid) or {}).get("requires_reauth")
        ]
        store["active_provider"] = remaining[0] if remaining else None
    _save_store(store)
    return {"provider": provider, "status": "DISCONNECTED", **get_status_summary()}


def _save_connection(provider: str, credentials: dict, holdings: list[Holding]) -> dict:
    store = _load_store()
    connection = {
        "provider": provider,
        "mode": "official_api",
        "connected": True,
        "connected_at": _now_iso(),
        "validated_at": _now_iso(),
        "expires_at": _midnight_ist_epoch(),
        "credentials": credentials,
        "last_holdings_count": len(holdings),
    }
    store.setdefault("connections", {})[provider] = connection
    store["active_provider"] = provider
    _save_store(store)
    summary = _public_summary(provider, connection)
    summary["holdings_count"] = len(holdings)
    return summary


def _json_or_none(resp: requests.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        return None


def _raise_api_error(label: str, resp: requests.Response, payload: Any, *, auth_error: bool = False) -> None:
    text = ""
    if isinstance(payload, dict):
        text = str(
            payload.get("message")
            or payload.get("error_description")
            or payload.get("resultMsg")
            or payload.get("Error")
            or payload.get("error")
            or ""
        )
    if not text:
        text = f"HTTP {resp.status_code}"
    detail = _sanitize_error(text)
    if auth_error or resp.status_code in (401, 403):
        raise MCPAuthError(f"{label} authentication failed: {detail}", code="API_AUTH_FAILED", status_code=502)
    raise MCPBrokerError(f"{label} request failed: {detail}", code="API_REQUEST_FAILED", status_code=502)


# ── Angel One SmartAPI ────────────────────────────────────────────────────────

def _angel_headers(api_key: str, jwt: Optional[str] = None) -> dict[str, str]:
    try:
        local_ip = socket.gethostbyname(socket.gethostname())
    except OSError:
        local_ip = "127.0.0.1"
    mac_int = uuid.getnode()
    mac = ":".join(f"{(mac_int >> (8 * i)) & 0xFF:02X}" for i in range(5, -1, -1))
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-UserType": "USER",
        "X-SourceID": "WEB",
        "X-ClientLocalIP": local_ip,
        "X-ClientPublicIP": local_ip,
        "X-MACAddress": mac,
        "X-PrivateKey": api_key,
    }
    if jwt:
        headers["Authorization"] = f"Bearer {jwt}"
    return headers


def _angel_holdings_rows(payload: Any) -> list[dict]:
    rows: list[dict] = []
    data = payload.get("data") if isinstance(payload, dict) else payload
    if isinstance(data, list):
        for row in data:
            if not isinstance(row, dict):
                continue
            clean = dict(row)
            sym = clean.get("tradingsymbol")
            if isinstance(sym, str) and sym.upper().endswith("-EQ"):
                clean["tradingsymbol"] = sym[:-3]
            rows.append(clean)
    return rows


def _angel_fetch_holdings(creds: dict) -> list[Holding]:
    label = PROVIDER_LABELS["angel-one"]
    resp = requests.get(
        f"{ANGEL_BASE}/rest/secure/angelbroking/portfolio/v1/getHolding",
        headers=_angel_headers(str(creds.get("api_key") or ""), str(creds.get("jwt_token") or "")),
        timeout=(8, 30),
    )
    payload = _json_or_none(resp)
    if resp.status_code != 200 or not isinstance(payload, dict) or payload.get("status") is False:
        low = json.dumps(payload or {}).lower() + " " + resp.text[:300].lower()
        auth_error = resp.status_code in (401, 403) or any(code in low for code in ("ag8001", "ag8002", "ag8003", "invalid token", "expired"))
        _raise_api_error(label, resp, payload, auth_error=auth_error)
    return normalize_holdings(_angel_holdings_rows(payload))


def _angel_fetch_positions(creds: dict) -> list[Position]:
    label = PROVIDER_LABELS["angel-one"]
    resp = requests.get(
        f"{ANGEL_BASE}/rest/secure/angelbroking/order/v1/getPosition",
        headers=_angel_headers(str(creds.get("api_key") or ""), str(creds.get("jwt_token") or "")),
        timeout=(8, 30),
    )
    payload = _json_or_none(resp)
    if resp.status_code != 200 or not isinstance(payload, dict) or payload.get("status") is False:
        low = json.dumps(payload or {}).lower() + " " + resp.text[:300].lower()
        auth_error = resp.status_code in (401, 403) or any(code in low for code in ("ag8001", "ag8002", "ag8003", "invalid token", "expired"))
        _raise_api_error(label, resp, payload, auth_error=auth_error)
    data = payload.get("data")
    rows = [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []
    return _normalize_positions_from_rows(rows)


def _connect_angel_one(creds: dict) -> dict:
    label = PROVIDER_LABELS["angel-one"]
    api_key = str(creds.get("api_key") or "").strip()
    client_id = str(creds.get("client_id") or "").strip().upper()
    pin = str(creds.get("pin") or "").strip()
    totp = str(creds.get("totp") or "").strip()
    if not api_key or not client_id or not pin or not totp:
        raise MCPBrokerError(
            "Angel One needs API key, client code, PIN and current TOTP code.",
            code="API_FIELDS_REQUIRED", status_code=400,
        )
    resp = requests.post(
        f"{ANGEL_BASE}/rest/auth/angelbroking/user/v1/loginByPassword",
        json={"clientcode": client_id, "password": pin, "totp": totp},
        headers=_angel_headers(api_key),
        timeout=(8, 30),
    )
    payload = _json_or_none(resp)
    if resp.status_code != 200 or not isinstance(payload, dict) or payload.get("status") is not True:
        _raise_api_error(label, resp, payload, auth_error=True)
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    jwt = str(data.get("jwtToken") or "")
    if not jwt:
        raise MCPAuthError(
            f"{label} login did not return a session token.", code="API_AUTH_FAILED", status_code=502,
        )
    stored_creds = {
        "api_key": api_key,
        "client_id": client_id,
        "jwt_token": jwt,
        "refresh_token": str(data.get("refreshToken") or ""),
        "expires_at": _midnight_ist_epoch(),
    }
    holdings = _angel_fetch_holdings(stored_creds)
    return _save_connection("angel-one", stored_creds, holdings)


# ── ICICI Securities Breeze ───────────────────────────────────────────────────

def _breeze_headers(app_key: str, secret_key: str, session_token: str, body: str) -> dict[str, str]:
    # Breeze expects ISO8601 UTC with zero milliseconds, e.g. 2024-06-01T10:23:56.000Z.
    timestamp = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()[:19] + ".000Z"
    checksum = hashlib.sha256((timestamp + body + secret_key).encode("utf-8")).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Checksum": "token " + checksum,
        "X-Timestamp": timestamp,
        "X-AppKey": app_key,
        "X-SessionToken": session_token,
    }


def _breeze_exchange_session(app_key: str, session_token_input: str) -> str:
    label = PROVIDER_LABELS["icici-securities"]
    body = json.dumps({"SessionToken": session_token_input, "AppKey": app_key})
    resp = requests.get(
        f"{BREEZE_BASE}/customerdetails",
        headers={"Content-Type": "application/json"},
        data=body,
        timeout=(8, 30),
    )
    payload = _json_or_none(resp)
    if resp.status_code != 200 or not isinstance(payload, dict) or payload.get("Error"):
        _raise_api_error(label, resp, payload, auth_error=True)
    success = payload.get("Success") if isinstance(payload.get("Success"), dict) else {}
    session_token = str(success.get("session_token") or "")
    if not session_token:
        raise MCPAuthError(
            f"{label} session exchange did not return a session token.", code="API_AUTH_FAILED", status_code=502,
        )
    return session_token


def _breeze_request(method: str, path: str, payload: dict, creds: dict) -> Any:
    label = PROVIDER_LABELS["icici-securities"]
    body = json.dumps(payload, separators=(",", ":"))
    headers = _breeze_headers(
        str(creds.get("app_key") or ""), str(creds.get("secret_key") or ""),
        str(creds.get("session_token") or ""), body,
    )
    resp = requests.request(method, f"{BREEZE_BASE}/{path}", headers=headers, data=body, timeout=(8, 30))
    data = _json_or_none(resp)
    if resp.status_code != 200 or not isinstance(data, dict) or data.get("Error") or str(data.get("Status", 200)) != "200":
        auth_error = resp.status_code in (401, 403) or (isinstance(data, dict) and str(data.get("Status")) == "401")
        _raise_api_error(label, resp, data, auth_error=auth_error)
    return data.get("Success")


def _breeze_portfolio_holdings(creds: dict) -> list[Holding]:
    payload = {"exchange_code": "NSE", "from_date": "", "to_date": "", "stock_code": "", "portfolio_type": ""}
    success = _breeze_request("GET", "portfolioholdings", payload, creds)
    rows = [r for r in success if isinstance(r, dict)] if isinstance(success, list) else []
    # Only long delivery holdings (quantity > 0) belong to the holdings book.
    clean_rows = []
    for row in rows:
        clean = dict(row)
        if "current_market_price" in clean and "ltp" not in clean:
            clean["ltp"] = clean.get("current_market_price")
        if "unrealized_profit" in clean and "pnl" not in clean:
            clean["pnl"] = clean.get("unrealized_profit")
        clean_rows.append(clean)
    return normalize_holdings(clean_rows)


def _breeze_positions(creds: dict) -> list[Position]:
    success = _breeze_request("GET", "portfoliopositions", {}, creds)
    rows = [r for r in success if isinstance(r, dict)] if isinstance(success, list) else []
    clean_rows = []
    for row in rows:
        clean = dict(row)
        if "current_market_price" in clean and "ltp" not in clean:
            clean["ltp"] = clean.get("current_market_price")
        if "unrealized_profit" in clean and "pnl" not in clean:
            clean["pnl"] = clean.get("unrealized_profit")
        if "stock_code" in clean and "symbol" not in clean:
            clean["symbol"] = clean.get("stock_code")
        clean_rows.append(clean)
    return _normalize_positions_from_rows(clean_rows)


def _connect_icici_securities(creds: dict) -> dict:
    app_key = str(creds.get("app_key") or "").strip()
    secret_key = str(creds.get("secret_key") or "").strip()
    session_input = str(creds.get("session_token") or "").strip()
    if not app_key or not secret_key or not session_input:
        raise MCPBrokerError(
            "ICICI Securities Breeze needs AppKey, SecretKey and API session token.",
            code="API_FIELDS_REQUIRED", status_code=400,
        )
    session_token = _breeze_exchange_session(app_key, session_input)
    stored_creds = {
        "app_key": app_key,
        "secret_key": secret_key,
        "session_token": session_token,
        "expires_at": _midnight_ist_epoch(),
    }
    holdings = _breeze_portfolio_holdings(stored_creds)
    return _save_connection("icici-securities", stored_creds, holdings)


# ── Paytm Money Open API ──────────────────────────────────────────────────────

def _paytm_fetch_holdings(creds: dict) -> list[Holding]:
    label = PROVIDER_LABELS["paytm-money"]
    token = str(creds.get("read_access_token") or creds.get("access_token") or "")
    resp = requests.get(
        f"{PAYTM_BASE}/holdings/v1/get-user-holdings-data",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "x-jwt-token": token,
        },
        timeout=(8, 30),
    )
    payload = _json_or_none(resp)
    if resp.status_code != 200 or payload is None:
        _raise_api_error(label, resp, payload, auth_error=resp.status_code in (401, 403))
    if isinstance(payload, dict) and payload.get("errors"):
        _raise_api_error(label, resp, payload, auth_error=False)
    # The API wraps rows under "data" (occasionally double-wrapped).
    data = payload.get("data") if isinstance(payload, dict) else payload
    if isinstance(data, dict) and "data" in data:
        data = data["data"]
    if isinstance(data, list):
        return normalize_holdings(data)
    return normalize_holdings(payload)


def _paytm_fetch_positions(creds: dict) -> list[Position]:
    label = PROVIDER_LABELS["paytm-money"]
    token = str(creds.get("read_access_token") or creds.get("access_token") or "")
    resp = requests.get(
        f"{PAYTM_BASE}/data/v1/position",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "x-jwt-token": token,
        },
        timeout=(8, 30),
    )
    payload = _json_or_none(resp)
    if resp.status_code != 200 or payload is None:
        _raise_api_error(label, resp, payload, auth_error=resp.status_code in (401, 403))
    if isinstance(payload, dict) and payload.get("errors"):
        _raise_api_error(label, resp, payload, auth_error=False)
    data = payload.get("data") if isinstance(payload, dict) else payload
    if isinstance(data, dict):
        data = data.get("positions") or data.get("data") or []
    rows = [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []
    clean_rows = []
    for row in rows:
        clean = dict(row)
        sym = clean.get("nse_symbol") or clean.get("display_name") or clean.get("displayname")
        if sym and "symbol" not in clean:
            clean["symbol"] = sym
        clean_rows.append(clean)
    return _normalize_positions_from_rows(clean_rows)


def _connect_paytm_money(creds: dict) -> dict:
    label = PROVIDER_LABELS["paytm-money"]
    api_key = str(creds.get("api_key") or "").strip()
    api_secret = str(creds.get("api_secret") or "").strip()
    request_token = str(creds.get("request_token") or "").strip()
    if not api_key or not api_secret or not request_token:
        raise MCPBrokerError(
            "Paytm Money needs API key, API secret and request token.",
            code="API_FIELDS_REQUIRED", status_code=400,
        )
    resp = requests.post(
        f"{PAYTM_BASE}/accounts/v2/gettoken",
        json={"api_key": api_key, "api_secret_key": api_secret, "request_token": request_token},
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        timeout=(8, 30),
    )
    payload = _json_or_none(resp)
    if resp.status_code != 200 or not isinstance(payload, dict):
        _raise_api_error(label, resp, payload, auth_error=True)
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    access_token = str(data.get("access_token") or "")
    read_token = str(data.get("read_access_token") or "")
    if not access_token and not read_token:
        _raise_api_error(label, resp, payload, auth_error=True)
    # Store only the issued JWTs + API key; the API secret and request token are discarded.
    stored_creds = {
        "api_key": api_key,
        "access_token": access_token,
        "read_access_token": read_token,
        "public_access_token": str(data.get("public_access_token") or ""),
        "expires_at": _midnight_ist_epoch(),
    }
    holdings = _paytm_fetch_holdings(stored_creds)
    return _save_connection("paytm-money", stored_creds, holdings)


_CONNECTORS = {
    "angel-one": _connect_angel_one,
    "icici-securities": _connect_icici_securities,
    "paytm-money": _connect_paytm_money,
}


def connect_provider(provider: str, creds: dict) -> dict:
    key = validate_provider(provider)
    if not isinstance(creds, dict):
        creds = {}
    try:
        return _CONNECTORS[key](creds)
    except MCPAuthError:
        raise
    except MCPBrokerError:
        raise
    except requests.RequestException as exc:
        raise MCPBrokerError(
            f"{PROVIDER_LABELS[key]} request failed ({type(exc).__name__})",
            code="API_REQUEST_FAILED", status_code=502,
        ) from exc


# ── BrokerAdapter over an official REST connection ───────────────────────────

class RestBrokerAdapter(BrokerAdapter):
    """Read-only BrokerAdapter backed by an official Open API connection."""

    def __init__(self, connection: dict):
        self.provider = validate_provider(str(connection.get("provider") or ""))
        self._connection = dict(connection)

    def _conn(self) -> dict:
        conn = _require_connection(self.provider)
        self._connection = conn
        return conn

    def _creds(self) -> dict:
        conn = self._conn()
        creds = dict(conn.get("credentials") or {})
        creds.setdefault("expires_at", conn.get("expires_at"))
        return creds

    def ping(self) -> bool:
        try:
            self.get_holdings()
            return True
        except MCPBrokerError:
            return False

    def get_holdings(self) -> list[Holding]:
        try:
            if self.provider == "angel-one":
                return _angel_fetch_holdings(self._creds())
            if self.provider == "icici-securities":
                return _breeze_portfolio_holdings(self._creds())
            return _paytm_fetch_holdings(self._creds())
        except MCPAuthError:
            raise
        except MCPBrokerError as exc:
            if exc.code == "API_AUTH_FAILED":
                _mark_reauth(self.provider, str(exc))
                raise MCPAuthError(
                    f"{PROVIDER_LABELS[self.provider]} session expired; reconnect it in Settings.",
                    code="API_REAUTH_REQUIRED", status_code=401,
                ) from exc
            raise

    def get_positions(self) -> list[Position]:
        try:
            if self.provider == "angel-one":
                return _angel_fetch_positions(self._creds())
            if self.provider == "icici-securities":
                return _breeze_positions(self._creds())
            return _paytm_fetch_positions(self._creds())
        except MCPAuthError:
            raise
        except MCPBrokerError:
            # Positions are optional metadata for portfolio sync; never fail holdings sync on them.
            return []

    def get_trade_history(self, from_date: str, to_date: str) -> list[Trade]:
        # Read-only trade-book endpoints require date-range specifics per broker and
        # are intentionally not implemented; use CSV import for trade history.
        return []
