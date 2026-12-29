"""Holding Trend Engine -- Phase 16A (FIX-15 clean-period rebuild)

Reads data/NSE/shareholding/quarterly_shp.csv and writes
data/NSE/shareholding/holding_trends.csv with QoQ deltas.

- Period labels/quarter_end dates are derived deterministically from period
  end (never from filing/submission dates).
- Only valid quarter ends (Mar/Jun/Sep/Dec month-end) are accepted.
- Deltas are computed only between consecutive quarters.
- Up to MAX_QUARTERS_PER_SYMBOL most recent quarters are retained per symbol.
"""
from __future__ import annotations

import re
import shutil
import sys
from datetime import date
from pathlib import Path

import pandas as pd

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger(__name__)

SHAREHOLDING_DIR = cfg.NSE_DIR / "shareholding"
SHP_CSV          = SHAREHOLDING_DIR / "quarterly_shp.csv"
OUTPUT_PATH      = SHAREHOLDING_DIR / "holding_trends.csv"
EQUITY_MASTER    = cfg.EQUITY_MASTER_DIR / "equity_master.csv"

STRONG_PROMOTER_BUY  = 1.0
FII_ACCUM_THRESHOLD  = 0.5
DII_ACCUM_THRESHOLD  = 0.5
PROMOTER_SELL_THRESH = -1.0

MAX_QUARTERS_PER_SYMBOL = 8


def _fy_quarter_end(label: str) -> pd.Timestamp | None:
    m = re.match(r"^Q([1-4])FY(\d{2,4})$", str(label or "").strip().upper())
    if not m:
        return None
    q, fy = int(m.group(1)), int(m.group(2))
    if fy < 100:
        fy += 2000
    if q == 1:
        return pd.Timestamp(fy - 1, 6, 30)
    if q == 2:
        return pd.Timestamp(fy - 1, 9, 30)
    if q == 3:
        return pd.Timestamp(fy - 1, 12, 31)
    return pd.Timestamp(fy, 3, 31)


def _label_from_date_end(dt: pd.Timestamp) -> str | None:
    if dt is None or pd.isna(dt):
        return None
    if dt.month == 3:
        return f"Q4FY{dt.year % 100:02d}"
    if dt.month == 6:
        return f"Q1FY{(dt.year + 1) % 100:02d}"
    if dt.month == 9:
        return f"Q2FY{(dt.year + 1) % 100:02d}"
    if dt.month == 12:
        return f"Q3FY{(dt.year + 1) % 100:02d}"
    return None


def _fy_quarter_index(label: str) -> int:
    m = re.match(r"Q(\d)FY(\d+)$", str(label or ""))
    if not m:
        return -1
    q, fy = int(m.group(1)), int(m.group(2))
    if fy < 100:
        fy += 2000
    return fy * 4 + q


def _is_consecutive(idx_a: int, idx_b: int) -> bool:
    return idx_a >= 0 and idx_b >= 0 and abs(idx_b - idx_a) == 1


def _safe_float(v) -> float | None:
    try:
        f = float(v)
        return f if pd.notna(f) else None
    except (TypeError, ValueError):
        return None


def _assign_signal(promoter_delta, fii_delta, dii_delta) -> str:
    p = _safe_float(promoter_delta)
    f = _safe_float(fii_delta)
    d = _safe_float(dii_delta)
    if p is not None and p >= STRONG_PROMOTER_BUY:
        if f is not None and f >= FII_ACCUM_THRESHOLD:
            return "STRONG_PROMOTER_FII_BUY"
        return "STRONG_PROMOTER_BUY"
    if f is not None and d is not None:
        if f >= FII_ACCUM_THRESHOLD and d >= DII_ACCUM_THRESHOLD:
            return "FII_DII_ACCUMULATION"
        if f >= FII_ACCUM_THRESHOLD and d <= -DII_ACCUM_THRESHOLD:
            return "FII_DII_DIVERGENCE"
        if f <= -FII_ACCUM_THRESHOLD and d >= DII_ACCUM_THRESHOLD:
            return "FII_DII_DIVERGENCE"
    if f is not None and f >= FII_ACCUM_THRESHOLD:
        return "FII_ACCUMULATION"
    if d is not None and d >= DII_ACCUM_THRESHOLD:
        return "DII_ACCUMULATION"
    if p is not None and p <= PROMOTER_SELL_THRESH:
        return "PROMOTER_SELLING"
    return "STABLE"


class HoldingTrendEngine:
    def run(self) -> bool:
        logger.info("[HoldingTrend] Starting from quarterly_shp.csv")
        if not SHP_CSV.exists():
            logger.error("[HoldingTrend] %s not found — run shareholding_engine.py first", SHP_CSV)
            return False
        shp = pd.read_csv(SHP_CSV, low_memory=False)
        if shp.empty:
            logger.error("[HoldingTrend] quarterly_shp.csv is empty")
            return False
        for col in ("symbol", "quarter_end_date", "window_label", "promoter_pct", "fii_pct", "dii_pct", "public_pct", "source"):
            if col not in shp.columns:
                shp[col] = None

        shp["symbol"] = shp["symbol"].astype(str).str.strip().str.upper()
        # Derive period/quarter end from the label first, then validate dates.
        rows = []
        for _, row in shp.iterrows():
            label = str(row.get("window_label") or "").strip().upper()
            parsed = pd.to_datetime(row.get("quarter_end_date"), dayfirst=True, errors="coerce")
            qend = _fy_quarter_end(label)
            if qend is None and pd.notna(parsed):
                qend = parsed.normalize()
            if qend is None:
                continue
            if qend.month not in (3, 6, 9, 12) or qend.day < 28:
                continue
            canon_label = _label_from_date_end(qend)
            if not canon_label:
                continue
            fii = _safe_float(row.get("fii_pct"))
            if fii is None:
                continue
            rows.append({
                "symbol": row["symbol"],
                "period": canon_label,
                "quarter_end_dt": qend,
                "quarter_end_date": qend.strftime("%d-%b-%Y").upper(),
                "promoter_pct": _safe_float(row.get("promoter_pct")),
                "fii_pct": fii,
                "dii_pct": _safe_float(row.get("dii_pct")),
                "public_pct": _safe_float(row.get("public_pct")),
                "source": str(row.get("source") or "nse_xbrl"),
                "submission_date": str(row.get("submission_date") or ""),
            })
        if not rows:
            logger.error("[HoldingTrend] No valid shareholding rows after validation")
            return False
        work = pd.DataFrame(rows)
        work["fy_idx"] = work["period"].apply(_fy_quarter_index)
        work = work[work["fy_idx"] >= 0]
        # Dedupe symbol+period, keeping the latest official/valid row.
        work["_pri"] = work["source"].map(lambda s: 1 if str(s).startswith("screener") else 2)
        work = work.sort_values(["symbol", "quarter_end_dt", "_pri"], kind="mergesort")
        work = work.drop_duplicates(subset=["symbol", "period"], keep="last")
        work = work.groupby("symbol", group_keys=False).tail(MAX_QUARTERS_PER_SYMBOL)
        work = work.sort_values(["symbol", "fy_idx"]).reset_index(drop=True)

        out_rows = []
        for sym, grp in work.groupby("symbol", sort=False):
            grp = grp.reset_index(drop=True)
            for i, row in grp.iterrows():
                promoter_delta = fii_delta = dii_delta = None
                if i > 0:
                    prev = grp.iloc[i - 1]
                    if _is_consecutive(int(prev["fy_idx"]), int(row["fy_idx"])):
                        curr_p, prev_p = _safe_float(row["promoter_pct"]), _safe_float(prev["promoter_pct"])
                        curr_f, prev_f = _safe_float(row["fii_pct"]), _safe_float(prev["fii_pct"])
                        curr_d, prev_d = _safe_float(row["dii_pct"]), _safe_float(prev["dii_pct"])
                        if curr_p is not None and prev_p is not None:
                            promoter_delta = round(curr_p - prev_p, 2)
                        if curr_f is not None and prev_f is not None:
                            fii_delta = round(curr_f - prev_f, 2)
                        if curr_d is not None and prev_d is not None:
                            dii_delta = round(curr_d - prev_d, 2)
                out_rows.append({
                    "symbol": sym,
                    "period": row["period"],
                    "quarter_end_date": row["quarter_end_date"],
                    "promoter_pct": row["promoter_pct"],
                    "fii_pct": row["fii_pct"],
                    "dii_pct": row["dii_pct"],
                    "public_pct": row["public_pct"],
                    "promoter_delta": promoter_delta,
                    "fii_delta": fii_delta,
                    "dii_delta": dii_delta,
                    "conviction_signal": _assign_signal(promoter_delta, fii_delta, dii_delta),
                    "as_of_date": str(date.today()),
                    "source": row["source"],
                    "submission_date": row["submission_date"],
                })

        df = pd.DataFrame(out_rows)
        if df.empty:
            logger.error("[HoldingTrend] No output rows produced")
            return False
        tmp = OUTPUT_PATH.with_suffix(".tmp")
        df.to_csv(tmp, index=False)
        shutil.move(str(tmp), str(OUTPUT_PATH))
        logger.info(
            "[HoldingTrend] Done: %s rows, %s symbols, %s quarters",
            len(df), df["symbol"].nunique(), sorted(df["period"].unique()),
        )
        return True


if __name__ == "__main__":
    HoldingTrendEngine().run()
