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
from engines.broker.base import BrokerAdapter, Holding, Position, Trade
from engines.providers.fabric import Capability, ProviderFabric, default_provider_fabric
from engines.providers.dhan_auth import DhanAuthManager

logger = get_logger(__name__)

# ── Paths ──────────────────────────────────────────────────────────────────────

PORTFOLIO_DIR    = cfg.DATA_DIR / "portfolio"
BROKER_HOLDINGS  = PORTFOLIO_DIR / "broker_holdings.csv"   # combined snapshot (all connected brokers)
BROKER_POSITIONS = PORTFOLIO_DIR / "broker_positions.csv"  # combined open positions (F&O / intraday / MTF)
TRANSACTIONS_CSV = PORTFOLIO_DIR / "transactions.csv"
BROKER_AUTH      = PORTFOLIO_DIR / "broker_auth.json"     # gitignored via data/**/*.json
BROKER_KEY       = cfg.DATA_DIR / "auth" / "broker_credentials.key"
SYNC_LOG         = PORTFOLIO_DIR / "broker_sync_log.csv"

HOLDINGS_COLS = [
    "symbol", "exchange", "isin", "qty", "avg_cost",
    "ltp", "current_value", "pnl", "pnl_pct", "last_synced",
]
SNAPSHOT_COLS = ["broker"] + HOLDINGS_COLS
POSITION_COLS = [
    "broker", "symbol", "exchange", "product", "segment",
    "qty", "avg_cost", "ltp", "pnl", "last_synced",
]

TRANSACTION_COLS = ["date", "symbol", "action", "qty", "price", "notes"]


def broker_holdings_path(provider: str) -> Path:
    return PORTFOLIO_DIR / f"broker_holdings_{provider}.csv"


def broker_positions_path(provider: str) -> Path:
    return PORTFOLIO_DIR / f"broker_positions_{provider}.csv"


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
    try:
        from engines.broker import rest_brokers
        from engines.providers.fabric import ProviderConnection

        manifest_ids = {manifest.provider_id for manifest in fabric.manifests()}
        api_summary = rest_brokers.get_status_summary()
        for provider_id, info in (api_summary.get("providers") or {}).items():
            if not info.get("connected") or provider_id not in manifest_ids:
                continue
            try:
                fabric.upsert_connection(ProviderConnection(
                    connection_id=f"api-{provider_id}",
                    provider_id=provider_id,
                    display_name=f"{info.get('display_name') or provider_id} (read-only official API)",
                    auth_state="VALID",
                    connection_state="CONNECTED",
                    credential_reference="local-encrypted-broker-api-auth",
                    authorized_capabilities=frozenset(rest_brokers.provider_capabilities(provider_id)),
                    entitlement_state="ENTITLED",
                    health="HEALTHY",
                    limitations=("Read-only official Open API endpoints only; order endpoints are not implemented.",),
                ))
            except ValueError:
                logger.warning("[ProviderFabric] API provider not registered: %s", provider_id)
    except Exception as exc:  # noqa: BLE001 - fabric metadata must never break status
        logger.warning("[Broker] API provider-fabric connections unavailable: %s", type(exc).__name__)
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

def _atomic_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.csv")
    df.to_csv(tmp, index=False)
    shutil.move(str(tmp), str(path))


def _save_holdings(holdings: list[Holding], broker: str = "csv") -> None:
    """Persist one broker's holdings snapshot to ``broker_holdings_<broker>.csv``."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = [
        {
            "broker":        broker,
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
    df = pd.DataFrame(rows, columns=SNAPSHOT_COLS)
    _atomic_csv(df, broker_holdings_path(broker))
    logger.info("[Broker] Saved %d holdings for %s", len(holdings), broker)


def _save_positions(positions: list[Position], broker: str = "") -> None:
    """Persist one broker's open positions (F&O / intraday / MTF)."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = [
        {
            "broker":      broker,
            "symbol":      p.symbol,
            "exchange":    p.exchange,
            "product":     getattr(p, "product", "") or "",
            "segment":     getattr(p, "segment", "") or "",
            "qty":         p.qty,
            "avg_cost":    p.avg_cost,
            "ltp":         p.ltp,
            "pnl":         p.pnl,
            "last_synced": now,
        }
        for p in positions
    ]
    df = pd.DataFrame(rows, columns=POSITION_COLS)
    _atomic_csv(df, broker_positions_path(broker))
    logger.info("[Broker] Saved %d open positions for %s", len(positions), broker)


def _rebuild_combined_snapshot(providers: Optional[list[str]] = None, extra: tuple[str, ...] = ()) -> None:
    """Rebuild combined holdings/positions CSVs from per-broker snapshots.

    Defaults to every currently connected MCP provider, so disconnected brokers
    drop out of the combined portfolio while their cached files stay on disk.
    """
    if providers is None:
        providers = []
        try:
            from engines.broker import mcp_broker

            providers = list(mcp_broker.get_connected_connections().keys())
        except Exception:  # noqa: BLE001
            providers = []
        try:
            from engines.broker import rest_brokers

            providers.extend(rest_brokers.get_connected_connections().keys())
        except Exception:  # noqa: BLE001
            pass
    order = list(dict.fromkeys([*providers, *extra]))
    hold_frames: list[pd.DataFrame] = []
    pos_frames: list[pd.DataFrame] = []
    for provider in order:
        hp = broker_holdings_path(provider)
        if hp.exists():
            try:
                frame = pd.read_csv(hp)
                if not frame.empty:
                    hold_frames.append(frame)
            except Exception as exc:  # noqa: BLE001
                logger.warning("[Broker] Skipping unreadable holdings snapshot %s: %s", hp.name, type(exc).__name__)
        pp = broker_positions_path(provider)
        if pp.exists():
            try:
                frame = pd.read_csv(pp)
                if not frame.empty:
                    pos_frames.append(frame)
            except Exception as exc:  # noqa: BLE001
                logger.warning("[Broker] Skipping unreadable positions snapshot %s: %s", pp.name, type(exc).__name__)
    if hold_frames:
        combined_h = pd.concat(hold_frames, ignore_index=True)
    else:
        combined_h = pd.DataFrame(columns=SNAPSHOT_COLS)
    for col in SNAPSHOT_COLS:
        if col not in combined_h.columns:
            combined_h[col] = None
    _atomic_csv(combined_h[SNAPSHOT_COLS], BROKER_HOLDINGS)
    if pos_frames:
        combined_p = pd.concat(pos_frames, ignore_index=True)
    else:
        combined_p = pd.DataFrame(columns=POSITION_COLS)
    for col in POSITION_COLS:
        if col not in combined_p.columns:
            combined_p[col] = None
    _atomic_csv(combined_p[POSITION_COLS], BROKER_POSITIONS)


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


def _default_trade_window(from_date: str, to_date: str) -> tuple[str, str]:
    end = to_date or datetime.now().strftime("%Y-%m-%d")
    start = from_date or (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")
    return start, end


def _rebuild_portfolio_after_sync() -> None:
    try:
        from engines.portfolio.portfolio_engine import rebuild
        rebuild()
    except Exception as exc:  # noqa: BLE001
        logger.warning("[Broker] Portfolio rebuild after sync failed: %s", exc)


def _sync_adapter_provider(provider: str, display_name: str, adapter,
                           import_trades: bool, from_date: str, to_date: str,
                           *, report_provider: Optional[str] = None,
                           account_key: Optional[str] = None,
                           short_code: Optional[str] = None) -> dict:
    storage_key = provider
    broker_provider = report_provider or provider
    acct_key = account_key or storage_key
    try:
        holdings = adapter.get_holdings()
        _save_holdings(holdings, broker=storage_key)

        positions_count = 0
        positions_error = ""
        try:
            positions = adapter.get_positions()
            _save_positions(positions, broker=storage_key)
            positions_count = len(positions)
        except Exception as exc:  # noqa: BLE001 - positions are additive; holdings sync still succeeds
            positions_error = str(exc)
            logger.warning("[Broker] Positions sync failed for %s: %s", storage_key, exc)
            _save_positions([], broker=storage_key)

        trades_imported = 0
        if import_trades:
            start, end = _default_trade_window(from_date, to_date)
            trades = adapter.get_trade_history(start, end)
            trades_imported = _merge_trades(trades, broker=storage_key)

        _log_sync(storage_key, len(holdings), trades_imported, "DONE")
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return {
            "provider": broker_provider,
            "account_key": acct_key,
            "short_code": short_code or None,
            "display_name": display_name,
            "status": "DONE",
            "holdings_count": len(holdings),
            "positions_count": positions_count,
            "positions_error": positions_error,
            "trades_imported": trades_imported,
            "error": "",
            "last_synced": now,
        }
    except Exception as exc:  # noqa: BLE001
        logger.error("[Broker] Sync failed for %s: %s", storage_key, exc)
        _log_sync(storage_key, 0, 0, "FAILED", str(exc))
        return {
            "provider": broker_provider,
            "account_key": acct_key,
            "short_code": short_code or None,
            "display_name": display_name,
            "status": "FAILED",
            "holdings_count": 0,
            "positions_count": 0,
            "positions_error": "",
            "trades_imported": 0,
            "error": str(exc),
            "last_synced": None,
        }


def _sync_mcp_provider(mcp_broker, provider: str, connection: dict,
                       import_trades: bool, from_date: str, to_date: str) -> dict:
    provider_id = str(connection.get("provider") or provider)
    if hasattr(mcp_broker, "account_display_name"):
        display_name = mcp_broker.account_display_name(provider, connection)
    else:
        display_name = mcp_broker.PROVIDER_LABELS.get(provider_id, provider_id)
    account_key = str(connection.get("account_key") or provider)
    short_code = str(connection.get("short_code") or "") or None
    return _sync_adapter_provider(
        provider, display_name, mcp_broker.McpBrokerAdapter(connection),
        import_trades, from_date, to_date,
        report_provider=provider_id, account_key=account_key, short_code=short_code,
    )


def _sync_api_provider(rest_brokers, provider: str, connection: dict,
                       import_trades: bool, from_date: str, to_date: str) -> dict:
    provider_id = str(connection.get("provider") or provider)
    if hasattr(rest_brokers, "account_display_name"):
        display_name = rest_brokers.account_display_name(provider, connection)
    else:
        display_name = rest_brokers.PROVIDER_LABELS.get(provider_id, provider_id)
    account_key = str(connection.get("account_key") or provider)
    short_code = str(connection.get("short_code") or "") or None
    return _sync_adapter_provider(
        provider, display_name, rest_brokers.RestBrokerAdapter(connection),
        import_trades, from_date, to_date,
        report_provider=provider_id, account_key=account_key, short_code=short_code,
    )


def run(import_trades: bool = False,
        from_date: str = "",
        to_date: str = "",
        providers: Optional[list[str]] = None) -> dict:
    """
    Full sync: holdings + open positions (+ optional trade history) for EVERY
    connected MCP broker (Dhan / Zerodha Kite / HDFC Sky). Only when no MCP
    broker is connected does it fall back to the legacy encrypted REST flow.

    Returns status DONE (all succeeded), PARTIAL (some failed), FAILED, or
    NO_CREDENTIALS, with top-level totals and per-provider ``providers`` rows.
    """
    mcp_broker = None
    rest_brokers = None
    connected: dict[str, dict] = {}
    api_connected: dict[str, dict] = {}
    try:
        from engines.broker import mcp_broker as _mcp_broker
        mcp_broker = _mcp_broker
        connected = mcp_broker.get_connected_connections()
    except Exception as exc:  # noqa: BLE001 - never break legacy REST path
        logger.warning("[Broker] MCP connection lookup failed: %s", type(exc).__name__)
    try:
        from engines.broker import rest_brokers as _rest_brokers
        rest_brokers = _rest_brokers
        api_connected = rest_brokers.get_connected_connections()
    except Exception as exc:  # noqa: BLE001 - never break legacy REST path
        logger.warning("[Broker] Official API connection lookup failed: %s", type(exc).__name__)

    all_connected = {**connected, **api_connected}
    targets = [p for p in all_connected if p in (providers or all_connected.keys())]
    if all_connected and targets:
        result_rows = []
        for provider in targets:
            if provider in connected:
                result_rows.append(_sync_mcp_provider(
                    mcp_broker, provider, connected[provider], import_trades, from_date, to_date,
                ))
            else:
                result_rows.append(_sync_api_provider(
                    rest_brokers, provider, api_connected[provider], import_trades, from_date, to_date,
                ))
        _rebuild_combined_snapshot(list(all_connected.keys()))
        _rebuild_portfolio_after_sync()
        ok = [row for row in result_rows if row["status"] == "DONE"]
        failed = [row for row in result_rows if row["status"] != "DONE"]
        if not ok:
            status = "FAILED"
            error = failed[0]["error"] if failed else "Sync failed"
        elif failed:
            status = "PARTIAL"
            error = "; ".join(f"{row['provider']}: {row['error']}" for row in failed)
        else:
            status = "DONE"
            error = ""
        has_mcp = any(p in connected for p in targets)
        has_api = any(p in api_connected for p in targets)
        connection_mode = "mcp+api" if (has_mcp and has_api) else ("mcp" if has_mcp else "official_api")
        single_broker = result_rows[0].get("provider") if len(result_rows) == 1 else "multi"
        return {
            "status": status,
            "broker": single_broker,
            "brokers": targets,
            "connection_mode": connection_mode,
            "holdings_count": sum(row["holdings_count"] for row in result_rows),
            "positions_count": sum(row["positions_count"] for row in result_rows),
            "trades_imported": sum(row["trades_imported"] for row in result_rows),
            "error": error,
            "providers": result_rows,
        }

    # Legacy encrypted REST credential fallback (only when no MCP broker is connected)
    creds = load_credentials()
    if not creds:
        return {
            "status": "NO_CREDENTIALS",
            "error": "No broker connected. Connect a broker MCP in Settings.",
            "holdings_count": 0,
        }
    broker = str(creds.get("broker", "dhan")).lower()
    try:
        adapter = get_adapter(creds)
        if adapter is None:
            return {"status": "ERROR", "error": "Could not build adapter", "holdings_count": 0}
        holdings = adapter.get_holdings()
        _save_holdings(holdings, broker=broker)
        positions_count = 0
        positions_error = ""
        try:
            positions = adapter.get_positions()
            _save_positions(positions, broker=broker)
            positions_count = len(positions)
        except Exception as exc:  # noqa: BLE001
            positions_error = str(exc)
            _save_positions([], broker=broker)
        trades_imported = 0
        if import_trades:
            start, end = _default_trade_window(from_date, to_date)
            trades = adapter.get_trade_history(start, end)
            trades_imported = _merge_trades(trades, broker=broker)
        _rebuild_combined_snapshot([broker])
        _rebuild_portfolio_after_sync()
        _log_sync(broker, len(holdings), trades_imported, "DONE")
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        row = {
            "provider": broker,
            "display_name": broker,
            "status": "DONE",
            "holdings_count": len(holdings),
            "positions_count": positions_count,
            "positions_error": positions_error,
            "trades_imported": trades_imported,
            "error": "",
            "last_synced": now,
        }
        return {
            "status": "DONE",
            "broker": broker,
            "brokers": [broker],
            "connection_mode": "rest",
            "holdings_count": len(holdings),
            "positions_count": positions_count,
            "trades_imported": trades_imported,
            "error": "",
            "providers": [row],
        }
    except Exception as exc:
        logger.error("[Broker] Sync failed: %s", exc)
        _log_sync(broker, 0, 0, "FAILED", str(exc))
        return {"status": "FAILED", "error": str(exc), "holdings_count": 0}


def load_broker_holdings(broker: Optional[str] = None) -> pd.DataFrame:
    """Load synced holdings: combined snapshot (default) or one broker's snapshot."""
    path = broker_holdings_path(broker) if broker else BROKER_HOLDINGS
    if not path.exists():
        return pd.DataFrame(columns=SNAPSHOT_COLS)
    try:
        df = pd.read_csv(path)
    except Exception:
        return pd.DataFrame(columns=SNAPSHOT_COLS)
    if "broker" not in df.columns and broker:
        df["broker"] = broker
    return df


def load_broker_positions(broker: Optional[str] = None) -> pd.DataFrame:
    """Load synced open positions (F&O / intraday / MTF): all brokers or one."""
    path = broker_positions_path(broker) if broker else BROKER_POSITIONS
    if not path.exists():
        return pd.DataFrame(columns=POSITION_COLS)
    try:
        df = pd.read_csv(path)
    except Exception:
        return pd.DataFrame(columns=POSITION_COLS)
    if "broker" not in df.columns and broker:
        df["broker"] = broker
    return df


def _snapshot_stats(path: Path) -> tuple[int, Optional[str]]:
    if not path.exists():
        return 0, None
    try:
        df = pd.read_csv(path)
    except Exception:
        return 0, None
    if df.empty:
        return 0, None
    synced = None
    if "last_synced" in df.columns:
        vals = df["last_synced"].dropna().astype(str)
        if not vals.empty:
            synced = vals.max()
    return len(df), synced


def _mcp_status_summary() -> dict:
    providers: dict = {}
    active = None
    accounts: list[dict] = []
    active_account = None
    try:
        from engines.broker import mcp_broker

        summary = mcp_broker.get_status_summary()
        providers.update(summary.get("providers") or {})
        active = summary.get("active_provider")
        accounts = list(summary.get("accounts") or [])
        active_account = summary.get("active_account")
    except Exception as exc:  # noqa: BLE001 - MCP status must never break /status
        logger.warning("[Broker] MCP status unavailable: %s", type(exc).__name__)
    try:
        from engines.broker import rest_brokers

        summary = rest_brokers.get_status_summary()
        providers.update(summary.get("providers") or {})
        accounts.extend(summary.get("accounts") or [])
        if not active:
            active = summary.get("active_provider")
        if not active_account:
            active_account = summary.get("active_account")
    except Exception as exc:  # noqa: BLE001 - API status must never break /status
        logger.warning("[Broker] Official API status unavailable: %s", type(exc).__name__)
    # Only one active provider across both stores: prefer the MCP active_provider
    # when it is connected, otherwise the API active_provider.
    for pid, info in providers.items():
        info["active"] = bool(info.get("connected")) and pid == active
    return {
        "providers": providers,
        "active_provider": active,
        "accounts": accounts,
        "active_account": active_account,
    }


def get_status() -> dict:
    """Return multi-broker connection + sync status for the API."""
    creds = load_credentials()
    mcp_summary = _mcp_status_summary()
    mcp_providers = mcp_summary.get("providers") or {}
    active_provider = mcp_summary.get("active_provider")
    connected_mcp_ids = [pid for pid, info in mcp_providers.items() if info.get("connected")]
    mcp_connected = bool(connected_mcp_ids)
    active_mcp = mcp_providers.get(active_provider) if active_provider else None

    mcp_accounts = mcp_summary.get("accounts") or []
    account_rows: list[dict] = []
    accounts_by_provider: dict[str, list[dict]] = {}
    for acc in mcp_accounts:
        akey = str(acc.get("account_key") or acc.get("provider") or "")
        if not akey:
            continue
        hcount_acc, acc_last = _snapshot_stats(broker_holdings_path(akey))
        pcount_acc, _ = _snapshot_stats(broker_positions_path(akey))
        row = {
            "provider": acc.get("provider") or akey,
            "account_key": akey,
            "short_code": acc.get("short_code"),
            "label": acc.get("label"),
            "display_name": acc.get("account_display_name") or acc.get("display_name") or akey,
            "connected": bool(acc.get("connected")),
            "requires_reauth": bool(acc.get("requires_reauth")),
            "active": bool(acc.get("active")),
            "holdings_count": hcount_acc,
            "positions_count": pcount_acc,
            "last_synced": acc_last,
            "last_error": acc.get("last_error"),
        }
        account_rows.append(row)
        accounts_by_provider.setdefault(row["provider"], []).append(row)

    brokers: list[dict] = []
    for pid, info in mcp_providers.items():
        provider_accounts = accounts_by_provider.get(pid) or []
        if provider_accounts:
            hcount = sum(int(a.get("holdings_count") or 0) for a in provider_accounts)
            pcount = sum(int(a.get("positions_count") or 0) for a in provider_accounts)
            synced_vals = [a.get("last_synced") for a in provider_accounts if a.get("last_synced")]
            broker_last_synced = max(synced_vals) if synced_vals else None
        else:
            hcount, broker_last_synced = _snapshot_stats(broker_holdings_path(pid))
            pcount, _ = _snapshot_stats(broker_positions_path(pid))
        brokers.append({
            "provider": pid,
            "display_name": info.get("display_name") or pid,
            "connected": bool(info.get("connected")),
            "requires_reauth": bool(info.get("requires_reauth")),
            "active": pid == active_provider and bool(info.get("connected")),
            "holdings_count": hcount,
            "positions_count": pcount,
            "last_synced": broker_last_synced,
            "last_error": info.get("last_error"),
            "account_count": len(provider_accounts),
        })

    holdings_count, combined_last_synced = _snapshot_stats(BROKER_HOLDINGS)
    positions_count, _ = _snapshot_stats(BROKER_POSITIONS)
    if not holdings_count:
        holdings_count = sum(int(b.get("holdings_count") or 0) for b in brokers)
    synced_candidates = [b["last_synced"] for b in brokers if b.get("last_synced")]
    if combined_last_synced:
        synced_candidates.append(combined_last_synced)
    last_synced = max(synced_candidates) if synced_candidates else None

    if mcp_connected:
        connected = True
        broker = active_provider or connected_mcp_ids[0]
        active_mode = str((active_mcp or mcp_providers.get(broker) or {}).get("mode") or "mcp")
        connection_mode = "official_api" if active_mode == "official_api" else "mcp"
        credentials_set_at = (active_mcp or mcp_providers.get(broker) or {}).get("connected_at")
        fabric_mode = "OFFICIAL_API_CONNECTED" if connection_mode == "official_api" else "MCP_CONNECTED"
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
        "positions_count": positions_count,
        "last_synced":    last_synced,
        "connection_mode": connection_mode,
        "mcp_active_provider": active_provider if mcp_connected else None,
        "mcp_connections": mcp_providers,
        "brokers": brokers,
        "accounts": account_rows,
        "active_account": mcp_summary.get("active_account") if mcp_connected else None,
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
    keyl_csv  = cfg.INTELLIGENCE_DIR / "key_levels.csv"

    bull = _read_optional_csv(bull_csv)
    bull_cols = ["symbol", "label", "bull_run_score"] + (["sector"] if "sector" not in df.columns else [])
    if bull is not None and set(bull_cols).issubset(bull.columns):
        bull = bull[bull_cols].copy()
        bull["symbol"] = bull["symbol"].astype(str).str.strip().str.upper()
        df = df.merge(bull.drop_duplicates("symbol"), on="symbol", how="left")

    if "sector" not in df.columns:
        df["sector"] = None
    data_dir = getattr(cfg, "DATA_DIR", None)
    cls_path = (data_dir / "reference" / "company_classification_v5.csv") if data_dir else None
    cls = _read_optional_csv(cls_path) if cls_path is not None else None
    if cls is not None and {"SYMBOL", "SECTOR"}.issubset(cls.columns):
        cls = cls[["SYMBOL", "SECTOR"]].copy()
        cls["SYMBOL"] = cls["SYMBOL"].astype(str).str.strip().str.upper()
        cls_map = dict(zip(cls["SYMBOL"], cls["SECTOR"].astype(str)))
        missing = (
            df["sector"].isna()
            | df["sector"].astype(str).str.strip().isin(["", "nan", "None"])
        )
        df.loc[missing, "sector"] = df.loc[missing, "symbol"].map(cls_map)

    ml_parts: list[pd.DataFrame] = []
    for ml_path in (ml_csv, cfg.INTELLIGENCE_DIR / "ml_scores_combined.csv"):
        src = _read_optional_csv(ml_path)
        if src is not None and {"symbol", "ml_bull_run_score"}.issubset(src.columns):
            part = src[["symbol", "ml_bull_run_score"]].copy()
            part["symbol"] = part["symbol"].astype(str).str.strip().str.upper()
            ml_parts.append(part.drop_duplicates("symbol"))
    if ml_parts:
        ml = pd.concat(ml_parts, ignore_index=True).drop_duplicates("symbol", keep="last")
        df = df.merge(ml, on="symbol", how="left")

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

    keyl = _read_optional_csv(keyl_csv)
    if keyl is not None and {"symbol", "stop_loss", "target_1atr", "target_2atr"}.issubset(keyl.columns):
        keyl = keyl[["symbol", "stop_loss", "target_1atr", "target_2atr"]].copy()
        keyl["symbol"] = keyl["symbol"].astype(str).str.strip().str.upper()
        df = df.merge(keyl.drop_duplicates("symbol"), on="symbol", how="left")

    for col in ("label", "bull_run_score", "ml_bull_run_score", "confidence_score",
                "rotation_signal", "stop_loss", "target_1atr", "target_2atr"):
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
