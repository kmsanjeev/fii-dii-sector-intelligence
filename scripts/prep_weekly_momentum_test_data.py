"""Prepare data_daily inputs for D:/Projects/rsi-cross/weekly_momentum_test.py.

Universe: active F&O symbols in the RSI Cross DuckDB `universe` table.
Prices  : adjusted NSE cash daily history (data/NSE/nsecache/stock_history/<SYM>.parquet).
Benchmark: NIFTY 50 daily (^NSEI via yfinance, 2010-01-01..2026-12-29).
Membership: point-in-time F&O eligibility approximated from month-end NSE F&O
bhavcopy snapshots (stock futures/options presence), written to _membership.csv.
"""
from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import duckdb
import pandas as pd
import yfinance as yf

from engines.common import config as cfg

OUT_DIR = Path(cfg.RSI_CROSS_DIR) / "data_daily"
STOCK_HISTORY = Path(cfg.STOCK_HISTORY_CACHE)
FNO_BHAV = Path("data/NSE/bhavcopy/fno")
START = "2010-01-01"


def export_symbol(sym: str) -> tuple[str, int, str | None]:
    p = STOCK_HISTORY / f"{sym}.parquet"
    if not p.exists():
        return sym, 0, "missing"
    try:
        df = pd.read_parquet(p, columns=["date", "open", "high", "low", "close", "volume", "ca_info"])
    except Exception as exc:  # noqa: BLE001
        return sym, 0, f"error: {exc}"
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date", "open", "high", "low", "close"]).sort_values("date").reset_index(drop=True)
    # Repair unadjusted split/bonus/demerger/rights price discontinuities flagged by ca_info.
    ca = df["ca_info"].fillna("").astype(str)
    chg = df["close"].pct_change()
    event_mask = (chg.abs() > 0.30) & ca.str.contains(
        r"split|splt|demerger|scheme|bonus|rights|arrangement", case=False, regex=True
    )
    for i in df.index[event_mask]:
        if i == 0:
            continue
        factor = float(df.loc[i, "close"] / df.loc[i - 1, "close"])
        if not (0.02 < factor < 5.0):
            continue
        prior = df.index < i
        for col in ("open", "high", "low", "close"):
            df.loc[prior, col] = df.loc[prior, col] * factor
        df.loc[prior, "volume"] = df.loc[prior, "volume"] / factor
    df = df[df["date"] >= pd.Timestamp(START)]
    if df.empty:
        return sym, 0, "empty"
    df = df[["date", "open", "high", "low", "close", "volume"]].copy()
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    out = OUT_DIR / f"{sym}.csv"
    df.to_csv(out, index=False)
    return sym, len(df), None


def _month_end_files(year_dir: Path) -> list[Path]:
    files = sorted(year_dir.glob("fo_*.csv"))
    by_month: dict[str, Path] = {}
    for f in files:
        # fo_YYYYMMDD.csv
        key = f.stem.split("_")[1][:6]
        by_month[key] = f  # sorted, last wins
    return [by_month[k] for k in sorted(by_month)]


def _symbols_in_file(path: Path) -> tuple[str, set[str]]:
    snap = path.stem.split("_")[1]
    snap_date = f"{snap[:4]}-{snap[4:6]}-{snap[6:8]}"
    try:
        hdr = pd.read_csv(path, nrows=1)
    except Exception:  # noqa: BLE001
        return snap_date, set()
    cols = {str(c).strip().lower(): c for c in hdr.columns}
    symcol = next((cols[k] for k in ("tckrsymb", "symbol") if k in cols), None)
    instcol = next((cols[k] for k in ("fininstrmtp", "instrument") if k in cols), None)
    if symcol is None or instcol is None:
        return snap_date, set()
    df = pd.read_csv(path, usecols=[symcol, instcol], low_memory=False)
    inst = df[instcol].astype(str).str.strip().str.upper()
    if "INSTRUMENT" in str(instcol).upper():
        mask = inst.isin({"FUTSTK", "OPTSTK"})
    else:
        mask = inst.isin({"STF", "STO"})
    syms = set(df.loc[mask, symcol].astype(str).str.strip().str.upper())
    syms.discard("")
    return snap_date, syms


def build_membership() -> tuple[int, int]:
    snaps: list[tuple[str, set[str]]] = []
    year_dirs = sorted(p for p in FNO_BHAV.iterdir() if p.is_dir() and p.name.isdigit())
    files: list[Path] = []
    for yd in year_dirs:
        if int(yd.name) < 2013:
            continue
        files.extend(_month_end_files(yd))
    with ProcessPoolExecutor(max_workers=6) as pool:
        for snap_date, syms in pool.map(_symbols_in_file, files):
            if syms:
                snaps.append((snap_date, syms))
    snaps.sort()
    # episodes per symbol over monthly snapshots (contiguous monthly presence)
    episodes: dict[str, list[list[str]]] = {}
    last_snap = snaps[-1][0] if snaps else ""
    prev_snap: str | None = None
    for snap_date, syms in snaps:
        for s in syms:
            runs = episodes.setdefault(s, [])
            if runs and prev_snap is not None and runs[-1][1] == prev_snap:
                runs[-1][1] = snap_date
            else:
                runs.append([snap_date, snap_date])
        prev_snap = snap_date
    rows = []
    for sym, runs in sorted(episodes.items()):
        for start, last in runs:
            end = "" if last == last_snap else last
            rows.append({"symbol": sym, "start": start, "end": end})
    pd.DataFrame(rows).to_csv(OUT_DIR / "_membership.csv", index=False)
    return len(snaps), len(rows)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # clean old CSVs
    for p in OUT_DIR.glob("*.csv"):
        p.unlink()
    con = duckdb.connect(str(cfg.RSI_CROSS_DB), read_only=True)
    symbols = [r[0] for r in con.execute("SELECT symbol FROM universe WHERE is_active ORDER BY symbol").fetchall()]
    con.close()
    print(f"active F&O symbols: {len(symbols)}", flush=True)
    ok, missing, total_rows = 0, [], 0
    with ProcessPoolExecutor(max_workers=6) as pool:
        for sym, n, err in pool.map(export_symbol, symbols):
            if err:
                missing.append((sym, err))
            else:
                ok += 1
                total_rows += n
    print(f"exported {ok} symbols, {total_rows} rows, missing/errors {len(missing)}: {missing[:10]}", flush=True)

    # NIFTY 50 benchmark
    nifty = yf.download("^NSEI", start="2010-01-01", end="2026-12-31", interval="1d",
                        auto_adjust=False, progress=False)
    if isinstance(nifty.columns, pd.MultiIndex):
        nifty.columns = [c[0] for c in nifty.columns]
    nifty = nifty.reset_index().rename(columns={"Date": "date", "Open": "open", "High": "high",
                                                "Low": "low", "Close": "close", "Volume": "volume"})
    nifty["date"] = pd.to_datetime(nifty["date"]).dt.tz_localize(None)
    nifty = nifty.dropna(subset=["open", "high", "low", "close"])[["date", "open", "high", "low", "close", "volume"]]
    nifty["date"] = nifty["date"].dt.strftime("%Y-%m-%d")
    nifty.to_csv(OUT_DIR / "NIFTY.csv", index=False)
    print(f"NIFTY rows {len(nifty)} {nifty['date'].iloc[0]}..{nifty['date'].iloc[-1]}", flush=True)

    n_snaps, n_episodes = build_membership()
    meta = {
        "universe": "active F&O symbols (RSI Cross 10y universe table)",
        "symbols_exported": ok,
        "missing_or_errors": missing,
        "nifty_rows": len(nifty),
        "nifty_range": [nifty["date"].iloc[0], nifty["date"].iloc[-1]],
        "membership_snapshots": n_snaps,
        "membership_episodes": n_episodes,
        "price_source": "data/NSE/nsecache/stock_history adjusted NSE cash daily",
    }
    (OUT_DIR / "_prep_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"membership snapshots={n_snaps} episodes={n_episodes}")
    return 0


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    raise SystemExit(main())
