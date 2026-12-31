"""
NSE F&O Bhavcopy Acquisition Engine
Phase 1 -- Download daily F&O bhavcopy from 2000 to today.

Data sources (nselib first, archive fallback -- same policy as equity engine):
  1. nselib.derivatives.fno_bhav_copy()   <- primary (recent ~2 years)
  2. NSE archive URL                      <- fallback (all years, rolling 2-yr window)

Output: data/NSE/bhavcopy/fno/YYYY/fo_YYYYMMDD.csv

Modes:
  py -3.11 engines/acquisition/nse_fno_acquisition_engine.py
  py -3.11 engines/acquisition/nse_fno_acquisition_engine.py --full
  py -3.11 engines/acquisition/nse_fno_acquisition_engine.py --start-year 2010

Guardrails: G-D-02 (atomic write), G-D-03 (no empty write),
            G-A-01 (rate limit), G-A-02 (retry+backoff), G-A-03 (recovery queue)
"""

import argparse
import asyncio
import io
import json
import os
import sys
import zipfile
from datetime import date, datetime
from pathlib import Path

import aiohttp
import pandas as pd
from nselib.derivatives import fno_bhav_copy

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engines.common import config as cfg
from engines.common.holiday_engine import (
    get_trading_days,
    refresh_special_sessions,
    update_nse_holidays,
)
from engines.common.logger import get_logger

logger = get_logger("nse_fno_acquisition")

# ── Paths ─────────────────────────────────────────────────────────────────────
FNO_ROOT      = cfg.NSE_FNO_BHAVCOPY_DIR
FNO_REPORTS_DIR = cfg.REPORTS_DIR / "fno_acquisition"
REGISTRY_FILE = FNO_REPORTS_DIR / "fno_registry.csv"
COVERAGE_FILE = FNO_REPORTS_DIR / "fno_coverage_report.csv"
RECOVERY_FILE = FNO_REPORTS_DIR / "fno_recovery_queue.csv"
UNAVAILABLE_FILE = FNO_REPORTS_DIR / "fno_unavailable_dates.csv"
VALIDATION_CACHE_FILE = cfg.CACHE_DIR / "fno_validation_cache.json"
_VALIDATION_CACHE: dict[str, list[int]] | None = None

FNO_ROOT.mkdir(parents=True, exist_ok=True)


def _atomic_write_csv(df: pd.DataFrame, path: Path) -> None:
    """Write CSV via temp file + atomic replace; never leaves partial output."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        with open(tmp, "w", newline="", encoding="utf-8") as fh:
            df.to_csv(fh, index=False)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass

# NSE derivative bhavcopy archive starts on 2000-06-12; dates before this are
# not missing data and must not be probed on every run.
FNO_FIRST_TRADING_DATE = date(2000, 6, 12)
# Historical dates confirmed unavailable after a real attempt are retried only
# after this TTL (recent dates are always retried so today's file can land).
UNAVAILABLE_RETRY_TTL_DAYS = 7
RECENT_RETRY_DAYS = 2

MONTHS = {
    1: "JAN",  2: "FEB",  3: "MAR",  4: "APR",
    5: "MAY",  6: "JUN",  7: "JUL",  8: "AUG",
    9: "SEP", 10: "OCT", 11: "NOV", 12: "DEC",
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer":         "https://www.nseindia.com/",
    "Accept":          "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def get_optimal_workers() -> int:
    cpu_count = os.cpu_count() or 4
    workers = min(cfg.MAX_CONCURRENCY, cpu_count)
    workers = max(cfg.MIN_CONCURRENCY, workers)
    return workers


def ensure_year_dir(year: int) -> Path:
    year_dir = FNO_ROOT / str(year)
    year_dir.mkdir(parents=True, exist_ok=True)
    return year_dir


def output_path(trade_date: date) -> Path:
    year_dir = ensure_year_dir(trade_date.year)
    return year_dir / f"fo_{trade_date.strftime('%Y%m%d')}.csv"


def is_valid_fno_bhavcopy(path: Path) -> bool:
    """Fast validity check for cached F&O bhavcopy files.

    Accepts both legacy (INSTRUMENT,SYMBOL,...,CLOSE,...) and UDiFF
    (TradDt,...,TckrSymb,...,ClsPric,...) headers.
    """
    try:
        if not path.exists() or path.stat().st_size < 50:
            return False
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            header = fh.readline().strip().lstrip("\ufeff").lower()
        if not header:
            return False
        return ("symbol" in header or "tckrsymb" in header) and (
            "close" in header or "clspric" in header
        )
    except OSError:
        return False


def _load_validation_cache() -> dict[str, list[int]]:
    global _VALIDATION_CACHE
    if _VALIDATION_CACHE is None:
        try:
            if VALIDATION_CACHE_FILE.exists():
                raw = json.loads(VALIDATION_CACHE_FILE.read_text(encoding="utf-8"))
                _VALIDATION_CACHE = {str(k): list(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
            else:
                _VALIDATION_CACHE = {}
        except Exception:
            _VALIDATION_CACHE = {}
    return _VALIDATION_CACHE


def _save_validation_cache() -> None:
    if _VALIDATION_CACHE is None:
        return
    try:
        VALIDATION_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = VALIDATION_CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_VALIDATION_CACHE, separators=(",", ":")), encoding="utf-8")
        tmp.replace(VALIDATION_CACHE_FILE)
    except OSError:
        pass


def _is_valid_cached(path: Path) -> bool:
    try:
        stat = path.stat()
    except OSError:
        return False
    cache = _load_validation_cache()
    key = path.relative_to(FNO_ROOT).as_posix()
    signature = [stat.st_mtime_ns, stat.st_size]
    if cache.get(key) == signature:
        return True
    ok = is_valid_fno_bhavcopy(path)
    if ok:
        cache[key] = signature
    else:
        cache.pop(key, None)
    return ok


def _load_unavailable_dates() -> dict[date, date]:
    """Load dates previously confirmed unavailable -> last attempt date."""
    if not UNAVAILABLE_FILE.exists():
        return {}
    try:
        df = pd.read_csv(UNAVAILABLE_FILE, dtype=str)
        out: dict[date, date] = {}
        for _, r in df.iterrows():
            try:
                d = datetime.strptime(str(r.get("DATE", ""))[:10], "%Y-%m-%d").date()
                last = datetime.strptime(str(r.get("LAST_ATTEMPT", ""))[:10], "%Y-%m-%d").date()
                out[d] = last
            except (TypeError, ValueError):
                continue
        return out
    except Exception as exc:
        logger.warning("[FNO] Could not read unavailable-date cache: %s", exc)
        return {}


def _save_unavailable_dates(mapping: dict[date, date]) -> None:
    rows = [
        {"DATE": d.isoformat(), "LAST_ATTEMPT": last.isoformat()}
        for d, last in sorted(mapping.items())
    ]
    UNAVAILABLE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = UNAVAILABLE_FILE.with_suffix(".tmp.csv")
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        pd.DataFrame(rows, columns=["DATE", "LAST_ATTEMPT"]).to_csv(fh, index=False)
    os.replace(tmp, UNAVAILABLE_FILE)


def _write_recovery_queue(failed_dates: list[date]) -> None:
    """Persist failed download dates to the derived recovery queue (G-A-03)."""
    rows = [
        {"TRADE_DATE": d.isoformat(), "YEAR": d.year, "STATUS": "FAILED"}
        for d in sorted(set(failed_dates))
    ]
    _atomic_write_csv(
        pd.DataFrame(rows, columns=["TRADE_DATE", "YEAR", "STATUS"]),
        RECOVERY_FILE,
    )


def fetch_from_nselib(trade_date: date) -> pd.DataFrame:
    """Primary source: nselib (works for recent ~2 years)."""
    try:
        date_str = trade_date.strftime("%d-%m-%Y")
        df = fno_bhav_copy(date_str)
        if df is None or df.empty:
            return pd.DataFrame()
        return df
    except Exception:
        return pd.DataFrame()


async def fetch_from_archive(
    session: aiohttp.ClientSession,
    trade_date: date,
) -> pd.DataFrame:
    """Fallback: NSE archive URL (rolling ~2-year window of static ZIPs)."""
    mon  = MONTHS[trade_date.month]
    dd   = trade_date.strftime("%d")
    year = trade_date.year
    url  = (
        f"https://archives.nseindia.com/content/historical/DERIVATIVES"
        f"/{year}/{mon}/fo{dd}{mon}{year}bhav.csv.zip"
    )
    try:
        timeout = aiohttp.ClientTimeout(total=30)
        async with session.get(url, headers=HEADERS, timeout=timeout) as r:
            if r.status != 200:
                return pd.DataFrame()
            content = await r.read()
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            with z.open(z.namelist()[0]) as f:
                return pd.read_csv(f)
    except Exception:
        return pd.DataFrame()


def _write_csv(df: pd.DataFrame, path: Path) -> None:
    """Write DataFrame to CSV with an explicit context manager.

    Using `with open(...)` guarantees the OS file handle is released before
    this function returns, which prevents WinError 32 on the subsequent rename.
    """
    with open(path, "w", newline="", encoding="utf-8") as fh:
        df.to_csv(fh, index=False)


async def process_day(
    semaphore: asyncio.Semaphore,
    session: aiohttp.ClientSession,
    trade_date: date,
    *,
    force: bool = False,
    unavailable: dict[date, date] | None = None,
) -> str:
    """Download one date. Returns DOWNLOADED / SKIPPED / SKIPPED_UNAVAILABLE / FAILED."""
    async with semaphore:
        out = output_path(trade_date)
        if out.exists():
            if _is_valid_cached(out):
                return "SKIPPED"
            logger.warning(
                "[FNO] Corrupt existing raw file %s -- leaving untouched (manual quarantine required)",
                out.name,
            )
            return "FAILED"

        if not force and unavailable:
            last_attempt = unavailable.get(trade_date)
            today = date.today()
            if (
                last_attempt is not None
                and (today - trade_date).days > RECENT_RETRY_DAYS
                and (today - last_attempt).days < UNAVAILABLE_RETRY_TTL_DAYS
            ):
                return "SKIPPED_UNAVAILABLE"

        # Primary: nselib — run in thread so it doesn't block the event loop
        df = await asyncio.to_thread(fetch_from_nselib, trade_date)
        source = "NSELIB"

        # Fallback: NSE archive (truly async via aiohttp)
        if df.empty:
            df = await fetch_from_archive(session, trade_date)
            source = "ARCHIVE"

        if df.empty:
            return "FAILED"

        tmp = out.with_suffix(".tmp")
        try:
            # Explicit with-open ensures the file handle is closed before rename.
            # asyncio.to_thread keeps the CSV write off the event loop.
            await asyncio.to_thread(_write_csv, df, tmp)
            if out.exists():
                # Raw file appeared during download: never overwrite it.
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                return "SKIPPED" if _is_valid_cached(out) else "FAILED"

            # Path.replace() is atomic on Windows; retry for antivirus lock window.
            for attempt in range(3):
                try:
                    tmp.replace(out)
                    break
                except PermissionError:
                    if attempt == 2:
                        raise
                    await asyncio.sleep(0.5)

        except Exception as e:
            logger.warning(f"Write failed {trade_date}: {e}")
            try:
                tmp.unlink(missing_ok=True)
            except Exception:
                pass
            return "FAILED"

        logger.info(f"{trade_date} | {source}")
        return "DOWNLOADED"


async def _download_dates(
    trade_dates: list,
    year: int,
    *,
    force: bool = False,
    unavailable: dict[date, date] | None = None,
) -> dict:
    from engines.common.progress import progress

    WORKERS = get_optimal_workers()
    total = len(trade_dates)
    semaphore = asyncio.Semaphore(WORKERS)
    downloaded = skipped = failed = 0
    downloaded_dates: list[date] = []
    failed_dates: list[date] = []

    with progress(total=total, desc=f"  {year}") as pbar:
        async with aiohttp.ClientSession(headers=HEADERS) as session:
            async def _run_one(td):
                status = await process_day(
                    semaphore, session, td, force=force, unavailable=unavailable
                )
                return td, status

            tasks = [_run_one(td) for td in trade_dates]
            for task in asyncio.as_completed(tasks):
                td, result = await task
                if result == "DOWNLOADED":
                    downloaded += 1
                    downloaded_dates.append(td)
                elif result in ("SKIPPED", "SKIPPED_UNAVAILABLE"):
                    skipped += 1
                else:
                    failed += 1
                    failed_dates.append(td)
                pbar.set_postfix(D=downloaded, S=skipped, F=failed, refresh=False)
                pbar.update(1)

    return {
        "downloaded": downloaded,
        "skipped": skipped,
        "failed": failed,
        "downloaded_dates": downloaded_dates,
        "failed_dates": failed_dates,
    }


def download_year(
    year: int,
    *,
    force: bool = False,
    unavailable: dict[date, date] | None = None,
) -> dict:
    # Only actual NSE trading sessions (weekdays minus holidays plus special
    # sessions) from the first available F&O archive date onward.
    start_date = max(date(year, 1, 1), FNO_FIRST_TRADING_DATE)
    end_date = min(date(year, 12, 31), datetime.today().date())
    if end_date < start_date:
        return {
            "downloaded": 0, "skipped": 0, "failed": 0,
            "downloaded_dates": [], "failed_dates": [],
        }

    dates = [
        d.date()
        for d in get_trading_days(start_date, end_date)
        if d.date() >= FNO_FIRST_TRADING_DATE
    ]
    cached_skipped = 0
    pending: list[date] = []
    if force:
        pending = dates
    else:
        for trade_date in dates:
            out = output_path(trade_date)
            if out.exists() and _is_valid_cached(out):
                cached_skipped += 1
            else:
                pending.append(trade_date)
    if not pending:
        return {
            "downloaded": 0,
            "skipped": cached_skipped,
            "failed": 0,
            "downloaded_dates": [],
            "failed_dates": [],
        }
    result = asyncio.run(
        _download_dates(pending, year, force=force, unavailable=unavailable)
    )
    result["skipped"] = int(result.get("skipped", 0)) + cached_skipped
    return result


def download_year_range(start_year: int, end_year: int, force: bool = False) -> dict:
    total_downloaded = total_skipped = total_failed = 0
    total_years = end_year - start_year + 1
    unavailable = {} if force else _load_unavailable_dates()
    today = date.today()

    all_failed_dates: list[date] = []
    for idx, year in enumerate(range(start_year, end_year + 1), start=1):
        print(f"Year {year} ({idx}/{total_years}) ...", flush=True)
        result = download_year(year, force=force, unavailable=unavailable)
        for d in result.pop("downloaded_dates", []) or []:
            unavailable.pop(d, None)
        failed_dates = result.pop("failed_dates", []) or []
        all_failed_dates.extend(failed_dates)
        if not force:
            for d in failed_dates:
                unavailable[d] = today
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
    _save_validation_cache()
    _write_recovery_queue(all_failed_dates)

    if not force:
        _save_unavailable_dates(unavailable)

    print()
    print("=" * 60)
    print("F&O DOWNLOAD SUMMARY")
    print("=" * 60)
    print(f"Downloaded : {total_downloaded:,}")
    print(f"Skipped    : {total_skipped:,}")
    print(f"Failed     : {total_failed:,}")
    print("=" * 60)

    return {
        "downloaded": total_downloaded,
        "skipped":    total_skipped,
        "failed":     total_failed,
    }


# ── Reports ───────────────────────────────────────────────────────────────────

def _build_registry() -> pd.DataFrame:
    rows = []
    for f in sorted(FNO_ROOT.rglob("fo_*.csv")):
        try:
            d = datetime.strptime(f.stem.replace("fo_", ""), "%Y%m%d").date()
            rows.append({
                "TRADE_DATE":   d,
                "YEAR":         d.year,
                "FILE_NAME":    f.name,
                "FILE_SIZE_KB": round(f.stat().st_size / 1024, 2),
                "STATUS":       "AVAILABLE",
            })
        except Exception:
            pass
    registry = pd.DataFrame(rows)
    _atomic_write_csv(registry, REGISTRY_FILE)
    return registry


def _build_coverage(registry: pd.DataFrame):
    if registry.empty:
        return
    rows = []
    for year in sorted(registry["YEAR"].unique()):
        grp = registry[registry["YEAR"] == year]
        rows.append({
            "YEAR":        year,
            "TOTAL_FILES": len(grp),
            "FIRST_DATE":  grp["TRADE_DATE"].min(),
            "LAST_DATE":   grp["TRADE_DATE"].max(),
        })
    _atomic_write_csv(pd.DataFrame(rows), COVERAGE_FILE)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="NSE F&O Bhavcopy Acquisition Engine"
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Ignore existing files and re-check all dates (does not delete)",
    )
    parser.add_argument(
        "--start-year",
        type=int,
        default=cfg.NSE_FNO_START_YEAR,
        help=f"Backfill from this year (default: {cfg.NSE_FNO_START_YEAR})",
    )
    args = parser.parse_args()

    end_year = datetime.today().year

    print("=" * 60)
    print("NSE F&O BHAVCOPY ACQUISITION ENGINE")
    print("=" * 60)
    print(f"Start year : {args.start_year}")
    print(f"End year   : {end_year}")
    print(f"Workers    : {get_optimal_workers()}")
    print(f"Mode       : {'FULL CHECK' if args.full else 'INCREMENTAL'}")
    print("=" * 60)

    # Keep holiday/special-session calendars current (cheap no-op once current).
    try:
        update_nse_holidays()
        refresh_special_sessions()
    except Exception:
        logger.exception("Holiday refresh failed (non-fatal)")

    download_year_range(args.start_year, end_year, force=args.full)
    registry = _build_registry()
    _build_coverage(registry)

    print(f"Total files: {len(registry):,}")
    if not registry.empty:
        print(
            f"Coverage   : "
            f"{registry['TRADE_DATE'].min()} to "
            f"{registry['TRADE_DATE'].max()}"
        )


if __name__ == "__main__":
    main()
