"""
NSE Corporate Actions Acquisition Engine
Phase-2 Acquisition Foundation

Source:
    NSELib

Outputs:
    data/NSE/corporate_actions/YYYY.csv
    data/NSE/corporate_actions/YYYY.parquet

Master:
    data/NSE/equity_master/
        nse_corporate_actions_master.csv
        nse_corporate_actions_master.parquet

Derived:
    data/NSE/equity_master/
        nse_corporate_actions_derived.csv
        nse_corporate_actions_derived.parquet
"""

import os
import sys
import time
from datetime import date
from datetime import datetime
from pathlib import Path

import pandas as pd

from nselib import capital_market

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engines.common.config import (
    CORPORATE_ACTION_START_YEAR,
    CORPORATE_ACTIONS_DIR,
    EQUITY_MASTER_DIR,
    REPORTS_DIR,
    WRITE_CSV,
    WRITE_PARQUET,
)

from engines.common.logger import (
    get_logger,
)

from engines.common.nselib_compat import (
    disable_brotli,
)

from engines.common.progress import (
    progress,
)

logger = get_logger(
    "nse_corporate_actions"
)


class CorporateActionsFetchError(
    RuntimeError
):
    """Raised when NSE corporate-actions data cannot be fetched safely."""

# ============================================================
# FILES
# ============================================================

MASTER_CSV = (
    EQUITY_MASTER_DIR /
    "nse_corporate_actions_master.csv"
)

MASTER_PARQUET = (
    EQUITY_MASTER_DIR /
    "nse_corporate_actions_master.parquet"
)

DERIVED_CSV = (
    EQUITY_MASTER_DIR /
    "nse_corporate_actions_derived.csv"
)

DERIVED_PARQUET = (
    EQUITY_MASTER_DIR /
    "nse_corporate_actions_derived.parquet"
)

# ============================================================
# SCHEMA
# ============================================================

EXPECTED_COLUMNS = [

    "symbol",
    "series",
    "ind",
    "faceVal",
    "subject",
    "exDate",
    "recDate",
    "bcStartDate",
    "bcEndDate",
    "ndStartDate",
    "comp",
    "isin",
    "ndEndDate",
    "caBroadcastDate",

]

# ============================================================
# HELPERS
# ============================================================

CORPORATE_ACTION_RATE_LIMIT_S = 1.0


def _atomic_write_csv(df: pd.DataFrame, path: Path) -> None:
    """Write CSV via temp + os.replace; leaves no partial output."""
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


def _atomic_write_parquet(df: pd.DataFrame, path: Path) -> None:
    """Write parquet via temp + os.replace; leaves no partial output."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        df.to_parquet(tmp, index=False)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def ensure_storage():

    CORPORATE_ACTIONS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    EQUITY_MASTER_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    REPORTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )


def year_csv_file(
    year: int
) -> Path:

    return (
        CORPORATE_ACTIONS_DIR /
        f"{year}.csv"
    )


def year_parquet_file(
    year: int
) -> Path:

    return (
        CORPORATE_ACTIONS_DIR /
        f"{year}.parquet"
    )


# ============================================================
# NORMALIZATION
# ============================================================

def normalize_columns(
    df: pd.DataFrame
) -> pd.DataFrame:

    rename_map = {

        "SYMBOL": "symbol",
        "SERIES": "series",
        "IND": "ind",
        "FACEVAL": "faceVal",
        "SUBJECT": "subject",
        "EXDATE": "exDate",
        "RECDATE": "recDate",
        "BCSTARTDATE": "bcStartDate",
        "BCENDDATE": "bcEndDate",
        "NDSTARTDATE": "ndStartDate",
        "COMP": "comp",
        "ISIN": "isin",
        "NDENDDATE": "ndEndDate",
        "CABROADCASTDATE": "caBroadcastDate",

    }

    df.columns = (
        df.columns
        .str.strip()
    )

    df.rename(
        columns=rename_map,
        inplace=True
    )

    return df


def enforce_schema(
    df: pd.DataFrame
) -> pd.DataFrame:

    df = normalize_columns(df)

    missing = (

        set(EXPECTED_COLUMNS)

        -

        set(df.columns)

    )

    if missing:

        raise ValueError(
            f"Missing columns: {missing}"
        )

    df = df[
        EXPECTED_COLUMNS
    ].copy()

    return df


# ============================================================
# VALIDATION
# ============================================================

def is_valid_corporate_action_file(
    file_path: Path
) -> bool:

    try:

        df = pd.read_csv(
            file_path,
            nrows=5
        )

        return all(
            col in df.columns
            for col in [
                "symbol",
                "subject",
                "exDate",
                "isin",
            ]
        )

    except Exception:

        return False


# ============================================================
# DOWNLOAD
# ============================================================

def fetch_year(
    year: int
) -> pd.DataFrame:

    logger.info(
        f"Fetching corporate actions "
        f"for {year}"
    )

    from_date = (
        f"01-01-{year}"
    )

    to_date = (
        f"31-12-{year}"
    )

    disable_brotli()

    try:

        df = (
            capital_market
            .corporate_actions_for_equity(
                from_date=from_date,
                to_date=to_date
            )
        )

    except Exception as e:

        logger.exception(
            f"{year} fetch failed: {e}"
        )

        raise CorporateActionsFetchError(
            f"{year} corporate actions fetch failed: {e}"
        ) from e

    if df is None or len(df) == 0:

        logger.error(
            f"{year}: NSE returned no corporate actions"
        )

        raise CorporateActionsFetchError(
            f"{year} corporate actions fetch returned no records"
        )

    df = normalize_columns(df)

    return df


# ============================================================
# STORAGE
# ============================================================

def save_year(
    year: int,
    df: pd.DataFrame,
    *,
    replace: bool = False
):

    csv_file = (
        year_csv_file(year)
    )

    parquet_file = (
        year_parquet_file(year)
    )

    if csv_file.exists() and not replace:

        existing = pd.read_csv(
            csv_file
        )

        df = pd.concat(
            [
                existing,
                df
            ],
            ignore_index=True
        )

    # fetch_year() always retrieves a full calendar year, so replace=True is
    # authoritative: it also drops rows NSE has revised or removed.
    df = (

        df

        .drop_duplicates(

            subset=[

                "symbol",
                "subject",
                "exDate",
                "isin",

            ]

        )

        .reset_index(
            drop=True
        )

    )

    if WRITE_CSV:

        tmp_csv = csv_file.with_suffix(".csv.tmp")
        df.to_csv(
            tmp_csv,
            index=False
        )
        tmp_csv.replace(csv_file)

    if WRITE_PARQUET:

        # faceVal arrives as mixed int/str after CSV round-trip + concat.
        # PyArrow infers int64 but fails on str values -> coerce to float64.
        df["faceVal"] = pd.to_numeric(df["faceVal"], errors="coerce")

        tmp_parquet = parquet_file.with_suffix(".parquet.tmp")
        df.to_parquet(
            tmp_parquet,
            index=False
        )
        tmp_parquet.replace(parquet_file)

    logger.info(
        f"{year}: stored "
        f"{len(df)} records"
    )
    
# ============================================================
# MASTER BUILDER
# ============================================================

def refresh_master():

    frames = []

    for year in range(
        CORPORATE_ACTION_START_YEAR,
        datetime.now().year + 1
    ):

        csv_file = (
            year_csv_file(year)
        )

        if not csv_file.exists():
            continue

        try:

            df = pd.read_csv(
                csv_file
            )

            if not df.empty:

                frames.append(
                    df
                )

        except Exception as e:

            logger.exception(
                f"{year}: {e}"
            )

    if not frames:

        logger.warning(
            "No corporate action data found"
        )

        return pd.DataFrame()

    master = pd.concat(
        frames,
        ignore_index=True
    )

    master = (

        master

        .drop_duplicates()

        .sort_values(
            by=[
                "exDate",
                "symbol"
            ]
        )

        .reset_index(
            drop=True
        )

    )

    if WRITE_CSV:

        _atomic_write_csv(master, MASTER_CSV)

    if WRITE_PARQUET:

        _atomic_write_parquet(master, MASTER_PARQUET)

    logger.info(
        f"Master refreshed: "
        f"{len(master)} records"
    )

    return master


# ============================================================
# ADJUSTMENT FACTOR     R
# ============================================================

def parse_adjustment_factor(
    subject: str
):

    if pd.isna(subject):

        return (
            None,
            None
        )

    import re

    text = (
        str(subject)
        .upper()
        .strip()
    )
    # Legacy NSE wording uses SPLT / FRM (e.g. "Fv Splt Frm Rs 10 To Re 1").
    # Normalise these before matching so face-value splits are never skipped.
    text = re.sub(r"\bSPLT\b", "SPLIT", text)
    text = re.sub(r"\bFRM\b", "FROM", text)

    # Bonus NCRPS / preference shares / debentures are not equity bonuses and
    # do not change the equity price. Never back-adjust equity/futures prices
    # for them.
    if "BONUS" in text and re.search(
        r"\bNCRPS\b|\bPREFERENCE\b|\bDEBENTURE",
        text,
    ):
        return (
            None,
            None
        )

    bonus_factor = None
    split_factor = None

    # --------------------------------------------------------
    # BONUS
    # --------------------------------------------------------

    if "BONUS" in text:

        match = re.search(
            r"(\d+)\s*:\s*(\d+)",
            text
        )

        if match:

            new_shares = int(
                match.group(1)
            )

            old_shares = int(
                match.group(2)
            )

            bonus_factor = (

                old_shares

                /

                (

                    old_shares +
                    new_shares

                )

            )

    # --------------------------------------------------------
    # SPLIT / FACE VALUE CHANGE
    # --------------------------------------------------------

    if (
        "SPLIT" in text
        or
        "FACE VALUE" in text
        or
        "FV SPLIT" in text
    ):

        try:

            # Handles both the current NSE wording
            #   "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"
            # and legacy pre-2016 wordings such as
            #   "Fv Split Rs.10/- To Rs.2/", "Fv Split Rs.10 To Rs.5",
            #   "Fv Split-Rs10/- To Re.1/-", "Agm/Fv Split Rs10 To Rs2",
            #   "Face Value Split From 10/- To Face Value 2/-",
            #   "Split-Rs.10tors.2/..." (missing space before "to").
            # Only runs when the subject mentions SPLIT/FACE VALUE; the split
            # segment always contains "<old face value> ... to <new face value>".
            split_match = re.search(

                r"(\d+(?:\.\d+)?)\s*(?:/-)?\s*"
                r"(?:(?:PER(?:\s+SHARE)?|EACH)\s*)?TO\s*"
                r"(?:FACE\s+VALUE\s*)?(?:RS\.?|RE\.?|R\.?)?\s*"
                r"(\d+(?:\.\d+)?)",

                text,

                re.IGNORECASE

            )

            if split_match:

                old_face = float(
                    split_match.group(1)
                )

                new_face = float(
                    split_match.group(2)
                )

                if old_face > 0:

                    split_factor = (
                        new_face /
                        old_face
                    )

        except Exception:

            pass

    # --------------------------------------------------------
    # BONUS + SPLIT
    # --------------------------------------------------------

    if (
        bonus_factor is not None
        and
        split_factor is not None
    ):

        return (

            "BONUS_SPLIT",

            (
                bonus_factor *
                split_factor
            )

        )

    # --------------------------------------------------------
    # BONUS ONLY
    # --------------------------------------------------------

    if bonus_factor is not None:

        return (
            "BONUS",
            bonus_factor
        )

    # --------------------------------------------------------
    # SPLIT ONLY
    # --------------------------------------------------------

    if split_factor is not None:

        return (
            "SPLIT",
            split_factor
        )

    # --------------------------------------------------------
    # RIGHTS ISSUE
    # --------------------------------------------------------

    if "RIGHTS" in text:

        return (
            "RIGHTS",
            None
        )

    # --------------------------------------------------------
    # BUYBACK
    # --------------------------------------------------------

    if "BUY BACK" in text or "BUYBACK" in text:

        return (
            "BUYBACK",
            None
        )

    # --------------------------------------------------------
    # DIVIDEND
    # --------------------------------------------------------

    if "DIVIDEND" in text:

        return (
            "DIVIDEND",
            None
        )

    # --------------------------------------------------------
    # INTEREST PAYMENT
    # --------------------------------------------------------

    if "INTEREST" in text:

        return (
            "INTEREST",
            None
        )

    return (
        None,
        None
    )

# ============================================================
# DERIVED BUILDER
# ============================================================

def refresh_derived():

    if not MASTER_CSV.exists():

        logger.warning(
            "Master file missing"
        )

        return pd.DataFrame()

    master = pd.read_csv(
        MASTER_CSV
    )

    if master.empty:

        return pd.DataFrame()

    derived = master.copy()

    derived[
        "adjustment_type"
    ] = None

    derived[
        "adjustment_factor"
    ] = None

    derived[
        "price_impact"
    ] = False

    derived[
        "volume_adjustment"
    ] = False

    total = len(
        derived
    )

    for idx in progress(
        range(total),
        desc="Corporate Actions"
    ):

        subject = (
            derived.at[
                idx,
                "subject"
            ]
        )

        adj_type, factor = (
            parse_adjustment_factor(
                subject
            )
        )

        derived.at[
            idx,
            "adjustment_type"
        ] = adj_type

        derived.at[
            idx,
            "adjustment_factor"
        ] = factor

        if adj_type in {

            "BONUS",
            "SPLIT",
            "BONUS_SPLIT"

        }:

            derived.at[
                idx,
                "price_impact"
            ] = True

            derived.at[
                idx,
                "volume_adjustment"
            ] = True

    if WRITE_CSV:

        _atomic_write_csv(derived, DERIVED_CSV)

    if WRITE_PARQUET:

        _atomic_write_parquet(derived, DERIVED_PARQUET)

    logger.info(
        f"Derived refreshed: "
        f"{len(derived)} records"
    )

    return derived


# ============================================================
# ACQUISITION LOG
# ============================================================

ACQUISITION_LOG = (
    REPORTS_DIR /
    "corporate_actions" /
    "corporate_actions_acquisition_log.csv"
)


def log_acquisition_run(
    fetched,
    new_records,
    total_master
):

    row = pd.DataFrame([{

        "RUN_DATE":
            datetime.now(),

        "RECORDS_FETCHED":
            fetched,

        "NEW_RECORDS":
            new_records,

        "TOTAL_MASTER":
            total_master,

    }])

    if ACQUISITION_LOG.exists():

        existing = pd.read_csv(
            ACQUISITION_LOG
        )

        row = pd.concat(
            [
                existing,
                row
            ],
            ignore_index=True
        )

    _atomic_write_csv(row, ACQUISITION_LOG)
    
# ============================================================
# DOWNLOAD YEAR
# ============================================================

def _record_keys(df: pd.DataFrame) -> set:
    cols = [c for c in ("symbol", "subject", "exDate", "isin") if c in df.columns]
    if not cols or df.empty:
        return set()
    normalized = df[cols].fillna("").astype(str).apply(lambda col: col.str.strip())
    return set(normalized.itertuples(index=False, name=None))


def download_year(
    year: int
):

    ensure_storage()

    logger.info(
        f"Corporate Actions "
        f"Download: {year}"
    )

    csv_file = year_csv_file(year)
    existing_keys: set = set()
    if csv_file.exists():
        try:
            existing_keys = _record_keys(pd.read_csv(csv_file))
        except Exception as exc:
            logger.warning(f"Could not read existing {year} corporate actions: {exc}")

    df = fetch_year(
        year
    )

    fetched = len(df)
    new_records = len(_record_keys(df) - existing_keys) if fetched else 0

    save_year(
        year,
        df,
        replace=True
    )

    master = (
        refresh_master()
    )

    derived = (
        refresh_derived()
    )

    log_acquisition_run(

        fetched=fetched,

        new_records=new_records,

        total_master=(
            len(master)
            if isinstance(
                master,
                pd.DataFrame
            )
            else 0
        )

    )

    return {

        "year": year,
        "fetched": fetched,
        "new_records": new_records,
        "master": (
            len(master)
            if isinstance(
                master,
                pd.DataFrame
            )
            else 0
        ),
        "derived": (
            len(derived)
            if isinstance(
                derived,
                pd.DataFrame
            )
            else 0
        )

    }


# ============================================================
# DOWNLOAD RANGE
# ============================================================

def download_range(
    start_year: int,
    end_year: int
):

    results = []

    years = list(

        range(
            start_year,
            end_year + 1
        )

    )

    for idx, year in enumerate(progress(
        years,
        desc="Corporate Actions"
    )):

        result = (
            download_year(
                year
            )
        )

        results.append(
            result
        )

        # Gentle rate limit between yearly NSE requests.
        if idx < len(years) - 1 and CORPORATE_ACTION_RATE_LIMIT_S > 0:
            time.sleep(CORPORATE_ACTION_RATE_LIMIT_S)

    return results


# ============================================================
# FULL BACKFILL
# ============================================================

def download_all():

    current_year = (
        datetime.now().year
    )

    return download_range(

        CORPORATE_ACTION_START_YEAR,

        current_year

    )


# ============================================================
# INCREMENTAL UPDATE
# ============================================================

def incremental_update():

    current_year = (
        datetime.now().year
    )

    logger.info(
        f"Incremental update "
        f"for {current_year}"
    )

    return download_year(
        current_year
    )


# ============================================================
# VALIDATION
# ============================================================

def validate_storage():

    results = []

    for year in range(

        CORPORATE_ACTION_START_YEAR,

        datetime.now().year + 1

    ):

        csv_file = (
            year_csv_file(
                year
            )
        )

        if not csv_file.exists():

            continue

        valid = (
            is_valid_corporate_action_file(
                csv_file
            )
        )

        results.append({

            "YEAR": year,
            "VALID": valid

        })

    return pd.DataFrame(
        results
    )


# ============================================================
# REFRESH EVERYTHING
# ============================================================

def refresh_all():

    logger.info(
        "Refreshing Corporate "
        "Actions Assets"
    )

    master = (
        refresh_master()
    )

    derived = (
        refresh_derived()
    )

    validation = (
        validate_storage()
    )

    return {

        "master_records":

            (
                len(master)

                if isinstance(
                    master,
                    pd.DataFrame
                )

                else 0
            ),

        "derived_records":

            (
                len(derived)

                if isinstance(
                    derived,
                    pd.DataFrame
                )

                else 0
            ),

        "validated_files":

            (
                len(validation)

                if isinstance(
                    validation,
                    pd.DataFrame
                )

                else 0
            )

    }


# ============================================================
# STATUS
# ============================================================

def get_status():

    years = []

    for year in range(

        CORPORATE_ACTION_START_YEAR,

        datetime.now().year + 1

    ):

        csv_file = (
            year_csv_file(
                year
            )
        )

        if csv_file.exists():

            years.append(
                year
            )

    return {

        "years": len(years),

        "first_year":

            min(years)
            if years
            else None,

        "last_year":

            max(years)
            if years
            else None,

        "master_exists":
            MASTER_CSV.exists(),

        "derived_exists":
            DERIVED_CSV.exists(),

    }


# ============================================================
# CLI
# ============================================================

def main():

    print()

    print(
        "=" * 70
    )

    print(
        "NSE CORPORATE ACTIONS "
        "ACQUISITION ENGINE"
    )

    print(
        "=" * 70
    )

    try:

        result = (
            incremental_update()
        )

    except CorporateActionsFetchError as exc:

        logger.error(
            "Corporate actions acquisition failed: %s",
            exc
        )

        print(
            f"ACQUISITION FAILED: {exc}"
        )

        raise SystemExit(1) from exc

    print()

    print(
        "=" * 70
    )

    print(
        "ACQUISITION COMPLETE"
    )

    print(
        "=" * 70
    )

    print(
        f"Year      : "
        f"{result['year']}"
    )

    print(
        f"Fetched   : "
        f"{result['fetched']}"
    )

    status = (
        get_status()
    )

    print(
        f"Master    : "
        f"{status['master_exists']}"
    )

    print(
        f"Derived   : "
        f"{status['derived_exists']}"
    )

    print(
        "=" * 70
    )


if __name__ == "__main__":

    main()