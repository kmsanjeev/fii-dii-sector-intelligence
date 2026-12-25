"""
Broker Sync Engine -- Phase 22

Orchestrates:
  1. Load a selected provider adapter (Dhan API or CSV fallback)
  2. Fetch holdings + optional trade history
  3. Persist to broker_holdings.csv
  4. Merge trade history into portfolio transactions.csv (with dedup)
  5. Trigger Phase 20 portfolio rebuild

Credentials live in data/portfolio/broker_auth.json (gitignored, never in .env).
Run:  py -3.11 -m engines.broker.sync_engine
"""

import json
import base64
import hashlib
import os
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import pandas as pd
from cryptography.fernet import Fernet, InvalidToken

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger
from engines.broker.base import BrokerAdapter, Holding, Trade
from engines.providers.fabric import Capability, ProviderFabric, default_provider_fabric
from engines.providers.dhan_auth import DhanAuthManager

logger = get_logger(__name__)

# ── Paths ──────────────────────────────────────────────────────────────────────

PORTFOLIO_DIR    = cfg.DATA_DIR / "portfolio"
BROKER_HOLDINGS  = PORTFOLIO_DIR / "broker_holdings.csv"
TRANSACTIONS_CSV = PORTFOLIO_DIR / "transactions.csv"
BROKER_AUTH      = PORTFOLIO_DIR / "broker_auth.json"     # gitignored via data/**/*.json
BROKER_KEY       = cfg.DATA_DIR / "auth" / "broker_credentials.key"
SYNC_LOG         = PORTFOLIO_DIR / "broker_sync_log.csv"

HOLDINGS_COLS = [
    "symbol", "exchange", "isin", "qty", "avg_cost",
    "ltp", "current_value", "pnl", "pnl_pct", "last_synced",
]

TRANSACTION_COLS = ["date", "symbol", "action", "qty", "price", "notes"]


def get_provider_fabric() -> ProviderFabric:
    """Return policy metadata without reading or exposing provider secrets."""
    fabric = default_provider_fabric()
    creds = load_credentials()
    auth_manager = DhanAuthManager()
    dhan_configured = auth_manager.has_credentials()
    if creds or dhan_configured:
        provider_id = str((creds or {}).get("broker", "dhan")).lower()
        state = auth_manager.read_validation_state() if provider_id == "dhan" else {}
        state_caps = set()
        for value in state.get("validated_capabilities", []):
            try:
                state_caps.add(Capability(str(value)))
            except ValueError:
                continue
        capabilities = frozenset({
            Capability.HOLDINGS, Capability.POSITIONS, Capability.FUNDS,
            Capability.TRADES, Capability.ORDER_HISTORY,
        } | state_caps)
        data_plan = str(state.get("data_plan", "UNKNOWN")).upper()
        authenticated = bool(state.get("authenticated"))
        validated = bool(authenticated and state.get("runtime_health") == "HEALTHY")
        try:
            from engines.providers.fabric import ProviderConnection
            fabric.upsert_connection(ProviderConnection(
                connection_id=f"local-{provider_id}",
                provider_id=provider_id,
                display_name=f"Configured {provider_id}",
                auth_state="VALID" if authenticated else "CONFIGURED",
                connection_state="CONNECTED" if authenticated else "AVAILABLE",
                credential_reference="local-encrypted-broker-auth",
                authorized_capabilities=capabilities,
                entitlement_state="ENTITLED" if data_plan == "ACTIVE" else "ENTITLEMENT_REQUIRED" if data_plan not in {"", "UNKNOWN"} else "UNKNOWN",
                health="HEALTHY" if validated else "ENTITLEMENT_BLOCKED" if data_plan not in {"", "UNKNOWN", "ACTIVE"} else "UNKNOWN",
                limitations=("Health and data entitlement are provider-specific and must be validated by the adapter.",),
            ))
        except ValueError:
            logger.warning("[ProviderFabric] Stored provider is not registered: %s", provider_id)
    try:
        from engines.broker import mcp_broker
        from engines.providers.fabric import ProviderConnection

        manifest_ids = {manifest.provider_id for manifest in fabric.manifests()}
        mcp_summary = mcp_broker.get_status_summary()
        for provider_id, info in (mcp_summary.get("providers") or {}).items():
            if not info.get("connected") or provider_id not in manifest_ids:
                continue
            try:
                fabric.upsert_connection(ProviderConnection(
                    connection_id=f"mcp-{provider_id}",
                    provider_id=provider_id,
                    display_name=f"{info.get('display_name') or provider_id} (read-only MCP)",
                    auth_state="VALID",
                    connection_state="CONNECTED",
                    credential_reference="local-encrypted-broker-mcp-auth",
                    authorized_capabilities=frozenset(mcp_broker.provider_capabilities(provider_id)),
                    entitlement_state="ENTITLED",
                    health="HEALTHY",
                    limitations=("Read-only MCP tool allowlist; order/alert tools are blocked.",),
                ))
            except ValueError:
                logger.warning("[ProviderFabric] MCP provider not registered: %s", provider_id)
    except Exception as exc:  # noqa: BLE001 - fabric metadata must never break status
        logger.warning("[Broker] MCP provider-fabric connections unavailable: %s", type(exc).__name__)
    return fabric


def resolve_provider(capability: str) -> dict:
    """Resolve a capability into a safe, serializable policy result."""
    try:
        requested = Capability(str(capability).upper())
    except ValueError:
        return {"capability": capability, "selected_provider": None, "reason": "UNKNOWN_CAPABILITY"}
    return get_provider_fabric().resolve(requested).__dict__


# ── Auth helpers ───────────────────────────────────────────────────────────────

def _mask_client_id(client_id: str) -> str:
    return (client_id[:4] + "****") if client_id else ""


def _derive_fernet_key(secret: str) -> bytes:
    return base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())


def _get_fernet() -> Fernet:
    env_secret = os.environ.get("VEDA_BROKER_CREDENTIAL_SECRET", "").strip()
    if env_secret:
        return Fernet(_derive_fernet_key(env_secret))

    BROKER_KEY.parent.mkdir(parents=True, exist_ok=True)
    if BROKER_KEY.exists():
        return Fernet(BROKER_KEY.read_bytes().strip())

    key = Fernet.generate_key()
    tmp = BROKER_KEY.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        f.write(key)
    shutil.move(str(tmp), str(BROKER_KEY))
    try:
        os.chmod(BROKER_KEY, 0o600)
    except OSError:
        pass
    return Fernet(key)


def _write_credentials_file(payload: dict) -> None:
    PORTFOLIO_DIR.mkdir(parents=True, exist_ok=True)
    tmp = BROKER_AUTH.with_suffix(".tmp.json")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    shutil.move(str(tmp), str(BROKER_AUTH))


def save_credentials(broker: str, client_id: str, access_token: str) -> None:
    """Persist broker credentials without leaving the access token in plaintext on disk."""
    now = datetime.now().isoformat()
    cipher = _get_fernet().encrypt(
        json.dumps(
            {
                "broker": broker,
                "client_id": client_id,
                "access_token": access_token,
                "set_at": now,
            }
        ).encode("utf-8")
    ).decode("utf-8")
    payload = {
        "version": 2,
        "broker": broker,
        "client_id_mask": _mask_client_id(client_id),
        "set_at": now,
        "ciphertext": cipher,
    }
    _write_credentials_file(payload)
    logger.info("[Broker] Credentials saved for broker=%s client=%s", broker, _mask_client_id(client_id))


def load_credentials() -> Optional[dict]:
    if not BROKER_AUTH.exists():
        return None
    try:
        with open(BROKER_AUTH, encoding="utf-8") as f:
            payload = json.load(f)
        if "ciphertext" in payload:
            decrypted = _get_fernet().decrypt(str(payload["ciphertext"]).encode("utf-8"))
            data = json.loads(decrypted.decode("utf-8"))
            data["set_at"] = payload.get("set_at", data.get("set_at"))
            return data
        if "client_id" in payload and "access_token" in payload:
            logger.warning("[Broker] Legacy plaintext broker credentials detected; migrating to encrypted local storage")
            save_credentials(
                str(payload.get("broker", "dhan")),
                str(payload.get("client_id", "")),
                str(payload.get("access_token", "")),
            )
            return load_credentials()
    except (InvalidToken, ValueError, TypeError, json.JSONDecodeError):
        return None
    except Exception:
        return None


def get_adapter(creds: Optional[dict] = None) -> Optional[BrokerAdapter]:
    """
    Build adapter from stored credentials.
    Returns None if no credentials saved.
    """
    if creds is None:
        creds = load_credentials()
    if not creds:
        return None

    broker = str(creds.get("broker", "dhan")).lower()
    if broker == "dhan":
        from engines.broker.dhan_adapter import DhanAdapter
        return DhanAdapter(creds["client_id"], creds["access_token"])
    if broker == "csv":
        from engines.broker.csv_adapter import CsvAdapter
        return CsvAdapter(
            holdings_csv = creds.get("holdings_csv", ""),
            trades_csv   = creds.get("trades_csv", ""),
        )
    raise ValueError(f"Unknown broker: {broker}")


# ── Sync logic ─────────────────────────────────────────────────────────────────

def _save_holdings(holdings: list[Holding]) -> None:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = [
        {
            "symbol":        h.symbol,
            "exchange":      h.exchange,
            "isin":          h.isin,
            "qty":           h.qty,
            "avg_cost":      h.avg_cost,
            "ltp":           h.ltp,
            "current_value": h.current_value,
            "pnl":           h.pnl,
            "pnl_pct":       h.pnl_pct,
            "last_synced":   now,
        }
        for h in holdings
    ]
    df  = pd.DataFrame(rows, columns=HOLDINGS_COLS)
    tmp = BROKER_HOLDINGS.with_suffix(".tmp.csv")
    PORTFOLIO_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(tmp, index=False)
    shutil.move(str(tmp), str(BROKER_HOLDINGS))
    logger.info("[Broker] Saved %d holdings to %s", len(holdings), BROKER_HOLDINGS)


def _merge_trades(trades: list[Trade], broker: str = "dhan") -> int:
    """
    Append new trades from broker into transactions.csv (dedup by date+symbol+action+qty+price).
    Returns count of new rows added.
    """
    if not trades:
        return 0

    new_rows = pd.DataFrame([{
        "date":   t.date,
        "symbol": t.symbol,
        "action": t.action,
        "qty":    t.qty,
        "price":  t.price,
        "notes":  f"{broker}:{t.order_id}" if t.order_id else "broker-import",
    } for t in trades])

    PORTFOLIO_DIR.mkdir(parents=True, exist_ok=True)

    if TRANSACTIONS_CSV.exists() and TRANSACTIONS_CSV.stat().st_size > 50:
        existing = pd.read_csv(TRANSACTIONS_CSV, dtype=str)
        combined = pd.concat([existing, new_rows], ignore_index=True)
        # Dedup on business key
        combined = combined.drop_duplicates(
            subset=["date", "symbol", "action", "qty", "price"]
        )
        added = len(combined) - len(existing)
    else:
        combined = new_rows
        added    = len(new_rows)

    if added > 0:
        tmp = TRANSACTIONS_CSV.with_suffix(".tmp.csv")
        combined.to_csv(tmp, index=False)
        shutil.move(str(tmp), str(TRANSACTIONS_CSV))
        logger.info("[Broker] Merged %d new trades into transactions.csv", added)

    return max(added, 0)


def _log_sync(broker: str, holdings_count: int, trades_imported: int,
              status: str, error: str = "") -> None:
    PORTFOLIO_DIR.mkdir(parents=True, exist_ok=True)
    header = not SYNC_LOG.exists()
    with open(SYNC_LOG, "a", encoding="utf-8") as f:
        if header:
            f.write("synced_at,broker,holdings_count,trades_imported,status,error\n")
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        err = error.replace('"', "'").replace("\n", " ")[:200]
        f.write(f'"{now}","{broker}",{holdings_count},{trades_imported},"{status}","{err}"\n')


def run(import_trades: bool = False,
        from_date: str = "",
        to_date: str = "") -> dict:
    """
    Full sync: holdings + optional trade history import.

    Prefers the active read-only broker MCP connection (Dhan MCP / Zerodha Kite
    MCP / HDFC Sky MCP) when one is connected; otherwise falls back to the legacy encrypted REST
    credential flow (``broker_auth.json``).

    Returns:
        dict with keys: broker, holdings_count, trades_imported, status, error
    """
    mcp_broker = None
    mcp_connection = None
    try:
        from engines.broker import mcp_broker as _mcp_broker
        mcp_broker = _mcp_broker
        mcp_connection = mcp_broker.get_active_connection()
    except Exception as exc:  # noqa: BLE001 - never break legacy REST path
        logger.warning("[Broker] MCP connection lookup failed: %s", type(exc).__name__)

    creds = None
    if mcp_connection:
        broker = str(mcp_connection.get("provider") or "dhan")
        connection_mode = "mcp"
    else:
        creds = load_credentials()
        if not creds:
            return {"status": "NO_CREDENTIALS", "error": "No broker credentials saved.", "holdings_count": 0}
        broker = creds.get("broker", "dhan")
        connection_mode = "rest"

    try:
        adapter = mcp_broker.McpBrokerAdapter(mcp_connection) if mcp_connection else get_adapter(creds)
        if adapter is None:
            return {"status": "ERROR", "error": "Could not build adapter", "holdings_count": 0}

        holdings = adapter.get_holdings()
        _save_holdings(holdings)

        trades_imported = 0
        if import_trades:
            end   = to_date   or datetime.now().strftime("%Y-%m-%d")
            start = from_date or (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")
            trades = adapter.get_trade_history(start, end)
            trades_imported = _merge_trades(trades, broker=broker)

        # Trigger portfolio rebuild so intelligence overlay is fresh
        try:
            from engines.portfolio.portfolio_engine import rebuild
            rebuild()
        except Exception as exc:
            logger.warning("[Broker] Portfolio rebuild after sync failed: %s", exc)

        _log_sync(broker, len(holdings), trades_imported, "DONE")
        return {
            "status":          "DONE",
            "broker":          broker,
            "connection_mode": connection_mode,
            "holdings_count":  len(holdings),
            "trades_imported": trades_imported,
            "error":           "",
        }

    except Exception as exc:
        logger.error("[Broker] Sync failed: %s", exc)
        _log_sync(broker, 0, 0, "FAILED", str(exc))
        return {"status": "FAILED", "error": str(exc), "holdings_count": 0}


def load_broker_holdings() -> pd.DataFrame:
    """Load last synced holdings from disk."""
    if not BROKER_HOLDINGS.exists():
        return pd.DataFrame(columns=HOLDINGS_COLS)
    return pd.read_csv(BROKER_HOLDINGS)


def _mcp_status_summary() -> dict:
    try:
        from engines.broker import mcp_broker

        return mcp_broker.get_status_summary()
    except Exception as exc:  # noqa: BLE001 - MCP status must never break /status
        logger.warning("[Broker] MCP status unavailable: %s", type(exc).__name__)
        return {"providers": {}, "active_provider": None}


def get_status() -> dict:
    """Return current connection + sync status for the API."""
    creds = load_credentials()
    mcp_summary = _mcp_status_summary()
    mcp_providers = mcp_summary.get("providers") or {}
    active_provider = mcp_summary.get("active_provider")
    active_mcp = mcp_providers.get(active_provider) if active_provider else None
    mcp_connected = bool(active_mcp and active_mcp.get("connected"))

    holdings_count = 0
    last_synced    = None

    if BROKER_HOLDINGS.exists():
        try:
            df = pd.read_csv(BROKER_HOLDINGS, usecols=["symbol", "last_synced"])
            holdings_count = len(df)
            if not df.empty:
                last_synced = str(df["last_synced"].iloc[0])
        except Exception:
            pass

    if mcp_connected:
        connected = True
        broker = active_provider
        connection_mode = "mcp"
        credentials_set_at = active_mcp.get("connected_at")
        fabric_mode = "MCP_CONNECTED"
    elif creds is not None:
        connected = True
        broker = creds.get("broker")
        connection_mode = "rest"
        credentials_set_at = creds.get("set_at")
        fabric_mode = "BROKER_CONNECTED"
    else:
        connected = False
        broker = None
        connection_mode = None
        credentials_set_at = None
        fabric_mode = "NO_BROKER"

    return {
        "connected":      connected,
        "broker":         broker,
        "client_id":      _mask_client_id(str(creds.get("client_id", ""))) if (creds and connection_mode == "rest") else None,
        "credentials_set_at": credentials_set_at,
        "holdings_count": holdings_count,
        "last_synced":    last_synced,
        "connection_mode": connection_mode,
        "mcp_active_provider": active_provider if mcp_connected else None,
        "mcp_connections": mcp_providers,
        "provider_fabric": {
            "mode": fabric_mode,
            "providers": [manifest.provider_id for manifest in get_provider_fabric().manifests()],
            "portfolio_import_available": True,
        },
    }


# ── Overlay intelligence on broker holdings ────────────────────────────────────

def _read_optional_csv(path: Path) -> Optional[pd.DataFrame]:
    """Best-effort CSV load for intelligence overlays; never raises."""
    if not path.exists():
        return None
    try:
        return pd.read_csv(path)
    except Exception as exc:  # noqa: BLE001 - an overlay must never break broker holdings
        logger.warning("[Broker] Skipping %s overlay: %s", path.name, type(exc).__name__)
        return None


def overlay_intelligence(holdings_df: pd.DataFrame) -> pd.DataFrame:
    """
    Join broker holdings with intelligence outputs.
    Same columns as Portfolio page for consistency. Each overlay source is
    optional and schema-tolerant: a missing/renamed column never breaks the
    /api/broker/holdings response.
    """
    if holdings_df.empty:
        return holdings_df

    df = holdings_df.copy()
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()

    bull_csv  = cfg.INTELLIGENCE_DIR / "bull_run_probability.csv"
    ml_csv    = cfg.INTELLIGENCE_DIR / "ml_bull_run_scores.csv"
    conf_csv  = cfg.INTELLIGENCE_DIR / "corporate_confidence_scores.csv"
    rot_csv   = cfg.INTELLIGENCE_DIR / "sector_rotation_intelligence.csv"

    bull = _read_optional_csv(bull_csv)
    bull_cols = ["symbol", "label", "bull_run_score"] + (["sector"] if "sector" not in df.columns else [])
    if bull is not None and set(bull_cols).issubset(bull.columns):
        bull = bull[bull_cols].copy()
        bull["symbol"] = bull["symbol"].astype(str).str.strip().str.upper()
        df = df.merge(bull.drop_duplicates("symbol"), on="symbol", how="left")

    ml = _read_optional_csv(ml_csv)
    if ml is not None and {"symbol", "ml_bull_run_score"}.issubset(ml.columns):
        ml = ml[["symbol", "ml_bull_run_score"]].copy()
        ml["symbol"] = ml["symbol"].astype(str).str.strip().str.upper()
        df = df.merge(ml.drop_duplicates("symbol"), on="symbol", how="left")

    conf = _read_optional_csv(conf_csv)
    if conf is not None and "symbol" in conf.columns:
        # Corporate confidence column was renamed to confidence_score_12m in
        # the current pipeline output; accept either name.
        score_col = next((c for c in ("confidence_score", "confidence_score_12m") if c in conf.columns), None)
        if score_col:
            conf = conf[["symbol", score_col]].copy()
            conf["symbol"] = conf["symbol"].astype(str).str.strip().str.upper()
            conf = conf.rename(columns={score_col: "confidence_score"})
            df = df.merge(conf.drop_duplicates("symbol"), on="symbol", how="left")

    rot = _read_optional_csv(rot_csv)
    if rot is not None and {"sector", "rotation_signal"}.issubset(rot.columns) and "sector" in df.columns:
        rot = rot[["sector", "rotation_signal"]].copy()
        rot["sector"] = rot["sector"].astype(str)
        df = df.merge(rot.drop_duplicates("sector"), on="sector", how="left")

    for col in ("label", "bull_run_score", "ml_bull_run_score", "confidence_score", "rotation_signal"):
        if col not in df.columns:
            df[col] = None

    df["key_signal"] = df.apply(_key_signal, axis=1)
    return df


def _key_signal(row) -> str:
    label   = str(row.get("label") or "")
    rot     = str(row.get("rotation_signal") or "")
    pnl_pct = float(row.get("pnl_pct") or 0)
    ann     = float(row.get("confidence_score") or 0)

    # Taxonomy fix (Phase V-DATA-2): was STRONG_CANDIDATE/AVOID, which
    # bull_run_probability_engine.py stopped producing a while back --
    # these two branches never fired. ACCUMULATION (a real current label,
    # distinct from the "ACCUMULATION" output text used below for EMERGING
    # positions) had no branch at all.
    if label == "BULL_RUN":                  return "STRONG BUY"
    if label == "MARKDOWN":                  return "REVIEW POSITION"
    if label == "EMERGING" and ann > 60:     return "MOMENTUM BUILDING"
    if rot   == "EARLY_ROTATION":            return "SECTOR ROTATING IN"
    if label == "ACCUMULATION":              return "BASE BUILDING"
    if label == "EMERGING":                  return "ACCUMULATION"
    if label == "WATCHLIST":                 return "WATCHLIST"
    if pnl_pct < -15:                        return "CONSIDER STOP LOSS"
    return "HOLD"


# ── CLI ────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    result = run(import_trades=False)
    print(f"Status:   {result['status']}")
    print(f"Holdings: {result['holdings_count']}")
    if result.get("error"):
        print(f"Error:    {result['error']}")
