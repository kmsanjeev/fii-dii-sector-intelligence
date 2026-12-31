"""Audit stock_history freshness against the latest adjusted bhavcopy session.

Writes data/execution/stock_history_freshness_audit.json and exits non-zero
when the cache is more than 1 business day behind the adjusted bhavcopy close
(or when any symbol in the active F&O universe lags by more than 2 sessions).
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import duckdb
import pandas as pd

from engines.common import config as cfg

OUT = Path("data/execution/stock_history_freshness_audit.json")
CACHE_DIR = Path(cfg.STOCK_HISTORY_CACHE)
ADJ_DIR = Path(cfg.ADJUSTED_EQUITY_DIR)


def latest_adjusted_session() -> str | None:
    # Only year-partitioned files; sanity/ holds bhavcopy_*_sanity.csv extracts.
    files = sorted(
        f for year in ADJ_DIR.iterdir() if year.is_dir() and year.name.isdigit()
        for f in year.glob("bhavcopy_*.csv")
    )
    if not files:
        return None
    stem = files[-1].stem  # bhavcopy_YYYYMMDD
    parts = stem.split("_")[-1]
    if len(parts) == 8 and parts.isdigit():
        return f"{parts[:4]}-{parts[4:6]}-{parts[6:8]}"
    return None


def main() -> int:
    latest = latest_adjusted_session()
    glob = str(CACHE_DIR / "*.parquet").replace("\\", "/")
    con = duckdb.connect()
    rows = con.execute(
        f"SELECT regexp_extract(filename, '([^/\\\\]+)\\.parquet$', 1) AS symbol, "
        f"max(try_cast(date AS DATE)) AS last_date FROM read_parquet('{glob}', filename=true) GROUP BY 1"
    ).fetchall()
    con.close()
    counts: Counter[str] = Counter()
    stale: list[tuple[str, str]] = []
    for sym, last_date in rows:
        if last_date is None:
            continue
        last = str(last_date)
        counts[last] += 1
        if latest and last < latest:
            stale.append((str(sym), last))
    latest_cache = max(counts) if counts else None
    con = duckdb.connect(str(cfg.RSI_CROSS_DB), read_only=True)
    fno = [r[0] for r in con.execute("SELECT symbol FROM universe WHERE is_active ORDER BY symbol").fetchall()]
    con.close()
    fno_stale = [(s, d) for s, d in stale if s in set(fno)]
    payload = {
        "latest_adjusted_session": latest,
        "latest_cache_date": latest_cache,
        "stock_history_files": len(rows),
        "symbols_at_latest": counts.get(latest, 0),
        "date_counts_top": counts.most_common(6),
        "stale_symbols": len(stale),
        "active_fno_stale": fno_stale,
        "status": "OK" if (latest and latest_cache == latest and not fno_stale) else "STALE",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in payload.items() if k != "active_fno_stale"}, indent=2))
    if fno_stale:
        print("active F&O stale sample:", fno_stale[:15])
    print("status:", payload["status"])
    return 0 if payload["status"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
