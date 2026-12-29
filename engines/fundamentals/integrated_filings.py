"""NSE Integrated Filing (Financials) acquisition and XBRL parsing.

Since April 2025 NSE routes quarterly financial results through the
"Integrated Filing - Financials" stream instead of the legacy
``corporates-financial-results`` endpoint (which now only carries stray
delinquent filings).  This module owns the official metadata fetch, raw XBRL
cache, context-aware parser and taxonomy mappings shared by the financial
results and extended financials engines.

Primary source: https://www.nseindia.com/api/integrated-filing-results
Raw XBRL cache: data/NSE/nsecache/xbrl_integrated/ (gitignored cache area)
"""
from __future__ import annotations

import hashlib
import re
import threading
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import requests

from engines.common import config as cfg
from engines.common.logger import get_logger
from engines.common.nse_client import create_session

logger = get_logger(__name__)

INTEGRATED_ORIGIN = "https://www.nseindia.com/companies-listing/corporate-integrated-filing"
INTEGRATED_API = "https://www.nseindia.com/api/integrated-filing-results"
INTEGRATED_TYPE = "Integrated Filing- Financials"

CACHE_DIR = cfg.NSE_DIR / "nsecache" / "xbrl_integrated"
XML_CACHE_DIR = CACHE_DIR / "xml"
PAGE_SIZE = 500
MAX_PAGES = 100

_INST_NS = "{http://www.xbrl.org/2003/instance}"
_API_HEADERS = {
    "Accept": "application/json,text/plain,*/*",
    "Accept-Encoding": "identity",
    "Referer": INTEGRATED_ORIGIN,
}
_XML_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "*/*",
    "Accept-Encoding": "identity",
}
_DATE_FORMATS = (
    "%d-%b-%Y %H:%M:%S",
    "%d-%b-%Y %H:%M",
    "%d-%b-%Y",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d-%m-%Y",
)


@lru_cache(maxsize=16384)
def _parse_date_cached(raw: str) -> str:
    if not raw:
        return ""
    # Fast path for ISO dates/timestamps (the overwhelming majority of rows).
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).date().isoformat()
        except (ValueError, TypeError):
            pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except (ValueError, TypeError):
            continue
    try:
        parsed = pd.to_datetime(raw, dayfirst=True, errors="coerce")
        if pd.isna(parsed):
            return ""
        return parsed.date().isoformat()
    except Exception:
        return ""


def parse_date(value: Any) -> str:
    """Return an ISO date string for supported NSE date formats ('' if invalid)."""
    return _parse_date_cached(str(value or "").strip())


def parse_timestamp(value: Any) -> float:
    """Return a comparable timestamp for filing-version ordering (0 if invalid)."""
    iso = parse_date(value)
    if not iso:
        return 0.0
    try:
        # creation_Date includes a time component; keep it when parseable.
        raw = str(value or "").strip()
        for fmt in ("%d-%b-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(raw, fmt).timestamp()
            except (ValueError, TypeError):
                continue
        return pd.Timestamp(iso).timestamp()
    except Exception:
        return 0.0


def quarter_label_from_date_end(value: Any) -> str | None:
    """Derive the audit/FY quarter label deterministically from period end."""
    iso = parse_date(value)
    if not iso:
        return None
    dt = pd.Timestamp(iso)
    if dt.month == 3:
        return f"Q4FY{dt.year % 100:02d}"
    if dt.month == 6:
        return f"Q1FY{(dt.year + 1) % 100:02d}"
    if dt.month == 9:
        return f"Q2FY{(dt.year + 1) % 100:02d}"
    if dt.month == 12:
        return f"Q3FY{(dt.year + 1) % 100:02d}"
    return None


def quarter_start_from_date_end(value: Any) -> str | None:
    iso = parse_date(value)
    if not iso:
        return None
    dt = pd.Timestamp(iso)
    start_month = {3: 1, 6: 4, 9: 7, 12: 10}.get(dt.month)
    if not start_month:
        return None
    return date(dt.year, start_month, 1).isoformat()


def generate_integrated_windows(
    start: date = date(2025, 4, 1), today: date | None = None
) -> list[dict[str, Any]]:
    """Generate submission-season windows covered by the Integrated Filing API.

    The API filters by filing/creation date, so the Apr-Jun 2025 window holds
    results for the quarter ending 31-Mar-2025 (Q4FY25).  The current ongoing
    window is clamped to ``today`` so freshly filed results are included.
    """
    today = today or datetime.now(timezone.utc).date()
    windows: list[dict[str, Any]] = []
    start_ts = pd.Timestamp(start).normalize()
    today_ts = pd.Timestamp(today).normalize()
    while start_ts <= today_ts:
        block_end = start_ts + pd.DateOffset(months=3) - pd.Timedelta(days=1)
        effective_end = min(block_end, today_ts)
        quarter_end = (start_ts - pd.Timedelta(days=1)).normalize()
        windows.append(
            {
                "from_date": start_ts.strftime("%d-%m-%Y"),
                "to_date": effective_end.strftime("%d-%m-%Y"),
                "quarter_end": quarter_end.strftime("%Y-%m-%d"),
                "window_label": quarter_label_from_date_end(quarter_end),
                "partial": effective_end < block_end,
            }
        )
        start_ts = start_ts + pd.DateOffset(months=3)
    return windows


def save_integrated_xml_cache(url: str, content: bytes, cache_dir: Path = XML_CACHE_DIR) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", url.rsplit("/", 1)[-1])[:80]
    target = cache_dir / f"{hashlib.sha1(url.encode()).hexdigest()[:16]}_{safe}"
    if not target.exists() or target.stat().st_size != len(content):
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(content)
        tmp.replace(target)
    return target


def fetch_xml(url: str, cache_dir: Path = XML_CACHE_DIR, refresh: bool = False) -> bytes | None:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", url.rsplit("/", 1)[-1])[:80]
    target = cache_dir / f"{hashlib.sha1(url.encode()).hexdigest()[:16]}_{safe}"
    if not refresh and target.exists() and target.stat().st_size > 100:
        cached = target.read_bytes()
        if cached.lstrip().startswith(b"<"):
            return cached
        logger.warning("[IntegratedFilings] Discarding corrupt XML cache %s", target.name)
        try:
            target.unlink()
        except OSError:
            pass
    for attempt in range(cfg.MAX_RETRIES):
        try:
            resp = requests.get(url, headers=_XML_HEADERS, timeout=max(cfg.API_TIMEOUT, 45))
            if resp.status_code == 200 and len(resp.content) > 100 and resp.content.lstrip().startswith(b"<"):
                save_integrated_xml_cache(url, resp.content, cache_dir)
                return resp.content
            if resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(cfg.RETRY_DELAY * (1 + attempt))
                continue
            return None
        except requests.RequestException as exc:
            logger.debug("[IntegratedFilings] XML fetch attempt %s failed: %s", attempt + 1, exc)
            if attempt + 1 < cfg.MAX_RETRIES:
                time.sleep(cfg.RETRY_DELAY * (1 + attempt))
    return None


def _fetch_window_metadata(session, from_date: str, to_date: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    page = 1
    total = None
    while page <= MAX_PAGES:
        url = (
            f"{INTEGRATED_API}?index=equities&from_date={from_date}&to_date={to_date}"
            f"&type=Integrated%20Filing-%20Financials&size={PAGE_SIZE}&page={page}"
        )
        payload = None
        for attempt in range(cfg.MAX_RETRIES):
            try:
                resp = session.get(url, headers=_API_HEADERS, timeout=max(cfg.API_TIMEOUT, 35))
                resp.raise_for_status()
                payload = resp.json()
                break
            except (requests.RequestException, ValueError) as exc:
                logger.warning(
                    "[IntegratedFilings] Metadata page %s attempt %s failed (%s..%s): %s",
                    page, attempt + 1, from_date, to_date, exc,
                )
                if attempt + 1 < cfg.MAX_RETRIES:
                    time.sleep(cfg.RETRY_DELAY * (1 + attempt))
        if payload is None:
            raise RuntimeError(f"Integrated filing metadata unavailable for {from_date}..{to_date} page {page}")
        if isinstance(payload, list):
            data = payload
            total = len(payload)
        else:
            data = payload.get("data") or []
            total = payload.get("totalCount")
        if not data:
            break
        rows.extend(data)
        # The API occasionally reports a glitched totalCount; pagination by
        # page size is authoritative until a short/empty page arrives.
        if len(data) < PAGE_SIZE:
            break
        if total is not None and len(rows) >= int(total) and len(data) < PAGE_SIZE:
            break
        page += 1
        time.sleep(0.2)
    return rows


def _select_primary_filings(
    metadata: list[dict[str, Any]], symbols: set[str] | None = None
) -> tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, Any]]]:
    """Pick latest filing per (symbol, quarter, basis), preferring Consolidated.

    Returns (canonical_jobs, alternate_map) where alternate_map stores the
    Standalone filing when a Consolidated filing is preferred, enabling a
    fallback if the consolidated XBRL is unusable.
    """
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for item in metadata:
        symbol = str(item.get("symbol") or "").strip().upper()
        if not symbol:
            continue
        if symbols is not None and symbol not in symbols:
            continue
        ftype = str(item.get("type") or "").strip()
        if ftype and "financial" not in ftype.lower():
            continue
        qe = parse_date(item.get("qe_Date") or item.get("qe_date"))
        if not qe:
            continue
        basis_raw = str(item.get("consolidated") or "").strip().lower()
        if "consol" in basis_raw:
            basis = "Consolidated"
        elif "stand" in basis_raw:
            basis = "Standalone"
        else:
            basis = "Standalone"
        url = str(item.get("xbrl") or "").strip()
        if not url or url.endswith(("/xbrl/-", "/null", "null")):
            continue
        version_key = (
            parse_timestamp(item.get("revised_Date")),
            parse_timestamp(item.get("creation_Date")),
            str(item.get("seq_Id") or ""),
        )
        key = (symbol, qe, basis)
        existing = grouped.get(key)
        if existing is None or version_key >= existing["_version"]:
            grouped[key] = {
                "symbol": symbol,
                "qe_date": qe,
                "basis": basis,
                "xbrl": url,
                "ixbrl": item.get("ixbrl"),
                "company_name": item.get("cmName") or item.get("smName"),
                "filing_date": parse_date(item.get("revised_Date") or item.get("creation_Date")),
                "creation_Date": item.get("creation_Date"),
                "revised_Date": item.get("revised_Date"),
                "type_Sub": item.get("type_Sub"),
                "audited": item.get("audited"),
                "seq_Id": item.get("seq_Id"),
                "_version": version_key,
            }

    per_symbol_qe: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    for (symbol, qe, basis), meta in grouped.items():
        per_symbol_qe[(symbol, qe)][basis] = meta

    jobs: list[dict[str, Any]] = []
    alternate: dict[tuple[str, str], dict[str, Any]] = {}
    for (symbol, qe), by_basis in sorted(per_symbol_qe.items()):
        primary_basis = "Consolidated" if "Consolidated" in by_basis else "Standalone"
        jobs.append(by_basis[primary_basis])
        if primary_basis == "Consolidated" and "Standalone" in by_basis:
            alternate[(symbol, qe)] = by_basis["Standalone"]
    return jobs, alternate


def _parse_float(value: Any) -> float | None:
    if value is None:
        return None
    raw = str(value).strip().replace(",", "")
    if raw == "" or raw.lower() in {"na", "n/a", "nil", "null", "-"}:
        return None
    try:
        num = float(raw)
        return None if pd.isna(num) else num
    except (TypeError, ValueError):
        return None


def _first_num(
    facts: dict[str, list[str]], tags: Iterable[str], *, skip_zero: bool = False
) -> float | None:
    for tag in tags:
        for raw in facts.get(tag, []):
            num = _parse_float(raw)
            if num is None:
                continue
            if skip_zero and num == 0:
                continue
            return num
    return None


def _to_cr(value: float | None) -> float | None:
    if value is None:
        return None
    return round(value / 1e7, 4)


def _context_info(root: ET.Element) -> dict[str, tuple[str | None, str | None, str | None, bool]]:
    contexts: dict[str, tuple[str | None, str | None, str | None, bool]] = {}
    for ctx in root.findall(f"{_INST_NS}context"):
        cid = ctx.get("id") or ""
        start = ctx.findtext(f".//{_INST_NS}startDate")
        end = ctx.findtext(f".//{_INST_NS}endDate")
        instant = ctx.findtext(f".//{_INST_NS}instant")
        has_dims = any(
            child.tag.split("}")[-1] in ("explicitMember", "typedMember")
            for child in ctx.iter()
        )
        contexts[cid] = (
            (start or "")[:10] or None,
            (end or "")[:10] or None,
            (instant or "")[:10] or None,
            has_dims,
        )
    return contexts


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def parse_integrated_xbrl(
    xml_bytes: bytes, qe_date: str, *, face_value_fallback: float | None = None
) -> dict[str, Any] | None:
    """Parse one Integrated Filing financial-results XBRL into normalized fields.

    Handles IndAS, Banking and Insurance (LI) taxonomies by local tag name and
    context periods.  Returns None when the XML cannot yield a reporting period.
    """
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return None
    qe = parse_date(qe_date)
    if not qe:
        return None
    contexts = _context_info(root)

    quarter_candidates: list[tuple[int, int, str]] = []
    for cid, (start, end, instant, dims) in contexts.items():
        if start and end and not dims and end == qe:
            days = (pd.Timestamp(end) - pd.Timestamp(start)).days
            if 80 <= days <= 100:
                quarter_candidates.append((0 if cid == "OneD" else 1, abs(days - 90), cid))
    if not quarter_candidates:
        # Some older/compact filings omit the 80-100 day duration by a day or two.
        for cid, (start, end, instant, dims) in contexts.items():
            if start and end and not dims and end == qe:
                days = (pd.Timestamp(end) - pd.Timestamp(start)).days
                if 70 <= days <= 110:
                    quarter_candidates.append((2, abs(days - 90), cid))
    if not quarter_candidates:
        return None
    qctx = sorted(quarter_candidates)[0][2]

    instant_candidates = [
        (0 if cid == "OneI" else 1, cid)
        for cid, (start, end, instant, dims) in contexts.items()
        if instant and instant == qe and not dims
    ]
    ictx = sorted(instant_candidates)[0][1] if instant_candidates else None

    facts_q: dict[str, list[str]] = defaultdict(list)
    facts_i: dict[str, list[str]] = defaultdict(list)
    for elem in root.iter():
        if elem.tag.startswith(_INST_NS):
            continue
        cr = elem.get("contextRef")
        text = (elem.text or "").strip()
        if not cr or text == "":
            continue
        if cr == qctx:
            facts_q[_local(elem.tag)].append(text)
        if ictx and cr == ictx:
            facts_i[_local(elem.tag)].append(text)

    def q_num(tags: Iterable[str], *, divide: bool = True, skip_zero: bool = False) -> float | None:
        val = _first_num(facts_q, tags, skip_zero=skip_zero)
        return _to_cr(val) if divide and val is not None else val

    def i_num(tags: Iterable[str], *, divide: bool = True, skip_zero: bool = False) -> float | None:
        val = _first_num(facts_i, tags, skip_zero=skip_zero)
        return _to_cr(val) if divide and val is not None else val

    revenue = None
    # General-insurance (GI) filings report OperatingIncome plus a separate
    # shareholders' investment income block; Screener's "Sales" equals their sum.
    gi_operating = q_num(["OperatingIncome"])
    if gi_operating is not None:
        gi_extra = (q_num(["ShareholdersAccountIncomeFromInvestments"]) or 0.0) + (
            q_num(["ShareholdersAccountOtherIncome"]) or 0.0
        )
        if gi_extra > 0:
            revenue = round(gi_operating + gi_extra, 4)
        else:
            revenue = gi_operating
    if revenue is None:
        for tag in (
            "RevenueFromOperations", "InterestEarned", "Income", "SegmentIncome",
            "OperatingIncome", "InsuranceRevenue", "GrossPremiumIncome", "NetPremiumIncome",
        ):
            cand = q_num([tag])
            if cand is None:
                continue
            if revenue is None:
                revenue = cand
            if cand != 0:
                revenue = cand
                break

    profit_total = q_num([
        "ProfitLossForPeriod",
        "ProfitLossAfterTax",
        "ProfitLossAfterTaxAndExtraordinaryItems",
        "ProfitLossAfterTaxBeforeExtraordinaryItems",
        "ProfitLossFromOrdinaryActivitiesAfterTax",
        "ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates",
        "ProfitLossForPeriodFromContinuingOperations",
    ])
    profit_attr = q_num(["ProfitOrLossAttributableToOwnersOfParent"])
    minority = q_num(["ProfitOrLossAttributableToNonControllingInterests", "ProfitLossOfMinorityInterest"])
    derived_attr = None
    if profit_total is not None and minority is not None:
        derived_attr = round(profit_total - minority, 4)
    if profit_attr is None:
        profit_attr = q_num(["ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates"])
    # Guard against inconsistent attributable tags (e.g. some filings carry an
    # unrelated value); reconcile against total PAT - minority interest.
    if derived_attr is not None and (
        profit_attr is None
        or abs(profit_attr - derived_attr) > max(1.0, abs(profit_total or 0.0) * 0.02)
    ):
        profit_attr = derived_attr
    if profit_attr is None:
        profit_attr = profit_total

    pbt_before_exceptional = q_num([
        "ProfitBeforeExceptionalItemsAndTax",
        "ProfitBeforeExceptionalItemsAndTaxExpense",
    ])
    pbt = q_num([
        "ProfitBeforeTax",
        "ProfitLossBeforeTax",
        "ProfitOrLossBeforeTax",
        "ProfitLossFromOrdinaryActivitiesBeforeTax",
        "ProfitBeforeExceptionalItemsAndTax",
    ])
    other_income = q_num(["OtherIncome"])
    exceptional_items = q_num(["ExceptionalItemsBeforeTax"])
    finance_costs = q_num(["FinanceCosts", "FinanceCharges", "InterestAndFinanceCharges"])
    depreciation = q_num([
        "DepreciationDepletionAndAmortisationExpense",
        "DepreciationAndAmortisationExpense",
        "DepreciationAndAmortisation",
        "Depreciation",
    ])
    regulatory_deferral = q_num([
        "NetMovementInRegulatoryDeferralAccountBalancesRelatedToProfitOrLossAndTheRelatedDeferredTaxMovement",
    ])

    share_capital_instant = i_num([
        "EquityShareCapital",
        "ShareCapital",
        "PaidUpEquityShareCapital",
        "PaidUpEquityCapital",
        "Capital",
        "PaidUpValueOfEquityShareCapital",
        "EquityShareCapitalFinancialResults",
        "PaidUpEquityShareCapitalFinancialResults",
    ], skip_zero=True)
    share_capital_quarter = q_num([
        "PaidUpValueOfEquityShareCapital",
        "EquityShareCapital",
        "EquityShareCapitalFinancialResults",
        "PaidUpEquityShareCapitalFinancialResults",
    ], skip_zero=True)
    share_capital = share_capital_instant if share_capital_instant is not None else share_capital_quarter

    face_value = q_num([
        "FaceValueOfEquityShareCapital",
        "FaceValueOfEquityShares",
        "FaceValuePerShare",
    ], divide=False, skip_zero=True)
    if face_value is None:
        face_value = i_num(["FaceValueOfEquityShareCapital", "FaceValueOfEquityShares"], divide=False, skip_zero=True)
    # Prefer the quarter-context paid-up capital; some templates swap paid-up
    # capital and face value (e.g. NBFC taxonomy filings with face=1). Detect
    # and correct using the equity-master face value when available.
    xbrl_face = face_value
    fallback_face = float(face_value_fallback) if face_value_fallback else None
    q_paidup = q_num([
        "PaidUpValueOfEquityShareCapital",
        "EquityShareCapitalFinancialResults",
        "PaidUpEquityShareCapitalFinancialResults",
    ], skip_zero=True)
    if q_paidup is not None:
        share_capital = q_paidup
    if (
        share_capital_instant is not None and q_paidup is not None and xbrl_face is not None
        and share_capital_instant > q_paidup * 2
        and abs(q_paidup - xbrl_face) <= 0.05
        and share_capital_instant <= 5_000_000
    ):
        # Some filings label face value as "PaidUpValueOfEquityShareCapital"
        # and carry the real paid-up capital in EquityShareCapital (e.g. face=5
        # reported as paid-up=5 while instant equity share capital=150.61).
        share_capital = share_capital_instant
        face_value = xbrl_face
    elif (
        fallback_face and q_paidup is not None and xbrl_face is not None
        and abs(q_paidup - fallback_face) <= 0.05
        and xbrl_face > q_paidup * 5
        and xbrl_face <= 1_000_000
    ):
        # Swapped tags: FaceValueOfEquityShareCapital actually holds paid-up capital.
        share_capital = xbrl_face
        face_value = q_paidup
    else:
        if xbrl_face is not None and (xbrl_face <= 0 or xbrl_face > 100):
            xbrl_face = None
        if fallback_face and (xbrl_face is None or (xbrl_face != fallback_face and xbrl_face > fallback_face * 20)):
            face_value = fallback_face
        elif xbrl_face is not None:
            face_value = xbrl_face
        elif fallback_face:
            face_value = fallback_face
    if share_capital is None:
        share_capital = share_capital_quarter

    shares_cr = None
    if share_capital is not None and share_capital > 0 and face_value and 0 < face_value <= 100:
        candidate = share_capital / face_value
        if 0.001 <= candidate <= 100000:
            shares_cr = round(candidate, 4)

    eps = q_num([
        "BasicEarningsLossPerShareFromContinuingOperations",
        "BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
        "BasicEarningsPerShareBeforeExtraordinaryItems",
        "BasicEarningsPerShareAfterExtraordinaryItems",
        "BasicAndDilutedEPSAfterExtraordinaryItemsNetOfTaxExpenseForThePeriodNotToBeAnnualized",
        "BasicAndDilutedEPSBeforeExtraordinaryItemsNetOfTaxExpenseForThePeriodNotToBeAnnualized",
        "DilutedEarningsLossPerShareFromContinuingOperations",
    ], divide=False)
    if (eps is None or eps == 0) and shares_cr and profit_attr is not None:
        eps = round(profit_attr / shares_cr, 4)

    assets = i_num([
        "TotalAssets",
        "Assets",
        "AssetsFinancialResults",
        "TotalAssetsFinancialResults",
    ], skip_zero=True)
    current_liab = i_num(["TotalCurrentLiabilities", "CurrentLiabilities"])
    borrowings = i_num(["Borrowings", "TotalBorrowings", "BorrowingsNoncurrent"])
    borrowings_current = i_num(["BorrowingsCurrent"])
    if borrowings is not None and borrowings_current is not None:
        borrowings = round(borrowings + borrowings_current, 4)
    elif borrowings is None and borrowings_current is not None:
        borrowings = borrowings_current
    other_equity = i_num([
        "OtherEquity",
        "ReservesAndSurplus",
        "Reserves",
        "OtherEquityFinancialResults",
        "ReservesAndSurplusFinancialResults",
    ])
    equity_attr = i_num(["EquityAttributableToOwnersOfParent"])
    if equity_attr is None:
        equity_attr = i_num(["ShareholdersFunds"])
    if equity_attr is None:
        equity_attr = i_num(["Equity", "EquityFinancialResults"])
    computed_equity = None
    if share_capital_instant is not None and other_equity is not None:
        computed_equity = round(share_capital_instant + other_equity, 4)
    if computed_equity is not None and computed_equity > 0 and (equity_attr is None or equity_attr <= 0):
        equity_attr = computed_equity
    if equity_attr is None and other_equity is not None:
        equity_attr = other_equity

    # Basis is supplied by the filing metadata; XBRL NatureOfReport... is a
    # corroborating string, not numeric, so read it directly.
    nature_raw = None
    for raw in facts_q.get("NatureOfReportStandaloneConsolidated", []):
        if raw:
            nature_raw = raw
            break
    if nature_raw and "consol" in nature_raw.lower():
        basis = "Consolidated"
    elif nature_raw and "stand" in nature_raw.lower():
        basis = "Standalone"
    else:
        basis = None

    reporting_quarter = next(iter(facts_q.get("ReportingQuarter", [])), None)
    rounding = next(iter(facts_q.get("LevelOfRoundingUsedInFinancialStatements", [])), None)

    return {
        "date_start": quarter_start_from_date_end(qe),
        "date_end": qe,
        "quarter_label": reporting_quarter,
        "window_label": quarter_label_from_date_end(qe),
        "revenue_cr": revenue,
        "net_profit_cr": profit_total,
        "net_profit_attributable_cr": profit_attr,
        "eps": eps,
        "shares_cr": shares_cr,
        "pbt_cr": pbt,
        "pbt_before_exceptional_cr": pbt_before_exceptional,
        "exceptional_items_cr": exceptional_items,
        "other_income_cr": other_income,
        "finance_costs_cr": finance_costs,
        "depreciation_cr": depreciation,
        "regulatory_deferral_cr": regulatory_deferral,
        "total_assets_cr": assets,
        "current_liab_cr": current_liab,
        "borrowings_cr": borrowings,
        "total_equity_cr": equity_attr,
        "equity_share_capital_cr": share_capital,
        "other_equity_cr": other_equity,
        "face_value": face_value,
        "rounding": rounding,
        "xbrl_basis": basis,
    }


def _load_face_values() -> dict[str, float]:
    path = cfg.EQUITY_MASTER_DIR / "equity_master.csv"
    if not path.exists():
        return {}
    try:
        em = pd.read_csv(path, low_memory=False)
        sym_col = "SYMBOL" if "SYMBOL" in em.columns else "symbol"
        fv_col = "FACE_VALUE" if "FACE_VALUE" in em.columns else "face_value"
        out: dict[str, float] = {}
        for sym, fv in zip(em[sym_col].astype(str).str.upper(), pd.to_numeric(em[fv_col], errors="coerce")):
            if pd.notna(fv) and float(fv) > 0:
                out[sym] = float(fv)
        return out
    except Exception:
        return {}


def _build_cached_lookup(
    cached_rows: list[dict[str, Any]] | None,
) -> tuple[dict[str, dict[str, Any]], dict[tuple[str, str, str, str], dict[str, Any]]]:
    """Index previously parsed XBRL rows so unchanged filings skip re-parsing."""
    by_url: dict[str, dict[str, Any]] = {}
    by_key: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for row in cached_rows or []:
        if not isinstance(row, dict):
            continue
        url = str(row.get("xbrl_url") or "").strip()
        symbol = str(row.get("symbol") or "").strip().upper()
        date_end = parse_date(row.get("date_end"))
        basis = str(row.get("standalone_or_consolidated") or "").strip()
        filing_date = parse_date(row.get("filing_date"))
        if url:
            by_url[url] = row
        if symbol and date_end:
            by_key[(symbol, date_end, basis, filing_date)] = row
    return by_url, by_key


def fetch_integrated_rows(
    windows: list[dict[str, Any]],
    *,
    symbols: set[str] | None = None,
    cache_dir: Path = XML_CACHE_DIR,
    max_workers: int = 6,
    refresh_xml: bool = False,
    cached_rows: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Fetch metadata + primary XBRL rows for the supplied filing windows.

    All requested windows' metadata is refreshed (new filings/revisions are
    detected), but XML parsing is reused from ``cached_rows`` when the same
    XBRL URL was already parsed in an earlier run.
    """
    if not windows:
        return []
    face_values = _load_face_values()
    session = create_session(INTEGRATED_ORIGIN)
    jobs: list[dict[str, Any]] = []
    alternates: dict[tuple[str, str], dict[str, Any]] = {}
    for window in windows:
        from_date = window.get("from_date") or window.get("from")
        to_date = window.get("to_date") or window.get("to")
        if not from_date or not to_date:
            continue
        meta_rows = _fetch_window_metadata(session, from_date, to_date)
        w_jobs, w_alt = _select_primary_filings(meta_rows, symbols)
        jobs.extend(w_jobs)
        alternates.update(w_alt)
        logger.info(
            "[IntegratedFilings] %s..%s -> %s filings, %s selected (target=%s)",
            from_date, to_date, len(meta_rows), len(w_jobs), len(symbols) if symbols else "all",
        )
        time.sleep(0.3)

    if not jobs:
        return []

    cached_by_url, cached_by_key = _build_cached_lookup(cached_rows)
    reused = 0
    reuse_lock = threading.Lock()

    def _cached_for(meta: dict[str, Any]) -> dict[str, Any] | None:
        url = str(meta.get("xbrl") or "").strip()
        if url and url in cached_by_url:
            return cached_by_url[url]
        symbol = str(meta.get("symbol") or "").strip().upper()
        key = (
            symbol,
            parse_date(meta.get("qe_date")),
            str(meta.get("basis") or "").strip(),
            parse_date(meta.get("filing_date")),
        )
        return cached_by_key.get(key)

    def _fetch_parse(job: dict[str, Any]) -> dict[str, Any] | None:
        def _try(meta: dict[str, Any]) -> dict[str, Any] | None:
            cached = _cached_for(meta)
            if cached is not None:
                nonlocal reused
                with reuse_lock:
                    reused += 1
                return dict(cached)
            content = fetch_xml(meta["xbrl"], cache_dir=cache_dir, refresh=refresh_xml)
            if not content:
                return None
            parsed = parse_integrated_xbrl(
                content,
                meta["qe_date"],
                face_value_fallback=face_values.get(meta["symbol"]),
            )
            if not parsed:
                return None
            if parsed.get("revenue_cr") is None and parsed.get("net_profit_cr") is None:
                return None
            parsed.update(
                symbol=meta["symbol"],
                standalone_or_consolidated=parsed.get("xbrl_basis") or meta["basis"],
                filing_date=meta.get("filing_date") or "",
                source="nse_integrated_xbrl",
                window_label=quarter_label_from_date_end(meta["qe_date"]),
                date_start=quarter_start_from_date_end(meta["qe_date"]),
                date_end=meta["qe_date"],
                company_name=meta.get("company_name"),
                audited=meta.get("audited"),
                filing_type=meta.get("type_Sub"),
                xbrl_url=meta.get("xbrl"),
            )
            return parsed

        row = _try(job)
        if row is None:
            alt = alternates.get((job["symbol"], job["qe_date"]))
            if alt is not None:
                row = _try(alt)
                if row is not None:
                    row["filing_fallback"] = "STANDALONE_FALLBACK"
        return row

    rows: list[dict[str, Any]] = []
    failures = 0
    with ThreadPoolExecutor(max_workers=max(1, min(cfg.MAX_CONCURRENCY, max_workers))) as executor:
        future_map = {executor.submit(_fetch_parse, job): job for job in jobs}
        for index, future in enumerate(as_completed(future_map), 1):
            try:
                row = future.result()
            except Exception as exc:
                failures += 1
                logger.debug("[IntegratedFilings] parse failed: %s", exc)
                row = None
            if row is not None:
                rows.append(row)
            else:
                failures += 1
            if index % 200 == 0:
                logger.info("[IntegratedFilings] parsed %s/%s filings", index, len(jobs))
    logger.info(
        "[IntegratedFilings] parsed %s/%s filings (%s unusable, %s reused from cache)",
        len(rows), len(jobs), failures, reused,
    )
    if not rows:
        return rows
    # Revisions may appear in more than one submission window; retain the
    # latest filing per (symbol, period, basis).
    frame = pd.DataFrame(rows)
    frame["symbol"] = frame["symbol"].astype(str).str.upper().str.strip()
    frame["date_end"] = frame["date_end"].map(parse_date)
    frame["filing_date"] = frame["filing_date"].fillna("")
    frame = (
        frame.sort_values(["symbol", "date_end", "standalone_or_consolidated", "filing_date"], kind="mergesort")
        .drop_duplicates(subset=["symbol", "date_end", "standalone_or_consolidated"], keep="last")
        .sort_values(["symbol", "date_end"], kind="mergesort")
        .reset_index(drop=True)
    )
    return frame.to_dict("records")
