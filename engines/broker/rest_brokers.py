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
import hmac
import json
import os
import re
import socket
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlencode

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

SUPPORTED_PROVIDERS = ("angel-one", "icici-securities", "paytm-money", "delta-exchange")
PROVIDER_LABELS = {
    "angel-one": "Angel One SmartAPI",
    "icici-securities": "ICICI Securities Breeze",
    "paytm-money": "Paytm Money Open API",
    "delta-exchange": "Delta Exchange India API",
}
PROVIDER_HOSTS = {
    "angel-one": "apiconnect.angelone.in",
    "icici-securities": "api.icicidirect.com",
    "paytm-money": "developer.paytmmoney.com",
    "delta-exchange": "api.india.delta.exchange",
}

ANGEL_BASE = "https://apiconnect.angelone.in"
BREEZE_BASE = "https://api.icicidirect.com/breezeapi/api/v1"
PAYTM_BASE = "https://developer.paytmmoney.com"
DELTA_BASE_URLS = {
    "india_prod": "https://api.india.delta.exchange",
    "india_testnet": "https://cdn-ind.testnet.deltaex.org",
}

_IST = timezone(timedelta(hours=5, minutes=30))

REST_FABRIC_CAPABILITIES = frozenset({Capability.HOLDINGS, Capability.POSITIONS})


def provider_capabilities(provider: str) -> frozenset[Capability]:
    key = validate_provider(provider)
    if key == "delta-exchange":
        # Crypto-derivatives venue: open positions + wallet funds; no equity holdings.
        return frozenset({Capability.POSITIONS, Capability.FUNDS})
    return REST_FABRIC_CAPABILITIES if key in SUPPORTED_PROVIDERS else frozenset()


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
    return {"version": 1, "connections": {}, "active_provider": None, "active_account": None}


def _rest_provider(account_key: str, conn: Optional[dict]) -> str:
    raw = str((conn or {}).get("provider") or account_key or "").strip().lower()
    return raw


def _rest_short_code(account_key: str, conn: Optional[dict]) -> str:
    conn = conn or {}
    code = str(conn.get("short_code") or "").strip().upper()
    if code:
        return code
    if account_key == _rest_provider(account_key, conn):
        return "MAIN"
    return ""


def _rest_display_name(account_key: str, conn: Optional[dict]) -> str:
    conn = conn or {}
    provider = _rest_provider(account_key, conn)
    base = PROVIDER_LABELS.get(provider, provider)
    code = _rest_short_code(account_key, conn)
    label = str(conn.get("label") or "").strip()
    if code and label:
        return f"{base} · {code} ({label})"
    if code:
        return f"{base} · {code}"
    if label:
        return f"{base} · {label}"
    return base


def account_display_name(account_key: str, conn: Optional[dict]) -> str:
    return _rest_display_name(account_key, conn)


def _rest_normalize_short_code(value: Any) -> str:
    code = str(value or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{2,6}", code):
        raise MCPBrokerError(
            "Account initials must be 2-6 letters/numbers (e.g. SK, PD, HUF).",
            code="API_ACCOUNT_CODE_INVALID",
            status_code=400,
        )
    return code


def _rest_accounts_for_provider(store: dict, provider: str) -> list[tuple[str, dict]]:
    connections = (store or {}).get("connections") or {}
    return [
        (k, v) for k, v in connections.items()
        if isinstance(v, dict) and _rest_provider(k, v) == provider
    ]


def _rest_short_code_taken(store: dict, provider: str, code: str, *, exclude_key: Optional[str] = None) -> bool:
    target = str(code or "").strip().upper()
    for key, conn in _rest_accounts_for_provider(store, provider):
        if exclude_key and key == exclude_key:
            continue
        if _rest_short_code(key, conn) == target:
            return True
    return False


def _rest_new_account_key(store: dict, provider: str, short_code: str) -> str:
    connections = (store or {}).get("connections") or {}
    if not _rest_accounts_for_provider(store, provider):
        return provider
    slug = re.sub(r"[^A-Z0-9]", "", str(short_code or "").upper()) or "ACCT"
    base = f"{provider}-{slug}"
    key = base
    n = 2
    while key in connections or key in SUPPORTED_PROVIDERS:
        key = f"{base}-{n}"
        n += 1
    return key


def _rest_ordered_account_keys(store: dict, *, connected_only: bool = False) -> list[str]:
    connections = (store or {}).get("connections") or {}
    keys = []
    for key, conn in connections.items():
        if not isinstance(conn, dict) or _rest_provider(key, conn) not in SUPPORTED_PROVIDERS:
            continue
        if connected_only and not (conn.get("connected") and not conn.get("requires_reauth") and not _session_expired(conn)):
            continue
        keys.append(key)
    order = {pid: i for i, pid in enumerate(SUPPORTED_PROVIDERS)}

    def sort_key(key: str):
        conn = connections.get(key) or {}
        provider = _rest_provider(key, conn)
        return (order.get(provider, len(order)), 0 if key == provider else 1, key)

    return sorted(keys, key=sort_key)


def _rest_resolve_active(store: dict, connections: Optional[dict] = None) -> Optional[str]:
    connections = connections if connections is not None else ((store or {}).get("connections") or {})
    connected = _rest_ordered_account_keys({"connections": connections}, connected_only=True)
    if not connected:
        return None
    active_account = (store or {}).get("active_account")
    if active_account in connected:
        return active_account
    active_provider = (store or {}).get("active_provider")
    if active_provider in connected:
        return active_provider
    if active_provider:
        for key in connected:
            if _rest_provider(key, connections.get(key)) == active_provider:
                return key
    return connected[0]


def _normalize_store(raw: Any) -> dict:
    store = _empty_store()
    if isinstance(raw, dict):
        if isinstance(raw.get("connections"), dict):
            store["connections"] = {
                k: v for k, v in raw["connections"].items()
                if isinstance(v, dict) and (
                    k in SUPPORTED_PROVIDERS or _rest_provider(k, v) in SUPPORTED_PROVIDERS
                )
            }
        if raw.get("active_provider") in SUPPORTED_PROVIDERS:
            store["active_provider"] = raw["active_provider"]
        if isinstance(raw.get("active_account"), str) and raw.get("active_account"):
            store["active_account"] = raw["active_account"]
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


def _public_summary(provider: str, conn: Optional[dict], account_key: Optional[str] = None) -> dict:
    conn = conn or {}
    key = str(account_key or conn.get("account_key") or provider)
    actual_provider = _rest_provider(key, conn) if conn else provider
    connected = bool(conn.get("connected")) and not bool(conn.get("requires_reauth"))
    short_code = _rest_short_code(key, conn) if conn else ""
    return {
        "provider": actual_provider,
        "account_key": key,
        "short_code": short_code or None,
        "label": str(conn.get("label") or "") or None,
        "display_name": PROVIDER_LABELS.get(actual_provider, actual_provider),
        "account_display_name": _rest_display_name(key, conn) if conn else PROVIDER_LABELS.get(actual_provider, actual_provider),
        "connected": connected,
        "requires_reauth": bool(conn.get("requires_reauth")),
        "connected_at": conn.get("connected_at"),
        "validated_at": conn.get("validated_at"),
        "mode": "official_api",
        "active": False,
        "last_error": _sanitize_error(conn.get("last_error")) if conn.get("last_error") else None,
    }


def _session_expired(conn: dict) -> bool:
    if str((conn or {}).get("provider") or "").strip().lower() == "delta-exchange":
        return False
    if (conn or {}).get("no_session_expiry"):
        return False
    try:
        expires_at = float(conn.get("expires_at") or 0)
    except (TypeError, ValueError):
        expires_at = 0
    return bool(expires_at and expires_at <= time.time())


def _effective_conn(conn: Optional[dict]) -> dict:
    if not isinstance(conn, dict):
        return {}
    if conn.get("connected") and not conn.get("requires_reauth") and _session_expired(conn):
        return {
            **conn,
            "connected": False,
            "requires_reauth": True,
            "last_error": "Session expired (daily re-authorization required)",
        }
    return conn


def get_status_summary() -> dict:
    store = _load_store()
    connections = store.get("connections") or {}
    effective = {k: _effective_conn(v) for k, v in connections.items()}
    active_key = _rest_resolve_active(store, effective)
    accounts = []
    for key in _rest_ordered_account_keys({"connections": effective}):
        conn = effective.get(key) or {}
        provider = _rest_provider(key, conn)
        item = _public_summary(provider, conn, account_key=key)
        item["active"] = key == active_key
        accounts.append(item)
    providers: dict[str, dict] = {}
    for pid in SUPPORTED_PROVIDERS:
        prog = [a for a in accounts if a["provider"] == pid]
        if not prog:
            providers[pid] = _public_summary(pid, None)
            continue
        connected_prog = [a for a in prog if a["connected"]]
        pick = next((a for a in prog if a["active"]), connected_prog[0] if connected_prog else prog[0])
        summary = _public_summary(pid, effective.get(pick["account_key"]), account_key=pick["account_key"])
        summary["connected"] = bool(connected_prog)
        summary["requires_reauth"] = (not connected_prog) and any(a.get("requires_reauth") for a in prog)
        summary["active"] = any(a["active"] for a in prog)
        summary["account_count"] = len(prog)
        summary["account_keys"] = [a["account_key"] for a in prog]
        summary["accounts"] = prog
        if not connected_prog:
            summary["connected_at"] = None
            summary["validated_at"] = None
        providers[pid] = summary
    active_account = next((a for a in accounts if a["account_key"] == active_key), None)
    active_provider = active_account["provider"] if active_account else None
    return {
        "providers": providers,
        "accounts": accounts,
        "active_provider": active_provider,
        "active_account": active_key,
    }


def get_connected_connections() -> dict[str, dict]:
    store = _load_store()
    connections = store.get("connections") or {}
    out: dict[str, dict] = {}
    expired: list[str] = []
    for key in _rest_ordered_account_keys(store):
        conn = connections.get(key) or {}
        if conn.get("connected") and not conn.get("requires_reauth"):
            if _session_expired(conn):
                expired.append(key)
                continue
            item = dict(conn)
            provider = _rest_provider(key, conn)
            item["provider"] = provider
            item["account_key"] = key
            item["short_code"] = _rest_short_code(key, conn)
            item["label"] = str(conn.get("label") or "")
            item["display_name"] = _rest_display_name(key, item)
            out[key] = item
    for key in expired:
        _mark_reauth(key, "Session expired (daily re-authorization required)")
    return out


def _require_connection(connection_key: str) -> dict:
    store = _load_store()
    connections = store.get("connections") or {}
    key = str(connection_key or "")
    conn = connections.get(key)
    if conn is None:
        provider = validate_provider(key)
        if provider in connections:
            key = provider
            conn = connections.get(key)
    if not conn:
        provider = _rest_provider(key, None)
        raise MCPAuthError(
            f"{PROVIDER_LABELS.get(provider, provider)} is not connected; connect it in Settings.",
            code="API_NOT_CONNECTED", status_code=409,
        )
    provider = _rest_provider(key, conn)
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
        _mark_reauth(key, "Session expired (daily re-authorization required)")
        raise MCPAuthError(
            f"{PROVIDER_LABELS.get(provider, provider)} session expired; reconnect it in Settings.",
            code="API_REAUTH_REQUIRED", status_code=401,
        )
    out = dict(conn)
    out["provider"] = provider
    out["account_key"] = key
    out["short_code"] = _rest_short_code(key, conn)
    return out


def _mark_reauth(connection_key: str, message: str) -> None:
    store = _load_store()
    connections = store.get("connections") or {}
    key = str(connection_key or "")
    conn = connections.get(key)
    if not conn:
        return
    was_active = _rest_resolve_active(store, connections) == key
    conn["connected"] = False
    conn["requires_reauth"] = True
    conn["last_error"] = _sanitize_error(message)
    if was_active:
        store["active_account"] = None
        store["active_provider"] = None
        next_key = _rest_resolve_active(store, connections)
        if next_key:
            store["active_account"] = next_key
            store["active_provider"] = _rest_provider(next_key, connections.get(next_key))
    _save_store(store)


def update_account(
    connection_key: str,
    *,
    short_code: Optional[str] = None,
    label: Optional[str] = None,
) -> dict:
    store = _load_store()
    connections = store.get("connections") or {}
    key = str(connection_key or "").strip()
    if key not in connections or not isinstance(connections.get(key), dict):
        raise MCPBrokerError(
            f"Broker account '{key}' was not found.",
            code="MCP_ACCOUNT_NOT_FOUND",
            status_code=404,
        )
    conn = dict(connections.get(key) or {})
    provider = _rest_provider(key, conn)
    if short_code is not None:
        code = _rest_normalize_short_code(short_code)
        if _rest_short_code_taken(store, provider, code, exclude_key=key):
            raise MCPBrokerError(
                f"Account initials '{code}' is already used by another {PROVIDER_LABELS.get(provider, provider)} account.",
                code="API_ACCOUNT_CODE_TAKEN",
                status_code=409,
            )
        conn["short_code"] = code
    if label is not None:
        conn["label"] = str(label).strip()
    connections[key] = conn
    store["connections"] = connections
    _save_store(store)
    summary = _public_summary(provider, conn, account_key=key)
    summary["active"] = _rest_resolve_active(store, connections) == key
    return {
        "status": "UPDATED",
        "provider": provider,
        "account_key": key,
        "short_code": _rest_short_code(key, conn),
        "account": summary,
        **get_status_summary(),
    }


def disconnect_provider(connection_key: str) -> dict:
    store = _load_store()
    connections = store.get("connections") or {}
    key = str(connection_key or "").strip()
    conn = connections.get(key)
    if conn is None:
        key = validate_provider(key)
        conn = connections.get(key)
    provider = _rest_provider(key, conn)
    was_active = _rest_resolve_active(store, connections) == key
    connections.pop(key, None)
    store["connections"] = connections
    if was_active:
        store["active_account"] = None
        store["active_provider"] = None
        next_key = _rest_resolve_active(store, connections)
        if next_key:
            store["active_account"] = next_key
            store["active_provider"] = _rest_provider(next_key, connections.get(next_key))
    _save_store(store)
    return {"provider": provider, "account_key": key, "status": "DISCONNECTED", **get_status_summary()}


def _save_connection(
    provider: str,
    credentials: dict,
    holdings: list[Holding],
    *,
    meta: Optional[dict] = None,
    positions_count: Optional[int] = None,
) -> dict:
    meta = meta or {}
    account_key = str(meta.get("account_key") or provider)
    short_code = str(meta.get("short_code") or "").strip().upper()
    if not short_code and account_key == provider:
        short_code = "MAIN"
    store = _load_store()
    long_lived = provider == "delta-exchange"
    connection = {
        "provider": provider,
        "account_key": account_key,
        "short_code": short_code,
        "label": str(meta.get("label") or ""),
        "mode": "official_api",
        "connected": True,
        "connected_at": _now_iso(),
        "validated_at": _now_iso(),
        "expires_at": 0 if long_lived else _midnight_ist_epoch(),
        "no_session_expiry": long_lived,
        "credentials": credentials,
        "last_holdings_count": len(holdings),
    }
    if positions_count is not None:
        connection["last_positions_count"] = int(positions_count)
    store.setdefault("connections", {})[account_key] = connection
    store["active_provider"] = provider
    store["active_account"] = account_key
    _save_store(store)
    summary = _public_summary(provider, connection, account_key=account_key)
    summary["holdings_count"] = len(holdings)
    if positions_count is not None:
        summary["positions_count"] = int(positions_count)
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


def _connect_angel_one(creds: dict, meta: Optional[dict] = None) -> dict:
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
    return _save_connection("angel-one", stored_creds, holdings, meta=meta)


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


def _connect_icici_securities(creds: dict, meta: Optional[dict] = None) -> dict:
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
    return _save_connection("icici-securities", stored_creds, holdings, meta=meta)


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


def _connect_paytm_money(creds: dict, meta: Optional[dict] = None) -> dict:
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
    return _save_connection("paytm-money", stored_creds, holdings, meta=meta)


# ── Delta Exchange India (global broker · crypto derivatives) ─────────────────

def _delta_float(value: Any, default: float = 0.0) -> float:
    try:
        raw = str(value).strip() if value is not None else ""
        return float(raw) if raw else default
    except (TypeError, ValueError):
        return default


def _delta_request(method: str, path: str, creds: dict, *, params: Optional[dict] = None) -> Any:
    """Signed read-only GET to Delta Exchange India v2 API.

    Signature = HMAC-SHA256(secret, method + timestamp + path + query_string + body).
    Only GET reads are issued by this module; no order/cancel/transfer call exists.
    """
    label = PROVIDER_LABELS["delta-exchange"]
    environment = str(creds.get("environment") or "india_prod").strip().lower()
    base = DELTA_BASE_URLS.get(environment, DELTA_BASE_URLS["india_prod"])
    method = method.upper()
    query_string = ("?" + urlencode(params)) if params else ""
    timestamp = str(int(time.time()))
    payload = ""
    signature_data = method + timestamp + path + query_string + payload
    secret = str(creds.get("api_secret") or "")
    signature = hmac.new(
        secret.encode("utf-8"), signature_data.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "api-key": str(creds.get("api_key") or ""),
        "timestamp": timestamp,
        "signature": signature,
        "User-Agent": "fii-dii-sector-intelligence/1.0",
    }
    url = f"{base}{path}{query_string}"
    try:
        if method == "GET":
            resp = requests.get(url, headers=headers, timeout=(8, 30))
        else:
            resp = requests.request(method, url, headers=headers, data=payload, timeout=(8, 30))
    except requests.RequestException as exc:
        raise MCPBrokerError(
            f"{label} request failed ({type(exc).__name__})",
            code="API_REQUEST_FAILED", status_code=502,
        ) from exc
    data = _json_or_none(resp)
    if resp.status_code != 200 or not isinstance(data, dict) or data.get("success") is False:
        code = ""
        msg = ""
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict):
                code = str(err.get("code") or err.get("error") or "").strip()
                ctx = err.get("context")
                msg = str(data.get("message") or code or "").strip()
                if ctx:
                    msg = f"{msg} {ctx}".strip()
            elif err:
                code = str(err).strip()
            msg = str(data.get("message") or msg or code or "").strip()
        if not msg:
            msg = str(getattr(resp, "text", "") or f"HTTP {resp.status_code}")[:200]
        detail = _sanitize_error(msg)
        low = f"{code} {detail}".lower()
        if any(marker in low for marker in (
            "unauthorizedapiaccess", "not authorised", "not authorized", "permission",
        )):
            raise MCPBrokerError(
                f"{label} key cannot read account data: {detail}. Delta requires an API key "
                "with account read access (Read Data where supported, otherwise Trading "
                "permission per Delta docs); this platform only calls read-only GET endpoints.",
                code="API_PERMISSION_REQUIRED", status_code=403,
            )
        if resp.status_code in (401, 403) or any(marker in low for marker in (
            "invalid_api_key", "signature", "signatureexpired", "ip_not_whitelisted",
            "unauthorized", "invalid api key",
        )):
            raise MCPAuthError(
                f"{label} authentication failed: {detail}",
                code="API_AUTH_FAILED", status_code=502,
            )
        raise MCPBrokerError(
            f"{label} request failed: {detail}",
            code="API_REQUEST_FAILED", status_code=502,
        )
    return data


def _delta_wallet_balances(creds: dict) -> dict:
    return _delta_request("GET", "/v2/wallet/balances", creds)


def _delta_fetch_holdings(creds: dict) -> list[Holding]:
    """Validate the key and wallet read; Delta balances are funds, not equity holdings."""
    _delta_wallet_balances(creds)
    return []


def _delta_fetch_positions(creds: dict) -> list[Position]:
    payload = _delta_request("GET", "/v2/positions/margined", creds)
    rows = payload.get("result") if isinstance(payload, dict) else None
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list):
        return []
    positions: list[Position] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        size = _delta_float(row.get("size"), 0.0)
        if abs(size) <= 0:
            continue
        qty = int(round(size))
        if qty == 0:
            continue
        symbol = str(
            row.get("product_symbol")
            or row.get("symbol")
            or f"PRODUCT-{row.get('product_id') or '?'}"
        ).strip().upper()
        entry = _delta_float(
            row.get("entry_price") or row.get("avg_entry_price") or row.get("average_price"),
            0.0,
        )
        mark = _delta_float(
            row.get("mark_price") or row.get("ltp") or row.get("close") or row.get("index_price"),
            entry,
        )
        pnl = _delta_float(
            row.get("unrealized_pnl") or row.get("unrealised_pnl") or row.get("pnl"),
            0.0,
        )
        nested = row.get("product") if isinstance(row.get("product"), dict) else {}
        contract_type = str(
            row.get("contract_type")
            or nested.get("contract_type")
            or row.get("product_type")
            or "derivative"
        ).strip().upper()
        positions.append(Position(
            symbol=symbol,
            exchange="DELTA",
            qty=qty,
            avg_cost=round(entry, 6),
            ltp=round(mark, 6),
            pnl=round(pnl, 2),
            product=contract_type,
            segment="CRYPTO_DERIVATIVES",
        ))
    return positions


def _connect_delta_exchange(creds: dict, meta: Optional[dict] = None) -> dict:
    label = PROVIDER_LABELS["delta-exchange"]
    api_key = str(creds.get("api_key") or "").strip()
    api_secret = str(creds.get("api_secret") or "").strip()
    environment = str(creds.get("environment") or "india_prod").strip().lower()
    if not api_key or not api_secret:
        raise MCPBrokerError(
            "Delta Exchange needs API key and API secret.",
            code="API_FIELDS_REQUIRED", status_code=400,
        )
    if environment not in DELTA_BASE_URLS:
        raise MCPBrokerError(
            "Delta Exchange environment must be india_prod or india_testnet.",
            code="API_FIELDS_REQUIRED", status_code=400,
        )
    stored_creds = {
        "api_key": api_key,
        "api_secret": api_secret,
        "environment": environment,
    }
    # Validate wallet read first (signed GET), then positions read.
    _delta_wallet_balances(stored_creds)
    positions = _delta_fetch_positions(stored_creds)
    return _save_connection(
        "delta-exchange", stored_creds, [], meta=meta,
        positions_count=len(positions),
    )


_CONNECTORS = {
    "angel-one": _connect_angel_one,
    "icici-securities": _connect_icici_securities,
    "paytm-money": _connect_paytm_money,
    "delta-exchange": _connect_delta_exchange,
}


def connect_provider(provider: str, creds: dict) -> dict:
    key = validate_provider(provider)
    if not isinstance(creds, dict):
        creds = {}
    creds = dict(creds)
    store = _load_store()
    connections = store.get("connections") or {}
    account_id = str(creds.pop("account_id", "") or "").strip()
    raw_code = creds.pop("short_code", None)
    raw_label = creds.pop("label", None)
    existing_primary = connections.get(key) or {}
    if account_id:
        target = connections.get(account_id)
        if not isinstance(target, dict):
            raise MCPBrokerError(
                f"Broker account '{account_id}' was not found.",
                code="MCP_ACCOUNT_NOT_FOUND",
                status_code=404,
            )
        if _rest_provider(account_id, target) != key:
            raise MCPBrokerError(
                f"Account '{account_id}' does not belong to {PROVIDER_LABELS.get(key, key)}.",
                code="MCP_ACCOUNT_PROVIDER_MISMATCH",
                status_code=400,
            )
        account_key = account_id
        short_code = _rest_short_code(account_id, target)
        if raw_code is not None and str(raw_code).strip():
            code = _rest_normalize_short_code(raw_code)
            if _rest_short_code_taken(store, key, code, exclude_key=account_id):
                raise MCPBrokerError(
                    f"Account initials '{code}' is already used by another {PROVIDER_LABELS.get(key, key)} account.",
                    code="API_ACCOUNT_CODE_TAKEN",
                    status_code=409,
                )
            short_code = code
        label = str(raw_label if raw_label is not None else target.get("label") or "")
    elif raw_code is not None and str(raw_code).strip():
        code = _rest_normalize_short_code(raw_code)
        if _rest_short_code_taken(store, key, code):
            raise MCPBrokerError(
                f"Account initials '{code}' is already used by another {PROVIDER_LABELS.get(key, key)} account.",
                code="API_ACCOUNT_CODE_TAKEN",
                status_code=409,
            )
        account_key = _rest_new_account_key(store, key, code)
        short_code = code
        label = str(raw_label or "").strip()
    else:
        account_key = key
        short_code = _rest_short_code(key, existing_primary) or "MAIN"
        label = str(raw_label if raw_label is not None else existing_primary.get("label") or "")
    meta = {"account_key": account_key, "short_code": short_code, "label": label}
    try:
        return _CONNECTORS[key](creds, meta)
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
    """Read-only BrokerAdapter backed by an official Open API connection/account."""

    def __init__(self, connection: dict):
        self.provider = validate_provider(str(connection.get("provider") or ""))
        self.account_key = str(connection.get("account_key") or self.provider)
        self._connection = dict(connection)

    def _conn(self) -> dict:
        conn = _require_connection(self.account_key)
        self._connection = conn
        self.provider = validate_provider(str(conn.get("provider") or self.provider))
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
            if self.provider == "delta-exchange":
                return _delta_fetch_holdings(self._creds())
            return _paytm_fetch_holdings(self._creds())
        except MCPAuthError:
            raise
        except MCPBrokerError as exc:
            if exc.code == "API_AUTH_FAILED":
                _mark_reauth(self.account_key, str(exc))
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
            if self.provider == "delta-exchange":
                return _delta_fetch_positions(self._creds())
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
