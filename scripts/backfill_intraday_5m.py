"""Resumable 5m intraday backfill for the F&O stock-futures universe.

Downloads historical 5-minute candles through the connected broker-MCP intraday
chain (currently HDFC Sky; cash-equity ``equity_proxy`` bars) and stores them in
``data/intraday/futures/<SYMBOL>/5m.parquet``.

Usage:
    py -3.11 -B scripts/backfill_intraday_5m.py --days 93 --workers 6

Default universe: all STOCK underlying symbols in data/intelligence/fno_intelligence.csv
(218 symbols).  Already-complete symbols (sessions >= --min-sessions) are skipped,
so the command is safe to re-run after an interruption.  A JSON progress file is
written to data/execution/intraday_backfill_progress.json.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.backtest.intraday_store import IST, list_intraday_coverage  # noqa: E402
from backend.services.intraday_ingest import ingest_broker_mcp_intraday  # noqa: E402

FNO_PATH = ROOT / "data" / "intelligence" / "fno_intelligence.csv"
PROGRESS_PATH = ROOT / "data" / "execution" / "intraday_backfill_progress.json"
LOCK = threading.Lock()


def _now() -> str:
    return datetime.now(IST).strftime("%d %b %Y, %H:%M:%S IST")


def _universe() -> list[str]:
    df = pd.read_csv(FNO_PATH)
    col = "underlying_type" if "underlying_type" in df.columns else None
    if col:
        df = df[df[col].astype(str).str.upper() == "STOCK"]
    if "turnover" in df.columns:
        df = df.assign(_turnover=pd.to_numeric(df["turnover"], errors="coerce")).sort_values("_turnover", ascending=False)
    symbols: list[str] = []
    for raw in df.get("symbol", pd.Series(dtype=str)).astype(str).str.upper():
        sym = raw.strip()
        if sym and sym not in symbols:
            symbols.append(sym)
    return symbols


def _write_progress(payload: dict) -> None:
    PROGRESS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PROGRESS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PROGRESS_PATH)


def _existing_sessions(interval: str) -> dict[str, int]:
    return {row["symbol"]: int(row.get("sessions") or 0) for row in list_intraday_coverage(interval)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval", default="5m")
    parser.add_argument("--days", type=int, default=93, help="Calendar-day lookback (93 ~= 60 trading sessions)")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--min-sessions", type=int, default=55, help="Skip symbols already at/above this session count")
    parser.add_argument("--symbols", default="", help="Optional comma-separated symbol subset")
    args = parser.parse_args()

    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()] if args.symbols else _universe()
    existing = _existing_sessions(args.interval)
    todo = [s for s in symbols if existing.get(s, 0) < args.min_sessions]
    skipped = [s for s in symbols if s not in todo]
    print(f"[{_now()}] start interval={args.interval} days={args.days} workers={args.workers} "
          f"universe={len(symbols)} todo={len(todo)} skipped={len(skipped)}", flush=True)

    progress = {
        "started_at": _now(),
        "updated_at": _now(),
        "interval": args.interval,
        "days": args.days,
        "workers": args.workers,
        "min_sessions": args.min_sessions,
        "universe": len(symbols),
        "todo": len(todo),
        "skipped": skipped,
        "completed": [],
        "failed": [],
        "in_progress": [],
        "done": False,
    }
    _write_progress(progress)

    def one(symbol: str) -> dict:
        started = time.time()
        try:
            result = ingest_broker_mcp_intraday([symbol], args.interval, days=args.days)
            item = (result.get("results") or [{}])[0]
            item["latency_s"] = round(time.time() - started, 1)
            return item
        except Exception as exc:  # noqa: BLE001
            return {"symbol": symbol, "status": "failed", "error": type(exc).__name__,
                    "message": str(exc)[:200], "latency_s": round(time.time() - started, 1)}

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(one, sym): sym for sym in todo}
        for future in as_completed(futures):
            sym = futures[future]
            try:
                item = future.result()
            except Exception as exc:  # noqa: BLE001
                item = {"symbol": sym, "status": "failed", "error": type(exc).__name__, "message": str(exc)[:200]}
            with LOCK:
                if item.get("status") == "saved":
                    progress["completed"].append(item)
                else:
                    progress["failed"].append(item)
                progress["updated_at"] = _now()
                _write_progress(progress)
                done_n = len(progress["completed"]) + len(progress["failed"])
                total_n = len(todo)
                if "sessions" in item:
                    print(f"[{_now()}] {done_n}/{total_n} {sym} SAVED sessions={item.get('sessions')} "
                          f"rows={item.get('rows_total')} latency={item.get('latency_s')}s", flush=True)
                else:
                    print(f"[{_now()}] {done_n}/{total_n} {sym} FAILED {item.get('error')} {item.get('message')}", flush=True)

    progress["done"] = True
    progress["finished_at"] = _now()
    progress["updated_at"] = _now()
    with LOCK:
        _write_progress(progress)
    print(f"[{_now()}] finished completed={len(progress['completed'])} failed={len(progress['failed'])}", flush=True)
    return 0 if not progress["failed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
