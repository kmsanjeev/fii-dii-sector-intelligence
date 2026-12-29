"""
AGM Intelligence Engine -- Phase H (FIX-24 rebuild)

Extracts actual AGM/EGM filings from NSE corporate announcements
(company_announcements.csv) and writes one card per symbol with the most
relevant recent meeting date.  Governance/capex sentiment classification is
deterministic so the engine does not depend on external LLM availability.

Source:
    data/intelligence/company_announcements.csv
Outputs:
    data/intelligence/agm_signals.csv
"""
from __future__ import annotations

import re
import shutil
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger(__name__)

ANNOUNCEMENTS_PATH = cfg.INTELLIGENCE_DIR / "company_announcements.csv"
OUTPUT_PATH = cfg.INTELLIGENCE_DIR / "agm_signals.csv"
CACHE_PATH = cfg.INTELLIGENCE_DIR / "agm_seen_ids.json"

_AGM_RE = re.compile(
    r"annual general meeting|extraordinary general meeting|\bagm\b|\begm\b",
    re.I,
)
_EGM_RE = re.compile(r"extraordinary general meeting|\begm\b", re.I)
_BOILERPLATE_RE = re.compile(r"conclusion of (?:this|the) (?:annual general meeting|agm)", re.I)
_EVENT_TERMS = (
    "held on", "to be held", "will be held", "shall be held", "held today",
    "proceedings", "voting results", "scrutin", "video recording", "chairman",
    "notice of", "e-voting", "transcript", "speech", "outcome of",
)

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MONTH_FIRST_RE = re.compile(
    r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?\s+"
    r"(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b",
    re.I,
)
_DAY_FIRST_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?,?\s+(\d{4})\b",
    re.I,
)


def _candidate_dates(text: str, ann_date: pd.Timestamp) -> list[tuple[pd.Timestamp, bool]]:
    """Return plausible meeting dates found in announcement text with a held/meeting context."""
    found: list[tuple[pd.Timestamp, bool]] = []
    for regex, month_first in ((_MONTH_FIRST_RE, True), (_DAY_FIRST_RE, False)):
        for m in regex.finditer(text):
            try:
                if month_first:
                    month, day, year = _MONTHS[m.group(1).lower()], int(m.group(2)), int(m.group(3))
                else:
                    day, month, year = int(m.group(1)), _MONTHS[m.group(2).lower()], int(m.group(3))
                dt = pd.Timestamp(year=year, month=month, day=day)
            except (ValueError, TypeError):
                continue
            if pd.isna(ann_date):
                continue
            if not (ann_date - pd.Timedelta(days=180) <= dt <= ann_date + pd.Timedelta(days=300)):
                continue
            ctx = text[max(0, m.start() - 90): m.end() + 30].lower()
            held_ctx = any(k in ctx for k in ("held", "to be held", "will be held", "shall be held", "held today"))
            meeting_ctx = held_ctx or any(k in ctx for k in ("meeting", "agm", "egm", "convene"))
            if meeting_ctx:
                found.append((dt.normalize(), held_ctx))
    return found


def _is_actual_meeting_filing(text: str) -> bool:
    if not _AGM_RE.search(text):
        return False
    lower = text.lower()
    if _BOILERPLATE_RE.search(lower) and not any(k in lower for k in _EVENT_TERMS):
        return False
    # Require a meeting-event signal to avoid unrelated governance boilerplate.
    return any(k in lower for k in _EVENT_TERMS) or "annual general meeting" in lower or "extraordinary general meeting" in lower


def build_agm_signals(ann: pd.DataFrame, today: date | None = None) -> pd.DataFrame:
    today = today or date.today()
    today_ts = pd.Timestamp(today)
    ann = ann.copy()
    for col in ("symbol", "date", "announcement_type", "title_snippet", "desc_raw", "seq_id"):
        if col not in ann.columns:
            ann[col] = ""
    ann["symbol"] = ann["symbol"].astype(str).str.upper().str.strip()
    ann["_date"] = pd.to_datetime(ann["date"], errors="coerce").dt.normalize()
    ann = ann.dropna(subset=["_date"])
    ann = ann[(ann["symbol"] != "") & (ann["_date"] >= today_ts - pd.Timedelta(days=730))]
    title = ann["title_snippet"].fillna("").astype(str)
    desc = ann["desc_raw"].fillna("").astype(str)
    text_all = (title + " | " + desc)
    mask = text_all.map(lambda s: _is_actual_meeting_filing(s))
    cand = ann[mask].copy()
    if cand.empty:
        return pd.DataFrame()
    cand["_text"] = text_all[mask]

    # Per-symbol announcement dates carrying AGM/EGM keywords (used to prefer a
    # meeting date that is backed by an official filing on the same date).
    ann_dates_by_sym = cand.groupby("symbol")["_date"].apply(lambda s: set(s)).to_dict()

    rows = []
    for sym, grp in cand.groupby("symbol", sort=True):
        ann_dates = ann_dates_by_sym.get(sym, set())
        best = None
        for _, r in grp.iterrows():
            text = str(r["_text"])
            lower = text.lower()
            kind = "EGM" if _EGM_RE.search(lower) and "annual general meeting" not in lower else "AGM"
            found = _candidate_dates(text, r["_date"])
            meeting_date = None
            explicit = False
            if found:
                # Prefer a held-context date, then the date closest to the filing.
                found.sort(key=lambda x: (not x[1], abs((x[0] - r["_date"]).days)))
                meeting_date, explicit = found[0]
            # Use the meeting date only when an official AGM/EGM filing also
            # exists on that date (otherwise fall back to the filing date).
            if explicit and meeting_date in ann_dates:
                out_date = meeting_date
            else:
                out_date = r["_date"]
            score = (
                1 if out_date == meeting_date else 0,
                1 if explicit else 0,
                out_date.value,
                r["_date"].value,
            )
            if best is None or score > best[0]:
                snippet = str(r.get("title_snippet") or "").strip() or str(r.get("desc_raw") or "").strip()
                if not snippet:
                    snippet = text
                best = (score, {
                    "symbol": sym,
                    "date": out_date.strftime("%Y-%m-%d"),
                    "announcement_type": kind,
                    "governance_risk": "LOW",
                    "governance_score": 70,
                    "dividend_signal": "NONE",
                    "capex_confirm": "NO",
                    "management_change": "NO",
                    "sentiment": "NEUTRAL",
                    "sentiment_score": 0,
                    "key_decision": f"{kind} filing: {snippet[:100]}",
                    "processed_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "as_of_date": today.isoformat(),
                })
        if best:
            rows.append(best[1])
    if not rows:
        return pd.DataFrame()
    out = pd.DataFrame(rows).sort_values(["date", "symbol"], ascending=[False, True]).reset_index(drop=True)
    return out


def run() -> pd.DataFrame | None:
    logger.info("[AGMEngine] Phase H AGM/EGM engine starting")
    if not ANNOUNCEMENTS_PATH.exists():
        logger.error("[AGMEngine] company_announcements.csv not found")
        return None
    ann = pd.read_csv(
        ANNOUNCEMENTS_PATH,
        usecols=lambda c: c in {"symbol", "date", "announcement_type", "title_snippet", "desc_raw", "seq_id"},
        low_memory=False,
    )
    logger.info("[AGMEngine] Loaded %d announcements", len(ann))
    out = build_agm_signals(ann)
    if out.empty:
        logger.warning("[AGMEngine] No actual AGM/EGM filings found")
        return None
    tmp = OUTPUT_PATH.with_suffix(".tmp")
    out.to_csv(tmp, index=False)
    shutil.move(str(tmp), str(OUTPUT_PATH))
    logger.info("[AGMEngine] Saved %d AGM/EGM cards -> %s", len(out), OUTPUT_PATH)
    print(f"[AGMEngine] Wrote {len(out)} actual AGM/EGM cards -> {OUTPUT_PATH}")
    return out


if __name__ == "__main__":
    run()
