"""
Data Operations Router — Phase 11 (GUI v2)
GET  /api/data/status          -- integrity report for all data modules
GET  /api/data/run/{engine}    -- SSE stream: spawn engine subprocess, stream output live
GET  /api/data/engines         -- list available engines + descriptions
"""

import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Generator

_TQDM_RE = re.compile(r'^\s*\S.*:\s+\d+%\|')
_IST = timezone(timedelta(hours=5, minutes=30))

import pandas as pd
from fastapi import APIRouter
from fastapi.responses import StreamingResponse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger
from engines.common.run_progress import PROGRESS_PREFIX

logger = get_logger("data_ops")
router = APIRouter(prefix="/api/data", tags=["data_ops"])

# ── Process lifecycle management ──────────────────────────────────────────────
# Only one engine subprocess runs at a time.  _current_run_id is incremented on
# every kill so that orphaned SSE generators detect they are stale and exit.

_running_proc: "subprocess.Popen | None" = None
_proc_lock    = threading.Lock()
_current_run_id: int = 0


def _kill_running() -> bool:
    """Terminate the current subprocess (if any). Returns True if something was killed."""
    global _running_proc, _current_run_id
    _current_run_id += 1          # invalidates all active SSE generators
    killed = False
    with _proc_lock:
        if _running_proc is not None and _running_proc.poll() is None:
            try:
                _running_proc.kill()
                _running_proc.wait(timeout=5)
            except Exception:
                pass
            killed = True
        _running_proc = None
    return killed


def _register_proc(proc: "subprocess.Popen") -> None:
    global _running_proc
    with _proc_lock:
        _running_proc = proc


@router.post("/kill")
def kill_engine():
    """Stop any currently running engine subprocess."""
    killed = _kill_running()
    return {"status": "killed" if killed else "nothing_running"}


@router.get("/running")
def get_running_status():
    """Returns whether an engine subprocess is currently active."""
    with _proc_lock:
        active = _running_proc is not None and _running_proc.poll() is None
    return {"running": active, "run_id": _current_run_id}

# ── Engine registry ───────────────────────────────────────────────────────────

ENGINES = {
    "bhavcopy_equity": {
        "label": "Bhavcopy Equity Downloader",
        "script": "engines/acquisition/nse_equity_acquisition_engine.py",
        "phase": "1",
    },
    "bhavcopy_fno": {
        "label": "Bhavcopy F&O Downloader",
        "script": "engines/acquisition/nse_fno_acquisition_engine.py",
        "phase": "1",
    },
    "corporate_actions": {
        "label": "Corporate Actions Downloader",
        "script": "engines/acquisition/nse_corporate_actions_acquisition_engine.py",
        "phase": "2",
    },
    "equity_master": {
        "label": "Equity Master Refresher",
        "script": "engines/equity_master_engine.py",
        "phase": "1",
    },
    "price_adjustment": {
        "label": "Price Adjustment (adjusted OHLCV)",
        "script": "engines/analytics/price_adjustment_engine.py",
        "phase": "1E",
    },
    "stock_history_build": {
        "label": "Stock History Cache Builder (incremental)",
        "script": "engines/acquisition/stock_history_builder.py",
        "phase": "Cache",
    },
    "stock_history_full": {
        "label": "Stock History Cache Builder (full rebuild)",
        "script": "engines/acquisition/stock_history_builder.py",
        "args": ["--full"],
        "phase": "Cache",
    },
    "participant_5a": {
        "label": "Participant Acquisition (5A)",
        "script": "engines/participant/participant_acquisition_engine.py",
        "phase": "5A",
    },
    "participant_5b": {
        "label": "Participant Flow Engine (5B)",
        "script": "engines/participant/participant_flow_engine.py",
        "phase": "5B",
    },
    "participant_5c": {
        "label": "Participant Intelligence (5C)",
        "script": "engines/participant/participant_intelligence_engine.py",
        "phase": "5C",
    },
    "sector_6a": {
        "label": "Sector Capital Flow (6A)",
        "script": "engines/participant/sector_capital_flow_engine.py",
        "phase": "6A",
    },
    "sector_6b": {
        "label": "Sector Flow Scores (6B)",
        "script": "engines/participant/sector_flow_score_engine.py",
        "phase": "6B",
    },
    "sector_6c": {
        "label": "Sector Rotation Intelligence (6C)",
        "script": "engines/participant/sector_rotation_intelligence_engine.py",
        "phase": "6C",
    },
    "deals_7a": {
        "label": "Block/Bulk Deal Engine (7A)",
        "script": "engines/corporate/block_bulk_deal_engine.py",
        "phase": "7A",
    },
    "events_7b": {
        "label": "Event Calendar Engine (7B)",
        "script": "engines/corporate/corporate_event_calendar_engine.py",
        "phase": "7B",
    },
    "corp_actions_7c": {
        "label": "Corporate Action Intelligence (7C)",
        "script": "engines/corporate/corporate_action_intelligence_engine.py",
        "phase": "7C",
    },
    "momentum_8a": {
        "label": "Price Momentum Engine (8A)",
        "script": "engines/intelligence/price_momentum_engine.py",
        "phase": "8A",
    },
    "bull_run_8b": {
        "label": "Bull Run Probability Engine (8B)",
        "script": "engines/intelligence/bull_run_probability_engine.py",
        "phase": "8B",
    },
    "results_acquisition": {
        "label": "Financial Results Acquisition — recent windows (15A)",
        "script": "engines/fundamentals/financial_results_engine.py",
        "args": ["--windows", "2"],
        "phase": "15A",
    },
    "results_acquisition_full": {
        "label": "Financial Results Acquisition — full backfill FY2018+ (15A)",
        "script": "engines/fundamentals/financial_results_engine.py",
        "args": ["--backfill"],
        "phase": "15A",
    },
    "valuation_15b": {
        "label": "Valuation Engine (P/E, ROE)",
        "script": "engines/fundamentals/valuation_engine.py",
        "phase": "15B",
    },
    "extended_financials_15b": {
        "label": "Extended Financials — OPM / ROCE / Book Value / Sales Growth (15B)",
        "script": "engines/fundamentals/extended_financials_engine.py",
        "phase": "15B",
    },
    "extended_financials_15b_backfill": {
        "label": "Extended Financials — backfill historical windows for 3Y growth (15B)",
        "script": "engines/fundamentals/extended_financials_engine.py",
        "args": ["--backfill"],
        "phase": "15B",
    },
    "shp_acquisition": {
        "label": "Shareholding Acquisition — latest quarter (15C)",
        "script": "engines/fundamentals/shareholding_engine.py",
        "args": ["--windows", "1"],
        "phase": "15C",
    },
    "shp_acquisition_full": {
        "label": "Shareholding Acquisition — full backfill FY2008+ (15C)",
        "script": "engines/fundamentals/shareholding_engine.py",
        "args": ["--backfill"],
        "phase": "15C",
    },
    "ml_12": {
        "label": "ML Intelligence (12)",
        "script": "engines/ml/feature_engineering.py",
        "phase": "12",
    },
    "alerts_9": {
        "label": "Alert Engine (9)",
        "script": "alerts/alert_engine.py",
        "phase": "9",
    },
    "backup_raw_data": {
        "label": "Raw Data Backup (external drive)",
        "script": "engines/ops/backup_runner.py",
        "phase": "Backup",
    },
}

ACQUISITION_PIPELINE = [
    "bhavcopy_equity", "bhavcopy_fno", "corporate_actions",
    "equity_master", "price_adjustment", "stock_history_build",
]
INTELLIGENCE_PIPELINE = [
    "participant_5a", "participant_5b", "participant_5c",
    "sector_6a", "sector_6b", "sector_6c",
    "deals_7a", "corp_actions_7c",
    "momentum_8a", "bull_run_8b", "ml_12",
]
BACKFILL_PIPELINE = [
    "results_acquisition", "results_acquisition_full",
    "valuation_15b", "extended_financials_15b", "extended_financials_15b_backfill",
    "shp_acquisition", "shp_acquisition_full",
    "stock_history_full",
]
BACKUP_PIPELINE = ["backup_raw_data"]
PIPELINE_SEQUENCE = ACQUISITION_PIPELINE + INTELLIGENCE_PIPELINE


# ── Status scan ───────────────────────────────────────────────────────────────

def _count_files(path: Path, pattern: str = "*.csv") -> int:
    if not path.exists():
        return 0
    return sum(1 for _ in path.rglob(pattern))


def _file_info(path: Path) -> dict:
    if not path.exists():
        return {"exists": False, "rows": 0, "last_modified": None, "as_of_date": None}
    try:
        df = pd.read_csv(path, low_memory=False)
        rows = len(df)
        mtime = pd.Timestamp(path.stat().st_mtime, unit="s").strftime("%Y-%m-%d %H:%M")
        # Try common date columns
        as_of = None
        for col in ["as_of_date", "date", "last_date", "ex_date", "event_date"]:
            if col in df.columns:
                val = df[col].dropna()
                if not val.empty:
                    as_of = str(val.max())[:10]
                    break
        return {"exists": True, "rows": rows, "last_modified": mtime, "as_of_date": as_of}
    except Exception:
        return {"exists": True, "rows": 0, "last_modified": None, "as_of_date": None}


@router.get("/status")
def get_data_status():
    status = {}

    # ── Bhavcopy equity (canonical NSE path) ─────────────────────────────────
    eq_files = sorted(
        list(cfg.NSE_EQUITY_BHAVCOPY_DIR.rglob("*.csv")) +
        list(cfg.NSE_EQUITY_BHAVCOPY_DIR.rglob("*.gz"))
    )
    status["bhavcopy_equity"] = {
        "label": "Bhavcopy Equity",
        "status": "OK" if eq_files else "EMPTY",
        "records": f"{len(eq_files)} files",
        "coverage": f"{eq_files[0].parent.name if eq_files else '-'} → {eq_files[-1].parent.name if eq_files else '-'}",
        "last_modified": (
            pd.Timestamp(max(eq_files, key=lambda f: f.stat().st_mtime).stat().st_mtime, unit="s").strftime("%Y-%m-%d %H:%M")
            if eq_files else None
        ),
    }

    # ── Bhavcopy F&O ─────────────────────────────────────────────────────────
    # Count only actual bhavcopy files (fo_YYYYMMDD.csv), not registry/coverage CSVs
    fno_files = sorted(cfg.NSE_FNO_BHAVCOPY_DIR.rglob("fo_*.csv"))
    fno_years = sorted({f.parent.name for f in fno_files if f.parent.name.isdigit()})
    fno_coverage = f"{fno_years[0]} - {fno_years[-1]}" if fno_years else "-"
    status["bhavcopy_fno"] = {
        "label": "Bhavcopy F&O",
        "status": "OK" if fno_files else "EMPTY",
        "records": f"{len(fno_files):,} files",
        "coverage": fno_coverage,
        "last_modified": (
            pd.Timestamp(max(fno_files, key=lambda f: f.stat().st_mtime).stat().st_mtime, unit="s").strftime("%Y-%m-%d %H:%M")
            if fno_files else None
        ),
    }

    # ── Corporate actions ─────────────────────────────────────────────────────
    ca_files = sorted(cfg.CORPORATE_ACTIONS_DIR.glob("*.csv"))
    ca_rows = 0
    for f in ca_files:
        try:
            ca_rows += len(pd.read_csv(f, usecols=[0]))
        except Exception:
            pass
    status["corporate_actions"] = {
        "label": "Corporate Actions",
        "status": "OK" if ca_files else "EMPTY",
        "records": f"{ca_rows:,} rows / {len(ca_files)} year files",
        "coverage": f"{ca_files[0].stem if ca_files else '-'} → {ca_files[-1].stem if ca_files else '-'}",
        "last_modified": (
            pd.Timestamp(max(ca_files, key=lambda f: f.stat().st_mtime).stat().st_mtime, unit="s").strftime("%Y-%m-%d %H:%M")
            if ca_files else None
        ),
    }

    # ── Equity master ─────────────────────────────────────────────────────────
    em_path = cfg.EQUITY_MASTER_DIR / "equity_master.csv"
    em = _file_info(em_path)
    eq_count_master = 0
    if em["exists"]:
        try:
            df = pd.read_csv(em_path, usecols=["series"])
            eq_count_master = len(df[df["series"] == "EQ"])
        except Exception:
            pass
    status["equity_master"] = {
        "label": "Equity Master",
        "status": "OK" if em["exists"] else "EMPTY",
        "records": f"{em['rows']:,} symbols ({eq_count_master} EQ)",
        "coverage": "-",
        "last_modified": em["last_modified"],
    }

    # ── Index constituents ────────────────────────────────────────────────────
    idx_path = cfg.INDICES_DIR / "index_membership.csv"
    idx = _file_info(idx_path)
    status["index_constituents"] = {
        "label": "Index Constituents",
        "status": "OK" if idx["exists"] else "EMPTY",
        "records": f"{idx['rows']:,} memberships",
        "coverage": "-",
        "last_modified": idx["last_modified"],
    }

    # ── Holidays ──────────────────────────────────────────────────────────────
    hol = _file_info(cfg.NSE_HOLIDAY_FILE)
    status["holidays"] = {
        "label": "NSE Holidays",
        "status": "OK" if hol["exists"] else "EMPTY",
        "records": f"{hol['rows']} entries",
        "coverage": "-",
        "last_modified": hol["last_modified"],
    }

    # ── Participant flows ─────────────────────────────────────────────────────
    hist_dir = cfg.DATA_DIR / "historical" / "institutional"
    fno_hist = _file_info(hist_dir / "institutional_positioning_history.csv")
    cash_hist = _file_info(hist_dir / "cash_market_flows_history.csv")
    status["participant_flows"] = {
        "label": "Participant Flows (Raw)",
        "status": "OK" if fno_hist["exists"] else "EMPTY",
        "records": f"F&O {fno_hist['rows']:,} rows | Cash {cash_hist['rows']:,} rows",
        "coverage": f"up to {fno_hist['as_of_date'] or '-'}",
        "last_modified": fno_hist["last_modified"],
    }

    # ── Quarterly results (Phase 15A — external NSE XBRL fetch) ─────────────
    results_path = cfg.NSE_DIR / "results" / "quarterly_results.csv"
    results_info = _file_info(results_path)
    results_windows = ""
    if results_info["exists"] and results_info["rows"] > 0:
        try:
            _rdf = pd.read_csv(results_path, usecols=["symbol", "window_label"])
            results_windows = ", ".join(sorted(_rdf["window_label"].dropna().unique()))
        except Exception:
            pass
    status["quarterly_results"] = {
        "label": "Quarterly Results (15A)",
        "status": "OK" if results_info["exists"] and results_info["rows"] > 0 else "EMPTY",
        "records": f"{results_info['rows']:,} rows" if results_info["exists"] else "0 rows",
        "coverage": results_windows or "-",
        "last_modified": results_info["last_modified"],
    }

    # ── Shareholding patterns (Phase 15C — external NSE XBRL fetch) ──────────
    shp_path = cfg.NSE_DIR / "shareholding" / "quarterly_shp.csv"
    shp_info = _file_info(shp_path)
    shp_windows = ""
    if shp_info["exists"] and shp_info["rows"] > 0:
        try:
            _sdf = pd.read_csv(shp_path, usecols=["symbol", "window_label"])
            shp_windows = ", ".join(sorted(_sdf["window_label"].dropna().unique()))
        except Exception:
            pass
    status["shareholding"] = {
        "label": "Shareholding Patterns (15C)",
        "status": "OK" if shp_info["exists"] and shp_info["rows"] > 0 else "EMPTY",
        "records": f"{shp_info['rows']:,} rows" if shp_info["exists"] else "0 rows",
        "coverage": shp_windows or "-",
        "last_modified": shp_info["last_modified"],
    }

    # ── Adjusted equity (price_adjustment_engine output) ─────────────────────
    adj_dir = cfg.NSE_DIR / "adjusted_equity"
    adj_files = sorted(adj_dir.rglob("*.csv")) if adj_dir.exists() else []
    adj_last_date = None
    if adj_files:
        try:
            # Date is encoded in filename: eq_YYYYMMDD.csv
            dates = [f.stem.replace("eq_", "") for f in adj_files if f.stem.startswith("eq_")]
            dates = sorted(d for d in dates if len(d) == 8 and d.isdigit())
            if dates:
                raw = dates[-1]
                adj_last_date = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
        except Exception:
            pass
    import datetime as _dt2
    adj_status = "EMPTY"
    if adj_files:
        if adj_last_date:
            days_behind2 = (_dt2.date.today() - _dt2.date.fromisoformat(adj_last_date)).days
            adj_status = "OK" if days_behind2 <= 5 else "PARTIAL"
        else:
            adj_status = "OK"
    status["adjusted_equity"] = {
        "label": "Adjusted Equity (OHLCV)",
        "status": adj_status,
        "records": f"{len(adj_files):,} files",
        "coverage": f"up to {adj_last_date or '-'}",
        "last_modified": (
            pd.Timestamp(max(adj_files, key=lambda f: f.stat().st_mtime).stat().st_mtime, unit="s").strftime("%Y-%m-%d %H:%M")
            if adj_files else None
        ),
    }

    # ── Stock history cache ────────────────────────────────────────────────────
    cache_files = list(cfg.STOCK_HISTORY_CACHE.glob("*.parquet"))
    manifest_path = cfg.STOCK_HISTORY_CACHE / "manifest.json"
    manifest_data = {}
    if manifest_path.exists():
        try:
            manifest_data = json.loads(manifest_path.read_text())
        except Exception:
            pass
    cache_last_date = manifest_data.get("last_processed_date")   # data date
    cache_mtime     = (
        pd.Timestamp(manifest_path.stat().st_mtime, unit="s").strftime("%Y-%m-%d %H:%M")
        if manifest_path.exists() else None
    )
    # PARTIAL if data date is more than 30 days behind today
    import datetime as _dt
    cache_status = "EMPTY"
    if cache_files:
        if cache_last_date:
            days_behind = (_dt.date.today() - _dt.date.fromisoformat(cache_last_date)).days
            cache_status = "OK" if days_behind <= 30 else "PARTIAL"
        else:
            cache_status = "OK"
    status["stock_history_cache"] = {
        "label": "Stock History Cache",
        "status": cache_status,
        "records": (
            f"{len(cache_files):,} symbols | data to {cache_last_date}"
            if cache_last_date else f"{len(cache_files):,} symbol files"
        ),
        "coverage": f"up to {cache_last_date or '-'}",
        "last_modified": cache_mtime,   # file system time, not data date
    }

    # RSI Cross derived DuckDB (native research module, gitignored)
    rsi_db = cfg.RSI_CROSS_DB
    if rsi_db.exists():
        try:
            from engines.rsi_cross.store import read_meta
            rc_meta = read_meta(rsi_db)
            status["rsi_cross"] = {
                "label": "RSI Cross DuckDB",
                "status": "OK" if rc_meta.get("source_fno_latest") else "PARTIAL",
                "records": (
                    f"{int(float(rc_meta.get('futures_symbols_active') or 0))} symbols | "
                    f"{int(float(rc_meta.get('futures_bar_rows') or 0)):,} bars"
                ),
                "coverage": f"{rc_meta.get('source_fno_first', '-')} .. {rc_meta.get('source_fno_latest', '-')}",
                "last_modified": pd.Timestamp(rsi_db.stat().st_mtime, unit="s").strftime("%Y-%m-%d %H:%M"),
            }
        except Exception:  # noqa: BLE001 - status must never break
            status["rsi_cross"] = {
                "label": "RSI Cross DuckDB",
                "status": "EMPTY",
                "records": "unreadable",
                "coverage": "-",
                "last_modified": None,
            }
    else:
        status["rsi_cross"] = {
            "label": "RSI Cross DuckDB",
            "status": "EMPTY",
            "records": "not built",
            "coverage": "-",
            "last_modified": None,
        }

    # ── Intelligence outputs ──────────────────────────────────────────────────
    intel_files = {
        "participant_intelligence":       "participant_intelligence.csv",
        "participant_flow_scores":        "participant_flow_scores.csv",
        "sector_rotation_intelligence":   "sector_rotation_intelligence.csv",
        "sector_flow_scores":             "sector_flow_scores.csv",
        "bull_run_probability":           "bull_run_probability.csv",
        "bull_run_watchlist":             "bull_run_watchlist.csv",
        "deal_signals":                   "institutional_deal_signals.csv",
        "block_bulk_deals":               "block_bulk_deals.csv",
        "deal_records":                   "deal_records.csv",
        "event_calendar":                 "event_calendar.csv",
        "upcoming_catalysts":             "upcoming_catalysts.csv",
        "corporate_confidence":           "corporate_confidence_scores.csv",
        "corporate_action_signals":       "corporate_action_signals.csv",
        "price_momentum":                 "price_momentum.csv",
        "ml_scores_combined":             "ml_scores_combined.csv",
        # Phase 15B — valuation is computed (not fetched) → belongs in intelligence
        "valuation_scores":               "valuation_scores.csv",
        # Phase A — technical + F&O signals
        "technical_indicators":           "technical_indicators.csv",
        "fno_intelligence":               "fno_intelligence.csv",
        # Phase C — trade conviction
        "trade_conviction_scores":        "trade_conviction_scores.csv",
    }
    intelligence = {}
    _intel_alt_paths = {
        "valuation_scores": cfg.NSE_DIR / "results" / "valuation_scores.csv",
    }
    _intel_labels = {
        "valuation_scores": "Valuation Scores (15B)",
    }
    for key, fname in intel_files.items():
        path  = _intel_alt_paths.get(key, cfg.INTELLIGENCE_DIR / fname)
        label = _intel_labels.get(key, fname.replace(".csv", "").replace("_", " ").title())
        info  = _file_info(path)
        intelligence[key] = {
            "label": label,
            "status": "OK" if info["exists"] and info["rows"] > 0 else "EMPTY",
            "records": f"{info['rows']:,} rows" if info["exists"] else "0 rows",
            "as_of_date": info["as_of_date"],
            "last_modified": info["last_modified"],
        }

    return {
        "acquisition": status,
        "intelligence": intelligence,
        "engines": list(ENGINES.keys()),
    }


@router.get("/engines")
def list_engines():
    return {k: {"label": v["label"], "phase": v["phase"]} for k, v in ENGINES.items()}


# ── Backup status (Phase R1-D1) ───────────────────────────────────────────────

BACKUP_TARGET = Path(r"F:\Projects\fii-dii-backup")


@router.get("/backup/status")
def backup_status():
    """Last backup result parsed from logs/backup.log + target drive presence."""
    log_file = ROOT / "logs" / "backup.log"
    result = {
        "target":          str(BACKUP_TARGET),
        "drive_available": BACKUP_TARGET.drive != "" and Path(BACKUP_TARGET.drive + "\\").exists(),
        "last_run":        None,
        "last_result":     "NEVER_RUN",
        "verified_dirs":   [],
        "schedule":        "Weekly, Sunday 08:00 (Task Scheduler)",
    }
    if not log_file.exists():
        return result

    try:
        lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return result

    # Walk backwards to the most recent run's END marker, collect its VERIFIED lines
    verified: list[str] = []
    for line in reversed(lines):
        if "=== BACKUP COMPLETE AND VERIFIED ===" in line:
            result["last_result"] = "VERIFIED"
            result["last_run"]    = line[:19]
        elif "=== BACKUP FINISHED WITH ERRORS ===" in line:
            result["last_result"] = "FAILED"
            result["last_run"]    = line[:19]
        elif result["last_result"] != "NEVER_RUN" and "VERIFIED  data\\" in line:
            verified.append(line.split("VERIFIED  ", 1)[1])
        elif result["last_result"] != "NEVER_RUN" and "=== BACKUP START" in line:
            break   # reached the start of the most recent run
        if result["last_result"] != "NEVER_RUN" and "MISMATCH" in line:
            verified.append(line.split("  ", 2)[-1])
    # Dedupe defensively (pre-guard logs may contain interleaved runs)
    seen: set = set()
    dirs = []
    for d in reversed(verified):
        if d not in seen:
            seen.add(d)
            dirs.append(d)
    result["verified_dirs"] = dirs
    return result


# ── Per-engine aggregate progress (phase markers + tqdm refinement) ──────────

def _fmt_clock(seconds: "int | float | None") -> str:
    """Format a duration as MM:SS (or H:MM:SS past one hour)."""
    if seconds is None:
        return "--:--"
    total = max(0, int(round(float(seconds))))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _parse_progress_marker(line: str) -> "dict | None":
    """Return the parsed marker payload for a structured progress line, else None."""
    if not line.startswith(PROGRESS_PREFIX):
        return None
    raw = line[len(PROGRESS_PREFIX):].strip()
    try:
        parsed = json.loads(raw)
    except Exception:
        return None
    return parsed if isinstance(parsed, dict) else None


class EngineProgressTracker:
    """Aggregate one engine's overall progress/ETA from phase markers + tqdm bars.

    Engines emit markers for a phase and work unit (e.g. 12 of 22 filing
    windows). tqdm bars report progress inside the current unit; they refine
    the current phase fraction without moving the overall percentage backwards.
    """

    def __init__(self, engine: str, clock=time.monotonic):
        self.engine = engine
        self._clock = clock
        self.started = clock()
        self.state = "running"
        self.pct = 0.0
        self.phase: "str | None" = "Starting"
        self.phase_index: "int | None" = None
        self.phases_total: "int | None" = None
        self.done: "int | None" = None
        self.total: "int | None" = None
        self.label: "str | None" = None
        self.unit: "str | None" = None
        self.detail: "str | None" = None
        self._sub_pct = 0.0
        self._phase_seen = False
        self._explicit_pct: "float | None" = None
        self._final_elapsed: "float | None" = None

    def apply_marker(self, marker: dict) -> None:
        if marker.get("state") in ("done", "failed", "stopped"):
            self.state = str(marker["state"])
        new_phase = marker.get("phase")
        new_index = marker.get("phase_index")
        new_total = marker.get("phases_total")
        new_done = marker.get("done")
        new_label = marker.get("label")
        unit_changed = (
            new_phase != self.phase
            or (new_index is not None and int(new_index) != self.phase_index)
            or (new_total is not None and int(new_total) != self.phases_total)
            or ("done" in marker and new_done != self.done)
            or ("label" in marker and new_label != self.label)
        )
        if new_phase is not None:
            self.phase = str(new_phase)
        if new_index is not None:
            self.phase_index = int(new_index)
        if new_total is not None:
            self.phases_total = int(new_total)
        if "done" in marker:
            self.done = None if marker["done"] is None else int(marker["done"])
        if "total" in marker:
            self.total = None if marker["total"] is None else int(marker["total"])
        if "label" in marker:
            self.label = None if marker["label"] is None else str(marker["label"])
        if "unit" in marker:
            self.unit = None if marker["unit"] is None else str(marker["unit"])
        if "detail" in marker:
            self.detail = None if marker["detail"] is None else str(marker["detail"])
        self._phase_seen = True
        if unit_changed:
            self._sub_pct = 0.0
        self._explicit_pct = (
            max(0.0, min(100.0, float(marker["pct"])))
            if marker.get("pct") is not None else None
        )
        self._recompute()

    def apply_tqdm(self, pct: "int | float | None") -> None:
        if pct is None:
            return
        self._sub_pct = max(0.0, min(1.0, float(pct) / 100.0))
        if not self._phase_seen:
            self.pct = max(self.pct, self._sub_pct * 100.0)
            return
        self._recompute()

    def _recompute(self) -> None:
        if self.state == "done":
            self.pct = 100.0
            return
        if self._explicit_pct is not None:
            self.pct = max(self.pct, self._explicit_pct)
            return
        if self.phases_total and self.phase_index and self.phases_total > 0:
            base = max(0, self.phase_index - 1)
            if self.total and self.total > 0:
                done = max(0, min(self.total, self.done or 0))
                partial = self._sub_pct if done < self.total else 0.0
                frac = min(1.0, (done + partial) / self.total)
            else:
                frac = self._sub_pct
            overall = ((base + frac) / self.phases_total) * 100.0
            self.pct = max(self.pct, min(100.0, overall))
        elif self._phase_seen:
            self.pct = max(self.pct, min(100.0, self._sub_pct * 100.0))

    def finish(self, state: str = "done") -> None:
        self.state = state
        self._final_elapsed = max(0.0, self._clock() - self.started)
        if state == "done":
            self.pct = 100.0
        else:
            self._recompute()

    def snapshot(self) -> dict:
        now = self._clock()
        elapsed = self._final_elapsed if self._final_elapsed is not None else max(0.0, now - self.started)
        eta_s: "int | None" = None
        eta: "str | None" = None
        eta_clock: "str | None" = None
        if self.state == "done":
            eta_s = 0
        elif self.state == "running":
            if self.pct >= 100.0:
                eta_s = 0
            elif self.pct > 0 and elapsed >= 1.0:
                eta_s = int(round(min(24 * 3600.0, elapsed * (100.0 - self.pct) / self.pct)))
        if eta_s is not None:
            eta = _fmt_clock(eta_s)
            if self.state == "running" and eta_s > 0:
                eta_clock = (datetime.now(_IST) + timedelta(seconds=eta_s)).strftime("%H:%M IST")
        return {
            "type": "overall_progress",
            "engine": self.engine,
            "state": self.state,
            "pct": round(self.pct, 1),
            "phase": self.phase,
            "phase_index": self.phase_index,
            "phases_total": self.phases_total,
            "done": self.done,
            "total": self.total,
            "label": self.label,
            "unit": self.unit,
            "detail": self.detail,
            "elapsed_s": int(round(elapsed)),
            "elapsed": _fmt_clock(elapsed),
            "eta_s": eta_s,
            "eta": eta,
            "eta_clock": eta_clock,
            "duration": _fmt_clock(elapsed) if self.state == "done" else None,
        }


# ── SSE engine runner ─────────────────────────────────────────────────────────

def _run_engine_sse(engine_name: str) -> Generator[str, None, None]:
    """Spawn engine subprocess and yield SSE lines from its stdout/stderr.

    Calls _kill_running() first so any stale subprocess is terminated before
    the new one starts.  Each generator captures its run_id at creation time
    and exits immediately if _current_run_id advances (i.e. a newer run or a
    manual kill arrived while this generator was mid-stream).
    """
    # Kill any stale process and capture our run-slot id
    _kill_running()
    my_run_id = _current_run_id

    if engine_name == "pipeline_all":
        engines_to_run = PIPELINE_SEQUENCE
    elif engine_name == "pipeline_acquisition":
        engines_to_run = ACQUISITION_PIPELINE
    elif engine_name == "pipeline_intelligence":
        engines_to_run = INTELLIGENCE_PIPELINE
    elif engine_name == "pipeline_backfill":
        engines_to_run = BACKFILL_PIPELINE
    elif engine_name == "pipeline_backup":
        engines_to_run = BACKUP_PIPELINE
    else:
        engines_to_run = [engine_name]

    for eng in engines_to_run:
        # Bail out if a newer run or kill arrived
        if _current_run_id != my_run_id:
            yield f"data: {json.dumps({'line': 'Stopped.', 'all_done': True})}\n\n"
            return

        if eng not in ENGINES:
            yield f"data: {json.dumps({'line': f'ERROR: Unknown engine {eng}'})}\n\n"
            continue

        cfg_eng = ENGINES[eng]
        script_path = ROOT / cfg_eng["script"]
        extra_args = cfg_eng.get("args", [])

        if not script_path.exists():
            msg = f"ERROR: Script not found: {cfg_eng['script']}"
            yield f"data: {json.dumps({'line': msg})}\n\n"
            continue

        cmd = [sys.executable, str(script_path)] + extra_args

        start_msg = f"--- Starting {cfg_eng['label']} ---"
        yield f"data: {json.dumps({'line': start_msg, 'engine': eng})}\n\n"

        tracker = EngineProgressTracker(eng)
        yield f"data: {json.dumps(tracker.snapshot())}\n\n"

        q: queue.Queue = queue.Queue()

        def _reader(proc, q=q):
            try:
                buf = ""
                while True:
                    chunk = proc.stdout.read(256)
                    if not chunk:
                        break
                    buf += chunk
                    # Split on both \n and \r (tqdm uses \r over pipes on Windows)
                    while True:
                        nl = buf.find("\n")
                        cr = buf.find("\r")
                        if nl == -1 and cr == -1:
                            break
                        if nl == -1:
                            sep = cr
                        elif cr == -1:
                            sep = nl
                        else:
                            sep = min(nl, cr)
                        raw  = buf[:sep]
                        buf  = buf[sep + 1:]
                        # Skip empty segments (e.g. \r\n emits two splits)
                        stripped = raw.rstrip()
                        if not stripped:
                            continue
                        if stripped.startswith(PROGRESS_PREFIX):
                            marker = _parse_progress_marker(stripped)
                            if marker is not None:
                                q.put({"type": "_engine_marker", "marker": marker})
                                continue
                        if _TQDM_RE.match(stripped):
                            item: dict = {"line": stripped, "type": "progress"}
                            m_pct = re.search(r'(\d+)%\|', stripped)
                            if m_pct:
                                item["pct"] = int(m_pct.group(1))
                            m_nd = re.search(r'\|\s*(\d+)/(\d+)\s*\[', stripped)
                            if m_nd:
                                item["n"] = int(m_nd.group(1))
                                item["total"] = int(m_nd.group(2))
                            m_time = re.search(r'\[(\d+:\d+)<(\d+:\d+)', stripped)
                            if m_time:
                                item["elapsed"] = m_time.group(1)
                                item["eta"] = m_time.group(2)
                            q.put(item)
                        else:
                            q.put({"line": stripped})
                # flush any remaining buffer
                if buf.strip():
                    tail = buf.strip()
                    marker = _parse_progress_marker(tail)
                    if marker is not None:
                        q.put({"type": "_engine_marker", "marker": marker})
                    else:
                        q.put({"line": tail})
            finally:
                proc.wait()
                q.put({"_done": True, "exit_code": proc.returncode})

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(ROOT),
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
                bufsize=1,
            )
            _register_proc(proc)
            t = threading.Thread(target=_reader, args=(proc,), daemon=True)
            t.start()

            while True:
                # Check for external kill / newer run before blocking
                if _current_run_id != my_run_id:
                    tracker.finish("stopped")
                    yield f"data: {json.dumps(tracker.snapshot())}\n\n"
                    yield f"data: {json.dumps({'line': 'Stopped by user.', 'all_done': True})}\n\n"
                    return
                try:
                    item = q.get(timeout=2)
                    if item.get("_done"):
                        exit_code = item.get("exit_code")
                        tracker.finish("done" if exit_code == 0 else "failed")
                        yield f"data: {json.dumps(tracker.snapshot())}\n\n"
                        break          # internal sentinel — do not forward to client
                    if item.get("type") == "_engine_marker":
                        tracker.apply_marker(item.get("marker") or {})
                        yield f"data: {json.dumps(tracker.snapshot())}\n\n"
                        continue
                    if item.get("type") == "progress":
                        tracker.apply_tqdm(item.get("pct"))
                        yield f"data: {json.dumps(item)}\n\n"
                        yield f"data: {json.dumps(tracker.snapshot())}\n\n"
                        continue
                    yield f"data: {json.dumps(item)}\n\n"
                except queue.Empty:
                    yield f"data: {json.dumps({'ping': True})}\n\n"
        except Exception as exc:
            tracker.finish("failed")
            yield f"data: {json.dumps(tracker.snapshot())}\n\n"
            yield f"data: {json.dumps({'line': f'ERROR launching process: {exc}', 'all_done': True, 'exit_code': -1})}\n\n"

    yield f"data: {json.dumps({'all_done': True})}\n\n"


@router.get("/run/{engine_name}")
def run_engine(engine_name: str):
    """SSE endpoint — stream live output from an engine subprocess."""
    valid = list(ENGINES.keys()) + [
        "pipeline_all", "pipeline_acquisition", "pipeline_intelligence",
        "pipeline_backfill", "pipeline_backup",
    ]
    if engine_name not in valid:
        return {"error": f"Unknown engine '{engine_name}'. Valid: {valid}"}

    return StreamingResponse(
        _run_engine_sse(engine_name),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
