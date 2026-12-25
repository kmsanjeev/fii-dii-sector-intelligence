"""
Live Ticker — Phase 10
WebSocket endpoint: ws://host/ws/live
Pushes market regime + top sector scores every 30 seconds during market hours.
Outside market hours: sends a single snapshot then keeps alive with heartbeat.
"""

import asyncio
import json
from datetime import datetime

from fastapi import WebSocket, WebSocketDisconnect
from engines.common.logger import get_logger
from backend.services import data_loader

logger = get_logger(__name__)

HEARTBEAT_INTERVAL = 30   # seconds between pushes


def _is_market_hours() -> bool:
    now = datetime.now()
    t = now.hour * 60 + now.minute
    return (9 * 60 + 15) <= t <= (15 * 60 + 30)


def _build_tick() -> dict:
    tick: dict = {"ts": datetime.now().isoformat(), "market_hours": _is_market_hours()}

    # Regime
    df = data_loader.get("participant_intel")
    if df is not None and not df.empty:
        latest = df.sort_values("date").iloc[-1]
        tick["regime"] = str(latest.get("Market_Regime", "UNKNOWN"))
        tick["smart_money"] = round(float(latest.get("Smart_Money_Score", 0) or 0), 2)

    # Top 3 sectors
    sdf = data_loader.get("sector_rotation")
    if sdf is not None and not sdf.empty:
        top3 = sdf.nlargest(3, "combined_score")[["sector", "rotation_signal", "combined_score"]]
        tick["top_sectors"] = top3.to_dict(orient="records")

    return tick


def _websocket_user(websocket: WebSocket):
    """Resolve a user for a WebSocket connection (header, query token/key)."""
    from backend.auth.store import VALID_ROLES, verify_api_key, verify_session

    token = (websocket.query_params.get("token") or "").strip()
    auth_header = websocket.headers.get("authorization", "")
    if not token and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    user = verify_session(token) if token else None
    if user is None:
        api_key = (
            (websocket.query_params.get("api_key") or "").strip()
            or websocket.headers.get("x-api-key", "").strip()
        )
        if api_key:
            user = verify_api_key(api_key)
    if user is None or not user.active or user.role not in VALID_ROLES:
        return None
    return user


async def live_ticker_endpoint(websocket: WebSocket):
    from backend.auth.store import is_auth_enabled

    if is_auth_enabled() and _websocket_user(websocket) is None:
        # Browsers cannot set an Authorization header on WebSocket; when auth
        # is enabled the client must supply ?token=<session> or ?api_key=...
        await websocket.close(code=1008)
        return

    await websocket.accept()
    logger.info(f"[LiveTicker] Client connected: {websocket.client}")

    try:
        while True:
            tick = _build_tick()
            await websocket.send_text(json.dumps(tick))
            await asyncio.sleep(HEARTBEAT_INTERVAL)
    except WebSocketDisconnect:
        logger.info(f"[LiveTicker] Client disconnected: {websocket.client}")
    except Exception as e:
        logger.error(f"[LiveTicker] Error: {e}")
        await websocket.close()
