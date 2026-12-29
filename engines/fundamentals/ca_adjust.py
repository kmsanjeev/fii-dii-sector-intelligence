"""Corporate-action (bonus/split) share-basis adjustment helpers.

NSE derived corporate actions store ``adjustment_factor`` as the price
multiplier (< 1 for bonus/split): historical prices/EPS are multiplied by the
factor to express them on the current (post-action) per-share basis, while the
current share count is divided by the factor.

Actions are applied only when their ex-date is strictly after the reporting
period end and on/before the valuation/as-of date.
"""
from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from engines.common import config as cfg

CA_PATH = cfg.NSE_DIR / "equity_master" / "nse_corporate_actions_derived.csv"


def _parse_dates(series: pd.Series) -> pd.Series:
    # NSE dates are DD-Mon-YYYY; mixed handles occasional ISO values.
    return pd.to_datetime(series, format="mixed", dayfirst=True, errors="coerce").dt.normalize()


@lru_cache(maxsize=4)
def _load_adjustments(path_text: str, mtime: float) -> pd.DataFrame:
    try:
        df = pd.read_csv(path_text, low_memory=False)
    except Exception:
        return pd.DataFrame(columns=["symbol", "ex_date", "adjustment_factor"])
    if df.empty or "adjustment_factor" not in df.columns:
        return pd.DataFrame(columns=["symbol", "ex_date", "adjustment_factor"])
    df = df.copy()
    df["symbol"] = df.get("symbol", "").astype(str).str.strip().str.upper()
    df["adjustment_factor"] = pd.to_numeric(df["adjustment_factor"], errors="coerce")
    df["ex_date"] = _parse_dates(df.get("exDate", df.get("ex_date", pd.Series(dtype=str))))
    df = df[
        df["adjustment_factor"].notna()
        & (df["adjustment_factor"] > 0)
        & (df["adjustment_factor"] < 1)
        & df["ex_date"].notna()
    ]
    return df[["symbol", "ex_date", "adjustment_factor"]].reset_index(drop=True)


def load_adjustments(path: Optional[Path] = None) -> pd.DataFrame:
    target = Path(path) if path is not None else CA_PATH
    try:
        mtime = target.stat().st_mtime
    except OSError:
        return pd.DataFrame(columns=["symbol", "ex_date", "adjustment_factor"])
    return _load_adjustments(str(target), mtime)


@lru_cache(maxsize=8)
def _load_symbol_adjustments(path_text: str, mtime: float) -> dict:
    df = _load_adjustments(path_text, mtime)
    out: dict = {}
    if df.empty:
        return out
    for sym, grp in df.groupby("symbol", sort=False):
        out[str(sym)] = (
            grp["ex_date"].to_numpy(dtype="datetime64[ns]"),
            grp["adjustment_factor"].to_numpy(dtype=float),
        )
    return out


def cumulative_factor(
    symbol: str,
    period_end,
    as_of=None,
    adjustments: Optional[pd.DataFrame] = None,
    filing_date=None,
) -> float:
    """Return the cumulative price factor for actions not yet reflected in a filing.

    Actions with ex-date after ``period_end`` and on/before ``as_of`` normally
    adjust the reported per-share basis. If the filing was submitted on/after the
    ex-date (``filing_date >= ex-date``), Indian filings/Ind-AS EPS already
    restate the reported share/EPS basis for the bonus/split, so that action is
    not applied again.
    """
    if as_of is None:
        as_of = date.today()
    if period_end is None:
        return 1.0
    try:
        start = pd.Timestamp(period_end).normalize()
        end = pd.Timestamp(as_of).normalize()
    except Exception:
        return 1.0
    if pd.isna(start) or pd.isna(end) or end <= start:
        return 1.0
    sym = str(symbol).strip().upper()
    if adjustments is None:
        try:
            mtime = CA_PATH.stat().st_mtime
        except OSError:
            return 1.0
        by_symbol = _load_symbol_adjustments(str(CA_PATH), mtime)
        item = by_symbol.get(sym)
        if item is None:
            return 1.0
        ex_dates, factors = item
        start_np = np.datetime64(start.to_datetime64(), "ns")
        end_np = np.datetime64(end.to_datetime64(), "ns")
        mask = (ex_dates > start_np) & (ex_dates <= end_np)
        if filing_date is not None and not pd.isna(filing_date):
            try:
                filed = pd.Timestamp(filing_date).normalize()
            except Exception:
                filed = None
            if filed is not None and not pd.isna(filed):
                mask &= ex_dates > np.datetime64(filed.to_datetime64(), "ns")
        if not mask.any():
            return 1.0
        return float(np.prod(factors[mask]))
    if adjustments.empty:
        return 1.0
    rows = adjustments[
        (adjustments["symbol"] == sym)
        & (adjustments["ex_date"] > start)
        & (adjustments["ex_date"] <= end)
    ]
    if filing_date is not None and not pd.isna(filing_date):
        try:
            filed = pd.Timestamp(filing_date).normalize()
        except Exception:
            filed = None
        if filed is not None and not pd.isna(filed):
            rows = rows[rows["ex_date"] > filed]
    if rows.empty:
        return 1.0
    return float(rows["adjustment_factor"].prod())


def adjusted_eps_value(
    symbol: str,
    eps,
    period_end,
    as_of=None,
    adjustments: Optional[pd.DataFrame] = None,
) -> Optional[float]:
    """Adjust a reported period EPS for actions after ``period_end`` to ``as_of`` basis."""
    try:
        val = float(eps)
    except (TypeError, ValueError):
        return None
    if pd.isna(val):
        return None
    factor = cumulative_factor(symbol, period_end, as_of, adjustments)
    return val * factor


def adjusted_shares_value(
    symbol: str,
    shares_cr,
    period_end,
    as_of=None,
    adjustments: Optional[pd.DataFrame] = None,
) -> Optional[float]:
    """Convert shares reported at ``period_end`` to current-basis shares at ``as_of``."""
    try:
        val = float(shares_cr)
    except (TypeError, ValueError):
        return None
    if pd.isna(val) or val <= 0:
        return None
    factor = cumulative_factor(symbol, period_end, as_of, adjustments)
    if factor <= 0:
        return None
    return val / factor
