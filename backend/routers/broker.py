"""
Broker Router -- Phase 22

GET  /api/broker/status          connection status + last sync
POST /api/broker/auth            save credentials (Dhan client_id + access_token)
POST /api/broker/sync            trigger live sync from Dhan
POST /api/broker/sync-trades     sync + import trade history into transactions.csv
GET  /api/broker/holdings        current broker holdings + intelligence overlay
POST /api/broker/import-csv      upload holdings/trades CSV (no API key needed)
DELETE /api/broker/auth          clear stored credentials
"""

import json
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from engines.broker import mcp_broker
from engines.common.logger import get_logger
from engines.broker.sync_engine import (
    save_credentials,
    get_status,
    run as sync_run,
    load_broker_holdings,
    load_broker_positions,
    overlay_intelligence,
    PORTFOLIO_DIR,
    BROKER_AUTH,
    get_provider_fabric,
    resolve_provider,
    _rebuild_combined_snapshot,
)

router = APIRouter(prefix="/api/broker", tags=["broker"])
logger = get_logger(__name__)


# ── Request models ─────────────────────────────────────────────────────────────

class AuthRequest(BaseModel):
    broker:       str = "dhan"
    client_id:    str
    access_token: str


class SyncTradesRequest(BaseModel):
    from_date: Optional[str] = None
    to_date:   Optional[str] = None


class ProviderResolutionRequest(BaseModel):
    capability: str


# ── Endpoints ──────────────────────────────────────────────────────────────────

@router.get("/status")
def broker_status():
    return get_status()


@router.get("/providers")
def providers():
    """Return broker-agnostic manifests; credentials are never returned."""
    return {
        "providers": [manifest.__dict__ for manifest in get_provider_fabric().manifests()],
        "connections": [connection.__dict__ for connection in get_provider_fabric().connections()],
        "execution": {"enabled": False, "reason": "ORDER_EXECUTE is prohibited by the current platform scope."},
    }


@router.post("/providers/resolve")
def resolve_market_provider(req: ProviderResolutionRequest):
    return resolve_provider(req.capability)


@router.post("/auth")
def save_broker_auth(req: AuthRequest):
    """Save broker credentials to broker_auth.json (never committed to git)."""
    if not req.client_id.strip() or not req.access_token.strip():
        raise HTTPException(status_code=400, detail="client_id and access_token are required")
    try:
        save_credentials(req.broker, req.client_id.strip(), req.access_token.strip())
        # Quick ping to validate
        from engines.broker.sync_engine import get_adapter, load_credentials
        adapter = get_adapter(load_credentials())
        valid = adapter.ping() if adapter else False
        return {
            "status":  "SAVED",
            "broker":  req.broker,
            "valid":   valid,
            "message": "Credentials saved and validated." if valid else "Saved but ping failed -- check client_id / access_token.",
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/sync")
def sync_holdings():
    """Pull holdings + open positions for every connected broker MCP."""
    result = sync_run(import_trades=False)
    if result["status"] == "NO_CREDENTIALS":
        raise HTTPException(status_code=400, detail="No broker connected. Connect a broker MCP in Settings.")
    if result["status"] == "FAILED":
        raise HTTPException(status_code=502, detail=result.get("error", "Sync failed"))
    return result


@router.post("/sync-trades")
def sync_with_trades(req: SyncTradesRequest):
    """Pull holdings/positions + import trade history for every connected broker."""
    result = sync_run(
        import_trades = True,
        from_date     = req.from_date or "",
        to_date       = req.to_date   or "",
    )
    if result["status"] == "NO_CREDENTIALS":
        raise HTTPException(status_code=400, detail="No broker connected. Connect a broker MCP in Settings.")
    if result["status"] == "FAILED":
        raise HTTPException(status_code=502, detail=result.get("error", "Sync failed"))
    return result


@router.get("/holdings")
def get_broker_holdings(broker: Optional[str] = None):
    """Return broker holdings with intelligence overlay.

    ``broker`` = provider id (``dhan`` / ``hdfc-sky`` / ``zerodha-kite``) for one
    broker's snapshot; omitted or ``all`` returns the combined snapshot.
    """
    provider = broker if broker and broker != "all" else None
    df = load_broker_holdings(provider)
    if df.empty:
        return {"holdings": [], "total": 0, "last_synced": None, "broker": broker or "all",
                "message": "No holdings synced yet. Click Sync to pull from broker."}
    enriched = overlay_intelligence(df)
    # to_json/loads normalises NaN → null and numpy scalars → JSON-native types.
    records  = json.loads(enriched.to_json(orient="records"))
    last_synced = None
    if "last_synced" in df.columns:
        vals = df["last_synced"].dropna().astype(str)
        if not vals.empty:
            last_synced = vals.max()
    return {
        "holdings":    records,
        "total":       len(records),
        "last_synced": last_synced,
        "broker":      broker or "all",
    }


@router.get("/positions")
def get_broker_positions(broker: Optional[str] = None):
    """Return open positions (F&O / intraday / MTF) for one broker or all."""
    provider = broker if broker and broker != "all" else None
    df = load_broker_positions(provider)
    if df.empty:
        return {"positions": [], "total": 0, "broker": broker or "all",
                "message": "No open positions synced."}
    records = json.loads(df.to_json(orient="records"))
    return {"positions": records, "total": len(records), "broker": broker or "all"}


@router.post("/import-csv")
async def import_csv(
    holdings_file: Optional[UploadFile] = File(default=None),
    trades_file:   Optional[UploadFile] = File(default=None),
):
    """
    Upload broker-exported CSV files without needing API credentials.
    holdings_file: positions export (symbol, qty, avg_cost, LTP)
    trades_file:   trade history export (optional)
    """
    from engines.broker.csv_adapter import CsvAdapter
    from engines.broker.sync_engine import _save_holdings, _merge_trades

    if not holdings_file and not trades_file:
        raise HTTPException(status_code=400, detail="Provide at least a holdings CSV file")

    tmp_holdings = tmp_trades = ""
    try:
        PORTFOLIO_DIR.mkdir(parents=True, exist_ok=True)

        if holdings_file:
            contents = await holdings_file.read()
            tmp_holdings = str(PORTFOLIO_DIR / f"_upload_holdings_{holdings_file.filename}")
            Path(tmp_holdings).write_bytes(contents)

        if trades_file:
            contents = await trades_file.read()
            tmp_trades = str(PORTFOLIO_DIR / f"_upload_trades_{trades_file.filename}")
            Path(tmp_trades).write_bytes(contents)

        adapter = CsvAdapter(holdings_csv=tmp_holdings, trades_csv=tmp_trades)
        holdings = adapter.get_holdings() if tmp_holdings else []
        if holdings:
            _save_holdings(holdings, broker="csv")
            _rebuild_combined_snapshot(extra=("csv",))

        trades_imported = 0
        if tmp_trades:
            trades = adapter.get_trade_history("1990-01-01", "2099-12-31")
            trades_imported = _merge_trades(trades)

        # Rebuild portfolio intelligence
        try:
            from engines.portfolio.portfolio_engine import rebuild
            rebuild()
        except Exception:
            pass

        return {
            "status":          "DONE",
            "holdings_count":  len(holdings),
            "trades_imported": trades_imported,
        }

    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        for tmp in (tmp_holdings, tmp_trades):
            if tmp:
                try:
                    Path(tmp).unlink(missing_ok=True)
                except Exception:
                    pass


@router.delete("/auth")
def clear_broker_auth():
    """Remove stored broker credentials."""
    if BROKER_AUTH.exists():
        BROKER_AUTH.unlink()
    return {"status": "CLEARED"}


# ── Broker MCP connections (Dhan / Zerodha Kite OAuth, HDFC Sky Login tool) ──

@router.get("/mcp/status")
def broker_mcp_status():
    """Return secret-free MCP connection status for Dhan, HDFC Sky and Zerodha Kite."""
    return mcp_broker.get_status_summary()


@router.post("/mcp/{provider}/connect")
def broker_mcp_connect(provider: str, force: bool = False):
    """Start a broker MCP connection.

    Dhan and Zerodha Kite return ``auth_url`` for OAuth 2.1 (PKCE) in the
    browser; HDFC Sky returns ``auth_url`` from its MCP ``Login`` tool (HDFC Sky
    login + 2FA).
    """
    try:
        key = mcp_broker.validate_provider(provider)
        if key == "dhan":
            return mcp_broker.begin_dhan_connect(force=force)
        if key == "zerodha-kite":
            return mcp_broker.begin_kite_connect(force=force)
        return mcp_broker.begin_hdfc_connect(force=force)
    except mcp_broker.MCPBrokerError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/mcp/hdfc-sky/verify")
def broker_mcp_hdfc_verify():
    """Check whether the pending HDFC Sky browser login has completed.

    Uses the pending MCP session to call the read-only ``fetchHoldings`` tool;
    on success the session id is stored encrypted and the provider becomes the
    active read-only broker connection.
    """
    try:
        return mcp_broker.verify_hdfc_connection()
    except mcp_broker.MCPBrokerError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.delete("/mcp/{provider}")
def broker_mcp_disconnect(provider: str):
    """Disconnect / forget stored MCP auth for one broker provider."""
    try:
        return mcp_broker.disconnect_provider(provider)
    except mcp_broker.MCPBrokerError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


def _oauth_callback_redirect(provider: str, complete, code: str, state: str, error: str, error_description: str) -> RedirectResponse:
    """Shared OAuth browser redirect handling (public; protected by PKCE + state)."""
    frontend = mcp_broker.get_frontend_url()
    label = mcp_broker.PROVIDER_LABELS.get(provider, provider)
    if error:
        logger.warning("[Broker] %s OAuth denied: %s", label, mcp_broker._sanitize_error(error_description or error))
        return RedirectResponse(
            url=f"{frontend}/settings?broker={provider}&mcp=error&reason=oauth_denied",
            status_code=302,
        )
    try:
        complete(code, state)
    except mcp_broker.MCPBrokerError as exc:
        logger.warning("[Broker] %s callback failed: %s", label, exc.code)
        return RedirectResponse(
            url=f"{frontend}/settings?broker={provider}&mcp=error&reason={exc.code.lower()}",
            status_code=302,
        )
    return RedirectResponse(
        url=f"{frontend}/settings?broker={provider}&mcp=connected",
        status_code=302,
    )


@router.get("/mcp/dhan/callback")
def broker_mcp_dhan_callback(
    code: str = "",
    state: str = "",
    error: str = "",
    error_description: str = "",
):
    """OAuth redirect endpoint for Dhan MCP (public; protected by PKCE + state)."""
    return _oauth_callback_redirect("dhan", mcp_broker.complete_dhan_callback, code, state, error, error_description)


@router.get("/mcp/zerodha-kite/callback")
def broker_mcp_kite_callback(
    code: str = "",
    state: str = "",
    error: str = "",
    error_description: str = "",
):
    """OAuth redirect endpoint for Zerodha Kite MCP (public; protected by PKCE + state)."""
    return _oauth_callback_redirect(
        "zerodha-kite", mcp_broker.complete_kite_callback, code, state, error, error_description,
    )
