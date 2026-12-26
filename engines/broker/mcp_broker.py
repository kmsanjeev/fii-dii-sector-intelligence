"""Read-only broker MCP connections for Dhan, HDFC Sky and Zerodha Kite.

Three official broker-hosted MCP servers are supported:

- Dhan MCP (https://mcp.dhan.co/mcp): OAuth 2.1 authorization-code + PKCE with
  dynamic client registration. Tokens are stored encrypted locally and
  refreshed when near expiry. Its read tools are action/payload based
  (``portfolio_agent_tool`` action ``holdings`` etc.) and return formatted
  text, which is parsed into Holdings/Trades; holdings LTP is enriched from the
  local NSE price cache because Dhan's holdings text omits LTP/P&L.
- Zerodha Kite MCP (https://mcp.kite.trade/mcp): official hosted Kite MCP
  using OAuth 2.1 authorization-code + PKCE with dynamic client registration.
  Grants last up to seven days and there is no OAuth refresh grant, so an
  expired grant requires signing in again.
- HDFC Sky MCP (https://api.hdfcsky.com/mcp): the server has no transport auth;
  its ``Login`` tool returns an HDFC Sky Open API login URL (client-id /
  mobile/email + 2FA). After browser login, the same MCP session id becomes
  authenticated. The session id is stored encrypted locally.

Security / scope guardrails:
- Read-only tool allowlist only. Dhan ``trading_agent_tool`` / ``alerts_agent_tool``,
  HDFC Sky ``createPriceAlert`` and Zerodha Kite ``alerts``/``open_kite_view``
  are never exposed; Kite tool modes are guarded as well (``orders`` refuses
  place/modify/cancel; ``gtt`` allows ``list`` only; ``session`` allows
  ``status`` only). HDFC ``Login`` is used only during the connect flow. No
  order placement calls exist in this module.
- Credentials/tokens/session ids/login URLs live only in the encrypted file
  ``data/portfolio/broker_mcp_auth.json`` (same Fernet key as broker auth) and
  are never logged or returned by status APIs.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from engines.common import config as cfg
from engines.common.logger import get_logger
from engines.broker.base import BrokerAdapter, Holding, Position, Trade
from engines.providers.fabric import Capability

logger = get_logger(__name__)

# ── Provider endpoints / constants ────────────────────────────────────────────

DHAN_MCP_URL = "https://mcp.dhan.co/mcp"
DHAN_OAUTH_AUTHORIZE = "https://mcp.dhan.co/authorize"
DHAN_OAUTH_TOKEN = "https://mcp.dhan.co/token"
DHAN_OAUTH_REGISTER = "https://mcp.dhan.co/register"

KITE_MCP_URL = "https://mcp.kite.trade/mcp"
KITE_OAUTH_AUTHORIZE = "https://mcp.kite.trade/authorize"
KITE_OAUTH_TOKEN = "https://mcp.kite.trade/token"
KITE_OAUTH_REGISTER = "https://mcp.kite.trade/register"

HDFC_MCP_URL = "https://api.hdfcsky.com/mcp"
# Same User-Agent the official HDFC Sky MCP plugin sends.
HDFC_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36"
)
HDFC_LOGIN_URL_RE = re.compile(r"https://developer\.hdfcsky\.com/oapi/v1/login\?[^\s,\"']+")

# Groww MCP (OAuth 2.1 + PKCE; auth server https://api.groww.in). Groww's
# registration endpoint issues a shared client whose registered redirect is the
# documented local mcp-remote callback http://localhost:52155/oauth/callback.
GROWW_MCP_URL = "https://mcp.groww.in/mcp"
GROWW_OAUTH_AUTHORIZE = "https://groww.in/oauth/authorize"
GROWW_OAUTH_TOKEN = "https://api.groww.in/oauth2/v1/token"
GROWW_OAUTH_REGISTER = "https://api.groww.in/oauth2/v1/register"
GROWW_LOCAL_CALLBACK_PORT = 52155
GROWW_LOCAL_REDIRECT_URI = f"http://localhost:{GROWW_LOCAL_CALLBACK_PORT}/oauth/callback"

# Upstox official hosted MCP (read-only by design; daily re-authorization).
UPSTOX_MCP_URL = "https://mcp.upstox.com/mcp"
UPSTOX_OAUTH_AUTHORIZE = "https://mcp.upstox.com/authorize"
UPSTOX_OAUTH_TOKEN = "https://mcp.upstox.com/token"
UPSTOX_OAUTH_REGISTER = "https://mcp.upstox.com/register"

# INDmoney official hosted MCP (read-only by design; OAuth at mcp.indmoney.com).
INDMONEY_MCP_URL = "https://mcp.indmoney.com/mcp"
INDMONEY_OAUTH_AUTHORIZE = "https://mcp.indmoney.com/authorize"
INDMONEY_OAUTH_TOKEN = "https://mcp.indmoney.com/token"
INDMONEY_OAUTH_REGISTER = "https://mcp.indmoney.com/register"

# Kotak Neo official hosted MCP (read-only tools; UCC + QR web login).
KOTAK_MCP_URL = "https://neo.kotaksecurities.com/mcp-server/mcp"

# Motilal Oswal official hosted MCP (mosl-openapi-mcp-server; login link).
MOSL_MCP_URL = "https://mcp.motilaloswal.com/mcp/"

MCP_PROTOCOL_VERSION = "2025-03-26"
MCP_HTTP_TIMEOUT_S = 45
PENDING_TTL_S = 15 * 60
TOKEN_REFRESH_MARGIN_S = 90

SUPPORTED_PROVIDERS = (
    "dhan", "hdfc-sky", "zerodha-kite",
    "groww", "upstox", "indmoney", "kotak-neo", "motilal-oswal",
)
PROVIDER_LABELS = {
    "dhan": "Dhan MCP",
    "hdfc-sky": "HDFC Sky MCP",
    "zerodha-kite": "Zerodha Kite MCP",
    "groww": "Groww MCP",
    "upstox": "Upstox MCP",
    "indmoney": "INDmoney MCP",
    "kotak-neo": "Kotak Neo MCP",
    "motilal-oswal": "Motilal Oswal MCP",
}
LOGIN_LINK_PROVIDERS = ("hdfc-sky", "kotak-neo", "motilal-oswal")

# OAuth 2.1 (PKCE + dynamic client registration) configuration for the
# authorization-code providers. Redirect URI is ``<public base>/api/broker/mcp/
# <provider>/callback``.
OAUTH_PROVIDERS: dict[str, dict] = {
    "dhan": {
        "label": "Dhan",
        "mcp_url": DHAN_MCP_URL,
        "authorize_url": DHAN_OAUTH_AUTHORIZE,
        "token_url": DHAN_OAUTH_TOKEN,
        "register_url": DHAN_OAUTH_REGISTER,
        "scope": None,
        "registration_payload": {
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
        "supports_refresh": True,
        "expires_in_default": 3600,
        # Dhan's dynamic client registrations are server-side and expire/invalidate
        # (a cached client_id older than ~a day returns {"error":"invalid_client"}
        # at /authorize). Register a fresh client for every connect attempt.
        "ephemeral_client": True,
        "connect_message": "Open the Dhan OAuth page, finish login/consent, then return here.",
    },
    "zerodha-kite": {
        "label": "Zerodha Kite",
        "mcp_url": KITE_MCP_URL,
        "authorize_url": KITE_OAUTH_AUTHORIZE,
        "token_url": KITE_OAUTH_TOKEN,
        "register_url": KITE_OAUTH_REGISTER,
        "scope": "default",
        "registration_payload": {},
        "supports_refresh": False,
        "expires_in_default": 3600,
        "connect_message": "Open the Zerodha Kite OAuth page, finish consent and Kite login, then return here.",
    },
    "groww": {
        "label": "Groww",
        "mcp_url": GROWW_MCP_URL,
        "authorize_url": GROWW_OAUTH_AUTHORIZE,
        "token_url": GROWW_OAUTH_TOKEN,
        "register_url": GROWW_OAUTH_REGISTER,
        "scope": None,
        "registration_payload": {
            "grant_types": ["authorization_code"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "client_secret_basic",
        },
        "token_auth": "client_secret_basic",
        "supports_refresh": False,
        "expires_in_default": 86400,
        "local_callback": True,
        "connect_message": (
            "Open the Groww OAuth page, finish login/consent, then return here. "
            "Groww redirects to the local callback on port 52155; the session lasts about a day."
        ),
    },
    "upstox": {
        "label": "Upstox",
        "mcp_url": UPSTOX_MCP_URL,
        "authorize_url": UPSTOX_OAUTH_AUTHORIZE,
        "token_url": UPSTOX_OAUTH_TOKEN,
        "register_url": UPSTOX_OAUTH_REGISTER,
        "scope": None,
        "registration_payload": {
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
        "token_auth": "none",
        "supports_refresh": True,
        "expires_in_default": 86400,
        "connect_message": (
            "Open the Upstox OAuth page, finish login/consent, then return here. "
            "Upstox MCP is read-only and requires daily re-authorization."
        ),
    },
    "indmoney": {
        "label": "INDmoney",
        "mcp_url": INDMONEY_MCP_URL,
        "authorize_url": INDMONEY_OAUTH_AUTHORIZE,
        "token_url": INDMONEY_OAUTH_TOKEN,
        "register_url": INDMONEY_OAUTH_REGISTER,
        "scope": "portfolio:read",
        "registration_payload": {
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "client_secret_post",
        },
        "token_auth": "client_secret_post",
        "supports_refresh": True,
        "expires_in_default": 3600,
        "connect_message": (
            "Open the INDmoney OAuth page, finish sign-in/consent (mobile + OTP + MPIN), "
            "then return here. INDmoney MCP is read-only."
        ),
    },
}

# Dhan MCP read-only tools (trading_agent_tool and alerts_agent_tool are
# intentionally excluded: they can place/modify/cancel orders or create alerts
# that place orders).
DHAN_READ_ONLY_TOOLS = frozenset({
    "portfolio_agent_tool",
    "orderbook_agent_tool",
    "tradebook_agent_tool",
    "margin_agent_tool",
    "market_data_agent_tool",
    "historical_data_agent_tool",
    "search_agent_tool",
})
DHAN_BLOCKED_TOOLS = frozenset({"trading_agent_tool", "alerts_agent_tool"})
# Dhan's "agent" tools are action/payload based (not natural-language): the
# tool schema requires ``action`` with a JSON-string ``payload``. Read-only
# actions are enforced per tool as a second guard behind the tool allowlist.
DHAN_ALLOWED_ACTIONS: dict[str, frozenset[str]] = {
    "portfolio_agent_tool": frozenset({"holdings", "positions", "funds", "trades"}),
    "orderbook_agent_tool": frozenset({"list", "get", "super_list"}),
    "tradebook_agent_tool": frozenset({"list", "by_order"}),
    "margin_agent_tool": frozenset({"single", "multi"}),
}

# HDFC Sky MCP read-only tools. "Login" is only used internally while starting
# a connection; "createPriceAlert" is mutating and blocked.
HDFC_READ_ONLY_TOOLS = frozenset({
    "fetchHoldings", "fetchPositions", "fetchOrders", "fetchMargin", "fetchLTP",
    "getCandleData", "search", "fetchPopularStocks", "fetchPriceAlerts",
    "getQuantScore", "getResearchAddedToday", "getResearchCallDetails",
    "getResearchCategory", "getResearchClosedCalls", "getResearchOpenCalls",
    "getResearchOverview",
})
HDFC_BLOCKED_TOOLS = frozenset({"createPriceAlert"})

# Zerodha Kite MCP (v0.4.0) groups operations into tools with a ``mode``
# argument. Both the tool AND the mode must be read-only: "orders" allows only
# list/history/trades/all_trades, "gtt" allows only list, "session" allows only
# status. "alerts" (can create alert-to-order baskets) and the UI view launcher
# are blocked entirely.
KITE_ALLOWED_TOOL_MODES: dict[str, frozenset[str]] = {
    "portfolio": frozenset({"profile", "margins", "holdings", "positions"}),
    "orders": frozenset({"list", "history", "trades", "all_trades"}),
    "gtt": frozenset({"list"}),
    "market": frozenset({"quote", "ltp", "ohlc", "historical", "search", "option_chain"}),
    "mutual_funds": frozenset({"holdings"}),
    "session": frozenset({"status"}),
    "help": frozenset(),
}
KITE_READ_ONLY_TOOLS = frozenset(KITE_ALLOWED_TOOL_MODES)
KITE_BLOCKED_TOOLS = frozenset({"alerts", "open_kite_view"})
KITE_BLOCKED_MODES: dict[str, frozenset[str]] = {
    "orders": frozenset({"place", "modify", "cancel", "approval_status", "permissions"}),
    "gtt": frozenset({"place", "modify", "delete"}),
    "session": frozenset({"logout"}),
}

# Kotak Neo MCP read-only tools. Login/validate tools are used internally while
# connecting and are not exposed as data tools; the server has no order tools.
KOTAK_READ_ONLY_TOOLS = frozenset({
    "get_holdings", "get_positions", "get_limits", "get_margin", "get_quote",
    "get_order_book", "get_trade_book", "get_order_history", "search_instrument",
    "get_research",
})
KOTAK_BLOCKED_TOOLS = frozenset({"get_logout"})

# Motilal Oswal MCP (mosl-openapi-mcp-server). Strict read-only allowlist:
# order placement/modification/cancellation and position conversion are blocked.
MOSL_READ_ONLY_TOOLS = frozenset({
    "mosl_get_profile", "mosl_get_orderbook", "mosl_get_tradebook",
    "mosl_get_holdings", "mosl_get_positions", "mosl_get_ltp",
    "mosl_search_scrips", "mosl_get_position_detail", "mosl_get_order_detail",
    "mosl_get_trade_detail", "mosl_get_dpr_values", "mosl_get_dpr_csv",
    "mosl_get_eod_data", "mosl_get_eod_csv", "mosl_get_index_data",
    "mosl_get_index_data_csv", "mosl_get_index_ltp", "mosl_get_scrip_master_csv",
    "mosl_get_scripcode", "mosl_get_margin_summary", "mosl_get_margin_detail",
})
MOSL_BLOCKED_TOOLS = frozenset({
    "mosl_place_order", "mosl_modify_order", "mosl_cancel_order",
    "mosl_position_conversion", "mosl_logout",
})

# Dynamic read-only discovery for OAuth MCP servers whose tool names are only
# visible after authorization (Groww / Upstox / INDmoney). Only tools whose
# names match a read-only portfolio pattern and contain no mutating verb may be
# called; auth/order/alert/GTT tools never pass this guard.
_READ_TOOL_MUTATING_RE = re.compile(
    r"(?:place|modify|cancel|delete|create|update|exit|square|convert|buy|sell|"
    r"gtt|alert|invest|pause|redeem|add_|remove_|watchlist|logout|login|subscribe|"
    r"transfer|withdraw|redeem|switch|start_|stop_)",
    re.I,
)
_HOLDINGS_TOOL_RE = re.compile(r"holdings?", re.I)
_POSITIONS_TOOL_RE = re.compile(r"positions?", re.I)
_TRADES_TOOL_RE = re.compile(r"(?:trades?|trade_?book|order_?history|orders?$)", re.I)

DYNAMIC_OAUTH_PROVIDERS = ("groww", "upstox", "indmoney")

# Exact market-data read tools verified/documented for dynamic OAuth MCPs.
# Only INDmoney currently exposes an official OHLC candle tool; tools outside
# this allowlist never fall through the generic holdings/positions regexes.
DYNAMIC_MARKET_READ_TOOLS: dict[str, frozenset[str]] = {
    "indmoney": frozenset({"get_indian_stocks_ohlc", "lookup_ind_keys"}),
}

DHAN_MCP_FABRIC_CAPABILITIES = frozenset({
    Capability.HOLDINGS, Capability.POSITIONS, Capability.FUNDS,
    Capability.TRADES, Capability.ORDER_HISTORY,
})
HDFC_MCP_FABRIC_CAPABILITIES = frozenset({
    Capability.HOLDINGS, Capability.POSITIONS, Capability.FUNDS,
    Capability.ORDER_HISTORY,
})
KITE_MCP_FABRIC_CAPABILITIES = frozenset({
    Capability.HOLDINGS, Capability.POSITIONS, Capability.FUNDS,
    Capability.TRADES, Capability.ORDER_HISTORY,
})
GROWW_MCP_FABRIC_CAPABILITIES = frozenset({
    Capability.HOLDINGS, Capability.POSITIONS,
})
UPSTOX_MCP_FABRIC_CAPABILITIES = frozenset({
    Capability.HOLDINGS, Capability.POSITIONS, Capability.FUNDS,
    Capability.ORDER_HISTORY,
})
INDMONEY_MCP_FABRIC_CAPABILITIES = frozenset({
    Capability.HOLDINGS, Capability.POSITIONS,
})
KOTAK_MCP_FABRIC_CAPABILITIES = frozenset({
    Capability.HOLDINGS, Capability.POSITIONS, Capability.FUNDS,
    Capability.ORDER_HISTORY,
})
MOSL_MCP_FABRIC_CAPABILITIES = frozenset({
    Capability.HOLDINGS, Capability.POSITIONS, Capability.FUNDS,
    Capability.TRADES, Capability.ORDER_HISTORY,
})


# ── Errors ────────────────────────────────────────────────────────────────────

class MCPBrokerError(RuntimeError):
    def __init__(self, message: str, *, code: str = "MCP_BROKER_ERROR", status_code: int = 502):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class MCPAuthError(MCPBrokerError):
    def __init__(self, message: str, *, code: str = "MCP_AUTH_REQUIRED", status_code: int = 401):
        super().__init__(message, code=code, status_code=status_code)


# ── Small helpers ─────────────────────────────────────────────────────────────

def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _public_base_url() -> str:
    return os.getenv("VEDA_PUBLIC_BASE_URL", cfg.VEDA_PUBLIC_BASE_URL).rstrip("/")


def get_frontend_url() -> str:
    return os.getenv("VEDA_FRONTEND_URL", cfg.VEDA_FRONTEND_URL).rstrip("/")


def oauth_redirect_uri(provider: str) -> str:
    return f"{_public_base_url()}/api/broker/mcp/{provider}/callback"


def dhan_redirect_uri() -> str:
    return oauth_redirect_uri("dhan")


def _sanitize_error(text: Any, limit: int = 200) -> str:
    value = str(text or "")
    value = re.sub(r"https?://[^\s\"']+", "<url>", value)
    value = re.sub(r"(?i)(bearer|token|secret|api_key)=?[A-Za-z0-9_\-\.]+", "<redacted>", value)
    return " ".join(value.split())[:limit]


def allowed_tools(provider: str) -> frozenset[str]:
    if provider == "dhan":
        return DHAN_READ_ONLY_TOOLS
    if provider == "hdfc-sky":
        return HDFC_READ_ONLY_TOOLS
    if provider == "zerodha-kite":
        return KITE_READ_ONLY_TOOLS
    if provider == "kotak-neo":
        return KOTAK_READ_ONLY_TOOLS
    if provider == "motilal-oswal":
        return MOSL_READ_ONLY_TOOLS
    return frozenset()


def provider_capabilities(provider: str) -> frozenset[Capability]:
    if provider == "dhan":
        return DHAN_MCP_FABRIC_CAPABILITIES
    if provider == "hdfc-sky":
        return HDFC_MCP_FABRIC_CAPABILITIES
    if provider == "zerodha-kite":
        return KITE_MCP_FABRIC_CAPABILITIES
    if provider == "groww":
        return GROWW_MCP_FABRIC_CAPABILITIES
    if provider == "upstox":
        return UPSTOX_MCP_FABRIC_CAPABILITIES
    if provider == "indmoney":
        return INDMONEY_MCP_FABRIC_CAPABILITIES
    if provider == "kotak-neo":
        return KOTAK_MCP_FABRIC_CAPABILITIES
    if provider == "motilal-oswal":
        return MOSL_MCP_FABRIC_CAPABILITIES
    return frozenset()


def is_allowed_read_tool(provider: str, tool: str) -> bool:
    """True only for read-only data tools of a supported broker MCP."""
    name = str(tool or "").strip()
    if not name:
        return False
    if provider in DYNAMIC_OAUTH_PROVIDERS:
        if _READ_TOOL_MUTATING_RE.search(name):
            return False
        if name in DYNAMIC_MARKET_READ_TOOLS.get(provider, frozenset()):
            return True
        return bool(
            _HOLDINGS_TOOL_RE.search(name)
            or _POSITIONS_TOOL_RE.search(name)
            or _TRADES_TOOL_RE.search(name)
            or re.search(r"(?:funds?|margins?|profile|watchlist$|portfolio_summary|networth)", name, re.I)
        )
    if provider == "kotak-neo":
        return name in KOTAK_READ_ONLY_TOOLS
    if provider == "motilal-oswal":
        return name in MOSL_READ_ONLY_TOOLS
    return name in allowed_tools(provider)


def call_readonly_tool(
    provider: str,
    connection: dict,
    tool: str,
    arguments: Optional[dict] = None,
) -> tuple[dict, str]:
    """Guarded entry point for any read-only broker MCP tool.

    Used by market-data callers (intraday charts) so every provider still goes
    through the same tool/mode allowlists and read-only guards before any
    network call. Mutating/order/alert tools are rejected with 403.
    """
    provider = validate_provider(provider)
    if not is_allowed_read_tool(provider, tool):
        raise MCPBrokerError(
            f"Tool '{tool}' is not allowed for read-only broker access.",
            code="MCP_TOOL_BLOCKED",
            status_code=403,
        )
    if provider == "zerodha-kite":
        return _kite_call(connection, tool, arguments)
    if provider == "hdfc-sky":
        return _hdfc_call(connection, tool, arguments)
    if provider == "dhan":
        return _dhan_call(connection, tool, arguments)
    if provider in DYNAMIC_OAUTH_PROVIDERS:
        return _oauth_call(provider, connection, tool, arguments)
    if provider == "kotak-neo":
        return _kotak_call(connection, tool, arguments)
    return _mosl_call(connection, tool, arguments)


def validate_provider(provider: str) -> str:
    key = str(provider or "").strip().lower()
    if key not in SUPPORTED_PROVIDERS:
        raise MCPBrokerError(
            f"Unsupported broker MCP provider '{provider}'. Supported: {', '.join(SUPPORTED_PROVIDERS)}",
            code="MCP_UNSUPPORTED_PROVIDER",
            status_code=400,
        )
    return key


# ── Encrypted local auth store ────────────────────────────────────────────────

def _auth_path() -> Path:
    # Late import avoids a module-level cycle with sync_engine and lets tests
    # patch sync_engine.PORTFOLIO_DIR / BROKER_KEY like the existing broker tests.
    from engines.broker import sync_engine

    return sync_engine.PORTFOLIO_DIR / "broker_mcp_auth.json"


def _empty_store() -> dict:
    return {
        "version": 1,
        "connections": {},
        "pending": {},
        "clients": {},
        "active_provider": None,
    }


def _normalize_store(raw: Any) -> dict:
    store = _empty_store()
    if isinstance(raw, dict):
        for key in ("connections", "pending", "clients"):
            if isinstance(raw.get(key), dict):
                store[key] = raw[key]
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
    except Exception as exc:  # noqa: BLE001 - never log encrypted payload/tokens
        logger.warning("[MCPBroker] Stored MCP auth unavailable (%s); reconnect required", type(exc).__name__)
        return _empty_store()


def _save_store(store: dict) -> None:
    from engines.broker import sync_engine

    path = _auth_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = _normalize_store(store)
    # Drop expired pending flows before persisting.
    now = time.time()
    for provider in list(normalized["pending"].keys()):
        try:
            created = float((normalized["pending"].get(provider) or {}).get("created_at") or 0)
        except (TypeError, ValueError):
            created = 0
        if now - created > PENDING_TTL_S:
            normalized["pending"].pop(provider, None)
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


def _public_connection_summary(provider: str, conn: Optional[dict]) -> dict:
    conn = conn or {}
    connected = bool(conn.get("connected")) and not bool(conn.get("requires_reauth"))
    return {
        "provider": provider,
        "display_name": PROVIDER_LABELS.get(provider, provider),
        "connected": connected,
        "requires_reauth": bool(conn.get("requires_reauth")),
        "connected_at": conn.get("connected_at"),
        "validated_at": conn.get("validated_at"),
        "mode": "mcp",
        "active": False,
        "last_error": _sanitize_error(conn.get("last_error")) if conn.get("last_error") else None,
    }


def get_status_summary() -> dict:
    """Public, secret-free connection status for all MCP broker providers."""
    store = _load_store()
    connections = store.get("connections") or {}
    providers = {
        pid: _public_connection_summary(pid, connections.get(pid))
        for pid in SUPPORTED_PROVIDERS
    }
    connected_ids = [pid for pid, info in providers.items() if info["connected"]]
    active = store.get("active_provider")
    if active not in connected_ids:
        active = connected_ids[0] if connected_ids else None
    for pid, info in providers.items():
        info["active"] = pid == active
    return {"providers": providers, "active_provider": active}


def get_active_connection() -> Optional[dict]:
    """Decrypted connection dict for the active connected provider, or None."""
    store = _load_store()
    connections = store.get("connections") or {}
    candidates = [
        pid for pid in SUPPORTED_PROVIDERS
        if (connections.get(pid) or {}).get("connected")
        and not (connections.get(pid) or {}).get("requires_reauth")
    ]
    active = store.get("active_provider")
    if active not in candidates:
        active = candidates[0] if candidates else None
    if not active:
        return None
    conn = dict(connections.get(active) or {})
    conn["provider"] = active
    return conn


def get_connected_connections() -> dict[str, dict]:
    """Decrypted connections for every connected provider (canonical provider order).

    Multi-broker sync pulls each connected broker independently; ``active_provider``
    is only the most recently connected broker for display/back-compat.
    """
    store = _load_store()
    connections = store.get("connections") or {}
    out: dict[str, dict] = {}
    for provider in SUPPORTED_PROVIDERS:
        conn = connections.get(provider) or {}
        if conn.get("connected") and not conn.get("requires_reauth"):
            item = dict(conn)
            item["provider"] = provider
            out[provider] = item
    return out


def _require_connection(provider: str, *, allow_reauth: bool = False) -> dict:
    store = _load_store()
    conn = (store.get("connections") or {}).get(provider)
    if not conn or (not conn.get("connected") and not allow_reauth):
        raise MCPAuthError(
            f"{PROVIDER_LABELS.get(provider, provider)} is not connected; connect it in Settings.",
            code="MCP_NOT_CONNECTED",
            status_code=409,
        )
    if conn.get("requires_reauth") and not allow_reauth:
        raise MCPAuthError(
            f"{PROVIDER_LABELS.get(provider, provider)} session expired; reconnect it in Settings.",
            code="MCP_REAUTH_REQUIRED",
            status_code=401,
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
    store.get("pending", {}).pop(provider, None)
    if store.get("active_provider") == provider:
        remaining = [
            pid for pid in SUPPORTED_PROVIDERS
            if (store.get("connections", {}).get(pid) or {}).get("connected")
            and not (store.get("connections", {}).get(pid) or {}).get("requires_reauth")
        ]
        store["active_provider"] = remaining[0] if remaining else None
    _save_store(store)
    return {"provider": provider, "status": "DISCONNECTED", **get_status_summary()}


# ── Generic MCP Streamable HTTP client ───────────────────────────────────────

class MCPHttpClient:
    """Minimal JSON-RPC 2.0 MCP client over Streamable HTTP (JSON or SSE)."""

    def __init__(
        self,
        url: str,
        *,
        headers: Optional[dict[str, str]] = None,
        session_id: Optional[str] = None,
        initialized: bool = False,
        timeout_s: int = MCP_HTTP_TIMEOUT_S,
    ):
        self.url = url
        self._base_headers = dict(headers or {})
        self.session_id = session_id
        self._initialized = initialized
        self.timeout_s = timeout_s
        self.server_info: dict = {}
        self._next_id = 100

    def _next_request_id(self) -> int:
        self._next_id += 1
        return self._next_id

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            **self._base_headers,
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        return headers

    def _post(self, payload: dict, *, expect_response: bool = True) -> dict:
        request_id = payload.get("id")
        try:
            resp = requests.post(
                self.url,
                json=payload,
                headers=self._headers(),
                timeout=(8, self.timeout_s),
                stream=True,
            )
        except requests.RequestException as exc:
            raise MCPBrokerError(
                f"MCP request failed ({type(exc).__name__})", code="MCP_NETWORK_ERROR"
            ) from exc
        try:
            sid = resp.headers.get("mcp-session-id") or resp.headers.get("Mcp-Session-Id")
            if sid and request_id == "init":
                self.session_id = sid
            if resp.status_code in (401, 403):
                raise MCPAuthError("MCP authorization required; reconnect the broker MCP.", code="MCP_AUTH_REQUIRED")
            if resp.status_code >= 400:
                raise MCPBrokerError(
                    f"MCP HTTP {resp.status_code}", code="MCP_HTTP_ERROR", status_code=502
                )
            if not expect_response:
                return {}
            msg = self._read_jsonrpc(resp, request_id)
            if "error" in msg:
                err = msg.get("error") or {}
                message = err.get("message") if isinstance(err, dict) else str(err)
                raise MCPBrokerError(f"MCP error: {_sanitize_error(message)}", code="MCP_RPC_ERROR")
            return msg
        finally:
            resp.close()

    @staticmethod
    def _read_jsonrpc(resp: requests.Response, request_id: Any) -> dict:
        content_type = (resp.headers.get("content-type") or "").lower()
        if "text/event-stream" in content_type:
            # Decode SSE bytes as UTF-8 explicitly: requests defaults SSE (no
            # charset) to ISO-8859-1, which mangles ₹/emoji in broker tool text.
            for raw_line in resp.iter_lines(decode_unicode=False):
                if not raw_line:
                    continue
                line = (
                    raw_line.decode("utf-8", errors="replace")
                    if isinstance(raw_line, (bytes, bytearray))
                    else str(raw_line)
                ).strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                try:
                    msg = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if isinstance(msg, dict) and request_id is not None and msg.get("id") == request_id:
                    return msg
            raise MCPBrokerError("MCP event stream ended without a response", code="MCP_EMPTY_RESPONSE")
        try:
            data = resp.json()
        except ValueError as exc:
            raise MCPBrokerError("MCP returned a non-JSON response", code="MCP_BAD_RESPONSE") from exc
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and item.get("id") == request_id:
                    return item
            raise MCPBrokerError("MCP response did not include the requested id", code="MCP_BAD_RESPONSE")
        if not isinstance(data, dict):
            raise MCPBrokerError("MCP returned an unexpected response", code="MCP_BAD_RESPONSE")
        return data

    def initialize(self) -> "MCPHttpClient":
        if self.session_id and self._initialized:
            return self
        msg = self._post({
            "jsonrpc": "2.0",
            "id": "init",
            "method": "initialize",
            "params": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "fii-dii-sector-intelligence", "version": "1.0"},
            },
        })
        if "result" not in msg:
            raise MCPBrokerError("MCP initialize failed", code="MCP_INIT_FAILED")
        self.server_info = (msg.get("result") or {}).get("serverInfo") or {}
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, expect_response=False)
        self._initialized = True
        return self

    def list_tools(self) -> list[dict]:
        self.initialize()
        msg = self._post({
            "jsonrpc": "2.0",
            "id": self._next_request_id(),
            "method": "tools/list",
            "params": {},
        })
        tools = (msg.get("result") or {}).get("tools") or []
        return [t for t in tools if isinstance(t, dict)]

    def call_tool(self, name: str, arguments: Optional[dict] = None) -> dict:
        self.initialize()
        msg = self._post({
            "jsonrpc": "2.0",
            "id": self._next_request_id(),
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        })
        return msg.get("result") or {}


def result_text(result: Optional[dict]) -> str:
    parts: list[str] = []
    for item in (result or {}).get("content") or []:
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(str(item.get("text") or ""))
    return "\n".join(parts)


def result_is_error(result: Optional[dict]) -> bool:
    return bool((result or {}).get("isError"))


def result_payload(result: Optional[dict]) -> Any:
    """Return structuredContent when present, else extract JSON from text content."""
    structured = (result or {}).get("structuredContent")
    if isinstance(structured, (dict, list)):
        return structured
    return parse_json_payload(result_text(result))


def parse_json_payload(text: str) -> Any:
    """Extract the first JSON value from tool text (handles fences/prose)."""
    raw = str(text or "").strip()
    if not raw:
        return None
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    for idx, ch in enumerate(raw):
        if ch in "[{":
            try:
                value, _ = decoder.raw_decode(raw[idx:])
                return value
            except json.JSONDecodeError:
                continue
    return None


# ── OAuth 2.1 providers (PKCE + dynamic client registration) ─────────────────
# Used by Dhan MCP and Zerodha Kite MCP.

def _oauth_conf(provider: str) -> dict:
    try:
        return OAUTH_PROVIDERS[provider]
    except KeyError as exc:
        raise MCPBrokerError(
            f"Unsupported OAuth broker MCP provider '{provider}'.",
            code="MCP_UNSUPPORTED_PROVIDER",
            status_code=400,
        ) from exc


def _register_oauth_client(provider: str, store: dict) -> dict:
    conf = _oauth_conf(provider)
    label = conf["label"]
    redirect_uri = GROWW_LOCAL_REDIRECT_URI if conf.get("local_callback") else oauth_redirect_uri(provider)
    needs_secret = conf.get("token_auth") in ("client_secret_basic", "client_secret_post")
    cached = (store.get("clients") or {}).get(provider) or {}
    if (
        not conf.get("ephemeral_client")
        and cached.get("client_id")
        and cached.get("redirect_uri") == redirect_uri
        and (not needs_secret or cached.get("client_secret"))
    ):
        return cached
    payload = {
        "client_name": "FII-DII Sector Intelligence",
        "redirect_uris": [redirect_uri],
        **conf["registration_payload"],
    }
    try:
        resp = requests.post(
            conf["register_url"],
            json=payload,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            timeout=(8, 30),
        )
    except requests.RequestException as exc:
        raise MCPBrokerError(
            f"{label} MCP client registration failed ({type(exc).__name__})", code="MCP_REGISTER_FAILED"
        ) from exc
    if resp.status_code not in (200, 201):
        raise MCPBrokerError(
            f"{label} MCP client registration failed (HTTP {resp.status_code})", code="MCP_REGISTER_FAILED"
        )
    try:
        data = resp.json() or {}
    except ValueError:
        data = {}
    client_id = str(data.get("client_id") or "")
    if not client_id:
        raise MCPBrokerError(f"{label} MCP registration did not return a client_id", code="MCP_REGISTER_FAILED")
    client = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "registered_at": _now_iso(),
        "registered_at_ts": time.time(),
    }
    if data.get("client_secret"):
        client["client_secret"] = str(data["client_secret"])
    # Groww returns a shared client whose registered redirect list includes the
    # documented local mcp-remote callback (localhost:52155). Use that redirect
    # so the browser can return to our short-lived local callback listener.
    if conf.get("local_callback"):
        registered = data.get("redirect_uris")
        if isinstance(registered, list) and registered and GROWW_LOCAL_REDIRECT_URI not in registered:
            # Keep our registered URI only if Groww honoured it; otherwise fail early.
            if oauth_redirect_uri(provider) in registered:
                client["redirect_uri"] = oauth_redirect_uri(provider)
    store.setdefault("clients", {})[provider] = client
    return client


# ── Groww local OAuth callback relay (localhost:52155) ────────────────────────
# Groww's DCR returns a shared client whose allowed redirect is the documented
# mcp-remote callback http://localhost:52155/oauth/callback. We listen there
# only while Groww OAuth is used, exchange the code in-process, then keep the
# tiny listener alive for later reconnects.

_groww_callback_server = None


def _groww_html(ok: bool, detail: str) -> bytes:
    colour = "#4ADE80" if ok else "#F87171"
    title = "Connected" if ok else "Not connected"
    return (
        "<!doctype html><html><head><meta charset='utf-8'><title>Groww MCP</title></head>"
        "<body style='background:#0A0D14;color:#E2E8F0;font-family:ui-monospace,Consolas,monospace;padding:32px'>"
        f"<h2 style='color:{colour}'>{title}</h2><p>{detail}</p>"
        "<p style='color:#64748B'>You can close this tab and return to Settings.</p></body></html>"
    ).encode("utf-8")


def _ensure_groww_local_callback() -> None:
    global _groww_callback_server
    if _groww_callback_server is not None:
        return
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler API
            parsed = urlparse(self.path)
            if parsed.path not in ("/oauth/callback", "/callback"):
                self.send_response(404)
                self.end_headers()
                return
            qs = parse_qs(parsed.query)
            code = (qs.get("code") or [""])[0]
            state = (qs.get("state") or [""])[0]
            error = (qs.get("error") or [""])[0]
            if error:
                body = _groww_html(False, f"Groww login was denied ({_sanitize_error(error)}).")
            elif not code or not state:
                body = _groww_html(False, "Groww callback did not include an authorization code.")
            else:
                try:
                    complete_oauth_callback("groww", code, state)
                    body = _groww_html(True, "Groww MCP is connected (read-only) and ready to sync.")
                except MCPBrokerError as exc:
                    body = _groww_html(False, f"Groww connection failed: {_sanitize_error(exc)}")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):  # noqa: D401 - silence default stderr logging
            return

    try:
        server = ThreadingHTTPServer(("127.0.0.1", GROWW_LOCAL_CALLBACK_PORT), _Handler)
    except OSError as exc:
        raise MCPBrokerError(
            f"Groww local callback port {GROWW_LOCAL_CALLBACK_PORT} is not available; "
            "close the application using it and try again.",
            code="MCP_LOCAL_CALLBACK_UNAVAILABLE",
            status_code=409,
        ) from exc
    thread = threading.Thread(target=server.serve_forever, name="groww-oauth-callback", daemon=True)
    thread.start()
    _groww_callback_server = server


def _register_dhan_client(store: dict) -> dict:
    return _register_oauth_client("dhan", store)


def _begin_oauth_connect(provider: str, *, force: bool = False) -> dict:
    conf = _oauth_conf(provider)
    store = _load_store()
    existing = (store.get("connections") or {}).get(provider) or {}
    if existing.get("connected") and not existing.get("requires_reauth") and not force:
        return {
            "provider": provider, "connected": True, "mode": "oauth",
            "message": f"{PROVIDER_LABELS[provider]} is already connected.",
        }
    client = _register_oauth_client(provider, store)
    if conf.get("local_callback"):
        _ensure_groww_local_callback()
    state = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    code_challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    params = {
        "response_type": "code",
        "client_id": client["client_id"],
        "redirect_uri": client["redirect_uri"],
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "state": state,
        "resource": conf["mcp_url"],
    }
    if conf.get("scope"):
        params["scope"] = conf["scope"]
    auth_url = f"{conf['authorize_url']}?{urlencode(params)}"
    store.setdefault("pending", {})[provider] = {
        "state": state,
        "code_verifier": code_verifier,
        "redirect_uri": client["redirect_uri"],
        "client_id": client["client_id"],
        "client_secret": client.get("client_secret", ""),
        "resource": conf["mcp_url"],
        "created_at": time.time(),
    }
    _save_store(store)
    return {
        "provider": provider,
        "connected": False,
        "mode": "oauth",
        "auth_url": auth_url,
        "expires_in": PENDING_TTL_S,
        "message": conf["connect_message"],
    }


def begin_dhan_connect(*, force: bool = False) -> dict:
    return _begin_oauth_connect("dhan", force=force)


def begin_kite_connect(*, force: bool = False) -> dict:
    return _begin_oauth_connect("zerodha-kite", force=force)


def begin_groww_connect(*, force: bool = False) -> dict:
    return _begin_oauth_connect("groww", force=force)


def begin_upstox_connect(*, force: bool = False) -> dict:
    return _begin_oauth_connect("upstox", force=force)


def begin_indmoney_connect(*, force: bool = False) -> dict:
    return _begin_oauth_connect("indmoney", force=force)


def _oauth_token_request(provider: str, data: dict, *, client_secret: Optional[str] = None) -> dict:
    conf = _oauth_conf(provider)
    label = conf["label"]
    form = dict(data)
    auth = None
    if client_secret:
        mode = str(conf.get("token_auth") or "client_secret_post")
        if mode == "client_secret_basic":
            auth = (str(form.get("client_id") or ""), str(client_secret))
        else:
            form["client_secret"] = str(client_secret)
    post_kwargs: dict = {
        "data": form,
        "headers": {"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"},
        "timeout": (8, 30),
    }
    if auth is not None:
        post_kwargs["auth"] = auth
    try:
        resp = requests.post(conf["token_url"], **post_kwargs)
    except requests.RequestException as exc:
        raise MCPBrokerError(f"{label} token request failed ({type(exc).__name__})", code="MCP_TOKEN_FAILED") from exc
    if resp.status_code != 200:
        raise MCPAuthError(
            f"{label} token exchange failed (HTTP {resp.status_code})",
            code="MCP_TOKEN_EXCHANGE_FAILED",
            status_code=502,
        )
    try:
        token = resp.json()
    except ValueError as exc:
        raise MCPBrokerError(f"{label} token endpoint returned non-JSON", code="MCP_TOKEN_FAILED") from exc
    if not isinstance(token, dict) or not token.get("access_token"):
        raise MCPAuthError(f"{label} token response did not include an access token", code="MCP_TOKEN_EXCHANGE_FAILED")
    return token


def _dhan_token_request(data: dict) -> dict:
    return _oauth_token_request("dhan", data)


def complete_oauth_callback(provider: str, code: str, state: str) -> dict:
    conf = _oauth_conf(provider)
    label = conf["label"]
    store = _load_store()
    pending = (store.get("pending") or {}).get(provider) or {}
    if not pending:
        raise MCPAuthError(
            f"No pending {label} MCP login; start again from Settings.", code="MCP_STATE_MISSING", status_code=400
        )
    try:
        created = float(pending.get("created_at") or 0)
    except (TypeError, ValueError):
        created = 0
    if time.time() - created > PENDING_TTL_S:
        store.get("pending", {}).pop(provider, None)
        _save_store(store)
        raise MCPAuthError(f"{label} login expired; start again from Settings.", code="MCP_STATE_EXPIRED", status_code=400)
    if not state or not hmac.compare_digest(str(pending.get("state") or ""), str(state)):
        raise MCPAuthError(f"Invalid {label} login state.", code="MCP_STATE_INVALID", status_code=400)
    if not code:
        raise MCPAuthError(f"{label} login did not return an authorization code.", code="MCP_CODE_MISSING", status_code=400)

    resource = str(pending.get("resource") or conf["mcp_url"])
    client_secret = str(pending.get("client_secret") or "")
    token = _oauth_token_request(provider, {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": pending["redirect_uri"],
        "client_id": pending["client_id"],
        "code_verifier": pending["code_verifier"],
        "resource": resource,
    }, client_secret=client_secret)
    access_token = str(token["access_token"])
    try:
        expires_in = int(token.get("expires_in") or conf["expires_in_default"])
    except (TypeError, ValueError):
        expires_in = int(conf["expires_in_default"])
    refresh_token = str(token.get("refresh_token") or "")

    # Validate the token + read-only tool visibility against the MCP server.
    try:
        client = MCPHttpClient(conf["mcp_url"], headers={"Authorization": f"Bearer {access_token}"})
        tools = client.list_tools()
        if provider == "zerodha-kite":
            check = client.call_tool("session", {"mode": "status"})
            check_payload = result_payload(check)
            if result_is_error(check) or (isinstance(check_payload, dict) and check_payload.get("authenticated") is False):
                raise MCPAuthError(
                    f"{label} MCP session is not authenticated.", code="MCP_AUTH_CHECK_FAILED", status_code=502
                )
    except MCPAuthError:
        raise
    except MCPBrokerError as exc:
        raise MCPAuthError(
            f"{label} MCP authorization check failed: {_sanitize_error(exc)}",
            code="MCP_AUTH_CHECK_FAILED",
            status_code=502,
        ) from exc

    connection = {
        "provider": provider,
        "mode": "mcp",
        "connected": True,
        "connected_at": _now_iso(),
        "validated_at": _now_iso(),
        "tool_names": sorted(str(t.get("name")) for t in tools if t.get("name")),
        "oauth": {
            "client_id": pending["client_id"],
            "client_secret": client_secret,
            "redirect_uri": pending["redirect_uri"],
            "resource": resource,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": str(token.get("token_type") or "Bearer"),
            "expires_at": time.time() + expires_in,
            "obtained_at": _now_iso(),
        },
    }
    store.setdefault("connections", {})[provider] = connection
    store.get("pending", {}).pop(provider, None)
    store["active_provider"] = provider
    _save_store(store)
    return _public_connection_summary(provider, connection)


def complete_dhan_callback(code: str, state: str) -> dict:
    return complete_oauth_callback("dhan", code, state)


def complete_kite_callback(code: str, state: str) -> dict:
    return complete_oauth_callback("zerodha-kite", code, state)


def _oauth_access_token(provider: str, connection: dict) -> str:
    conf = _oauth_conf(provider)
    label = conf["label"]
    oauth = connection.get("oauth") or {}
    access = str(oauth.get("access_token") or "")
    try:
        expires_at = float(oauth.get("expires_at") or 0)
    except (TypeError, ValueError):
        expires_at = 0
    if access and (expires_at <= 0 or expires_at > time.time() + TOKEN_REFRESH_MARGIN_S):
        return access
    refresh = str(oauth.get("refresh_token") or "")
    if not conf["supports_refresh"] or not refresh:
        _mark_reauth(provider, f"{label} MCP session expired; sign in again")
        raise MCPAuthError(
            f"{label} MCP session expired; reconnect {PROVIDER_LABELS[provider]}.", code="MCP_REAUTH_REQUIRED"
        )
    try:
        token = _oauth_token_request(provider, {
            "grant_type": "refresh_token",
            "refresh_token": refresh,
            "client_id": str(oauth.get("client_id") or ""),
            "resource": str(oauth.get("resource") or conf["mcp_url"]),
        }, client_secret=str(oauth.get("client_secret") or "") or None)
    except MCPBrokerError as exc:
        _mark_reauth(provider, f"{label} MCP token refresh failed")
        raise MCPAuthError(
            f"{label} MCP session expired; reconnect {PROVIDER_LABELS[provider]}.", code="MCP_REAUTH_REQUIRED"
        ) from exc

    store = _load_store()
    stored = (store.get("connections") or {}).get(provider) or {}
    stored_oauth = dict(stored.get("oauth") or {})
    try:
        expires_in = int(token.get("expires_in") or conf["expires_in_default"])
    except (TypeError, ValueError):
        expires_in = int(conf["expires_in_default"])
    stored_oauth.update({
        "access_token": str(token["access_token"]),
        "refresh_token": str(token.get("refresh_token") or refresh),
        "expires_at": time.time() + expires_in,
        "obtained_at": _now_iso(),
    })
    stored["oauth"] = stored_oauth
    store.setdefault("connections", {})[provider] = stored
    _save_store(store)
    return stored_oauth["access_token"]


def _dhan_access_token(connection: dict) -> str:
    return _oauth_access_token("dhan", connection)


def _oauth_call(
    provider: str,
    connection: dict,
    tool: str,
    arguments: Optional[dict] = None,
) -> tuple[dict, str]:
    conf = _oauth_conf(provider)
    label = conf["label"]
    token = _oauth_access_token(provider, connection)
    client = MCPHttpClient(conf["mcp_url"], headers={"Authorization": f"Bearer {token}"})
    try:
        result = client.call_tool(tool, arguments or {})
    except MCPAuthError:
        _mark_reauth(provider, f"{label} MCP authorization failed")
        raise MCPAuthError(
            f"{label} MCP session expired; reconnect {PROVIDER_LABELS[provider]}.", code="MCP_REAUTH_REQUIRED"
        )
    text = result_text(result)
    # Dhan tool failures come back as isError=false text starting with "❌".
    is_error = result_is_error(result) or text.lstrip().startswith("❌")
    if is_error:
        low = text.lower()
        if any(marker in low for marker in (
            "unauthor", "expired", "token", "authentication", "401", "session", "terminated", "login",
        )):
            _mark_reauth(provider, f"{label} MCP authorization failed")
            raise MCPAuthError(
                f"{label} MCP session expired; reconnect {PROVIDER_LABELS[provider]}.", code="MCP_REAUTH_REQUIRED"
            )
        raise MCPBrokerError(
            f"{PROVIDER_LABELS[provider]} tool '{tool}' failed: {_sanitize_error(text)}",
            code="MCP_TOOL_ERROR",
            status_code=502,
        )
    return result, text


def _dhan_call(connection: dict, tool: str, arguments: Optional[dict] = None) -> tuple[dict, str]:
    if tool in DHAN_BLOCKED_TOOLS or tool not in DHAN_READ_ONLY_TOOLS:
        raise MCPBrokerError(
            f"Tool '{tool}' is not allowed for read-only broker access.", code="MCP_TOOL_BLOCKED", status_code=403
        )
    args = dict(arguments or {})
    allowed_actions = DHAN_ALLOWED_ACTIONS.get(tool)
    if allowed_actions is not None:
        action = str(args.get("action") or "").strip().lower()
        if action not in allowed_actions:
            raise MCPBrokerError(
                f"Tool '{tool}' action '{action or '<missing>'}' is not allowed for read-only broker access.",
                code="MCP_TOOL_BLOCKED",
                status_code=403,
            )
        args["action"] = action
        payload = args.get("payload", "{}")
        args["payload"] = payload if isinstance(payload, str) else json.dumps(payload)
    return _oauth_call("dhan", connection, tool, args)


def _dhan_action_call(connection: dict, tool: str, action: str, payload: Optional[dict] = None) -> tuple[dict, str]:
    return _dhan_call(connection, tool, {"action": action, "payload": json.dumps(payload or {})})


def _kite_validate_call(tool: str, arguments: Optional[dict] = None) -> dict:
    """Guard Kite MCP calls by tool AND mode so no mutation mode can be reached."""
    if tool in KITE_BLOCKED_TOOLS or tool not in KITE_ALLOWED_TOOL_MODES:
        raise MCPBrokerError(
            f"Tool '{tool}' is not allowed for read-only broker access.", code="MCP_TOOL_BLOCKED", status_code=403
        )
    allowed_modes = KITE_ALLOWED_TOOL_MODES[tool]
    args = dict(arguments or {})
    if allowed_modes:
        mode = str(args.get("mode") or "").strip().lower()
        if mode not in allowed_modes:
            raise MCPBrokerError(
                f"Tool '{tool}' mode '{mode or '<missing>'}' is not allowed for read-only broker access.",
                code="MCP_TOOL_BLOCKED",
                status_code=403,
            )
        args["mode"] = mode
        return args
    # "help" has no mode; only accept an optional key path.
    return {k: v for k, v in args.items() if k == "key"}


def _kite_call(connection: dict, tool: str, arguments: Optional[dict] = None) -> tuple[dict, str]:
    safe_args = _kite_validate_call(tool, arguments)
    return _oauth_call("zerodha-kite", connection, tool, safe_args)


# ── HDFC Sky MCP (Login tool + session-bound MCP session) ────────────────────

def _hdfc_client(session_id: Optional[str] = None, *, initialized: bool = False) -> MCPHttpClient:
    return MCPHttpClient(
        HDFC_MCP_URL,
        headers={"User-Agent": HDFC_USER_AGENT},
        session_id=session_id,
        initialized=initialized,
    )


def begin_hdfc_connect(*, force: bool = False) -> dict:
    store = _load_store()
    existing = (store.get("connections") or {}).get("hdfc-sky") or {}
    if existing.get("connected") and not existing.get("requires_reauth") and not force:
        return {
            "provider": "hdfc-sky", "connected": True, "mode": "login_link",
            "message": "HDFC Sky MCP is already connected.",
        }
    client = _hdfc_client()
    client.initialize()
    if not client.session_id:
        raise MCPBrokerError("HDFC Sky MCP did not return a session id", code="MCP_SESSION_MISSING")
    try:
        tool_names = sorted(str(t.get("name")) for t in client.list_tools() if t.get("name"))
    except MCPBrokerError:
        tool_names = []
    try:
        result = client.call_tool("Login", {})
    except MCPAuthError:
        raise
    except MCPBrokerError as exc:
        raise MCPBrokerError(
            f"HDFC Sky login could not be started: {_sanitize_error(exc)}", code="MCP_HDFC_LOGIN_FAILED"
        ) from exc
    text = result_text(result)
    match = HDFC_LOGIN_URL_RE.search(text)
    if not match:
        raise MCPBrokerError(
            f"HDFC Sky login URL was not returned: {_sanitize_error(text)}", code="MCP_HDFC_LOGIN_FAILED"
        )
    login_url = match.group(0).rstrip(").,;")
    store.setdefault("pending", {})["hdfc-sky"] = {
        "session_id": client.session_id,
        "login_url": login_url,
        "tool_names": tool_names,
        "created_at": time.time(),
    }
    _save_store(store)
    return {
        "provider": "hdfc-sky",
        "connected": False,
        "mode": "login_link",
        "auth_url": login_url,
        "expires_in": PENDING_TTL_S,
        "message": "Open the HDFC Sky login link, complete 2FA, then click Verify login.",
    }


def verify_hdfc_connection() -> dict:
    store = _load_store()
    existing = (store.get("connections") or {}).get("hdfc-sky") or {}
    pending = (store.get("pending") or {}).get("hdfc-sky") or {}
    if existing.get("connected") and not existing.get("requires_reauth") and not pending:
        return _public_connection_summary("hdfc-sky", existing)
    if not pending:
        raise MCPBrokerError(
            "No pending HDFC Sky login; start the connection from Settings.",
            code="MCP_NO_PENDING_LOGIN", status_code=400,
        )
    try:
        created = float(pending.get("created_at") or 0)
    except (TypeError, ValueError):
        created = 0
    if time.time() - created > PENDING_TTL_S:
        store.get("pending", {}).pop("hdfc-sky", None)
        _save_store(store)
        raise MCPAuthError("HDFC Sky login expired; start again from Settings.", code="MCP_STATE_EXPIRED", status_code=400)

    session_id = str(pending.get("session_id") or "")
    client = _hdfc_client(session_id=session_id, initialized=True)
    try:
        result = client.call_tool("fetchHoldings", {})
    except MCPAuthError:
        return {
            "provider": "hdfc-sky", "connected": False, "pending": True, "mode": "login_link",
            "message": "Waiting for HDFC Sky login to complete.",
        }
    text = result_text(result)
    if result_is_error(result):
        low = text.lower()
        if any(marker in low for marker in ("login", "session", "expire", "unauthor")):
            return {
                "provider": "hdfc-sky", "connected": False, "pending": True, "mode": "login_link",
                "message": "Waiting for HDFC Sky login to complete.",
            }
        raise MCPBrokerError(
            f"HDFC Sky holdings check failed: {_sanitize_error(text)}", code="MCP_TOOL_ERROR", status_code=502
        )
    holdings = normalize_holdings(parse_json_payload(text))
    connection = {
        "provider": "hdfc-sky",
        "mode": "mcp",
        "connected": True,
        "connected_at": _now_iso(),
        "validated_at": _now_iso(),
        "session_id": session_id,
        "tool_names": list(pending.get("tool_names") or []),
        "last_holdings_count": len(holdings),
    }
    store.setdefault("connections", {})["hdfc-sky"] = connection
    store.get("pending", {}).pop("hdfc-sky", None)
    store["active_provider"] = "hdfc-sky"
    _save_store(store)
    summary = _public_connection_summary("hdfc-sky", connection)
    summary["holdings_count"] = len(holdings)
    return summary


def _hdfc_call(connection: dict, tool: str, arguments: Optional[dict] = None) -> tuple[dict, str]:
    if tool in HDFC_BLOCKED_TOOLS or tool not in HDFC_READ_ONLY_TOOLS:
        raise MCPBrokerError(
            f"Tool '{tool}' is not allowed for read-only broker access.", code="MCP_TOOL_BLOCKED", status_code=403
        )
    session_id = str(connection.get("session_id") or "")
    if not session_id:
        _mark_reauth("hdfc-sky", "HDFC Sky MCP session missing")
        raise MCPAuthError("HDFC Sky MCP session missing; reconnect HDFC Sky MCP.", code="MCP_REAUTH_REQUIRED")
    client = _hdfc_client(session_id=session_id, initialized=True)
    try:
        result = client.call_tool(tool, arguments or {})
    except MCPAuthError:
        _mark_reauth("hdfc-sky", "HDFC Sky MCP session expired")
        raise MCPAuthError("HDFC Sky MCP session expired; reconnect HDFC Sky MCP.", code="MCP_REAUTH_REQUIRED")
    except MCPBrokerError as exc:
        if "HTTP 401" in str(exc) or "HTTP 403" in str(exc):
            _mark_reauth("hdfc-sky", "HDFC Sky MCP session expired")
            raise MCPAuthError("HDFC Sky MCP session expired; reconnect HDFC Sky MCP.", code="MCP_REAUTH_REQUIRED") from exc
        raise
    text = result_text(result)
    if result_is_error(result):
        low = text.lower()
        if any(marker in low for marker in ("login", "session", "expire", "unauthor")):
            _mark_reauth("hdfc-sky", "HDFC Sky MCP session expired")
            raise MCPAuthError("HDFC Sky MCP session expired; reconnect HDFC Sky MCP.", code="MCP_REAUTH_REQUIRED")
        raise MCPBrokerError(
            f"HDFC Sky MCP tool '{tool}' failed: {_sanitize_error(text)}", code="MCP_TOOL_ERROR", status_code=502
        )
    return result, text


# ── Dynamic read-only OAuth MCP providers (Groww / Upstox / INDmoney) ────────
# Their tool names are only visible after OAuth; we discover tools/list and
# call only names matching a read-only portfolio pattern (see
# is_allowed_read_tool). Mutating order/alert/GTT tools are never candidates.

def _oauth_list_tools(provider: str, connection: dict) -> list[dict]:
    conf = _oauth_conf(provider)
    token = _oauth_access_token(provider, connection)
    client = MCPHttpClient(conf["mcp_url"], headers={"Authorization": f"Bearer {token}"})
    return client.list_tools()


def _payload_indicates_error(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    if payload.get("isError") is True:
        return True
    for key in ("success", "ok", "authenticated", "valid"):
        if key in payload and payload[key] is False:
            return True
    status = payload.get("status")
    if isinstance(status, bool) and status is False:
        return True
    err = payload.get("error")
    if err not in (None, "", False, {}, []):
        return True
    return False


def _is_read_kind_tool(name: str, kind: str) -> bool:
    if not name or _READ_TOOL_MUTATING_RE.search(name):
        return False
    if kind == "holdings":
        return bool(_HOLDINGS_TOOL_RE.search(name))
    if kind == "positions":
        return bool(_POSITIONS_TOOL_RE.search(name)) and "conversion" not in name.lower()
    if kind == "trades":
        return bool(_TRADES_TOOL_RE.search(name))
    return False


_STOCK_ASSET_TOKENS = ("IND_STOCK", "INDIAN_STOCK", "INDIAN EQUITY", "EQUITY", "STOCK", "IND_EQUITY")


def _pick_asset_value(spec: dict) -> Any:
    enum = spec.get("enum") or []
    if enum:
        for token in _STOCK_ASSET_TOKENS:
            for val in enum:
                if token in str(val).upper():
                    return val
        return enum[0]
    if "default" in spec:
        return spec["default"]
    if str(spec.get("type") or "").lower() == "array":
        return ["IND_STOCK"]
    return "IND_STOCK"


def _guess_read_args(tool: dict) -> Optional[dict]:
    """Best-effort minimal arguments from a tool inputSchema; None if unsafe.

    Only asset-class style filters are filled (e.g. INDmoney networth_holdings
    asset class = IND_STOCK). Unknown required arguments cause the tool to be
    skipped instead of guessing arbitrary values.
    """
    schema = tool.get("inputSchema") or tool.get("input_schema") or {}
    if not isinstance(schema, dict):
        return {}
    props = schema.get("properties") or {}
    required = list(schema.get("required") or [])
    args: dict = {}
    for key, spec in props.items():
        lk = str(key).lower()
        desc = str((spec or {}).get("description") or "").lower()
        if "asset" in lk or (any(t in lk for t in ("class", "category", "type")) and "asset" in desc):
            args[key] = _pick_asset_value(spec or {})
    for key in required:
        if key in args:
            continue
        spec = props.get(key) or {}
        lk = str(key).lower()
        if any(tok in lk for tok in ("asset", "category", "segment", "market")):
            args[key] = _pick_asset_value(spec)
        elif "default" in spec:
            args[key] = spec["default"]
        else:
            return None
    return args


def _looks_empty_portfolio(text: str, payload: Any) -> bool:
    if payload in ([], {}, None):
        return True
    low = str(text or "").lower()
    if any(marker in low for marker in (
        "no holdings", "no holdings found", "zero holdings", "0 holdings",
        "no open positions", "no positions", "no data found", "no data available",
    )):
        return True
    if isinstance(payload, dict):
        for key in ("holdings", "positions", "data", "results", "rows", "items"):
            if key in payload and payload[key] in ([], {}, None):
                return True
    return False


def _dynamic_oauth_call(
    provider: str, connection: dict, tools: list[dict], kind: str, *, raise_on_error: bool = True,
) -> tuple[dict, str, dict]:
    """Pick the first safe read-only tool for ``kind`` and call it."""
    candidates = [
        t for t in tools
        if isinstance(t, dict) and _is_read_kind_tool(str(t.get("name") or ""), kind)
    ]

    def _score(t: dict) -> tuple:
        n = str(t.get("name") or "").lower()
        return (
            0 if n in ("holdings", "get_holdings", "networth_holdings", "positions", "get_positions") else 1,
            0 if ("equity" in n or "portfolio" in n) else 1,
            len(n),
        )

    candidates.sort(key=_score)
    last_error = ""
    for tool in candidates:
        name = str(tool.get("name") or "")
        if not is_allowed_read_tool(provider, name):
            continue
        args = _guess_read_args(tool)
        if args is None:
            last_error = f"{name}: required arguments not recognised"
            continue
        try:
            result, text = _oauth_call(provider, connection, name, args)
        except MCPAuthError:
            raise
        except MCPBrokerError as exc:
            last_error = str(exc)
            continue
        payload = result_payload(result)
        if result_is_error(result) or _payload_indicates_error(payload):
            last_error = _sanitize_error(text)
            continue
        return result, text, {"tool": name, "args": args}
    if not raise_on_error:
        return {}, "", {}
    detail = _sanitize_error(last_error) if last_error else f"no read-only {kind} tool exposed"
    raise MCPBrokerError(
        f"{PROVIDER_LABELS[provider]} {kind} tool unavailable ({detail}).",
        code="MCP_TOOL_UNAVAILABLE",
        status_code=502,
    )


def _dynamic_holdings(provider: str, connection: dict) -> list[Holding]:
    tools = _oauth_list_tools(provider, connection)
    result, text, _meta = _dynamic_oauth_call(provider, connection, tools, "holdings")
    payload = result_payload(result)
    if payload is None:
        payload = parse_json_payload(text)
    holdings = normalize_holdings(payload)
    if holdings:
        return holdings
    if _looks_empty_portfolio(text, payload):
        return []
    raise MCPBrokerError(
        f"{PROVIDER_LABELS[provider]} holdings response could not be parsed; cannot sync automatically.",
        code="MCP_UNPARSEABLE_PORTFOLIO",
        status_code=502,
    )


def _dynamic_positions(provider: str, connection: dict) -> list[Position]:
    try:
        tools = _oauth_list_tools(provider, connection)
        result, text, meta = _dynamic_oauth_call(provider, connection, tools, "positions", raise_on_error=False)
    except MCPAuthError:
        raise
    except MCPBrokerError:
        return []
    if not meta:
        return []
    payload = result_payload(result)
    if payload is None:
        payload = parse_json_payload(text)
    rows = _records_from_payload(payload, ("positions", "data", "results", "result", "rows", "items"))
    if not rows and isinstance(payload, list):
        rows = [r for r in payload if isinstance(r, dict)]
    return _normalize_positions_from_rows(rows) if rows else []


def _dynamic_trades(provider: str, connection: dict, from_date: str, to_date: str) -> list[Trade]:
    try:
        tools = _oauth_list_tools(provider, connection)
        result, text, meta = _dynamic_oauth_call(provider, connection, tools, "trades", raise_on_error=False)
    except MCPAuthError:
        raise
    except MCPBrokerError:
        return []
    if not meta:
        return []
    payload = result_payload(result)
    if payload is None:
        payload = parse_json_payload(text)
    if isinstance(payload, (list, dict)):
        return normalize_trades(payload, from_date, to_date)
    return []


# ── Login-link MCP providers (Kotak Neo, Motilal Oswal) ──────────────────────

_LOGIN_URL_RE = re.compile(r"https?://[^\s\"'<>]+")
_SESSION_KEY_NAMES = ("sessionid", "session_id")


def _extract_login_url(text: str, payload: Any, preferred_hosts: tuple[str, ...]) -> str:
    found: list[str] = []

    def walk(obj: Any) -> None:
        if isinstance(obj, str):
            found.extend(_LOGIN_URL_RE.findall(obj))
        elif isinstance(obj, dict):
            for value in obj.values():
                if isinstance(value, str):
                    found.extend(_LOGIN_URL_RE.findall(value))
                else:
                    walk(value)
        elif isinstance(obj, list):
            for value in obj:
                walk(value)

    walk(payload)
    found.extend(_LOGIN_URL_RE.findall(str(text or "")))
    cleaned = [c.rstrip(").,;\"'") for c in found if c.startswith(("http://", "https://"))]
    for url in cleaned:
        low = url.lower()
        if any(h in low for h in preferred_hosts) and any(k in low for k in ("login", "auth", "oauth", "connect", "web")):
            return url
    for url in cleaned:
        if any(k in url.lower() for k in ("login", "auth", "oauth", "connect")):
            return url
    return cleaned[0] if cleaned else ""


def _extract_session_id(payload: Any, text: str) -> str:
    def find(obj: Any) -> str:
        if isinstance(obj, dict):
            for key, value in obj.items():
                if str(key).lower().replace("-", "_") in _SESSION_KEY_NAMES and isinstance(value, (str, int)):
                    if str(value).strip():
                        return str(value).strip()
            for value in obj.values():
                got = find(value)
                if got:
                    return got
        elif isinstance(obj, list):
            for value in obj:
                got = find(value)
                if got:
                    return got
        return ""

    got = find(payload)
    if got:
        return got
    match = re.search(
        r"(?:session[_\s-]?id|sessionid)\s*[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9._\-]{6,})",
        str(text or ""), re.I,
    )
    return match.group(1) if match else ""


def _pending_expired(pending: dict) -> bool:
    try:
        created = float(pending.get("created_at") or 0)
    except (TypeError, ValueError):
        created = 0
    return time.time() - created > PENDING_TTL_S


def _kotak_client() -> MCPHttpClient:
    return MCPHttpClient(KOTAK_MCP_URL)


def _mosl_client() -> MCPHttpClient:
    return MCPHttpClient(MOSL_MCP_URL)


def begin_kotak_connect(ucc: str, *, force: bool = False) -> dict:
    store = _load_store()
    existing = (store.get("connections") or {}).get("kotak-neo") or {}
    if existing.get("connected") and not existing.get("requires_reauth") and not force:
        return {
            "provider": "kotak-neo", "connected": True, "mode": "login_link",
            "message": "Kotak Neo MCP is already connected.",
        }
    code = str(ucc or "").strip().upper()
    if len(code) != 5:
        raise MCPAuthError(
            "Kotak Neo requires your 5-character UCC / client code.", code="MCP_KOTAK_UCC_REQUIRED", status_code=400,
        )
    client = _kotak_client()
    client.initialize()
    try:
        tool_names = sorted(str(t.get("name")) for t in client.list_tools() if t.get("name"))
    except MCPBrokerError:
        tool_names = []
    try:
        result = client.call_tool("get_login", {"ucc": code})
    except MCPAuthError:
        raise
    except MCPBrokerError as exc:
        raise MCPBrokerError(
            f"Kotak Neo login could not be started: {_sanitize_error(exc)}", code="MCP_KOTAK_LOGIN_FAILED",
        ) from exc
    text = result_text(result)
    payload = result_payload(result)
    if result_is_error(result) or _payload_indicates_error(payload):
        raise MCPBrokerError(
            f"Kotak Neo login could not be started: {_sanitize_error(text)}", code="MCP_KOTAK_LOGIN_FAILED",
        )
    login_url = _extract_login_url(text, payload, ("kotaksecurities.com", "kotakneo.com", "kotak"))
    broker_session = _extract_session_id(payload, text)
    if not login_url or not broker_session:
        raise MCPBrokerError(
            f"Kotak Neo login response was incomplete: {_sanitize_error(text)}", code="MCP_KOTAK_LOGIN_FAILED",
        )
    store.setdefault("pending", {})["kotak-neo"] = {
        "broker_session_id": broker_session,
        "login_url": login_url,
        "ucc": code,
        "tool_names": tool_names,
        "created_at": time.time(),
    }
    _save_store(store)
    return {
        "provider": "kotak-neo",
        "connected": False,
        "mode": "login_link",
        "auth_url": login_url,
        "expires_in": PENDING_TTL_S,
        "message": "Open the Kotak Neo login link, scan the QR in the Kotak Neo app (Profile -> Web Login), then click Verify login.",
    }


def _waiting(provider: str, message: str) -> dict:
    return {
        "provider": provider, "connected": False, "pending": True,
        "mode": "login_link", "message": message,
    }


def _store_login_connection(provider: str, *, session_field: str, session_id: str, pending: dict, holdings: list[Holding]) -> dict:
    store = _load_store()
    connection = {
        "provider": provider,
        "mode": "mcp",
        "connected": True,
        "connected_at": _now_iso(),
        "validated_at": _now_iso(),
        session_field: session_id,
        "tool_names": list(pending.get("tool_names") or []),
        "last_holdings_count": len(holdings),
    }
    store.setdefault("connections", {})[provider] = connection
    store.get("pending", {}).pop(provider, None)
    store["active_provider"] = provider
    _save_store(store)
    summary = _public_connection_summary(provider, connection)
    summary["holdings_count"] = len(holdings)
    return summary


def _kotak_login_pending(result: dict, text: str) -> bool:
    if result_is_error(result):
        return True
    payload = parse_json_payload(text)
    if isinstance(payload, dict):
        for key in ("authenticated", "logged_in", "valid", "success"):
            if key in payload and payload[key] is False:
                return True
        status = str(payload.get("status") or "").lower()
        if status in ("pending", "waiting", "not_logged_in", "unauthenticated"):
            return True
    low = text.lower()
    return any(marker in low for marker in (
        "not logged", "not validated", "pending", "login required", "please login",
        "scan the qr", "waiting", "unauthor", "not authenticated",
    ))


def verify_kotak_connection() -> dict:
    store = _load_store()
    existing = (store.get("connections") or {}).get("kotak-neo") or {}
    pending = (store.get("pending") or {}).get("kotak-neo") or {}
    if existing.get("connected") and not existing.get("requires_reauth") and not pending:
        return _public_connection_summary("kotak-neo", existing)
    if not pending:
        raise MCPBrokerError(
            "No pending Kotak Neo login; start the connection from Settings.",
            code="MCP_NO_PENDING_LOGIN", status_code=400,
        )
    if _pending_expired(pending):
        store.get("pending", {}).pop("kotak-neo", None)
        _save_store(store)
        raise MCPAuthError("Kotak Neo login expired; start again from Settings.", code="MCP_STATE_EXPIRED", status_code=400)
    broker_session = str(pending.get("broker_session_id") or "")
    client = _kotak_client()
    try:
        result = client.call_tool("validate_login", {"sessionid": broker_session})
    except MCPAuthError:
        return _waiting("kotak-neo", "Waiting for Kotak Neo QR login to complete in the Kotak Neo app.")
    except MCPBrokerError:
        return _waiting("kotak-neo", "Waiting for Kotak Neo QR login to complete in the Kotak Neo app.")
    text = result_text(result)
    if _kotak_login_pending(result, text):
        return _waiting("kotak-neo", "Waiting for Kotak Neo QR login to complete in the Kotak Neo app.")
    try:
        holdings_result = client.call_tool("get_holdings", {"sessionid": broker_session})
    except MCPAuthError:
        return _waiting("kotak-neo", "Waiting for Kotak Neo QR login to complete in the Kotak Neo app.")
    except MCPBrokerError as exc:
        raise MCPBrokerError(
            f"Kotak Neo holdings check failed: {_sanitize_error(exc)}", code="MCP_TOOL_ERROR", status_code=502,
        ) from exc
    htext = result_text(holdings_result)
    hpayload = result_payload(holdings_result)
    if result_is_error(holdings_result) or _payload_indicates_error(hpayload):
        low = htext.lower()
        if any(marker in low for marker in ("login", "session", "expire", "unauthor", "pending")):
            return _waiting("kotak-neo", "Waiting for Kotak Neo QR login to complete in the Kotak Neo app.")
        raise MCPBrokerError(
            f"Kotak Neo holdings check failed: {_sanitize_error(htext)}", code="MCP_TOOL_ERROR", status_code=502,
        )
    if hpayload is None:
        hpayload = parse_json_payload(htext)
    holdings = normalize_holdings(hpayload)
    return _store_login_connection(
        "kotak-neo", session_field="session_id", session_id=broker_session, pending=pending, holdings=holdings,
    )


def _kotak_call(connection: dict, tool: str, arguments: Optional[dict] = None) -> tuple[dict, str]:
    if not is_allowed_read_tool("kotak-neo", tool):
        raise MCPBrokerError(
            f"Tool '{tool}' is not allowed for read-only broker access.", code="MCP_TOOL_BLOCKED", status_code=403,
        )
    session_id = str(connection.get("session_id") or "")
    if not session_id:
        _mark_reauth("kotak-neo", "Kotak Neo MCP session missing")
        raise MCPAuthError("Kotak Neo MCP session missing; reconnect Kotak Neo MCP.", code="MCP_REAUTH_REQUIRED")
    args = dict(arguments or {})
    args["sessionid"] = session_id
    try:
        result = _kotak_client().call_tool(tool, args)
    except MCPAuthError:
        _mark_reauth("kotak-neo", "Kotak Neo MCP session expired")
        raise MCPAuthError("Kotak Neo MCP session expired; reconnect Kotak Neo MCP.", code="MCP_REAUTH_REQUIRED")
    except MCPBrokerError as exc:
        if any(code in str(exc) for code in ("HTTP 401", "HTTP 403")):
            _mark_reauth("kotak-neo", "Kotak Neo MCP session expired")
            raise MCPAuthError("Kotak Neo MCP session expired; reconnect Kotak Neo MCP.", code="MCP_REAUTH_REQUIRED") from exc
        raise
    text = result_text(result)
    payload = result_payload(result)
    if result_is_error(result) or text.lstrip().startswith("❌"):
        low = text.lower()
        if any(marker in low for marker in ("login", "session", "expire", "unauthor", "invalid")):
            _mark_reauth("kotak-neo", "Kotak Neo MCP session expired")
            raise MCPAuthError("Kotak Neo MCP session expired; reconnect Kotak Neo MCP.", code="MCP_REAUTH_REQUIRED")
        raise MCPBrokerError(
            f"Kotak Neo MCP tool '{tool}' failed: {_sanitize_error(text)}", code="MCP_TOOL_ERROR", status_code=502,
        )
    return result, text


def _kotak_holdings(connection: dict) -> list[Holding]:
    _, text = _kotak_call(connection, "get_holdings", {})
    payload = parse_json_payload(text) if parse_json_payload(text) is not None else text
    holdings = normalize_holdings(payload)
    if holdings:
        return holdings
    if _looks_empty_portfolio(text, payload):
        return []
    raise MCPBrokerError(
        "Kotak Neo holdings response could not be parsed; cannot sync holdings automatically.",
        code="MCP_UNPARSEABLE_PORTFOLIO", status_code=502,
    )


def _kotak_positions(connection: dict) -> list[Position]:
    try:
        _, text = _kotak_call(connection, "get_positions", {})
    except MCPAuthError:
        raise
    except MCPBrokerError:
        return []
    payload = parse_json_payload(text)
    if _looks_empty_portfolio(text, payload):
        return []
    rows = _records_from_payload(payload, ("positions", "data", "results", "result", "rows", "items"))
    if not rows and isinstance(payload, list):
        rows = [r for r in payload if isinstance(r, dict)]
    return _normalize_positions_from_rows(rows) if rows else []


def begin_mosl_connect(*, force: bool = False) -> dict:
    store = _load_store()
    existing = (store.get("connections") or {}).get("motilal-oswal") or {}
    if existing.get("connected") and not existing.get("requires_reauth") and not force:
        return {
            "provider": "motilal-oswal", "connected": True, "mode": "login_link",
            "message": "Motilal Oswal MCP is already connected.",
        }
    client = _mosl_client()
    client.initialize()
    try:
        tool_names = sorted(str(t.get("name")) for t in client.list_tools() if t.get("name"))
    except MCPBrokerError:
        tool_names = []
    try:
        result = client.call_tool("initiate_login", {})
    except MCPAuthError:
        raise
    except MCPBrokerError as exc:
        raise MCPBrokerError(
            f"Motilal Oswal login could not be started: {_sanitize_error(exc)}", code="MCP_MOSL_LOGIN_FAILED",
        ) from exc
    text = result_text(result)
    payload = result_payload(result)
    if result_is_error(result) or _payload_indicates_error(payload):
        raise MCPBrokerError(
            f"Motilal Oswal login could not be started: {_sanitize_error(text)}", code="MCP_MOSL_LOGIN_FAILED",
        )
    login_url = _extract_login_url(text, payload, ("motilaloswal.com", "motilaloswal"))
    broker_session = _extract_session_id(payload, text)
    if not login_url or not broker_session:
        raise MCPBrokerError(
            f"Motilal Oswal login response was incomplete: {_sanitize_error(text)}",
            code="MCP_MOSL_LOGIN_FAILED",
        )
    store.setdefault("pending", {})["motilal-oswal"] = {
        "broker_session_id": broker_session,
        "login_url": login_url,
        "tool_names": tool_names,
        "created_at": time.time(),
    }
    _save_store(store)
    return {
        "provider": "motilal-oswal",
        "connected": False,
        "mode": "login_link",
        "auth_url": login_url,
        "expires_in": PENDING_TTL_S,
        "message": "Open the Motilal Oswal login link, finish login, then click Verify login.",
    }


def _mosl_authenticated(result: dict, payload: Any, text: str) -> bool:
    if result_is_error(result):
        return False
    if isinstance(payload, dict):
        for key in ("authenticated", "logged_in", "is_authenticated", "success", "valid"):
            if key in payload:
                value = payload[key]
                if isinstance(value, bool):
                    return value
                if str(value).strip().lower() in ("true", "yes", "1", "authenticated", "success"):
                    return True
                if str(value).strip().lower() in ("false", "no", "0", "pending", "unauthenticated"):
                    return False
        status = str(payload.get("status") or "").strip().lower()
        if status in ("success", "authenticated", "ok", "logged_in", "true"):
            return True
        if status in ("pending", "error", "failed", "unauthenticated", "false"):
            return False
    low = str(text or "").lower()
    if any(marker in low for marker in (
        "not authenticated", "unauthenticated", "not logged", "login required",
        "please login", "pending", "\"authenticated\": false", "\"authenticated\":false", "not completed",
    )):
        return False
    if any(marker in low for marker in ("authenticated", "logged in", "login successful", "success")):
        return True
    return False


def verify_mosl_connection() -> dict:
    store = _load_store()
    existing = (store.get("connections") or {}).get("motilal-oswal") or {}
    pending = (store.get("pending") or {}).get("motilal-oswal") or {}
    if existing.get("connected") and not existing.get("requires_reauth") and not pending:
        return _public_connection_summary("motilal-oswal", existing)
    if not pending:
        raise MCPBrokerError(
            "No pending Motilal Oswal login; start the connection from Settings.",
            code="MCP_NO_PENDING_LOGIN", status_code=400,
        )
    if _pending_expired(pending):
        store.get("pending", {}).pop("motilal-oswal", None)
        _save_store(store)
        raise MCPAuthError("Motilal Oswal login expired; start again from Settings.", code="MCP_STATE_EXPIRED", status_code=400)
    broker_session = str(pending.get("broker_session_id") or "")
    client = _mosl_client()
    try:
        result = client.call_tool("check_auth_status", {"session_id": broker_session})
    except MCPAuthError:
        return _waiting("motilal-oswal", "Waiting for Motilal Oswal login to complete.")
    except MCPBrokerError:
        return _waiting("motilal-oswal", "Waiting for Motilal Oswal login to complete.")
    text = result_text(result)
    payload = result_payload(result)
    if not _mosl_authenticated(result, payload, text):
        return _waiting("motilal-oswal", "Waiting for Motilal Oswal login to complete.")
    try:
        holdings_result = client.call_tool("mosl_get_holdings", {"session_id": broker_session})
    except MCPAuthError:
        return _waiting("motilal-oswal", "Waiting for Motilal Oswal login to complete.")
    except MCPBrokerError as exc:
        raise MCPBrokerError(
            f"Motilal Oswal holdings check failed: {_sanitize_error(exc)}", code="MCP_TOOL_ERROR", status_code=502,
        ) from exc
    htext = result_text(holdings_result)
    hpayload = result_payload(holdings_result)
    if result_is_error(holdings_result) or _payload_indicates_error(hpayload):
        low = htext.lower()
        if any(marker in low for marker in ("login", "session", "expire", "unauthor", "pending")):
            return _waiting("motilal-oswal", "Waiting for Motilal Oswal login to complete.")
        raise MCPBrokerError(
            f"Motilal Oswal holdings check failed: {_sanitize_error(htext)}", code="MCP_TOOL_ERROR", status_code=502,
        )
    if hpayload is None:
        hpayload = parse_json_payload(htext)
    holdings = normalize_holdings(hpayload)
    return _store_login_connection(
        "motilal-oswal", session_field="session_id", session_id=broker_session, pending=pending, holdings=holdings,
    )


def _mosl_call(connection: dict, tool: str, arguments: Optional[dict] = None) -> tuple[dict, str]:
    if not is_allowed_read_tool("motilal-oswal", tool):
        raise MCPBrokerError(
            f"Tool '{tool}' is not allowed for read-only broker access.", code="MCP_TOOL_BLOCKED", status_code=403,
        )
    session_id = str(connection.get("session_id") or "")
    if not session_id:
        _mark_reauth("motilal-oswal", "Motilal Oswal MCP session missing")
        raise MCPAuthError("Motilal Oswal MCP session missing; reconnect Motilal Oswal MCP.", code="MCP_REAUTH_REQUIRED")
    args = dict(arguments or {})
    args.setdefault("session_id", session_id)
    try:
        result = _mosl_client().call_tool(tool, args)
    except MCPAuthError:
        _mark_reauth("motilal-oswal", "Motilal Oswal MCP session expired")
        raise MCPAuthError("Motilal Oswal MCP session expired; reconnect Motilal Oswal MCP.", code="MCP_REAUTH_REQUIRED")
    except MCPBrokerError as exc:
        if any(code in str(exc) for code in ("HTTP 401", "HTTP 403")):
            _mark_reauth("motilal-oswal", "Motilal Oswal MCP session expired")
            raise MCPAuthError("Motilal Oswal MCP session expired; reconnect Motilal Oswal MCP.", code="MCP_REAUTH_REQUIRED") from exc
        raise
    text = result_text(result)
    payload = result_payload(result)
    if result_is_error(result) or _payload_indicates_error(payload):
        low = text.lower()
        if any(marker in low for marker in ("login", "session", "expire", "unauthor", "invalid session")):
            _mark_reauth("motilal-oswal", "Motilal Oswal MCP session expired")
            raise MCPAuthError("Motilal Oswal MCP session expired; reconnect Motilal Oswal MCP.", code="MCP_REAUTH_REQUIRED")
        raise MCPBrokerError(
            f"Motilal Oswal MCP tool '{tool}' failed: {_sanitize_error(text)}", code="MCP_TOOL_ERROR", status_code=502,
        )
    return result, text


def _mosl_holdings(connection: dict) -> list[Holding]:
    _, text = _mosl_call(connection, "mosl_get_holdings", {})
    payload = parse_json_payload(text)
    holdings = normalize_holdings(payload)
    if holdings:
        return holdings
    if _looks_empty_portfolio(text, payload):
        return []
    raise MCPBrokerError(
        "Motilal Oswal holdings response could not be parsed; cannot sync holdings automatically.",
        code="MCP_UNPARSEABLE_PORTFOLIO", status_code=502,
    )


def _mosl_positions(connection: dict) -> list[Position]:
    try:
        _, text = _mosl_call(connection, "mosl_get_positions", {})
    except MCPAuthError:
        raise
    except MCPBrokerError:
        return []
    payload = parse_json_payload(text)
    if _looks_empty_portfolio(text, payload):
        return []
    rows = _records_from_payload(payload, ("positions", "data", "results", "result", "rows", "items"))
    if not rows and isinstance(payload, list):
        rows = [r for r in payload if isinstance(r, dict)]
    return _normalize_positions_from_rows(rows) if rows else []


# ── Payload normalization (holdings / trades) ────────────────────────────────

_SYMBOL_KEYS = (
    "symbol", "tradingsymbol", "trading_symbol", "scripsymbol", "scrip_symbol",
    "nse_symbol", "stocksymbol", "stock_symbol", "stock_code",
    "scripname", "scrip_name", "securityname", "security_name",
    "instrument_name", "stock_name", "displayname", "display_name", "companyname", "name",
)
_QTY_KEYS = (
    # HDFC exposes quantity (free) AND net_holding_quantity (free + pledged/MTF
    # collateral); the total holding must include pledged/MTF shares.
    "net_holding_quantity", "net_holding_qty",
    "qty", "quantity", "totalqty", "total_qty", "holdingqty", "holding_qty",
    "netqty", "net_qty", "availableqty", "available_qty", "balanceqty", "balance_qty",
    "dpquantity", "units",
)
_AVG_KEYS = (
    "avg_cost", "avgcost", "avg_cost_price", "avgcostprice", "avgprice", "avg_price",
    "averageprice", "average_price", "buyavg", "buy_avg", "buyavgprice", "buy_avg_price",
    "costprice", "cost_price", "purchaseprice", "purchase_price", "buyprice", "buy_price",
    "net_avg", "net_avg_price", "avgnetprice",
)
_LTP_KEYS = (
    "ltp", "lastprice", "last_price", "lasttradedprice", "last_traded_price",
    "ltpprice", "ltp_price", "cmp", "marketprice", "market_price", "closeprice", "close",
    "current_market_price", "currentmarketprice", "current_price",
)
_CUR_KEYS = (
    "currentvalue", "current_value", "marketvalue", "market_value", "holdingvalue",
    "holding_value", "currentvaluation", "valuation", "value",
)
_PNL_KEYS = (
    "pnl", "unrealizedpnl", "unrealized_pnl", "unrealisedpnl", "unrealised_pnl",
    "profitloss", "profit_loss", "profitandloss", "pnlvalue", "pnl_value", "gains",
    "unrealized_profit", "unrealised_profit",
)
_PNL_PCT_KEYS = (
    "pnlpct", "pnl_pct", "pnlpercent", "pnl_percent", "pnlpercentage",
    "profitlosspct", "returnpct", "return_pct",
)
_ISIN_KEYS = ("isin", "isincode", "isin_code")
_EXCHANGE_KEYS = ("exchange", "exch", "exchangesegment", "exchange_segment", "segment", "exchseg", "exchange_code")

_ACTION_KEYS = ("action", "transactiontype", "transaction_type", "side", "txntype", "buysell", "buy_sell")
_DATE_KEYS = (
    "date", "tradedate", "trade_date", "orderdate", "order_date", "ordertimestamp",
    "order_timestamp", "exchangetime", "exchange_time", "exchangetimestamp",
    "exchange_timestamp", "filltimestamp", "fill_timestamp", "tradetimestamp",
    "trade_timestamp", "timestamp", "createdat", "created_at", "orderdatetime",
    "order_datetime", "filldate", "fill_date",
)
_TRADE_QTY_KEYS = (
    "filledqty", "filled_qty", "filled_quantity", "tradedqty", "traded_qty",
    "fillqty", "fill_qty", "quantity", "qty",
)
_TRADE_PRICE_KEYS = ("tradeprice", "trade_price", "averageprice", "average_price", "avgprice", "avg_price", "fillprice", "fill_price", "price", "orderprice", "order_price")
_STATUS_KEYS = ("status", "orderstatus", "order_status", "state")
_ORDER_ID_KEYS = ("orderid", "order_id", "omsorderid", "oms_order_id", "exchangeorderid", "exchange_order_id", "orderno", "order_no", "id")


def _to_float(value: Any, default: Optional[float] = 0.0) -> Optional[float]:
    if value is None:
        return default
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value).strip().replace(",", "").replace("₹", "")
    if not text or text.lower() in {"nan", "none", "--", "-"}:
        return default
    try:
        return float(text.rstrip("%"))
    except ValueError:
        return default


def _pick(row: dict, keys: tuple[str, ...]) -> Any:
    lowered = {str(k).lower(): v for k, v in row.items()}
    for key in keys:
        if key in lowered and lowered[key] not in (None, ""):
            return lowered[key]
    return None


def _flatten_record(record: Any) -> Optional[dict]:
    """Flatten Open API rows like {"NSE_EQ": {...}} into a flat dict."""
    if not isinstance(record, dict):
        return None
    merged: dict[str, Any] = dict(record)
    for key, value in list(record.items()):
        if isinstance(value, dict) and any(f in {str(k).lower() for k in value.keys()} for f in _SYMBOL_KEYS + _QTY_KEYS):
            for nk, nv in value.items():
                merged.setdefault(nk, nv)
            merged.setdefault("exchange", key)
            merged.pop(key, None)
    return merged


def _records_from_payload(payload: Any, preferred_keys: tuple[str, ...], _depth: int = 0) -> list[dict]:
    """Best-effort extraction of row dicts from a provider JSON payload."""
    if payload is None or _depth > 5:
        return []
    if isinstance(payload, list):
        rows: list[dict] = []
        for item in payload:
            flat = _flatten_record(item)
            if flat and any(str(k).lower() in _SYMBOL_KEYS for k in flat.keys()):
                rows.append(flat)
            elif isinstance(item, (dict, list)):
                rows.extend(_records_from_payload(item, preferred_keys, _depth + 1))
        return rows
    if not isinstance(payload, dict):
        return []
    lowered = {str(k).lower(): k for k in payload.keys()}
    for wanted in preferred_keys:
        actual = lowered.get(wanted)
        if actual is None:
            continue
        value = payload.get(actual)
        if isinstance(value, (list, dict)):
            rows = _records_from_payload(value, preferred_keys, _depth + 1)
            if rows:
                return rows
    flat = _flatten_record(payload)
    if flat and any(str(k).lower() in _SYMBOL_KEYS for k in flat.keys()) and _pick(flat, _QTY_KEYS + _ACTION_KEYS + _TRADE_QTY_KEYS) is not None:
        return [flat]
    # Symbol-keyed mapping: {"RELIANCE": {qty: 5, ...}, ...}
    rows = []
    if payload and all(isinstance(v, dict) for v in payload.values()):
        for key, value in payload.items():
            if key.lower() in {"data", "result", "results", "status", "message"}:
                continue
            flat_value = _flatten_record(value)
            if flat_value is not None:
                flat_value.setdefault("symbol", key)
                rows.append(flat_value)
    return rows


def _normalize_exchange(raw: Any, default: str = "NSE") -> str:
    text = str(raw or "").strip().upper()
    if not text:
        return default
    head = text.split("_", 1)[0]
    mapping = {"NSE": "NSE", "BSE": "BSE", "NFO": "NFO", "BFO": "BFO", "MCX": "MCX", "CDS": "CDS", "NSEFO": "NFO"}
    return mapping.get(head, mapping.get(text, head))


def normalize_holdings(payload: Any) -> list[Holding]:
    rows = _records_from_payload(payload, ("holdings", "data", "results", "result", "rows", "items"))
    holdings: list[Holding] = []
    seen: set[str] = set()
    for row in rows:
        symbol = str(_pick(row, _SYMBOL_KEYS) or "").strip().upper()
        if not symbol or symbol in {"NAN", "NONE"}:
            continue
        qty = int(round(_to_float(_pick(row, _QTY_KEYS), 0.0) or 0.0))
        if qty <= 0 or symbol in seen:
            continue
        seen.add(symbol)
        avg_cost = float(_to_float(_pick(row, _AVG_KEYS), 0.0) or 0.0)
        ltp = float(_to_float(_pick(row, _LTP_KEYS), 0.0) or 0.0)
        current_value = float(_to_float(_pick(row, _CUR_KEYS), 0.0) or 0.0)
        if current_value <= 0 and ltp > 0:
            current_value = qty * ltp
        invested = qty * avg_cost
        pnl = _to_float(_pick(row, _PNL_KEYS), None)
        if pnl is None:
            pnl = current_value - invested if (current_value or invested) else 0.0
        pnl_pct = _to_float(_pick(row, _PNL_PCT_KEYS), None)
        if pnl_pct is None:
            pnl_pct = (pnl / invested * 100.0) if invested > 0 else 0.0
        holdings.append(Holding(
            symbol=symbol,
            exchange=_normalize_exchange(_pick(row, _EXCHANGE_KEYS)),
            isin=str(_pick(row, _ISIN_KEYS) or "").strip().upper(),
            qty=qty,
            avg_cost=avg_cost,
            ltp=ltp,
            current_value=round(current_value, 2),
            pnl=round(float(pnl), 2),
            pnl_pct=round(float(pnl_pct), 2),
        ))
    return holdings


def normalize_trades(payload: Any, from_date: str = "", to_date: str = "") -> list[Trade]:
    rows = _records_from_payload(
        payload,
        ("trades", "tradebook", "orders", "orderbook", "data", "results", "result", "rows", "items"),
    )
    trades: list[Trade] = []
    today = datetime.now().strftime("%Y-%m-%d")
    for row in rows:
        action_raw = str(_pick(row, _ACTION_KEYS) or "").strip().upper()
        if action_raw in {"B", "BUY", "BOUGHT"}:
            action = "BUY"
        elif action_raw in {"S", "SELL", "SOLD"}:
            action = "SELL"
        else:
            continue
        status = str(_pick(row, _STATUS_KEYS) or "").strip().lower()
        if status and any(bad in status for bad in ("reject", "cancel", "pending", "open", "fail")):
            continue
        symbol = str(_pick(row, _SYMBOL_KEYS) or "").strip().upper()
        if not symbol:
            continue
        qty = int(round(_to_float(_pick(row, _TRADE_QTY_KEYS), 0.0) or 0.0))
        price = float(_to_float(_pick(row, _TRADE_PRICE_KEYS), 0.0) or 0.0)
        if qty <= 0 or price <= 0:
            continue
        raw_date = str(_pick(row, _DATE_KEYS) or "")
        match = re.search(r"(\d{4}-\d{2}-\d{2})", raw_date)
        trade_date = match.group(1) if match else today
        if from_date and trade_date < from_date:
            continue
        if to_date and trade_date > to_date:
            continue
        trades.append(Trade(
            date=trade_date,
            symbol=symbol,
            exchange=_normalize_exchange(_pick(row, _EXCHANGE_KEYS)),
            action=action,
            qty=qty,
            price=price,
            order_id=str(_pick(row, _ORDER_ID_KEYS) or ""),
        ))
    return trades


# ── Dhan holdings / trades text parsing ──────────────────────────────────────
# Dhan MCP's portfolio/tradebook tools are action-based and return formatted
# text (not JSON) for ``holdings`` / ``list``. Holdings blocks look like:
#   RELIANCE (ALL)
#     Qty: 15 (avail 15, T1 0)
#     Avg Cost: ₹1,417.05 | Invested: ₹21,255.69
# Holdings text has no LTP, so LTP is enriched from the local NSE price cache.

_DHAN_BLOCK_HEADER_RE = re.compile(r"^(?P<symbol>[A-Z0-9&\-\.]{1,32})\s*(?:\((?P<exchange>[A-Z_]+)\))?$")
_DHAN_QTY_RE = re.compile(r"Qty:\s*([\d,]+(?:\.\d+)?)", re.I)
_DHAN_AVG_RE = re.compile(r"Avg\s*Cost:\s*(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)", re.I)
_DHAN_INVESTED_RE = re.compile(r"Invested:\s*(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)", re.I)
_DHAN_NO_TRADES_RE = re.compile(r"^\W*no\s+(?:trades?|orders?|executed\s+trades?)\b", re.I)
_DHAN_EMPTY_HOLDINGS_RE = re.compile(r"\bno\s+holdings?\b|\bzero\s+holdings?\b|\(\s*0\s+securities?\s*\)", re.I)


def _num_str(value: str) -> float:
    return float(str(value).replace(",", "").strip())


def _local_ltp(symbol: str) -> float:
    """Latest EOD close from the local NSE parquet cache (0.0 when unavailable)."""
    try:
        from engines.portfolio.portfolio_engine import _get_ltp

        value = _get_ltp(str(symbol).upper())
        return float(value) if value is not None else 0.0
    except Exception:  # noqa: BLE001 - price enrichment must not break sync
        return 0.0


def _apply_holding_valuation(holdings: list[Holding], ltp_lookup=None) -> list[Holding]:
    lookup = ltp_lookup or _local_ltp
    out: list[Holding] = []
    for h in holdings:
        ltp = float(h.ltp or 0.0)
        if ltp <= 0:
            try:
                ltp = float(lookup(h.symbol) or 0.0)
            except Exception:  # noqa: BLE001
                ltp = 0.0
        invested = h.qty * h.avg_cost
        if h.current_value > 0:
            cv = h.current_value
        elif ltp > 0:
            cv = h.qty * ltp
        else:
            cv = invested
        pnl = cv - invested
        pnl_pct = (pnl / invested * 100.0) if invested > 0 else 0.0
        out.append(Holding(
            symbol=h.symbol,
            exchange=h.exchange,
            isin=h.isin,
            qty=h.qty,
            avg_cost=round(h.avg_cost, 4),
            ltp=round(ltp, 2) if ltp > 0 else 0.0,
            current_value=round(cv, 2),
            pnl=round(pnl, 2),
            pnl_pct=round(pnl_pct, 2),
        ))
    return out


def parse_dhan_holdings_text(text: str, ltp_lookup=None) -> list[Holding]:
    """Parse ``portfolio_agent_tool(action="holdings")`` text into Holdings."""
    raw = str(text or "").strip()
    if not raw:
        return []
    payload = parse_json_payload(raw)
    if isinstance(payload, (list, dict)):
        parsed = normalize_holdings(payload)
        if parsed:
            return _apply_holding_valuation(parsed, ltp_lookup)
    holdings: list[Holding] = []
    seen: set[str] = set()
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw.replace("\r\n", "\n")) if b.strip()]
    for block in blocks:
        first = block.split("\n", 1)[0].strip()
        head = _DHAN_BLOCK_HEADER_RE.match(first)
        if not head:
            continue
        symbol = head.group("symbol").upper()
        if symbol in {"HOLDINGS", "PORTFOLIO", "TOTAL", "TOTALS"} or symbol in seen:
            continue
        qty_m = _DHAN_QTY_RE.search(block)
        avg_m = _DHAN_AVG_RE.search(block)
        inv_m = _DHAN_INVESTED_RE.search(block)
        if not qty_m or (not avg_m and not inv_m):
            continue
        try:
            qty = int(round(_num_str(qty_m.group(1))))
            avg_cost = _num_str(avg_m.group(1)) if avg_m else 0.0
            invested = _num_str(inv_m.group(1)) if inv_m else 0.0
        except ValueError:
            continue
        if qty <= 0 or symbol in seen:
            continue
        if avg_cost <= 0 and invested > 0:
            avg_cost = invested / qty
        if avg_cost <= 0:
            continue
        seen.add(symbol)
        exch_raw = str(head.group("exchange") or "").upper()
        exchange = _normalize_exchange(exch_raw) if exch_raw and exch_raw != "ALL" else "NSE"
        holdings.append(Holding(
            symbol=symbol,
            exchange=exchange,
            isin="",
            qty=qty,
            avg_cost=avg_cost,
            ltp=0.0,
            current_value=0.0,
            pnl=0.0,
            pnl_pct=0.0,
        ))
    return _apply_holding_valuation(holdings, ltp_lookup)


def _dhan_is_no_trades_text(text: str) -> bool:
    raw = str(text or "").strip()
    return bool(
        _DHAN_NO_TRADES_RE.match(raw)
        or re.search(r"\bno\s+trades?\s+executed\b", raw, re.I)
        or re.search(r"\bno\s+(?:trades?|fills?)\s+found\b", raw, re.I)
    )


def parse_dhan_trades_text(text: str, from_date: str = "", to_date: str = "") -> list[Trade]:
    """Parse ``tradebook_agent_tool(action="list")`` output (best-effort text).

    Dhan returns a no-trades sentence on days without fills, JSON in some
    versions, or a block-per-symbol text listing. Anything unrecognized yields
    an empty list; the adapter raises ``MCP_UNPARSEABLE_TRADES`` when the text
    was neither a no-trades message nor parseable.
    """
    raw = str(text or "").strip()
    if not raw or _dhan_is_no_trades_text(raw):
        return []
    payload = parse_json_payload(raw)
    if isinstance(payload, (list, dict)):
        trades = normalize_trades(payload, from_date, to_date)
        if trades:
            return trades
    lines = raw.replace("\r\n", "\n").split("\n")
    ticker_re = re.compile(r"^(?P<symbol>[A-Z][A-Z0-9&\-\.]{1,24})(?:\s*\((?P<exchange>[A-Z_]+)\))?$")
    skip_symbols = {
        "BUY", "SELL", "BOUGHT", "SOLD", "NSE", "BSE", "ALL", "ORDER", "ORDERS",
        "TRADE", "TRADES", "TOTAL", "TODAY",
    }
    segments: list[tuple[str, list[str]]] = []
    symbol = ""
    buf: list[str] = []

    def flush() -> None:
        nonlocal buf, symbol
        if buf:
            segments.append((symbol, buf))
        buf = []
        symbol = ""

    for line in lines:
        s = line.strip()
        if not s:
            continue
        m = ticker_re.match(s)
        if (
            m
            and m.group("symbol") not in skip_symbols
            and not re.match(r"^(?:order|trade|qty|price|date|time|side|status)\b", s, re.I)
        ):
            flush()
            symbol = m.group("symbol")
            buf = []
            continue
        buf.append(s)
    flush()

    trades: list[Trade] = []
    today = datetime.now().strftime("%Y-%m-%d")
    for symbol, seg_lines in segments:
        seg = "\n".join(seg_lines)
        if not symbol:
            sm = re.search(r"(?:Symbol|Trading\s*Symbol|Scrip)\s*[:\-]\s*([A-Z0-9&\-\.]+)", seg, re.I)
            if not sm:
                continue
            symbol = sm.group(1).upper()
        side_m = re.search(r"\b(BUY|SELL|BOUGHT|SOLD)\b", seg, re.I)
        if not side_m:
            continue
        action = "BUY" if side_m.group(1).upper() in {"BUY", "BOUGHT"} else "SELL"
        qty = 0.0
        price = 0.0
        qm = re.search(
            r"(?:Qty|Quantity|Traded\s*Qty|Traded\s*Quantity|Filled\s*Qty|Filled\s*Quantity)"
            r"\s*[:\-]?\s*([\d,]+(?:\.\d+)?)",
            seg, re.I,
        )
        pm = re.search(
            r"(?:Avg(?:\.|erage)?\s*(?:Price|Cost)|Trade\s*Price|Price|Rate)"
            r"\s*[:\-]?\s*(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)",
            seg, re.I,
        )
        if qm:
            qty = _num_str(qm.group(1))
        if pm:
            price = _num_str(pm.group(1))
        if qty <= 0 or price <= 0:
            combined = re.search(
                r"\b(?:BUY|SELL|BOUGHT|SOLD)\b\s*[:\-]?\s*([\d,]+(?:\.\d+)?)"
                r"\s*(?:shares?|qty|units?)?\s*(?:@|at)\s*(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)",
                seg, re.I,
            )
            if combined:
                qty = _num_str(combined.group(1))
                price = _num_str(combined.group(2))
        if qty <= 0 or price <= 0:
            continue
        date_m = re.search(r"(\d{4}-\d{2}-\d{2})", seg)
        trade_date = date_m.group(1) if date_m else today
        if not date_m:
            dm = re.search(r"\b(\d{2})[-/](\d{2})[-/](\d{4})\b", seg)
            if dm:
                trade_date = f"{dm.group(3)}-{dm.group(2)}-{dm.group(1)}"
        if from_date and trade_date < from_date:
            continue
        if to_date and trade_date > to_date:
            continue
        om = re.search(r"(?:Order\s*(?:ID|No\.?|#)|orderId)\s*[:\-]?\s*([A-Za-z0-9\-]+)", seg, re.I)
        trades.append(Trade(
            date=trade_date,
            symbol=symbol.upper(),
            exchange="NSE",
            action=action,
            qty=int(round(qty)),
            price=float(price),
            order_id=om.group(1) if om else "",
        ))
    return trades


# ── Open positions (F&O / intraday / MTF) ────────────────────────────────────

_DHAN_NO_POSITIONS_RE = re.compile(r"\bno\s+open\s+positions?\b|\bno\s+positions?\b", re.I)


def _dhan_is_no_positions_text(text: str) -> bool:
    return bool(_DHAN_NO_POSITIONS_RE.search(str(text or "")))


def _normalize_positions_from_rows(rows: list) -> list[Position]:
    out: list[Position] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        symbol = str(_pick(row, _SYMBOL_KEYS) or "").strip().upper()
        if not symbol:
            continue
        qty_raw = _to_float(
            _pick(row, ("net_quantity", "netqty", "net_qty", "quantity", "qty")), 0.0
        ) or 0.0
        qty_int = int(round(qty_raw))
        if qty_int == 0:
            continue
        avg = _to_float(
            _pick(row, (
                "average_price", "avg_price", "avgprice", "avg_cost", "avgcost",
                "average_buy_price", "buy_avg", "avgnetprice", "net_avg", "net_avg_price",
                "averageprice", "netprice", "cost_price",
            )), 0.0,
        ) or 0.0
        if avg <= 0:
            avg = _to_float(_pick(row, ("average_sell_price", "sell_avg", "sellavgprice")), 0.0) or 0.0
        ltp = _to_float(
            _pick(row, ("ltp", "last_price", "lastprice", "last_traded_price", "current_market_price", "currentmarketprice")), 0.0
        ) or 0.0
        mult = _to_float(_pick(row, ("multiplier", "lot_size", "lotsize")), 1.0) or 1.0
        if mult <= 0:
            mult = 1.0
        pnl = _to_float(
            _pick(row, (
                "unrealized_pnl", "unrealised_pnl", "unrealizedprofit", "unrealised", "pnl",
                "unrealized_profit", "unrealised_profit",
            )),
            None,
        )
        if pnl is None:
            ref = ltp if ltp > 0 else avg
            pnl = (ref - avg) * qty_raw * mult
        exchange = _normalize_exchange(_pick(row, _EXCHANGE_KEYS), "NSE")
        product = str(_pick(row, ("product", "product_type", "producttype")) or "").strip().upper()
        segment = str(_pick(row, ("segment", "exchange_segment", "exchangesegment", "exchseg")) or "").strip()
        out.append(Position(
            symbol=symbol,
            exchange=exchange,
            qty=qty_int,
            avg_cost=round(float(avg), 4),
            ltp=round(float(ltp), 2),
            pnl=round(float(pnl), 2),
            product=product,
            segment=segment,
        ))
    return out


def _hdfc_holdings_rows(connection: dict) -> list[Holding]:
    """HDFC fetchHoldings with retry: the MCP session occasionally returns
    ``{"status":"","data":{"holdings":null}}``; that must not wipe holdings."""
    last_error = ""
    for attempt in range(3):
        try:
            _, text = _hdfc_call(connection, "fetchHoldings", {})
        except MCPAuthError:
            raise
        except MCPBrokerError as exc:
            last_error = str(exc)
            time.sleep(0.6 * (attempt + 1))
            continue
        payload = parse_json_payload(text)
        data = payload.get("data") if isinstance(payload, dict) else None
        rows = data.get("holdings") if isinstance(data, dict) else data
        status_ok = not isinstance(payload, dict) or payload.get("status") == "success"
        if isinstance(rows, list) and (rows or status_ok):
            return normalize_holdings(rows)
        last_error = _sanitize_error(
            payload.get("message") if isinstance(payload, dict) and payload.get("message") else text
        ) or "empty holdings payload"
        time.sleep(0.6 * (attempt + 1))
    raise MCPBrokerError(
        f"HDFC Sky holdings response was empty ({last_error}); try sync again.",
        code="MCP_EMPTY_RESPONSE",
        status_code=502,
    )


def _hdfc_positions(connection: dict) -> list[Position]:
    """HDFC netwise (historical) + live positions, deduped by symbol/product/segment."""
    merged: list[Position] = []
    seen: set[tuple] = set()
    for ptype in ("historical", "live"):
        try:
            _, text = _hdfc_call(connection, "fetchPositions", {"type": ptype})
        except MCPAuthError:
            raise
        except MCPBrokerError:
            continue
        payload = parse_json_payload(text)
        data = payload.get("data") if isinstance(payload, dict) else payload
        rows = data if isinstance(data, list) else (data.get("positions") if isinstance(data, dict) else [])
        if not isinstance(rows, list):
            continue
        for pos in _normalize_positions_from_rows(rows):
            key = (pos.symbol, pos.exchange, pos.product, pos.segment)
            if key in seen:
                continue
            seen.add(key)
            merged.append(pos)
    return merged


def _kite_positions(connection: dict) -> list[Position]:
    rows = _kite_paginated_rows(connection, "portfolio", {"mode": "positions"})
    net_rows = [r for r in rows if str(r.get("view") or "net").strip().lower() == "net"]
    out: list[Position] = []
    seen: set[tuple] = set()
    for pos in _normalize_positions_from_rows(net_rows):
        key = (pos.symbol, pos.exchange, pos.product)
        if key in seen:
            continue
        seen.add(key)
        out.append(pos)
    return out


def parse_dhan_positions_text(text: str) -> list[Position]:
    """Best-effort parser for Dhan ``portfolio_agent_tool(action="positions")``.

    The live no-positions message is verified ("No open positions."); non-empty
    text layout follows the same block style as holdings and is parsed
    tolerantly. Unparseable non-empty output is surfaced by the adapter.
    """
    raw = str(text or "").strip()
    if not raw or _dhan_is_no_positions_text(raw):
        return []
    payload = parse_json_payload(raw)
    if isinstance(payload, (list, dict)):
        rows = _records_from_payload(payload, ("positions", "data", "results", "result", "rows", "items"))
        if rows:
            return _normalize_positions_from_rows(rows)
    positions: list[Position] = []
    header_re = re.compile(r"^(?P<symbol>[A-Z0-9&\-\. ]{1,48}?)\s*(?:\((?P<tag>[A-Z_/ ]+)\))?$")
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw.replace("\r\n", "\n")) if b.strip()]
    for block in blocks:
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        head = header_re.match(lines[0])
        if not head:
            continue
        symbol = head.group("symbol").strip().upper()
        if "POSITION" in symbol or symbol in {"TOTAL", "NET"}:
            continue
        tag = str(head.group("tag") or "").strip().upper()
        seg = "\n".join(lines[1:])
        qm = re.search(r"(?:Net\s*Qty|Net\s*Quantity|Qty|Quantity)\s*[:\-]?\s*(-?[\d,]+(?:\.\d+)?)", seg, re.I)
        if not qm:
            continue
        try:
            qty = int(round(_num_str(qm.group(1))))
        except ValueError:
            continue
        if qty == 0:
            continue
        am = re.search(
            r"(?:Avg(?:\.|erage)?\s*(?:Price|Cost)|Net\s*Avg|Buy\s*Avg|Sell\s*Avg)"
            r"\s*[:\-]?\s*(?:₹|Rs\.?|INR)?\s*(-?[\d,]+(?:\.\d+)?)",
            seg, re.I,
        )
        lm = re.search(r"(?:LTP|Last\s*Price|Market\s*Price)\s*[:\-]?\s*(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)", seg, re.I)
        pm = re.search(
            r"(?:P&?L|Unrealized\s*P&?L|Unrealised\s*P&?L|Profit\s*/\s*Loss)"
            r"\s*[:\-]?\s*(?:₹|Rs\.?|INR)?\s*(-?[\d,]+(?:\.\d+)?)",
            seg, re.I,
        )
        avg = _num_str(am.group(1)) if am else 0.0
        ltp = _num_str(lm.group(1)) if lm else 0.0
        if avg <= 0 and ltp <= 0:
            continue
        if avg <= 0:
            avg = ltp
        pnl = _num_str(pm.group(1)) if pm else (ltp - avg) * qty
        prm = (
            re.search(r"Product\s*[:\-]?\s*([A-Z]+)", seg, re.I)
            or re.search(r"\b(CNC|MIS|NRML|MTF|MARGIN|INTRADAY)\b", seg, re.I)
            or re.search(r"\b(CNC|MIS|NRML|MTF|MARGIN|INTRADAY)\b", tag, re.I)
        )
        product = prm.group(1).upper() if prm else (tag or "NRML")
        exchange = "NSE"
        tag_head = tag.split("_")[0] if tag else ""
        if tag_head in {"NSE", "BSE", "NFO", "BFO", "MCX", "CDS"}:
            exchange = _normalize_exchange(tag_head)
        positions.append(Position(
            symbol=symbol, exchange=exchange, qty=qty,
            avg_cost=round(avg, 4), ltp=round(ltp, 2), pnl=round(float(pnl), 2),
            product=product, segment=tag,
        ))
    return positions


def _kite_paginated_rows(connection: dict, tool: str, base_args: dict) -> list[dict]:
    """Collect read-only Kite MCP rows across pages (``data`` + ``pagination``)."""
    rows: list[dict] = []
    start = 0
    limit = 500
    for _ in range(50):
        args = {**base_args, "from": start, "limit": limit}
        result, _ = _kite_call(connection, tool, args)
        payload = result_payload(result)
        batch: list = []
        pagination: dict = {}
        if isinstance(payload, dict):
            if isinstance(payload.get("data"), list):
                batch = payload["data"]
            if isinstance(payload.get("pagination"), dict):
                pagination = payload["pagination"]
        elif isinstance(payload, list):
            batch = payload
        rows.extend(row for row in batch if isinstance(row, dict))
        if not pagination.get("has_more"):
            break
        try:
            returned = int(pagination.get("returned") or len(batch))
        except (TypeError, ValueError):
            returned = len(batch)
        if returned <= 0:
            break
        start += returned
    return rows


# ── BrokerAdapter over an MCP connection ─────────────────────────────────────

class McpBrokerAdapter(BrokerAdapter):
    """Read-only BrokerAdapter backed by an active MCP connection."""

    def __init__(self, connection: dict):
        self.provider = validate_provider(str(connection.get("provider") or ""))
        self._connection = dict(connection)

    def _conn(self) -> dict:
        conn = _require_connection(self.provider)
        self._connection = conn
        return conn

    def ping(self) -> bool:
        try:
            conn = self._conn()
            if self.provider == "hdfc-sky":
                _hdfc_call(conn, "fetchMargin", {})
                return True
            if self.provider == "zerodha-kite":
                _, text = _kite_call(conn, "session", {"mode": "status"})
                payload = parse_json_payload(text)
                return not (isinstance(payload, dict) and payload.get("authenticated") is False)
            if self.provider in DYNAMIC_OAUTH_PROVIDERS:
                token = _oauth_access_token(self.provider, conn)
                MCPHttpClient(
                    _oauth_conf(self.provider)["mcp_url"],
                    headers={"Authorization": f"Bearer {token}"},
                ).list_tools()
                return True
            if self.provider == "kotak-neo":
                _kotak_call(conn, "get_limits", {})
                return True
            if self.provider == "motilal-oswal":
                _mosl_call(conn, "mosl_get_profile", {})
                return True
            token = _oauth_access_token("dhan", conn)
            MCPHttpClient(DHAN_MCP_URL, headers={"Authorization": f"Bearer {token}"}).list_tools()
            return True
        except MCPBrokerError:
            return False

    def get_holdings(self) -> list[Holding]:
        conn = self._conn()
        if self.provider == "hdfc-sky":
            return _hdfc_holdings_rows(conn)
        if self.provider == "zerodha-kite":
            rows = _kite_paginated_rows(conn, "portfolio", {"mode": "holdings", "type": "full"})
            return normalize_holdings(rows)
        if self.provider in DYNAMIC_OAUTH_PROVIDERS:
            return _dynamic_holdings(self.provider, conn)
        if self.provider == "kotak-neo":
            return _kotak_holdings(conn)
        if self.provider == "motilal-oswal":
            return _mosl_holdings(conn)
        _, text = _dhan_action_call(conn, "portfolio_agent_tool", "holdings")
        if not text.strip():
            return []
        payload = parse_json_payload(text)
        if isinstance(payload, list) and not payload:
            return []
        holdings = parse_dhan_holdings_text(text)
        if holdings:
            return holdings
        if _DHAN_EMPTY_HOLDINGS_RE.search(text):
            return []
        raise MCPBrokerError(
            "Dhan MCP holdings response could not be parsed; cannot sync holdings automatically.",
            code="MCP_UNPARSEABLE_PORTFOLIO",
            status_code=502,
        )

    def get_positions(self) -> list[Position]:
        conn = self._conn()
        if self.provider == "hdfc-sky":
            return _hdfc_positions(conn)
        if self.provider == "zerodha-kite":
            return _kite_positions(conn)
        if self.provider in DYNAMIC_OAUTH_PROVIDERS:
            return _dynamic_positions(self.provider, conn)
        if self.provider == "kotak-neo":
            return _kotak_positions(conn)
        if self.provider == "motilal-oswal":
            return _mosl_positions(conn)
        _, text = _dhan_action_call(conn, "portfolio_agent_tool", "positions")
        if _dhan_is_no_positions_text(text):
            return []
        positions = parse_dhan_positions_text(text)
        if not positions and text.strip():
            raise MCPBrokerError(
                "Dhan MCP positions response could not be parsed; check positions manually.",
                code="MCP_UNPARSEABLE_POSITIONS",
                status_code=502,
            )
        return positions

    def get_trade_history(self, from_date: str, to_date: str) -> list[Trade]:
        conn = self._conn()
        if self.provider == "hdfc-sky":
            _, text = _hdfc_call(conn, "fetchOrders", {"type": "completed"})
            return normalize_trades(parse_json_payload(text), from_date, to_date)
        if self.provider == "zerodha-kite":
            rows = _kite_paginated_rows(conn, "orders", {"mode": "list"})
            return normalize_trades(rows, from_date, to_date)
        if self.provider in DYNAMIC_OAUTH_PROVIDERS:
            return _dynamic_trades(self.provider, conn, from_date, to_date)
        if self.provider == "kotak-neo":
            try:
                _, text = _kotak_call(conn, "get_trade_book", {})
            except MCPAuthError:
                raise
            except MCPBrokerError:
                return []
            return normalize_trades(parse_json_payload(text), from_date, to_date)
        if self.provider == "motilal-oswal":
            try:
                _, text = _mosl_call(conn, "mosl_get_tradebook", {})
            except MCPAuthError:
                raise
            except MCPBrokerError:
                return []
            return normalize_trades(parse_json_payload(text), from_date, to_date)
        _, text = _dhan_action_call(conn, "tradebook_agent_tool", "list")
        trades = parse_dhan_trades_text(text, from_date, to_date)
        if trades:
            return trades
        if _dhan_is_no_trades_text(text):
            return []
        payload = parse_json_payload(text)
        if isinstance(payload, list) and not payload:
            return []
        raise MCPBrokerError(
            "Dhan MCP tradebook response could not be parsed; cannot import trades automatically.",
            code="MCP_UNPARSEABLE_TRADES",
            status_code=502,
        )
