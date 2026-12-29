"""
Extended Financials Engine -- Phase 15B
Fetches additional P&L + Balance Sheet data from NSE XBRL filings.

Computes (one row per symbol, aggregated from available quarters):
  OPM%              Operating Profit Margin (EBITDA / Revenue)
  ROCE%             Return on Capital Employed (EBIT / Capital Employed)
  Book Value/share  Shareholders Equity per share (Total Equity / Shares)
  Sales Growth      Best-available revenue CAGR over available history

Strategy:
  Re-uses nselib.capital_market.get_func.get_financial_results_master() to get XBRL
  URLs for the same filing windows as Phase 15A, then extracts additional tags from
  each XML (PBT, FinanceCosts, Depreciation, TotalAssets, CurrentLiabilities, TotalEquity).

  Joins with existing quarterly_results.csv for revenue/eps data to avoid refetching P&L.

  Default: fetches balance sheet for 6 current windows (Q2FY24-Q3FY25).
  --backfill: adds 5 historical windows (Q4FY21-Q4FY22) for 3Y revenue CAGR.

Output: data/NSE/results/extended_financials.csv
  One row per symbol with: opm_pct, roce_pct, book_value_per_share, total_equity_cr,
  capital_employed_cr, sales_growth_cagr_pct, sales_growth_years, as_of_date

Guardrails:
  G-D-02: Atomic writes (tmp then rename)
  G-D-03: No empty DataFrame writes
  G-A-01: Rate limiting (cfg.API_DELAY between calls)
  G-A-02: Retry with exponential backoff
  G-A-03: Failed items -> recovery_queue.csv
"""

import sys
import time
import shutil
import math
import requests
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from typing import Optional
import pandas as pd

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger
from engines.common.progress import progress
from engines.common.run_progress import emit_progress
from engines.fundamentals import integrated_filings as integrated
from engines.fundamentals.integrated_filings import parse_date as _parse_iso
from engines.fundamentals.ca_adjust import cumulative_factor

logger = get_logger(__name__)

RESULTS_DIR     = cfg.NSE_DIR / "results"
OUTPUT_PATH     = RESULTS_DIR / "extended_financials.csv"
RAW_CACHE_PATH  = RESULTS_DIR / "extended_quarterly_raw.csv"
INTEGRATED_RAW_PATH = RESULTS_DIR / "integrated_quarterly_raw.csv"
QR_PATH         = RESULTS_DIR / "quarterly_results.csv"
RECOVERY_QUEUE  = cfg.NSE_DIR / "recovery_queue.csv"

# XBRL namespace (same as Phase 15A)
_NS = {
    "xbrli":      "http://www.xbrl.org/2003/instance",
    "in-bse-fin": "http://www.bseindia.com/xbrl/fin/2020-03-31/in-bse-fin",
}

_DEFAULT_SCALE = 1 / 1e7   # rupees -> crores

# Current filing windows (same set as Phase 15A, balance sheet focus)
FILING_WINDOWS_BS = [
    ("01-01-2025", "31-03-2025", "Q3FY25"),
    ("01-10-2024", "31-12-2024", "Q2FY25"),
    ("01-07-2024", "30-09-2024", "Q1FY25"),
    ("01-04-2024", "31-07-2024", "Q4FY24"),
    ("01-01-2024", "31-03-2024", "Q3FY24"),
    ("01-10-2023", "31-12-2023", "Q2FY24"),
]

# Historical windows added in --backfill mode (extended to 10Y: FY17-FY25)
FILING_WINDOWS_HIST = [
    # FY22 (already fetched in 3Y backfill — engine skips via done_labels cache)
    ("01-01-2022", "31-03-2022", "Q3FY22"),
    ("01-10-2021", "31-12-2021", "Q2FY22"),
    ("01-07-2021", "30-09-2021", "Q1FY22"),
    ("01-04-2021", "31-07-2021", "Q4FY21"),
    ("01-01-2021", "31-03-2021", "Q3FY21"),
    # FY21 early quarters (bridge gap)
    ("01-10-2020", "31-12-2020", "Q2FY21"),
    ("01-07-2020", "30-09-2020", "Q1FY21"),
    # FY22-FY23 gap (between HIST top and FILING_WINDOWS_BS bottom)
    ("01-04-2022", "30-06-2022", "Q4FY22"),
    ("01-07-2022", "30-09-2022", "Q1FY23"),
    ("01-10-2022", "31-12-2022", "Q2FY23"),
    ("01-01-2023", "31-03-2023", "Q3FY23"),
    ("01-04-2023", "30-06-2023", "Q4FY23"),
    ("01-07-2023", "30-09-2023", "Q1FY24"),
    # FY20
    ("01-04-2020", "30-06-2020", "Q4FY20"),
    ("01-01-2020", "31-03-2020", "Q3FY20"),
    ("01-10-2019", "31-12-2019", "Q2FY20"),
    ("01-07-2019", "30-09-2019", "Q1FY20"),
    # FY19
    ("01-04-2019", "30-06-2019", "Q4FY19"),
    ("01-01-2019", "31-03-2019", "Q3FY19"),
    ("01-10-2018", "31-12-2018", "Q2FY19"),
    ("01-07-2018", "30-09-2018", "Q1FY19"),
    # FY18
    ("01-04-2018", "30-06-2018", "Q4FY18"),
    ("01-01-2018", "31-03-2018", "Q3FY18"),
    ("01-10-2017", "31-12-2017", "Q2FY18"),
    ("01-07-2017", "30-09-2017", "Q1FY18"),
    # FY17 (XBRL mandated for top-500 from Apr 2016; coverage thins for smaller caps)
    ("01-04-2017", "30-06-2017", "Q4FY17"),
    ("01-01-2017", "31-03-2017", "Q3FY17"),
    ("01-10-2016", "31-12-2016", "Q2FY17"),
    ("01-07-2016", "30-09-2016", "Q1FY17"),
]

# Extended XBRL fields beyond Phase 15A.
# Each entry maps our column name to a list of tag candidates (first match wins).
_XBRL_BALANCE_SHEET = {
    # Additional P&L fields
    "pbt_raw":          ["ProfitBeforeTax",
                         "ProfitBeforeExceptionalExtraordinaryItemsAndTax"],
    "finance_costs_raw": ["FinanceCosts",
                          "FinanceCharges",
                          "InterestAndFinanceCharges"],
    "depreciation_raw": ["DepreciationDepletionAndAmortisationExpense",
                         "DepreciationAndAmortisation",
                         "Depreciation"],
    # Balance sheet
    "total_assets_raw":   ["TotalAssets"],
    "current_liab_raw":   ["TotalCurrentLiabilities",
                           "CurrentLiabilities"],
    "equity_capital_raw": ["EquityShareCapital",
                           "ShareCapital",
                           "PaidUpShareCapital"],
    "other_equity_raw":   ["OtherEquity",
                           "ReservesAndSurplus",
                           "Reserves"],
}

# Also fetch core P&L tags from same XML (to avoid relying on outer join for symbol lookup)
_XBRL_CORE = {
    "symbol":       "Symbol",
    "date_end":     "DateOfEndOfReportingPeriod",
    "date_start":   "DateOfStartOfReportingPeriod",
    "revenue_raw":  "RevenueFromOperations",
    "profit_raw":   "ProfitLossForPeriod",
    "eps":          "BasicEarningsLossPerShareFromContinuingOperations",
}


def _find_tag(root, candidates: list) -> Optional[str]:
    """Return the text of the first matching XBRL tag candidate."""
    for tag in candidates:
        elem = root.find(f".//in-bse-fin:{tag}", _NS)
        if elem is not None and elem.text:
            return elem.text.strip()
    return None


def _to_cr(val) -> Optional[float]:
    if val is None:
        return None
    try:
        return round(float(str(val).replace(",", "")) * _DEFAULT_SCALE, 4)
    except (ValueError, TypeError):
        return None


def _to_float(val) -> Optional[float]:
    if val is None:
        return None
    try:
        v = float(str(val).replace(",", ""))
        return None if math.isnan(v) else v
    except (ValueError, TypeError):
        return None


class ExtendedFinancialsEngine:
    """
    Phase 15B: fetch balance sheet XBRL fields and compute OPM, ROCE, Book Value, Sales Growth.
    """

    def __init__(
        self,
        backfill: bool = False,
        max_windows: Optional[int] = None,
        use_cached_raw: bool = True,
        use_yfinance_bs: bool = True,
        symbols: set[str] | None = None,
    ):
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        self.backfill        = backfill
        self.max_windows     = max_windows
        self.use_cached_raw  = use_cached_raw
        self.use_yfinance_bs = use_yfinance_bs
        self.symbols = {s.strip().upper() for s in symbols} if symbols else None
        self.recovery: list[dict] = []

    def run(self) -> bool:
        logger.info("[ExtendedFinancials] Phase 15B start (FIX-08 rebuild)")

        raw_df = self._load_raw_cache() if self.use_cached_raw else pd.DataFrame()
        # If the integrated sidecar is absent, pull the latest official
        # integrated windows directly (financial results engine normally
        # populates the sidecar first in the pipeline).
        has_integrated = (
            not raw_df.empty
            and "source" in raw_df.columns
            and raw_df["source"].astype(str).str.contains("integrated", case=False, na=False).any()
        )
        if not has_integrated and not self.backfill:
            try:
                wins = integrated.generate_integrated_windows()
                if self.max_windows:
                    wins = wins[-self.max_windows:]
                else:
                    wins = wins[-2:]
                fetched = integrated.fetch_integrated_rows(wins, symbols=self.symbols)
                if fetched:
                    raw_df = self._merge_raw_frames(pd.DataFrame(fetched), raw_df)
                    has_integrated = True
            except Exception as exc:
                logger.warning("[ExtendedFinancials] Integrated fetch failed: %s", exc)

        qr_df = self._load_qr()
        phases_total = 3 if self.use_yfinance_bs else 2
        emit_progress(
            phase="Filing windows", phase_index=1, phases_total=phases_total,
            done=1, total=1, unit="window",
            label="integrated XBRL sidecar" if has_integrated else "legacy cache",
            detail=f"{0 if raw_df is None or raw_df.empty else raw_df['symbol'].nunique()} symbols",
        )

        # Legacy XBRL fetch is only used for explicit backfill/full-refresh runs.
        if (self.backfill or self.max_windows) and self.use_cached_raw is False:
            legacy_windows = FILING_WINDOWS_BS + (FILING_WINDOWS_HIST if self.backfill else [])
            if self.max_windows:
                legacy_windows = legacy_windows[: self.max_windows]
            rows = self._fetch_xbrl_windows(legacy_windows, skip_labels=set())
            if rows:
                raw_df = self._merge_raw_frames(pd.DataFrame(rows), raw_df)
        elif (self.backfill or self.max_windows) and self.use_cached_raw and not has_integrated:
            legacy_windows = FILING_WINDOWS_BS + (FILING_WINDOWS_HIST if self.backfill else [])
            if self.max_windows:
                legacy_windows = legacy_windows[: self.max_windows]
            rows = self._fetch_xbrl_windows(legacy_windows, skip_labels=set())
            if rows:
                raw_df = self._merge_raw_frames(pd.DataFrame(rows), raw_df)

        if raw_df.empty:
            logger.warning("[ExtendedFinancials] No raw data available — aborting")
            return False

        emit_progress(
            phase="Aggregate metrics", phase_index=2, phases_total=phases_total,
            done=0, total=0, unit="step", detail="OPM, ROCE, book value, sales growth",
        )
        out_rows = self._aggregate(raw_df, qr_df)
        if not out_rows:
            logger.warning("[ExtendedFinancials] Aggregation produced no rows")
            return False
        out_df = pd.DataFrame(out_rows).sort_values("symbol")

        if self.use_yfinance_bs:
            emit_progress(
                phase="yfinance balance sheet", phase_index=3, phases_total=phases_total,
                done=0, total=0, unit="step", detail="fill missing ROCE + book value",
            )
            out_df = self._augment_yfinance_bs(out_df)

        tmp = OUTPUT_PATH.with_suffix(".tmp")
        out_df.to_csv(tmp, index=False)
        shutil.move(str(tmp), str(OUTPUT_PATH))
        if self.recovery:
            self._save_recovery()
        logger.info("[ExtendedFinancials] Complete: %s symbols -> %s", len(out_df), OUTPUT_PATH)
        return True

    def _merge_raw_frames(self, primary: pd.DataFrame, secondary: pd.DataFrame) -> pd.DataFrame:
        frames = []
        if primary is not None and not primary.empty:
            frames.append(primary)
        if secondary is not None and not secondary.empty:
            frames.append(secondary)
        if not frames:
            return pd.DataFrame()
        df = pd.concat(frames, ignore_index=True)
        df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
        df["date_end"] = df["date_end"].map(_parse_iso)
        df = df[df["date_end"] != ""].copy()
        if df.empty:
            return df
        if "source" not in df.columns:
            df["source"] = ""
        # primary wins on duplicate (symbol, date_end)
        df["_order"] = 0
        df.loc[df.index < len(primary), "_order"] = 1
        df = df.sort_values(["symbol", "date_end", "_order"], kind="mergesort")
        df = df.drop_duplicates(subset=["symbol", "date_end"], keep="last").drop(columns=["_order"])
        df["_date"] = pd.to_datetime(df["date_end"], errors="coerce")
        return df.reset_index(drop=True)

    # -------------------------------------------------------------------------
    # XBRL fetch
    # -------------------------------------------------------------------------

    def _fetch_xbrl_windows(self, windows: list, skip_labels: set) -> list:
        try:
            from nselib.capital_market.get_func import get_financial_results_master
        except ImportError:
            logger.error("[ExtendedFinancials] nselib not installed")
            return []

        all_rows: list = []

        for from_date, to_date, label in windows:
            if label in skip_labels:
                logger.info(f"[ExtendedFinancials] Skipping {label} (cached)")
                continue

            logger.info(f"[ExtendedFinancials] Fetching {label} ({from_date} to {to_date})")
            for attempt in range(3):
                try:
                    master_df, headers, ns, _ = get_financial_results_master(
                        from_date=from_date,
                        to_date=to_date,
                        fin_period="Quarterly",
                    )
                    time.sleep(cfg.API_DELAY)
                    break
                except Exception as e:
                    wait = cfg.RETRY_DELAY * (2 ** attempt)
                    logger.warning(f"[ExtendedFinancials] Master fetch {label} attempt {attempt+1}: {e}")
                    if attempt < 2:
                        time.sleep(wait)
                    else:
                        master_df = None

            if master_df is None or master_df.empty:
                logger.warning(f"[ExtendedFinancials] No master list for {label}")
                continue

            # Skip invalid XBRL
            valid = master_df[~master_df["xbrl"].str.endswith("/xbrl/-", na=True)].copy()
            logger.info(f"[ExtendedFinancials] {label}: {len(valid)} valid XBRL filings")

            if valid.empty:
                continue

            rows = self._parse_xbrl_batch(valid, headers, label)
            all_rows.extend(rows)
            logger.info(f"[ExtendedFinancials] {label}: {len(rows)} extended rows parsed")

        return all_rows

    def _parse_xbrl_batch(self, df, headers, window_label: str) -> list:
        n_workers = min(cfg.MAX_CONCURRENCY, max(cfg.MIN_CONCURRENCY, len(df)))
        rows: list = []

        filing_dates = df["filingDate"].to_dict() if "filingDate" in df.columns else {}
        symbols_map  = df["symbol"].to_dict()     if "symbol"     in df.columns else {}

        def _fetch_one(idx, xbrl_url):
            for attempt in range(3):
                try:
                    resp = requests.get(xbrl_url, headers=headers, timeout=cfg.API_TIMEOUT)
                    if resp.status_code != 200:
                        return None
                    root = ET.fromstring(resp.content)

                    extracted: dict = {"window_label": window_label}

                    # Core fields (symbol, dates, basic P&L)
                    for col, tag in _XBRL_CORE.items():
                        elem = root.find(f".//in-bse-fin:{tag}", _NS)
                        extracted[col] = elem.text.strip() if elem is not None and elem.text else None

                    # Extended fields (balance sheet + additional P&L)
                    for col, candidates in _XBRL_BALANCE_SHEET.items():
                        extracted[col] = _find_tag(root, candidates)

                    if not extracted.get("symbol") and idx in symbols_map:
                        extracted["symbol"] = symbols_map[idx]
                    extracted["filing_date"] = str(filing_dates.get(idx, ""))[:10]

                    return extracted
                except ET.ParseError:
                    return None
                except Exception as e:
                    wait = 2 ** attempt
                    if attempt < 2:
                        time.sleep(wait)
                    else:
                        logger.debug(f"[ExtendedFinancials] XBRL fail {xbrl_url[:60]}: {e}")
                        return None
            return None

        with ThreadPoolExecutor(max_workers=n_workers) as ex:
            future_map = {
                ex.submit(_fetch_one, idx, row["xbrl"]): row.get("symbol", str(idx))
                for idx, row in df.iterrows()
            }
            for fut in progress(as_completed(future_map), total=len(future_map), desc=f"BS {window_label}"):
                sym = future_map[fut]
                try:
                    raw = fut.result()
                    if raw is None:
                        self.recovery.append({"symbol": sym, "reason": "xbrl_fetch_failed", "window": window_label})
                        continue
                    row = self._normalize_row(raw, window_label)
                    if row:
                        rows.append(row)
                    else:
                        self.recovery.append({"symbol": sym, "reason": "normalize_empty", "window": window_label})
                except Exception as e:
                    self.recovery.append({"symbol": sym, "reason": str(e)[:120], "window": window_label})

        return rows

    def _normalize_row(self, raw: dict, window_label: str) -> Optional[dict]:
        sym = str(raw.get("symbol") or "").strip().upper()
        if not sym:
            return None
        date_end = str(raw.get("date_end") or "")[:10]
        if not date_end:
            return None

        return {
            "symbol":           sym,
            "date_end":         date_end,
            "date_start":       str(raw.get("date_start") or "")[:10],
            "window_label":     window_label,
            "filing_date":      str(raw.get("filing_date") or "")[:10],
            # Basic P&L (redundant with quarterly_results.csv but useful for joining)
            "revenue_cr":       _to_cr(raw.get("revenue_raw")),
            "net_profit_cr":    _to_cr(raw.get("profit_raw")),
            "eps":              _to_float(raw.get("eps")),
            # Extended P&L
            "pbt_cr":           _to_cr(raw.get("pbt_raw")),
            "finance_costs_cr": _to_cr(raw.get("finance_costs_raw")),
            "depreciation_cr":  _to_cr(raw.get("depreciation_raw")),
            # Balance sheet
            "total_assets_cr":      _to_cr(raw.get("total_assets_raw")),
            "current_liab_cr":      _to_cr(raw.get("current_liab_raw")),
            "equity_capital_cr":    _to_cr(raw.get("equity_capital_raw")),
            "other_equity_cr":      _to_cr(raw.get("other_equity_raw")),
        }

    # -------------------------------------------------------------------------
    # Aggregation
    # -------------------------------------------------------------------------

    def _aggregate(self, raw_df: pd.DataFrame, qr_df: Optional[pd.DataFrame]) -> list:
        raw_df = raw_df.copy()
        raw_df["symbol"] = raw_df["symbol"].astype(str).str.strip().str.upper()
        raw_df["date_end"] = raw_df["date_end"].map(_parse_iso)
        raw_df = raw_df[raw_df["date_end"] != ""].copy()
        raw_df["_date"] = pd.to_datetime(raw_df["date_end"], errors="coerce")

        # Symbols that only exist in quarterly_results (e.g. yfinance fallback
        # rows for MCX) still need an extended row carrying fresh as_of_date.
        if qr_df is not None and not qr_df.empty and "symbol" in qr_df.columns:
            q = qr_df.copy()
            q["symbol"] = q["symbol"].astype(str).str.strip().str.upper()
            q["date_end"] = q["date_end"].map(_parse_iso)
            missing_syms = sorted(set(q["symbol"]) - set(raw_df["symbol"]))
            if missing_syms:
                add = q[q["symbol"].isin(missing_syms)].copy()
                add["source"] = add.get("source", "quarterly_results")
                raw_df = pd.concat([raw_df, add], ignore_index=True)
                raw_df["_date"] = pd.to_datetime(raw_df["date_end"], errors="coerce")
        raw_df = raw_df.drop_duplicates(subset=["symbol", "date_end"], keep="last")
        symbols = sorted(raw_df["symbol"].dropna().unique())
        logger.info("[ExtendedFinancials] Aggregating %s symbols", len(symbols))

        raw_keep = [
            "symbol", "_date", "date_end", "standalone_or_consolidated", "filing_date", "source",
            "revenue_cr", "net_profit_cr", "net_profit_attributable_cr", "pbt_cr",
            "pbt_before_exceptional_cr", "other_income_cr", "regulatory_deferral_cr",
            "finance_costs_cr", "depreciation_cr", "total_assets_cr", "current_liab_cr",
            "total_equity_cr", "equity_share_capital_cr", "equity_capital_cr",
            "other_equity_cr", "borrowings_cr", "shares_cr", "eps",
        ]
        raw_df = raw_df[[c for c in raw_keep if c in raw_df.columns]]
        raw_groups = {
            sym: grp.sort_values("_date", kind="mergesort")
            for sym, grp in raw_df.groupby("symbol", sort=False)
        }
        qr_groups: dict = {}
        if qr_df is not None and not qr_df.empty and "symbol" in qr_df.columns:
            qr_keep = [
                "symbol", "_date", "date_end", "standalone_or_consolidated",
                "filing_date", "source", "revenue_cr", "net_profit_cr",
                "net_profit_attributable_cr", "eps", "shares_cr",
            ]
            qtmp = qr_df[[c for c in qr_keep if c in qr_df.columns]].copy()
            qtmp["symbol"] = qtmp["symbol"].astype(str).str.strip().str.upper()
            qr_groups = {
                sym: grp.copy()
                for sym, grp in qtmp.groupby("symbol", sort=False)
            }
        rows = []
        for sym in symbols:
            sym_raw = raw_groups.get(sym)
            if sym_raw is None or sym_raw.empty:
                continue
            sym_qr = qr_groups.get(sym, pd.DataFrame())
            row = self._compute_symbol(sym, sym_raw, sym_qr)
            if row:
                rows.append(row)
        return rows

    def _compute_symbol(self, sym: str, sym_raw: pd.DataFrame, sym_qr: pd.DataFrame) -> Optional[dict]:
        if sym_raw.empty:
            return None
        sym_raw = sym_raw.copy()
        if "_date" not in sym_raw.columns or sym_raw["_date"].isna().all():
            sym_raw["_date"] = pd.to_datetime(sym_raw["date_end"], errors="coerce")
        sym_raw = (
            sym_raw.dropna(subset=["_date"])
            .sort_values("_date", kind="mergesort")
            .drop_duplicates(subset=["date_end"], keep="last")
        )
        if sym_raw.empty:
            return None
        for col in (
            "revenue_cr", "net_profit_cr", "net_profit_attributable_cr", "pbt_cr",
            "pbt_before_exceptional_cr", "other_income_cr", "regulatory_deferral_cr",
            "finance_costs_cr", "depreciation_cr", "total_assets_cr", "current_liab_cr",
            "total_equity_cr", "equity_share_capital_cr", "other_equity_cr",
            "borrowings_cr", "shares_cr", "eps",
        ):
            if col in sym_raw.columns:
                sym_raw[col] = pd.to_numeric(sym_raw[col], errors="coerce")

        chosen_basis = None
        if "standalone_or_consolidated" in sym_raw.columns:
            bases = sym_raw["standalone_or_consolidated"].astype(str).str.strip()
            valid_bases = bases[bases.ne("") & bases.str.lower().ne("nan")]
            if not valid_bases.empty:
                chosen_basis = valid_bases.iloc[-1]
                filtered = sym_raw[bases == chosen_basis]
                if not filtered.empty:
                    sym_raw = filtered.copy()
        sym_raw = (
            sym_raw.sort_values("_date", kind="mergesort")
            .drop_duplicates(subset=["date_end"], keep="last")
        )
        qr_for_sym = sym_qr
        if (
            qr_for_sym is not None and not qr_for_sym.empty
            and "standalone_or_consolidated" in qr_for_sym.columns and chosen_basis
        ):
            qb = qr_for_sym["standalone_or_consolidated"].astype(str).str.strip()
            if (qb == chosen_basis).any():
                qr_for_sym = qr_for_sym[qb == chosen_basis].copy()

        latest = sym_raw.iloc[-1]
        out: dict = {
            "symbol": sym,
            "opm_pct": None,
            "roce_pct": None,
            "book_value_per_share": None,
            "total_equity_cr": None,
            "equity_share_capital_cr": None,
            "capital_employed_cr": None,
            "ebitda_cr_latest": None,
            "ebit_cr_latest": None,
            "sales_growth_cagr_pct": None,
            "sales_growth_years": None,
            "as_of_date": latest["_date"].date().isoformat(),
            "data_quarters": int(sym_raw["date_end"].nunique()),
            "basis": chosen_basis or "Consolidated",
            "balance_sheet_date": None,
            "shares_cr_current": None,
        }

        # ── Balance Sheet (latest canonical row with assets/equity) ──────────
        as_of = date.today()
        bs_rows = pd.DataFrame()
        if "total_assets_cr" in sym_raw.columns:
            bs_rows = sym_raw.dropna(subset=["total_assets_cr"])
        if bs_rows.empty and "total_equity_cr" in sym_raw.columns:
            bs_rows = sym_raw.dropna(subset=["total_equity_cr"])
        total_equity = None
        if not bs_rows.empty:
            bs = bs_rows.iloc[-1]
            bs_date = str(bs.get("date_end") or "")[:10] or None
            out["balance_sheet_date"] = bs_date
            total_assets = _to_float(bs.get("total_assets_cr"))
            current_liab = _to_float(bs.get("current_liab_cr"))
            equity_cap = _to_float(bs.get("equity_share_capital_cr"))
            if equity_cap is None:
                equity_cap = _to_float(bs.get("equity_capital_cr"))
            other_equity = _to_float(bs.get("other_equity_cr"))
            borrowings = _to_float(bs.get("borrowings_cr"))

            total_equity = _to_float(bs.get("total_equity_cr"))
            if (total_equity is None or total_equity <= 0) and equity_cap is not None and other_equity is not None:
                computed = equity_cap + other_equity
                if computed > 0:
                    total_equity = computed
            elif total_equity is None and other_equity is not None and other_equity > 0:
                total_equity = other_equity
            if total_equity is not None and total_equity > 0:
                out["total_equity_cr"] = round(total_equity, 2)
            if equity_cap is not None and equity_cap > 0:
                out["equity_share_capital_cr"] = round(equity_cap, 2)

            ce_asset = None
            if total_assets and total_assets > 0 and current_liab is not None:
                candidate = total_assets - current_liab
                if candidate > 0:
                    ce_asset = candidate
            ce_funding = None
            if total_equity and total_equity > 0 and borrowings is not None:
                candidate = total_equity + borrowings
                if candidate > 0:
                    ce_funding = candidate
            cap_employed = ce_funding if ce_funding is not None else ce_asset
            if cap_employed is not None:
                out["capital_employed_cr"] = round(cap_employed, 2)

            # Current-basis share count for book value (adjust actions not yet
            # reflected at the filing date).
            shares = None
            shares_date = None
            shares_filing = bs.get("filing_date") if not bs_rows.empty else None
            shares_source = str(bs.get("source", "")).lower() if not bs_rows.empty else ""
            sh_bs = _to_float(bs.get("shares_cr"))
            if sh_bs and 0.001 < sh_bs < 100000:
                shares = sh_bs
                shares_date = bs_date
            else:
                for df_src in (sym_raw, qr_for_sym):
                    if df_src is None or df_src.empty or "shares_cr" not in df_src.columns:
                        continue
                    tmp = df_src.copy()
                    tmp["_d"] = pd.to_datetime(tmp.get("date_end"), errors="coerce")
                    for _, r in tmp.sort_values("_d", ascending=False).iterrows():
                        v = _to_float(r.get("shares_cr"))
                        if v and 0.001 < v < 100000:
                            shares = v
                            shares_date = str(r.get("date_end"))[:10]
                            shares_filing = r.get("filing_date")
                            shares_source = str(r.get("source", "")).lower()
                            break
                    if shares is not None:
                        break
            if shares is None:
                shares = self._estimate_shares_cr(sym_raw, qr_for_sym)
                shares_date = bs_date or str(latest.get("date_end"))[:10]
                shares_filing = latest.get("filing_date")
                shares_source = str(latest.get("source", "")).lower()
            if shares and shares > 0:
                if "yfinance" in shares_source:
                    factor = 1.0
                else:
                    factor = cumulative_factor(
                        sym, shares_date or bs_date, as_of,
                        filing_date=shares_filing,
                    )
                if factor > 0:
                    shares_current = shares / factor
                    if 0.001 < shares_current < 100000:
                        out["shares_cr_current"] = round(shares_current, 4)
                        if total_equity and total_equity > 0:
                            bvps = total_equity / shares_current
                            if 0 < bvps < 1_000_000:
                                out["book_value_per_share"] = round(bvps, 2)

        # ── TTM OPM / ROCE (fail closed unless 4 contiguous quarters complete) ─
        if "revenue_cr" in sym_raw.columns:
            pl_rows = sym_raw.dropna(subset=["revenue_cr"])
        else:
            pl_rows = sym_raw.iloc[0:0]
        last4 = pl_rows.sort_values("_date", kind="mergesort").drop_duplicates(subset=["date_end"], keep="last").tail(4)
        contiguous = False
        if len(last4) == 4:
            dates = [pd.Timestamp(x).normalize() for x in last4["date_end"]]
            gaps = [(dates[i + 1] - dates[i]).days for i in range(3)]
            contiguous = all(80 <= gap <= 100 for gap in gaps)

        if contiguous and all(c in last4.columns for c in ("revenue_cr", "pbt_cr", "finance_costs_cr", "depreciation_cr")):
            def _complete_sum(col: str, fill_col: str | None = None, default: float | None = None) -> float | None:
                vals: list[float] = []
                for _, r in last4.iterrows():
                    v = _to_float(r.get(col)) if col in r.index else None
                    if v is None and fill_col and fill_col in r.index:
                        v = _to_float(r.get(fill_col))
                    if v is None:
                        if default is None:
                            return None
                        v = default
                    vals.append(v)
                return round(float(sum(vals)), 4)

            rev_ttm = _complete_sum("revenue_cr")
            pbte_ttm = _complete_sum("pbt_before_exceptional_cr", fill_col="pbt_cr")
            fc_ttm = _complete_sum("finance_costs_cr")
            dep_ttm = _complete_sum("depreciation_cr")
            oi_ttm = _complete_sum("other_income_cr", default=0.0)
            # Regulatory deferral charges reduce operating profit; positive
            # credits (over-recovery) are not treated as operating margin.
            reg_vals = []
            for _, r in last4.iterrows():
                rv = _to_float(r.get("regulatory_deferral_cr")) if "regulatory_deferral_cr" in r.index else None
                reg_vals.append(min(rv, 0.0) if rv is not None else 0.0)
            reg_ttm = round(float(sum(reg_vals)), 4)
            if (
                rev_ttm and rev_ttm > 0 and pbte_ttm is not None
                and fc_ttm is not None and dep_ttm is not None
                and oi_ttm is not None and reg_ttm is not None
            ):
                ebitda = pbte_ttm + fc_ttm + dep_ttm - oi_ttm + reg_ttm
                ebit = pbte_ttm + fc_ttm - oi_ttm + reg_ttm
                opm = round(ebitda / rev_ttm * 100, 2)
                if -100.0 <= opm <= 200.0:
                    out["ebitda_cr_latest"] = round(ebitda, 4)
                    out["opm_pct"] = opm
                out["ebit_cr_latest"] = round(ebit, 4)
                cap_emp = out.get("capital_employed_cr")
                if cap_emp and cap_emp > 0:
                    roce = round(ebit / cap_emp * 100, 2)
                    if -100.0 <= roce <= 300.0:
                        out["roce_pct"] = roce

        # ── Sales Growth CAGR ─────────────────────────────────────────────────
        growth_result = self._compute_sales_growth(sym_raw, sym_qr)
        if growth_result:
            out["sales_growth_cagr_pct"] = growth_result["cagr_pct"]
            out["sales_growth_years"] = growth_result["years"]

        return out

    def _augment_yfinance_bs(self, out_df: pd.DataFrame) -> pd.DataFrame:
        """
        Fetch quarterly balance sheet from yfinance for each symbol and compute:
        - total_equity_cr        (Common Stock Equity)
        - capital_employed_cr    (Total Assets - Current Liabilities)
        - shares_outstanding_cr  (Ordinary Shares Number in crores)
        - book_value_per_share   (total_equity_cr / shares_outstanding_cr)
        - roce_pct               (ebit_cr_latest * 4 / capital_employed_cr * 100)
        """
        try:
            import yfinance as yf
        except ImportError:
            logger.warning("[ExtendedFinancials] yfinance not installed; skipping BS augment")
            return out_df

        # Only augment rows still missing balance-sheet equity/book value; never
        # overwrite freshly parsed official XBRL values.
        missing_mask = out_df["total_equity_cr"].isna()
        symbols = out_df.loc[missing_mask, "symbol"].astype(str).str.upper().tolist()
        if self.symbols:
            symbols = [s for s in symbols if s in self.symbols]
        symbols = symbols[:50]
        if not symbols:
            logger.info("[ExtendedFinancials] yfinance BS augment not needed (all equity populated)")
            return out_df
        n_workers = min(cfg.MAX_CONCURRENCY, 6)
        logger.info(f"[ExtendedFinancials] yfinance BS augment: {len(symbols)} symbols, {n_workers} workers")

        bs_cache: dict = {}

        def _fetch_bs(sym: str) -> Optional[dict]:
            try:
                time.sleep(max(0.3, cfg.API_DELAY / n_workers))
                t = yf.Ticker(f"{sym}.NS")
                bs = t.quarterly_balance_sheet
                if bs is None or bs.empty:
                    return None
                # Use most recent column with data
                for col in bs.columns:
                    equity = None
                    try:
                        equity = float(bs.loc["Common Stock Equity", col])
                        if equity != equity:  # NaN
                            equity = None
                    except Exception:
                        pass

                    assets, cur_liab, shares = None, None, None
                    try:
                        assets = float(bs.loc["Total Assets", col])
                        if assets != assets:
                            assets = None
                    except Exception:
                        pass
                    try:
                        cur_liab = float(bs.loc["Current Liabilities", col])
                        if cur_liab != cur_liab:
                            cur_liab = None
                    except Exception:
                        pass
                    try:
                        shares = float(bs.loc["Ordinary Shares Number", col])
                        if shares != shares:
                            shares = None
                    except Exception:
                        pass

                    if equity is not None:
                        result = {
                            "equity_cr": round(equity / 1e7, 2),
                            "assets_cr": round(assets / 1e7, 2) if assets else None,
                            "cur_liab_cr": round(cur_liab / 1e7, 2) if cur_liab else None,
                            "shares_cr": round(shares / 1e7, 4) if shares else None,
                        }
                        if assets and cur_liab:
                            result["cap_employed_cr"] = round((assets - cur_liab) / 1e7, 2)
                        return result
                return None
            except Exception as e:
                logger.debug(f"[ExtendedFinancials] yf BS fail {sym}: {e}")
                return None

        with ThreadPoolExecutor(max_workers=n_workers) as ex:
            futures = {ex.submit(_fetch_bs, sym): sym for sym in symbols}
            for fut in progress(as_completed(futures), total=len(futures), desc="YF BS"):
                sym = futures[fut]
                try:
                    result = fut.result()
                    if result:
                        bs_cache[sym] = result
                except Exception:
                    pass

        logger.info(f"[ExtendedFinancials] yfinance BS: {len(bs_cache)}/{len(symbols)} symbols with balance sheet")

        # Merge into out_df
        def _enrich(row):
            sym = row["symbol"]
            bs = bs_cache.get(sym)
            if not bs:
                return row
            eq = bs.get("equity_cr")
            sh = bs.get("shares_cr")
            cap_emp = bs.get("cap_employed_cr")
            if (row.get("total_equity_cr") is None or _to_float(row.get("total_equity_cr")) in (None, 0)) and eq is not None and eq > 0:
                row["total_equity_cr"] = eq
                if sh and sh > 0:
                    row["book_value_per_share"] = round(eq / sh, 2)
            if row.get("capital_employed_cr") is None and cap_emp and cap_emp > 0:
                row["capital_employed_cr"] = cap_emp
                ebit = _to_float(row.get("ebit_cr_latest"))
                if ebit:
                    roce = round(float(ebit) / cap_emp * 100, 2)
                    if -100 <= roce <= 300:
                        row["roce_pct"] = roce
            return row

        out_df = out_df.apply(_enrich, axis=1)
        return out_df

    def _estimate_shares_cr(self, sym_raw: pd.DataFrame, sym_qr: pd.DataFrame) -> Optional[float]:
        """Estimate shares outstanding (crores) from XBRL share capital or EPS/PAT."""
        for df in [sym_raw, sym_qr]:
            if df is None or df.empty:
                continue
            sort_col = "_date" if "_date" in df.columns else df.columns[0]
            df_sorted = df.sort_values(sort_col, ascending=False)
            if "shares_cr" in df.columns:
                for _, r in df_sorted.iterrows():
                    shares = _to_float(r.get("shares_cr"))
                    if shares and 0.001 < shares < 100000:
                        return shares
            for _, r in df_sorted.iterrows():
                eps = _to_float(r.get("eps"))
                pat = _to_float(r.get("net_profit_cr"))
                if eps and pat and eps != 0 and pat != 0:
                    shares_cr = abs(pat / eps)
                    if 0.001 < shares_cr < 100000:
                        return shares_cr
        return None

    def _compute_sales_growth(self, sym_raw: pd.DataFrame, sym_qr: pd.DataFrame) -> Optional[dict]:
        """Compute best-available revenue CAGR across all available quarterly data."""
        # Build revenue series from a single canonical reporting basis.
        def _single_basis(df: Optional[pd.DataFrame]) -> pd.DataFrame:
            if df is None or df.empty:
                return pd.DataFrame()
            out = df.copy()
            if "standalone_or_consolidated" in out.columns:
                bases = out["standalone_or_consolidated"].astype(str).str.upper()
                cons = out[bases.str.contains("CONSOL", na=False)]
                if not cons.empty:
                    out = cons
                else:
                    stand = out[bases.str.contains("STAND", na=False)]
                    if not stand.empty:
                        out = stand
            return out

        rev_data: list[tuple] = []  # (date, revenue_cr)
        for df in (_single_basis(sym_qr), _single_basis(sym_raw)):
            if df.empty:
                continue
            for _, r in df.iterrows():
                dt = r.get("_date") if "_date" in df.columns else None
                if dt is None or pd.isna(dt):
                    dt = pd.to_datetime(r.get("date_end"), errors="coerce")
                rev = _to_float(r.get("revenue_cr"))
                if pd.notna(dt) and rev and rev > 0:
                    rev_data.append((dt, rev))
            if rev_data:
                break

        if not rev_data:
            return None

        # Deduplicate by date (keep last row for the period).
        rev_map: dict = {}
        for dt, rev in rev_data:
            key = str(dt)[:10]
            rev_map[key] = (dt, rev)

        sorted_rev = sorted(rev_map.values(), key=lambda x: x[0])
        if len(sorted_rev) < 2:
            return None

        oldest_dt, oldest_rev = sorted_rev[0]
        latest_dt, latest_rev = sorted_rev[-1]

        years = (latest_dt - oldest_dt).days / 365.25
        if years < 0.5 or oldest_rev <= 0 or latest_rev <= 0:
            return None

        # CAGR: (latest / oldest) ^ (1/years) - 1
        cagr = ((latest_rev / oldest_rev) ** (1.0 / years) - 1.0) * 100
        # Cap at reasonable range to avoid extreme CAGR from very small base
        cagr = max(-99.0, min(999.0, cagr))

        return {"cagr_pct": round(cagr, 2), "years": round(years, 1)}

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    def _load_raw_cache(self) -> pd.DataFrame:
        legacy = pd.DataFrame()
        integrated_df = pd.DataFrame()
        if RAW_CACHE_PATH.exists():
            try:
                legacy = pd.read_csv(RAW_CACHE_PATH, low_memory=False)
            except Exception as e:
                logger.warning("[ExtendedFinancials] Could not load legacy raw cache: %s", e)
        if INTEGRATED_RAW_PATH.exists():
            try:
                integrated_df = pd.read_csv(INTEGRATED_RAW_PATH, low_memory=False)
            except Exception as e:
                logger.warning("[ExtendedFinancials] Could not load integrated raw cache: %s", e)
        if legacy.empty and integrated_df.empty:
            return pd.DataFrame()
        # Official integrated rows take precedence over legacy rows for same period.
        merged = self._merge_raw_frames(integrated_df, legacy)
        logger.info(
            "[ExtendedFinancials] Loaded raw cache: %s rows (%s integrated, %s legacy)",
            len(merged), len(integrated_df), len(legacy),
        )
        return merged

    def _load_qr(self) -> Optional[pd.DataFrame]:
        if not QR_PATH.exists():
            logger.warning(f"[ExtendedFinancials] quarterly_results.csv not found at {QR_PATH}")
            return None
        try:
            df = pd.read_csv(QR_PATH, low_memory=False)
            df["symbol"] = df["symbol"].str.upper().str.strip()
            df["_date"]  = pd.to_datetime(df.get("date_end", df.get("period_end_date")), errors="coerce")
            logger.info(f"[ExtendedFinancials] Loaded quarterly_results: {len(df)} rows")
            return df
        except Exception as e:
            logger.warning(f"[ExtendedFinancials] Could not load quarterly_results: {e}")
            return None

    def _save_recovery(self):
        rec_df = pd.DataFrame(self.recovery)
        existing = pd.DataFrame()
        if RECOVERY_QUEUE.exists():
            try:
                existing = pd.read_csv(RECOVERY_QUEUE, low_memory=False)
            except Exception:
                pass
        combined = pd.concat([existing, rec_df], ignore_index=True) if not existing.empty else rec_df
        tmp = RECOVERY_QUEUE.with_suffix(".tmp")
        combined.to_csv(tmp, index=False)
        shutil.move(str(tmp), str(RECOVERY_QUEUE))
        logger.info(f"[ExtendedFinancials] {len(self.recovery)} recovery items saved")


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Phase 15B Extended Financials Engine")
    ap.add_argument("--backfill",      action="store_true", help="Fetch historical windows for 3Y growth")
    ap.add_argument("--windows",       type=int, default=None, help="Limit number of windows to fetch")
    ap.add_argument("--no-cache",        action="store_true", help="Ignore cached raw data (re-fetch everything)")
    ap.add_argument("--agg-only",        action="store_true", help="Skip XBRL fetch; re-aggregate from cached raw")
    ap.add_argument("--no-yfinance-bs",  action="store_true", help="Skip yfinance balance sheet augmentation")
    ap.add_argument("--symbols-file", type=Path, default=None,
                    help="Optional CSV with a symbol column (targeted rebuild)")
    ap.add_argument("--symbols", default=None,
                    help="Optional comma-separated symbols (targeted rebuild)")
    args = ap.parse_args()

    symbols = None
    if args.symbols_file:
        symbols = set(pd.read_csv(args.symbols_file)["symbol"].astype(str).str.strip().str.upper())
    elif args.symbols:
        symbols = {s.strip().upper() for s in args.symbols.split(",") if s.strip()}

    engine = ExtendedFinancialsEngine(
        backfill=args.backfill,
        max_windows=args.windows,
        use_cached_raw=not args.no_cache,
        use_yfinance_bs=not args.no_yfinance_bs,
        symbols=symbols,
    )

    if args.agg_only:
        raw_df = engine._load_raw_cache()
        qr_df = engine._load_qr()
        if raw_df.empty:
            print("[ERROR] No raw cache found. Run without --agg-only first.")
            sys.exit(1)
        rows = engine._aggregate(raw_df, qr_df)
        if not rows:
            print("[ERROR] Aggregation produced no rows")
            sys.exit(1)
        out_df = pd.DataFrame(rows).sort_values("symbol")
        if engine.use_yfinance_bs:
            out_df = engine._augment_yfinance_bs(out_df)
        tmp = OUTPUT_PATH.with_suffix(".tmp")
        out_df.to_csv(tmp, index=False)
        shutil.move(str(tmp), str(OUTPUT_PATH))
        print(f"[OK] {len(out_df)} symbols -> {OUTPUT_PATH}")
        return

    ok = engine.run()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
