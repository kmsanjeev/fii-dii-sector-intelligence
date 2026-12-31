"""
Financial Results Engine -- Phase 15A
Fetches quarterly financial results from NSE XBRL filings for all EQ-series companies.

Strategy:
  The official NSE corporate financial-results endpoint returns the list of
  quarterly result filings submitted to NSE in that window.
  We use "filing season" windows (45-60 days after each quarter-end) which capture
  near-complete universe coverage (~3,500-3,900 companies per quarter).

  Each filing has an XBRL XML URL with detailed P&L data. We skip entries with
  invalid/missing XBRL ending in /xbrl/- and parse the rest concurrently.

Filing season windows (confirmed coverage via live tests):
  Jan-Mar 2025  -> Q3 FY25 (Oct-Dec 2024)  ~3,865 records, all valid XBRL
  Oct-Dec 2024  -> Q2 FY25 (Jul-Sep 2024)  ~3,738 records, all valid XBRL
  Jul-Sep 2024  -> Q1 FY25 (Apr-Jun 2024)  ~3,650 records, all valid XBRL
  Apr-Jul 2024  -> Q4 FY24 (Jan-Mar 2024)  ~4,474 records, all valid XBRL

Data source priority:
  1. NSE XBRL (official endpoint, identity-encoded transport) -- primary
  2. yfinance per-symbol quarterly_income_stmt -- last resort (capped)

Output: data/NSE/results/quarterly_results.csv
  Columns: symbol, date_start, date_end, quarter_label, window_label, filing_date,
           revenue_cr, net_profit_cr, eps, rounding, standalone_or_consolidated, source

Guardrails:
  - Atomic writes (G-D-02)
  - No empty DataFrame writes (G-D-03)
  - Rate limiting between NSE calls (G-A-01)
  - Failed entries -> recovery_queue.csv (G-A-03)
  - Incremental: rechecks recent windows and skips unchanged normalized output
"""

import hashlib
import json
import re
import shutil
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import requests

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger
from engines.common.nse_client import create_session
from engines.common.progress import progress
from engines.common.run_progress import emit_progress
from engines.fundamentals import integrated_filings as integrated

logger = get_logger(__name__)

RESULTS_DIR = cfg.NSE_DIR / "results"
OUTPUT_PATH = RESULTS_DIR / "quarterly_results.csv"
OUT_OF_SCOPE_FUNDAMENTALS = {
    "BIRET": "REIT/InvIT trust units are outside the NSE equity XBRL fundamentals feed (FIX-28 Phase 3 coverage)",
    "EMBASSY": "REIT/InvIT trust units are outside the NSE equity XBRL fundamentals feed (FIX-28 Phase 3 coverage)",
    "MINDSPACE": "REIT/InvIT trust units are outside the NSE equity XBRL fundamentals feed (FIX-28 Phase 3 coverage)",
    "NXST": "REIT/InvIT trust units are outside the NSE equity XBRL fundamentals feed (FIX-28 Phase 3 coverage)",
}
INTEGRATED_RAW_PATH = RESULTS_DIR / "integrated_quarterly_raw.csv"
BACKFILL_CHECKPOINT_DIR = _ROOT / "data" / "cache" / "results_acquisition_full"
LEGACY_XML_CACHE_DIR = cfg.NSE_DIR / "nsecache" / "xbrl_legacy"
EQUITY_MASTER = cfg.EQUITY_MASTER_DIR / "equity_master.csv"
RECOVERY_QUEUE = cfg.NSE_DIR / "recovery_queue.csv"
QR_STANDARD_COLUMNS = [
    "symbol", "date_start", "date_end", "quarter_label", "window_label",
    "filing_date", "revenue_cr", "net_profit_cr", "eps", "rounding",
    "standalone_or_consolidated", "source",
]
QR_EXTRA_COLUMNS = ["net_profit_attributable_cr", "shares_cr"]
INTEGRATED_START = date(2025, 4, 1)

# Kept as a compatibility reference for callers that import this constant.
# Routine acquisition now derives recent filing windows from the current date.
FILING_WINDOWS = [
    ("01-01-2025", "31-03-2025", "Q3FY25"),
    ("01-10-2024", "31-12-2024", "Q2FY25"),
    ("01-07-2024", "30-09-2024", "Q1FY25"),
    ("01-04-2024", "31-07-2024", "Q4FY24"),
    ("01-01-2024", "31-03-2024", "Q3FY24"),
    ("01-10-2023", "31-12-2023", "Q2FY24"),
]

RESULTS_ORIGIN = "https://www.nseindia.com/companies-listing/corporate-filings-financial-results"
RESULTS_API = "https://www.nseindia.com/api/corporates-financial-results"
_RECORD_KEY = [
    "symbol", "date_start", "date_end", "standalone_or_consolidated", "source", "filing_date",
]


def _generate_all_filing_windows() -> list[tuple[str, str, str]]:
    """Generate all filing-season windows from Q1FY18 (earliest reliable NSE XBRL) to today.

    NSE mandated XBRL filing for listed companies from 2017-18 onwards.
    Filing-season dates are the dates the results appear on NSE (not the financial period dates):
      Q1 (Apr-Jun) → filed Jul-Sep   same cal year
      Q2 (Jul-Sep) → filed Oct-Dec   same cal year
      Q3 (Oct-Dec) → filed Jan-Mar   next cal year
      Q4 (Jan-Mar) → filed Apr-Jul   next cal year (extended: annuals take longer)
    """
    today = datetime.now(timezone.utc).date()
    windows = []

    for fy in range(18, 100):           # FY18 = Apr2017-Mar2018, FY99 is far future
        base_cal = 2000 + fy - 1        # FY18 base calendar year = 2017
        quarters = [
            # (label, filing_from_m, filing_from_d, filing_to_m, filing_to_d, yr_offset)
            (f"Q1FY{fy:02d}", 7,  1,  9, 30, 0),
            (f"Q2FY{fy:02d}", 10, 1, 12, 31, 0),
            (f"Q3FY{fy:02d}", 1,  1,  3, 31, 1),
            (f"Q4FY{fy:02d}", 4,  1,  6, 30, 1),
        ]
        for label, fm, fd, tm, td, yr_off in quarters:
            filing_year = base_cal + yr_off
            try:
                window_start = date(filing_year, fm, fd)
                window_end = date(filing_year, tm, td)
            except ValueError:
                continue
            if window_start > today:
                return windows          # stop once we pass today
            effective_end = min(window_end, today)
            from_str = f"{fd:02d}-{fm:02d}-{filing_year}"
            to_str   = f"{td:02d}-{tm:02d}-{filing_year}"
            if effective_end < window_end:
                to_str = effective_end.strftime("%d-%m-%Y")
            windows.append((from_str, to_str, label))

    return windows


def _recent_filing_windows(count: int = 2) -> list[tuple[str, str, str]]:
    """Return the most recent completed filing windows, newest first."""
    windows = _generate_all_filing_windows()
    return list(reversed(windows[-max(1, count):]))


def _parse_filing_date(value) -> str:
    """Normalize NSE filing timestamps without truncating the year."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc).date().isoformat()
        except (ValueError, TypeError):
            continue
    return ""

def _fetch_legacy_xbrl(url: str, headers: dict) -> bytes | None:
    """Fetch a legacy NSE XBRL filing with an on-disk cache.

    Legacy windows (before the Integrated Filing stream, Apr-2025) previously
    re-downloaded every XML on every run. Existing valid XML is now reused;
    missing/corrupt cache entries are fetched and saved atomically.
    """
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", url.rsplit("/", 1)[-1])[:80]
    cache_dir = LEGACY_XML_CACHE_DIR
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"{hashlib.sha1(url.encode()).hexdigest()[:16]}_{safe}"
    if target.exists() and target.stat().st_size > 100:
        cached = target.read_bytes()
        if cached.lstrip().startswith(b"<"):
            return cached
        try:
            target.unlink()
        except OSError:
            pass
    try:
        resp = requests.get(url, headers=headers, timeout=cfg.API_TIMEOUT)
        if resp.status_code != 200:
            return None
        content = resp.content
        if len(content) <= 100 or not content.lstrip().startswith(b"<"):
            return None
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(content)
        tmp.replace(target)
        return content
    except requests.RequestException:
        return None


# XBRL namespace map
_NS = {
    "xbrli":      "http://www.xbrl.org/2003/instance",
    "in-bse-fin": "http://www.bseindia.com/xbrl/fin/2020-03-31/in-bse-fin",
}

# Maps our column names to XBRL tag names
_XBRL_FIELDS = {
    "symbol":        "Symbol",
    "date_start":    "DateOfStartOfReportingPeriod",
    "date_end":      "DateOfEndOfReportingPeriod",
    "revenue_raw":   "RevenueFromOperations",
    "profit_raw":    "ProfitLossForPeriod",
    "eps":           "BasicEarningsLossPerShareFromContinuingOperations",
    "rounding":      "LevelOfRoundingUsedInFinancialStatements",
    "nature":        "NatureOfReportStandaloneConsolidated",
    "quarter_label": "ReportingQuarter",
}

# NSE XBRL stores absolute rupees; divide by 1e7 to convert to crores (1 crore = 1e7 rupees)
_DEFAULT_SCALE = 1 / 1e7

YFINANCE_BATCH_CAP = 100


def _ckpt_safe_rows(rows: list[dict]) -> list[dict]:
    out = []
    for row in rows or []:
        clean = {}
        for k, v in row.items():
            if v is None:
                clean[k] = None
            elif isinstance(v, (bool, str)):
                clean[k] = v
            elif isinstance(v, (int, float)):
                clean[k] = v if pd.notna(v) else None
            else:
                clean[k] = str(v)
        out.append(clean)
    return out


class FinancialResultsEngine:
    """
    Fetches quarterly P&L results from NSE XBRL filings for all listed companies.
    Uses filing-season windows to capture near-complete quarterly coverage (~3,500+ companies).
    Falls back to per-symbol yfinance if NSE XBRL is unavailable (capped).
    """

    def __init__(
        self,
        max_windows: int | None = None,
        backfill: bool = False,
        use_yfinance: bool = True,
        yfinance_cap: int = YFINANCE_BATCH_CAP,
        symbols: set[str] | None = None,
    ):
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        self.max_windows = max_windows
        self.backfill = backfill
        self.use_yfinance = use_yfinance
        self.yfinance_cap = yfinance_cap
        self.symbols = {s.strip().upper() for s in symbols} if symbols else None
        self.recovery: list[dict] = []
        self._nse_session = None
        self._backfill_scope = self._checkpoint_scope()

    def _checkpoint_scope(self) -> str:
        if self.symbols:
            digest = hashlib.sha1(",".join(sorted(self.symbols)).encode()).hexdigest()[:12]
            return f"symbols-{digest}"
        return "full"

    def _checkpoint_path(self, window: tuple[str, str, str]) -> Path:
        from_date, to_date, label = window
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{self._backfill_scope}_{label}_{from_date}_{to_date}")
        return BACKFILL_CHECKPOINT_DIR / f"{safe}.json"

    def _load_window_checkpoint(self, window: tuple[str, str, str]):
        if not self.backfill:
            return None
        p = self._checkpoint_path(window)
        if not p.exists():
            return None
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            from_date, to_date, label = window
            if (
                isinstance(data, dict)
                and data.get("label") == label
                and data.get("from_date") == from_date
                and data.get("to_date") == to_date
                and data.get("scope") == self._backfill_scope
                and isinstance(data.get("rows"), list)
            ):
                return data["rows"]
        except Exception as exc:
            logger.warning("[FinancialResults] Ignoring bad backfill checkpoint %s: %s", p.name, exc)
        return None

    def _save_window_checkpoint(self, window: tuple[str, str, str], rows: list[dict]) -> None:
        if not self.backfill:
            return
        try:
            BACKFILL_CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
            p = self._checkpoint_path(window)
            from_date, to_date, label = window
            payload = {
                "version": 1,
                "scope": self._backfill_scope,
                "from_date": from_date,
                "to_date": to_date,
                "label": label,
                "saved_at": time.time(),
                "rows": _ckpt_safe_rows(rows),
            }
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=True, separators=(",", ":")), encoding="utf-8")
            tmp.replace(p)
        except Exception as exc:
            logger.warning("[FinancialResults] Could not save backfill checkpoint for %s: %s", window[2], exc)

    def _clear_backfill_checkpoint(self) -> None:
        if not self.backfill:
            return
        try:
            if BACKFILL_CHECKPOINT_DIR.exists():
                for p in BACKFILL_CHECKPOINT_DIR.glob(f"{self._backfill_scope}_*.json"):
                    p.unlink(missing_ok=True)
        except Exception as exc:
            logger.warning("[FinancialResults] Could not clear backfill checkpoint: %s", exc)

    def run(self) -> bool:
        logger.info("[FinancialResults] Starting quarterly results fetch")

        existing = self._normalize_dataset(self._load_existing())
        # A window label is not a completeness proof: one yfinance row or one
        # issuer filing must not suppress missing filings for every other
        # issuer in that window. The source master is therefore rechecked for
        # each recent window and exact records are deduplicated at merge time.
        rows = self._fetch_bulk_nselib(skip_labels=set())

        if not rows and self.use_yfinance:
            logger.info(
                f"[FinancialResults] No official rows; trying bounded yfinance fallback "
                f"(cap={self.yfinance_cap} symbols)"
            )
            emit_progress(
                phase="Fallback: yfinance results", phase_index=1, phases_total=1,
                done=0, total=0, unit="symbol", detail=f"cap {self.yfinance_cap} symbols",
            )
            rows = self._fetch_yfinance_all()

        if not rows and existing.empty:
            logger.warning(
                "[FinancialResults] No new results fetched. "
                "NSE XBRL archives may be temporarily unavailable. Retry after market hours."
            )
            return False

        fetched = self._deduplicate(pd.DataFrame(rows)) if rows else pd.DataFrame()
        combined = pd.concat([existing, fetched], ignore_index=True) if not existing.empty else fetched
        df = self._normalize_dataset(combined)

        if df.empty:
            return False

        # Fill remaining per-symbol gaps from bounded yfinance fallback (e.g.
        # symbols absent from or partially missing in the NSE integrated feed).
        if self.use_yfinance:
            missing_syms = self._symbols_missing_recent(df)
            if missing_syms:
                logger.info(
                    "[FinancialResults] yfinance fallback for %s missing symbols: %s",
                    len(missing_syms), missing_syms[:15],
                )
                basis_map = self._canonical_basis_map(df)
                fb_rows = self._fetch_yfinance_symbols(missing_syms, basis_map=basis_map)
                if fb_rows:
                    fb_df = self._deduplicate(pd.DataFrame(fb_rows))
                    df = self._normalize_dataset(pd.concat([df, fb_df], ignore_index=True))

        if existing.empty:
            existing_signature = ""
        else:
            existing_signature = self._canonical_signature(existing)

        if existing_signature == self._canonical_signature(df):
            logger.info("[FinancialResults] No normalized changes; existing file retained")
            self._clear_backfill_checkpoint()
            return True

        self._save(df)
        self._clear_backfill_checkpoint()
        logger.info(
            f"[FinancialResults] Complete: {len(df)} records, {df['symbol'].nunique()} symbols"
        )
        return True

    # ------------------------------------------------------------------
    # Primary: NSE XBRL bulk fetch via nselib get_financial_results_master
    # ------------------------------------------------------------------

    def _fetch_bulk_nselib(self, skip_labels: set) -> list:
        if self.backfill:
            # Dynamic: all quarters from Q1FY18 to today, oldest first (incremental)
            windows = _generate_all_filing_windows()
        else:
            windows = _recent_filing_windows(self.max_windows or 2)
        if self.backfill and self.max_windows:
            windows = windows[: self.max_windows]

        all_rows: list = []
        total_windows = len(windows)
        phase_label = "Full backfill: filing windows" if self.backfill else "Recent filing windows"

        integrated_windows: list[tuple[str, str, str]] = []
        legacy_windows: list[tuple[str, str, str]] = []
        for window in windows:
            from_date, to_date, label = window
            try:
                start_dt = datetime.strptime(from_date, "%d-%m-%Y").date()
            except ValueError:
                start_dt = date(2000, 1, 1)
            if start_dt >= INTEGRATED_START:
                integrated_windows.append(window)
            else:
                legacy_windows.append(window)

        completed_legacy = 0
        if self.backfill:
            completed_legacy = sum(1 for w in legacy_windows if self._load_window_checkpoint(w) is not None)
        resume_done = min(total_windows, len(integrated_windows) + completed_legacy)
        pending_window = next(
            (w for w in legacy_windows if self._load_window_checkpoint(w) is None),
            windows[-1] if windows else ("", "", ""),
        ) if self.backfill else (windows[0] if windows else ("", "", ""))
        if total_windows:
            emit_progress(
                phase=phase_label, phase_index=1, phases_total=1,
                done=resume_done, total=total_windows, unit="window",
                label=pending_window[2] if pending_window[2] else windows[0][2],
                detail=(f"{total_windows} windows" + (f" · resumed {resume_done} cached" if resume_done else "")),
            )

        def _emit_window(done: int, label: str) -> None:
            emit_progress(
                phase=phase_label, phase_index=1, phases_total=1,
                done=done, total=total_windows, unit="window",
                label=label, detail=f"{total_windows} windows",
            )

        # New Integrated Filing stream (April 2025 onward) is the official
        # primary for current results; legacy windows use the older master API.
        if integrated_windows:
            logger.info(
                "[FinancialResults] Fetching integrated filing windows: %s",
                [w[2] for w in integrated_windows],
            )
            try:
                cached_rows = None
                if INTEGRATED_RAW_PATH.exists():
                    try:
                        cached_rows = pd.read_csv(INTEGRATED_RAW_PATH, low_memory=False).to_dict("records")
                    except Exception:
                        cached_rows = None
                int_rows = integrated.fetch_integrated_rows(
                    [
                        {
                            "from_date": fd,
                            "to_date": td,
                            "window_label": lbl,
                        }
                        for fd, td, lbl in integrated_windows
                    ],
                    symbols=self.symbols,
                    cache_dir=integrated.XML_CACHE_DIR,
                    cached_rows=cached_rows,
                )
                if int_rows:
                    self._save_integrated_raw(int_rows)
                    all_rows.extend(int_rows)
                logger.info(
                    "[FinancialResults] Integrated filings parsed: %s rows",
                    len(int_rows),
                )
            except Exception as exc:
                logger.warning("[FinancialResults] Integrated filing fetch failed: %s", exc)

        for offset, (from_date, to_date, label) in enumerate(legacy_windows):
            idx = len(integrated_windows) + offset
            cp_rows = self._load_window_checkpoint((from_date, to_date, label)) if self.backfill else None
            if cp_rows is not None:
                all_rows.extend(cp_rows)
                logger.info("[FinancialResults] %s: resumed %d rows from checkpoint", label, len(cp_rows))
                continue
            _emit_window(idx, label)
            logger.info(
                f"[FinancialResults] Fetching master list: {label} ({from_date} to {to_date})"
            )
            try:
                master_df, headers, _ns = self._fetch_master(from_date, to_date)
                time.sleep(cfg.API_DELAY)
            except Exception as e:
                logger.warning(f"[FinancialResults] Master list failed for {label}: {e}")
                _emit_window(idx + 1, label)
                continue

            if master_df is None or master_df.empty:
                logger.warning(f"[FinancialResults] Empty master list for {label}")
                self._save_window_checkpoint((from_date, to_date, label), [])
                _emit_window(idx + 1, label)
                continue

            # Skip entries with invalid XBRL (URL ends in /xbrl/-)
            valid = master_df[
                ~master_df["xbrl"].str.endswith("/xbrl/-", na=True)
            ].copy()
            if self.symbols:
                valid = valid[valid["symbol"].astype(str).str.upper().isin(self.symbols)]
            logger.info(
                f"[FinancialResults] {label}: {len(master_df)} filings, "
                f"{len(valid)} with valid XBRL"
            )

            if valid.empty:
                self._save_window_checkpoint((from_date, to_date, label), [])
                _emit_window(idx + 1, label)
                continue

            rows = self._parse_xbrl_batch(valid, headers, label)
            all_rows.extend(rows)
            self._save_window_checkpoint((from_date, to_date, label), rows)
            logger.info(f"[FinancialResults] {label}: parsed {len(rows)} P&L records")
            _emit_window(idx + 1, label)

        if total_windows:
            _emit_window(total_windows, windows[-1][2])

        if self.recovery:
            self._save_recovery()

        return all_rows

    def _save_integrated_raw(self, rows: list[dict]) -> None:
        """Persist parsed integrated filing fields (P&L + balance sheet) for reuse."""
        if not rows:
            return
        raw = pd.DataFrame(rows)
        if INTEGRATED_RAW_PATH.exists():
            try:
                existing = pd.read_csv(INTEGRATED_RAW_PATH, low_memory=False)
                raw = pd.concat([existing, raw], ignore_index=True)
            except Exception:
                pass
        key = ["symbol", "date_end", "standalone_or_consolidated"]
        for col in key:
            if col not in raw.columns:
                raw[col] = ""
        raw["symbol"] = raw["symbol"].astype(str).str.upper().str.strip()
        raw["date_end"] = raw["date_end"].map(integrated.parse_date)
        raw = raw.sort_values(key + ["filing_date"], kind="mergesort")
        raw = raw.drop_duplicates(subset=key, keep="last").reset_index(drop=True)
        tmp = INTEGRATED_RAW_PATH.with_suffix(".tmp.csv")
        raw.to_csv(tmp, index=False)
        tmp.replace(INTEGRATED_RAW_PATH)
        logger.info("[FinancialResults] Integrated raw cache: %s rows -> %s", len(raw), INTEGRATED_RAW_PATH)

    def _fetch_master(self, from_date: str, to_date: str):
        """Fetch the official NSE results master with bounded identity encoding."""
        if self._nse_session is None:
            self._nse_session = create_session(RESULTS_ORIGIN)
        url = (
            f"{RESULTS_API}?index=equities&from_date={from_date}"
            f"&to_date={to_date}&period=Quarterly"
        )
        headers = {
            "Accept": "application/json,text/plain,*/*",
            "Accept-Encoding": "identity",
            "Referer": "https://www.nseindia.com/",
        }
        last_error = None
        for attempt in range(cfg.MAX_RETRIES):
            try:
                response = self._nse_session.get(url, headers=headers, timeout=cfg.API_TIMEOUT)
                response.raise_for_status()
                data = response.json()
                frame = pd.DataFrame(data)
                if not frame.empty:
                    frame.columns = [str(name).replace(" ", "") for name in frame.columns]
                xbrl_headers = {
                    "User-Agent": headers.get("User-Agent", "Mozilla/5.0"),
                    "Accept": "*/*",
                    "Accept-Encoding": "identity",
                    "Referer": "https://www.nseindia.com/",
                }
                return frame, xbrl_headers, _NS
            except (requests.RequestException, ValueError, json.JSONDecodeError) as exc:
                last_error = exc
                wait = cfg.RETRY_DELAY * (2 ** attempt)
                logger.warning(
                    "[FinancialResults] Master fetch attempt %s failed for %s: %s. Retrying in %.1fs",
                    attempt + 1, from_date, exc, wait,
                )
                if attempt + 1 < cfg.MAX_RETRIES:
                    time.sleep(wait)
        raise RuntimeError(f"NSE financial-results master unavailable: {last_error}")

    def _parse_xbrl_batch(self, df, headers, window_label):
        n_workers = min(cfg.MAX_CONCURRENCY, max(cfg.MIN_CONCURRENCY, len(df)))
        rows = []

        filing_dates = df["filingDate"].to_dict() if "filingDate" in df.columns else {}
        symbols_map  = df["symbol"].to_dict()     if "symbol"     in df.columns else {}

        def _fetch_one(idx, xbrl_url):
            try:
                content = _fetch_legacy_xbrl(xbrl_url, headers)
                if not content:
                    return None
                root = ET.fromstring(content)

                extracted = {"window_label": window_label}
                for our_key, xbrl_tag in _XBRL_FIELDS.items():
                    elem = root.find(f".//in-bse-fin:{xbrl_tag}", _NS)
                    extracted[our_key] = elem.text if elem is not None else None

                extracted["filing_date"] = _parse_filing_date(filing_dates.get(idx, ""))

                if not extracted.get("symbol") and idx in symbols_map:
                    extracted["symbol"] = symbols_map[idx]

                return extracted
            except Exception as e:
                logger.debug(f"[FinancialResults] XBRL parse failed {xbrl_url[:60]}: {e}")
                return None

        with ThreadPoolExecutor(max_workers=n_workers) as ex:
            future_map = {
                ex.submit(_fetch_one, idx, row["xbrl"]): row.get("symbol", str(idx))
                for idx, row in df.iterrows()
            }
            for fut in progress(
                as_completed(future_map),
                total=len(future_map),
                desc=f"XBRL {window_label}",
            ):
                sym = future_map[fut]
                try:
                    raw = fut.result()
                    if raw is None:
                        self.recovery.append({"symbol": sym, "reason": "xbrl_fetch_failed"})
                        continue
                    row = self._normalize_xbrl_row(raw)
                    if row:
                        rows.append(row)
                    else:
                        self.recovery.append({"symbol": sym, "reason": "xbrl_parse_empty"})
                except Exception as e:
                    self.recovery.append({"symbol": sym, "reason": str(e)[:120]})

        return rows

    def _normalize_xbrl_row(self, raw):
        sym = str(raw.get("symbol") or "").strip().upper()
        if not sym:
            return None

        date_start = str(raw.get("date_start") or "")[:10]
        date_end   = str(raw.get("date_end")   or "")[:10]
        if not date_end:
            return None

        def _to_cr(val):
            if val is None:
                return None
            try:
                return round(float(str(val).replace(",", "")) * _DEFAULT_SCALE, 4)
            except (ValueError, TypeError):
                return None

        def _to_float(val):
            if val is None:
                return None
            try:
                return float(str(val).replace(",", ""))
            except (ValueError, TypeError):
                return None

        return {
            "symbol":                     sym,
            "date_start":                 date_start,
            "date_end":                   date_end,
            "quarter_label":              str(raw.get("quarter_label") or ""),
            "window_label":               str(raw.get("window_label") or ""),
            "filing_date":                _parse_filing_date(raw.get("filing_date")),
            "revenue_cr":                 _to_cr(raw.get("revenue_raw")),
            "net_profit_cr":              _to_cr(raw.get("profit_raw")),
            "eps":                        _to_float(raw.get("eps")),
            "rounding":                   str(raw.get("rounding") or ""),
            "standalone_or_consolidated": str(raw.get("nature") or ""),
            "source":                     "nselib_xbrl",
        }

    @staticmethod
    def _deduplicate(df: pd.DataFrame) -> pd.DataFrame:
        """Deduplicate exact filing versions while retaining restatement candidates."""
        if df.empty:
            return df
        for column in _RECORD_KEY:
            if column not in df.columns:
                df[column] = ""
        return (
            df.fillna("")
            .sort_values(_RECORD_KEY, kind="mergesort")
            .drop_duplicates(subset=_RECORD_KEY, keep="last")
            .sort_values(["symbol", "date_end", "filing_date", "standalone_or_consolidated"], kind="mergesort")
            .reset_index(drop=True)
        )

    @staticmethod
    def _repair_filing_date(value, date_end: str) -> str:
        raw = str(value or "").strip()
        try:
            de_dt = pd.Timestamp(date_end)
        except Exception:
            return ""
        def _valid(candidate: datetime) -> str | None:
            if candidate.date() > de_dt.date():
                return candidate.date().isoformat()
            return None
        if raw:
            for fmt in (
                "%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d-%b-%Y", "%d-%b-%Y %H:%M",
                "%d-%b-%Y %H:%M:%S", "%d-%m-%Y",
            ):
                try:
                    parsed = datetime.strptime(raw, fmt)
                    good = _valid(parsed)
                    if good:
                        return good
                except (ValueError, TypeError):
                    continue
            match = re.match(r"^(\d{1,2})-([A-Za-z]{3})-(\d{3})$", raw)
            if match:
                day, mon, prefix = match.groups()
                for year in range(de_dt.year, de_dt.year + 3):
                    if not str(year).startswith(prefix):
                        continue
                    try:
                        parsed = datetime.strptime(f"{day}-{mon}-{year}", "%d-%b-%Y")
                    except (ValueError, TypeError):
                        continue
                    good = _valid(parsed)
                    if good:
                        return good
        # Last-resort deterministic estimate for fallback rows lacking a filing
        # timestamp (never equal to period end).
        return (de_dt + pd.Timedelta(days=45)).date().isoformat()

    @staticmethod
    def _normalize_dataset(df: pd.DataFrame) -> pd.DataFrame:
        """Normalize period labels/dates, basis series and filing timestamps.

        - derive date_start/window_label from period end
        - keep one canonical statement basis per symbol (Consolidated preferred)
        - dedupe on (symbol, date_end, basis), preferring official XBRL rows
        """
        cols = QR_STANDARD_COLUMNS + QR_EXTRA_COLUMNS
        if df is None or df.empty:
            return pd.DataFrame(columns=cols)
        out = df.copy()
        for col in cols:
            if col not in out.columns:
                out[col] = None
        out["symbol"] = out["symbol"].astype(str).str.strip().str.upper()
        out["date_end"] = out["date_end"].map(integrated.parse_date)
        out = out[out["date_end"] != ""].copy()
        if out.empty:
            return pd.DataFrame(columns=cols)
        out["date_start"] = out["date_end"].map(integrated.quarter_start_from_date_end)
        out["window_label"] = out["date_end"].map(integrated.quarter_label_from_date_end)
        out["filing_date"] = [
            FinancialResultsEngine._repair_filing_date(fd, de)
            for fd, de in zip(out.get("filing_date", [""] * len(out)), out["date_end"])
        ]

        def _basis(value) -> str:
            text = str(value or "").upper()
            if "CONSOL" in text:
                return "Consolidated"
            if "STAND" in text:
                return "Standalone"
            return "Standalone"

        out["standalone_or_consolidated"] = out["standalone_or_consolidated"].map(_basis)
        for num_col in ("revenue_cr", "net_profit_cr", "eps", "net_profit_attributable_cr", "shares_cr"):
            out[num_col] = pd.to_numeric(out[num_col], errors="coerce")
        out["net_profit_attributable_cr"] = out["net_profit_attributable_cr"].where(
            out["net_profit_attributable_cr"].notna(), out["net_profit_cr"]
        )

        priority = {"nse_integrated_xbrl": 3, "nselib_xbrl": 2, "yfinance_quarterly": 1}
        out["_src_priority"] = out["source"].map(lambda s: priority.get(str(s), 0))
        out = out.sort_values(
            ["symbol", "date_end", "standalone_or_consolidated", "_src_priority", "filing_date"],
            kind="mergesort",
        )
        out = out.drop_duplicates(
            subset=["symbol", "date_end", "standalone_or_consolidated"], keep="last"
        )

        canonical: dict[str, str] = {}
        for sym, grp in out.groupby("symbol", sort=False):
            latest_de = grp["date_end"].max()
            bases = set(grp.loc[grp["date_end"] == latest_de, "standalone_or_consolidated"])
            canonical[sym] = "Consolidated" if "Consolidated" in bases else (
                sorted(bases)[0] if bases else "Standalone"
            )
        out["_canonical_basis"] = out["symbol"].map(canonical)
        out = out[out["standalone_or_consolidated"] == out["_canonical_basis"]]
        out = out.drop(columns=["_src_priority", "_canonical_basis"])
        return out.sort_values(["symbol", "date_end"], kind="mergesort").reset_index(drop=True)[cols]

    def _canonical_basis_map(self, df: pd.DataFrame) -> dict[str, str]:
        if df.empty:
            return {}
        result: dict[str, str] = {}
        for sym, grp in df.groupby("symbol", sort=False):
            result[sym] = str(grp.sort_values("date_end").iloc[-1]["standalone_or_consolidated"] or "Consolidated")
        return result

    def _symbols_missing_recent(self, df: pd.DataFrame) -> list[str]:
        windows = integrated.generate_integrated_windows()
        if not windows:
            return []
        latest_qe = pd.Timestamp(windows[-1]["quarter_end"])
        # Latest four TTM quarters plus the year-ago quarter (for Q2FY27 YoY).
        # Normalise to month-end after subtracting months (Sep-30 - 3 months
        # can otherwise land on Dec-30 instead of Dec-31).
        expected = [
            (latest_qe - pd.DateOffset(months=3 * i) + pd.offsets.MonthEnd(0)).strftime("%Y-%m-%d")
            for i in range(4, -1, -1)
        ]
        eq_symbols = {s.strip().upper() for s in self._load_symbols()}
        present: dict[str, set[str]] = {}
        if not df.empty:
            for sym, grp in df.groupby("symbol", sort=False):
                present[str(sym).upper()] = set(grp["date_end"].astype(str))
        if self.symbols:
            candidates = sorted(self.symbols & eq_symbols)
            missing = [sym for sym in candidates if not set(expected).issubset(present.get(sym, set()))]
        else:
            missing = [sym for sym in sorted(eq_symbols) if latest_qe.strftime("%Y-%m-%d") not in present.get(sym, set())]
        cap = int(self.yfinance_cap or 0)
        if cap > 0:
            missing = missing[:cap]
        return missing

    # ------------------------------------------------------------------
    # Fallback: yfinance per-symbol
    # ------------------------------------------------------------------

    def _fetch_yfinance_all(self):
        symbols = self._load_symbols()
        if self.yfinance_cap and len(symbols) > self.yfinance_cap:
            logger.warning(
                f"[FinancialResults] yfinance cap: {self.yfinance_cap}/{len(symbols)} symbols."
            )
            symbols = symbols[: self.yfinance_cap]
        return self._fetch_yfinance_symbols(symbols)

    def _fetch_yfinance_symbols(self, symbols: list[str], basis_map: dict[str, str] | None = None) -> list:
        if not symbols:
            return []
        basis_map = basis_map or {}
        n_workers = min(cfg.MAX_CONCURRENCY, max(cfg.MIN_CONCURRENCY, len(symbols)))
        all_rows = []
        with ThreadPoolExecutor(max_workers=n_workers) as ex:
            futures = {
                ex.submit(self._fetch_yfinance_symbol, sym, basis_map.get(sym, "Consolidated")): sym
                for sym in symbols
            }
            for fut in progress(as_completed(futures), total=len(futures), desc="yfinance fetch"):
                sym = futures[fut]
                try:
                    rows = fut.result()
                    if rows:
                        all_rows.extend(rows)
                    else:
                        self.recovery.append({"symbol": sym, "reason": "no_yfinance_data"})
                except Exception as e:
                    self.recovery.append({"symbol": sym, "reason": str(e)})
        return all_rows

    def _fetch_yfinance_symbol(self, symbol, basis: str = "Consolidated"):
        try:
            import yfinance as yf

            ticker = yf.Ticker(f"{symbol}.NS")
            time.sleep(max(0.4, cfg.API_DELAY / cfg.MAX_CONCURRENCY))
            income = ticker.quarterly_income_stmt
            if income is None or income.empty:
                return []
            try:
                bs = ticker.quarterly_balance_sheet
            except Exception:
                bs = None

            def _first_row(frame, names):
                if frame is None or frame.empty:
                    return None
                for name in names:
                    if name in frame.index:
                        return frame.loc[name]
                return None

            revenue_row = _first_row(income, ["Total Revenue", "Operating Revenue"])
            profit_row = _first_row(income, ["Net Income", "Net Income Common Stockholders", "Net Income Continuous Operations"])
            attr_row = _first_row(income, ["Net Income Common Stockholders", "Net Income"])
            eps_row = _first_row(income, ["Basic EPS", "Diluted EPS", "Basic EPS From Continuing Operations"])

            shares_by_date: dict[str, float] = {}
            if bs is not None and not bs.empty:
                shares_row = _first_row(bs, ["Ordinary Shares Number", "Share Issued"])
                if shares_row is not None:
                    for col in bs.columns:
                        try:
                            val = float(shares_row.get(col))
                            if val == val and val > 0:
                                shares_by_date[pd.Timestamp(col).strftime("%Y-%m-%d")] = round(val / 1e7, 4)
                        except Exception:
                            continue
            latest_shares = None
            if shares_by_date:
                latest_shares = shares_by_date[max(shares_by_date)]

            def _nearest_shares(date_end: str) -> float | None:
                if date_end in shares_by_date:
                    return shares_by_date[date_end]
                if not shares_by_date:
                    return None
                dt = pd.Timestamp(date_end)
                candidates = [(abs((pd.Timestamp(d) - dt).days), v) for d, v in shares_by_date.items()]
                return sorted(candidates)[0][1] if candidates else latest_shares

            rows = []
            for col in list(income.columns)[:10]:
                try:
                    date_end = pd.Timestamp(col).strftime("%Y-%m-%d")
                except Exception:
                    continue
                if integrated.quarter_label_from_date_end(date_end) is None:
                    continue
                revenue_cr = None
                profit_cr = None
                attr_cr = None
                if revenue_row is not None:
                    try:
                        val = float(revenue_row.get(col))
                        revenue_cr = round(val / 1e7, 4) if val == val else None
                    except Exception:
                        revenue_cr = None
                if profit_row is not None:
                    try:
                        val = float(profit_row.get(col))
                        profit_cr = round(val / 1e7, 4) if val == val else None
                    except Exception:
                        profit_cr = None
                if attr_row is not None:
                    try:
                        val = float(attr_row.get(col))
                        attr_cr = round(val / 1e7, 4) if val == val else None
                    except Exception:
                        attr_cr = None
                if revenue_cr is None and profit_cr is None:
                    continue
                if attr_cr is None:
                    attr_cr = profit_cr
                eps = None
                if eps_row is not None:
                    try:
                        val = float(eps_row.get(col))
                        eps = round(val, 4) if val == val else None
                    except Exception:
                        eps = None
                shares_cr = _nearest_shares(date_end)
                if (eps is None or eps == 0) and shares_cr and attr_cr is not None:
                    eps = round(attr_cr / shares_cr, 4)
                filing_date = (pd.Timestamp(date_end) + pd.Timedelta(days=45)).date().isoformat()
                rows.append({
                    "symbol": symbol,
                    "date_start": integrated.quarter_start_from_date_end(date_end),
                    "date_end": date_end,
                    "quarter_label": "Quarterly",
                    "window_label": integrated.quarter_label_from_date_end(date_end),
                    "filing_date": filing_date,
                    "revenue_cr": revenue_cr,
                    "net_profit_cr": profit_cr,
                    "net_profit_attributable_cr": attr_cr,
                    "eps": eps,
                    "shares_cr": shares_cr,
                    "rounding": "",
                    "standalone_or_consolidated": basis,
                    "source": "yfinance_quarterly",
                })
            return rows
        except Exception as e:
            logger.debug(f"[FinancialResults] yfinance failed for {symbol}: {e}")
            return []

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _load_symbols(self):
        if not EQUITY_MASTER.exists():
            return []
        em = pd.read_csv(EQUITY_MASTER)
        series_col = next((c for c in ["series", "SERIES"] if c in em.columns), None)
        if series_col:
            em = em[em[series_col] == "EQ"]
        sym_col = next((c for c in ["symbol", "SYMBOL"] if c in em.columns), None)
        return em[sym_col].dropna().unique().tolist() if sym_col else []

    def _load_existing(self):
        if OUTPUT_PATH.exists():
            try:
                df = pd.read_csv(OUTPUT_PATH)
                return df if not df.empty else pd.DataFrame()
            except Exception:
                return pd.DataFrame()
        return pd.DataFrame()

    @staticmethod
    def _canonical_signature(df: pd.DataFrame) -> str:
        """Return a stable signature for logical normalized rows."""
        if df.empty:
            return ""
        normalized = df.copy().fillna("")
        columns = sorted(normalized.columns)
        normalized = normalized.loc[:, columns].astype(str)
        normalized = normalized.sort_values(columns, kind="mergesort").reset_index(drop=True)
        payload = normalized.to_csv(index=False, lineterminator="\n").encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def _save(self, df):
        tmp = OUTPUT_PATH.with_suffix(".tmp.csv")
        df.to_csv(tmp, index=False)
        shutil.move(str(tmp), str(OUTPUT_PATH))
        logger.info(f"[FinancialResults] Saved {len(df)} records -> {OUTPUT_PATH}")
        self._write_coverage_registry(df)

    @staticmethod
    def _write_coverage_registry(df: pd.DataFrame) -> None:
        """Write explicit fundamentals coverage registry (official/fallback/N/A)."""
        try:
            registry_path = RESULTS_DIR / "fundamentals_coverage_registry.csv"
            rows = []
            if df is not None and not df.empty:
                work = df.copy()
                work["symbol"] = work["symbol"].astype(str).str.strip().str.upper()
                work["date_end"] = work["date_end"].astype(str).str[:10]
                work["source"] = work["source"].astype(str)
                for sym, grp in work.groupby("symbol", sort=True):
                    grp = grp.sort_values("date_end", kind="mergesort")
                    latest = grp.iloc[-1]
                    is_fb = str(latest.get("source", "")).lower().startswith("yfinance")
                    fb_count = int(grp["source"].str.lower().str.startswith("yfinance").sum())
                    rows.append({
                        "symbol": sym,
                        "status": "COVERED_FALLBACK" if is_fb else "COVERED_OFFICIAL",
                        "latest_period_end": str(latest.get("date_end", ""))[:10],
                        "window_label": str(latest.get("window_label", "") or ""),
                        "canonical_basis": str(latest.get("standalone_or_consolidated", "") or ""),
                        "latest_source": str(latest.get("source", "") or ""),
                        "fallback_rows": fb_count,
                        "note": (
                            "Bounded yfinance fallback used (symbol absent/incomplete in NSE feed)"
                            if is_fb else ""
                        ),
                    })
            for sym, meta in OUT_OF_SCOPE_FUNDAMENTALS.items():
                rows.append({
                    "symbol": sym,
                    "status": "OUT_OF_SCOPE_N/A",
                    "latest_period_end": "",
                    "window_label": "",
                    "canonical_basis": "",
                    "latest_source": "",
                    "fallback_rows": 0,
                    "note": meta,
                })
            if not rows:
                return
            out = pd.DataFrame(rows).sort_values("symbol").reset_index(drop=True)
            tmp = registry_path.with_suffix(".tmp.csv")
            out.to_csv(tmp, index=False)
            shutil.move(str(tmp), str(registry_path))
        except Exception as exc:
            logger.warning("[FinancialResults] coverage registry write failed: %s", exc)

    def _save_recovery(self):
        if not self.recovery:
            return
        recovery_df = pd.DataFrame(self.recovery)
        existing_rq = (
            pd.read_csv(RECOVERY_QUEUE) if RECOVERY_QUEUE.exists() else pd.DataFrame()
        )
        combined = (
            pd.concat([existing_rq, recovery_df], ignore_index=True).drop_duplicates()
        )
        tmp = RECOVERY_QUEUE.with_suffix(".tmp.csv")
        combined.to_csv(tmp, index=False)
        shutil.move(str(tmp), str(RECOVERY_QUEUE))
        logger.warning(
            f"[FinancialResults] {len(self.recovery)} failed entries -> {RECOVERY_QUEUE}"
        )


if __name__ == "__main__":
    import argparse as _ap
    _parser = _ap.ArgumentParser(description="Financial Results Engine -- Phase 15A")
    _parser.add_argument("--windows", type=int, default=None,
                         help="Fetch N most recent filing windows (default: 2)")
    _parser.add_argument("--backfill", action="store_true",
                         help="Fetch ALL quarters from Q1FY18 to present (incremental)")
    _parser.add_argument("--full", action="store_true",
                         help="Alias for --backfill (backwards compat)")
    _parser.add_argument("--symbols-file", type=Path, default=None,
                         help="Optional CSV file with a symbol column (targeted rebuild)")
    _parser.add_argument("--symbols", default=None,
                         help="Optional comma-separated symbols (targeted rebuild)")
    _parser.add_argument("--no-yfinance", action="store_true",
                         help="Disable bounded yfinance fallback for symbols missing from NSE XBRL")
    _args = _parser.parse_args()

    backfill  = _args.backfill or _args.full
    n_windows = _args.windows
    if not backfill and n_windows is None:
        n_windows = 2   # default: 2 most recent quarters

    target_symbols = None
    if _args.symbols_file:
        target_symbols = set(
            pd.read_csv(_args.symbols_file)["symbol"].astype(str).str.strip().str.upper()
        )
    elif _args.symbols:
        target_symbols = {part.strip().upper() for part in _args.symbols.split(",") if part.strip()}

    engine = FinancialResultsEngine(
        max_windows=n_windows,
        backfill=backfill,
        use_yfinance=not _args.no_yfinance,
        yfinance_cap=YFINANCE_BATCH_CAP,
        symbols=target_symbols,
    )
    success = engine.run()
    if OUTPUT_PATH.exists():
        df = pd.read_csv(OUTPUT_PATH)
        n_sym = df["symbol"].nunique()
        print(f"Results: {len(df)} records, {n_sym} symbols")
        if not df.empty:
            print(
                df[["symbol", "date_end", "revenue_cr", "net_profit_cr", "eps", "source"]]
                .head(10)
                .to_string()
            )
    else:
        print("No results fetched. NSE XBRL endpoint may be temporarily unavailable.")
        print("Retry: py -3.11 engines/fundamentals/financial_results_engine.py --full")
