"""Market heat-map API (read-only, snapshot-backed).

The heavy evidence snapshot is built once per session by
``engines/analytics/heatmap_engine.py`` and written to
``data/intelligence/market_heatmap_snapshot.json``.  Endpoints slice that
snapshot so the UI loads only the active map/period and fetches the
contributing-stock evidence for a sector when its tile is clicked.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from engines.common import config as cfg

router = APIRouter(prefix="/api/heatmap", tags=["heatmap"])

SNAPSHOT_FILE = cfg.INTELLIGENCE_DIR / "market_heatmap_snapshot.json"
_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {"mtime": None, "data": None}


def _snapshot_path() -> Path:
    return Path(SNAPSHOT_FILE)


def _load_snapshot() -> dict[str, Any]:
    path = _snapshot_path()
    if not path.exists():
        raise HTTPException(
            status_code=503,
            detail="Heat-map snapshot not built. Run: py -3.11 -m engines.analytics.heatmap_engine",
        )
    try:
        mtime = path.stat().st_mtime
        with _LOCK:
            if _CACHE["data"] is None or _CACHE["mtime"] != mtime:
                _CACHE["data"] = json.loads(path.read_text(encoding="utf-8"))
                _CACHE["mtime"] = mtime
            return _CACHE["data"]
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"Heat-map snapshot could not be read: {type(exc).__name__}") from exc


def _periods(snapshot: dict[str, Any]) -> list[str]:
    return [str(p["code"]) for p in snapshot.get("periods", [])]


def _resolve_period(snapshot: dict[str, Any], period: str | None) -> str:
    code = str(period or snapshot.get("default_period") or "1W").strip()
    if code not in _periods(snapshot):
        raise HTTPException(status_code=400, detail=f"period must be one of {_periods(snapshot)}")
    return code


@router.get("/overview")
def heatmap_overview() -> dict[str, Any]:
    """Metadata, benchmark, classification coverage, calendar windows and checkpoints."""
    snap = _load_snapshot()
    return {
        "schema_version": snap.get("schema_version"),
        "as_of": snap.get("as_of"),
        "generated_at_utc": snap.get("generated_at_utc"),
        "default_period": snap.get("default_period"),
        "periods": snap.get("periods"),
        "calendar": snap.get("calendar"),
        "benchmark": snap.get("benchmark"),
        "classification": snap.get("classification"),
        "checkpoints": snap.get("checkpoints", []),
    }


@router.get("/stocks")
def heatmap_stocks(period: str | None = Query(None, description="1D | 1W | 1M")) -> dict[str, Any]:
    """Stock tiles for one period (default liquidity filter is applied client-side from top_liquid)."""
    snap = _load_snapshot()
    code = _resolve_period(snap, period)
    data = snap.get("maps", {}).get("stocks", {}).get("periods", {}).get(code)
    if not data:
        raise HTTPException(status_code=404, detail=f"No stock map for period {code}")
    return {
        "as_of": snap.get("as_of"),
        "period": code,
        "window": snap.get("calendar", {}).get("windows", {}).get(code),
        "benchmark": snap.get("benchmark", {}).get("returns", {}).get(code),
        "checkpoints": snap.get("checkpoints", []),
        **data,
    }


@router.get("/sectors")
def heatmap_sectors(period: str | None = Query(None, description="1D | 1W | 1M")) -> dict[str, Any]:
    """Sector tiles for one period (evidence rows are fetched separately on click)."""
    snap = _load_snapshot()
    code = _resolve_period(snap, period)
    data = snap.get("maps", {}).get("sectors", {}).get("periods", {}).get(code)
    if not data:
        raise HTTPException(status_code=404, detail=f"No sector map for period {code}")
    return {
        "as_of": snap.get("as_of"),
        "period": code,
        "window": snap.get("calendar", {}).get("windows", {}).get(code),
        "benchmark": snap.get("benchmark", {}).get("returns", {}).get(code),
        "checkpoints": snap.get("checkpoints", []),
        "tiles": data.get("tiles", []),
        "market_turnover_cr": data.get("market_turnover_cr"),
        "market_turnover_prior_cr": data.get("market_turnover_prior_cr"),
    }


@router.get("/sectors/evidence")
def heatmap_sector_evidence(
    sector: str = Query(..., description="Platform sector code, e.g. AUTO or OTHER"),
    period: str | None = Query(None, description="1D | 1W | 1M"),
) -> dict[str, Any]:
    """Contributing-stock evidence list for a sector tile (all rows, with exact contributions)."""
    snap = _load_snapshot()
    code = _resolve_period(snap, period)
    period_data = snap.get("maps", {}).get("sectors", {}).get("periods", {}).get(code, {})
    key = str(sector or "").strip().upper()
    matching = {str(k).upper(): k for k in (period_data.get("evidence") or {})}
    real_key = matching.get(key)
    if not real_key:
        raise HTTPException(status_code=404, detail=f"No evidence for sector {sector} in period {code}")
    tile = next((t for t in period_data.get("tiles", []) if str(t.get("sector", "")).upper() == key), None)
    ev = period_data["evidence"][real_key]
    return {
        "as_of": snap.get("as_of"),
        "period": code,
        "sector": key,
        "tile": tile,
        "metric_definitions": ev.get("metric_definitions", {}),
        "rows": ev.get("rows", []),
        "checkpoints": snap.get("checkpoints", []),
    }


@router.get("/nifty50")
def heatmap_nifty50(period: str | None = Query(None, description="1D | 1W | 1M")) -> dict[str, Any]:
    """NIFTY 50 constituent map + official index return for one period."""
    snap = _load_snapshot()
    code = _resolve_period(snap, period)
    data = snap.get("maps", {}).get("nifty50", {}).get("periods", {}).get(code)
    if not data:
        raise HTTPException(status_code=404, detail=f"No NIFTY 50 map for period {code}")
    return {
        "as_of": snap.get("as_of"),
        "period": code,
        "window": snap.get("calendar", {}).get("windows", {}).get(code),
        "benchmark": snap.get("benchmark", {}).get("returns", {}).get(code),
        "checkpoints": snap.get("checkpoints", []),
        **data,
    }


@router.get("/checkpoints")
def heatmap_checkpoints() -> dict[str, Any]:
    """Pre-plot data checkpoint list; FAIL blocks the affected layer in the UI."""
    snap = _load_snapshot()
    return {"as_of": snap.get("as_of"), "generated_at_utc": snap.get("generated_at_utc"), "checkpoints": snap.get("checkpoints", [])}
