"""Build continuous stock-futures series from platform NSE F&O bhavcopy.

Reads both NSE bhavcopy schemas (legacy ``INSTRUMENT=...`` and current UDiFF
``FinInstrmTp``) read-only from ``data/NSE/bhavcopy/fno/YYYY/fo_YYYYMMDD.csv``:

* keeps stock futures only (``FUTSTK`` / ``STF``)
* selects the nearest expiry with more than ``roll_days`` calendar days left
* applies verified split/bonus corporate actions from the platform's derived
  corporate-actions file
* ratio back-adjusts all history before each roll using the last common day's
  new/old closing prices (same method as the verified standalone builder)
* carries volume, OI, lot size, contract expiry, roll flag and adjustment factor
"""

from __future__ import annotations

import csv
import logging
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .indicators import Bar

LOG = logging.getLogger("engines.rsi_cross.futures_builder")

STOCK_FUTURE_TYPES = {"STF", "FUTSTK"}
CANONICAL_COLUMNS = [
    "symbol", "trade_date", "expiry_date", "open", "high", "low", "close",
    "volume", "oi", "oi_change", "lot_size", "schema_variant", "source_file",
]
CONTINUOUS_COLUMNS = [
    "symbol", "slug", "trade_date", "open", "high", "low", "close", "close_unadjusted",
    "volume", "oi", "lot_size", "contract_expiry", "roll", "adj_factor",
]

_CURRENT_COLUMNS = {
    "TradDt": "trade_date_raw",
    "FinInstrmTp": "instrument_type",
    "TckrSymb": "symbol",
    "XpryDt": "expiry_date_raw",
    "OpnPric": "open",
    "HghPric": "high",
    "LwPric": "low",
    "ClsPric": "close",
    "OpnIntrst": "oi",
    "ChngInOpnIntrst": "oi_change",
    "TtlTradgVol": "volume",
    "NewBrdLotQty": "lot_size",
}
_LEGACY_COLUMNS = {
    "INSTRUMENT": "instrument_type",
    "SYMBOL": "symbol",
    "EXPIRY_DT": "expiry_date_raw",
    "OPEN": "open",
    "HIGH": "high",
    "LOW": "low",
    "CLOSE": "close",
    "CONTRACTS": "volume",
    "OPEN_INT": "oi",
    "CHG_IN_OI": "oi_change",
    "TIMESTAMP": "trade_date_raw",
}


class FuturesBuildError(RuntimeError):
    """Raised when no usable futures rows can be built."""


def slugify_symbol(symbol: str) -> str:
    return str(symbol or "").strip().upper().replace("&", "_").replace(" ", "")


def fno_file_date(path: Path | str) -> date | None:
    stem = Path(path).stem
    value = stem[3:] if stem.startswith("fo_") else stem
    if len(value) == 8 and value.isdigit():
        try:
            return date(int(value[:4]), int(value[4:6]), int(value[6:]))
        except ValueError:
            return None
    return None


def discover_fno_files(
    fno_dir: Path | str,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[Path]:
    base = Path(fno_dir)
    if not base.exists():
        return []
    files: list[tuple[date, Path]] = []
    for path in base.rglob("fo_*.csv"):
        day = fno_file_date(path)
        if day is None:
            continue
        if start_date is not None and day < start_date:
            continue
        if end_date is not None and day > end_date:
            continue
        files.append((day, path))
    files.sort(key=lambda item: (item[0], item[1].name))
    return [path for _, path in files]


def _parse_date_series(values: pd.Series) -> pd.Series:
    text = values.astype("string").str.strip()
    out = pd.to_datetime(text, errors="coerce", format="%d-%b-%Y")
    missing = out.isna() & text.notna()
    if missing.any():
        out.loc[missing] = pd.to_datetime(text.loc[missing], errors="coerce", format="mixed")
    missing = out.isna() & text.notna()
    if missing.any():
        out.loc[missing] = pd.to_datetime(text.loc[missing], errors="coerce", dayfirst=True)
    return out.dt.normalize()


def _numeric(values: pd.Series) -> pd.Series:
    return pd.to_numeric(
        values.astype(str).str.replace(",", "", regex=False).str.strip().replace({"": None, "-": None, "nan": None}),
        errors="coerce",
    )


def _header_columns(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.reader(handle)
        try:
            return [col.strip() for col in next(reader)]
        except StopIteration:
            return []


def read_fno_file(path: Path | str) -> pd.DataFrame:
    """Parse one F&O bhavcopy file into canonical stock-futures rows."""
    file_path = Path(path)
    columns = _header_columns(file_path)
    if not columns:
        return pd.DataFrame(columns=CANONICAL_COLUMNS)
    header_set = set(columns)
    is_current = "FinInstrmTp" in header_set
    mapping = _CURRENT_COLUMNS if is_current else _LEGACY_COLUMNS
    if not ({"instrument_type", "symbol"} <= set(mapping.values())):
        return pd.DataFrame(columns=CANONICAL_COLUMNS)
    wanted = set(mapping) | {"TradDt", "TIMESTAMP", "SYMBOL", "TckrSymb", "FinInstrmTp", "INSTRUMENT"}
    try:
        raw = pd.read_csv(
            file_path,
            usecols=lambda col: col.strip() in wanted,
            dtype=str,
            low_memory=False,
            skipinitialspace=True,
        )
    except Exception as exc:  # noqa: BLE001
        raise FuturesBuildError(f"{file_path.name}: {type(exc).__name__}: {exc}") from exc
    raw.columns = [str(col).strip() for col in raw.columns]
    rename = {src: dst for src, dst in mapping.items() if src in raw.columns}
    if not rename:
        return pd.DataFrame(columns=CANONICAL_COLUMNS)
    frame = raw.rename(columns=rename)
    if "instrument_type" not in frame.columns or "symbol" not in frame.columns:
        return pd.DataFrame(columns=CANONICAL_COLUMNS)
    instrument = frame["instrument_type"].astype(str).str.strip().str.upper()
    frame = frame[instrument.isin(STOCK_FUTURE_TYPES)].copy()
    if frame.empty:
        return pd.DataFrame(columns=CANONICAL_COLUMNS)

    fallback_day = fno_file_date(file_path)
    trade_dates = _parse_date_series(frame["trade_date_raw"]) if "trade_date_raw" in frame.columns else pd.Series(pd.NaT, index=frame.index)
    if fallback_day is not None:
        trade_dates = trade_dates.fillna(pd.Timestamp(fallback_day))
    frame["trade_date"] = trade_dates
    frame["expiry_date"] = _parse_date_series(frame["expiry_date_raw"]) if "expiry_date_raw" in frame.columns else pd.NaT
    frame["symbol"] = frame["symbol"].astype(str).str.strip().str.upper()
    for column in ("open", "high", "low", "close", "volume", "oi", "oi_change", "lot_size"):
        if column not in frame.columns:
            frame[column] = 0.0
        frame[column] = _numeric(frame[column])
    frame["volume"] = frame["volume"].fillna(0.0).clip(lower=0.0)
    frame["oi"] = frame["oi"].fillna(0.0).clip(lower=0.0)
    frame["oi_change"] = frame["oi_change"].fillna(0.0)
    frame["lot_size"] = frame["lot_size"].fillna(0.0).clip(lower=0.0)

    frame = frame.dropna(subset=["symbol", "trade_date", "expiry_date", "open", "high", "low", "close"])
    frame = frame[
        (frame["symbol"] != "")
        & (frame[["open", "high", "low", "close"]] > 0).all(axis=1)
        & (frame["high"] >= frame["low"])
        & (frame["expiry_date"] >= frame["trade_date"])
    ].copy()
    frame["schema_variant"] = "nse_current_v2" if is_current else "nse_legacy_v1"
    frame["source_file"] = file_path.name
    frame = frame.sort_values(["symbol", "trade_date", "expiry_date"])
    frame = frame.drop_duplicates(subset=["symbol", "trade_date", "expiry_date"], keep="last")
    return frame[CANONICAL_COLUMNS].reset_index(drop=True)


def load_futures_contracts(
    files: list[Path],
    *,
    max_workers: int = 6,
) -> tuple[pd.DataFrame, list[str]]:
    """Read many F&O files in parallel; unreadable files become warnings."""
    if not files:
        return pd.DataFrame(columns=CANONICAL_COLUMNS), []
    warnings: list[str] = []
    frames: list[pd.DataFrame] = []

    def _read(path: Path) -> tuple[pd.DataFrame | None, str | None]:
        try:
            return read_fno_file(path), None
        except Exception as exc:  # noqa: BLE001 - one bad file must not abort the build
            return None, f"{path.name}: {type(exc).__name__}: {exc}"

    workers = max(1, min(int(max_workers), len(files), 8))
    if workers == 1:
        results = [_read(path) for path in files]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_read, files))
    for frame, warning in results:
        if warning:
            warnings.append(warning)
        if frame is not None and not frame.empty:
            frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=CANONICAL_COLUMNS), warnings
    merged = pd.concat(frames, ignore_index=True)
    merged = merged.sort_values(["symbol", "trade_date", "expiry_date"])
    merged = merged.drop_duplicates(subset=["symbol", "trade_date", "expiry_date"], keep="last")
    return merged[CANONICAL_COLUMNS].reset_index(drop=True), warnings


def load_corporate_actions(path: Path | str | None) -> dict[str, list[tuple[pd.Timestamp, float]]]:
    """Load split/bonus actions from platform derived corporate-actions CSV.

    Returns ``{symbol: [(ex_date, ratio), ...]}`` where ``ratio = 1 / adjustment_factor``
    (old price per new price; 2.0 for a 1:1 bonus, 5.0 for a 5-for-1 split).
    """
    if not path:
        return {}
    file_path = Path(path)
    if not file_path.exists():
        return {}
    try:
        frame = pd.read_csv(file_path, dtype=str)
    except Exception as exc:  # noqa: BLE001
        LOG.warning("Could not read corporate actions %s: %s", file_path, exc)
        return {}
    if frame.empty:
        return {}
    frame.columns = [str(c).strip() for c in frame.columns]
    required = {"symbol", "exDate", "adjustment_type", "adjustment_factor"}
    if not required <= set(frame.columns):
        return {}
    types = frame["adjustment_type"].astype(str).str.strip().str.upper()
    factors = pd.to_numeric(frame["adjustment_factor"], errors="coerce")
    keep = types.isin({"SPLIT", "BONUS", "BONUS_SPLIT"}) & factors.notna() & (factors > 0) & (factors < 1)
    frame = frame[keep].copy()
    if frame.empty:
        return {}
    ex_dates = _parse_date_series(frame["exDate"])
    factors = pd.to_numeric(frame["adjustment_factor"], errors="coerce")
    actions: dict[str, list[tuple[pd.Timestamp, float]]] = {}
    for symbol, ex_date, factor in zip(frame["symbol"], ex_dates, factors):
        if pd.isna(ex_date) or pd.isna(factor):
            continue
        key = str(symbol).strip().upper()
        if not key:
            continue
        actions.setdefault(key, []).append((pd.Timestamp(ex_date), 1.0 / float(factor)))
    for items in actions.values():
        items.sort(key=lambda item: item[0])
    return actions


def apply_corporate_actions(
    contracts: pd.DataFrame,
    actions_by_symbol: dict[str, list[tuple[pd.Timestamp, float]]] | None,
) -> pd.DataFrame:
    """Apply split/bonus adjustments to raw contract rows and add ``ca_factor``."""
    work = contracts.copy()
    for column in ("open", "high", "low", "close", "volume", "oi", "lot_size"):
        if column not in work.columns:
            work[column] = 0.0
        work[column] = pd.to_numeric(work[column], errors="coerce").astype("float64")
    work["raw_close"] = work["close"].astype("float64")
    work["ca_factor"] = 1.0
    if not actions_by_symbol:
        return work
    work = work.reset_index(drop=True)
    symbols = work["symbol"].astype(str).to_numpy()
    work_dates = pd.to_datetime(work["trade_date"])
    for symbol, actions in actions_by_symbol.items():
        positions = np.flatnonzero(symbols == symbol)
        if len(positions) == 0 or not actions:
            continue
        dates = work_dates.iloc[positions]
        for ex_date, ratio in actions:
            if ratio <= 0 or abs(ratio - 1.0) <= 1e-12:
                continue
            mask = (dates < pd.Timestamp(ex_date)).to_numpy()
            selected = positions[mask]
            if len(selected) == 0:
                continue
            inv_ratio = 1.0 / float(ratio)
            for column in ("open", "high", "low", "close"):
                work.loc[selected, column] = work.loc[selected, column] * inv_ratio
            work.loc[selected, "volume"] = work.loc[selected, "volume"] * float(ratio)
            work.loc[selected, "ca_factor"] = work.loc[selected, "ca_factor"] * inv_ratio
    return work


def stitch_continuous(
    contracts: pd.DataFrame,
    *,
    roll_days: int = 3,
    actions_by_symbol: dict[str, list[tuple[pd.Timestamp, float]]] | None = None,
) -> pd.DataFrame:
    """Ratio back-adjusted continuous futures series per symbol from raw contracts."""
    if contracts is None or contracts.empty:
        return pd.DataFrame(columns=CONTINUOUS_COLUMNS)
    work = contracts.copy()
    numeric_columns = ["open", "high", "low", "close", "volume", "oi", "lot_size"]
    for column in numeric_columns:
        work[column] = pd.to_numeric(work[column], errors="coerce")
    work["trade_date"] = pd.to_datetime(work["trade_date"]).dt.normalize()
    work["expiry_date"] = pd.to_datetime(work["expiry_date"]).dt.normalize()
    work["symbol"] = work["symbol"].astype(str).str.strip().str.upper()
    work = work.dropna(subset=["symbol", "trade_date", "expiry_date", "open", "high", "low", "close"])
    work = work[(work[["open", "high", "low", "close"]] > 0).all(axis=1)]
    work = work.drop_duplicates(subset=["symbol", "trade_date", "expiry_date"], keep="last")
    work = work.sort_values(["symbol", "trade_date", "expiry_date"]).reset_index(drop=True)
    if work.empty:
        return pd.DataFrame(columns=CONTINUOUS_COLUMNS)
    work = apply_corporate_actions(work, actions_by_symbol)
    work["raw_close"] = work["raw_close"].fillna(work["close"])
    work["days_left"] = (work["expiry_date"] - work["trade_date"]).dt.days

    selected = (
        work[work["days_left"] > int(roll_days)]
        .sort_values(["symbol", "trade_date", "expiry_date"])
        .drop_duplicates(subset=["symbol", "trade_date"], keep="first")
        .sort_values(["symbol", "trade_date"])
        .reset_index(drop=True)
    )
    # On an expiry day a symbol may have only contracts within roll_days left and no
    # next-month contract.  Keep those sessions by falling back to the nearest
    # non-expired contract instead of dropping the day from the continuous series.
    all_dates = work[["symbol", "trade_date"]].drop_duplicates()
    missing = all_dates.merge(
        selected[["symbol", "trade_date"]], on=["symbol", "trade_date"], how="left", indicator=True
    )
    missing = missing[missing["_merge"] == "left_only"][["symbol", "trade_date"]]
    if not missing.empty:
        candidates = (
            work[work["days_left"] >= 0]
            .sort_values(["symbol", "trade_date", "expiry_date"])
            .drop_duplicates(subset=["symbol", "trade_date"], keep="first")
        )
        fallback = candidates.merge(missing, on=["symbol", "trade_date"], how="inner")
        if not fallback.empty:
            selected = pd.concat([selected, fallback], ignore_index=True)
            selected = selected.sort_values(["symbol", "trade_date"]).reset_index(drop=True)
    if selected.empty:
        return pd.DataFrame(columns=CONTINUOUS_COLUMNS)

    output_frames: list[pd.DataFrame] = []
    for symbol, sel in selected.groupby("symbol", sort=True):
        sel = sel.reset_index(drop=True)
        n = len(sel)
        dates = list(pd.to_datetime(sel["trade_date"]))
        expiries = list(pd.to_datetime(sel["expiry_date"]))
        old_closes = sel["close"].to_numpy(dtype="float64")
        sub = work[work["symbol"] == symbol]
        lookup = {
            (pd.Timestamp(d), pd.Timestamp(e)): float(c)
            for d, e, c in zip(sub["trade_date"], sub["expiry_date"], sub["close"])
        }
        roll_positions: list[int] = []
        ratios: dict[int, float] = {}
        for i in range(1, n):
            if expiries[i] != expiries[i - 1]:
                roll_positions.append(i)
                new_close_prev = lookup.get((dates[i - 1], expiries[i]))
                old_close_prev = float(old_closes[i - 1])
                ratio = 1.0
                if new_close_prev and old_close_prev > 0 and new_close_prev > 0:
                    candidate = float(new_close_prev) / old_close_prev
                    if math.isfinite(candidate) and candidate > 0:
                        ratio = candidate
                ratios[i] = ratio
        factor = np.ones(n, dtype="float64")
        multiplier = 1.0
        for i in range(n - 1, -1, -1):
            factor[i] = multiplier
            if i in ratios:
                multiplier *= ratios[i]
        roll_flags = np.zeros(n, dtype=bool)
        if roll_positions:
            roll_flags[np.asarray(roll_positions, dtype=int)] = True
        ca = sel["ca_factor"].to_numpy(dtype="float64")
        symbol_frame = pd.DataFrame(
            {
                "symbol": symbol,
                "slug": slugify_symbol(symbol),
                "trade_date": sel["trade_date"].to_numpy(),
                "open": sel["open"].to_numpy(dtype="float64") * factor,
                "high": sel["high"].to_numpy(dtype="float64") * factor,
                "low": sel["low"].to_numpy(dtype="float64") * factor,
                "close": old_closes * factor,
                "close_unadjusted": sel["raw_close"].to_numpy(dtype="float64"),
                "volume": sel["volume"].fillna(0.0).to_numpy(dtype="float64"),
                "oi": sel["oi"].fillna(0.0).to_numpy(dtype="float64"),
                "lot_size": sel["lot_size"].fillna(0.0).to_numpy(dtype="float64"),
                "contract_expiry": sel["expiry_date"].to_numpy(),
                "roll": roll_flags,
                "adj_factor": factor * ca,
            }
        )
        output_frames.append(symbol_frame)
    if not output_frames:
        return pd.DataFrame(columns=CONTINUOUS_COLUMNS)
    out = pd.concat(output_frames, ignore_index=True)
    out = out.sort_values(["symbol", "trade_date"]).reset_index(drop=True)
    out["trade_date"] = pd.to_datetime(out["trade_date"]).dt.normalize()
    out["contract_expiry"] = pd.to_datetime(out["contract_expiry"]).dt.normalize()
    return out[CONTINUOUS_COLUMNS]


def build_active_universe(
    contracts: pd.DataFrame,
    classification: dict[str, dict[str, str]] | None = None,
    *,
    latest_date: pd.Timestamp | date | None = None,
) -> pd.DataFrame:
    """Active F&O stock-futures symbols from the latest bhavcopy day + sector tags."""
    columns = ["symbol", "slug", "sector", "theme", "industry", "latest_expiry", "lot_size", "is_active"]
    if contracts is None or contracts.empty:
        return pd.DataFrame(columns=columns)
    work = contracts.copy()
    work["trade_date"] = pd.to_datetime(work["trade_date"]).dt.normalize()
    work["expiry_date"] = pd.to_datetime(work["expiry_date"]).dt.normalize()
    latest = pd.Timestamp(latest_date).normalize() if latest_date is not None else work["trade_date"].max()
    day_rows = work[work["trade_date"] == latest].copy()
    if day_rows.empty:
        return pd.DataFrame(columns=columns)
    day_rows = day_rows[day_rows["expiry_date"] >= latest]
    if day_rows.empty:
        return pd.DataFrame(columns=columns)
    day_rows = day_rows.sort_values(["symbol", "expiry_date"])
    nearest = day_rows.drop_duplicates(subset="symbol", keep="first")
    classification = classification or {}
    rows: list[dict[str, Any]] = []
    for row in nearest.itertuples(index=False):
        symbol = str(row.symbol).strip().upper()
        meta = classification.get(symbol, {})
        rows.append(
            {
                "symbol": symbol,
                "slug": slugify_symbol(symbol),
                "sector": (meta.get("sector") or "UNKNOWN") if isinstance(meta, dict) else "UNKNOWN",
                "theme": (meta.get("theme") or "") if isinstance(meta, dict) else "",
                "industry": (meta.get("industry") or "") if isinstance(meta, dict) else "",
                "latest_expiry": pd.Timestamp(getattr(row, "expiry_date")).normalize(),
                "lot_size": float(getattr(row, "lot_size", 0.0) or 0.0),
                "is_active": True,
            }
        )
    out = pd.DataFrame(rows, columns=columns)
    return out.sort_values("symbol").reset_index(drop=True)


def bars_from_continuous(frame: pd.DataFrame) -> list[Bar]:
    """Convert a continuous-futures DataFrame slice (one symbol) into Bar records."""
    if frame is None or frame.empty:
        return []
    bars: list[Bar] = []
    for row in frame.sort_values("trade_date").itertuples(index=False):
        day = pd.Timestamp(row.trade_date).date()
        expiry = getattr(row, "contract_expiry", None)
        expiry_text = pd.Timestamp(expiry).date().isoformat() if expiry is not None and not pd.isna(expiry) else ""
        bars.append(
            Bar(
                date=day,
                open=float(row.open),
                high=float(row.high),
                low=float(row.low),
                close=float(row.close),
                volume=float(row.volume or 0.0),
                oi=float(getattr(row, "oi", 0.0) or 0.0),
                roll=bool(getattr(row, "roll", False)),
                contract_expiry=expiry_text,
            )
        )
    return bars


def detect_suspicious_drops(
    continuous: pd.DataFrame,
    *,
    threshold: float = -0.25,
) -> list[dict[str, Any]]:
    """Flag single-day continuous-futures returns at/below ``threshold``.

    Remaining drops of this size after applying verified corporate actions are
    usually unadjusted splits/bonus/demergers (F&O circuit limits are far
    smaller).  They are surfaced as build warnings rather than silently adjusted.
    """
    if continuous is None or continuous.empty:
        return []
    work = continuous[["symbol", "trade_date", "close"]].copy()
    work["trade_date"] = pd.to_datetime(work["trade_date"]).dt.normalize()
    work = work.sort_values(["symbol", "trade_date"])
    work["prev_close"] = work.groupby("symbol")["close"].shift(1)
    work["ret"] = work["close"] / work["prev_close"] - 1.0
    hits = work[work["ret"] <= float(threshold)].copy()
    if hits.empty:
        return []
    hits = hits.sort_values("ret")
    return [
        {
            "symbol": str(row.symbol),
            "date": pd.Timestamp(row.trade_date).date().isoformat(),
            "return_pct": round(float(row.ret) * 100.0, 2),
            "prev_close": round(float(row.prev_close), 2),
            "close": round(float(row.close), 2),
        }
        for row in hits.itertuples(index=False)
    ]


def resolve_latest_fno_date(fno_dir: Path | str) -> date | None:
    files = discover_fno_files(fno_dir)
    if not files:
        return None
    return fno_file_date(files[-1])


def file_window_start(latest: date, years: int) -> date:
    return latest - timedelta(days=int(years * 365.25) + 30)
