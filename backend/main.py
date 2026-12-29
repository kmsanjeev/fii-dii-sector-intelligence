"""
FastAPI Backend — Phase 10
Capital Flow Intelligence Platform API

Start:  py -3.11 -m uvicorn backend.main:app --reload --host 0.0.0.0 --port 8001
Docs:   http://localhost:8001/docs
"""

import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Ensure project root is on sys.path when run from any location
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.auth import router as auth_router
from backend.auth.middleware import AuthMiddleware
from backend.auth.store import bootstrap_admin, init_db, validate_runtime_auth_policy
from backend.routers import (
    backtest,
    broker,
    career_validation,
    charts,
    chat,
    corporate,
    data_ops,
    empirical,
    execution,
    fno,
    futures_playbook,
    gochar,
    heatmap,
    intraday,
    governed_themes,
    kundli,
    market,
    muhurta,
    news,
    participant,
    pipeline,
    portfolio,
    research,
    risk,
    rsi_cross,
    sectors,
    social_pulse,
    stocks,
    themes,
    trade_setups,
    voice,
)
from backend.services import data_loader
from backend.ws.live_ticker import live_ticker_endpoint
from engines.common import config as cfg
from engines.common.logger import get_logger
from engines.orchestration.daily_refresh import register_completion_callback

logger = get_logger(__name__)


def _reload_data_after_pipeline(run_id: str, final_state: str) -> None:
    """Refresh the in-memory API snapshot once a pipeline run completes."""
    if final_state != "DONE":
        return
    try:
        data_loader.reload(f"pipeline {run_id} completed")
    except Exception as exc:
        logger.warning("[DataLoader] Post-pipeline reload failed: %s", exc)


register_completion_callback(_reload_data_after_pipeline)

# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Capital Flow Intelligence Platform",
    description=(
        "REST API for institutional market intelligence — "
        "participant flows, sector rotation, bull run probability, corporate signals."
    ),
    version="1.0.0",
)

# CORS allowlist comes from VEDA_CORS_ORIGINS (defaults to local dev ports).
# Production deployments on a tunnel/reverse proxy are same-origin via /api;
# set VEDA_CORS_ORIGINS only when the frontend is served from another origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.parse_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)
app.add_middleware(AuthMiddleware)

# ── Lifespan (startup / shutdown) ─────────────────────────────────────────────

@app.on_event("startup")
async def on_startup():
    init_db()
    bootstrap_admin()
    validate_runtime_auth_policy()
    data_loader.startup()
    from engines.orchestration.refresh_scheduler import start_scheduler
    start_scheduler()
    if cfg.VEDA_RESEARCH_RUNTIME_ENABLED:
        from engines.ai.research.platform.runtime import get_research_platform_runtime
        get_research_platform_runtime().start()
    await voice.validate_voices_on_startup()


@app.on_event("shutdown")
async def on_shutdown():
    from engines.orchestration.refresh_scheduler import stop_scheduler

    stop_scheduler()
    if cfg.VEDA_RESEARCH_RUNTIME_ENABLED:
        from engines.ai.research.platform.runtime import get_research_platform_runtime
        get_research_platform_runtime().stop()


# ── Routers ───────────────────────────────────────────────────────────────────

app.include_router(market.router)
app.include_router(fno.router)
app.include_router(sectors.router)
app.include_router(heatmap.router)
app.include_router(stocks.router)
app.include_router(participant.router)
app.include_router(corporate.router)
app.include_router(chat.router)
app.include_router(data_ops.router)
app.include_router(charts.router)
app.include_router(pipeline.router)
app.include_router(portfolio.router)
app.include_router(backtest.router)
app.include_router(broker.router)
app.include_router(research.router)
app.include_router(rsi_cross.router)
app.include_router(empirical.router)
app.include_router(execution.router)
app.include_router(governed_themes.router)
app.include_router(themes.router)
app.include_router(trade_setups.router)
app.include_router(futures_playbook.router)
app.include_router(kundli.router)
app.include_router(gochar.router)
app.include_router(intraday.router)
app.include_router(news.router)
app.include_router(social_pulse.router)
app.include_router(risk.router)
app.include_router(voice.router)
app.include_router(career_validation.router)
app.include_router(muhurta.router)
app.include_router(auth_router.router)


# ── WebSocket ─────────────────────────────────────────────────────────────────

from fastapi import WebSocket


@app.websocket("/ws/live")
async def ws_live(websocket: WebSocket):
    await live_ticker_endpoint(websocket)


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    freshness = data_loader.freshness()
    loaded = sum(1 for v in freshness.values() if v is not None)
    return {
        "status": "ok",
        "datasets_loaded": loaded,
        "datasets_total": len(freshness),
    }


@app.get("/api/health")
def api_health():
    """Health endpoint under the Vite-proxied /api prefix used by the UI."""
    return health()


@app.get("/")
def root():
    return {"name": "Capital Flow Intelligence Platform", "version": "1.0.0"}
