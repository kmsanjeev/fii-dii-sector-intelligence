"""Read-only Today's Futures Playbook + paper-trade book routes."""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.services import playbook_paper_book as paper_book
from backend.services import playbook_replay
from backend.services.intraday_ingest import ingest_broker_mcp_intraday
from backend.services.futures_playbook import (
    CAPITAL_DEFAULT,
    MIN_SCORE_DEFAULT,
    PER_SIDE_DEFAULT,
    RISK_PCT_DEFAULT,
    build_playbook,
)

router = APIRouter(prefix="/api/futures-playbook", tags=["futures-playbook"])


class PaperTradeCreateRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=32)
    direction: str = Field(default="LONG", pattern="^(LONG|SHORT)$")
    capital: float = Field(default=CAPITAL_DEFAULT, ge=10_000, le=100_000_000_000)
    risk_pct: float = Field(default=RISK_PCT_DEFAULT, ge=0.05, le=5.0)
    per_side: int = Field(default=PER_SIDE_DEFAULT, ge=1, le=5)


class PaperMarkRequest(BaseModel):
    quotes: dict[str, float] | None = None


class PaperCloseRequest(BaseModel):
    price: float | None = Field(default=None, gt=0)


class ReplayRequest(BaseModel):
    symbols: list[str] | None = Field(default=None, max_length=50)
    interval: str = Field(default="5m", pattern="^(1m|5m|5M|15m|15M|1h|1H)$")
    start: str | None = Field(default=None, max_length=10)
    end: str | None = Field(default=None, max_length=10)
    qty: int | None = Field(default=None, ge=1, le=100_000)
    slippage_bps: float = Field(default=3.0, ge=0, le=100)
    fee_bps: float = Field(default=5.0, ge=0, le=100)
    vwap_exit: bool = True
    store: str = Field(default="proxy", pattern="^(proxy|real_futures)$")


class ReplayIngestRequest(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=20)
    interval: str = Field(default="5m", pattern="^(1m|5m|5M|15m|15M|1h|1H)$")
    days: int | None = Field(default=None, ge=1, le=400)


@router.get("")
def get_futures_playbook(
    capital: float = Query(CAPITAL_DEFAULT, ge=10_000, le=100_000_000_000),
    risk_pct: float = Query(RISK_PCT_DEFAULT, ge=0.05, le=5.0),
    per_side: int = Query(PER_SIDE_DEFAULT, ge=1, le=5),
    min_score: float = Query(MIN_SCORE_DEFAULT, ge=0, le=100),
):
    """Return bounded LONG/SHORT stock-futures pre-market screening plans."""
    try:
        return build_playbook(
            capital=capital,
            risk_pct=risk_pct,
            per_side=per_side,
            min_score=min_score,
        )
    except Exception as exc:  # noqa: BLE001 - route must explain data failure safely
        raise HTTPException(status_code=503, detail=f"futures playbook unavailable: {exc}") from exc


@router.get("/quotes")
def get_playbook_quotes(symbols: str = Query(..., max_length=240)):
    """Live stock quotes for playbook cards + EOD reference close."""
    names: list[str] = []
    for raw in str(symbols or "").split(","):
        symbol = raw.strip().upper()
        if not symbol:
            continue
        if not re.fullmatch(r"[A-Z0-9&._-]{1,30}", symbol):
            raise HTTPException(status_code=400, detail=f"invalid symbol: {symbol}")
        if symbol not in names:
            names.append(symbol)
    if not names:
        raise HTTPException(status_code=400, detail="symbols is required")
    if len(names) > 20:
        raise HTTPException(status_code=400, detail="at most 20 symbols per quote request")
    try:
        return paper_book.stock_quote_snapshot(names)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"playbook quotes unavailable: {exc}") from exc


@router.get("/paper")
def get_paper_book():
    """Return persistent paper-trade book (open + closed + summary)."""
    return paper_book.paper_book_response()


@router.post("/paper/trades")
def create_paper_trade_endpoint(req: PaperTradeCreateRequest):
    """Arm a paper trade from the current playbook plan (no real order)."""
    try:
        return paper_book.create_paper_trade(
            req.symbol,
            req.direction,
            capital=req.capital,
            risk_pct=req.risk_pct,
            per_side=req.per_side,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"paper trade unavailable: {exc}") from exc


@router.post("/paper/mark")
def mark_paper_book_endpoint(req: PaperMarkRequest | None = None):
    """Fetch/accept stock quotes and mark open paper trades."""
    try:
        return paper_book.mark_paper_book(req.quotes if req else None)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"paper mark unavailable: {exc}") from exc


@router.post("/paper/trades/{trade_id}/close")
def close_paper_trade_endpoint(trade_id: str, req: PaperCloseRequest | None = None):
    try:
        result = paper_book.close_paper_trade(trade_id, price=req.price if req else None)
        if result is None:
            raise HTTPException(status_code=404, detail="Paper trade not found")
        return result
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/paper/trades/{trade_id}/cancel")
def cancel_paper_trade_endpoint(trade_id: str):
    try:
        result = paper_book.cancel_paper_trade(trade_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Paper trade not found")
        return result
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/paper/journal")
def get_paper_journal():
    """Return saved EOD Paper Book journal snapshots."""
    return paper_book.paper_journal_response()


@router.post("/paper/journal/snapshot")
def snapshot_paper_journal_endpoint():
    """Persist today's Paper Book snapshot into the EOD journal."""
    try:
        return paper_book.snapshot_eod_journal()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"paper journal snapshot unavailable: {exc}") from exc


@router.get("/replay")
def get_replay_status(store: str = Query("proxy", pattern="^(proxy|real_futures)$")):
    """Return local intraday bar coverage + last replay result for the store."""
    return playbook_replay.replay_status(store=store)


def _replay_kwargs(payload: ReplayRequest) -> dict:
    return {
        "symbols": payload.symbols,
        "interval": payload.interval,
        "start": payload.start,
        "end": payload.end,
        "qty": payload.qty,
        "store": payload.store,
        "config": {
            "slippage_bps": payload.slippage_bps,
            "fee_bps": payload.fee_bps,
            "vwap_exit": payload.vwap_exit,
        },
    }


@router.post("/replay")
def run_replay_endpoint(req: ReplayRequest | None = None):
    """Run ORB+VWAP replay synchronously (small subsets / API callers)."""
    payload = req or ReplayRequest()
    try:
        return playbook_replay.run_playbook_replay(**_replay_kwargs(payload))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"replay unavailable: {exc}") from exc


@router.post("/replay/start")
def start_replay_endpoint(req: ReplayRequest | None = None):
    """Start replay in background; poll GET /replay/jobs/{job_id} for result."""
    payload = req or ReplayRequest()
    try:
        return playbook_replay.start_replay_job(**_replay_kwargs(payload))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"replay start unavailable: {exc}") from exc


@router.get("/replay/jobs/{job_id}")
def get_replay_job_endpoint(job_id: str):
    job = playbook_replay.get_replay_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Replay job not found")
    return job


@router.post("/replay/ingest")
def ingest_replay_bars_endpoint(req: ReplayIngestRequest):
    """Ingest intraday broker-MCP bars into the local replay store."""
    try:
        return ingest_broker_mcp_intraday(req.symbols, req.interval, days=req.days)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"intraday ingest unavailable: {exc}") from exc
