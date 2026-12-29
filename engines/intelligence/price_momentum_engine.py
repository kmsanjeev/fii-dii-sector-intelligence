"""
Price Momentum Engine (FIX-17 rebuild)

Computes per-symbol returns and volume trend on the corporate-action-adjusted
price series (data/NSE/adjusted_equity) using calendar-day lookbacks
(30D/60D/90D/365D).  Never reads raw unadjusted bhavcopy prices.

Outputs:
  data/intelligence/price_momentum.csv
"""
from __future__ import annotations

import shutil
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger("price_momentum")

ADJ_ROOT = cfg.ADJUSTED_EQUITY_DIR
CLASSIFICATION = cfg.DATA_DIR / "reference" / "company_classification_v5.csv"
CLASSIFICATION_FALLBACK = cfg.DATA_DIR / "reference" / "company_classification_v4.csv"
INTELLIGENCE_DIR = cfg.INTELLIGENCE_DIR
OUTPUT_FILE = INTELLIGENCE_DIR / "price_momentum.csv"

# Calendar-day lookbacks (not trading sessions).
LOOKBACK_DAYS = {"30d": 30, "60d": 60, "90d": 90, "365d": 365}
VOLUME_WINDOW = 22


def _file_date(path: Path) -> pd.Timestamp | None:
    try:
        return pd.Timestamp(datetime.strptime(path.stem.split("_")[1], "%Y%m%d"))
    except (ValueError, IndexError):
        return None


def _adjustment_files() -> list[tuple[Path, pd.Timestamp]]:
    files = []
    if not ADJ_ROOT.exists():
        return files
    for p in ADJ_ROOT.rglob("*.parquet"):
        if not p.stem.startswith("bhavcopy_"):
            continue
        dt = _file_date(p)
        if dt is not None:
            files.append((p, dt))
    files.sort(key=lambda x: x[1])
    return files


def _load_close(path: Path) -> pd.Series:
    df = pd.read_parquet(path)
    if "SERIES" in df.columns:
        df = df[df["SERIES"].astype(str).str.strip().str.upper().isin(cfg.HISTORY_SERIES)]
    close_col = "CLOSE_PRICE" if "CLOSE_PRICE" in df.columns else "CLOSE"
    sym_col = "SYMBOL" if "SYMBOL" in df.columns else "symbol"
    df = df[[sym_col, close_col]].copy()
    df.columns = ["symbol", "close"]
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df[(df["close"] > 0) & df["close"].notna()]
    return df.drop_duplicates("symbol", keep="last").set_index("symbol")["close"]


def _load_volume(path: Path) -> pd.Series:
    df = pd.read_parquet(path)
    if "SERIES" in df.columns:
        df = df[df["SERIES"].astype(str).str.strip().str.upper().isin(cfg.HISTORY_SERIES)]
    vol_col = next(
        (c for c in ("TTL_TRD_QNTY", "TTL_TRD_QTY", "TOTTRDQTY", "VOLUME") if c in df.columns),
        None,
    )
    if vol_col is None:
        raise KeyError(f"volume column not found in {path.name}: {list(df.columns)}")
    sym_col = "SYMBOL" if "SYMBOL" in df.columns else "symbol"
    df = df[[sym_col, vol_col]].copy()
    df.columns = ["symbol", "volume"]
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce")
    df = df[(df["volume"] >= 0) & df["volume"].notna()]
    return df.drop_duplicates("symbol", keep="last").set_index("symbol")["volume"]


def _pct_rank(series: pd.Series) -> pd.Series:
    """Percentile rank: 0-100 across non-NaN values. NaN stays NaN."""
    n = series.notna().sum()
    if n == 0:
        return series
    return series.rank(pct=True, na_option="keep") * 100


class PriceMomentumEngine:
    """Full rebuilt price momentum from adjusted prices with calendar lookbacks."""

    def run(self) -> bool:
        logger.info("[PriceMomentum] Starting FIX-17 adjusted/calendar rebuild")
        INTELLIGENCE_DIR.mkdir(parents=True, exist_ok=True)

        files = _adjustment_files()
        if len(files) < max(LOOKBACK_DAYS.values()) and len(files) < VOLUME_WINDOW:
            logger.error("[8A] Insufficient adjusted_equity history")
            return False
        if not files:
            logger.error("[8A] No adjusted_equity parquet files found")
            return False

        latest_path, latest_dt = files[-1]
        logger.info("[8A] Adjusted files: %d, latest: %s", len(files), latest_dt.date())

        df_now = _load_close(latest_path).rename("close_now")

        reference: dict[str, pd.Series] = {}
        for label, days in LOOKBACK_DAYS.items():
            target = latest_dt - pd.Timedelta(days=days)
            eligible = [item for item in files if item[1] <= target]
            if not eligible:
                reference[label] = pd.Series(dtype=float)
                continue
            ref_path = eligible[-1][0]
            try:
                reference[label] = _load_close(ref_path).reindex(df_now.index)
            except Exception as exc:
                logger.warning("[8A] Reference load failed %s (%s): %s", label, ref_path.name, exc)
                reference[label] = pd.Series(dtype=float)

        # Volume window from adjusted files (22 most recent trading sessions).
        vol_files = files[-VOLUME_WINDOW:]
        vol_dfs = []
        for p, _ in vol_files:
            try:
                vol_dfs.append(_load_volume(p).reindex(df_now.index))
            except Exception:
                continue
        if vol_dfs:
            vol_stack = pd.concat(vol_dfs, axis=1)
            avg_vol = vol_stack.mean(axis=1)
            cur_vol = vol_dfs[-1]
        else:
            avg_vol = pd.Series(index=df_now.index, dtype=float)
            cur_vol = pd.Series(index=df_now.index, dtype=float)

        sector_map = self._load_sector_map()

        result = pd.DataFrame({"close_now": df_now})
        result.index.name = "symbol"

        for label, ref_series in reference.items():
            result[f"ret_{label}"] = ((df_now - ref_series) / ref_series * 100).round(2)

        result["vol_ratio"] = (cur_vol / avg_vol).round(3)
        result.loc[result["vol_ratio"] > 50, "vol_ratio"] = np.nan

        result["sector"] = result.index.map(sector_map).fillna("OTHER")

        sector_median = result.groupby("sector")["ret_30d"].transform("median")
        result["sector_rel_30d"] = (result["ret_30d"] - sector_median).round(2)

        result["ret_30d_pct"] = _pct_rank(result["ret_30d"])
        result["ret_90d_pct"] = _pct_rank(result["ret_90d"])
        result["ret_365d_pct"] = _pct_rank(result["ret_365d"])
        result["vol_ratio_pct"] = _pct_rank(result["vol_ratio"])
        result["sector_rel_pct"] = _pct_rank(result["sector_rel_30d"])

        result["price_score"] = (
            result["ret_30d_pct"].fillna(50) * 0.35
            + result["ret_90d_pct"].fillna(50) * 0.25
            + result["ret_365d_pct"].fillna(50) * 0.20
            + result["sector_rel_pct"].fillna(50) * 0.15
            + result["vol_ratio_pct"].fillna(50) * 0.05
        ).round(2)

        result = result.reset_index()
        result["as_of_date"] = latest_dt.strftime("%Y-%m-%d")
        ordered = [
            "symbol", "close_now", "ret_30d", "ret_60d", "ret_90d", "ret_365d",
            "vol_ratio", "sector", "sector_rel_30d",
            "ret_30d_pct", "ret_90d_pct", "ret_365d_pct", "vol_ratio_pct",
            "sector_rel_pct", "price_score", "as_of_date",
        ]
        result = result[[c for c in ordered if c in result.columns]]

        if result.empty:
            raise ValueError("G-D-03: price momentum result is empty")

        self._save_atomic(result, OUTPUT_FILE)
        self._print_summary(result)
        return True

    def _load_sector_map(self) -> dict:
        path = CLASSIFICATION if CLASSIFICATION.exists() else CLASSIFICATION_FALLBACK
        if not path.exists():
            return {}
        df = pd.read_csv(path, usecols=["SYMBOL", "SECTOR"])
        df["SYMBOL"] = df["SYMBOL"].astype(str).str.strip().str.upper()
        return dict(zip(df["SYMBOL"], df["SECTOR"]))

    def _save_atomic(self, df: pd.DataFrame, path: Path):
        tmp = path.with_suffix(".tmp")
        df.to_csv(tmp, index=False)
        shutil.move(str(tmp), str(path))
        logger.info("[8A] Saved %s (%d rows, %d cols)", path.name, len(df), len(df.columns))

    def _print_summary(self, df: pd.DataFrame):
        print()
        print("=" * 65)
        print("PRICE MOMENTUM ENGINE - ADJUSTED/CALENDAR REBUILD COMPLETE")
        print("=" * 65)
        print(f"Symbols           : {len(df)}")
        print(f"As of date        : {df['as_of_date'].iloc[0]}")
        print(f"30D return range  : {df['ret_30d'].min():.1f}% to {df['ret_30d'].max():.1f}%")
        print(f"Symbols w/ 365D   : {df['ret_365d'].notna().sum()}")
        print(f"Price score range : {df['price_score'].min():.0f} to {df['price_score'].max():.0f}")
        print("=" * 65)


if __name__ == "__main__":
    PriceMomentumEngine().run()
