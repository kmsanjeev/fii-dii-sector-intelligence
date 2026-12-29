"""RSI Cross Router (Phase 1) -- native research module API.

GET /api/rsi-cross/status                  build/store status + Nifty regime
GET /api/rsi-cross/dashboard               dashboard aggregates + signal rows
GET /api/rsi-cross/screener                futures EOD / live cash screener
GET /api/rsi-cross/export.csv              CSV export (same filters/sort)
GET /api/rsi-cross/symbols/{slug}          futures continuous detail + chart payload/SVG
GET /api/rsi-cross/cash/rows               live cash screener rows (NSE MCP + platform history)
GET /api/rsi-cross/cash/pulse              compact live cash summary
GET /api/rsi-cross/live-quotes             bulk live NSE cash quotes
GET /api/rsi-cross/live/{slug}             live NSE cash snapshot for one symbol
GET /api/rsi-cross/lookup                  symbol lookup -> slug

All routes require an authenticated platform user (``require_auth``) when auth is enabled.
Read-only: no broker/order capability and no writes to raw data.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from backend.auth.middleware import require_auth
from backend.auth.store import User
from engines.common import config as cfg
from engines.rsi_cross.nse_mcp import NseMcpError
from engines.rsi_cross.saved_screens import SavedScreenExists, SavedScreensStore
from engines.rsi_cross.service import RsiCrossService, get_rsi_cross_service

LOG = logging.getLogger("backend.routers.rsi_cross")

router = APIRouter(
    prefix="/api/rsi-cross",
    tags=["rsi-cross"],
    dependencies=[Depends(require_auth)],
)

_LIVE_API_KEYS = (
    "symbol", "timeframe", "timeframe_label", "chart_svg", "chart_payload", "chart_legend",
    "chart_key", "chart_count", "quote", "quote_display", "warnings", "fetched_at_ist",
    "market_open", "status_text", "status_class", "refresh_seconds", "used_live_quote",
    "history_from", "history_to", "price_basis", "price_adjusted",
)


def get_service() -> RsiCrossService:
    """FastAPI dependency (overridable in tests)."""
    return get_rsi_cross_service()


def get_saved_screens_store() -> SavedScreensStore:
    """FastAPI dependency for saved screens (overridable in tests)."""
    return SavedScreensStore(cfg.RSI_CROSS_SAVED_SCREENS_DB)


class SavedScreenCreate(BaseModel):
    name: str
    query_string: str = ""
    timeframe: str = "1D"


def _no_store(payload: dict[str, Any], status_code: int = 200) -> JSONResponse:
    return JSONResponse(content=payload, status_code=status_code, headers={"Cache-Control": "no-store"})


def _filters(
    *,
    q: str,
    sector: str,
    signal: str,
    trend: str,
    rsi_min: Optional[float],
    rsi_max: Optional[float],
) -> dict[str, Any]:
    return {
        "q": q,
        "sector": sector,
        "signal": signal,
        "trend": trend,
        "rsi_min": "" if rsi_min is None else f"{rsi_min:g}",
        "rsi_max": "" if rsi_max is None else f"{rsi_max:g}",
    }


@router.get("/status")
def get_status(service: RsiCrossService = Depends(get_service)) -> dict[str, Any]:
    return service.info()


@router.get("/dashboard")
def get_dashboard(
    view: str = Query("daily_up"),
    service: RsiCrossService = Depends(get_service),
) -> dict[str, Any]:
    return service.dashboard(view)


@router.get("/screener")
def get_screener(
    source: str = Query("futures", description="cash | futures"),
    timeframe: str = Query("1D", description="1D | 1W"),
    q: str = Query(""),
    sector: str = Query(""),
    signal: str = Query("all"),
    trend: str = Query("all"),
    rsi_min: Optional[float] = Query(None),
    rsi_max: Optional[float] = Query(None),
    sort: str = Query("symbol"),
    dir: str = Query("asc", description="asc | desc"),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=1, le=500),
    service: RsiCrossService = Depends(get_service),
) -> dict[str, Any]:
    return service.screen(
        source=source,
        timeframe=timeframe,
        filters=_filters(q=q, sector=sector, signal=signal, trend=trend, rsi_min=rsi_min, rsi_max=rsi_max),
        sort=sort,
        direction=dir,
        page=page,
        per_page=per_page,
    )


@router.get("/export.csv")
def export_csv(
    source: str = Query("futures"),
    timeframe: str = Query("1D"),
    q: str = Query(""),
    sector: str = Query(""),
    signal: str = Query("all"),
    trend: str = Query("all"),
    rsi_min: Optional[float] = Query(None),
    rsi_max: Optional[float] = Query(None),
    sort: str = Query("symbol"),
    dir: str = Query("asc"),
    service: RsiCrossService = Depends(get_service),
) -> Response:
    content, filename, _ = service.export_csv(
        source=source,
        timeframe=timeframe,
        filters=_filters(q=q, sector=sector, signal=signal, trend=trend, rsi_min=rsi_min, rsi_max=rsi_max),
        sort=sort,
        direction=dir,
    )
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/symbols/{slug}")
def get_symbol_detail(
    slug: str,
    timeframe: str = Query("1D"),
    service: RsiCrossService = Depends(get_service),
) -> dict[str, Any]:
    detail = service.symbol_detail(slug, timeframe)
    if detail is None:
        raise HTTPException(status_code=404, detail="Symbol not found")
    return {"ok": True, **detail}


@router.get("/cash/rows")
def get_cash_rows(service: RsiCrossService = Depends(get_service)) -> JSONResponse:
    try:
        payload = service.cash_rows_api()
    except NseMcpError as exc:
        return _no_store({"ok": False, "error": str(exc)}, 503)
    except Exception:  # noqa: BLE001 - never expose internals
        LOG.exception("RSI Cross cash rows API failed")
        return _no_store({"ok": False, "error": "Live NSE cash data is temporarily unavailable."}, 503)
    return _no_store({"ok": True, **payload})


@router.get("/cash/pulse")
def get_cash_pulse(service: RsiCrossService = Depends(get_service)) -> JSONResponse:
    try:
        payload = service.cash_pulse_api()
    except NseMcpError as exc:
        return _no_store({"ok": False, "error": str(exc)}, 503)
    except Exception:  # noqa: BLE001
        LOG.exception("RSI Cross cash pulse API failed")
        return _no_store({"ok": False, "error": "Live NSE cash data is temporarily unavailable."}, 503)
    return _no_store({"ok": True, **payload})


@router.get("/live-quotes")
def get_live_quotes(service: RsiCrossService = Depends(get_service)) -> JSONResponse:
    try:
        payload = service.live_quotes()
    except NseMcpError as exc:
        return _no_store({"ok": False, "error": str(exc)}, 503)
    except Exception:  # noqa: BLE001
        LOG.exception("RSI Cross live quotes API failed")
        return _no_store({"ok": False, "error": "Live NSE data is temporarily unavailable."}, 503)
    return _no_store({"ok": True, **payload})


@router.get("/live/{slug}")
def get_live_symbol(
    slug: str,
    timeframe: str = Query("1D"),
    service: RsiCrossService = Depends(get_service),
) -> JSONResponse:
    try:
        snapshot = service.live_snapshot(slug, timeframe)
    except NseMcpError as exc:
        return _no_store({"ok": False, "error": str(exc)}, 503)
    except Exception:  # noqa: BLE001
        LOG.exception("RSI Cross live snapshot API failed for %s", slug)
        return _no_store({"ok": False, "error": "Live NSE data is temporarily unavailable."}, 503)
    if snapshot is None:
        return _no_store({"ok": False, "error": "Symbol not found."}, 404)
    payload = {"ok": True}
    payload.update({key: snapshot[key] for key in _LIVE_API_KEYS if key in snapshot})
    return _no_store(payload)


@router.get("/lookup")
def lookup_symbol(
    symbol: str = Query(""),
    service: RsiCrossService = Depends(get_service),
) -> dict[str, Any]:
    return service.lookup(symbol)


# ── Saved screens (per authenticated user) ────────────────────────────────────

@router.get("/screens")
def list_saved_screens(
    current_user: User = Depends(require_auth),
    store: SavedScreensStore = Depends(get_saved_screens_store),
) -> dict[str, Any]:
    return {"screens": store.list(current_user.id)}


@router.post("/screens")
def create_saved_screen(
    req: SavedScreenCreate,
    current_user: User = Depends(require_auth),
    store: SavedScreensStore = Depends(get_saved_screens_store),
) -> dict[str, Any]:
    try:
        return store.create(
            current_user.id,
            name=req.name,
            query_string=req.query_string,
            timeframe=req.timeframe,
        )
    except SavedScreenExists as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/screens/{screen_id}")
def delete_saved_screen(
    screen_id: int,
    current_user: User = Depends(require_auth),
    store: SavedScreensStore = Depends(get_saved_screens_store),
) -> dict[str, Any]:
    if not store.delete(current_user.id, screen_id):
        raise HTTPException(status_code=404, detail="Saved screen not found")
    return {"ok": True, "id": screen_id}
