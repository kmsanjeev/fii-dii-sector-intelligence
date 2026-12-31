"""Resumable backfill of real NFO stock-futures intraday bars via HDFC Sky MCP.

Stores bars under ``data/intraday/futures_real/<SYMBOL>/<interval>.parquet``
(separate from the cash-equity proxy store) with contract OI preserved.

Usage:
    py -3.11 -B scripts/backfill_futures_5m.py --as-of 2026-12-29 --days 35 --workers 4 --min-sessions 15
    py -3.11 -B scripts/backfill_futures_5m.py --days 7 --workers 4 --min-sessions 0

``--as-of`` selects both the candle end date and the contract to resolve:
the nearest non-expired expiry on/after that date (e.g. 2026-12-29 selects the
December 2026 futures contract; today selects the active January 2027 contract).
Existing symbols at/above ``--min-sessions`` are skipped.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.backtest.intraday_store import (  # noqa: E402
    INTRADAY_REAL_FUTURES_DIR,
    IST,
    list_intraday_coverage,
)
from engines.broker import hdfc_futures  # noqa: E402
from backend.services.intraday_ingest import ingest_broker_futures_intraday  # noqa: E402

FNO_PATH = ROOT / "data" / "intelligence" / "fno_intelligence.csv"
PROGRESS_PATH = ROOT / "data" / "execution" / "intraday_futures_backfill_progress.json"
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval", default="5m")
    parser.add_argument("--days", type=int, default=35, help="Calendar-day lookback (35 covers the Dec contract window)")
    parser.add_argument("--as-of", default="", help="YYYY-MM-DD end date / contract selection date (default: today IST)")
    parser.add_argument("--contract", default="", help="Optional explicit contract symbol (single-symbol runs)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--min-sessions", type=int, default=15)
    parser.add_argument("--symbols", default="", help="Optional comma-separated underlying subset")
    parser.add_argument("--refresh-master", action="store_true")
    args = parser.parse_args()

    as_of = date.fromisoformat(args.as_of) if args.as_of else datetime.now(IST).date()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()] if args.symbols else _universe()
    existing = {row["symbol"]: int(row.get("sessions") or 0) for row in list_intraday_coverage(args.interval, root=INTRADAY_REAL_FUTURES_DIR)}
    todo = [s for s in symbols if existing.get(s, 0) < args.min_sessions]
    skipped = [s for s in symbols if s not in todo]
    print(f"[{_now()}] start store=real_futures interval={args.interval} as_of={as_of} days={args.days} "
          f"workers={args.workers} universe={len(symbols)} todo={len(todo)} skipped={len(skipped)}", flush=True)
    master_rows = hdfc_futures.load_compact_master(refresh=args.refresh_master)

    progress = {
        "started_at": _now(),
        "updated_at": _now(),
        "store": str(INTRADAY_REAL_FUTURES_DIR),
        "interval": args.interval,
        "as_of": as_of.isoformat(),
        "days": args.days,
        "workers": args.workers,
        "min_sessions": args.min_sessions,
        "universe": len(symbols),
        "todo": len(todo),
        "skipped": skipped,
        "completed": [],
        "failed": [],
        "done": False,
    }
    _write_progress(progress)

    def one(symbol: str) -> dict:
        started = time.time()
        try:
            result = ingest_broker_futures_intraday(
                [symbol],
                args.interval,
                now=as_of,
                days=args.days,
                contract=args.contract or None,
                master_rows=master_rows,
                sleep_s=0,
            )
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
                if item.get("status") == "saved":
                    print(f"[{_now()}] {done_n}/{total_n} {sym} SAVED contract={item.get('contract_symbol')} "
                          f"sessions={item.get('sessions')} rows={item.get('rows_total')} oi={item.get('has_oi')} "
                          f"latency={item.get('latency_s')}s", flush=True)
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
