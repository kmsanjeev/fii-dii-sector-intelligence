"""Stock Page Data Audit Harness — Phase 0 (FIX-29/FIX-30).

Promoted from the 150-stock audit scripts so the same 30-check audit can be
re-run before/after the engine fixes and diffed against the baseline.

Usage:
  py -3.11 scripts/audit_stock_page.py run --mode offline --cache-dir <dir> --universe-file <csv> --output-dir <dir> --tag 2026-12-27 --audit-date 2026-12-26
  py -3.11 scripts/audit_stock_page.py run --mode live --cache-dir <dir> --api-base http://127.0.0.1:8001 --output-dir <dir>
  py -3.11 scripts/audit_stock_page.py diff --baseline <verdict_before.csv> --current <verdict_after.csv> --output <diff.csv>
  py -3.11 scripts/audit_stock_page.py fixtures

Modes:
  offline : never calls network; requires pre-populated cache files (api_*.json,
            ca_*.json, screener_*.html) for every symbol.
  live    : fetches missing/stale cache files from the local backend API and
            Screener.in (consolidated, standalone fallback when consolidated is
            blank/older); existing cache files are reused unless --refresh.
  fixtures: offline self-check of pure parser/diff fixture contracts.

Read-only with respect to repo data; writes only to --output-dir (and cache-dir
in live mode). External observations (Screener) are secondary evidence.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pandas as pd
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_UNIVERSE = ROOT / "scripts" / "audit_data" / "stock_page_audit_universe_150.csv"
DEFAULT_CACHE_DIR = ROOT / "data" / "cache" / "stock_page_audit"
DEFAULT_API_BASE = "http://127.0.0.1:8001"
UNIVERSE_LABELS = ("NIFTY50", "MIDCAP50", "SMALLCAP50")

# ── helpers (same semantics as baseline audit scripts) ──────────────────────

def pyval(v):
    if v is None:
        return None
    if isinstance(v, (pd.Timestamp, datetime)):
        return str(v)[:10]
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        return None if pd.isna(v) else float(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    try:
        if pd.isna(v):
            return None
    except Exception:
        pass
    return v

def fnum(v):
    v = pyval(v)
    return None if v is None or isinstance(v, str) else float(v)

def pct_diff(a, b):
    a, b = fnum(a), fnum(b)
    if a is None or b is None or b == 0:
        return None
    return round((a - b) / abs(b) * 100, 2)

def diff(a, b):
    a, b = fnum(a), fnum(b)
    if a is None or b is None:
        return None
    return round(a - b, 4)

def last_q_dates():
    return ["2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]

def window_from_date(ds):
    dt = pd.Timestamp(ds)
    m, y = dt.month, dt.year
    if m == 3: q, fy = 4, y
    elif m == 6: q, fy = 1, y + 1
    elif m == 9: q, fy = 2, y + 1
    elif m == 12: q, fy = 3, y + 1
    else: return None
    return f"Q{q}FY{str(fy)[-2:]}"


# ── cache/fetch helpers ─────────────────────────────────────────────────────
SCREENER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml",
}

def _norm_sym_file(sym: str) -> str:
    return str(sym).replace("&", "_")

def cache_paths(cache_dir: Path, sym: str):
    ns = _norm_sym_file(sym)
    return (cache_dir / f"api_{sym}.json", cache_dir / f"ca_{ns}.json", cache_dir / f"screener_{ns}.html")

def _screener_latest_period_label(html_path: Path) -> str | None:
    try:
        soup = BeautifulSoup(html_path.read_text(encoding="utf-8", errors="replace"), "lxml")
    except Exception:
        return None
    sec = soup.select_one("section#quarters")
    if not sec or not sec.select_one("table"):
        return None
    hdr = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)) for c in sec.select_one("table").select("tr")[0].find_all(["th", "td"])]
    periods = [h for h in hdr[1:] if re.match(r"[A-Za-z]{3}\s+\d{4}", h)]
    if not periods:
        return None
    return periods[-1]

def _period_label_to_ts(label: str | None) -> pd.Timestamp | None:
    if not label:
        return None
    m = re.match(r"([A-Za-z]{3})\s+(\d{4})", label.replace(" (S)", ""))
    if not m:
        return None
    try:
        return pd.Timestamp(f"{m.group(1)} 1 {m.group(2)}") + pd.offsets.MonthEnd(0)
    except Exception:
        return None

def screener_page_is_usable(path: Path, audit_dt: pd.Timestamp) -> bool:
    if not path.exists() or path.stat().st_size < 20_000:
        return False
    try:
        soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="replace"), "lxml")
    except Exception:
        return False
    ratios = {}
    for li in soup.select("ul#top-ratios li"):
        n, v = li.select_one(".name"), li.select_one(".value")
        if n and v:
            ratios[re.sub(r"\s+", " ", n.get_text(" ", strip=True))] = v.get_text(" ", strip=True)
    if not re.search(r"\d", str(ratios.get("Current Price", ""))):
        return False
    latest = _period_label_to_ts(_screener_latest_period_label(path))
    if latest is None:
        return False
    # expected latest filed quarter is within ~8 months of audit date
    return (audit_dt - latest).days <= 240

def screener_source_basis(path: Path) -> str:
    """Return CONSOLIDATED or STANDALONE_FALLBACK from a Screener page.

    Screener serves consolidated pages with data-consolidated="true"; the
    standalone fallback page (also when a company has no consolidated view)
    omits that attribute. This reproduces the baseline 150-stock basis notes
    from the cached HTML without a hard-coded per-symbol list.
    """
    try:
        html = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return "CONSOLIDATED"
    if 'data-consolidated="true"' in html:
        return "CONSOLIDATED"
    if "Quarterly Results" in html or 'id="quarters"' in html or "View Consolidated" in html:
        return "STANDALONE_FALLBACK"
    return "CONSOLIDATED"

def _fetch_screener(sym: str, path: Path, audit_dt: pd.Timestamp, delay_s: float = 3.0, retries: int = 4) -> str | None:
    """Fetch a usable Screener page (consolidated, then standalone fallback).

    Returns the source basis when saved, or None if every attempt failed.
    """
    urls = [
        f"https://www.screener.in/company/{quote(sym, safe='')}/consolidated/",
        f"https://www.screener.in/company/{quote(sym, safe='')}/",
    ]
    tmp = path.with_suffix(".tmp")
    for idx, url in enumerate(urls):
        for attempt in range(retries):
            try:
                r = requests.get(url, headers=SCREENER_HEADERS, timeout=30)
                if r.ok and len(r.content) > 20_000:
                    tmp.write_bytes(r.content)
                    if screener_page_is_usable(tmp, audit_dt):
                        tmp.replace(path)
                        return screener_source_basis(path)
                    break  # try standalone/default fallback
                if r.status_code == 429:
                    time.sleep(12 + attempt * 8)
                    continue
            except Exception:
                time.sleep(5 + attempt * 5)
        time.sleep(delay_s)
    if tmp.exists():
        tmp.unlink()
    return None

def ensure_caches(spec: pd.DataFrame, cache_dir: Path, mode: str, api_base: str, audit_dt: pd.Timestamp,
                  refresh: bool = False, screener_delay: float = 3.0) -> None:
    """Ensure API/CA/Screener cache files exist for every universe symbol.

    Offline mode never performs network I/O and fails when any required file is
    missing. Live mode fetches missing/refresh targets into cache_dir.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    missing = []
    meta_path = cache_dir / "cache_meta.json"
    meta = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    for sym in spec["symbol"].astype(str).tolist():
        ap, cp, sp = cache_paths(cache_dir, sym)
        missing_sym = []
        if refresh or not (ap.exists() and ap.stat().st_size > 10):
            if mode == "offline":
                missing_sym.append(ap.name)
            else:
                try:
                    r = requests.get(f"{api_base.rstrip('/')}/api/stocks/{quote(sym, safe='')}", timeout=35)
                    if r.ok and len(r.content) > 500:
                        payload = json.loads(r.content.decode("utf-8"))
                    else:
                        payload = {"symbol": sym, "_http_error": r.status_code, "_error_text": r.text[:500]}
                    ap.write_text(json.dumps(payload), encoding="utf-8")
                except Exception as exc:
                    ap.write_text(json.dumps({"symbol": sym, "_error": repr(exc)[:300]}), encoding="utf-8")
        if refresh or not (cp.exists() and cp.stat().st_size > 2):
            if mode == "offline":
                missing_sym.append(cp.name)
            else:
                try:
                    r = requests.get(f"{api_base.rstrip('/')}/api/stocks/{quote(sym, safe='')}/corporate-actions", timeout=25)
                    payload = r.json() if r.ok else {"_http_error": r.status_code}
                    cp.write_text(json.dumps(payload), encoding="utf-8")
                except Exception as exc:
                    cp.write_text(json.dumps({"_error": repr(exc)[:200]}), encoding="utf-8")
        if refresh or not screener_page_is_usable(sp, audit_dt):
            if mode == "offline":
                if not sp.exists():
                    missing_sym.append(sp.name)
            else:
                basis = _fetch_screener(sym, sp, audit_dt, delay_s=screener_delay)
                if basis is None:
                    missing_sym.append(sp.name)
                else:
                    meta.setdefault("screener_basis", {})[sym] = basis
        if missing_sym:
            missing.append((sym, missing_sym))
    if missing:
        raise FileNotFoundError(f"Missing cache files for {len(missing)} symbols ({mode} mode): {missing[:8]}")
    if mode == "live":
        meta["fetched_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        meta_path.write_text(json.dumps(meta, indent=1), encoding="utf-8")

# ── report builders (metrics from baseline 150-stock verdict) ───────────────
def _normalise_raw(raw: pd.DataFrame, cache_dir: Path | None = None) -> pd.DataFrame:
    df = raw.copy()
    df["universe"] = df.get("universe", "ALL").astype(str).str.upper()
    if "api_payload_error" not in df.columns:
        df["api_payload_error"] = None
    if "technical_api_vs_recompute" not in df.columns:
        df["technical_api_vs_recompute"] = df["technical_api_mismatch_fields"].apply(lambda x: "PASS" if int(x) == 0 else "FAIL")
    df["pub_actual_match"] = df["public_pct_is_actual_public"].map({True: True, False: False})
    basis = {}
    if cache_dir is not None and (cache_dir / "cache_meta.json").exists():
        try:
            basis = json.loads((cache_dir / "cache_meta.json").read_text(encoding="utf-8")).get("screener_basis", {})
        except Exception:
            basis = {}
    def _basis(sym):
        if cache_dir is not None:
            _, _, sp = cache_paths(cache_dir, sym)
            if sp.exists():
                return screener_source_basis(sp)
        return basis.get(sym, "CONSOLIDATED")
    df["screener_source_basis"] = df["symbol"].map(_basis)
    return df

def build_verdict(all_df: pd.DataFrame) -> pd.DataFrame:
    all_df = all_df.copy()
    for u in UNIVERSE_LABELS:
        if u not in set(all_df["universe"].unique()):
            all_df = pd.concat([all_df, all_df.iloc[0:0]], ignore_index=True)
    U = {u: all_df[all_df["universe"] == u].copy() for u in UNIVERSE_LABELS}
    U["ALL_150"] = all_df

    def C(pass_n=0, fail_n=0, warn_n=0, missing_n=0, na_n=0):
        return {"pass": int(pass_n), "fail": int(fail_n), "warn": int(warn_n), "missing": int(missing_n), "na": int(na_n)}

    def m_count(cond):
        return int(pd.Series(cond).fillna(False).sum())

    def truthy(s):
        return s.fillna(False).astype(bool)

    def pct(num, den):
        return round(100.0 * num / den, 1) if den else None

    metrics = []

    def add_metric(category, metric_id, check, fn, problem, root_cause, solution, evidence):
        counts = {u: fn(df) for u, df in U.items()}
        metrics.append({"category": category, "metric_id": metric_id, "check": check, "counts": counts,
                        "problem": problem, "root_cause": root_cause, "solution": solution, "evidence": evidence})

    # ---------- per-universe metric functions ----------
    add_metric("price", "price_match", "Close / prev / 1D% / volume vs NSE bhavcopy 24-Dec-2026",
        lambda d: C(pass_n=m_count(d.price_check.eq("PASS")), fail_n=m_count(d.price_check.eq("FAIL")), missing_n=m_count(d.price_check.eq("MISSING"))),
        "Price data is accurate where API coverage exists; only BIRET (smallcap sample) is missing from API.",
        "None for price engine; BIRET excluded from equity master/adjusted universe",
        "Keep price engine; add REIT/trust-unit coverage or explicit N/A messaging", "NSE bhavcopy 2026-12-24")

    add_metric("technical", "technical_match", "DMA/RSI/MACD/ATR/Bollinger/ADX/OBV/52W independent recompute & API match",
        lambda d: C(pass_n=m_count(d.technical_check.eq("PASS") & d.technical_api_mismatch_fields.eq(0)), missing_n=m_count(d.technical_check.eq("MISSING")), fail_n=m_count(d.technical_check.eq("FAIL") | ((d.technical_check.eq("PASS")) & (d.technical_api_mismatch_fields != 0)))),
        "Technical indicators exact across all covered stocks in all three universes.",
        "None", "Preserve technical engine; include it in daily regression gate", "last 252 adjusted parquet files vs API technical")

    add_metric("fno", "fno_match", "F&O futures OI/1D/5D/close/expiry/contract/signal vs NSE F&O bhavcopy",
        lambda d: C(pass_n=m_count(d.fno_status.eq("PASS")), fail_n=m_count(d.fno_status.eq("FAIL") | d.fno_status.eq("FAIL_MISSING_OFFICIAL")), na_n=m_count(d.fno_status.eq("N/A") | d.fno_status.isna())),
        "All F&O-listed sample stocks pass (Nifty50 50, Midcap 30, Smallcap 5); non-F&O names are correctly N/A.",
        "None", "Preserve F&O engine; keep N/A classification for non-F&O symbols", "NSE fo_20261224 + 20261217/23 same contract")

    add_metric("corporate_actions", "ca_complete", "5Y supported corporate actions complete vs NSE official master",
        lambda d: C(pass_n=m_count(d.ca_status.eq("PASS")), fail_n=m_count(d.ca_status.eq("FAIL"))),
        "Corporate-actions card misses older annual dividends when classified as AGM_EGM; same pattern in all three universes (17/50, 17/50, 24/50).",
        "corporate_action_intelligence_engine checks AGM keyword before dividend parsing, classifies 'AGM/Dividend' as AGM_EGM; stocks.py default endpoint types exclude AGM_EGM",
        "Classify event types by priority (split/bonus/dividend/buyback/rights then AGM flag separately); store secondary agm_flag; include DEMERGER/INTEREST or document scope; add regression test on APOLLOHOSP/TCS/HINDUNILVR",
        "nse_corporate_actions_derived.csv vs /api/stocks/{s}/corporate-actions")

    add_metric("scores", "scores_math", "Price score, Bull Run composite & ML output math",
        lambda d: C(pass_n=m_count(d.scores_status.eq("PASS") & d.ml_match.eq(True)), fail_n=m_count((d.scores_status.eq("FAIL") | d.ml_match.eq(False)) & d.api_payload_error.isna()), missing_n=m_count(d.api_payload_error.notna())),
        "Arithmetic is correct everywhere data exists; momentum inputs are wrong for bonus/split stocks (next row).",
        "No arithmetic error; input integrity issue in momentum", "Preserve score formulas; fix momentum source; add unit tests", "price_momentum.csv, bull_run_probability.csv, ml_scores_combined.csv")

    add_metric("momentum", "momentum_ca", "Momentum raw vs adjusted: BONUS/SPLIT in lookback",
        lambda d: C(pass_n=m_count(~truthy(d.momentum_ca_distortion)), fail_n=m_count(truthy(d.momentum_ca_distortion))),
        "Raw bhavcopy corrupts returns for bonus/split names in every universe: 3 Nifty50, 2 Midcap, 2 Smallcap materially (>5pp; max 146.6pp MCX).",
        "price_momentum_engine.py reads raw NSE bhavcopy instead of adjusted_equity; trading-day lookbacks split/bonus events unadjusted",
        "Use adjusted_equity/stock_history for all return calculations (or apply adjustment factors); recompute price_score and Bull Run; add tests TECHM/KOTAKBANK/MCX/TDPOWERSYS/LICI",
        "raw API returns vs adjusted stock_history calendar returns")

    add_metric("momentum", "momentum_label", "Trading-day lookbacks labelled 30/90/365D (non-CA)",
        lambda d: C(pass_n=m_count(~truthy(d.momentum_label_flag) & ~truthy(d.momentum_ca_distortion)), warn_n=m_count(truthy(d.momentum_label_flag) & ~truthy(d.momentum_ca_distortion))),
        "Even without CA, 22/43/65/252 trading-day windows are shown as 30D/60D/90D/365D and exceed 1pp vs calendar returns in most stocks.",
        "price_momentum_engine LOOKBACKS dict uses trading days with calendar labels",
        "Either compute calendar-day returns at exact target dates or rename labels explicitly ('~22 sessions') and document; keep both if needed", "adjusted stock_history calendar returns")

    add_metric("fundamentals", "fund_freshness", "Fundamentals fresh vs stale/missing (latest quarter Sep-2026)",
        lambda d: C(fail_n=m_count(d.fund_status.eq("FAIL_STALE")), missing_n=m_count(d.fund_status.eq("FAIL_MISSING")), pass_n=m_count(d.fund_status.eq("PASS"))),
        "0/150 stocks fresh. 131 stale 6-24 months; 19 have no fundamentals at all. Same across universes.",
        "financial_results_engine not in daily_refresh; XBRL bulk ingest stops 2024 for Nifty500; no Q1/Q2FY27 rows for any; banks/insurers/new listings taxonomy missing",
        "Schedule fundamentals acquisition; fix NSE XBRL corporate-results master windows & bank/insurance taxonomy; backfill Q2FY26-Q2FY27; add per-symbol freshness SLA",
        "quarterly_results.csv vs Screener latest Sep-2026")

    add_metric("fundamentals", "qr_labels", "Local QR window labels / date_start / filing_date correctness",
        lambda d: C(pass_n=m_count(d.qr_rows.gt(0) & d.qr_bad_window_label_count.eq(0) & d.qr_bad_date_start_count.eq(0) & d.qr_bad_filing_date_count.eq(0)),
                    fail_n=m_count(d.qr_rows.gt(0) & ((d.qr_bad_window_label_count > 0) | (d.qr_bad_date_start_count > 0) | (d.qr_bad_filing_date_count > 0))),
                    missing_n=m_count(d.qr_rows.eq(0))),
        "Most QR history has wrong FY window labels (e.g., Jun-2022 labelled Q4FY22) and yfinance fallback rows use wrong date_start/filing_date.",
        "financial_results_engine derives window_label/date_start from filing windows rather than period end; yfinance fallback fills quarter-end dates",
        "Derive quarter label from date_end deterministically; use filing date from XBRL context; drop malformed rows; add validation tests",
        "quarterly_results.csv")

    add_metric("fundamentals", "ttm_contiguous", "TTM 4 contiguous quarters (Consolidated preference)",
        lambda d: C(pass_n=m_count(d.ttm_contiguous.eq(True)), fail_n=m_count(d.ttm_contiguous.eq(False)), missing_n=m_count(d.ttm_contiguous.isna())),
        "71% of populated TTM histories are non-contiguous (tail(4) after filtering without continuity check). All universes affected.",
        "valuation_engine._compute_ttm takes tail(4) without requiring 4 consecutive quarters; QR gaps + mixed standalone/consolidated",
        "Require 4 contiguous quarter-end periods (80-100 day gaps) ending latest quarter; reject/flag stale otherwise; never compute score from partial TTM",
        "valuation_engine.py:100-156; quarterly_results.csv")

    add_metric("fundamentals", "basis_mixed", "Statement basis mixing (Standalone + Consolidated)",
        lambda d: C(pass_n=m_count(d.qr_rows.gt(0) & ~truthy(d.qr_basis_mixed)), fail_n=m_count(d.qr_rows.gt(0) & truthy(d.qr_basis_mixed)), missing_n=m_count(d.qr_rows.eq(0))),
        "88% of populated stocks mix Standalone and Consolidated rows in the same series (38/44 midcap, 37/45 smallcap, 41/42 Nifty50).",
        "financial_results_engine dedupe/save merges statements without basis separation; valuation chooses consolidated only if present",
        "Store separate basis column with strict preference; keep consolidated series canonical; do not concatenate bases; backfill both where needed", "quarterly_results.csv")

    add_metric("fundamentals", "ttm_vs_qr", "API TTM revenue vs current local QR last-4 TTM (>1% diff)",
        lambda d: C(pass_n=m_count(pd.to_numeric(d.api_vs_qr_ttm_rev_diff_pct, errors="coerce").abs() <= 1),
                    fail_n=m_count(pd.to_numeric(d.api_vs_qr_ttm_rev_diff_pct, errors="coerce").abs() > 1),
                    missing_n=m_count(pd.to_numeric(d.api_vs_qr_ttm_rev_diff_pct, errors="coerce").isna())),
        "92% of populated APIs still serve a valuation_scores artifact computed before the Dec-25 QR refresh (mtime Jul-3 vs Dec-25); only 3/42 Nifty50 match.",
        "valuation_scores.csv not rebuilt after quarterly_results update; job not scheduled",
        "Rebuild valuation_scores on each QR refresh; add timestamp/version and hash coupling; gate API on same snapshot version", "valuation_scores.csv vs quarterly_results.csv")

    add_metric("fundamentals", "ttm_vs_screener", "API TTM revenue vs Screener 4Q sum at API as_of (>10% diff)",
        lambda d: C(pass_n=m_count(pd.to_numeric(d.api_ttm_vs_screener_same_period_rev_diff_pct, errors="coerce").abs() <= 10),
                    fail_n=m_count(pd.to_numeric(d.api_ttm_vs_screener_same_period_rev_diff_pct, errors="coerce").abs() > 10),
                    missing_n=m_count(pd.to_numeric(d.api_ttm_vs_screener_same_period_rev_diff_pct, errors="coerce").isna())),
        "99% of populated APIs have TTM revenue off by >10% even at their own as_of date; typical TTM is a partial period (e.g., TCS 128k vs 252k, HCLTECH 25.9k vs 138k).",
        "TTM built from incomplete mixed QR tail rows + stale artifact", "Require complete contiguous 4Q; rebuild from canonical QR; use EPS/attributable PAT consistently; validate against independent calculation", "Screener 4Q quarterly table; quarterly_results.csv")

    add_metric("fundamentals", "qtr_growth", "Quarterly growth tiles fresh vs latest Q2FY27 YoY",
        lambda d: C(fail_n=m_count(d.qtr_sales_growth_api.notna()), missing_n=m_count(d.qtr_sales_growth_api.isna())),
        "Growth tiles show Q4FY26 vs Q4FY25 (2 quarters stale) or blank; not current Q2FY27 growth.",
        "API fundamentals consume stale valuation_scores/QR", "Compute growth from current contiguous QR and display period/quarter explicitly", "Screener latest quarter vs API")

    add_metric("valuation", "pe_mismatch", "P/E at current price vs Screener (>10% diff)",
        lambda d: C(pass_n=m_count(pd.to_numeric(d.pe_diff_pct, errors="coerce").abs() <= 10),
                    fail_n=m_count(pd.to_numeric(d.pe_diff_pct, errors="coerce").abs() > 10),
                    missing_n=m_count(pd.to_numeric(d.pe_diff_pct, errors="coerce").isna())),
        "~82% of comparable P/Es differ >10% vs Screener (median ~+20%): stale June prices + partial TTM/earnings artifacts.",
        "valuation_scores.csv mtime 2026-07-03; TTM partial; shares/EPS derived inconsistently", "Rebuild P/E as CMP × shares / contiguous TTM attributable profit (or CMP / TTM EPS); expire if price/as_of stale; verify against independent source", "valuation_scores.csv vs Screener 26-Dec-2026")

    add_metric("valuation", "roe_netmargin", "ROE is net margin mislabeled as ROE",
        lambda d: C(fail_n=m_count(d.api_roe.notna() & truthy(d.roe_is_net_margin)), missing_n=m_count(d.api_roe.isna()), pass_n=m_count(d.api_roe.notna() & ~truthy(d.roe_is_net_margin))),
        "100% of stocks with ROE (131/131) have roe_pct == profit_ttm/revenue_ttm (net margin), not ROE (TCS 19.0 vs 51.8; NESTLEIND 14.4 vs 74.2; TITAN 4.8 vs 37.7).",
        "valuation_engine.py:232 explicitly sets roe_pct = net margin 'for API compat'; stocks.py sector peer valuation reuses same column",
        "Rename field to net_margin_pct; compute true ROE = attributable TTM PAT / average or period equity from balance sheet; recompute peer ROE & valuation score; remove legacy mislabeled field", "valuation_engine.py:223-233,254-256; stock_intelligence UNTRUSTED_SOURCE")

    add_metric("valuation", "ext_fin", "Extended financials stale (as_of 2024-12-31)",
        lambda d: C(fail_n=m_count(d.ext_as_of.notna()), missing_n=m_count(d.ext_as_of.isna()), pass_n=0),
        "Every populated extended_financials row in all universes is as_of 2024-12-31 (725 days stale): OPM, ROCE, book value, total equity, sales CAGR.",
        "extended_financials_engine not scheduled and XBRL balance-sheet fetch stale; parser also has context/unit corruption (INFY BV 2.42 vs 244, ROCE 3254.89 vs 40)",
        "Re-run extended financials from latest XBRL balance sheet (Sep-2026) with corrected taxonomy/units and balance-sheet validation; include in freshness gate", "extended_financials.csv vs Screener")

    add_metric("valuation", "ext_anomaly", "Extended financials anomalies vs Screener (>25% BV, >10pp ROCE, >5pp OPM)",
        lambda d: C(pass_n=m_count(d.ext_as_of.notna() & ~truthy(d.extended_fin_anomaly)), fail_n=m_count(d.ext_as_of.notna() & truthy(d.extended_fin_anomaly)), missing_n=m_count(d.ext_as_of.isna())),
        "Value anomalies occur in all three universes (Nifty50 21/41, Midcap 16/44, Smallcap 23/45 with at least one anomaly).",
        "Parser context/units mixing + stale data (e.g., INFY, TECHM, BSE, NESTLEIND, HINDALCO)",
        "Rebuild parser with strict XBRL tag/unit/context validation and reconciliation checks (equity>0, capital employed>equity, ratios sane); fail closed to null on invalid", "extended_financials.csv vs Screener")

    add_metric("valuation", "val_nan_bug", "Valuation score growth_score NaN->100 bug",
        lambda d: C(fail_n=m_count(d.val_growth_nan_bug.eq(True)), missing_n=m_count(d.valuation_score_api.isna()), pass_n=0),
        "100% of populated valuation scores (131/131) use growth_score=100 when yoy_profit_pct is null (+10 artificial points).",
        "valuation_engine.py:259-261 `if v else 50` treats NaN as truthy; min(100, 50+NaN)=100",
        "Use explicit pd.isna default 50; require real yoy growth; recompute all scores; add unit tests for NaN/null", "valuation_engine.py:259-268")

    add_metric("valuation", "val_label_flip", "Valuation label flips after fixing NaN default (holding other stale inputs constant)",
        lambda d: C(fail_n=m_count(d.val_label_flipped.eq(True)), pass_n=m_count(d.val_label_flipped.eq(False)), missing_n=m_count(d.val_label_flipped.isna())),
        "43.5% of populated scores (57/131) change label bucket when the +10 inflation is removed (INFY CHEAP_QUALITY->FAIR_VALUE, RELIANCE FAIR_VALUE->MODERATE).",
        "Same NaN truthiness bug; plus invalid P/E and ROE inputs make true score meaningless", "Fix definitional inputs first, then rebuild valuation_score labels with calibrated thresholds; never expose label without input freshness", "valuation_scores.csv")

    add_metric("shareholding", "shp_fresh", "Shareholding latest quarter fresh vs Screener",
        lambda d: C(pass_n=m_count(d.shareholding_status.eq("PASS")), fail_n=m_count(d.shareholding_status.str.startswith("FAIL").fillna(False))),
        "0/150 fresh. 145 have Q4FY26 (Mar-2026) stale ~6 months; 5 unusable/old records (ADANIENT Q1FY14, TRENT Q3FY13, MCX Q4FY18, AFCONS 31-Oct-2024, BIRET missing).",
        "shareholding_engine not in daily_refresh; last run Jul-8; Q1/Q2FY27 windows never fetched; parse errors",
        "Schedule SHP acquisition and backfill Q1/Q2FY27; validate dates; reject old/missing records; expose freshness SLA", "quarterly_shp.csv vs Screener Sep/Oct/Dec-2026")

    add_metric("shareholding", "public_pct", "public_pct matches actual public float",
        lambda d: C(pass_n=m_count(d.pub_actual_match.eq(True)), fail_n=m_count(d.pub_actual_match.eq(False)), missing_n=m_count(d.pub_actual_match.isna())),
        "0/146 comparable stocks match actual public float; 146 use non-promoter proxy (~100-promoter). Banks show 100% public vs actual 5-25%.",
        "shareholding_engine stores master public_master_pct/non-promoter as public_pct instead of XBRL PublicShareholding; parser context issue",
        "Parse PublicShareholding category precisely; validate category sum ~100; store non_promoter separately; add tests (HDFCBANK, AXISBANK, RELIANCE)", "quarterly_shp.csv / holding_trends.csv vs Screener")

    add_metric("shareholding", "shp_same_q", "Same-quarter promoter/FII/DII match Screener within 0.2pp",
        lambda d: C(pass_n=m_count(pd.to_numeric(d.shp_same_qtr_max_diff_pp, errors="coerce") <= 0.2),
                    fail_n=m_count(pd.to_numeric(d.shp_same_qtr_max_diff_pp, errors="coerce") > 0.2),
                    missing_n=m_count(pd.to_numeric(d.shp_same_qtr_max_diff_pp, errors="coerce").isna())),
        "136/145 comparable stocks (93.8%) match within 0.2pp; 9 fail >0.2pp (7 Nifty50, 2 Midcap, 0 Smallcap), errors up to 11.94pp (DRREDDY FII; HINDALCO, GRASIM, ASTRAL, COLPAL) from XBRL context/category mapping.",
        "shareholding_engine XBRL context map picks wrong FII/DII bucket for some filings", "Rework SHP XBRL parser with category-code mapping and sum/consistency validation; add regression fixtures", "quarterly_shp.csv vs Screener same quarter")

    add_metric("shareholding", "ht_bad_dates", "holding_trends non-quarter-end quarter dates",
        lambda d: C(pass_n=m_count(d.ht_bad_quarters.fillna("").eq("")), fail_n=m_count(~d.ht_bad_quarters.fillna("").eq(""))),
        "17% of stocks (26/150) have filing/submission dates mistaken for quarter-end dates (RELIANCE 29-Oct-2024, JIOFIN 21-Apr-2026, HDFCBANK 28-Aug-2025).",
        "holding_trends quarter_end parsing uses NSE SHP master date/submission date in some rows; also stale source", "Parse quarter end from XBRL period end; validate month-end quarter; reject invalid rows; rebuild holding_trends from clean quarterly_shp", "holding_trends.csv")

    add_metric("shareholding", "ht_missing_recent", "holding_trends missing Sep-2026 (latest) quarter",
        lambda d: C(pass_n=m_count(~truthy(d.ht_missing_recent_quarters.fillna("").str.contains("Q2FY27"))), fail_n=m_count(truthy(d.ht_missing_recent_quarters.fillna("").str.contains("Q2FY27")))),
        "100% missing Q2FY27 (Sep-2026); 96% also missing Q1FY27 (some carry bogus Q1FY27 from April dates).",
        "shareholding/holding_trends not scheduled since Jul-2026", "Schedule quarterly refresh and backfill latest two quarters; regenerate holdings trends/deltas", "holding_trends.csv vs Screener")

    add_metric("key_levels", "kl_stale", "Key levels as_of = latest session (2026-12-24)",
        lambda d: C(pass_n=m_count(d.key_levels_status.eq("PASS")), fail_n=m_count(d.key_levels_status.eq("FAIL_STALE")), missing_n=m_count(d.key_levels_status.eq("FAIL_MISSING"))),
        "149/150 stale as_of 2026-06-30 (177 days); BIRET missing. 100% of covered stocks stale.",
        "key_levels_engine not in daily_refresh or data_ops; key_levels.csv mtime 2026-07-04", "Add key_levels to daily pipeline after technicals; gate display on as_of == latest trading date; recompute daily", "key_levels.csv vs NSE last session")

    add_metric("key_levels", "kl_inconsistent", "Stale key levels inconsistent with live CMP (S1/entry/stop above CMP or R1 below CMP)",
        lambda d: C(pass_n=m_count(d.key_levels_status.eq("FAIL_STALE") & ~(truthy(d.kl_support_above_cmp) | truthy(d.kl_entry_above_cmp) | truthy(d.kl_stop_above_cmp) | truthy(d.kl_res_1_below_cmp))),
                    fail_n=m_count(truthy(d.kl_support_above_cmp) | truthy(d.kl_entry_above_cmp) | truthy(d.kl_stop_above_cmp) | truthy(d.kl_res_1_below_cmp)),
                    missing_n=m_count(d.key_levels_status.eq("FAIL_MISSING"))),
        "At least one key level is on the wrong side of live CMP for 90.7% of stocks (135/150; 1 missing): 80% Nifty50, 96% Midcap, 94% Smallcap (e.g., Midcap S1 above CMP in 33/50, entry-low above CMP in 35/50).",
        "Stale Jun-30 levels vs current CMP; UI only tiny 9px as-of caption", "Do not display actionable levels from stale key_levels; recompute daily and validate ordering (S1<CMP<R1, entry around CMP); add staleness guard in API/UI", "key_levels.csv vs live close")

    add_metric("news", "news_status", "News signal fresh vs 7-day card",
        lambda d: C(pass_n=m_count(d.news_status.eq("PASS")), fail_n=m_count(d.news_status.eq("FAIL_STALE")), missing_n=m_count(d.news_status.eq("MISSING"))),
        "0/150 have fresh news: 135 missing, 15 stale (~Jun-Jul 2026).",
        "news_sentiment_engine not scheduled since Jul-3; feeds stale", "Schedule news refresh; add source health check; hide/badge news card when stale", "news_signals.csv/news_sentiment.csv")

    add_metric("consensus", "consensus_status", "Multi-signal consensus fresh & well-formed",
        lambda d: C(pass_n=m_count(d.consensus_status.eq("PASS")), fail_n=m_count(d.consensus_status.eq("FAIL_STALE")), missing_n=m_count(d.consensus_status.eq("MISSING"))),
        "0/150 fresh: 93 missing, 57 stale (as_of 2026-07-03); 5/150 malformed signals_used ('CONCALL||DEALS'); labels mostly NEUTRAL.",
        "consensus_engine not scheduled; join bug leaves empty token; inputs news/deals stale", "Fix signal set join/serialization; schedule daily with fresh inputs; require minimum signal coverage; stale badge", "consensus_scores.csv")

    add_metric("agm", "agm_status", "AGM card is actual AGM/EGM & date matches NSE 2026 AGM announcement",
        lambda d: C(pass_n=m_count(d.agm_status.eq("PASS")), fail_n=m_count(d.agm_status.eq("FAIL_MISCLASSIFIED")), missing_n=m_count(d.agm_status.eq("MISSING"))),
        "0/150 actual AGM/EGM: 112 missing, 38 present but all misclassified (management change/acquisition/capex/fundraise/board outcome). All 148 covered by official 2026 AGM-related announcements; only 1 date coincidentally matches (LODHA, type FUNDRAISE).",
        "agm_intelligence_engine picks latest governance announcement instead of AGM/EGM filing; not scheduled since Jul-3", "Select AGM/EGM outcome/proceedings/voting filings for the most recent AGM; store real meeting date; fallback empty not unrelated governance; schedule refresh", "agm_signals.csv vs company_announcements.csv")

    add_metric("metadata", "cc_future", "corporate_confidence as_of_date in future",
        lambda d: C(pass_n=m_count(d.cc_status.eq("PASS")), fail_n=m_count(d.cc_status.eq("FAIL_FUTURE_ASOF")), missing_n=m_count(d.cc_status.eq("MISSING"))),
        "Every populated row (131/131) is future-dated 2026-12-30 due global max ex_date; 19 missing. data_status future limitation on 149/150.",
        "corporate_action_intelligence_engine.py:277 sets all rows as_of_date = signals.ex_date.max()", "Per-symbol as_of = run date or max action ex_date <= today; never global future ex-date; add temporal validity tests", "corporate_confidence_scores.csv, corporate_action_signals.csv")

    add_metric("metadata", "ds_coverage", "data_status covers all displayed datasets (fundamentals/valuation/shareholding/key_levels/news/consensus/agm)",
        lambda d: C(pass_n=m_count(d.data_status_covers_stale_sections.eq(True)), fail_n=m_count(d.data_status_covers_stale_sections.eq(False))),
        "0/150 data_status covers any of the stale fundamental/ownership/level/news datasets; reports EOD 2026-12-24 globally while sections are months stale.",
        "data_loader.freshness_for called with only 7 fresh datasets; UI has no per-section stale watermark", "Expand dataset registry to every rendered dataset; compute per-section freshness & limitations; surface stale badges/disable stale actionable cards", "API data_status + data_loader.py")

    add_metric("insights", "insights_stale", "Analyst insights use fresh fundamentals/ownership",
        lambda d: C(fail_n=m_count(d.insights_stale_inputs.eq(True)), pass_n=m_count(d.insights_stale_inputs.eq(False) & d.insights_count.gt(0)), missing_n=m_count(d.insights_count.eq(0))),
        "147/150 have stale prose; every stock with insights (147) cites stale valuation/ownership (rest are missing-data cases with 0-3 insights).",
        "backend/routers/stocks.py _generate_insights consumes stale fundamentals/shareholding without freshness guard", "Only generate/cite validated fresh fields; include data as_of/quarter or omit; invalidate insights cache when underlying snapshots change", "API analyst_insights")

    add_metric("coverage", "api_coverage", "Stock API & adjusted history coverage for index constituent",
        lambda d: C(pass_n=m_count(d.api_payload_error.isna() & d.technical_check.eq("PASS")), missing_n=m_count(d.api_payload_error.notna() | d.technical_check.eq("MISSING"))),
        "BIRET (Brookfield India Real Estate Trust) is a Nifty Smallcap 250 constituent but API returns 404 and has no adjusted/stock_history; platform universe excludes trust units.",
        "equity_master only includes active EQ series, excluding REIT/InvIT trust units; API lookup returns 404", "Add index-constituent coverage map for non-EQ series (REIT/InvIT) with dedicated fundamentals/price path or explicit out-of-scope disclosure; never silently 404", "NSE live smallcap250 list vs API/equity_master")

    add_metric("overall", "overall", "Overall per-stock audit status == FAIL (at least one high-severity section)",
        lambda d: C(pass_n=m_count(d.overall_status.eq("PASS")), fail_n=m_count(d.overall_status.eq("FAIL")), warn_n=m_count(d.overall_status.eq("WARN"))),
        "150/150 stocks fail at least one high-severity data-quality section across every universe.",
        "Systemic shared pipeline/engine defects (scheduling, XBRL normalization, definitional formulas, freshness contract)", "Implement engine-level rebuild (see reliable solution in report): scheduled fresh ingestion -> canonical normalization -> corrected definitions -> freshness gates/UI -> regression audit", "all evidence files")

    # ---------- build final verdict CSV ----------
    vrows = []
    for m in metrics:
        row = {"category": m["category"], "metric_id": m["metric_id"], "check": m["check"]}
        for u in ["NIFTY50", "MIDCAP50", "SMALLCAP50", "ALL_150"]:
            c = m["counts"][u]
            comp = c["pass"] + c["fail"] + c["warn"] + c["missing"]
            prob = c["fail"] + c["warn"] + c["missing"]
            pref = u.lower() if u != "ALL_150" else "all_150"
            row[f"{pref}_pass"] = c["pass"]; row[f"{pref}_fail"] = c["fail"]; row[f"{pref}_warn"] = c["warn"]
            row[f"{pref}_missing"] = c["missing"]; row[f"{pref}_na"] = c["na"]
            row[f"{pref}_problem_pct"] = pct(prob, comp) if comp else None
        probs = []
        for u in ["NIFTY50", "MIDCAP50", "SMALLCAP50"]:
            c = m["counts"][u]; comp = c["pass"] + c["fail"] + c["warn"] + c["missing"]; prob = c["fail"] + c["warn"] + c["missing"]
            probs.append((prob / comp if comp else 0))
        probs = []
        for u in ["NIFTY50", "MIDCAP50", "SMALLCAP50"]:
            c = m["counts"][u]; comp = c["pass"] + c["fail"] + c["warn"] + c["missing"]; prob = c["fail"] + c["warn"] + c["missing"]
            probs.append((prob / comp if comp else 0))
        if m["metric_id"] in ("price_match", "technical_match", "api_coverage"):
            pattern = "COVERAGE_GAP_SMALLCAP_ONLY"
        elif m["metric_id"] == "fno_match":
            pattern = "NO_PROBLEM_ALL_THREE"
        elif m["metric_id"] == "scores_math":
            pattern = "PARTIAL_SMALLCAP_NEW_LISTING"
        elif m["metric_id"] == "shp_same_q":
            pattern = "PARTIAL_NOT_ALL"
        elif all(p > 0.01 for p in probs): pattern = "YES_SAME_ALL_THREE"
        elif all(p <= 0.01 for p in probs): pattern = "NO_PROBLEM_ALL_THREE"
        else: pattern = "PARTIAL_NOT_ALL"
        row["same_problem_all_3_universes"] = pattern
        row["finding"] = m["problem"]
        row["root_cause"] = m["root_cause"]
        row["reliable_solution"] = m["solution"]
        row["evidence_source"] = m["evidence"]
        vrows.append(row)
    verdict = pd.DataFrame(vrows)
    return verdict

def build_summary(all_df: pd.DataFrame) -> pd.DataFrame:
    all_df = all_df.copy()
    compact = [
        ("universe", "universe"), ("symbol", "symbol"), ("company_name", "company_name"), ("sector_api", "sector"),
        ("cmp_api", "cmp_close_inr"), ("overall_status", "overall_audit_status"), ("fail_sections", "failed_sections"),
        ("api_payload_error", "api_payload_error"), ("screener_source_basis", "screener_source_basis"),
        ("price_check", "price_vs_nse_bhavcopy"), ("technical_check", "technical_vs_independent_recompute"),
        ("technical_api_vs_recompute", "technical_api_vs_independent_recompute"), ("fno_status", "fno_vs_nse_fno_bhavcopy"),
        ("ca_status", "corporate_actions_vs_nse"), ("ca_missing", "corporate_actions_missing_count"),
        ("scores_status", "score_math_status"), ("price_score_api", "price_score_api"), ("bull_run_score_api", "bull_run_score_api"),
        ("ml_bull_run_score", "ml_bull_run_score"), ("momentum_status", "momentum_status"),
        ("ret_30d_api", "ret_30d_api"), ("ret_30d_calendar", "ret_30d_calendar"), ("diff_30d_pp", "diff_30d_pp"),
        ("ret_90d_api", "ret_90d_api"), ("ret_90d_calendar", "ret_90d_calendar"), ("diff_90d_pp", "diff_90d_pp"),
        ("ret_365d_api", "ret_365d_api"), ("ret_365d_calendar", "ret_365d_calendar"), ("diff_365d_pp", "diff_365d_pp"),
        ("bonus_split_last_366d", "bonus_split_last_366d"),
        ("fund_status", "fundamentals_status"), ("api_fund_as_of", "api_fundamentals_as_of"),
        ("screener_latest_quarter", "screener_latest_quarter"), ("fund_vs_screener_latest_months_stale", "fundamentals_months_stale_vs_screener"),
        ("qr_latest_date", "local_qr_latest_date"), ("qr_latest_basis", "local_qr_latest_basis"),
        ("ttm_contiguous", "local_qr_ttm_contiguous"), ("api_revenue_ttm_cr", "api_revenue_ttm_cr"),
        ("screener_ttm_sales_cr", "screener_ttm_sales_cr"),
        ("api_ttm_vs_screener_same_period_rev_diff_pct", "api_ttm_vs_screener_4q_at_asof_rev_diff_pct"),
        ("api_vs_qr_ttm_rev_diff_pct", "api_ttm_vs_local_qr_last4_rev_diff_pct"),
        ("qtr_sales_growth_api", "qtr_sales_growth_api"), ("qtr_sales_yoy_screener_latest", "qtr_sales_yoy_screener_latest"),
        ("qtr_profit_growth_api", "qtr_profit_growth_api"), ("qtr_np_yoy_screener_latest", "qtr_np_yoy_screener_latest"),
        ("valuation_status", "valuation_status"), ("api_pe", "api_pe"), ("screener_pe", "screener_pe"), ("pe_diff_pct", "pe_diff_pct"),
        ("api_roe", "api_roe"), ("screener_roe", "screener_roe"), ("roe_diff_pp", "roe_diff_pp"),
        ("roe_is_net_margin", "roe_is_actually_net_margin"), ("api_roce", "api_roce"), ("screener_roce", "screener_roce"),
        ("roce_diff_pp", "roce_diff_pp"), ("api_bv", "api_book_value"), ("screener_bv", "screener_book_value"),
        ("bv_diff_pct", "book_value_diff_pct"), ("api_opm", "api_opm_pct"), ("screener_ttm_opm", "screener_ttm_opm_pct"),
        ("ext_as_of", "extended_fin_as_of"), ("ext_stale_days", "extended_fin_stale_days"),
        ("extended_fin_anomaly", "extended_fin_anomaly"), ("valuation_score_api", "valuation_score_api"),
        ("valuation_label_api", "valuation_label_api"), ("val_growth_nan_bug", "valuation_growth_nan_bug"),
        ("val_score_corrected", "valuation_score_corrected_growth50"), ("val_label_corrected", "valuation_label_corrected_growth50"),
        ("val_label_flipped", "valuation_label_flipped"),
        ("shareholding_status", "shareholding_status"), ("api_shp_quarter", "api_shareholding_quarter"),
        ("screener_shp_latest_q", "screener_shareholding_latest_quarter"), ("shp_months_behind_screener", "shareholding_months_behind"),
        ("api_promoter_pct", "api_promoter_pct"), ("api_fii_pct", "api_fii_pct"), ("api_dii_pct", "api_dii_pct"),
        ("screener_latest_promoter_pct", "screener_promoter_pct"), ("screener_latest_fii_pct", "screener_fii_pct"),
        ("screener_latest_dii_pct", "screener_dii_pct"), ("promoter_change_to_latest_pp", "promoter_change_to_latest_pp"),
        ("fii_change_to_latest_pp", "fii_change_to_latest_pp"), ("dii_change_to_latest_pp", "dii_change_to_latest_pp"),
        ("shp_same_qtr_max_diff_pp", "same_quarter_holding_max_diff_pp"), ("api_public_pct", "api_public_pct"),
        ("screener_latest_public_pct", "screener_public_pct"), ("public_pct_is_nonpromoter_proxy", "public_pct_is_nonpromoter_proxy"),
        ("pub_actual_match", "public_pct_matches_actual_public"), ("ht_bad_quarters", "holding_trends_bad_quarters"),
        ("ht_missing_recent_quarters", "holding_trends_missing_recent_quarters"),
        ("key_levels_status", "key_levels_status"), ("kl_as_of", "key_levels_as_of"), ("kl_stale_days", "key_levels_stale_days"),
        ("kl_support_above_cmp", "key_levels_support1_above_cmp"), ("kl_entry_above_cmp", "key_levels_entry_above_cmp"),
        ("kl_stop_above_cmp", "key_levels_stop_above_cmp"), ("kl_res_1_below_cmp", "key_levels_resistance1_below_cmp"),
        ("news_status", "news_status"), ("news_latest_date", "news_latest_date"), ("consensus_status", "consensus_status"),
        ("consensus_as_of", "consensus_as_of"), ("consensus_label", "consensus_label"),
        ("consensus_malformed_signals", "consensus_malformed_signals"), ("agm_status", "agm_status"),
        ("agm_date", "agm_card_date"), ("agm_type", "agm_card_announcement_type"),
        ("agm_date_matches_official", "agm_date_matches_nse_2026_agm"), ("management_as_of", "management_as_of"),
        ("cc_as_of", "corporate_confidence_as_of"), ("cc_status", "corporate_confidence_status"),
        ("data_status_as_of", "data_status_as_of"), ("data_status_future_limitation", "data_status_future_limitation"),
        ("data_status_covers_stale_sections", "data_status_covers_stale_sections"),
        ("insights_count", "insights_count"), ("insights_stale_inputs", "insights_use_stale_inputs"),
        ("insights_ownership_period", "insights_ownership_period"),
    ]
    sel = [(c, n) for c, n in compact if c in all_df.columns]
    summary = all_df[[c for c, _ in sel]].rename(columns={c: n for c, n in sel})
    summary = summary.sort_values(["universe", "symbol"]).reset_index(drop=True)
    return summary

def diff_verdicts(baseline_path: Path, current_path: Path, output_path: Path) -> pd.DataFrame:
    b = pd.read_csv(baseline_path, low_memory=False)
    c = pd.read_csv(current_path, low_memory=False)
    key = "metric_id" if "metric_id" in b.columns and "metric_id" in c.columns else None
    if key is None:
        raise ValueError("Verdict CSVs must contain metric_id column")
    b = b.set_index(key); c = c.set_index(key)
    rows = []
    for mid in sorted(set(b.index) | set(c.index)):
        br = b.loc[mid] if mid in b.index else None
        cr = c.loc[mid] if mid in c.index else None
        def pick(row, col):
            if row is None or col not in row.index: return None
            v = row[col]
            return None if pd.isna(v) else v
        def delta(col_b, col_c):
            x, y = pick(br, col_b), pick(cr, col_c)
            if x is None or y is None: return None
            return round(float(y) - float(x), 1)
        before_pct = pick(br, "all_150_problem_pct"); after_pct = pick(cr, "all_150_problem_pct")
        if before_pct is None:
            # derive from counts if present
            p, f, w, m = [pick(br, f"all_150_{k}") for k in ("pass", "fail", "warn", "missing")]
            if p is not None:
                den = sum(float(x or 0) for x in (p, f, w, m)); before_pct = round(100.0 * sum(float(x or 0) for x in (f, w, m)) / den, 1) if den else None
        if after_pct is None:
            p, f, w, m = [pick(cr, f"all_150_{k}") for k in ("pass", "fail", "warn", "missing")]
            if p is not None:
                den = sum(float(x or 0) for x in (p, f, w, m)); after_pct = round(100.0 * sum(float(x or 0) for x in (f, w, m)) / den, 1) if den else None
        delta_pp = round(float(after_pct) - float(before_pct), 1) if before_pct is not None and after_pct is not None else None
        if delta_pp is None: status = "UNKNOWN"
        elif delta_pp < -0.05: status = "IMPROVED"
        elif delta_pp > 0.05: status = "REGRESSED"
        else: status = "UNCHANGED"
        row = {"metric_id": mid, "check": pick(cr, "check") or pick(br, "check"),
               "baseline_all_150_problem_pct": before_pct, "current_all_150_problem_pct": after_pct,
               "delta_pp": delta_pp, "status": status}
        for pref in ("nifty50", "midcap50", "smallcap50", "all_150"):
            for stat in ("pass", "fail", "warn", "missing", "na"):
                row[f"baseline_{pref}_{stat}"] = pick(br, f"{pref}_{stat}")
                row[f"current_{pref}_{stat}"] = pick(cr, f"{pref}_{stat}")
            bp = pick(br, f"{pref}_problem_pct"); cp = pick(cr, f"{pref}_problem_pct")
            row[f"baseline_{pref}_problem_pct"] = bp; row[f"current_{pref}_problem_pct"] = cp
            row[f"delta_{pref}_pp"] = round(float(cp) - float(bp), 1) if bp is not None and cp is not None else None
        rows.append(row)
    out = pd.DataFrame(rows)
    out.to_csv(output_path, index=False)
    return out

# ── fixture mode (no network, no repo data required) ────────────────────────
def run_fixture_self_checks() -> int:
    import tempfile
    failures = []
    def check(name, cond):
        if not cond: failures.append(name)
    check("window Q2FY27", window_from_date("2026-09-30") == "Q2FY27")
    check("window Q4FY26", window_from_date("2026-03-31") == "Q4FY26")
    check("pct_diff", pct_diff(110, 100) == 10.0)
    check("diff", diff(10, 7) == 3.0)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        b = pd.DataFrame([{"metric_id": "demo", "check": "demo check", "all_150_problem_pct": 50.0, "all_150_pass": 5, "all_150_fail": 5, "all_150_warn": 0, "all_150_missing": 0, "all_150_na": 0}])
        c = pd.DataFrame([{"metric_id": "demo", "check": "demo check", "all_150_problem_pct": 10.0, "all_150_pass": 9, "all_150_fail": 1, "all_150_warn": 0, "all_150_missing": 0, "all_150_na": 0}])
        b.to_csv(td / "b.csv", index=False); c.to_csv(td / "c.csv", index=False)
        d = diff_verdicts(td / "b.csv", td / "c.csv", td / "d.csv")
        check("diff improves", len(d) == 1 and d.iloc[0]["status"] == "IMPROVED" and d.iloc[0]["delta_pp"] == -40.0)
    if failures:
        print("FIXTURE SELF-CHECKS FAILED:", failures); return 1
    print("FIXTURE SELF-CHECKS PASSED (4 contracts + diff)")
    return 0

# ── audit runner (core checks identical to baseline 150-stock audit) ────────
def run_audit(universe_file: Path, cache_dir: Path, audit_dt: pd.Timestamp, trade_dt: pd.Timestamp,
              root: Path):
    # ── constituents / API payloads ─────────────────────────────────────────────
    const = pd.read_csv(universe_file)
    const["symbol"] = const["symbol"].astype(str).str.strip().str.upper()
    const["universe"] = const.get("universe", "ALL").astype(str).str.strip().str.upper() if "universe" in const.columns else "ALL"
    const = const.drop_duplicates("symbol").reset_index(drop=True)
    syms = const["symbol"].tolist()
    const_by = const.set_index("symbol").to_dict("index")
    print("universe rows", len(syms), "universes", const["universe"].value_counts().to_dict())
    api = {}
    for s in syms:
        api[s] = json.loads((cache_dir / f"api_{s}.json").read_text(encoding="utf-8"))

    print("loaded", len(api), "api payloads")

    # full adjusted history cache (for calendar returns / long lookbacks)
    hist_close = {}
    hist_dir = root / "data/NSE/nsecache/stock_history"
    for s in syms:
        hp = hist_dir / f"{s}.parquet"
        if hp.exists():
            hd = pd.read_parquet(hp, columns=["date", "close"])
            hd["date"] = pd.to_datetime(hd["date"])
            hist_close[s] = hd.set_index("date")["close"].astype(float).sort_index()
        else:
            print("WARN missing stock_history", s)
    print("loaded stock_history", len(hist_close))

    # ── Screener parser ─────────────────────────────────────────────────────────
    def num(s):
        if s is None: return None
        s = str(s).replace("₹", "").replace(",", "").replace("%", "").replace("Cr.", "").replace("Cr", "").strip()
        if not s or s in ("--", "-", "N/A", "NaN"): return None
        m = re.search(r"-?\d+(?:\.\d+)?", s)
        return float(m.group()) if m else None

    def parse_table(tbl):
        trs = tbl.select("tr")
        if not trs: return [], []
        hdr = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)) for c in trs[0].find_all(["th", "td"])]
        rows = []
        for tr in trs[1:]:
            cells = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)) for c in tr.find_all(["th", "td"])]
            if cells: rows.append(cells)
        return hdr, rows

    def rowmap(hdr, rows):
        out = {}
        for cells in rows:
            if not cells: continue
            name = cells[0].replace("+", "").strip()
            vals = cells[1:]
            out[name] = {h: (vals[i] if i < len(vals) else "") for i, h in enumerate(hdr[1:])}
        return out

    def parse_screener(p):
        soup = BeautifulSoup(p.read_text(encoding="utf-8", errors="replace"), "lxml")
        out = {}
        ratios = {}
        for li in soup.select("ul#top-ratios li"):
            n = li.select_one(".name"); v = li.select_one(".value")
            if n and v: ratios[re.sub(r"\s+", " ", n.get_text(" ", strip=True))] = re.sub(r"\s+", " ", v.get_text(" ", strip=True))
        out["ratios_raw"] = ratios
        out["cmp"] = num(ratios.get("Current Price"))
        out["market_cap_cr"] = num(ratios.get("Market Cap"))
        hl = ratios.get("High / Low", "")
        nums = re.findall(r"[\d,]+(?:\.\d+)?", hl.replace("₹", ""))
        out["high_52w"] = num(nums[0]) if len(nums) > 0 else None
        out["low_52w"] = num(nums[1]) if len(nums) > 1 else None
        for k, rk in [("pe", "Stock P/E"), ("book_value", "Book Value"), ("dividend_yield", "Dividend Yield"),
                      ("roce_pct", "ROCE"), ("roe_pct", "ROE"), ("face_value", "Face Value")]:
            out[k] = num(ratios.get(rk))
        # quarters
        sec = soup.select_one("section#quarters")
        q_order, q_data = [], {}
        if sec and sec.select_one("table"):
            hdr, rows = parse_table(sec.select_one("table"))
            qm = rowmap(hdr, rows)
            q_order = [h for h in hdr[1:] if h]
            rev_row = qm.get("Sales") or qm.get("Revenue") or {}
            np_row = qm.get("Net Profit") or {}
            eps_row = qm.get("EPS in Rs") or {}
            opm_row = qm.get("OPM %") or {}
            for p in q_order:
                q_data[p] = {"sales": num(rev_row.get(p)), "net_profit": num(np_row.get(p)),
                             "eps": num(eps_row.get(p)), "opm": num(opm_row.get(p))}
            out["latest_quarter_label"] = q_order[-1] if q_order else None
            if q_order:
                last = q_order[-1]
                out["latest_sales_cr"] = q_data[last]["sales"]
                out["latest_net_profit_cr"] = q_data[last]["net_profit"]
                out["latest_eps"] = q_data[last]["eps"]
                out["latest_opm_pct"] = q_data[last]["opm"]
                out["latest_sales_yoy_pct"] = num((qm.get("YoY Sales growth") or qm.get("YoY Revenue growth") or {}).get(last))
                if len(q_order) >= 5:
                    py = q_order[-5]
                    pe, le = q_data[py]["eps"], q_data[last]["eps"]
                    out["latest_eps_yoy_pct"] = round((le - pe) / abs(pe) * 100, 2) if pe and le is not None else None
                    pn, ln = q_data[py]["net_profit"], q_data[last]["net_profit"]
                    out["latest_np_yoy_pct"] = round((ln - pn) / abs(pn) * 100, 2) if pn and ln is not None else None
                    out["prior_year_quarter_label"] = py
        out["q_order"] = q_order
        out["q_data"] = q_data
        # annual P&L TTM
        sec = soup.select_one("section#profit-loss")
        if sec and sec.select_one("table"):
            hdr, rows = parse_table(sec.select_one("table"))
            pl = rowmap(hdr, rows)
            if "TTM" in hdr:
                out["ttm_sales_cr"] = num((pl.get("Sales") or pl.get("Revenue") or {}).get("TTM"))
                out["ttm_net_profit_cr"] = num((pl.get("Net Profit") or {}).get("TTM"))
                out["ttm_eps"] = num((pl.get("EPS in Rs") or {}).get("TTM"))
                out["ttm_opm_pct"] = num((pl.get("OPM %") or {}).get("TTM"))
                out["last_annual_label"] = hdr[-2] if len(hdr) >= 2 else None
        # shareholding: parse all tables, merge values by period
        sec = soup.select_one("section#shareholding")
        shp_data = {}
        shp_periods = []
        if sec:
            tables = sec.select("table")
            # first table with most period columns and FII row gives primary period order
            cand = []
            for t in tables:
                hdr, rows = parse_table(t)
                if len(hdr) >= 3 and any("FII" in r[0] for r in rows if r):
                    cand.append((len(hdr), hdr, rows))
            cand.sort(key=lambda x: -x[0])
            for _, hdr, rows in cand:
                sm = rowmap(hdr, rows)
                for p in hdr[1:]:
                    if not p: continue
                    if p not in shp_data:
                        shp_data[p] = {}
                    # only fill missing values from later tables
                    for key, name in [("promoter", "Promoters"), ("fii", "FIIs"), ("dii", "DIIs"),
                                      ("govt", "Government"), ("public", "Public"), ("others", "Others")]:
                        val = num((sm.get(name) or {}).get(p))
                        if val is not None and key not in shp_data[p]:
                            shp_data[p][key] = val
            if cand:
                shp_periods = [h for h in cand[0][1][1:] if h]
                out["shp_latest_label"] = shp_periods[-1] if shp_periods else None
                if out.get("shp_latest_label"):
                    d = shp_data.get(out["shp_latest_label"], {})
                    out["shp_promoter_pct"] = d.get("promoter", 0.0 if "fii" in d else None)
                    out["shp_fii_pct"] = d.get("fii")
                    out["shp_dii_pct"] = d.get("dii")
                    out["shp_govt_pct"] = d.get("govt")
                    out["shp_public_pct"] = d.get("public")
                    out["shp_others_pct"] = d.get("others")
        out["shp_periods"] = shp_periods
        out["shp_data"] = shp_data
        return out

    spars = {}
    for s in syms:
        sp = cache_dir / f"screener_{s.replace('&', '_')}.html"
        try:
            spars[s] = parse_screener(sp) if sp.exists() else {}
        except Exception as e:
            print("screener parse failed", s, e)
            spars[s] = {}
    print("parsed screener pages", len(spars))

    # ── load internal datasets ──────────────────────────────────────────────────
    qr = pd.read_csv(root / "data/NSE/results/quarterly_results.csv", low_memory=False)
    qr["symbol"] = qr["symbol"].astype(str).str.upper()
    vs = pd.read_csv(root / "data/NSE/results/valuation_scores.csv", low_memory=False)
    vs["symbol"] = vs["symbol"].astype(str).str.upper()
    vs = vs.drop_duplicates("symbol", keep="last").set_index("symbol")
    ext = pd.read_csv(root / "data/NSE/results/extended_financials.csv", low_memory=False)
    ext["symbol"] = ext["symbol"].astype(str).str.upper()
    ext = ext.drop_duplicates("symbol", keep="last").set_index("symbol")
    shp_csv = pd.read_csv(root / "data/NSE/shareholding/quarterly_shp.csv", low_memory=False)
    shp_csv["symbol"] = shp_csv["symbol"].astype(str).str.upper()
    ht_csv = pd.read_csv(root / "data/NSE/shareholding/holding_trends.csv", low_memory=False)
    ht_csv["symbol"] = ht_csv["symbol"].astype(str).str.upper()
    tech_pub = pd.read_csv(root / "data/intelligence/technical_indicators.csv", low_memory=False)
    tech_pub["symbol"] = tech_pub["symbol"].astype(str).str.upper()
    tech_pub = tech_pub.set_index("symbol")
    bull = pd.read_csv(root / "data/intelligence/bull_run_probability.csv", low_memory=False)
    bull["symbol"] = bull["symbol"].astype(str).str.upper()
    bull = bull.set_index("symbol")
    mom = pd.read_csv(root / "data/intelligence/price_momentum.csv", low_memory=False)
    mom["symbol"] = mom["symbol"].astype(str).str.upper()
    mom = mom.set_index("symbol")
    ml = pd.read_csv(root / "data/intelligence/ml_scores_combined.csv", low_memory=False)
    ml["symbol"] = ml["symbol"].astype(str).str.upper()
    ml = ml.set_index("symbol")
    cc_df = pd.read_csv(root / "data/intelligence/corporate_confidence_scores.csv", low_memory=False)
    cc_df["symbol"] = cc_df["symbol"].astype(str).str.upper()
    cc_df = cc_df.set_index("symbol")
    fno_intel = pd.read_csv(root / "data/intelligence/fno_intelligence.csv", low_memory=False)
    fno_intel["symbol"] = fno_intel["symbol"].astype(str).str.upper()
    fno_intel = fno_intel.set_index("symbol")
    cons_df = pd.read_csv(root / "data/intelligence/consensus_scores.csv", low_memory=False)
    cons_df["symbol"] = cons_df["symbol"].astype(str).str.upper()
    cons_df = cons_df.set_index("symbol")
    agm_df = pd.read_csv(root / "data/intelligence/agm_signals.csv", low_memory=False)
    agm_df["symbol"] = agm_df["symbol"].astype(str).str.upper()
    agm_df = agm_df.set_index("symbol")

    # official raw bhavcopy 24-Dec-2026
    _raw24_path = root / "data/NSE/bhavcopy/equity" / str(trade_dt.year) / f"bhavcopy_{trade_dt.strftime('%Y%m%d')}.csv"
    raw24 = pd.read_csv(_raw24_path, low_memory=False)
    raw24["SYMBOL"] = raw24["SYMBOL"].astype(str).str.upper()
    raw24 = raw24.set_index("SYMBOL")

    # official corporate actions
    ca_master = pd.read_csv(root / "data/NSE/equity_master/nse_corporate_actions_derived.csv", low_memory=False)
    ca_master["symbol"] = ca_master["symbol"].astype(str).str.upper()
    ca_master["ex_dt"] = pd.to_datetime(ca_master["exDate"], dayfirst=True, errors="coerce")

    # official AGM mentions in company_announcements (2026)
    ann = pd.read_csv(root / "data/intelligence/company_announcements.csv",
                      usecols=["symbol", "date", "announcement_type", "title_snippet", "desc_raw"], low_memory=False)
    ann["symbol"] = ann["symbol"].astype(str).str.upper()
    ann = ann[(ann["symbol"].isin(syms)) & (ann["date"].astype(str).str[:4] == str(trade_dt.year))].copy()
    txt = (ann["title_snippet"].fillna("") + " " + ann["desc_raw"].fillna("")).str.lower()
    ann = ann[txt.str.contains(r"annual general meeting|\bagm\b", regex=True, na=False)]
    official_agm_dates = {}
    for s, g in ann.groupby("symbol"):
        official_agm_dates[s] = sorted(set(g["date"].astype(str).str[:10].tolist()))
    print("official 2026 AGM-related announcements symbols:", len(official_agm_dates))

    # ── technical independent recomputation from last 252 adjusted parquet files ─
    def rsi(cl, period=14):
        if len(cl) < period + 5: return None
        delta = cl.diff(); gain = delta.clip(lower=0); loss = -delta.clip(upper=0)
        ag = gain.ewm(alpha=1 / period, min_periods=period).mean()
        al = loss.ewm(alpha=1 / period, min_periods=period).mean()
        rs = ag / al.replace(0, np.nan)
        val = (100 - 100 / (1 + rs)).iloc[-1]
        return round(float(val), 2) if pd.notna(val) else None

    def rsi_signal(r):
        if r is None: return ""
        if r >= 70: return "OVERBOUGHT"
        if r >= 55: return "BULLISH"
        if r >= 45: return "NEUTRAL"
        if r >= 30: return "BEARISH"
        return "OVERSOLD"

    def macd(cl):
        if len(cl) < 35: return {}
        e12 = cl.ewm(span=12, adjust=False).mean(); e26 = cl.ewm(span=26, adjust=False).mean()
        ml = e12 - e26; sl = ml.ewm(span=9, adjust=False).mean(); hist = ml - sl
        cross = ""
        if len(ml) >= 2:
            if ml.iloc[-2] <= sl.iloc[-2] and ml.iloc[-1] > sl.iloc[-1]: cross = "BULLISH_CROSS"
            elif ml.iloc[-2] >= sl.iloc[-2] and ml.iloc[-1] < sl.iloc[-1]: cross = "BEARISH_CROSS"
            else: cross = "BULLISH" if ml.iloc[-1] > sl.iloc[-1] else "BEARISH"
        return {"macd_line": round(float(ml.iloc[-1]), 4), "macd_signal": round(float(sl.iloc[-1]), 4),
                "macd_hist": round(float(hist.iloc[-1]), 4), "macd_cross": cross}

    def atr(hi, lo, cl, period=14):
        if len(cl) < period + 5: return None
        pc = cl.shift(1)
        tr = pd.concat([hi - lo, (hi - pc).abs(), (lo - pc).abs()], axis=1).max(axis=1)
        v = tr.ewm(alpha=1 / period, min_periods=period).mean().iloc[-1]
        return round(float(v), 4) if pd.notna(v) else None

    def bollinger(cl, period=20, n_std=2.0):
        if len(cl) < period + 5: return {}
        sma = cl.rolling(period).mean(); std = cl.rolling(period).std()
        u = sma + n_std * std; l = sma - n_std * std
        U, L, M, C = u.iloc[-1], l.iloc[-1], sma.iloc[-1], cl.iloc[-1]
        if not (pd.notna(U) and pd.notna(L) and pd.notna(M)): return {}
        rng = float(U - L)
        pct = round((float(C) - float(L)) / rng * 100, 2) if rng > 0 else None
        width = round(rng / float(M) * 100, 2) if float(M) != 0 else None
        widths = ((u - l) / sma * 100).dropna()
        squeeze = bool(len(widths) >= 20 and width is not None and width <= float(widths.tail(20).min()))
        if pct is not None:
            if pct >= 90: sig = "NEAR_UPPER"
            elif pct <= 10: sig = "NEAR_LOWER"
            elif squeeze: sig = "SQUEEZE"
            else: sig = "MID_BAND"
        else: sig = ""
        return {"bb_upper": round(float(U), 2), "bb_lower": round(float(L), 2), "bb_mid": round(float(M), 2),
                "bb_pct": pct, "bb_width": width, "bb_signal": sig, "bb_squeeze": squeeze}

    def obv_slope(cl, vol):
        if len(cl) < 22 or len(vol) < 22: return ""
        direction = np.sign(cl.diff().fillna(0))
        obv = (vol * direction).cumsum()
        recent = float(obv.tail(5).mean()); older = float(obv.iloc[-20:-15].mean())
        if older == 0: return ""
        return "ACCUMULATING" if recent > older else "DISTRIBUTING"

    def adx(hi, lo, cl, period=14):
        if len(cl) < period * 2 + 5: return {}
        pc = cl.shift(1)
        tr = pd.concat([hi - lo, (hi - pc).abs(), (lo - pc).abs()], axis=1).max(axis=1)
        up = hi - hi.shift(1); dn = lo.shift(1) - lo
        pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=cl.index)
        mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=cl.index)
        atr14 = tr.ewm(alpha=1 / period, min_periods=period).mean()
        pdi = 100 * pdm.ewm(alpha=1 / period, min_periods=period).mean() / atr14.replace(0, np.nan)
        mdi = 100 * mdm.ewm(alpha=1 / period, min_periods=period).mean() / atr14.replace(0, np.nan)
        dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
        adx_s = dx.ewm(alpha=1 / period, min_periods=period).mean()
        if not (pd.notna(adx_s.iloc[-1]) and pd.notna(pdi.iloc[-1]) and pd.notna(mdi.iloc[-1])): return {}
        a, p, m = round(float(adx_s.iloc[-1]), 2), round(float(pdi.iloc[-1]), 2), round(float(mdi.iloc[-1]), 2)
        strength = "STRONG_TREND" if a >= 30 else "MODERATE_TREND" if a >= 20 else "RANGING"
        return {"adx": a, "adx_plus_di": p, "adx_minus_di": m, "adx_strength": strength,
                "adx_direction": "BULLISH" if p > m else "BEARISH"}

    def trend_sig(close, d20, d50, d200):
        if d200 is None: return "INSUFFICIENT_DATA"
        a200 = close > d200; a50 = d50 is not None and close > d50; a20 = d20 is not None and close > d20
        if a200 and a50 and a20: return "STRONG_UPTREND"
        if a200 and a50: return "UPTREND"
        if a200: return "CONSOLIDATING"
        return "DOWNTREND"

    adj_files = sorted((root / "data/NSE/adjusted_equity").glob("**/*.parquet"))[-252:]
    print("reading adjusted files", len(adj_files), adj_files[0].name, "->", adj_files[-1].name)
    dfs = []
    for f in adj_files:
        try:
            df = pd.read_parquet(f, columns=["SYMBOL", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY"])
            df["SYMBOL"] = df["SYMBOL"].astype(str).str.upper()
            df = df[df["SYMBOL"].isin(syms)]
            if not df.empty:
                df["_date"] = pd.to_datetime(f.stem.replace("bhavcopy_", ""), format="%Y%m%d")
                dfs.append(df)
        except Exception as e:
            print("skip", f.name, e)
    comb = pd.concat(dfs, ignore_index=True)
    comb = comb.dropna(subset=["SYMBOL", "CLOSE_PRICE"])
    comb = comb[comb["CLOSE_PRICE"] > 0]
    close_piv = comb.pivot_table(index="_date", columns="SYMBOL", values="CLOSE_PRICE", aggfunc="last").sort_index()
    high_piv = comb.pivot_table(index="_date", columns="SYMBOL", values="HIGH_PRICE", aggfunc="last").sort_index()
    low_piv = comb.pivot_table(index="_date", columns="SYMBOL", values="LOW_PRICE", aggfunc="last").sort_index()
    vol_piv = comb.pivot_table(index="_date", columns="SYMBOL", values="TTL_TRD_QNTY", aggfunc="last").sort_index()
    asof_tech = str(close_piv.index[-1].date())
    print("adjusted pivot", close_piv.shape, "as_of", asof_tech)

    tech_calc = {}
    for sym in syms:
        if sym not in close_piv.columns:
            tech_calc[sym] = {"_error": "missing_in_adjusted"}
            continue
        cl = close_piv[sym].dropna()
        hi = high_piv[sym].dropna() if sym in high_piv.columns else pd.Series(dtype=float)
        lo = low_piv[sym].dropna() if sym in low_piv.columns else pd.Series(dtype=float)
        vo = vol_piv[sym].dropna() if sym in vol_piv.columns else pd.Series(dtype=float)
        close_now = float(cl.iloc[-1])
        hi52 = float(hi.max()); lo52 = float(lo.min())
        d20 = round(float(cl.tail(20).mean()), 2) if len(cl) >= 20 else None
        d50 = round(float(cl.tail(50).mean()), 2) if len(cl) >= 50 else None
        d200 = round(float(cl.tail(200).mean()), 2) if len(cl) >= 200 else None
        rv = rsi(cl); md = macd(cl); av = atr(hi.reindex(cl.index), lo.reindex(cl.index), cl)
        bd = bollinger(cl); ad = adx(hi.reindex(cl.index), lo.reindex(cl.index), cl)
        rec = {
            "close_now": round(close_now, 2), "high_52w": round(hi52, 2), "low_52w": round(lo52, 2),
            "prox_52w_high": round((close_now - hi52) / hi52 * 100, 2) if hi52 > 0 else 0.0,
            "prox_52w_low": round((close_now - lo52) / lo52 * 100, 2) if lo52 > 0 else 0.0,
            "dma_20": d20, "dma_50": d50, "dma_200": d200,
            "vs_dma_20": round((close_now - d20) / d20 * 100, 2) if d20 else None,
            "vs_dma_50": round((close_now - d50) / d50 * 100, 2) if d50 else None,
            "vs_dma_200": round((close_now - d200) / d200 * 100, 2) if d200 else None,
            "trend_signal": trend_sig(close_now, d20, d50, d200),
            "vol_20d_avg": round(float(vo.tail(20).mean()), 0) if len(vo) >= 5 else None,
            "rsi": rv, "rsi_signal": rsi_signal(rv),
            "macd_line": md.get("macd_line"), "macd_signal": md.get("macd_signal"),
            "macd_hist": md.get("macd_hist"), "macd_cross": md.get("macd_cross", ""),
            "atr_14": av, "atr_pct": round(av / close_now * 100, 2) if av and close_now > 0 else None,
            "bb_upper": bd.get("bb_upper"), "bb_lower": bd.get("bb_lower"), "bb_mid": bd.get("bb_mid"),
            "bb_pct": bd.get("bb_pct"), "bb_width": bd.get("bb_width"),
            "bb_signal": bd.get("bb_signal", ""), "bb_squeeze": bd.get("bb_squeeze", False),
            "obv_signal": obv_slope(cl, vo.reindex(cl.index).fillna(0)),
            "adx": ad.get("adx"), "adx_plus_di": ad.get("adx_plus_di"), "adx_minus_di": ad.get("adx_minus_di"),
            "adx_strength": ad.get("adx_strength", ""), "adx_direction": ad.get("adx_direction", ""),
            "as_of_date": asof_tech,
        }
        tech_calc[sym] = rec
    print("technical recompute done")

    TECH_NUM = ["close_now", "high_52w", "low_52w", "prox_52w_high", "prox_52w_low", "dma_20", "dma_50", "dma_200",
                "vs_dma_20", "vs_dma_50", "vs_dma_200", "vol_20d_avg", "rsi", "macd_line", "macd_signal", "macd_hist",
                "atr_14", "atr_pct", "bb_upper", "bb_lower", "bb_mid", "bb_pct", "bb_width",
                "adx", "adx_plus_di", "adx_minus_di"]
    TECH_STR = ["trend_signal", "rsi_signal", "macd_cross", "bb_signal", "bb_squeeze", "obv_signal",
                "adx_strength", "adx_direction"]

    def compare_tech(ref, calc, tol=0.02):
        mism = []; maxd = 0.0
        for f in TECH_NUM:
            a, b = fnum(ref.get(f) if f in ref else None), fnum(calc.get(f))
            if a is None and b is None: continue
            if a is None or b is None or (isinstance(a, float) and math.isnan(a)) or (isinstance(b, float) and math.isnan(b)):
                mism.append(f); continue
            d = abs(a - b); maxd = max(maxd, d)
            if d > tol: mism.append(f)
        for f in TECH_STR:
            a = ref.get(f) if f in ref else None; b = calc.get(f)
            if isinstance(a, (bool, np.bool_)) or isinstance(b, bool):
                a = bool(a) if a is not None else None
                if a != bool(b): mism.append(f)
            else:
                if str(a) != str(b): mism.append(f)
        return mism, round(maxd, 4)

    # ── corporate actions cache load (cached by ensure_caches; offline-safe) ────
    ca_api = {}
    for s in syms:
        fp = cache_dir / f"ca_{s.replace('&','_')}.json"
        if not fp.exists():
            raise FileNotFoundError(f"Missing corporate-actions cache file: {fp}")
        ca_api[s] = json.loads(fp.read_text(encoding="utf-8"))
    print("CA API snapshots loaded", len(ca_api))

    # ── official F&O files ──────────────────────────────────────────────────────
    fno_days = {}
    _fno_files_all = sorted((root / "data/NSE/bhavcopy/fno").glob("*/*.csv"))
    _fno_dates = sorted({p.stem.replace("fo_", "") for p in _fno_files_all if p.stem.replace("fo_", "").isdigit() and p.stem.replace("fo_", "") <= trade_dt.strftime("%Y%m%d")})[-6:]
    for d in _fno_dates:
        df = pd.read_csv(root / f"data/NSE/bhavcopy/fno/{d[:4]}/fo_{d}.csv", low_memory=False)
        df = df[df["FinInstrmTp"] == "STF"].copy()
        df["TckrSymb"] = df["TckrSymb"].astype(str).str.upper()
        df = df[df["TckrSymb"].isin(syms)]
        fno_days[d] = df
    if len(_fno_dates) < 6:
        raise RuntimeError(f"Need 6 F&O bhavcopy files for 5D OI, found {_fno_dates}")
    fno24 = fno_days[_fno_dates[-1]]; fno23 = fno_days[_fno_dates[-2]]; fno17 = fno_days[_fno_dates[-6]]

    def oi_signal_calc(pchg, oi_chg):
        if pchg is None or oi_chg is None: return None
        if pchg > 0 and oi_chg > 0: return "LONG_BUILDUP"
        if pchg < 0 and oi_chg > 0: return "SHORT_BUILDUP"
        if pchg < 0 and oi_chg < 0: return "LONG_UNWINDING"
        if pchg > 0 and oi_chg < 0: return "SHORT_COVERING"
        return "NEUTRAL"

    # ── helpful lookups ─────────────────────────────────────────────────────────
    def qr_group(sym):
        return qr[qr["symbol"] == sym].sort_values("date_end")

    def qr_latest(sym):
        g = qr_group(sym)
        return g.iloc[-1] if not g.empty else None

    def valid_ht_period(ds):
        try:
            d = pd.Timestamp(ds)
            return d.month in (3, 6, 9, 12)
        except Exception:
            return False

    # Screener same-period sums for TTM cross-check
    def screener_ttm_at(sp, asof):
        if not asof: return None
        lab = pd.Timestamp(asof).strftime("%b %Y")
        order = sp.get("q_order") or []
        qd = sp.get("q_data") or {}
        if lab not in order: return None
        i = order.index(lab)
        if i < 3: return None
        per = order[i - 3:i + 1]
        # require consecutive quarters? still sum
        try:
            sales = sum(qd[p]["sales"] for p in per if qd[p]["sales"] is not None)
            eps = sum(qd[p]["eps"] for p in per if qd[p]["eps"] is not None)
            npf = sum(qd[p]["net_profit"] for p in per if qd[p]["net_profit"] is not None)
            return {"periods": per, "sales_sum": round(sales, 2), "eps_sum": round(eps, 2), "np_sum": round(npf, 2)}
        except Exception:
            return None

    # ── main per-symbol audit ───────────────────────────────────────────────────
    main_rows = []
    check_rows = []   # long format

    def add_check(sym, category, check, status, api_value=None, verified_value=None, difference=None, evidence=None, root_cause=None):
        check_rows.append({
            "symbol": sym, "category": category, "check": check, "status": status,
            "api_value": api_value, "verified_value": verified_value, "difference": difference,
            "evidence_source": evidence, "root_cause": root_cause,
        })

    def label_for_score(score):
        if score is None: return None
        if score >= 75: return "CHEAP_QUALITY"
        if score >= 55: return "FAIR_VALUE"
        if score >= 35: return "MODERATE"
        return "EXPENSIVE_OR_WEAK"

    for sym in syms:
        d = api[sym]
        f = d.get("fundamentals") or {}
        sh = d.get("shareholding") or {}
        kl = d.get("key_levels") or {}
        news = d.get("news") or {}
        cons = d.get("consensus") or {}
        agm = d.get("agm") or {}
        mgmt = d.get("management") or {}
        cc = d.get("corporate_confidence") or {}
        ds = d.get("data_status") or {}
        fno = d.get("fno") or {}
        api_tech = d.get("technical") or {}
        price = d.get("price") or {}
        sp = spars[sym]
        row = {"universe": const_by[sym].get("universe", "ALL"), "symbol": sym, "company_name": const_by[sym].get("company_name"), "industry_nse": const_by[sym].get("industry_nse"),
               "sector_api": d.get("sector"), "cmp_api": fnum(d.get("close_now")), "api_as_of": d.get("as_of_date"),
               "api_payload_error": d.get("_http_error") or d.get("_error")}
        fails = []

        # ---------- price check ----------
        r24 = raw24.loc[sym] if sym in raw24.index else None
        close_api = fnum(d.get("close_now")); prev_api = fnum(price.get("prev_close")); chg_pct_api = fnum(price.get("change_1d_pct"))
        vol_api = fnum((((d.get("stock_intelligence") or {}).get("facts") or {}).get("volume") or {}).get("latest_volume"))
        if r24 is not None:
            off_close = fnum(r24.get("CLOSE_PRICE")); off_prev = fnum(r24.get("PREV_CLOSE")); off_vol = fnum(r24.get("TTL_TRD_QNTY"))
            off_chg = round((off_close / off_prev - 1) * 100, 2) if off_close and off_prev else None
            close_diff = diff(close_api, off_close); prev_diff = diff(prev_api, off_prev); chg_diff = diff(chg_pct_api, off_chg); vol_diff = diff(vol_api, off_vol)
            price_ok = all(x is None or abs(x) <= 0.02 for x in (close_diff, prev_diff, chg_diff)) and (vol_diff is not None and abs(vol_diff) <= 1)
            price_check = "PASS" if price_ok else "FAIL"
            add_check(sym, "price", "Close/prev/1D%/volume match NSE bhavcopy 2026-12-24", price_check,
                      f"close={close_api}, prev={prev_api}, chg={chg_pct_api}%, vol={vol_api}",
                      f"close={off_close}, prev={off_prev}, chg={off_chg}%, vol={off_vol}",
                      f"close_diff={close_diff}, prev_diff={prev_diff}, chg_pp={chg_diff}, vol_diff={vol_diff}",
                      "data/NSE/bhavcopy/equity/2026/bhavcopy_20261224.csv")
            row.update(price_check=price_check, price_close_diff=close_diff, price_volume_match=(vol_diff is not None and abs(vol_diff) <= 1))
        else:
            price_check = "MISSING"
            row.update(price_check=price_check, price_close_diff=None, price_volume_match=None)
            add_check(sym, "price", "Match NSE bhavcopy 2026-12-24", "MISSING", evidence="raw bhavcopy symbol missing")

        # ---------- technical check ----------
        calc = tech_calc.get(sym, {})
        if "_error" in calc:
            tech_mism = ["missing_adjusted_data"]; tech_max = None; api_mism = ["missing_adjusted_data"]; api_max = None
            tech_check = "MISSING"
        else:
            pub = {}
            if sym in tech_pub.index:
                for k, v in tech_pub.loc[sym].to_dict().items(): pub[k] = pyval(v)
            tech_mism, tech_max = compare_tech(pub, calc)
            api_mism, api_max = compare_tech(api_tech, calc)
            tech_check = "PASS" if not tech_mism else "FAIL"
        row.update(technical_check=tech_check, technical_mismatch_fields=len(tech_mism), technical_max_abs_diff=tech_max,
                   technical_api_mismatch_fields=len(api_mism), technical_api_max_abs_diff=api_max,
                   technical_mismatch_list=",".join(tech_mism), technical_api_mismatch_list=",".join(api_mism))
        add_check(sym, "technical", "Independent recompute vs technical_indicators.csv (DMA/RSI/MACD/ATR/BB/ADX/OBV/52W)",
                  tech_check, f"{len(api_mism)} api mismatches", f"{len(tech_mism)} recompute mismatches",
                  f"max_abs_diff={tech_max}", "last 252 adjusted_equity parquet files",
                  root_cause=None if tech_check == "PASS" else "technical_engine or source mismatch")
        add_check(sym, "technical", "API technical payload vs independent recompute", "PASS" if not api_mism else "FAIL",
                  f"{len(api_mism)} mismatches", "0 expected", f"max_abs_diff={api_max}", "last 252 adjusted_equity parquet files")
        if tech_check != "PASS":
            fails.append("technical")

        # ---------- momentum & scores ----------
        cl = hist_close.get(sym, close_piv[sym].dropna() if sym in close_piv.columns else pd.Series(dtype=float))
        cal = {}; lag_dates = {}
        for days, lbl, sess in [(30, "30d", 22), (90, "90d", 65), (365, "365d", 252)]:
            tgt = trade_dt - pd.Timedelta(days=days)
            sub = cl.loc[:tgt]
            if len(sub) > 0:
                cal[lbl] = round((float(cl.iloc[-1]) / float(sub.iloc[-1]) - 1) * 100, 2)
            else:
                cal[lbl] = None
            if len(cl) > sess:
                lag_dates[lbl] = str(cl.index[-1 - sess].date())
        # BONUS/SPLIT events in last 366 days distort raw-bhavcopy momentum
        ca_bonus_split = []
        bs = ca_master[(ca_master["symbol"] == sym) & (ca_master["ex_dt"] > (trade_dt - pd.Timedelta(days=366)))]
        for _, rr in bs.sort_values("ex_dt").iterrows():
            at = str(rr.get("adjustment_type") or "").upper()
            if at in ("BONUS", "SPLIT"):
                ca_bonus_split.append(f"{rr['ex_dt'].strftime('%Y-%m-%d')}:{at}")
        diffs_mom = []
        for lbl, col in [("30d", "ret_30d"), ("90d", "ret_90d"), ("365d", "ret_365d")]:
            a = fnum(price.get(col)); b = cal.get(lbl)
            dd = round(a - b, 2) if a is not None and b is not None else None
            row[f"ret_{lbl}_api"] = a; row[f"ret_{lbl}_calendar"] = b; row[f"diff_{lbl}_pp"] = dd
            if dd is not None: diffs_mom.append(abs(dd))
            row[f"lookback_{lbl}_date"] = lag_dates.get(lbl)
        max_mom_diff = round(max(diffs_mom), 2) if diffs_mom else None
        row["momentum_max_abs_diff_pp"] = max_mom_diff
        row["bonus_split_last_366d"] = ";".join(ca_bonus_split)
        row["momentum_ca_distortion"] = bool(ca_bonus_split and max_mom_diff is not None and max_mom_diff > 5)
        row["momentum_label_flag"] = bool(max_mom_diff is not None and max_mom_diff > 1.0)
        mom_status = "FAIL_CA_DISTORTED" if row["momentum_ca_distortion"] else ("WARN" if row["momentum_label_flag"] else "PASS")
        add_check(sym, "momentum", "Return windows labelled 30D/90D/365D vs calendar-day returns; raw vs adjusted corporate action handling", mom_status,
                  f"30D={price.get('ret_30d')}, 90D={price.get('ret_90d')}, 365D={price.get('ret_365d')}",
                  f"30D={cal.get('30d')}, 90D={cal.get('90d')}, 365D={cal.get('365d')}",
                  f"max_abs_diff={max_mom_diff}pp; lookback_dates 30D={lag_dates.get('30d')}, 90D={lag_dates.get('90d')}, 365D={lag_dates.get('365d')}; bonus_split_last_366d={ca_bonus_split}",
                  "adjusted stock_history vs price_momentum_engine raw bhavcopy lookbacks 22/43/65/252",
                  ("raw bhavcopy used by price_momentum_engine ignores bonus/split adjustment" if row["momentum_ca_distortion"] else "engine uses trading-day lookbacks but labels as 30/90/365D"))
        row["momentum_status"] = mom_status
        if mom_status != "PASS":
            fails.append("momentum")

        # price_score recompute
        price_score_api = fnum(d.get("components", {}).get("price_score"))
        ps_diff = None
        if sym in mom.index:
            mr = mom.loc[sym]
            _pvals = [fnum(mr.get(k)) for k in ("ret_30d_pct", "ret_90d_pct", "ret_365d_pct", "sector_rel_pct", "vol_ratio_pct")]
            if all(v is not None for v in _pvals):
                ps_calc = round(_pvals[0] * 0.35 + _pvals[1] * 0.25 + _pvals[2] * 0.20 + _pvals[3] * 0.15 + _pvals[4] * 0.05, 2)
                ps_diff = diff(price_score_api, ps_calc)
        row["price_score_api"] = price_score_api; row["price_score_recalc_diff"] = ps_diff
        add_check(sym, "scores", "Price score = weighted percentiles (35/25/20/15/5)", "PASS" if (ps_diff is not None and abs(ps_diff) <= 0.02) else "FAIL",
                  price_score_api, round(price_score_api - (ps_diff or 0), 2) if price_score_api is not None else None, ps_diff,
                  "data/intelligence/price_momentum.csv; price_momentum_engine.py")

        # bull run recompute
        comp = d.get("components") or {}
        br_api = fnum(d.get("bull_run_score"))
        br_diff = None
        if sym in bull.index:
            _bvals = [fnum(comp.get(k)) for k in ("price_score", "ath_proximity_score", "sector_flow_score", "deal_score", "corporate_score")]
            _mult = fnum(d.get("regime_multiplier"))
            if all(v is not None for v in _bvals) and _mult is not None:
                base_calc = round(_bvals[0] * 0.25 + _bvals[1] * 0.20 + _bvals[2] * 0.20 + _bvals[3] * 0.20 + _bvals[4] * 0.15, 2)
                br_calc = round(base_calc * _mult, 2)
                br_diff = diff(br_api, br_calc)
        scores_ok = (ps_diff is not None and abs(ps_diff) <= 0.02) and (br_diff is not None and abs(br_diff) <= 0.02)
        row["bull_run_score_api"] = br_api; row["bull_run_score_recalc_diff"] = br_diff
        row["scores_status"] = "PASS" if scores_ok else "FAIL"
        add_check(sym, "scores", "Bull Run composite = weighted components × regime multiplier", "PASS" if (br_diff is not None and abs(br_diff) <= 0.02) else "FAIL",
                  br_api, round(br_api - (br_diff or 0), 2) if br_api is not None else None, br_diff,
                  "bull_run_probability.csv; weights 25/20/20/20/15 × NEUTRAL 0.90")
        if not scores_ok: fails.append("scores_math")

        # ML scores
        ml_api = d.get("ml_scores") or {}
        ml_ok = bool(ml_api) and sym in ml.index
        ml_match = None
        if ml_ok:
            ml_match = abs(fnum(ml_api.get("ml_bull_run_score")) - fnum(ml.loc[sym].get("ml_bull_run_score"))) <= 0.01 and \
                       abs(fnum(ml_api.get("accumulation_score")) - fnum(ml.loc[sym].get("accumulation_score"))) <= 0.0001
        row["ml_present"] = ml_ok; row["ml_match"] = bool(ml_match) if ml_match is not None else None
        row["ml_bull_run_score"] = fnum(ml_api.get("ml_bull_run_score"))
        add_check(sym, "scores", "ML inference output present and matches ml_scores_combined.csv", "PASS" if (ml_ok and ml_match) else "FAIL",
                  json.dumps(ml_api), json.dumps(ml.loc[sym].to_dict() if sym in ml.index else {}), None, "data/intelligence/ml_scores_combined.csv")

        # ---------- F&O check ----------
        fr = fno24[fno24["TckrSymb"] == sym]
        fno_status = "MISSING"
        if fr.empty:
            if not fno:
                fno_status = "N/A"
                row.update(fno_status=fno_status, fno_expiry=None, fno_oi_api=None, fno_oi_official=None,
                           fno_oi_diff=None, fno_oi_1d_diff=None, fno_oi_5d_diff=None, fno_close_diff=None,
                           fno_signal_match=None, fno_contract_id=None)
                add_check(sym, "fno", "Futures OI/1D/5D/close/expiry/signal vs NSE F&O bhavcopy (N/A if not F&O-listed)", "N/A",
                          json.dumps(fno), "no STF futures contract for symbol on 2026-12-24", None, "fo_20261224.csv")
            else:
                fno_status = "FAIL_MISSING_OFFICIAL"
                row.update(fno_status=fno_status)
                add_check(sym, "fno", "Futures OI/1D/5D/close/expiry/signal vs NSE F&O bhavcopy", fno_status,
                          json.dumps(fno), "no STF row in official bhavcopy", None, "fo_20261224.csv")
                fails.append("fno")
        else:
            exp = fr["XpryDt"].astype(str).min()
            crows = fr[fr["XpryDt"].astype(str) == exp].sort_values("OpnIntrst", ascending=False)
            c = crows.iloc[0]
            cid = int(c["FinInstrmId"])
            oi24 = fnum(c["OpnIntrst"]); chg24 = fnum(c["ChngInOpnIntrst"]); close24 = fnum(c["ClsPric"]); und24 = fnum(c["UndrlygPric"])
            row23 = fno23[(fno23["TckrSymb"] == sym) & (fno23["FinInstrmId"] == cid)]
            prev_close = fnum(row23.iloc[0]["ClsPric"]) if not row23.empty else None
            row17 = fno17[(fno17["TckrSymb"] == sym) & (fno17["FinInstrmId"] == cid)]
            oi17 = fnum(row17.iloc[0]["OpnIntrst"]) if not row17.empty else None
            oi5_calc = round(oi24 - oi17, 0) if oi17 is not None else None
            pchg_pts = round(close24 - prev_close, 2) if prev_close is not None else None
            sig_calc = oi_signal_calc(pchg_pts, chg24)
            # api values
            row_fno = {
                "contract_id_api": (fno_intel.loc[sym].get("contract_id") if sym in fno_intel.index else None),
                "contract_id_official": cid,
                "expiry_api": fno.get("expiry"), "expiry_official": exp,
                "oi_api": fnum(fno.get("futures_oi")), "oi_official": oi24,
                "oi_1d_api": fnum(fno.get("oi_1d")), "oi_1d_official": chg24,
                "oi_5d_api": fnum(fno.get("oi_5d")), "oi_5d_official": oi5_calc,
                "close_api": fnum(fno.get("fut_close")), "close_official": close24,
                "signal_api": fno.get("oi_signal"), "signal_calc": sig_calc,
                "underlying_api": fnum(fno_intel.loc[sym].get("underlying_price") if sym in fno_intel.index else None),
                "underlying_official": und24,
            }
            diffs = {
                "oi_diff": diff(row_fno["oi_api"], row_fno["oi_official"]),
                "oi_1d_diff": diff(row_fno["oi_1d_api"], row_fno["oi_1d_official"]),
                "oi_5d_diff": diff(row_fno["oi_5d_api"], row_fno["oi_5d_official"]),
                "close_diff": diff(row_fno["close_api"], row_fno["close_official"]),
                "und_diff": diff(row_fno["underlying_api"], row_fno["underlying_official"]),
            }
            ok = (str(row_fno["expiry_api"]) == str(exp)) and all(v is not None and abs(v) <= 0.02 for v in diffs.values()) and \
                 (row_fno["signal_api"] == sig_calc) and (str(row_fno["contract_id_api"]) == str(cid) or row_fno["contract_id_api"] in (None, ""))
            fno_status = "PASS" if ok else "FAIL"
            row.update(fno_status=fno_status, fno_expiry=exp, fno_oi_api=row_fno["oi_api"],
                       fno_oi_official=row_fno["oi_official"], fno_oi_diff=diffs["oi_diff"],
                       fno_oi_1d_diff=diffs["oi_1d_diff"], fno_oi_5d_diff=diffs["oi_5d_diff"],
                       fno_close_diff=diffs["close_diff"], fno_signal_match=(row_fno["signal_api"] == sig_calc),
                       fno_contract_id=cid)
            add_check(sym, "fno", "Futures OI/1D OI chg/5D OI chg/close/expiry/OI signal vs NSE F&O bhavcopy",
                      fno_status, json.dumps({"expiry": row_fno["expiry_api"], "oi": row_fno["oi_api"], "oi_1d": row_fno["oi_1d_api"],
                                              "oi_5d": row_fno["oi_5d_api"], "close": row_fno["close_api"], "signal": row_fno["signal_api"]}),
                      json.dumps({"expiry": exp, "oi": oi24, "oi_1d": chg24, "oi_5d": oi5_calc, "close": close24, "signal": sig_calc}),
                      json.dumps(diffs), "fo_20261224.csv + fo_20261217/23.csv (same contract; ChngInOpnIntrst)",
                      "fno_engine" if fno_status != "PASS" else None)
            if fno_status != "PASS": fails.append("fno")
        if "fno_status" not in row:
            row["fno_status"] = fno_status
            if fno_status != "PASS": fails.append("fno")

        # ---------- corporate actions check ----------
        api_actions = ca_api.get(sym, {}).get("actions") or []
        api_set = set()
        for a in api_actions:
            if a.get("ex_date"): api_set.add((str(a["ex_date"])[:10], str(a.get("action_type", "")).upper()))
        cutoff = audit_dt - pd.DateOffset(years=5)
        cm = ca_master[(ca_master["symbol"] == sym) & (ca_master["ex_dt"] >= cutoff)].copy()
        def infer_type(row):
            t = str(row.get("adjustment_type") or "").upper()
            if t and t != "NAN": return t
            subj = str(row.get("subject") or "").lower()
            if "dividend" in subj: return "DIVIDEND"
            if "bonus" in subj: return "BONUS"
            if "split" in subj or "face value" in subj: return "SPLIT"
            if "buyback" in subj or "buy back" in subj: return "BUYBACK"
            if "rights" in subj: return "RIGHTS"
            if "demerger" in subj: return "DEMERGER"
            if "merger" in subj or "amalgamation" in subj: return "MERGER"
            return t or "OTHER"
        supported = {"DIVIDEND", "BONUS", "SPLIT", "BUYBACK", "RIGHTS"}
        if cm.empty:
            cm_sup = cm
            off_set = set()
            other_events = []
        else:
            cm["atype"] = cm.apply(infer_type, axis=1).astype(str)
            cm_sup = cm[cm["atype"].isin(supported)]
            off_set = set(zip(cm_sup["ex_dt"].dt.strftime("%Y-%m-%d"), cm_sup["atype"].str.upper()))
            other_events = sorted(set(x for x in cm[~cm["atype"].isin(supported)]["atype"].tolist() if x and str(x).upper() != "NAN"))
        missing_off = sorted(off_set - api_set); extra_api = sorted(api_set - off_set)
        ca_status = "PASS" if not missing_off and not extra_api else "FAIL"
        row.update(ca_status=ca_status, ca_api_count=len(api_actions), ca_official_supported_count=len(cm_sup),
                   ca_other_events=",".join(other_events), ca_missing=len(missing_off), ca_extra=len(extra_api))
        add_check(sym, "corporate_actions", "API corporate actions (DIV/BONUS/SPLIT/BUYBACK/RIGHTS, 5Y) vs NSE official master",
                  ca_status, f"count={len(api_actions)}", f"supported_count={len(cm_sup)}",
                  f"missing={missing_off[:3]}; extra={extra_api[:3]}; other_official_types={other_events}",
                  "nse_corporate_actions_derived.csv (exit date range cutoff 2021-12-26)")

        # ---------- fundamentals / QR ----------
        qrg = qr_group(sym)
        api_fund_asof = f.get("as_of_date")
        scr_latest_q = sp.get("latest_quarter_label")
        scr_latest_q_date = None
        if scr_latest_q:
            try:
                scr_latest_q_date = pd.Timestamp(scr_latest_q.replace(" (S)", "") + "-01") if False else None
            except Exception:
                pass
        # robust parse Screener quarter label
        def label_to_qdate(label):
            if not label: return None
            m = re.match(r"([A-Za-z]{3})\s+(\d{4})", label.replace(" (S)", ""))
            if not m: return None
            return (pd.Timestamp(f"{m.group(1)} 1 {m.group(2)}") + pd.offsets.MonthEnd(0)).strftime("%Y-%m-%d")
        scr_latest_q_date = label_to_qdate(scr_latest_q)
        qr_rows_n = len(qrg)
        qr_latest_date = str(qrg.iloc[-1]["date_end"])[:10] if not qrg.empty else None
        qr_latest_basis = str(qrg.iloc[-1].get("standalone_or_consolidated")) if not qrg.empty else None
        qr_bases = sorted(set(qrg["standalone_or_consolidated"].dropna().astype(str))) if not qrg.empty else []
        qr_basis_mixed = len(qr_bases) > 1
        present_q = set(qrg["date_end"].astype(str).str[:10].tolist()) if not qrg.empty else set()
        missing_q = [window_from_date(x) for x in last_q_dates() if x not in present_q]
        # label / date_start / filing date issues
        bad_labels = []; bad_starts = []; bad_filings = []
        for _, r in qrg.iterrows():
            de = str(r.get("date_end"))[:10]
            exp_lab = window_from_date(de)
            if exp_lab and str(r.get("window_label", "")).strip() != exp_lab:
                bad_labels.append(f"{de}:{r.get('window_label')}->{exp_lab}")
            ds_start = str(r.get("date_start"))[:10]
            try:
                dde = pd.Timestamp(de)
                # first day of quarter: 3->Jan1,6->Apr1,9->Jul1,12->Oct1
                m = dde.month
                sy = dde.year if m == 3 else dde.year
                sm = {3: 1, 6: 4, 9: 7, 12: 10}.get(m)
                if sm and ds_start != f"{sy:04d}-{sm:02d}-01":
                    bad_starts.append(f"{de}:{ds_start}")
            except Exception:
                pass
            fd = str(r.get("filing_date"))
            bad = False
            if fd == de: bad = True
            else:
                try:
                    # handles DD-MMM-YYYY or ISO; malformed year length caught
                    if len(fd) == 10 or "-" in fd:
                        fdt = pd.to_datetime(fd, dayfirst=True, errors="coerce")
                        if pd.isna(fdt): bad = True
                    else:
                        bad = True
                except Exception:
                    bad = True
            if bad: bad_filings.append(f"{de}:{fd}")
        # TTM construction replicate valuation engine
        if not qrg.empty:
            cons_qr = qrg[qrg["standalone_or_consolidated"].astype(str).str.upper().str.contains("CONSOL", na=False)]
            base = cons_qr if not cons_qr.empty else qrg
            last4 = base.tail(4)
            ttm_periods = [str(x)[:10] for x in last4["date_end"]]
            ttm_num = len(last4)
            if ttm_num == 4:
                dd = [pd.Timestamp(x) for x in ttm_periods]
                gaps = [(dd[i + 1] - dd[i]).days for i in range(3)]
                ttm_contig = all(80 <= g <= 100 for g in gaps)
            else:
                ttm_contig = False
            rev_ttm_calc = round(float(last4["revenue_cr"].sum()), 2) if "revenue_cr" in last4 else None
            prof_ttm_calc = round(float(last4["net_profit_cr"].sum()), 2) if "net_profit_cr" in last4 else None
            eps_ttm_calc = round(float(last4["eps"].sum()), 2) if "eps" in last4 and last4["eps"].notna().all() else None
            cons_latest = str(cons_qr["date_end"].max())[:10] if not cons_qr.empty else None
        else:
            ttm_periods = []; ttm_num = 0; ttm_contig = False; rev_ttm_calc = prof_ttm_calc = eps_ttm_calc = None; cons_latest = None
        # Screener TTM at platform as_of
        s_ttm_same = screener_ttm_at(sp, api_fund_asof) if api_fund_asof else None
        ttm_rev_same_diff = pct_diff(f.get("revenue_ttm_cr"), s_ttm_same["sales_sum"]) if s_ttm_same else None
        # evidence eps_ttm
        fe_obs = (((d.get("stock_intelligence") or {}).get("facts") or {}).get("fundamental_evidence") or {}).get("observations") or {}
        eps_ev = fnum((fe_obs.get("eps_ttm") or {}).get("value"))
        ttm_eps_same_diff = pct_diff(eps_ev, s_ttm_same["eps_sum"]) if (s_ttm_same and eps_ev is not None) else None
        # staleness vs Screener latest quarter
        fund_months_stale = None
        if api_fund_asof and scr_latest_q_date:
            fund_months_stale = round((pd.Timestamp(scr_latest_q_date) - pd.Timestamp(api_fund_asof)).days / 30.44, 1)
        fund_missing = not any(f.get(k) is not None for k in ("pe_ratio", "roe_pct", "revenue_ttm_cr"))
        fund_status = "FAIL_MISSING" if fund_missing else ("FAIL_STALE" if (fund_months_stale is not None and fund_months_stale > 1) else "PASS")
        if qr_basis_mixed or bad_labels or not ttm_contig:
            if fund_status == "PASS": fund_status = "FAIL"
        row.update(fund_status=fund_status, api_fund_as_of=api_fund_asof, qr_latest_date=qr_latest_date,
                   qr_latest_basis=qr_latest_basis, qr_basis_mixed=qr_basis_mixed, qr_rows=qr_rows_n,
                   qr_missing_recent_q=";".join([x for x in missing_q if x]) if missing_q else "-",
                   qr_bad_window_label_count=len(bad_labels), qr_bad_date_start_count=len(bad_starts),
                   qr_bad_filing_date_count=len(bad_filings), qr_latest_consolidated_date=cons_latest,
                   ttm_num_quarters=ttm_num, ttm_periods=";".join(ttm_periods), ttm_contiguous=bool(ttm_contig) if qr_rows_n else None,
                   api_revenue_ttm_cr=f.get("revenue_ttm_cr"), api_profit_ttm_cr=f.get("profit_ttm_cr"),
                   api_eps_ttm_evidence=eps_ev,
                   qr_ttm_revenue_cr=rev_ttm_calc, qr_ttm_profit_cr=prof_ttm_calc,
                   api_vs_qr_ttm_rev_diff_pct=pct_diff(f.get("revenue_ttm_cr"), rev_ttm_calc) if rev_ttm_calc else None,
                   api_vs_qr_ttm_profit_diff_pct=pct_diff(f.get("profit_ttm_cr"), prof_ttm_calc) if prof_ttm_calc else None,
                   screener_ttm_sales_cr=sp.get("ttm_sales_cr"), screener_latest_quarter=scr_latest_q,
                   fund_vs_screener_latest_months_stale=fund_months_stale,
                   api_ttm_vs_screener_same_period_rev_diff_pct=ttm_rev_same_diff,
                   api_eps_ttm_vs_screener_same_period_diff_pct=ttm_eps_same_diff,
                   qtr_sales_growth_api=f.get("qtr_sales_growth_pct"), qtr_sales_yoy_screener_latest=sp.get("latest_sales_yoy_pct"),
                   qtr_profit_growth_api=f.get("qtr_profit_growth_pct"), qtr_np_yoy_screener_latest=sp.get("latest_np_yoy_pct"),
                   screener_latest_quarter_is_standalone=("(S)" in str(scr_latest_q)),
                   qr_label_examples="; ".join(bad_labels[:2]), qr_bad_filing_examples="; ".join(bad_filings[:2]))
        add_check(sym, "fundamentals", "Quarterly results latest quarter / freshness vs Screener latest quarter", fund_status,
                  f"as_of={api_fund_asof}; QR_latest={qr_latest_date} ({qr_latest_basis}); rows={qr_rows_n}",
                  f"Screener latest={scr_latest_q} ({scr_latest_q_date}); Screener TTM sales={sp.get('ttm_sales_cr')}",
                  f"months_stale={fund_months_stale}; missing_recent={missing_q}",
                  "quarterly_results.csv vs Screener consolidated page (26-Dec-2026)",
                  "daily_refresh has no financial_results stage; NSE XBRL bulk ingestion stops 2024/2025; 8 Nifty50 symbols absent")
        add_check(sym, "fundamentals", "TTM uses 4 contiguous quarters (Consolidated preference)", "MISSING" if not qr_rows_n else ("PASS" if ttm_contig else "FAIL"),
                  f"periods={ttm_periods}; rev={rev_ttm_calc}; eps={eps_ttm_calc}",
                  f"Screener 4Q to {api_fund_asof}: {s_ttm_same}",
                  f"same_period_rev_diff={ttm_rev_same_diff}%; same_period_eps_diff={ttm_eps_same_diff}%",
                  "valuation_engine._compute_ttm lines 100-156 (tail(4) without continuity check)")
        add_check(sym, "fundamentals", "Statement basis mixing (Standalone+Consolidated) and window/filing/date_start labels",
                  "MISSING" if not qr_rows_n else ("PASS" if (not qr_basis_mixed and not bad_labels and not bad_starts and not bad_filings) else "FAIL"),
                  f"bases={qr_bases}; bad_labels={len(bad_labels)}; bad_date_start={len(bad_starts)}; bad_filing={len(bad_filings)}",
                  "single consistent basis & correct FY window/filing", f"examples labels={bad_labels[:2]}; starts={bad_starts[:2]}; filings={bad_filings[:2]}",
                  "financial_results_engine parsing/normalization + yfinance fallback")
        # API artifact TTM vs current local QR and vs Screener 4Q at API as_of
        api_vs_qr = pct_diff(f.get("revenue_ttm_cr"), rev_ttm_calc) if (f.get("revenue_ttm_cr") is not None and rev_ttm_calc) else None
        add_check(sym, "fundamentals", "API revenue_ttm matches current quarterly_results last-4 TTM", "FAIL_MISSING" if api_vs_qr is None else ("PASS" if abs(api_vs_qr) <= 1 else "FAIL"),
                  f"api_revenue_ttm={f.get('revenue_ttm_cr')}", f"qr_last4_revenue_ttm={rev_ttm_calc}",
                  f"diff={api_vs_qr}%", "valuation_scores.csv (mtime 2026-07-03) vs quarterly_results.csv (mtime 2026-12-25)",
                  "valuation_scores artifact not rebuilt after QR updates; stale/partial TTM baked into API")
        add_check(sym, "fundamentals", "API TTM vs Screener 4-quarter revenue ending at API as_of", "FAIL_MISSING" if ttm_rev_same_diff is None else ("PASS" if abs(ttm_rev_same_diff) <= 10 else "FAIL"),
                  f"api_revenue_ttm={f.get('revenue_ttm_cr')}; as_of={api_fund_asof}",
                  f"screener_4q_sum={s_ttm_same.get('sales_sum') if s_ttm_same else None}; periods={s_ttm_same.get('periods') if s_ttm_same else None}",
                  f"diff={ttm_rev_same_diff}%", "Screener consolidated quarterly table (26-Dec-2026)",
                  "valuation_scores TTM is partial/non-contiguous (tail(4) with missing/mixed basis)")
        if fund_status != "PASS": fails.append("fundamentals")

        # ---------- valuation ----------
        vrow = vs.loc[sym] if sym in vs.index else None
        extrow = ext.loc[sym] if sym in ext.index else None
        api_pe = fnum(f.get("pe_ratio")); scr_pe = sp.get("pe")
        api_roe = fnum(f.get("roe_pct")); scr_roe = sp.get("roe_pct")
        api_roce = fnum(f.get("roce_pct")); scr_roce = sp.get("roce_pct")
        api_bv = fnum(f.get("book_value_per_share")); scr_bv = sp.get("book_value")
        api_opm = fnum(f.get("opm_pct")); scr_opm = sp.get("ttm_opm_pct")
        roe_net_margin_calc = round(fnum(f.get("profit_ttm_cr")) / fnum(f.get("revenue_ttm_cr")) * 100, 2) if (fnum(f.get("profit_ttm_cr")) and fnum(f.get("revenue_ttm_cr"))) else None
        roe_is_net_margin = (api_roe is not None and roe_net_margin_calc is not None and abs(api_roe - roe_net_margin_calc) <= 0.02)
        pe_diff_pct = pct_diff(api_pe, scr_pe)
        roe_diff_pp = diff(api_roe, scr_roe)
        roce_diff_pp = diff(api_roce, scr_roce)
        bv_diff_pct = pct_diff(api_bv, scr_bv)
        opm_diff_pp = diff(api_opm, scr_opm)
        mcap_diff_pct = pct_diff(f.get("market_cap_cr"), sp.get("market_cap_cr"))
        # valuation score row
        val_math_diff = None; growth_bug = None; corrected_score = None; corrected_label = None; label_flipped = None; val_label_api = None; val_score_api = None
        if vrow is not None:
            val_score_api = fnum(vrow.get("valuation_score")); val_label_api = vrow.get("valuation_label")
            recomputed = round(0.4 * fnum(vrow.get("pe_score")) + 0.4 * fnum(vrow.get("roe_score")) + 0.2 * fnum(vrow.get("growth_score")), 2)
            val_math_diff = diff(val_score_api, recomputed)
            growth_bug = bool(pd.isna(vrow.get("yoy_profit_pct")) and fnum(vrow.get("growth_score")) == 100)
            corrected_score = round(0.4 * fnum(vrow.get("pe_score")) + 0.4 * fnum(vrow.get("roe_score")) + 0.2 * (50 if growth_bug else fnum(vrow.get("growth_score"))), 2)
            corrected_label = label_for_score(corrected_score)
            label_flipped = bool(corrected_label != val_label_api)
            val_status = "PASS"
            if growth_bug or roe_is_net_margin or (fund_months_stale and fund_months_stale > 1):
                val_status = "FAIL_STALE_MISDEFINED"
        else:
            val_status = "FAIL_MISSING"
        if fund_missing and vrow is None: val_status = "FAIL_MISSING"
        ext_asof = str(extrow.get("as_of_date"))[:10] if extrow is not None else None
        ext_stale_days = (trade_dt - pd.Timestamp(ext_asof)).days if ext_asof else None
        row.update(valuation_status=val_status, api_pe=api_pe, screener_pe=scr_pe, pe_diff_pct=pe_diff_pct,
                   api_roe=api_roe, screener_roe=scr_roe, roe_diff_pp=roe_diff_pp,
                   roe_net_margin_calc=roe_net_margin_calc, roe_is_net_margin=roe_is_net_margin,
                   api_roce=api_roce, screener_roce=scr_roce, roce_diff_pp=roce_diff_pp,
                   api_bv=api_bv, screener_bv=scr_bv, bv_diff_pct=bv_diff_pct,
                   api_opm=api_opm, screener_ttm_opm=scr_opm, opm_diff_pp=opm_diff_pp,
                   ext_as_of=ext_asof, ext_stale_days=ext_stale_days,
                   extended_fin_anomaly=bool((bv_diff_pct is not None and abs(bv_diff_pct) > 25) or (roce_diff_pp is not None and abs(roce_diff_pp) > 10) or (opm_diff_pp is not None and abs(opm_diff_pp) > 5)),
                   valuation_score_api=val_score_api, valuation_label_api=val_label_api,
                   val_score_math_diff=val_math_diff, val_growth_nan_bug=growth_bug,
                   val_score_corrected=corrected_score, val_label_corrected=corrected_label,
                   val_label_flipped=label_flipped, pe_score=fnum(vrow.get("pe_score")) if vrow is not None else None,
                   roe_score=fnum(vrow.get("roe_score")) if vrow is not None else None,
                   growth_score=fnum(vrow.get("growth_score")) if vrow is not None else None,
                   yoy_profit_pct=fnum(vrow.get("yoy_profit_pct")) if vrow is not None else None,
                   api_market_cap_cr=f.get("market_cap_cr"), screener_market_cap_cr=sp.get("market_cap_cr"), mcap_diff_pct=mcap_diff_pct,
                   ext_roce_pct=fnum(extrow.get("roce_pct")) if extrow is not None else None,
                   ext_bv=fnum(extrow.get("book_value_per_share")) if extrow is not None else None)
        add_check(sym, "valuation", "P/E at current price vs Screener P/E", "PASS" if (pe_diff_pct is not None and abs(pe_diff_pct) <= 10) else ("FAIL_MISSING" if api_pe is None else "FAIL"),
                  f"P/E={api_pe}; mcap={f.get('market_cap_cr')}", f"Screener P/E={scr_pe}; CMP={sp.get('cmp')}; ttm_eps={sp.get('ttm_eps')}",
                  f"diff={pe_diff_pct}%", "valuation_scores.csv (as_of=" + str(api_fund_asof) + ") vs Screener 26-Dec-2026",
                  "stale price/earnings artifact; valuation_engine not scheduled")
        add_check(sym, "valuation", "ROE definition (net margin mislabeled as ROE)", "FAIL" if roe_is_net_margin else ("PASS" if api_roe is not None else "FAIL_MISSING"),
                  f"roe_pct={api_roe}; profit_ttm/rev_ttm={roe_net_margin_calc}%", f"Screener ROE={scr_roe}%",
                  f"roe_diff={roe_diff_pp}pp; platform_roe==net_margin={roe_is_net_margin}",
                  "valuation_engine.py:232 'labelled roe_pct for API compat; actually net margin'",
                  "code sets roe_pct = profit_ttm/revenue_ttm*100; stock_intelligence marks it UNTRUSTED_SOURCE")
        add_check(sym, "valuation", "ROCE / Book Value / OPM freshness vs Screener", "FAIL" if (api_roce is not None and ext_stale_days and ext_stale_days > 365) else ("FAIL_MISSING" if api_roce is None else "PASS"),
                  f"roce={api_roce}; bv={api_bv}; opm={api_opm}; ext_as_of={ext_asof}",
                  f"Screener ROCE={scr_roce}; BV={scr_bv}; TTM OPM={scr_opm}",
                  f"roce_diff={roce_diff_pp}pp; bv_diff={bv_diff_pct}%; opm_diff={opm_diff_pp}pp; ext_stale_days={ext_stale_days}",
                  "extended_financials.csv vs Screener (26-Dec-2026)", "extended_financials engine stale at 2024-12-31")
        add_check(sym, "valuation", "Valuation score arithmetic & NaN growth default", "FAIL" if (growth_bug or (val_math_diff is not None and abs(val_math_diff) > 0.02) or label_flipped) else ("FAIL_MISSING" if vrow is None else "PASS"),
                  f"score={val_score_api}; label={val_label_api}; growth_score={fnum(vrow.get('growth_score')) if vrow is not None else None}; yoy_profit={fnum(vrow.get('yoy_profit_pct')) if vrow is not None else None}",
                  f"corrected_score={corrected_score}; corrected_label={corrected_label}",
                  f"math_diff={val_math_diff}; growth_nan_bug={growth_bug}; label_flipped={label_flipped}",
                  "valuation_engine.py lines 259-268 (NaN truthy -> min(100,50+NaN)=100)",
                  "missing yoy_profit_pct becomes growth_score 100 instead of default 50; +10 score inflation")
        if not val_status.startswith("PASS"): fails.append("valuation")

        # ---------- shareholding ----------
        shp_q = sh.get("window_label"); shp_end = sh.get("quarter_end_date")
        api_prom = fnum(sh.get("promoter_pct")); api_fii = fnum(sh.get("fii_pct")); api_dii = fnum(sh.get("dii_pct")); api_pub = fnum(sh.get("public_pct"))
        sp_q = sp.get("shp_latest_label"); sp_q_date = label_to_qdate(sp_q)
        shp_q_date = None; shp_q_lab = None
        if shp_end:
            try:
                dt = pd.to_datetime(shp_end, dayfirst=True, errors="coerce")
                if pd.notna(dt):
                    shp_q_date = dt.strftime("%Y-%m-%d"); shp_q_lab = dt.strftime("%b %Y")
            except Exception:
                pass
        shp_months_behind = None
        if shp_q_date and sp_q_date:
            shp_months_behind = round((pd.Timestamp(sp_q_date) - pd.Timestamp(shp_q_date)).days / 30.44, 1)
        # same-quarter comparison to Screener
        shp_same = (sp.get("shp_data") or {}).get(shp_q_lab) if shp_q_lab else None
        sd_prom = diff(api_prom, shp_same.get("promoter") if shp_same else None)
        sd_fii = diff(api_fii, shp_same.get("fii") if shp_same else None)
        sd_dii = diff(api_dii, shp_same.get("dii") if shp_same else None)
        sd_vals = [abs(x) for x in (sd_prom, sd_fii, sd_dii) if x is not None]
        same_max = round(max(sd_vals), 3) if sd_vals else None
        pub_nonprom = None
        if api_prom is not None and api_pub is not None:
            pub_nonprom = abs(api_pub - (100 - api_prom)) <= 5.0
        pub_same_actual = shp_same.get("public") if shp_same else None
        pub_same_diff = diff(api_pub, pub_same_actual)
        pub_actual_match = (abs(api_pub - pub_same_actual) <= 0.2) if (api_pub is not None and pub_same_actual is not None) else None
        # exact same quarter promotion compare
        shp_bogus = (shp_q_lab not in (sp.get("shp_periods") or [])) if shp_q_lab else True
        shp_status = "FAIL"
        if shp_bogus or (shp_months_behind and shp_months_behind > 3) or pub_nonprom or (same_max is not None and same_max > 0.2):
            shp_status = "FAIL_STALE_BROKEN" if shp_bogus and (shp_q in ("Q1FY14", "Q3FY13") or shp_bogus) else "FAIL_STALE_DEFINITION"
        else:
            shp_status = "PASS"
        # holding trends csv
        htg = ht_csv[ht_csv["symbol"] == sym].copy()
        ht_bad = []
        for _, rr in htg.iterrows():
            qend = str(rr.get("quarter_end_date"))
            if not valid_ht_period(pd.to_datetime(qend, dayfirst=True, errors="coerce")):
                ht_bad.append(f"{rr.get('period')}@{qend}")
        ht_latest = None
        if not htg.empty:
            htg["_d"] = pd.to_datetime(htg["quarter_end_date"], format="%d-%b-%Y", errors="coerce")
            ht_latest = str(htg.sort_values("_d").iloc[-1]["period"])
        ht_dates = set(pd.to_datetime(htg["quarter_end_date"], format="%d-%b-%Y", errors="coerce").dt.strftime("%Y-%m-%d").dropna()) if not htg.empty else set()
        ht_missing_recent = [window_from_date(x) for x in ("2026-06-30", "2026-09-30") if x not in ht_dates]
        row.update(shareholding_status=shp_status, api_shp_quarter=shp_q, api_shp_quarter_end=shp_q_date,
                   api_promoter_pct=api_prom, api_fii_pct=api_fii, api_dii_pct=api_dii, api_public_pct=api_pub,
                   screener_shp_latest_q=sp_q, screener_shp_latest_q_date=sp_q_date, shp_months_behind_screener=shp_months_behind,
                   shp_same_qtr_promoter_diff_pp=sd_prom, shp_same_qtr_fii_diff_pp=sd_fii, shp_same_qtr_dii_diff_pp=sd_dii,
                   shp_same_qtr_max_diff_pp=same_max,
                   screener_latest_promoter_pct=sp.get("shp_promoter_pct"), screener_latest_fii_pct=sp.get("shp_fii_pct"),
                   screener_latest_dii_pct=sp.get("shp_dii_pct"), screener_latest_public_pct=sp.get("shp_public_pct"),
                   promoter_change_to_latest_pp=diff(sp.get("shp_promoter_pct"), api_prom),
                   fii_change_to_latest_pp=diff(sp.get("shp_fii_pct"), api_fii),
                   dii_change_to_latest_pp=diff(sp.get("shp_dii_pct"), api_dii),
                   public_pct_is_nonpromoter_proxy=pub_nonprom, public_pct_is_actual_public=pub_actual_match,
                   public_pct_vs_screener_same_q_pp=pub_same_diff,
                   public_pct_vs_screener_latest_pp=diff(api_pub, sp.get("shp_public_pct")),
                   ht_bad_quarters=";".join(ht_bad), ht_latest_period=ht_latest, ht_missing_recent_quarters=";".join(ht_missing_recent),
                   screener_shp_same_q_values=json.dumps(shp_same) if shp_same else None)
        add_check(sym, "shareholding", "Latest quarter freshness vs Screener latest", "PASS" if (shp_months_behind is not None and shp_months_behind <= 3 and not shp_bogus) else "FAIL",
                  f"{shp_q} ({shp_end}); prom={api_prom}, FII={api_fii}, DII={api_dii}, public={api_pub}",
                  f"Screener latest={sp_q} ({sp_q_date}); prom={sp.get('shp_promoter_pct')}, FII={sp.get('shp_fii_pct')}, DII={sp.get('shp_dii_pct')}, public={sp.get('shp_public_pct')}",
                  f"months_behind={shp_months_behind}; changes prom={diff(sp.get('shp_promoter_pct'), api_prom)}pp, FII={diff(sp.get('shp_fii_pct'), api_fii)}pp, DII={diff(sp.get('shp_dii_pct'), api_dii)}pp",
                  "shareholding.csv vs Screener shareholding (26-Dec-2026)", "shareholding_engine not scheduled in daily_refresh; last run Jul-2026")
        add_check(sym, "shareholding", "Same-quarter values (promoter/FII/DII) vs Screener", "PASS" if (same_max is not None and same_max <= 0.2) else ("FAIL_MISSING" if same_max is None else "FAIL"),
                  f"prom={api_prom}, FII={api_fii}, DII={api_dii}", json.dumps(shp_same), f"max_same_q_diff={same_max}pp", "quarterly_shp.csv vs Screener same quarter")
        add_check(sym, "shareholding", "public_pct = actual public float (not 100-promoter)", "FAIL_MISSING" if pub_actual_match is None else ("PASS" if pub_actual_match else "FAIL"),
                  f"public_pct={api_pub}; promoter={api_prom}", f"Screener same-q public={shp_same.get('public') if shp_same else None}; latest public={sp.get('shp_public_pct')}",
                  f"platform non-promoter proxy={pub_nonprom}; diff vs same-q actual public={pub_same_diff}pp", "shareholding_engine / quarterly_shp.csv", "public_pct populated as non-promoter (100-promoter) instead of PublicShareholding")
        add_check(sym, "shareholding", "holding_trends quarter dates & recent quarters", "FAIL" if (ht_bad or ht_missing_recent) else "PASS",
                  f"latest={ht_latest}; bad_dates={ht_bad}", "quarter dates & Q1/Q2FY27 present", f"missing_recent={ht_missing_recent}",
                  "data/NSE/shareholding/holding_trends.csv", "bogus quarter dates from NSE SHP parse; stale source")
        if not shp_status.startswith("PASS"): fails.append("shareholding")

        # ---------- key levels ----------
        kl_asof = kl.get("as_of_date"); kl_close = fnum(kl.get("close"))
        kl_sup = fnum(kl.get("conf_sup_1")); kl_res = fnum(kl.get("conf_res_1")); kl_ent = fnum(kl.get("entry_zone_low")); kl_stop = fnum(kl.get("stop_loss"))
        kl_stale_days = (trade_dt - pd.Timestamp(kl_asof)).days if kl_asof else None
        sup_above = bool(kl_sup is not None and close_api is not None and kl_sup > close_api)
        ent_above = bool(kl_ent is not None and close_api is not None and kl_ent > close_api)
        stop_above = bool(kl_stop is not None and close_api is not None and kl_stop > close_api)
        res_below = bool(kl_res is not None and close_api is not None and kl_res < close_api)
        if not kl or not kl_asof:
            kl_status = "FAIL_MISSING"
        elif kl_stale_days and kl_stale_days > 5:
            kl_status = "FAIL_STALE"
        else:
            kl_status = "PASS"
        row.update(key_levels_status=kl_status, kl_as_of=kl_asof, kl_stale_days=kl_stale_days, kl_close=kl_close,
                   kl_sup_1=kl_sup, kl_support_above_cmp=sup_above, kl_entry_zone_low=kl_ent, kl_entry_above_cmp=ent_above,
                   kl_stop_loss=kl_stop, kl_stop_above_cmp=stop_above, kl_res_1=kl_res, kl_res_1_below_cmp=res_below)
        add_check(sym, "key_levels", "Key levels as_of == latest session (2026-12-24)", kl_status, f"as_of={kl_asof}; close={kl_close}",
                  f"latest={trade_dt.date()}; CMP={close_api}", f"stale_days={kl_stale_days}", "key_levels.csv mtime 2026-07-04; not scheduled")
        kflags = bool(sup_above or ent_above or stop_above or res_below)
        add_check(sym, "key_levels", "Support/entry/stop below CMP and resistance above CMP (relative to current price)",
                  "MISSING" if kl_status == "FAIL_MISSING" else ("WARN_INCONSISTENT_STALE" if (kl_status == "FAIL_STALE" and kflags) else ("INFO_STALE_CONSISTENT" if kl_status == "FAIL_STALE" else ("WARN_INCONSISTENT" if kflags else "PASS"))),
                  f"S1={kl_sup} ({'above' if sup_above else 'below'} CMP); entry_low={kl_ent} ({'above' if ent_above else 'below'}); stop={kl_stop} ({'above' if stop_above else 'below'}); R1={kl_res} ({'below' if res_below else 'above'})",
                  f"CMP={close_api}", f"flags: sup_above={sup_above}, entry_above={ent_above}, stop_above={stop_above}, res_below={res_below}", "stale key_levels vs live close")
        if kl_status != "PASS": fails.append("key_levels")

        # ---------- news / consensus / AGM / management ----------
        news_latest = news.get("latest_date"); news_stale_days = (trade_dt - pd.Timestamp(news_latest)).days if news_latest else None
        news_status = "MISSING" if not news else ("FAIL_STALE" if news_stale_days is not None and news_stale_days > 14 else "PASS")
        cons_asof = cons.get("as_of_date"); cons_stale_days = (trade_dt - pd.Timestamp(cons_asof)).days if cons_asof else None
        cons_signals = str(cons.get("signals_used") or "")
        cons_malformed = "||" in cons_signals
        cons_status = "MISSING" if not cons else ("FAIL_STALE" if cons_stale_days is not None and cons_stale_days > 14 else "PASS")
        agm_date = agm.get("date"); agm_type = agm.get("announcement_type"); agm_key = str(agm.get("key_decision") or "")
        agm_is_actual = bool(agm_type and str(agm_type).upper() in ("AGM", "EGM", "AGM_EGM")) or bool(re.search(r"annual general meeting|\bagm\b", agm_key, re.I))
        off_dates = official_agm_dates.get(sym, [])
        agm_date_matches = bool(agm_date and str(agm_date)[:10] in off_dates)
        agm_status = "MISSING" if not agm else ("FAIL_MISCLASSIFIED" if not agm_is_actual else ("PASS" if agm_date_matches else "WARN_DATE"))
        row.update(news_latest_date=news_latest, news_status=news_status, news_stale_days=news_stale_days, news_count_7d=news.get("news_count_7d"),
                   consensus_as_of=cons_asof, consensus_label=cons.get("consensus_label"), consensus_signals=cons_signals,
                   consensus_status=cons_status, consensus_malformed_signals=cons_malformed,
                   agm_date=agm_date, agm_type=agm_type, agm_status=agm_status, agm_date_matches_official=agm_date_matches,
                   nse_official_agm_2026_dates=";".join(off_dates), nse_official_agm_mentioned=bool(off_dates),
                   management_as_of=mgmt.get("as_of_date"), management_announcement_types=mgmt.get("announcement_types"),
                   management_label=mgmt.get("management_label"), management_score=mgmt.get("management_score"))
        add_check(sym, "news", "News signal recency (7-day card) vs latest trading date", news_status,
                  f"latest={news_latest}; count_7d={news.get('news_count_7d')}", "expected recent within 7-14 days", f"stale_days={news_stale_days}",
                  "news_signals.csv/news_sentiment.csv mtime 2026-07-03; not scheduled")
        add_check(sym, "consensus", "Multi-signal consensus recency & well-formed signals_used", cons_status if cons_status != "FAIL_STALE" else ("FAIL_STALE_MALFORMED" if cons_malformed else "FAIL_STALE"),
                  f"as_of={cons_asof}; label={cons.get('consensus_label')}; signals={cons_signals}", "fresh multi-signal consensus",
                  f"stale_days={cons_stale_days}; malformed={cons_malformed}", "consensus_scores.csv mtime 2026-07-03; not scheduled")
        add_check(sym, "agm", "AGM card is an actual AGM/EGM signal & date matches NSE 2026 AGM announcement", agm_status,
                  f"date={agm_date}; type={agm_type}; key={agm_key[:80]}", f"official AGM-related 2026 announcement dates={off_dates}",
                  f"actual_agm={agm_is_actual}; date_matches={agm_date_matches}", "agm_signals.csv vs company_announcements.csv (NSE 2026)",
                  "agm_intelligence_engine selects latest governance announcement (takeover/management/capex) not AGM filing; stale Jul-2026")
        if any(x != "PASS" and not str(x).startswith("WARN") for x in (news_status, cons_status, agm_status)):
            fails.append("news/consensus/agm")

        # ---------- corporate confidence & data_status ----------
        cc_asof = cc.get("as_of_date"); cc_future_days = (pd.Timestamp(cc_asof) - audit_dt).days if cc_asof else None
        cc_status = "MISSING" if not cc else ("FAIL_FUTURE_ASOF" if cc_future_days and cc_future_days > 0 else "PASS")
        ds_asof = ds.get("as_of"); ds_lims = "; ".join(ds.get("limitations") or [])
        ds_future = any("future" in str(x).lower() for x in (ds.get("limitations") or []))
        ds_sources = [str(x).lower() for x in (ds.get("source") or [])]
        ds_ds = [str(k).lower() for k in (ds.get("datasets") or {}).keys()]
        stale_terms = ["fundamental", "quarterly", "valuation", "shareholding", "holding_trends", "key_levels", "news", "consensus", "agm"]
        covered = [t for t in stale_terms if any(t in s for s in ds_sources) or any(t in k for k in ds_ds)]
        row.update(cc_as_of=cc_asof, cc_future_days=cc_future_days, cc_status=cc_status, cc_score=cc.get("confidence_score_12m"),
                   cc_action_count=cc.get("action_count_12m"), cc_last_action=cc.get("last_action_type"),
                   data_status_as_of=ds_asof, data_status_future_limitation=ds_future,
                   data_status_dataset_count=len(ds_ds), data_status_covers_stale_sections=bool(covered),
                   data_status_covered_stale=",".join(covered))
        add_check(sym, "corporate_confidence_data_status", "corporate_confidence as_of_date not in future", cc_status,
                  f"as_of={cc_asof}; score={cc.get('confidence_score_12m')}; actions={cc.get('action_count_12m')}",
                  f"audit_date={audit_dt.date()}", f"future_days={cc_future_days}", "corporate_action_intelligence_engine.py:277 global max ex_date",
                  "uses global max future ex_date (IOC 2026-12-30/CANFINHOME 2026-12-29) for every symbol")
        add_check(sym, "corporate_confidence_data_status", "data_status as_of EOD & covers stale fundamental/ownership/news/key-level datasets", "FAIL" if (ds_future or not covered) else "PASS",
                  f"as_of={ds_asof}; future_limitation={ds_future}; datasets={len(ds_ds)}; covered_stale={covered}",
                  "as_of=2026-12-24 & covers all displayed datasets", f"limitations={ds_lims}", "data_status source list only 7 fresh datasets")
        if cc_status != "PASS" or ds_future or not covered: fails.append("corporate_confidence/data_status")

        # ---------- insights ----------
        insights = d.get("analyst_insights") or []
        ins_val = any(str(x).startswith("Valuation:") for x in insights)
        ins_own = [str(x) for x in insights if str(x).startswith("Ownership flow:")]
        own_period = None
        if ins_own:
            m = re.search(r"Q\dFY\d+", ins_own[0])
            if m: own_period = m.group()
        ins_own_stale = bool(ins_own and own_period and own_period != "Q2FY27")
        ins_stale = bool(ins_val or ins_own_stale or (ins_own and "Q4FY26" in ins_own[0]))
        row.update(insights_count=len(insights), insights_valuation_line=ins_val, insights_ownership_period=own_period,
                   insights_stale_inputs=ins_stale)
        add_check(sym, "insights", "Analyst insights cite fresh fundamentals/ownership", "FAIL_STALE_INPUTS" if ins_stale else "PASS",
                  f"valuation_line={ins_val}; ownership_period={own_period}; insights={len(insights)}", "latest Sep-2026 fundamentals/shareholding",
                  None, "backend/routers/stocks.py _generate_insights consumes stale fundamentals/shareholding")
        if ins_stale: fails.append("insights")

        row["fail_sections"] = ";".join(fails)
        row["overall_status"] = "FAIL" if any(x in fails for x in ["fundamentals", "valuation", "shareholding", "key_levels", "news/consensus/agm"]) else ("WARN" if fails else "PASS")
        main_rows.append(row)
    main_df = pd.DataFrame(main_rows)
    checks_df = pd.DataFrame(check_rows)
    if not checks_df.empty:
        sym_to_u = {s: const_by[s]["universe"] for s in syms if s in const_by}
        checks_df.insert(0, "universe", checks_df["symbol"].map(sym_to_u))
    return main_df, checks_df

# ── CLI ─────────────────────────────────────────────────────────────────────
def _auto_trade_date(root: Path) -> pd.Timestamp:
    files = sorted((root / "data/NSE/adjusted_equity").glob("**/*.parquet"))
    if not files:
        return pd.Timestamp("2026-12-24")
    try:
        return pd.Timestamp(files[-1].stem.replace("bhavcopy_", ""))
    except Exception:
        return pd.Timestamp("2026-12-24")

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Stock Page Data Audit Harness")
    sub = ap.add_subparsers(dest="command")
    r = sub.add_parser("run", help="run audit on a universe")
    r.add_argument("--mode", choices=["offline", "live"], default="offline")
    r.add_argument("--universe-file", type=Path, default=DEFAULT_UNIVERSE)
    r.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    r.add_argument("--api-base", default=DEFAULT_API_BASE)
    r.add_argument("--output-dir", type=Path, default=None)
    r.add_argument("--tag", default="recheck")
    r.add_argument("--audit-date", "--as-of", dest="audit_date", default=None)
    r.add_argument("--trade-date", default=None)
    r.add_argument("--refresh", action="store_true")
    r.add_argument("--screener-delay", type=float, default=3.0)
    r.add_argument("--baseline-verdict", type=Path, default=None)
    d = sub.add_parser("diff", help="diff a current verdict CSV against baseline")
    d.add_argument("--baseline", type=Path, required=True)
    d.add_argument("--current", type=Path, required=True)
    d.add_argument("--output", type=Path, required=True)
    sub.add_parser("fixtures", help="run offline fixture self-checks")
    args = ap.parse_args(argv)

    if args.command == "fixtures":
        return run_fixture_self_checks()
    if args.command == "diff":
        out = diff_verdicts(args.baseline, args.current, args.output)
        print(f"wrote diff {args.output} ({len(out)} metrics; improved={int((out.status=='IMPROVED').sum())}, regressed={int((out.status=='REGRESSED').sum())})")
        return 0
    if args.command != "run":
        ap.print_help(); return 2

    audit_dt = pd.Timestamp(args.audit_date) if args.audit_date else pd.Timestamp(datetime.now().date())
    trade_dt = pd.Timestamp(args.trade_date) if args.trade_date else _auto_trade_date(ROOT)
    spec = pd.read_csv(args.universe_file)
    if "symbol" not in spec.columns:
        raise SystemExit("universe file must contain symbol column")
    spec["symbol"] = spec["symbol"].astype(str).str.strip().str.upper()
    if "universe" not in spec.columns:
        spec["universe"] = "ALL"
    spec["universe"] = spec["universe"].astype(str).str.strip().str.upper()
    ensure_caches(spec, args.cache_dir, args.mode, args.api_base, audit_dt, refresh=args.refresh, screener_delay=args.screener_delay)
    raw, checks = run_audit(args.universe_file, args.cache_dir, audit_dt, trade_dt, ROOT)
    raw = _normalise_raw(raw, args.cache_dir)
    out_dir = args.output_dir or (ROOT / "docs" / "audits" / f"recheck_{args.tag}")
    out_dir.mkdir(parents=True, exist_ok=True)
    tag = args.tag
    raw_path = out_dir / f"stock_page_audit_raw_{tag}.csv"
    checks_path = out_dir / f"stock_page_audit_checks_{tag}.csv"
    summary_path = out_dir / f"stock_page_audit_summary_{tag}.csv"
    verdict_path = out_dir / f"stock_page_audit_verdict_{tag}.csv"
    raw.to_csv(raw_path, index=False)
    checks.to_csv(checks_path, index=False)
    summary = build_summary(raw)
    summary.to_csv(summary_path, index=False)
    for u in sorted(raw["universe"].dropna().unique()):
        summary[summary["universe"] == u].to_csv(out_dir / f"stock_page_audit_summary_{u.lower()}_{tag}.csv", index=False)
    verdict = build_verdict(raw)
    verdict.to_csv(verdict_path, index=False)
    print(f"WROTE raw={raw_path} rows={len(raw)}")
    print(f"WROTE checks={checks_path} rows={len(checks)}")
    print(f"WROTE summary={summary_path} rows={len(summary)}")
    print(f"WROTE verdict={verdict_path} rows={len(verdict)}")
    if args.baseline_verdict:
        diff_path = out_dir / f"stock_page_audit_diff_vs_baseline_{tag}.csv"
        diff = diff_verdicts(args.baseline_verdict, verdict_path, diff_path)
        print(f"WROTE diff={diff_path} improved={int((diff.status=='IMPROVED').sum())} regressed={int((diff.status=='REGRESSED').sum())} unchanged={int((diff.status=='UNCHANGED').sum())}")
    print("\nVERDICT SUMMARY:")
    show = [c for c in ["metric_id", "all_150_problem_pct", "same_problem_all_3_universes"] if c in verdict.columns]
    print(verdict[show].to_string(index=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
