"""
Portfolio Router -- Phase 20
REST API for portfolio tracking + intelligence overlay.

GET    /api/portfolio                   -- positions + intelligence + analytics
POST   /api/portfolio/buy               -- record a buy transaction
POST   /api/portfolio/sell              -- record a sell transaction
GET    /api/portfolio/transactions      -- full transaction history
DELETE /api/portfolio/positions/{symbol} -- remove all lots for a symbol
GET    /api/portfolio/import/template   -- Phase PF-1: downloadable CSV import template
POST   /api/portfolio/import            -- Phase PF-1: bulk-import transactions from CSV
"""

import io
import json
import math
from typing import Annotated

import pandas as pd
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend.services.governed_portfolio_intelligence import (
    build_governed_portfolio_intelligence,
)
from engines.portfolio.portfolio_engine import (
    add_transaction,
    broker_portfolio,
    compute_analytics,
    delete_symbol,
    import_transactions,
    ledger_portfolio,
    load_intelligence,
    load_transactions,
)

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])

IMPORT_TEMPLATE_CSV = (
    "date,symbol,action,qty,price,notes\n"
    "2026-01-15,RELIANCE,BUY,10,1350.50,Initial position\n"
    "2026-03-02,TCS,BUY,5,3800,\n"
    "2026-04-10,RELIANCE,SELL,4,1420.75,Partial profit booking\n"
)


# ── Request / response models ─────────────────────────────────────────────────

class TransactionRequest(BaseModel):
    symbol: str
    qty:    float = Field(gt=0)
    price:  float = Field(gt=0)
    date:   str | None = None
    notes:  str | None = ""


class ActionResponse(BaseModel):
    ok:      bool
    message: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

def _json_safe(value):
    """Recursively convert numpy/NaN values into strict-JSON-safe Python types."""
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if hasattr(value, "item") and not isinstance(value, (str, bytes, int, float, bool)):
        try:
            return _json_safe(value.item())
        except Exception:  # noqa: BLE001
            return value
    return value


def _connected_broker_portfolios() -> list[dict]:
    """Per-account portfolio payloads for every connected MCP/API broker account."""
    out: list[dict] = []
    summaries: list[dict] = []
    try:
        from engines.broker import mcp_broker

        summaries.append(mcp_broker.get_status_summary())
    except Exception:  # noqa: BLE001 - broker tabs are additive to the ledger view
        pass
    try:
        from engines.broker import rest_brokers

        summaries.append(rest_brokers.get_status_summary())
    except Exception:  # noqa: BLE001
        pass
    for summary in summaries:
        accounts = summary.get("accounts") or []
        if accounts:
            for acc in accounts:
                if not acc.get("connected"):
                    continue
                account_key = str(acc.get("account_key") or acc.get("provider") or "")
                provider = str(acc.get("provider") or account_key)
                out.append(broker_portfolio(
                    provider,
                    display_name=acc.get("account_display_name") or acc.get("display_name") or provider,
                    active=bool(acc.get("active")),
                    account_key=account_key,
                    short_code=acc.get("short_code"),
                    label=acc.get("label"),
                ))
            continue
        for pid, info in (summary.get("providers") or {}).items():
            if not info.get("connected"):
                continue
            out.append(broker_portfolio(
                pid,
                display_name=info.get("display_name") or pid,
                active=bool(info.get("active")),
            ))
    return out


@router.get("")
def get_portfolio():
    intel     = load_intelligence()
    analytics = compute_analytics(intel)
    # to_json/loads normalises NaN → null and numpy scalars → JSON-native types
    # (intelligence CSV gaps like missing ML scores would otherwise 500 here).
    positions = (
        json.loads(intel.to_json(orient="records"))
        if not intel.empty else []
    )
    return {
        "analytics": _json_safe(analytics),
        "positions": positions,
        "brokers": _connected_broker_portfolios(),
        "ledger": ledger_portfolio(),
    }


@router.get("/governed")
def get_governed_portfolio():
    """Read-only Portfolio Intelligence 1.0 provider contract.

    The existing mutation endpoints remain local Phase-20 functionality.  This
    endpoint composes their factual positions with the governed Market stack;
    it never places orders, changes broker state, or emits BUY/SELL advice.
    """
    return build_governed_portfolio_intelligence()


@router.post("/buy", response_model=ActionResponse)
def record_buy(req: TransactionRequest):
    try:
        add_transaction(req.symbol, "BUY", req.qty, req.price,
                        req.date or "", req.notes or "")
        return ActionResponse(
            ok=True,
            message=f"BUY {req.symbol.upper()} x{req.qty} @ {req.price} recorded",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/sell", response_model=ActionResponse)
def record_sell(req: TransactionRequest):
    try:
        add_transaction(req.symbol, "SELL", req.qty, req.price,
                        req.date or "", req.notes or "")
        return ActionResponse(
            ok=True,
            message=f"SELL {req.symbol.upper()} x{req.qty} @ {req.price} recorded",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/transactions")
def get_transactions():
    txns = load_transactions()
    if txns.empty:
        return {"transactions": [], "count": 0}
    out = txns.copy()
    out["date"] = out["date"].dt.strftime("%Y-%m-%d")
    return {
        "transactions": out.where(pd.notnull(out), None).to_dict(orient="records"),
        "count":        len(out),
    }


@router.get("/import/template")
def download_import_template():
    """Downloadable CSV template with the exact columns import_transactions()
    expects, pre-filled with example rows so the format is unambiguous."""
    return Response(
        content=IMPORT_TEMPLATE_CSV,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=portfolio_import_template.csv"},
    )


@router.post("/import")
async def import_csv(file: Annotated[UploadFile, File(...)]):
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a .csv file")
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    try:
        df = pd.read_csv(io.BytesIO(raw), dtype=str)
    except (OSError, ValueError, pd.errors.ParserError) as e:
        raise HTTPException(status_code=400, detail=f"Could not parse CSV: {e}")
    if df.empty:
        raise HTTPException(status_code=400, detail="CSV has no data rows")
    try:
        result = import_transactions(df)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return result


@router.delete("/positions/{symbol}", response_model=ActionResponse)
def remove_position(symbol: str):
    removed = delete_symbol(symbol)
    if removed == 0:
        raise HTTPException(
            status_code=404,
            detail=f"No transactions found for {symbol.upper()}",
        )
    return ActionResponse(
        ok=True,
        message=f"Removed {removed} transaction(s) for {symbol.upper()}",
    )
