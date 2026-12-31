"""
NSE Equity Acquisition Engine
Phase-2 Acquisition Foundation

Migrated From:
- run_step1_extract_bhavcopy_zip.py
- run_step1b_hist_bhavcopy_pull.py

Storage:
data/NSE/bhavcopy/equity/YYYY/

Outputs:
bhavcopy_YYYYMMDD.csv
bhavcopy_YYYYMMDD.parquet

Reports:
bhavcopy_registry.csv
bhavcopy_coverage_report.csv
missing_dates_report.csv
integrity_report.csv
"""

import argparse
import asyncio
import json
import uuid
from datetime import date, datetime
from io import BytesIO, StringIO
from pathlib import Path
from nselib import capital_market

import sys
import zipfile

import aiohttp
import os
import pandas as pd

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engines.common.config import (
    NSE_EQUITY_BHAVCOPY_DIR,
    BHAVCOPY_DIR,
    CACHE_DIR,
    REPORTS_DIR,
    NSE_EQUITY_VALIDATION_YEARS,
    EQUITY_MASTER_DIR,
    MIN_CONCURRENCY,
    MAX_CONCURRENCY,
    HISTORY_SERIES,
)

from engines.common.logger import get_logger
from engines.common.progress import progress
from engines.common.holiday_engine import (
    get_trading_days,
    update_nse_holidays,
    refresh_special_sessions,
)

logger = get_logger("nse_equity_acquisition")

# Derived reports and caches live outside the raw bhavcopy tree (raw immutable).
EQUITY_REPORTS_DIR = REPORTS_DIR / "equity_acquisition"
REGISTRY_FILE = EQUITY_REPORTS_DIR / "bhavcopy_registry.csv"
COVERAGE_FILE = EQUITY_REPORTS_DIR / "bhavcopy_coverage_report.csv"
AVAILABLE_YEARS_FILE = EQUITY_REPORTS_DIR / "available_years.csv"
INTEGRITY_FILE = EQUITY_REPORTS_DIR / "integrity_report.csv"
MISSING_DATES_FILE = EQUITY_REPORTS_DIR / "missing_dates_report.csv"
EQUITY_VALIDATION_CACHE_FILE = CACHE_DIR / "equity_validation_cache.json"
ISIN_OVERLAY_DIR = CACHE_DIR / "equity_isin_overlay"
DOWNLOAD_TMP_DIR = CACHE_DIR / "equity_download_tmp"
_EQUITY_VALIDATION_CACHE: dict[str, list[int]] | None = None


def _atomic_write_csv(df: pd.DataFrame, path: Path) -> None:
    """Write CSV via temp file + atomic replace; never leaves partial output."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        df.to_csv(tmp, index=False)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


BASE_URL = (
    "https://nsearchives.nseindia.com/products/content"
)

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "text/csv",
    "Accept-Language": "en-US,en;q=0.9",
}

BHAVCOPY_SCHEMA = {
    "SYMBOL": "string",
    "SERIES": "string",
    "OPEN_PRICE": "float64",
    "HIGH_PRICE": "float64",
    "LOW_PRICE": "float64",
    "CLOSE_PRICE": "float64",
    "TTL_TRD_QNTY": "int64",
    "TRADE_DATE": "datetime64[ns]",
}

def get_optimal_workers():

    cpu_count = os.cpu_count() or 4

    workers = min(
        MAX_CONCURRENCY,
        cpu_count
    )

    workers = max(
        MIN_CONCURRENCY,
        workers
    )

    return workers

def ensure_year_dir(year: int) -> Path:

    year_dir = (
        NSE_EQUITY_BHAVCOPY_DIR /
        str(year)
    )

    year_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    return year_dir
    
def compute_validation_range():

    today = date.today()

    start = date(
        today.year -
        NSE_EQUITY_VALIDATION_YEARS,
        1,
        1
    )

    return start, today


UDIFF_COLUMN_MAP = {
    "TCKRSYMB": "SYMBOL",
    "SCTYSRS": "SERIES",
    "OPNPRIC": "OPEN_PRICE",
    "HGHPRIC": "HIGH_PRICE",
    "LWPRIC": "LOW_PRICE",
    "CLSPRIC": "CLOSE_PRICE",
    "LASTPRIC": "LAST_PRICE",
    "PRVSCLSGPRIC": "PREV_CLOSE",
    "TTLTRADGVOL": "TTL_TRD_QNTY",
    "TTLNBOFTXSEXCTD": "NO_OF_TRADES",
    "TRADDT": "TRADE_DATE",
}


def normalize_columns(df: pd.DataFrame):

    df.columns = (
        df.columns
        .str.strip()
        .str.upper()
    )

    # NSE UDiFF reports trade value in rupees; legacy bhavcopy uses lakhs.
    if (
        "TTLTRFVAL" in df.columns
        and "TURNOVER_LACS" not in df.columns
        and "TOTTRDVAL" not in df.columns
    ):
        df["TURNOVER_LACS"] = (
            pd.to_numeric(df["TTLTRFVAL"], errors="coerce") / 100_000.0
        )

    df.rename(
        columns={
            "OPEN": "OPEN_PRICE",
            "HIGH": "HIGH_PRICE",
            "LOW": "LOW_PRICE",
            "CLOSE": "CLOSE_PRICE",
            "TOTTRDQTY": "TTL_TRD_QNTY",
            "TOTTRD_QTY": "TTL_TRD_QNTY",
            "TOTTRDVAL": "TURNOVER_LACS",
            "TOTALTRADES": "NO_OF_TRADES",
            "PREVCLOSE": "PREV_CLOSE",
            "LAST": "LAST_PRICE",
            "TIMESTAMP": "TRADE_DATE",
            **UDIFF_COLUMN_MAP,
        },
        inplace=True,
    )

    return df


# Optional UDiFF fields preserved when the source carries them.  The previous
# enforce_schema() kept ONLY the 8 core columns, silently dropping PREV_CLOSE,
# turnover, trades, delivery and ISIN on every download.
OPTIONAL_BHAVCOPY_COLUMNS = [
    "PREV_CLOSE",
    "LAST_PRICE",
    "AVG_PRICE",
    "TURNOVER_LACS",
    "NO_OF_TRADES",
    "DELIV_QTY",
    "DELIV_PER",
    "ISIN",
]


def enforce_schema(
    df: pd.DataFrame
) -> pd.DataFrame:

    df = normalize_columns(df)

    missing = (
        set(BHAVCOPY_SCHEMA)
        - set(df.columns)
    )

    if missing:
        raise ValueError(
            f"Missing columns: {missing}"
        )

    keep = list(BHAVCOPY_SCHEMA.keys()) + [
        c for c in OPTIONAL_BHAVCOPY_COLUMNS if c in df.columns
    ]
    df = df[keep].copy()

    return df


def is_valid_bhavcopy(
    file_path: Path
) -> bool:

    try:
        if not file_path.exists() or file_path.stat().st_size < 50:
            return False
        with open(file_path, "r", encoding="utf-8", errors="replace") as fh:
            header = fh.readline().strip().lstrip("\ufeff")
        if not header:
            return False
        columns = {
            c.strip().strip('"').upper()
            for c in header.split(",")
        }
        required = {
            "SYMBOL",
            "SERIES",
            "OPEN_PRICE",
            "HIGH_PRICE",
            "LOW_PRICE",
            "CLOSE_PRICE",
        }
        return required.issubset(columns)
    except Exception:
        return False


def _load_equity_validation_cache() -> dict[str, list[int]]:
    global _EQUITY_VALIDATION_CACHE
    if _EQUITY_VALIDATION_CACHE is None:
        try:
            if EQUITY_VALIDATION_CACHE_FILE.exists():
                raw = json.loads(EQUITY_VALIDATION_CACHE_FILE.read_text(encoding="utf-8"))
                _EQUITY_VALIDATION_CACHE = {str(k): list(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
            else:
                _EQUITY_VALIDATION_CACHE = {}
        except Exception:
            _EQUITY_VALIDATION_CACHE = {}
    return _EQUITY_VALIDATION_CACHE


def _save_equity_validation_cache() -> None:
    if _EQUITY_VALIDATION_CACHE is None:
        return
    try:
        EQUITY_VALIDATION_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = EQUITY_VALIDATION_CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_EQUITY_VALIDATION_CACHE, separators=(",", ":")), encoding="utf-8")
        tmp.replace(EQUITY_VALIDATION_CACHE_FILE)
    except OSError:
        pass


def _is_valid_bhavcopy_cached(file_path: Path) -> bool:
    try:
        stat = file_path.stat()
    except OSError:
        return False
    cache = _load_equity_validation_cache()
    key = file_path.relative_to(NSE_EQUITY_BHAVCOPY_DIR).as_posix()
    signature = [stat.st_mtime_ns, stat.st_size]
    if cache.get(key) == signature:
        return True
    ok = is_valid_bhavcopy(file_path)
    if ok:
        cache[key] = signature
    else:
        cache.pop(key, None)
    return ok


_ISIN_LOOKUP_CACHE: dict = {"mtime": None, "map": {}}


def _read_symbol_isin(csv_path: Path, symbol_col: str, isin_col: str) -> dict:
    if not csv_path.exists():
        return {}
    try:
        df = pd.read_csv(csv_path, usecols=[symbol_col, isin_col], dtype=str)
    except Exception:
        return {}
    mapping: dict = {}
    for sym, isin in zip(df[symbol_col], df[isin_col]):
        s = str(sym or "").strip().upper()
        i = str(isin or "").strip().upper()
        if s and s != "NAN" and i and i != "NAN":
            mapping[s] = i
    return mapping


def _isin_lookup() -> dict:
    """SYMBOL -> ISIN from official NSE masters (fallback for UDiFF archive gaps).

    ``equity_master.csv`` carries ISIN but can be sparse; the fundamentals master
    (``company_fundamentals_master.csv``) has ISIN for all active classified names.
    """
    try:
        master = EQUITY_MASTER_DIR / "equity_master.csv"
        fundamentals = EQUITY_MASTER_DIR / "company_fundamentals_master.csv"
        stamp = tuple(
            p.stat().st_mtime if p.exists() else None
            for p in (master, fundamentals)
        )
        if _ISIN_LOOKUP_CACHE["mtime"] == stamp and _ISIN_LOOKUP_CACHE["map"]:
            return _ISIN_LOOKUP_CACHE["map"]
        mapping = _read_symbol_isin(fundamentals, "symbol", "isin")
        mapping.update(_read_symbol_isin(master, "SYMBOL", "ISIN"))
        _ISIN_LOOKUP_CACHE["mtime"] = stamp
        _ISIN_LOOKUP_CACHE["map"] = mapping
        return mapping
    except Exception:
        return {}


def _finalize_full_schema(df):
    """Ensure ISIN exists (filling from NSE masters when the UDiFF file is missing)."""
    if df is None:
        return None
    if "ISIN" not in df.columns:
        lookup = _isin_lookup()
        if lookup:
            df = df.copy()
            df["ISIN"] = (
                df["SYMBOL"].astype(str).str.strip().str.upper().map(lookup)
            )
    else:
        missing = df["ISIN"].isna() | (df["ISIN"].astype(str).str.strip() == "")
        if missing.any():
            lookup = _isin_lookup()
            if lookup:
                df = df.copy()
                mapped = df["SYMBOL"].astype(str).str.strip().str.upper().map(lookup)
                df.loc[missing, "ISIN"] = mapped.loc[missing]
    return enforce_schema(df)


def _prepare_eq_frame(raw, trade_date):
    """Normalize a raw NSE frame (legacy/UDiFF) and keep EQ + REIT/InvIT series.

    RR (REITs) and IV (InvITs) trade like equity and show up in broker holdings;
    dropping them here left their per-symbol price cache missing, so broker
    valuation fell back to zero/avg-cost for those units.
    """
    if raw is None or len(raw) == 0:
        return None
    df = normalize_columns(raw.copy())
    if "SERIES" in df.columns:
        df["SERIES"] = df["SERIES"].astype(str).str.strip().str.upper()
        df = df[df["SERIES"].isin(HISTORY_SERIES)].copy()
    if df.empty:
        return None
    df["TRADE_DATE"] = pd.to_datetime(trade_date)
    return df


def _merge_full_bhavcopy(udiff_raw, legacy_raw, trade_date):
    """Merge UDiFF (ISIN/prev close/turnover/trades) with legacy delivery fields.

    Legacy ``sec_bhavdata_full`` / nselib ``bhav_copy_with_delivery`` carries
    DELIV_QTY/DELIV_PER/AVG_PRICE but no ISIN; UDiFF carries ISIN plus prev
    close/turnover/trades but no delivery columns.  Combining both yields the
    full raw schema required by the pre-plot checkpoint and downstream history.
    """
    udiff = _prepare_eq_frame(udiff_raw, trade_date)
    legacy = _prepare_eq_frame(legacy_raw, trade_date)
    if udiff is None and legacy is None:
        return None

    if udiff is not None:
        for col in ("PREV_CLOSE", "TURNOVER_LACS", "NO_OF_TRADES", "LAST_PRICE"):
            if col in udiff.columns:
                udiff[col] = pd.to_numeric(udiff[col], errors="coerce")
    if legacy is not None:
        for col in (
            "PREV_CLOSE", "LAST_PRICE", "AVG_PRICE", "TURNOVER_LACS",
            "NO_OF_TRADES", "DELIV_QTY", "DELIV_PER",
        ):
            if col in legacy.columns:
                legacy[col] = pd.to_numeric(legacy[col], errors="coerce")

    if legacy is None:
        return _finalize_full_schema(udiff)
    if udiff is None:
        return _finalize_full_schema(legacy)

    add_cols = [
        c for c in ("ISIN", "PREV_CLOSE", "LAST_PRICE", "TURNOVER_LACS", "NO_OF_TRADES")
        if c in udiff.columns
    ]
    merged = legacy.copy()
    if add_cols:
        extra = udiff[["SYMBOL"] + add_cols].drop_duplicates(subset=["SYMBOL"], keep="last")
        merged = merged.merge(extra, on="SYMBOL", how="left", suffixes=("", "__UDIFF"))
        for col in add_cols:
            alt = f"{col}__UDIFF"
            if alt not in merged.columns:
                continue
            if col == "ISIN":
                if col in merged.columns:
                    merged[col] = merged[alt].where(merged[alt].notna(), merged[col])
                else:
                    merged[col] = merged[alt]
            elif col not in merged.columns:
                merged[col] = merged[alt]
            else:
                merged[col] = merged[col].where(merged[col].notna(), merged[alt])
            merged = merged.drop(columns=[alt])
    return _finalize_full_schema(merged)


def fetch_from_nselib(trade_date):
    """Primary source: nselib UDiFF equities + legacy delivery report merged."""
    ddmmyyyy = trade_date.strftime("%d-%m-%Y")
    udiff_raw = None
    legacy_raw = None
    try:
        udiff_raw = capital_market.bhav_copy_equities(ddmmyyyy)
    except Exception:
        udiff_raw = None
    try:
        legacy_raw = capital_market.bhav_copy_with_delivery(ddmmyyyy)
    except Exception:
        legacy_raw = None
    try:
        return _merge_full_bhavcopy(udiff_raw, legacy_raw, trade_date)
    except Exception:
        return None


def _parse_legacy_bhavcopy_text(text, trade_date):
    try:
        df = pd.read_csv(StringIO(text), engine="c", on_bad_lines="skip")
    except Exception:
        df = pd.read_csv(StringIO(text), engine="python", on_bad_lines="skip")
    return _prepare_eq_frame(df, trade_date)


async def fetch_legacy_archive(session, trade_date):
    """Legacy sec_bhavdata_full CSV from NSE archive (PREV_CLOSE/delivery/trades)."""
    filename = f"sec_bhavdata_full_{trade_date.strftime('%d%m%Y')}.csv"
    url = f"{BASE_URL}/{filename}"
    async with session.get(url) as response:
        if response.status != 200:
            return None
        raw = await response.read()
    if len(raw) < 100:
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    try:
        return _parse_legacy_bhavcopy_text(text, trade_date)
    except Exception:
        return None


async def fetch_udiff_archive(session, trade_date):
    """UDiFF CM bhavcopy zip from NSE archive (ISIN, prev close, turnover, trades)."""
    ymd = trade_date.strftime("%Y%m%d")
    url = (
        "https://nsearchives.nseindia.com/content/cm/"
        f"BhavCopy_NSE_CM_0_0_0_{ymd}_F_0000.csv.zip"
    )
    async with session.get(url) as response:
        if response.status != 200:
            return None
        raw = await response.read()
    if len(raw) < 100:
        return None
    try:
        with zipfile.ZipFile(BytesIO(raw)) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if not names:
                return None
            data = zf.read(names[0])
    except Exception:
        return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    try:
        df = pd.read_csv(StringIO(text), engine="c", on_bad_lines="skip")
    except Exception:
        df = pd.read_csv(StringIO(text), engine="python", on_bad_lines="skip")
    return _prepare_eq_frame(df, trade_date)


async def fetch_bhavcopy(session, trade_date):
    """Archive fallback: legacy full CSV + UDiFF zip merged into the full schema."""
    legacy_raw = None
    udiff_raw = None
    try:
        legacy_raw = await fetch_legacy_archive(session, trade_date)
    except Exception:
        legacy_raw = None
    try:
        udiff_raw = await fetch_udiff_archive(session, trade_date)
    except Exception:
        udiff_raw = None
    merged = None
    try:
        merged = _merge_full_bhavcopy(udiff_raw, legacy_raw, trade_date)
    except Exception:
        merged = None
    if merged is None:
        raise FileNotFoundError(trade_date)
    return merged


async def process_day(
    semaphore,
    session,
    trade_date,
    force: bool = False,
):
    async with semaphore:
        year_dir = ensure_year_dir(trade_date.year)
        base_name = f"bhavcopy_{trade_date.strftime('%Y%m%d')}"
        csv_file = year_dir / f"{base_name}.csv"
        parquet_file = year_dir / f"{base_name}.parquet"

        # VALID FILE EXISTS -- raw files are immutable; never rewrite them.
        if csv_file.exists() and is_valid_bhavcopy(csv_file):
            if not parquet_file.exists():
                try:
                    tmp_pq = DOWNLOAD_TMP_DIR / f"{base_name}.{uuid.uuid4().hex[:8]}.tmp.parquet"
                    DOWNLOAD_TMP_DIR.mkdir(parents=True, exist_ok=True)
                    pd.read_csv(csv_file).to_parquet(tmp_pq, index=False)
                    if not parquet_file.exists():
                        os.replace(tmp_pq, parquet_file)
                    if tmp_pq.exists():
                        tmp_pq.unlink()
                except Exception:
                    pass
            return "SKIPPED"

        # EXISTING BUT CORRUPT/INVALID RAW FILE -- never delete or overwrite raw.
        if csv_file.exists() or parquet_file.exists():
            logger.warning(
                "Raw file exists but is invalid; leaving untouched (manual quarantine required): %s",
                csv_file.name,
            )
            return "FAILED"

        try:
            df = None
            source = ""
            if force:
                # Refresh mode: archive UDiFF + legacy full CSV merge is fast
                # and guarantees PREV_CLOSE/turnover/trades/delivery/ISIN.
                try:
                    df = await fetch_bhavcopy(session, trade_date)
                    source = "ARCHIVE_FULL"
                except Exception:
                    df = fetch_from_nselib(trade_date)
                    source = "NSELIB"
            else:
                # PRIMARY SOURCE: NSELib (UDiFF + delivery merged)
                df = fetch_from_nselib(trade_date)
                source = "NSELIB"
                # FALLBACK: NSE archive (legacy full CSV + UDiFF zip merged)
                if df is None:
                    df = await fetch_bhavcopy(session, trade_date)
                    source = "ARCHIVE"

            if df is None or len(df) == 0:
                return "FAILED"

            logger.info(f"{trade_date} | {source}")
            # Stage in a cache temp dir, then place only if no raw file appeared.
            DOWNLOAD_TMP_DIR.mkdir(parents=True, exist_ok=True)
            token = uuid.uuid4().hex[:8]
            tmp_csv = DOWNLOAD_TMP_DIR / f"{base_name}.{token}.tmp.csv"
            tmp_pq = DOWNLOAD_TMP_DIR / f"{base_name}.{token}.tmp.parquet"
            try:
                df.to_csv(tmp_csv, index=False)
                try:
                    df.to_parquet(tmp_pq, index=False)
                except Exception:
                    logger.exception("Parquet Write Failed")
                    if tmp_pq.exists():
                        tmp_pq.unlink()
                if csv_file.exists() or parquet_file.exists():
                    logger.warning("Raw target appeared during download; leaving existing raw untouched: %s", csv_file.name)
                    return "FAILED"
                year_dir.mkdir(parents=True, exist_ok=True)
                os.replace(tmp_csv, csv_file)
                if tmp_pq.exists():
                    os.replace(tmp_pq, parquet_file)
            finally:
                for leftover in (tmp_csv, tmp_pq):
                    if leftover.exists():
                        try:
                            leftover.unlink()
                        except OSError:
                            pass
            return "DOWNLOADED"
        except Exception:
            logger.exception("Equity download failed for %s", trade_date)
            return "FAILED"


async def _download_dates(
    trade_dates,
    year: int = 0,
    force: bool = False,
):
    WORKERS = get_optimal_workers()
    semaphore = asyncio.Semaphore(WORKERS)
    total = len(trade_dates)
    downloaded = skipped = failed = 0

    desc = f"  {year}" if year else "  Equity"

    with progress(total=total, desc=desc) as pbar:
        async with aiohttp.ClientSession(headers=HEADERS) as session:
            tasks = [
                process_day(semaphore, session, td, force=force)
                for td in trade_dates
            ]
            for task in asyncio.as_completed(tasks):
                result = await task
                if result == "DOWNLOADED":
                    downloaded += 1
                elif result == "SKIPPED":
                    skipped += 1
                else:
                    failed += 1
                pbar.set_postfix(D=downloaded, S=skipped, F=failed, refresh=False)
                pbar.update(1)

    return {
        "downloaded": downloaded,
        "skipped":    skipped,
        "failed":     failed,
    }


def download_date(
    trade_date,
    force: bool = False,
):
    return asyncio.run(
        _download_dates([trade_date], year=trade_date.year, force=force)
    )


def download_year(year, force: bool = False):
    logger.info(f"Downloading {year}")
    dates = pd.date_range(
        start=f"{year}-01-01",
        end=f"{year}-12-31",
        freq="B",
    )
    year_dir = ensure_year_dir(year)
    cached_skipped = 0
    pending = []
    for value in dates:
        trade_date = value.date()
        base_name = f"bhavcopy_{trade_date.strftime('%Y%m%d')}"
        csv_file = year_dir / f"{base_name}.csv"
        parquet_file = year_dir / f"{base_name}.parquet"
        if (
            not force
            and parquet_file.exists()
            and csv_file.exists()
            and _is_valid_bhavcopy_cached(csv_file)
        ):
            cached_skipped += 1
        else:
            pending.append(trade_date)
    if not pending:
        return {"downloaded": 0, "skipped": cached_skipped, "failed": 0}
    result = asyncio.run(_download_dates(pending, year=year, force=force))
    result["skipped"] = int(result.get("skipped", 0)) + cached_skipped
    return result


def fill_missing_isin_in_year(year: int) -> dict:
    """Build ISIN-filled overlay copies for raw bhavcopy files of ``year``.

    Raw bhavcopy files are immutable: this function never rewrites them. Missing
    ISIN values are filled from sibling raw dates in the same year plus the
    official NSE masters, and the enriched copies are written to
    ``ISIN_OVERLAY_DIR / YYYY`` (cache/derived area). Unchanged overlays are not
    rewritten, so repeated runs are idempotent.
    """
    year_dir = NSE_EQUITY_BHAVCOPY_DIR / str(year)
    if not year_dir.exists():
        return {"files_fixed": 0, "rows_filled": 0}
    csvs = sorted(year_dir.glob("bhavcopy_*.csv"))
    if not csvs:
        return {"files_fixed": 0, "rows_filled": 0}

    mapping: dict = {}
    frames: dict[Path, pd.DataFrame] = {}
    for path in csvs:
        try:
            df = pd.read_csv(path, dtype={"ISIN": str, "SYMBOL": str})
        except Exception:
            continue
        frames[path] = df
        if "ISIN" in df.columns:
            valid = df["ISIN"].notna() & (df["ISIN"].astype(str).str.strip() != "")
            for sym, isin in zip(df.loc[valid, "SYMBOL"], df.loc[valid, "ISIN"]):
                s = str(sym or "").strip().upper()
                i = str(isin or "").strip().upper()
                if s and i and i != "NAN":
                    mapping.setdefault(s, i)
    # Do not let the master override a real UDiFF ISIN; only fill gaps.
    for sym, isin in _isin_lookup().items():
        mapping.setdefault(sym, isin)

    overlay_dir = ISIN_OVERLAY_DIR / str(year)
    files_fixed = 0
    rows_filled = 0
    for path, df in frames.items():
        before_cols = list(df.columns)
        if "ISIN" not in df.columns:
            df["ISIN"] = pd.NA
        syms = df["SYMBOL"].astype(str).str.strip().str.upper()
        current = df["ISIN"]
        blank = current.isna() | (current.astype(str).str.strip() == "")
        if not blank.any():
            continue
        filled = syms.map(mapping)
        fill_mask = blank & filled.notna()
        n = int(fill_mask.sum())
        if n == 0 and "ISIN" in before_cols:
            continue
        df.loc[blank, "ISIN"] = filled.loc[blank]

        overlay_dir.mkdir(parents=True, exist_ok=True)
        overlay_csv = overlay_dir / path.name
        overlay_pq = overlay_dir / path.with_suffix(".parquet").name
        token = uuid.uuid4().hex[:8]
        tmp_csv = overlay_dir / f".{path.name}.{token}.tmp"
        tmp_pq = overlay_dir / f".{path.with_suffix('.parquet').name}.{token}.tmp"
        try:
            df.to_csv(tmp_csv, index=False)
            unchanged = (
                overlay_csv.exists()
                and overlay_pq.exists()
                and overlay_csv.read_bytes() == tmp_csv.read_bytes()
            )
            if unchanged:
                continue
            os.replace(tmp_csv, overlay_csv)
            try:
                df.to_parquet(tmp_pq, index=False)
                os.replace(tmp_pq, overlay_pq)
            except Exception:
                logger.exception("Parquet overlay write failed after ISIN fill: %s", path.name)
            files_fixed += 1
            rows_filled += n
        finally:
            for leftover in (tmp_csv, tmp_pq):
                if leftover.exists():
                    try:
                        leftover.unlink()
                    except OSError:
                        pass
    print(f"ISIN overlay {year}: {files_fixed} files, {rows_filled} rows", flush=True)
    return {"files_fixed": files_fixed, "rows_filled": rows_filled}


def refresh_full_schema(year: int) -> dict:
    """Backfill missing raw bhavcopy dates of ``year`` with the full schema.

    Existing raw files are immutable and are never overwritten or deleted; the
    ISIN fill step writes derived overlay copies into the cache area.
    """
    year_dir = NSE_EQUITY_BHAVCOPY_DIR / str(year)
    dates: list[date] = []
    if year_dir.exists():
        for path in sorted(year_dir.glob("bhavcopy_*.csv")):
            stem = path.stem
            if stem.startswith("bhavcopy_"):
                token = stem[len("bhavcopy_"):]
                if len(token) == 8 and token.isdigit():
                    try:
                        dates.append(datetime.strptime(token, "%Y%m%d").date())
                    except ValueError:
                        continue
    if not dates:
        # No existing files -> treat as regular business-day download for the year.
        all_dates = pd.date_range(start=f"{year}-01-01", end=f"{year}-12-31", freq="B")
        dates = [d.date() for d in all_dates]
    print(f"Refreshing full-schema raw bhavcopy for {len(dates)} dates in {year} ...", flush=True)
    result = asyncio.run(_download_dates(dates, year=year, force=True))
    print(f"Refresh {year}: D={result['downloaded']} S={result['skipped']} F={result['failed']}", flush=True)
    fill = fill_missing_isin_in_year(year)
    result["isin_fill"] = fill
    return result
    
def download_year_range(
    start_year,
    end_year
):

    total_downloaded = 0
    total_skipped = 0
    total_failed = 0
    total_years = end_year - start_year + 1

    for idx, year in enumerate(range(start_year, end_year + 1), start=1):
        print(f"Year {year} ({idx}/{total_years}) ...", flush=True)
        result = download_year(year)

        total_downloaded += result["downloaded"]
        total_skipped    += result["skipped"]
        total_failed     += result["failed"]

        print(
            f"  {year} done: D={result['downloaded']} S={result['skipped']} F={result['failed']}",
            flush=True,
        )
        logger.info(
            f"{year} | "
            f"D:{result['downloaded']} "
            f"S:{result['skipped']} "
            f"F:{result['failed']}"
        )
    _save_equity_validation_cache()

    print()

    print(
        "=" * 70
    )

    print(
        "DOWNLOAD SUMMARY"
    )

    print(
        "=" * 70
    )

    print(
        f"Downloaded : "
        f"{total_downloaded}"
    )

    print(
        f"Skipped    : "
        f"{total_skipped}"
    )

    print(
        f"Failed     : "
        f"{total_failed}"
    )

    print(
        "=" * 70
    )

    return {

        "downloaded":
            total_downloaded,

        "skipped":
            total_skipped,

        "failed":
            total_failed,

    }


def refresh_registry():

    logger.info(
        "Building Registry"
    )

    rows = []

    start_date, end_date = (
        compute_validation_range()
    )

    files = []

    for year in range(
        start_date.year,
        end_date.year + 1
    ):

        year_dir = (
            NSE_EQUITY_BHAVCOPY_DIR /
            str(year)
        )

        if year_dir.exists():

            files.extend(

                year_dir.glob(
                    "bhavcopy_*.csv"
                )

            )

    files = sorted(files)

    for file in progress(
        files,
        desc="Registry"
    ):

        status = (
            "VALID"
            if is_valid_bhavcopy(
                file
            )
            else "CORRUPT"
        )

        rows.append({

            "TRADE_DATE":

                file.stem.replace(
                    "bhavcopy_",
                    ""
                ),

            "YEAR":

                file.parent.name,

            "FILE_NAME":

                file.name,

            "FILE_PATH":

                str(file),

            "FILE_SIZE_KB":

                round(
                    file.stat().st_size
                    / 1024,
                    2
                ),

            "STATUS":

                status,

        })

    registry_df = pd.DataFrame(
        rows
    )

    _atomic_write_csv(registry_df, REGISTRY_FILE)
    return registry_df


def refresh_coverage():

    logger.info(
        "Building Coverage Report"
    )

    rows = []

    available_years = []

    for year_dir in sorted(

        NSE_EQUITY_BHAVCOPY_DIR.glob(
            "*"
        )

    ):

        if not year_dir.is_dir():
            continue

        files = list(

            year_dir.glob(
                "bhavcopy_*.csv"
            )

        )

        total_files = len(
            files
        )

        if total_files == 0:
            continue

        dates = []

        for file in files:

            try:

                trade_date = (
                    file.stem
                    .replace(
                        "bhavcopy_",
                        ""
                    )
                )

                dates.append(
                    trade_date
                )

            except Exception:
                pass

        rows.append({

            "YEAR":

                year_dir.name,

            "TOTAL_FILES":

                total_files,

            "FIRST_DATE":

                min(dates),

            "LAST_DATE":

                max(dates),

            "STATUS":

                "AVAILABLE",

        })

        available_years.append({

            "YEAR":

                year_dir.name,

            "TOTAL_FILES":

                total_files

        })

    coverage_df = pd.DataFrame(
        rows
    )

    available_df = pd.DataFrame(
        available_years
    )

    _atomic_write_csv(coverage_df, COVERAGE_FILE)
    _atomic_write_csv(available_df, AVAILABLE_YEARS_FILE)
    return coverage_df


def build_integrity_report(registry: pd.DataFrame | None = None):

    logger.info(
        "Building Integrity Report"
    )

    if registry is not None and not registry.empty:
        integrity_df = registry[
            ["FILE_NAME", "YEAR", "STATUS"]
        ].copy()
        _atomic_write_csv(integrity_df, INTEGRITY_FILE)
        return integrity_df

    rows = []

    start_date, end_date = (
        compute_validation_range()
    )

    files = []

    for year in range(
        start_date.year,
        end_date.year + 1
    ):

        year_dir = (
            NSE_EQUITY_BHAVCOPY_DIR /
            str(year)
        )

        if year_dir.exists():

            files.extend(

                year_dir.glob(
                    "bhavcopy_*.csv"
                )

            )

    for file in progress(
        files,
        desc="Integrity Scan"
    ):

        rows.append({

            "FILE_NAME":

                file.name,

            "YEAR":

                file.parent.name,

            "STATUS":

                (
                    "VALID"
                    if is_valid_bhavcopy(
                        file
                    )
                    else "CORRUPT"
                )

        })

    integrity_df = pd.DataFrame(
        rows
    )

    _atomic_write_csv(integrity_df, INTEGRITY_FILE)
    return integrity_df
    
    
def refresh_missing_dates(registry: pd.DataFrame | None = None):

    logger.info(
        "Building Missing Dates Report"
    )

    start_date, end_date = (
        compute_validation_range()
    )

    expected_dates = {

        d.strftime("%Y%m%d")

        for d in get_trading_days(
            start_date,
            end_date
        )

    }

    if registry is not None and not registry.empty and "STATUS" in registry.columns:
        available_dates = set(
            registry.loc[registry["STATUS"] == "VALID", "TRADE_DATE"]
            .astype(str)
        )
    else:
        available_dates = {
            file.stem.replace("bhavcopy_", "")
            for file in NSE_EQUITY_BHAVCOPY_DIR.rglob("bhavcopy_*.csv")
            if is_valid_bhavcopy(file)
        }

    missing_dates = sorted(

        expected_dates
        - available_dates

    )

    missing_df = pd.DataFrame({

        "TRADE_DATE":
            missing_dates,

        "STATUS":
            "MISSING"

    })

    _atomic_write_csv(missing_df, MISSING_DATES_FILE)
    return missing_df


def validate_archive():

    logger.info(
        "=" * 70
    )

    logger.info(
        "VALIDATING EQUITY ARCHIVE"
    )

    logger.info(
        "=" * 70
    )

    registry = refresh_registry()

    refresh_coverage()

    build_integrity_report(registry=registry)

    refresh_missing_dates(registry=registry)

    logger.info(
        "ARCHIVE VALIDATION COMPLETE"
    )


def incremental_update():

    logger.info(
        "Running Incremental Update"
    )

    result = download_date(
        date.today()
    )

    validate_archive()

    return result


def backfill_missing_dates():

    missing_file = MISSING_DATES_FILE

    if not missing_file.exists():
        refresh_missing_dates()

    missing_df = pd.read_csv(missing_file)

    if missing_df.empty:
        logger.info("No Missing Dates")
        print("No missing dates to backfill.", flush=True)
        return {"downloaded": 0, "skipped": 0, "failed": 0}

    trade_dates = [
        pd.to_datetime(str(d), format="%Y%m%d").date()
        for d in missing_df["TRADE_DATE"]
    ]

    logger.info(f"Backfilling {len(trade_dates)} dates")
    print(f"Backfilling {len(trade_dates)} missing dates ...", flush=True)

    # Group by year so each year gets its own tqdm bar (matches GUI progress regex)
    from collections import defaultdict
    by_year = defaultdict(list)
    for td in trade_dates:
        by_year[td.year].append(td)

    total_downloaded = total_skipped = total_failed = 0
    for year in sorted(by_year):
        result = asyncio.run(_download_dates(by_year[year], year=year))
        total_downloaded += result["downloaded"]
        total_skipped    += result["skipped"]
        total_failed     += result["failed"]
        print(
            f"  {year} done: D={result['downloaded']} S={result['skipped']} F={result['failed']}",
            flush=True,
        )

    return {
        "downloaded": total_downloaded,
        "skipped":    total_skipped,
        "failed":     total_failed,
    }


def print_summary():

    registry_file = REGISTRY_FILE

    if not registry_file.exists():
        return

    registry = pd.read_csv(
        registry_file
    )

    total_files = len(
        registry
    )

    valid_files = len(

        registry[
            registry["STATUS"]
            == "VALID"
        ]

    )

    corrupt_files = len(

        registry[
            registry["STATUS"]
            == "CORRUPT"
        ]

    )

    print()

    print(
        "=" * 70
    )

    print(
        "NSE EQUITY ACQUISITION SUMMARY"
    )

    print(
        "=" * 70
    )

    print(
        f"Total Files   : "
        f"{total_files}"
    )

    print(
        f"Valid Files   : "
        f"{valid_files}"
    )

    print(
        f"Corrupt Files : "
        f"{corrupt_files}"
    )

    print(
        "=" * 70
    )

    print()


def main():
    parser = argparse.ArgumentParser(description="NSE Equity Bhavcopy Acquisition Engine")
    parser.add_argument(
        "--refresh-full-schema",
        type=int,
        default=None,
        metavar="YEAR",
        help="Download missing raw bhavcopy dates of YEAR with the full schema; existing raw files are never overwritten.",
    )
    parser.add_argument(
        "--fill-isin",
        type=int,
        default=None,
        metavar="YEAR",
        help="Write ISIN-filled overlay copies for YEAR into cache area (raw bhavcopy files untouched).",
    )
    args = parser.parse_args()

    print("=" * 60, flush=True)
    print("NSE EQUITY BHAVCOPY ACQUISITION ENGINE", flush=True)
    print("=" * 60, flush=True)

    # Step 0: keep the holiday calendar and special-session detection
    # (Diwali Muhurat, Budget Day) fresh -- both are cheap/no-op once
    # already current for the year, safe to call every run.
    try:
        update_nse_holidays()
        refresh_special_sessions()
    except Exception:
        logger.exception("Holiday/special-session refresh failed (non-fatal)")

    if args.refresh_full_schema is not None:
        refresh_full_schema(args.refresh_full_schema)
        validate_archive()
        print_summary()
        return

    if args.fill_isin is not None:
        fill_missing_isin_in_year(args.fill_isin)
        validate_archive()
        print_summary()
        return

    # Step 1: validate and find missing dates
    validate_archive()

    # Step 2: download all missing dates (grouped by year for progress bars)
    result = backfill_missing_dates()

    # Step 3: re-validate so reports reflect freshly downloaded files
    if result and result.get("downloaded", 0) > 0:
        validate_archive()

    print_summary()


if __name__ == "__main__":
    main()