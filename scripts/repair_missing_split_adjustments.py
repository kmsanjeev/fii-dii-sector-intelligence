"""Repair stock_history parquet files for split/bonus actions that were not
applied because the corporate-action parser missed their subject wording.

For each derived SPLIT/BONUS/BONUS_SPLIT row with a valid factor < 1, inspect the
stock_history series around ex-date.  If the ex-date close/previous-close ratio
still shows the raw split drop (close to the factor, e.g. 0.1 for 10->1), the
action is missing in the cache: multiply OHLC + prev_close before ex-date by the
factor and divide volume by the factor (same convention as
price_adjustment_engine / stock_history_builder).  Already-adjusted series are
left untouched.

Run:
  py -3.11 -B scripts/repair_missing_split_adjustments.py           # dry-run
  py -3.11 -B scripts/repair_missing_split_adjustments.py --apply   # write + PG sync
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

from engines.common import config as cfg

CA_FILE = cfg.EQUITY_MASTER_DIR / "nse_corporate_actions_derived.csv"
CACHE_DIR = Path(cfg.STOCK_HISTORY_CACHE)
OUT = Path("data/execution/split_adjustment_repair_report.json")
PRICE_COLS = ("open", "high", "low", "close", "prev_close")


def load_actions() -> pd.DataFrame:
    ca = pd.read_csv(CA_FILE, low_memory=False)
    ca["symbol"] = ca["symbol"].astype(str).str.strip().str.upper()
    ca["exDate"] = pd.to_datetime(ca["exDate"], errors="coerce", dayfirst=True)
    ca["adjustment_factor"] = pd.to_numeric(ca["adjustment_factor"], errors="coerce")
    mask = (
        ca["adjustment_type"].astype(str).str.upper().isin({"SPLIT", "BONUS", "BONUS_SPLIT"})
        & ca["exDate"].notna()
        & ca["adjustment_factor"].notna()
        & (ca["adjustment_factor"] > 0)
        & (ca["adjustment_factor"] < 1)
        # Targeted repair for the legacy SPLT/FRM wording fixed on 2026-12-30.
        # Other unadjusted-looking bonus events are reviewed separately before
        # applying factors, to avoid double-adjusting a partially adjusted row.
        & ca["subject"].astype(str).str.contains(r"SPLT|FRM", case=False, regex=True)
    )
    return ca.loc[mask, ["symbol", "subject", "exDate", "adjustment_type", "adjustment_factor"]].sort_values(["symbol", "exDate"])


def detect_missing(df: pd.DataFrame, ex_date: pd.Timestamp, factor: float) -> tuple[bool, float | None, pd.Timestamp | None]:
    dates = pd.to_datetime(df["date"])
    before = df.loc[dates < ex_date]
    after = df.loc[dates >= ex_date]
    if before.empty or after.empty:
        return False, None, None
    prev_close = float(before["close"].iloc[-1])
    ex_close = float(after["close"].iloc[0])
    if prev_close <= 0:
        return False, None, None
    ratio = ex_close / prev_close
    # Missing adjustment shows a price drop matching the split/bonus factor.
    # Already-adjusted series trade near ratio ~1 (normal daily move).
    missing = ratio < 0.80 and abs(ratio - factor) <= max(0.18, 0.35 * factor)
    return missing, round(ratio, 4), pd.Timestamp(after["date"].iloc[0])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write repaired parquet files and sync PG")
    args = ap.parse_args()

    actions = load_actions()
    report = []
    repaired_symbols = set()
    for sym, grp in actions.groupby("symbol", sort=True):
        path = CACHE_DIR / f"{sym}.parquet"
        if not path.exists():
            continue
        df = pd.read_parquet(path)
        dates = pd.to_datetime(df["date"])
        changed = False
        applied_events = []
        for row in grp.itertuples(index=False):
            missing, ratio, ex_day = detect_missing(df, row.exDate, float(row.adjustment_factor))
            if not missing:
                continue
            mask = dates < row.exDate
            factor = float(row.adjustment_factor)
            if args.apply:
                for col in PRICE_COLS:
                    if col in df.columns:
                        df.loc[mask, col] = df.loc[mask, col].astype(float) * factor
                if "volume" in df.columns:
                    df.loc[mask, "volume"] = (df.loc[mask, "volume"].astype(float) / factor).round(0)
                changed = True
            applied_events.append({
                "symbol": sym, "subject": str(row.subject).strip(), "ex_date": str(row.exDate.date()),
                "first_affected_after": str(ex_day.date()) if ex_day is not None else None,
                "adjustment_type": row.adjustment_type, "factor": factor,
                "observed_ratio": ratio, "rows_adjusted": int(mask.sum()),
            })
        if applied_events:
            report.extend(applied_events)
            if args.apply and changed:
                tmp = path.with_suffix(".tmp")
                df.to_parquet(tmp, index=False)
                shutil.move(str(tmp), str(path))
                repaired_symbols.add(sym)
                try:
                    from engines.common.pg_stock_history import sync_stock_history_file
                    sync_stock_history_file(path)
                except Exception as exc:  # noqa: BLE001
                    print(f"WARN PG sync failed for {sym}: {exc}")
                print(f"REPAIRED {sym}: {len(applied_events)} event(s), rows={df.shape[0]}")
            else:
                print(f"DRY-RUN  {sym}: {len(applied_events)} event(s) would be repaired")
        for e in applied_events:
            print(f"  {e['symbol']:12s} ex={e['ex_date']} factor={e['factor']} observed_ratio={e['observed_ratio']} rows={e['rows_adjusted']} subject={e['subject'][:55]}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {"applied": bool(args.apply), "events_found": len(report), "symbols": sorted(repaired_symbols), "events": report}
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"events={len(report)} symbols={len(repaired_symbols)} applied={args.apply} report={OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
