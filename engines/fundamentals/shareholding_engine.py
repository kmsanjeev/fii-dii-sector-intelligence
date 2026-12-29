"""Shareholding Engine -- Phase 15C (FIX-14 hardened)

Fetches quarterly shareholding patterns from the official NSE corporate
share-holdings master and parses the attached XBRL files.

Data availability:
  NSE API has SHP data from ~FY2009 onwards.  Since FY27 the API date range
  filters by submission date; filing-season windows therefore map a quarter
  label to the following quarter's submission window (e.g. Q1FY27 results are
  filed Jul-Sep 2026 and Q2FY27 results Oct-Dec 2026).

Primary source:
  NSE API: /api/corporate-share-holdings-master
  NSE XBRL: nsearchives.nseindia.com/corporate/xbrl/SHP_*.xml

Category mapping (aligned to NSE/Screener presentation):
  promoter_pct  = ShareholdingOfPromoterAndPromoterGroup
  fii_pct       = InstitutionsForeign - OverseasDepositories
  dii_pct       = InstitutionsDomestic - SovereignWealthFundsDomestic
  public_pct    = NonInstitutions + OverseasDepositories
  A filing is rejected if category values are out of range or the top-level
  category sum does not reconcile to ~100%.

Fallback:
  Screener.in HTML parsing only for symbols absent from the official feed
  (e.g. uncovered filings); such rows are explicitly labelled source=screener.

Outputs:
  data/NSE/shareholding/quarterly_shp.csv
  data/NSE/equity_master/company_fundamentals_master.csv (latest fii/dii/promoter)
"""
from __future__ import annotations

import argparse
import calendar
import hashlib
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pandas as pd
import requests
import xml.etree.ElementTree as ET
from bs4 import BeautifulSoup

from engines.common import config as cfg
from engines.common.logger import get_logger
from engines.common.nse_client import create_session
from engines.common.progress import progress
from engines.common.run_progress import emit_progress
from engines.fundamentals.integrated_filings import (
    parse_date,
    quarter_label_from_date_end,
)

logger = get_logger(__name__)

SHAREHOLDING_DIR = cfg.NSE_DIR / "shareholding"
SHP_CSV          = SHAREHOLDING_DIR / "quarterly_shp.csv"
FUNDAMENTALS_CSV = cfg.NSE_DIR / "equity_master" / "company_fundamentals_master.csv"
EQUITY_MASTER    = cfg.NSE_DIR / "equity_master" / "equity_master.csv"
RECOVERY_QUEUE   = cfg.NSE_DIR / "recovery_queue.csv"
SHP_XML_CACHE    = cfg.NSE_DIR / "nsecache" / "xbrl_shp"

SHP_API    = "https://www.nseindia.com/api/corporate-share-holdings-master"
SHP_ORIGIN = "https://www.nseindia.com/companies-listing/corporate-filings-shareholding-pattern"
MIN_SYMBOLS_PER_WINDOW = 50
_SHP_PCT_TAG = "ShareholdingAsAPercentageOfTotalNumberOfShares"
_SCRN_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "identity",
}
_XML_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "*/*",
    "Accept-Encoding": "identity",
}
OUTPUT_COLUMNS = [
    "symbol", "quarter_end_date", "submission_date", "window_label",
    "promoter_pct", "fii_pct", "dii_pct", "public_pct", "source",
]


def _fy_quarter_end(label: str) -> date | None:
    """Map Q1FY27 -> 2026-06-30, Q4FY25 -> 2025-03-31 etc."""
    m = re.match(r"^Q([1-4])FY(\d{2,4})$", str(label or "").strip().upper())
    if not m:
        return None
    q = int(m.group(1))
    fy = int(m.group(2))
    if fy < 100:
        fy += 2000
    year = fy - 1
    if q == 1:
        return date(year, 6, 30)
    if q == 2:
        return date(year, 9, 30)
    if q == 3:
        return date(year, 12, 31)
    return date(fy, 3, 31)


def _format_ddmmyyyy(value: date) -> str:
    return value.strftime("%d-%b-%Y").upper()


def _parse_any_date(value) -> date | None:
    iso = parse_date(value)
    if iso:
        try:
            return date.fromisoformat(iso)
        except ValueError:
            return None
    return None


def _generate_all_windows() -> list[tuple[str, str, str]]:
    """Generate filing-season submission windows from FY09 to today.

    A window is the period during which results for the previous quarter are
    filed:
      Q1FY(fy) -> filed Jul-Sep of cal year (fy-1)
      Q2FY(fy) -> filed Oct-Dec of cal year (fy-1)
      Q3FY(fy) -> filed Jan-Mar of cal year (fy)
      Q4FY(fy) -> filed Apr-Jun of cal year (fy)
    The current ongoing window is clamped to today.
    """
    windows: list[tuple[str, str, str]] = []
    today = datetime.now(timezone.utc).date()
    for fy in range(9, 100):
        year = 2000 + fy - 1
        specs = [
            (f"Q1FY{fy:02d}", date(year, 7, 1), date(year, 9, 30)),
            (f"Q2FY{fy:02d}", date(year, 10, 1), date(year, 12, 31)),
            (f"Q3FY{fy:02d}", date(year + 1, 1, 1), date(year + 1, 3, 31)),
            (f"Q4FY{fy:02d}", date(year + 1, 4, 1), date(year + 1, 6, 30)),
        ]
        for label, start, end in specs:
            if start > today:
                return windows
            eff_end = min(end, today)
            windows.append((
                start.strftime("%d-%m-%Y"),
                eff_end.strftime("%d-%m-%Y"),
                label,
            ))
    return windows


def _recent_windows(count: int = 2) -> list[tuple[str, str, str]]:
    windows = _generate_all_windows()
    return list(reversed(windows[-max(1, count):]))


def _filing_window_end(label: str) -> date | None:
    """Return the scheduled filing-season end for a quarter label.

    Filing closes three months after the quarter end (Q1 -> Sep 30, Q2 ->
    Dec 31, Q3 -> Mar 31, Q4 -> Jun 30). Returns None for malformed labels.
    """
    quarter_end = _fy_quarter_end(label)
    if quarter_end is None:
        return None
    month_index = quarter_end.month + 3
    year = quarter_end.year + (month_index - 1) // 12
    month = (month_index - 1) % 12 + 1
    return date(year, month, calendar.monthrange(year, month)[1])


def _window_is_open(label: str, today: date | None = None) -> bool:
    end = _filing_window_end(label)
    if end is None:
        return False
    return (today or datetime.now(timezone.utc).date()) <= end


def _select_recent_pending(
    recent: list[tuple[str, str, str]],
    done_labels: set[str],
    *,
    today: date | None = None,
    refresh: bool = False,
    targeted: bool = False,
) -> list[tuple[str, str, str]]:
    """Pick which recent windows actually need fetching.

    Historical windows already present in quarterly_shp.csv are skipped unless
    the caller asks for an explicit refresh/targeted rebuild. The currently
    open filing window is always refreshed so new filings keep arriving daily.
    """
    if refresh or targeted:
        return list(recent)
    return [
        window
        for window in recent
        if window[2] not in done_labels or _window_is_open(window[2], today)
    ]


# Kept as a compatibility reference for any older importer.
RECENT_WINDOWS = _recent_windows(4)


def _is_null_xbrl(xbrl_url) -> bool:
    if not xbrl_url:
        return True
    s = str(xbrl_url).strip()
    return s in ("null", "None", "", "-") or s.endswith("/xbrl/null") or s.endswith("/xbrl/-")


def _norm_pct(value) -> float | None:
    if value is None:
        return None
    try:
        val = float(str(value).replace(",", "").replace("%", ""))
        return None if pd.isna(val) else val
    except (TypeError, ValueError):
        return None


def _fetch_xbrl_cached(url: str, cache_dir: Path = SHP_XML_CACHE) -> bytes | None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"{hashlib.sha1(url.encode()).hexdigest()[:20]}.xml"
    if target.exists() and target.stat().st_size > 100:
        cached = target.read_bytes()
        if cached.lstrip().startswith(b"<"):
            return cached
        logger.warning("[ShareholdingEngine] Discarding corrupt XBRL cache %s", target.name)
        try:
            target.unlink()
        except OSError:
            pass
    for attempt in range(cfg.MAX_RETRIES):
        try:
            resp = requests.get(url, headers=_XML_HEADERS, timeout=max(cfg.API_TIMEOUT, 45))
            if resp.status_code == 200 and len(resp.content) > 100 and resp.content.lstrip().startswith(b"<"):
                tmp = target.with_suffix(".tmp")
                tmp.write_bytes(resp.content)
                tmp.replace(target)
                return resp.content
            if resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(cfg.RETRY_DELAY * (1 + attempt))
                continue
            return None
        except requests.RequestException as exc:
            logger.debug("[ShareholdingEngine] XBRL fetch attempt %s failed: %s", attempt + 1, exc)
            if attempt + 1 < cfg.MAX_RETRIES:
                time.sleep(cfg.RETRY_DELAY * (1 + attempt))
    return None


def parse_shp_xbrl(xml_bytes: bytes) -> dict:
    """Parse SHP XBRL percentage facts into Screener-aligned categories.

    Returns a dict of percentages (or None fields when categories are missing).
    The parser is intentionally context-explicit and validates category sums.
    """
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return {"invalid": True, "reason": "xml_parse_error"}

    raw_facts: dict[str, float] = {}
    for elem in root.iter():
        if elem.tag.split("}")[-1] != _SHP_PCT_TAG:
            continue
        ctx = elem.get("contextRef") or ""
        txt = (elem.text or "").strip()
        if not ctx or not txt:
            continue
        # Only top-level / current-period contexts end with I or _ContextI.
        if not re.search(r"(?:_Context)?I$", ctx):
            continue
        try:
            raw_facts[ctx] = float(txt)
        except ValueError:
            continue

    def pick(*names: str) -> float | None:
        for name in names:
            for suffix in ("_ContextI", "I"):
                val = raw_facts.get(f"{name}{suffix}")
                if val is not None:
                    return val
        return None

    promoter_raw = pick("ShareholdingOfPromoterAndPromoterGroup")
    dii_raw = pick("InstitutionsDomestic")
    fii_raw = pick("InstitutionsForeign")
    public_total_raw = pick("PublicShareholding")
    noninst_raw = pick("NonInstitutions")
    overseas_raw = pick("OverseasDepositories")
    swf_raw = pick("SovereignWealthFundsDomestic")
    govt_raw = pick("Governments")
    employee_raw = pick("EmployeeBenefitsTrusts")
    pattern_raw = pick("ShareholdingPattern")

    present = [v for v in (promoter_raw, dii_raw, fii_raw, public_total_raw, noninst_raw, overseas_raw, swf_raw, govt_raw, employee_raw, pattern_raw) if v is not None]
    if not present:
        return {"invalid": True, "reason": "no_percentage_facts"}
    scale = 100.0 if max(present) <= 1.5 else 1.0

    # Companies with no promoter (e.g. professionally managed / MNC subsidiaries)
    # omit the promoter tag; PublicShareholding then equals (near) 100%.
    if promoter_raw is None and public_total_raw is not None:
        promoter_raw = 0.0
    promoter = promoter_raw * scale if promoter_raw is not None else None
    dii_total = dii_raw * scale if dii_raw is not None else None
    fii_total = fii_raw * scale if fii_raw is not None else None
    public_total = public_total_raw * scale if public_total_raw is not None else None
    noninst = noninst_raw * scale if noninst_raw is not None else None
    overseas = overseas_raw * scale if overseas_raw is not None else 0.0
    swf = swf_raw * scale if swf_raw is not None else 0.0
    govt = govt_raw * scale if govt_raw is not None else 0.0
    employee = employee_raw * scale if employee_raw is not None else 0.0

    # Missing sub-category tags generally represent zero holdings; derive
    # NonInstitutions from the public block when needed.
    if dii_total is None and public_total is not None:
        dii_total = 0.0
    if fii_total is None and public_total is not None:
        fii_total = 0.0
    if noninst is None and public_total is not None and fii_total is not None and dii_total is not None:
        noninst = public_total - fii_total - dii_total - govt - employee
        if noninst < 0:
            noninst = 0.0

    fii = (fii_total - overseas) if fii_total is not None else None
    dii = (dii_total - swf) if dii_total is not None else None
    if noninst is not None:
        public = noninst + overseas
    elif public_total is not None and fii_total is not None and dii_total is not None:
        public = public_total - (fii_total - overseas) - (dii_total - swf) - govt - employee
    else:
        public = None

    vals = [promoter, fii, dii, public]
    if any(v is None for v in vals):
        return {"invalid": True, "reason": "missing_category"}
    if any(v < -0.05 or v > 100.5 for v in vals):
        return {"invalid": True, "reason": "category_out_of_range"}

    # Reconcile top-level SHP categories to ~100% when present.
    if pattern_raw is not None and not (98.5 <= pattern_raw * scale <= 101.5):
        return {"invalid": True, "reason": f"shareholding_pattern={pattern_raw * scale:.2f}"}
    if promoter_raw is not None and public_total_raw is not None:
        base = (promoter_raw + public_total_raw) * scale
        candidates = [base]
        if employee_raw is not None:
            candidates.append(base + employee * 1.0)
        if pattern_raw is None and not any(98.5 <= c <= 101.5 for c in candidates):
            return {"invalid": True, "reason": f"promoter_plus_public_sum={base:.2f}"}

    # Sub-category reconciliation against PublicShareholding (institutions,
    # government and non-institutions make up the public block).
    if public_total is not None and fii_total is not None and dii_total is not None and noninst is not None:
        sub_sum = fii_total + dii_total + govt + noninst
        # NonInstitutions already includes other non-institution holders;
        # employee trusts may be reported inside or outside PublicShareholding.
        if abs(sub_sum - public_total) > 2.0:
            if abs((sub_sum + employee) - public_total) > 2.0:
                return {"invalid": True, "reason": f"public_block_mismatch={sub_sum:.2f}"}

    concise = round(promoter + fii + dii + public, 2)
    if concise > 101.5 or concise < 40.0:
        return {"invalid": True, "reason": f"category_sum={concise:.2f}"}

    return {
        "promoter_pct": round(promoter, 2),
        "fii_pct": round(fii, 2),
        "dii_pct": round(dii, 2),
        "public_pct": round(public, 2),
        "invalid": False,
        "reason": "",
    }


def _parse_screener_shareholding_html(html: str) -> list[dict]:
    """Parse Screener's quarterly shareholding table into row dicts."""
    soup = BeautifulSoup(html, "lxml")
    sec = soup.select_one("section#shareholding")
    if not sec:
        return []
    tables = sec.select("table")
    if not tables:
        return []
    table = max(tables, key=lambda t: len(t.select("tr")[0].find_all(["th", "td"])) if t.select("tr") else 0)
    trs = table.select("tr")
    if not trs:
        return []
    header = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)) for c in trs[0].find_all(["th", "td"])]
    periods = []
    for idx, cell in enumerate(header):
        m = re.match(r"^([A-Za-z]{3})\s+(\d{4})$", cell.strip())
        if m:
            try:
                qdate = (pd.Timestamp(f"{m.group(1)} 1 {m.group(2)}") + pd.offsets.MonthEnd(0)).date()
            except Exception:
                continue
            periods.append((idx, qdate, quarter_label_from_date_end(qdate)))
    if not periods:
        return []
    rows_by_label: dict[str, dict[int, float]] = {}
    for tr in trs[1:]:
        cells = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)) for c in tr.find_all(["th", "td"])]
        if not cells:
            continue
        name = cells[0].replace("+", "").strip().lower()
        key = None
        if name.startswith("promoter"):
            key = "promoter_pct"
        elif name.startswith("fii"):
            key = "fii_pct"
        elif name.startswith("dii"):
            key = "dii_pct"
        elif name.startswith("public"):
            key = "public_pct"
        if not key:
            continue
        vals = {}
        for idx, _, _ in periods:
            if idx < len(cells):
                val = _norm_pct(cells[idx])
                if val is not None:
                    vals[idx] = val
        rows_by_label[key] = vals
    out = []
    for idx, qdate, label in periods:
        promoter = rows_by_label.get("promoter_pct", {}).get(idx, 0.0)
        fii = rows_by_label.get("fii_pct", {}).get(idx)
        dii = rows_by_label.get("dii_pct", {}).get(idx)
        public = rows_by_label.get("public_pct", {}).get(idx)
        if fii is None or dii is None or public is None:
            continue
        out.append({
            "symbol": None,
            "quarter_end_date": _format_ddmmyyyy(qdate),
            "submission_date": "",
            "window_label": label,
            "promoter_pct": promoter,
            "fii_pct": fii,
            "dii_pct": dii,
            "public_pct": public,
            "source": "screener",
        })
    return out


class ShareholdingEngine:
    def __init__(
        self,
        windows: int = 2,
        backfill: bool = False,
        use_screener_fallback: bool = True,
        from_quarter: str | None = None,
        symbols: set[str] | None = None,
        screener_cache_dir: Path | None = None,
        refresh: bool = False,
    ):
        self.windows = max(1, int(windows))
        self.backfill = backfill
        self.use_screener_fallback = use_screener_fallback
        self.from_quarter = from_quarter
        self.symbols = {s.strip().upper() for s in symbols} if symbols else None
        self.screener_cache_dir = Path(screener_cache_dir) if screener_cache_dir else None
        self.refresh = refresh
        SHAREHOLDING_DIR.mkdir(parents=True, exist_ok=True)

    def run(self) -> bool:
        if not EQUITY_MASTER.exists():
            logger.error("[ShareholdingEngine] equity_master.csv not found")
            return False
        em = pd.read_csv(EQUITY_MASTER)
        eq_symbols = set(em[em["SERIES"] == "EQ"]["SYMBOL"].astype(str).str.strip().str.upper())
        if len(eq_symbols) < 1800:
            logger.error(f"[ShareholdingEngine] Universe too small: {len(eq_symbols)}")
            return False
        target_symbols = (self.symbols & eq_symbols) if self.symbols else None
        logger.info("[ShareholdingEngine] EQ universe: %s symbols (target=%s)", len(eq_symbols), len(target_symbols) if target_symbols else "all")

        existing = pd.read_csv(SHP_CSV, low_memory=False) if SHP_CSV.exists() else pd.DataFrame(columns=OUTPUT_COLUMNS)
        existing = self._normalize_existing(existing)

        if self.backfill:
            candidate_windows = list(reversed(_generate_all_windows()))  # newest first
            if self.from_quarter:
                labels = [lbl for _, _, lbl in candidate_windows]
                if self.from_quarter in labels:
                    candidate_windows = candidate_windows[: labels.index(self.from_quarter) + 1]
            if self.refresh:
                pending = candidate_windows
            else:
                done_labels = set(existing["window_label"].dropna().unique()) if not existing.empty else set()
                pending = [w for w in candidate_windows if w[2] not in done_labels]
        else:
            recent = _recent_windows(self.windows)
            done_labels = set(existing["window_label"].dropna().unique()) if not existing.empty else set()
            pending = _select_recent_pending(
                recent,
                done_labels,
                refresh=self.refresh,
                targeted=self.symbols is not None,
            )
            skipped = [window[2] for window in recent if window not in pending]
            if skipped:
                logger.info(
                    "[ShareholdingEngine] Skipping %s already-complete recent windows: %s",
                    len(skipped),
                    ", ".join(skipped),
                )
            if not pending:
                logger.info("[ShareholdingEngine] No pending windows selected")
                return True

        phase_label = "Full backfill: quarterly windows" if self.backfill else "Recent quarterly windows"
        total_pending = len(pending)

        def _emit_quarter(done: int, label: str) -> None:
            emit_progress(
                phase=phase_label, phase_index=1, phases_total=1,
                done=done, total=total_pending, unit="quarter",
                label=label, detail=f"{total_pending} pending quarters",
            )

        accumulated = existing.copy()
        recovery: list[dict] = []
        windows_done = 0
        covered_targets: dict[str, set[str]] = {}

        for idx, (from_date, to_date, label) in enumerate(pending):
            _emit_quarter(idx, label)
            expected_qe = _fy_quarter_end(label)
            logger.info("[ShareholdingEngine] Fetching master for %s (%s to %s)", label, from_date, to_date)
            master = self._fetch_master(from_date, to_date)
            if master is None or master.empty:
                logger.warning("[ShareholdingEngine] No master data for %s — skipping", label)
                _emit_quarter(idx + 1, label)
                continue
            if "symbol" not in master.columns:
                logger.warning("[ShareholdingEngine] Master missing symbol column for %s", label)
                _emit_quarter(idx + 1, label)
                continue
            master["symbol"] = master["symbol"].astype(str).str.strip().str.upper()
            master_eq = master[master["symbol"].isin(eq_symbols)].copy()
            if len(master_eq) < MIN_SYMBOLS_PER_WINDOW:
                logger.warning("[ShareholdingEngine] %s: only %s EQ records (< %s) — skipping", label, len(master_eq), MIN_SYMBOLS_PER_WINDOW)
                _emit_quarter(idx + 1, label)
                continue

            # Keep the filing for the quarter represented by this window.
            if expected_qe is not None and "date" in master_eq.columns:
                master_eq["_qd"] = master_eq["date"].map(parse_date)
                filtered = master_eq[master_eq["_qd"] == expected_qe.isoformat()].copy()
                if len(filtered) >= MIN_SYMBOLS_PER_WINDOW:
                    master_eq = filtered
                else:
                    logger.warning("[ShareholdingEngine] %s: expected quarter %s only %s rows; keeping dated rows", label, expected_qe, len(filtered))
            if "submissionDate" in master_eq.columns:
                master_eq["_sub_sort"] = master_eq["submissionDate"].map(parse_date)
                master_eq = master_eq.sort_values(["_sub_sort", "symbol"], kind="mergesort").drop_duplicates("symbol", keep="last")
            parse_master = master_eq
            if target_symbols is not None:
                parse_master = master_eq[master_eq["symbol"].isin(target_symbols)]
            logger.info("[ShareholdingEngine] %s: %s EQ filings, parsing %s", label, len(master_eq), len(parse_master))

            rows = self._parse_xbrl_batch(parse_master, label)
            for row in rows:
                if row.get("fii_pct") is not None:
                    sym = row["symbol"]
                    covered_targets.setdefault(sym, set()).add(label)

            # Screener fallback when XBRL parsing failed for a row in the master.
            if self.use_screener_fallback and rows:
                missing_syms = [r["symbol"] for r in rows if r.get("fii_pct") is None]
                if missing_syms:
                    logger.info("[ShareholdingEngine] Screener fallback for %s XBRL failures", len(missing_syms))
                    fallback_map = {f["symbol"]: f for f in self._fetch_screener_batch(missing_syms, expected_qe=expected_qe) if f.get("symbol")}
                    for r in rows:
                        if r.get("fii_pct") is None and r["symbol"] in fallback_map:
                            fb = fallback_map[r["symbol"]]
                            digest = dict(fb)
                            digest["symbol"] = r["symbol"]
                            r.update(digest)
                            if r.get("fii_pct") is None:
                                recovery.append({"symbol": r["symbol"], "window_label": label, "reason": "xbrl_and_screener_failed"})

            df_window = self._validate_window(pd.DataFrame(rows), label)
            if df_window is not None and not df_window.empty:
                accumulated = pd.concat([accumulated, df_window], ignore_index=True)
                accumulated = self._dedupe_accumulated(accumulated)
                self._save_csv(accumulated[OUTPUT_COLUMNS], SHP_CSV)
                windows_done += 1
                logger.info("[ShareholdingEngine] %s: %s rows — total %s rows saved", label, len(df_window), len(accumulated))
            _emit_quarter(idx + 1, label)

        _emit_quarter(total_pending, pending[-1][2])

        if accumulated.empty:
            logger.error("[ShareholdingEngine] No data fetched across any window")
            return False

        # Targeted/uncovered symbols absent from the official feed (e.g. MCX):
        # fill missing recent quarters from Screener's public SHP table.
        if self.use_screener_fallback and target_symbols is not None and not self.backfill:
            latest_label = pending[0][2]
            latest_qe = _fy_quarter_end(latest_label)
            latest_rows = accumulated[accumulated["window_label"] == latest_label]
            present = set(
                latest_rows.loc[
                    latest_rows["fii_pct"].notna()
                    & latest_rows["dii_pct"].notna()
                    & latest_rows["public_pct"].notna(),
                    "symbol",
                ].astype(str).str.upper()
            )
            uncovered = sorted(sym for sym in target_symbols if sym not in present)
            if uncovered:
                logger.info("[ShareholdingEngine] Screener fallback for %s symbols absent from official master", len(uncovered))
                extra_rows = []
                for sym in uncovered:
                    fetched = self._fetch_screener_quarters(sym)
                    if not fetched:
                        recovery.append({"symbol": sym, "window_label": latest_label, "reason": "absent_official_and_screener_failed"})
                        continue
                    for row in fetched:
                        qd = _parse_any_date(row.get("quarter_end_date"))
                        if not qd:
                            continue
                        # Keep recent history (last 8 quarters) for holding trends.
                        if latest_qe and qd > latest_qe:
                            continue
                        if latest_qe and (latest_qe - qd).days > 800:
                            continue
                        row = dict(row)
                        row["symbol"] = sym
                        extra_rows.append(row)
                if extra_rows:
                    accumulated = pd.concat([accumulated, pd.DataFrame(extra_rows)], ignore_index=True)
                    accumulated = self._dedupe_accumulated(accumulated)
                    self._save_csv(accumulated[OUTPUT_COLUMNS], SHP_CSV)

        accumulated = self._normalize_existing(accumulated)
        accumulated = self._dedupe_accumulated(accumulated)
        self._save_csv(accumulated[OUTPUT_COLUMNS], SHP_CSV)
        self._update_fundamentals(accumulated)

        if recovery:
            self._append_recovery(recovery)
            logger.warning("[ShareholdingEngine] %s symbols in recovery queue", len(recovery))

        logger.info("[ShareholdingEngine] Complete: %s windows, %s rows, %s symbols", windows_done, len(accumulated), accumulated["symbol"].nunique())
        return True

    def _fetch_master(self, from_date: str, to_date: str) -> Optional[pd.DataFrame]:
        session = create_session(SHP_ORIGIN)
        url = f"{SHP_API}?index=equities&from_date={from_date}&to_date={to_date}"
        headers = {
            "Accept": "application/json,text/plain,*/*",
            "Accept-Encoding": "identity",
            "Referer": SHP_ORIGIN,
        }
        for attempt in range(cfg.MAX_RETRIES):
            try:
                resp = session.get(url, headers=headers, timeout=max(cfg.API_TIMEOUT, 35))
                if resp.status_code != 200:
                    raise ValueError(f"HTTP {resp.status_code}")
                data = resp.json()
                if not data:
                    return None
                df = pd.DataFrame(data)
                df = df.rename(columns={
                    "pr_and_prgrp": "promoter_master_pct",
                    "public_val": "public_master_pct",
                })
                if "promoter_master_pct" in df.columns:
                    df["promoter_master_pct"] = pd.to_numeric(df["promoter_master_pct"], errors="coerce")
                if "public_master_pct" in df.columns:
                    df["public_master_pct"] = pd.to_numeric(df["public_master_pct"], errors="coerce")
                time.sleep(cfg.API_DELAY)
                return df
            except Exception as e:
                wait = cfg.RETRY_DELAY * (2 ** attempt)
                logger.warning("[ShareholdingEngine] Master fetch attempt %s failed: %s. Retrying in %ss", attempt + 1, e, wait)
                time.sleep(wait)
        return None

    def _parse_xbrl_batch(self, master: pd.DataFrame, window_label: str) -> list:
        if master is None or master.empty:
            return []
        expected_qe = _fy_quarter_end(window_label)

        def _parse_one(row: dict) -> dict:
            symbol = str(row.get("symbol") or "").strip().upper()
            if not symbol:
                return {}
            quarter_end = _parse_any_date(row.get("date")) or expected_qe
            if quarter_end is None or quarter_end.month not in (3, 6, 9, 12):
                return {}
            q_end = pd.Timestamp(quarter_end)
            if q_end.day < 28:
                quarter_end = _fy_quarter_end(quarter_label_from_date_end(quarter_end))
                if quarter_end is None:
                    return {}
            submission = _parse_any_date(row.get("submissionDate"))
            base = {
                "symbol": symbol,
                "quarter_end_date": _format_ddmmyyyy(quarter_end),
                "submission_date": _format_ddmmyyyy(submission) if submission else "",
                "window_label": quarter_label_from_date_end(quarter_end) or window_label,
                "promoter_pct": _norm_pct(row.get("promoter_master_pct")),
                "fii_pct": None,
                "dii_pct": None,
                "public_pct": None,
                "source": "nse_xbrl",
            }
            xbrl_url = row.get("xbrl")
            if _is_null_xbrl(xbrl_url):
                base["source"] = "master_only"
                return base
            content = _fetch_xbrl_cached(str(xbrl_url))
            if not content:
                base["source"] = "nse_xbrl_fetch_failed"
                return base
            parsed = parse_shp_xbrl(content)
            if parsed.get("invalid"):
                logger.debug("[ShareholdingEngine] Rejected SHP XBRL for %s: %s", symbol, parsed.get("reason"))
                base["source"] = f"nse_xbrl_rejected:{parsed.get('reason')}"
                return base
            base["promoter_pct"] = parsed["promoter_pct"]
            base["fii_pct"] = parsed["fii_pct"]
            base["dii_pct"] = parsed["dii_pct"]
            base["public_pct"] = parsed["public_pct"]
            return base

        records = master.to_dict("records")
        n_workers = min(cfg.MAX_CONCURRENCY, max(1, len(records)))
        results: list = [None] * len(records)
        with ThreadPoolExecutor(max_workers=n_workers) as ex:
            futures = {ex.submit(_parse_one, r): i for i, r in enumerate(records)}
            for fut in progress(as_completed(futures), total=len(futures), desc=f"XBRL {window_label}"):
                idx = futures[fut]
                try:
                    results[idx] = fut.result()
                except Exception as exc:
                    logger.debug("[ShareholdingEngine] XBRL parse worker failed: %s", exc)
                    results[idx] = {}
        return [r for r in results if r]

    def _validate_window(self, df: pd.DataFrame, label: str) -> Optional[pd.DataFrame]:
        if df is None or df.empty:
            logger.error("[ShareholdingEngine] %s: empty DataFrame — skipping", label)
            return None
        required = {"symbol", "quarter_end_date", "window_label", "promoter_pct", "fii_pct", "dii_pct", "public_pct"}
        if required - set(df.columns):
            logger.error("[ShareholdingEngine] %s: missing columns %s — skipping", label, required - set(df.columns))
            return None
        total = len(df)
        fii_filled = int(df["fii_pct"].notna().sum())
        logger.info("[ShareholdingEngine] %s: %s symbols, FII coverage %.1f%%", label, total, fii_filled / max(total, 1) * 100)
        if total < MIN_SYMBOLS_PER_WINDOW and not self.symbols:
            logger.warning("[ShareholdingEngine] %s: only %s symbols — skipping", label, total)
            return None
        # Reject explicitly failed/invalid filings; fallback logic may fill the
        # symbol from Screener if no valid official filing exists.
        df = df[~df["source"].astype(str).str.startswith(("nse_xbrl_rejected", "nse_xbrl_fetch_failed"))].copy()
        both = df.dropna(subset=["promoter_pct", "fii_pct", "dii_pct", "public_pct"])
        if not both.empty:
            total_sum = both["promoter_pct"] + both["fii_pct"] + both["dii_pct"] + both["public_pct"]
            bad = (total_sum < 90) | (total_sum > 106)
            if bad.any():
                logger.warning("[ShareholdingEngine] %s: %s rows with category sum outside [90,106]", label, int(bad.sum()))
                # Align the subset mask back to the full df index; rows where
                # any category is missing were excluded from `both` and must
                # be kept, not treated as invalid.
                bad_full = bad.reindex(df.index, fill_value=False)
                df = df.loc[~bad_full].copy()
        return df

    def _fetch_screener_quarters(self, symbol: str) -> list[dict]:
        """Return all quarters parsed from Screener's shareholding table."""
        if self.screener_cache_dir:
            for name in (f"screener_{symbol.replace('&', '_')}.html", f"{symbol}.html"):
                p = self.screener_cache_dir / name
                if p.exists():
                    try:
                        rows = _parse_screener_shareholding_html(p.read_text(encoding="utf-8", errors="replace"))
                        for r in rows:
                            r["symbol"] = symbol
                        return rows
                    except Exception as exc:
                        logger.debug("[ShareholdingEngine] Cached Screener parse failed %s: %s", symbol, exc)
        for url in (
            f"https://www.screener.in/company/{symbol}/consolidated/",
            f"https://www.screener.in/company/{symbol}/",
        ):
            for attempt in range(3):
                try:
                    resp = requests.get(url, headers=_SCRN_HEADERS, timeout=20)
                    if resp.status_code == 200 and len(resp.content) > 20000:
                        rows = _parse_screener_shareholding_html(resp.text)
                        if rows:
                            for r in rows:
                                r["symbol"] = symbol
                            return rows
                        break
                    if resp.status_code == 429:
                        time.sleep(10 + attempt * 6)
                        continue
                except requests.RequestException as exc:
                    logger.debug("[ShareholdingEngine] Screener fetch failed %s: %s", symbol, exc)
                    time.sleep(4 + attempt * 3)
            time.sleep(1.0)
        return []

    def _fetch_screener_batch(self, symbols: list, expected_qe: date | None = None) -> list:
        results = []
        for symbol in symbols:
            rows = self._fetch_screener_quarters(symbol)
            picked = None
            if rows:
                if expected_qe is not None:
                    target = _format_ddmmyyyy(expected_qe)
                    picked = next((r for r in rows if r.get("quarter_end_date") == target), None)
                picked = picked or sorted(rows, key=lambda r: pd.Timestamp(_parse_any_date(r["quarter_end_date"]) or pd.Timestamp.min))[-1]
            if picked:
                record = dict(picked)
                record["symbol"] = symbol
                results.append(record)
            else:
                results.append({"symbol": symbol})
        return results

    def _normalize_existing(self, df: pd.DataFrame) -> pd.DataFrame:
        """Normalize legacy rows: quarter date from label, ISO metrics, dedupe."""
        if df is None or df.empty:
            return pd.DataFrame(columns=OUTPUT_COLUMNS)
        out = df.copy()
        for col in OUTPUT_COLUMNS:
            if col not in out.columns:
                out[col] = None
        out["symbol"] = out["symbol"].astype(str).str.strip().str.upper()
        qds = []
        labels = []
        for _, row in out.iterrows():
            label = str(row.get("window_label") or "").strip().upper()
            parsed_date = _parse_any_date(row.get("quarter_end_date"))
            from_label = _fy_quarter_end(label)
            # Prefer the period end implied by the quarter label; fall back to
            # the parsed date only when the label is malformed.
            qd = from_label or parsed_date
            if qd is None or qd.month not in (3, 6, 9, 12) or qd.day < 28:
                qd = parsed_date
            if qd is None:
                qd = from_label
            qds.append(_format_ddmmyyyy(qd) if qd else "")
            labels.append(quarter_label_from_date_end(qd) if qd else label)
        out["quarter_end_date"] = qds
        out["window_label"] = labels
        out = out[out["quarter_end_date"] != ""].copy()
        out["submission_date"] = out["submission_date"].map(
            lambda x: _format_ddmmyyyy(_parse_any_date(x)) if _parse_any_date(x) else ""
        )
        for col in ("promoter_pct", "fii_pct", "dii_pct", "public_pct"):
            out[col] = pd.to_numeric(out[col], errors="coerce")
        return out[OUTPUT_COLUMNS]

    def _dedupe_accumulated(self, df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df
        out = df.copy()
        out["_qd"] = out["quarter_end_date"].map(lambda x: parse_date(x))
        priority = {
            "nse_xbrl": 4,
            "screener": 2,
            "master_only": 1,
        }
        out["_pri"] = out["source"].map(
            lambda s: priority.get(str(s), 3 if str(s).startswith("nse_xbrl_rejected") else 0)
        )
        # Prefer valid rows (non-null FII) and newer submissions on duplicate keys.
        out["_has_fii"] = out["fii_pct"].notna().astype(int)
        out["_sub"] = out["submission_date"].map(lambda x: parse_date(x) or "")
        out = out.sort_values(["symbol", "_qd", "_has_fii", "_pri", "_sub"], kind="mergesort")
        out = out.drop_duplicates(subset=["symbol", "_qd"], keep="last")
        out = out.sort_values(["symbol", "_qd"], kind="mergesort").reset_index(drop=True)
        return out.drop(columns=["_qd", "_pri", "_has_fii", "_sub"])

    def _update_fundamentals(self, shp: pd.DataFrame):
        if not FUNDAMENTALS_CSV.exists():
            logger.warning("[ShareholdingEngine] company_fundamentals_master.csv not found — skipping update")
            return
        cfm = pd.read_csv(FUNDAMENTALS_CSV)
        work = shp.copy()
        work["_qd"] = work["quarter_end_date"].map(parse_date)
        work = work.sort_values(["_qd"], kind="mergesort")
        latest = work.drop_duplicates("symbol", keep="last")[["symbol", "promoter_pct", "fii_pct", "dii_pct"]]
        cfm = cfm.drop(columns=["fii_holding_pct", "dii_holding_pct", "promoter_holding_pct"], errors="ignore")
        cfm = cfm.merge(
            latest.rename(columns={
                "promoter_pct": "promoter_holding_pct",
                "fii_pct": "fii_holding_pct",
                "dii_pct": "dii_holding_pct",
            }),
            on="symbol", how="left",
        )
        self._save_csv(cfm, FUNDAMENTALS_CSV)
        n_filled = cfm["fii_holding_pct"].notna().sum()
        logger.info("[ShareholdingEngine] Fundamentals updated: %s/%s symbols have FII %%", n_filled, len(cfm))

    def _save_csv(self, df: pd.DataFrame, path: Path):
        if df.empty:
            logger.error("[ShareholdingEngine] Refusing to write empty DataFrame to %s", path)
            return
        tmp = path.with_suffix(".tmp.csv")
        df.to_csv(tmp, index=False)
        shutil.move(str(tmp), str(path))
        logger.info("[ShareholdingEngine] Saved %s rows -> %s", len(df), path)

    def _append_recovery(self, rows: list):
        df_new = pd.DataFrame(rows)
        df_new["engine"]    = "shareholding_15c"
        df_new["timestamp"] = pd.Timestamp.now().isoformat()
        if RECOVERY_QUEUE.exists():
            existing = pd.read_csv(RECOVERY_QUEUE)
            df_new = pd.concat([existing, df_new], ignore_index=True)
        self._save_csv(df_new, RECOVERY_QUEUE)


def validate_report(path: Path = SHP_CSV):
    if not path.exists():
        print("quarterly_shp.csv not found")
        return
    df = pd.read_csv(path)
    print("=== Shareholding Data Validation Report ===")
    print(f"Total rows   : {len(df):,}")
    print(f"Symbols      : {df['symbol'].nunique():,}")
    print(f"Windows      : {sorted(df['window_label'].unique())[-12:]}")
    by_window = df.groupby("window_label").agg(
        symbols=("symbol", "nunique"),
        fii_filled=("fii_pct", lambda x: x.notna().sum()),
        dii_filled=("dii_pct", lambda x: x.notna().sum()),
        promo_filled=("promoter_pct", lambda x: x.notna().sum()),
    )
    by_window["fii_%"] = (by_window["fii_filled"] / by_window["symbols"] * 100).round(1)
    print(by_window.tail(12).to_string())
    both = df.dropna(subset=["promoter_pct", "fii_pct", "dii_pct", "public_pct"])
    if not both.empty:
        total_sum = both["promoter_pct"] + both["fii_pct"] + both["dii_pct"] + both["public_pct"]
        bad = ((total_sum < 90) | (total_sum > 106)).sum()
        print(f"Rows with promoter+FII+DII+public outside [90,106]: {bad} ({bad/len(both)*100:.1f}%)")
    print("Source breakdown:")
    print(df["source"].value_counts().head(15).to_string())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Shareholding Engine -- Phase 15C")
    parser.add_argument("--windows", type=int, default=2, help="Fetch N most recent windows (default: 2)")
    parser.add_argument("--backfill", action="store_true", help="Fetch all historical windows (incremental)")
    parser.add_argument("--from-quarter", type=str, default=None, metavar="LABEL",
                        help="With --backfill: start from this quarter label, e.g. Q1FY13")
    parser.add_argument("--symbols-file", type=Path, default=None,
                        help="Optional CSV with a symbol column (targeted rebuild)")
    parser.add_argument("--symbols", default=None,
                        help="Optional comma-separated symbols (targeted rebuild)")
    parser.add_argument("--screener-cache-dir", type=Path, default=None,
                        help="Optional directory with cached screener_<SYMBOL>.html pages")
    parser.add_argument("--refresh", action="store_true", help="Re-fetch selected windows even if cached")
    parser.add_argument("--validate", action="store_true", help="Print data quality report for existing data")
    parser.add_argument("--no-screener", action="store_true", help="Disable Screener.in fallback")
    args = parser.parse_args()

    if args.validate:
        validate_report()
    else:
        symbols = None
        if args.symbols_file:
            symbols = set(pd.read_csv(args.symbols_file)["symbol"].astype(str).str.strip().str.upper())
        elif args.symbols:
            symbols = {s.strip().upper() for s in args.symbols.split(",") if s.strip()}
        engine = ShareholdingEngine(
            windows=args.windows,
            backfill=args.backfill,
            use_screener_fallback=not args.no_screener,
            from_quarter=args.from_quarter,
            symbols=symbols,
            screener_cache_dir=args.screener_cache_dir,
            refresh=args.refresh,
        )
        ok = engine.run()
        if ok and SHP_CSV.exists():
            df = pd.read_csv(SHP_CSV)
            print(f"Shareholding data: {len(df):,} rows, {df['symbol'].nunique():,} symbols")
            print(f"Windows: {sorted(df['window_label'].unique())[-8:]}")
            fii_cov = df["fii_pct"].notna().sum()
            print(f"FII coverage: {fii_cov}/{len(df)} ({fii_cov/len(df)*100:.1f}%)")
