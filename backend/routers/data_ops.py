"""
Data Operations Router — Phase 11 (GUI v2)
GET  /api/data/status          -- integrity report for all data modules
GET  /api/data/run/{engine}    -- SSE stream: spawn engine subprocess, stream output live
GET  /api/data/engines         -- list available engines + descriptions
"""

import csv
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
# One engine pipeline runs at a time. The run lives in a background worker so a
# browser refresh (SSE disconnect) does not stop or restart the engine; a later
# GET /api/data/run/{engine} attaches to the same active run and replays history.

_running_proc: "subprocess.Popen | None" = None
_proc_lock    = threading.Lock()
_current_run_id: int = 0
_run_control_lock = threading.RLock()
_active_run: "dict | None" = None


def _sse_payload(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def _publish(run: dict, payload: dict, store: bool = True) -> None:
    """Broadcast one event to all attached SSE streams (and keep replay history)."""
    if payload.get("ping"):
        with run["lock"]:
            subscribers = list(run["subscribers"])
    else:
        with run["lock"]:
            if store:
                run["history"].append(payload)
            subscribers = list(run["subscribers"])
    for q in subscribers:
        try:
            q.put(payload)
        except Exception:
            pass


def _emit_terminal(run: dict, status: str, line: "str | None" = None) -> None:
    """Finish a run exactly once and notify every subscriber."""
    with run["lock"]:
        if run.get("terminal_sent"):
            return
        run["terminal_sent"] = True
        run["status"] = status
        run["done_event"].set()
        tracker = run.get("tracker")
    if tracker is not None:
        if tracker.state not in ("done", "failed", "stopped"):
            tracker.finish("done" if status == "done" else "failed" if status == "failed" else "stopped")
        _publish(run, tracker.snapshot())
    if line:
        _publish(run, {"line": line})
    _publish(run, {"all_done": True})


def _kill_running() -> bool:
    """Terminate the current subprocess (if any). Returns True if something was killed."""
    global _running_proc, _current_run_id, _active_run
    _current_run_id += 1          # invalidates old run ids for status consumers
    with _run_control_lock:
        run = _active_run
        _active_run = None
    if run is None:
        return False
    run["stop_event"].set()
    with run["lock"]:
        proc = run.get("proc")
    killed = False
    if proc is not None and proc.poll() is None:
        try:
            proc.kill()
            proc.wait(timeout=5)
        except Exception:
            pass
        killed = True
    with _proc_lock:
        if _running_proc is proc:
            _running_proc = None
    _emit_terminal(run, "stopped", "Stopped by user.")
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
    """Returns the active engine run (if any) so the UI can reattach after refresh."""
    run = _active_run
    if run is not None and run.get("status") == "running":
        tracker = run.get("tracker")
        return {
            "running": True,
            "run_id": run.get("run_id", _current_run_id),
            "engine": run.get("engine"),
            "progress": tracker.snapshot() if tracker is not None else None,
        }
    return {"running": False, "run_id": _current_run_id}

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
    "announcements_18a": {
        "label": "Corporate Announcements (incremental, 18A)",
        "script": "engines/corporate/announcement_intelligence_engine.py",
        "phase": "18A",
    },
    "technical_a1": {
        "label": "Technical Indicators (A1)",
        "script": "engines/intelligence/technical_engine.py",
        "phase": "A1",
    },
    "fno_a2": {
        "label": "F&O Intelligence (A2)",
        "script": "engines/intelligence/fno_engine.py",
        "phase": "A2",
    },
    "watchlist_metrics": {
        "label": "Watchlist Metrics (WL1)",
        "script": "engines/intelligence/watchlist_metrics_engine.py",
        "phase": "WL1",
    },
    "key_levels": {
        "label": "Key Levels — S/R confluence (KL)",
        "script": "engines/intelligence/key_levels_engine.py",
        "phase": "KL",
    },
    "management_sentiment": {
        "label": "Management Sentiment (16A)",
        "script": "engines/management/management_sentiment_engine.py",
        "phase": "16A",
    },
    "news_sentiment": {
        "label": "News Sentiment — RSS + LLM (F1)",
        "script": "engines/intelligence/news_sentiment_engine.py",
        "phase": "F1",
    },
    "concall_signals": {
        "label": "Concall Signals — LLM (F2)",
        "script": "engines/intelligence/concall_signal_engine.py",
        "phase": "F2",
    },
    "insider_trades": {
        "label": "Insider Trades — NSE PIT (F3)",
        "script": "engines/intelligence/insider_trade_engine.py",
        "phase": "F3",
    },
    "agm_intelligence": {
        "label": "AGM/EGM Intelligence (H1)",
        "script": "engines/intelligence/agm_intelligence_engine.py",
        "phase": "H1",
    },
    "consensus": {
        "label": "Multi-Signal Consensus (G1)",
        "script": "engines/intelligence/consensus_engine.py",
        "phase": "G1",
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
        "label": "Financial Results Acquisition — recent 7 integrated quarters (15A)",
        "script": "engines/fundamentals/financial_results_engine.py",
        "args": ["--windows", "7"],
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
        "label": "Shareholding Acquisition — recent 8 quarters (15C)",
        "script": "engines/fundamentals/shareholding_engine.py",
        "args": ["--windows", "8"],
        "phase": "15C",
    },
    "shp_acquisition_full": {
        "label": "Shareholding Acquisition — full backfill FY2008+ (15C)",
        "script": "engines/fundamentals/shareholding_engine.py",
        "args": ["--backfill"],
        "phase": "15C",
    },
    "holding_trends": {
        "label": "Holding Trends — QoQ deltas (15D)",
        "script": "engines/management/holding_trend_engine.py",
        "phase": "15D",
    },
    "ml_12": {
        "label": "ML Feature Engineering (12)",
        "script": "engines/ml/feature_engineering.py",
        "phase": "12",
    },
    "ml_scorer": {
        "label": "ML Scorer — inference (12B)",
        "script": "engines/ml/ml_scorer.py",
        "phase": "12B",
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
FUNDAMENTALS_PIPELINE = [
    "results_acquisition", "extended_financials_15b", "valuation_15b",
    "shp_acquisition", "holding_trends",
]
INTELLIGENCE_PIPELINE = [
    "participant_5a", "participant_5b", "participant_5c",
    "sector_6a", "sector_6b", "sector_6c",
    "deals_7a", "events_7b", "corp_actions_7c", "announcements_18a",
    "technical_a1", "fno_a2", "watchlist_metrics", "key_levels",
    "momentum_8a", "bull_run_8b",
    "management_sentiment", "agm_intelligence", "news_sentiment",
    "concall_signals", "insider_trades", "consensus",
    "ml_12", "ml_scorer",
]
# Dependency order matters: financials → extended → valuation; SHP → holding trends.
BACKFILL_PIPELINE = [
    "results_acquisition", "results_acquisition_full",
    "extended_financials_15b", "extended_financials_15b_backfill", "valuation_15b",
    "shp_acquisition", "shp_acquisition_full", "holding_trends",
    "stock_history_full",
]
BACKUP_PIPELINE = ["backup_raw_data"]
PIPELINE_SEQUENCE = ACQUISITION_PIPELINE + FUNDAMENTALS_PIPELINE + INTELLIGENCE_PIPELINE


# ── Persistent per-engine run history ─────────────────────────────────────────
# Survives backend restarts and browser refreshes so the Data Control page can
# show when an engine last ran successfully even when no run is active in the
# current session.  Artifact mtimes provide an honest fallback for engines that
# ran before this history file existed.

RUN_HISTORY_PATH = ROOT / "data" / "cache" / "data_ops_run_history.json"
RUN_HISTORY_MAX = 10
_RUN_HISTORY_LOCK = threading.RLock()
_ENGINE_ARTIFACTS: dict[str, Path] = {
    "results_acquisition": cfg.NSE_DIR / "results" / "quarterly_results.csv",
    "results_acquisition_full": cfg.NSE_DIR / "results" / "quarterly_results.csv",
    "valuation_15b": cfg.NSE_DIR / "results" / "valuation_scores.csv",
    "extended_financials_15b": cfg.NSE_DIR / "results" / "extended_financials.csv",
    "extended_financials_15b_backfill": cfg.NSE_DIR / "results" / "extended_financials.csv",
    "shp_acquisition": cfg.NSE_DIR / "shareholding" / "quarterly_shp.csv",
    "shp_acquisition_full": cfg.NSE_DIR / "shareholding" / "quarterly_shp.csv",
    "stock_history_full": cfg.STOCK_HISTORY_CACHE / "manifest.json",
}


def _fmt_run_dt(dt: datetime) -> str:
    return dt.astimezone(_IST).strftime("%d %b %Y, %H:%M IST")


def _iso_run_dt(dt: datetime) -> str:
    return dt.astimezone(_IST).isoformat(timespec="seconds")


def _empty_run_history() -> dict:
    return {"version": 1, "engines": {}}


def _load_run_history_unlocked() -> dict:
    path = Path(RUN_HISTORY_PATH)
    if not path.exists():
        return _empty_run_history()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Invalid backfill run history %s: %s", path, exc)
        return _empty_run_history()
    if not isinstance(raw, dict) or not isinstance(raw.get("engines"), dict):
        return _empty_run_history()
    return raw


def _save_run_history_unlocked(data: dict) -> None:
    path = Path(RUN_HISTORY_PATH)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception as exc:
        logger.warning("Could not persist backfill run history %s: %s", path, exc)


def _record_engine_run(
    engine: str,
    status: str,
    snapshot: dict,
    started_dt: datetime,
    finished_dt: datetime | None = None,
    run_id: int | None = None,
) -> dict:
    """Persist one completed/failed/stopped engine run (most recent first)."""
    finished = finished_dt or datetime.now(_IST)
    snapshot_copy = {
        k: v for k, v in (snapshot or {}).items()
        if isinstance(v, (str, int, float, bool, type(None)))
    }
    duration = snapshot_copy.get("duration") or snapshot_copy.get("elapsed")
    summary = {
        "engine": engine,
        "run_id": run_id,
        "status": status,
        "started_at": _fmt_run_dt(started_dt),
        "finished_at": _fmt_run_dt(finished),
        "started_at_iso": _iso_run_dt(started_dt),
        "finished_at_iso": _iso_run_dt(finished),
        "duration_s": snapshot_copy.get("elapsed_s"),
        "duration": duration,
        "pct": snapshot_copy.get("pct", 100.0 if status == "done" else None),
        "phase": snapshot_copy.get("phase"),
        "detail": snapshot_copy.get("detail"),
        "done": snapshot_copy.get("done"),
        "total": snapshot_copy.get("total"),
        "unit": snapshot_copy.get("unit"),
        "progress": snapshot_copy,
        "source": "run",
    }
    with _RUN_HISTORY_LOCK:
        data = _load_run_history_unlocked()
        engines = data.setdefault("engines", {})
        entry = engines.setdefault(engine, {})
        runs = [r for r in (entry.get("runs") or []) if isinstance(r, dict)]
        runs.insert(0, summary)
        entry["runs"] = runs[:RUN_HISTORY_MAX]
        entry["last_run"] = summary
        if status == "done":
            entry["last_success"] = summary
        engines[engine] = entry
        data["updated_at"] = _iso_run_dt(finished)
        _save_run_history_unlocked(data)
    return summary


def _artifact_last_success(engine: str) -> dict | None:
    path = _ENGINE_ARTIFACTS.get(engine)
    if path is None:
        return None
    try:
        if not path.exists():
            return None
        updated = datetime.fromtimestamp(path.stat().st_mtime, _IST)
    except OSError:
        return None
    progress = {
        "type": "overall_progress",
        "engine": engine,
        "state": "done",
        "pct": 100.0,
        "phase": "Data artifact updated",
        "detail": path.name,
    }
    return {
        "engine": engine,
        "run_id": None,
        "status": "done",
        "started_at": None,
        "finished_at": _fmt_run_dt(updated),
        "started_at_iso": None,
        "finished_at_iso": _iso_run_dt(updated),
        "duration_s": None,
        "duration": None,
        "pct": 100.0,
        "phase": "Data artifact updated",
        "detail": path.name,
        "done": None,
        "total": None,
        "unit": None,
        "progress": progress,
        "source": "artifact",
        "artifact": path.name,
    }


def _run_history_response() -> dict:
    with _RUN_HISTORY_LOCK:
        data = _load_run_history_unlocked()
    engine_entries = data.get("engines") if isinstance(data.get("engines"), dict) else {}
    names = list(BACKFILL_PIPELINE)
    for name in engine_entries:
        if name not in names:
            names.append(name)
    runs: dict[str, dict] = {}
    for engine in names:
        raw_entry = engine_entries.get(engine)
        entry = raw_entry if isinstance(raw_entry, dict) else {}
        last_run = entry.get("last_run") if isinstance(entry.get("last_run"), dict) else None
        last_success = entry.get("last_success") if isinstance(entry.get("last_success"), dict) else None
        if last_success is None:
            last_success = _artifact_last_success(engine)
        history = entry.get("runs") if isinstance(entry.get("runs"), list) else []
        if last_run or last_success or history:
            runs[engine] = {
                "last_run": last_run,
                "last_success": last_success,
                "history": history[:RUN_HISTORY_MAX],
            }
    return {"runs": runs, "generated_at": _fmt_run_dt(datetime.now(_IST))}


@router.get("/runs")
def get_backfill_runs():
    """Persisted last/last-successful run per backfill engine."""
    return _run_history_response()


# ── Status scan ───────────────────────────────────────────────────────────────

def _count_files(path: Path, pattern: str = "*.csv") -> int:
    if not path.exists():
        return 0
    return sum(1 for _ in path.rglob(pattern))


def _fast_csv_row_count(path: Path) -> int:
    """Count data rows quickly without CSV parsing (header excluded)."""
    try:
        with path.open("rb") as fh:
            newlines = 0
            last_byte = b""
            while True:
                chunk = fh.read(1024 * 1024)
                if not chunk:
                    break
                newlines += chunk.count(b"\n")
                last_byte = chunk[-1:]
            if last_byte and last_byte != b"\n":
                newlines += 1
            return max(0, newlines - 1)
    except OSError:
        return 0


def _read_local_csv(path: Path, **kwargs):
    """Read the local CSV with pandas' original reader (bypass PostgreSQL bridge).

    Status metadata must describe the of-disk file/mtime, not a PG round-trip;
    the global pandas bridge otherwise turns these probes into slow DB reads.
    """
    from engines.common import pg_datasets

    return pg_datasets._ORIG_READ_CSV(path, **kwargs)


_FILE_INFO_CACHE: dict = {}
_FILE_INFO_LOCK = threading.Lock()
_STATUS_CACHE: dict = {"at": 0.0, "payload": None}
_STATUS_BUILD_LOCK = threading.Lock()


def _file_info(path: Path) -> dict:
    """Fast CSV metadata (row count + max date) with mtime/size cache.

    Large files (e.g. 110 MB company_announcements.csv) are counted with a raw
    newline scan and only the date column is parsed with pandas' C engine; this
    keeps the first /api/data/status build inside the browser timeout.
    """
    if not path.exists():
        return {"exists": False, "rows": 0, "last_modified": None, "as_of_date": None}
    try:
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size)
        with _FILE_INFO_LOCK:
            cached = _FILE_INFO_CACHE.get(key)
        if cached is not None:
            return cached
        mtime = datetime.fromtimestamp(st.st_mtime, _IST).strftime("%Y-%m-%d %H:%M")
        with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            header = next(csv.reader(fh), [])
        date_col = next(
            (col for col in ["as_of_date", "date", "last_date", "ex_date", "event_date"] if col in header),
            None,
        )
        date_idx = header.index(date_col) if date_col is not None else None
        rows = 0
        as_of = None
        if date_col is None:
            rows = _fast_csv_row_count(path)
        elif st.st_size <= 2 * 1024 * 1024:
            with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                reader = csv.reader(fh)
                next(reader, [])
                for row in reader:
                    rows += 1
                    if date_idx is not None and date_idx < len(row):
                        val = row[date_idx].strip()
                        if val and (as_of is None or val[:10] > as_of[:10]):
                            as_of = val[:10]
        else:
            rows = _fast_csv_row_count(path)
            try:
                series = _read_local_csv(
                    path, usecols=[date_col], dtype=str, engine="c", on_bad_lines="skip"
                )[date_col].dropna().astype(str).str.strip()
                values = series[series.str.len() >= 4].str.slice(0, 10)
                if len(values):
                    candidate = str(values.max())
                    if candidate and candidate.lower() != "nan":
                        as_of = candidate
            except Exception:
                with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                    reader = csv.reader(fh)
                    next(reader, [])
                    for row in reader:
                        if date_idx is not None and date_idx < len(row):
                            val = row[date_idx].strip()
                            if val and (as_of is None or val[:10] > as_of[:10]):
                                as_of = val[:10]
        result = {"exists": True, "rows": rows, "last_modified": mtime, "as_of_date": as_of}
        with _FILE_INFO_LOCK:
            if len(_FILE_INFO_CACHE) > 2000:
                _FILE_INFO_CACHE.clear()
            _FILE_INFO_CACHE[key] = result
        return result
    except Exception:
        return {"exists": True, "rows": 0, "last_modified": None, "as_of_date": None}


@router.get("/status")
def get_data_status():
    now = time.time()
    with _STATUS_BUILD_LOCK:
        cached = _STATUS_CACHE.get("payload")
        if cached is not None and now - float(_STATUS_CACHE.get("at") or 0) < 5.0:
            return cached
        payload = _build_data_status()
        _STATUS_CACHE["at"] = time.time()
        _STATUS_CACHE["payload"] = payload
        return payload


def _build_data_status():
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
            ca_rows += int(_file_info(f).get("rows") or 0)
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
            df = _read_local_csv(em_path, usecols=["series"])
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
            _rdf = _read_local_csv(results_path, usecols=["symbol", "window_label"])
            results_windows = ", ".join(sorted(_rdf["window_label"].dropna().astype(str).unique()))
        except Exception:
            pass
    status["quarterly_results"] = {
        "label": "Quarterly Results (15A)",
        "status": "OK" if results_info["exists"] and results_info["rows"] > 0 else "EMPTY",
        "records": f"{results_info['rows']:,} rows" if results_info["exists"] else "0 rows",
        "coverage": results_windows or "-",
        "last_modified": results_info["last_modified"],
    }

    # ── Extended financials (Phase 15B — OPM / ROCE / Book Value / CAGR) ────
    ext_path = cfg.NSE_DIR / "results" / "extended_financials.csv"
    ext_info = _file_info(ext_path)
    ext_windows = ""
    if ext_info["exists"] and ext_info["rows"] > 0:
        try:
            _edf = _read_local_csv(ext_path, usecols=["window_label"])
            ext_windows = ", ".join(sorted(_edf["window_label"].dropna().astype(str).unique()))
        except Exception:
            pass
    status["extended_financials"] = {
        "label": "Extended Financials (15B)",
        "status": "OK" if ext_info["exists"] and ext_info["rows"] > 0 else "EMPTY",
        "records": f"{ext_info['rows']:,} rows" if ext_info["exists"] else "0 rows",
        "coverage": ext_windows or "-",
        "last_modified": ext_info["last_modified"],
    }

    # ── Shareholding patterns (Phase 15C — external NSE XBRL fetch) ──────────
    shp_path = cfg.NSE_DIR / "shareholding" / "quarterly_shp.csv"
    shp_info = _file_info(shp_path)
    shp_windows = ""
    if shp_info["exists"] and shp_info["rows"] > 0:
        try:
            _sdf = _read_local_csv(shp_path, usecols=["symbol", "window_label"])
            shp_windows = ", ".join(sorted(_sdf["window_label"].dropna().astype(str).unique()))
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

    # RSI Cross derived store (PostgreSQL by default, DuckDB for explicit overrides)
    rsi_db = cfg.RSI_CROSS_DB
    try:
        from engines.rsi_cross.store import is_postgres_store
        rsi_is_pg = is_postgres_store(rsi_db)
    except Exception:  # noqa: BLE001
        rsi_is_pg = False
    rsi_label = "RSI Cross PostgreSQL" if rsi_is_pg else "RSI Cross DuckDB"
    if rsi_is_pg or rsi_db.exists():
        try:
            from engines.rsi_cross.store import read_meta
            rc_meta = read_meta(rsi_db)
            status["rsi_cross"] = {
                "label": rsi_label,
                "status": "OK" if rc_meta.get("source_fno_latest") else "PARTIAL",
                "records": (
                    f"{int(float(rc_meta.get('futures_symbols_active') or 0))} symbols | "
                    f"{int(float(rc_meta.get('futures_bar_rows') or 0)):,} bars"
                ),
                "coverage": f"{rc_meta.get('source_fno_first', '-')} .. {rc_meta.get('source_fno_latest', '-')}",
                "last_modified": (
                    rc_meta.get("built_at")
                    if rsi_is_pg
                    else pd.Timestamp(rsi_db.stat().st_mtime, unit="s").strftime("%Y-%m-%d %H:%M")
                ),
            }
        except Exception:  # noqa: BLE001 - status must never break
            status["rsi_cross"] = {
                "label": rsi_label,
                "status": "EMPTY",
                "records": "unreadable",
                "coverage": "-",
                "last_modified": None,
            }
    else:
        status["rsi_cross"] = {
            "label": rsi_label,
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
        self._sub_seen = False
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
        keep_sub = bool(marker.get("keep_sub"))
        phase_changed = (
            ("phase" in marker and new_phase != self.phase)
            or (new_index is not None and int(new_index) != self.phase_index)
            or (new_total is not None and int(new_total) != self.phases_total)
        )
        unit_changed = phase_changed or (not keep_sub and (
            ("done" in marker and new_done != self.done)
            or ("label" in marker and new_label != self.label)
        ))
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
            self._sub_seen = False
        self._explicit_pct = (
            max(0.0, min(100.0, float(marker["pct"])))
            if marker.get("pct") is not None else None
        )
        self._recompute()

    def apply_tqdm(self, pct: "int | float | None") -> None:
        if pct is None:
            return
        self._sub_pct = max(0.0, min(1.0, float(pct) / 100.0))
        self._sub_seen = True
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
            "sub_pct": round(self._sub_pct * 100.0, 1) if self._sub_seen else None,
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

def _resolve_engines_to_run(engine_name: str) -> list[str]:
    if engine_name == "pipeline_all":
        return list(PIPELINE_SEQUENCE)
    if engine_name == "pipeline_acquisition":
        return list(ACQUISITION_PIPELINE)
    if engine_name == "pipeline_intelligence":
        return list(INTELLIGENCE_PIPELINE)
    if engine_name == "pipeline_fundamentals":
        return list(FUNDAMENTALS_PIPELINE)
    if engine_name == "pipeline_backfill":
        return list(BACKFILL_PIPELINE)
    if engine_name == "pipeline_backup":
        return list(BACKUP_PIPELINE)
    return [engine_name]


def _parse_engine_line(stripped: str) -> dict:
    if stripped.startswith(PROGRESS_PREFIX):
        marker = _parse_progress_marker(stripped)
        if marker is not None:
            return {"type": "_engine_marker", "marker": marker}
    if _TQDM_RE.match(stripped):
        item: dict = {"line": stripped, "type": "progress"}
        m_label = re.match(r'^(.*?):\s+\d+%\|', stripped)
        if m_label:
            item["label"] = m_label.group(1).strip()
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
        return item
    return {"line": stripped}


def _engine_worker(run: dict) -> None:
    """Run the requested engine/pipeline in a durable background thread."""
    try:
        last_status = "done"
        for eng in run["engines_to_run"]:
            if run["stop_event"].is_set():
                _emit_terminal(run, "stopped", "Stopped by user.")
                return
            if eng not in ENGINES:
                _publish(run, {"line": f"ERROR: Unknown engine {eng}"})
                continue
            cfg_eng = ENGINES[eng]
            script_path = ROOT / cfg_eng["script"]
            extra_args = cfg_eng.get("args", [])
            if not script_path.exists():
                _publish(run, {"line": f"ERROR: Script not found: {cfg_eng['script']}"})
                continue
            cmd = [sys.executable, str(script_path)] + extra_args
            _publish(run, {"line": f"--- Starting {cfg_eng['label']} ---", "engine": eng})
            tracker = EngineProgressTracker(eng)
            started_dt = datetime.now(_IST)
            with run["lock"]:
                run["tracker"] = tracker
            _publish(run, tracker.snapshot())
            q: queue.Queue = queue.Queue()

            def _reader(proc, q=q):
                try:
                    buf = ""
                    while True:
                        chunk = proc.stdout.read(256)
                        if not chunk:
                            break
                        buf += chunk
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
                            raw = buf[:sep]
                            buf = buf[sep + 1:]
                            stripped = raw.rstrip()
                            if not stripped:
                                continue
                            q.put(_parse_engine_line(stripped))
                    if buf.strip():
                        q.put(_parse_engine_line(buf.strip()))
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
                with run["lock"]:
                    run["proc"] = proc
                _register_proc(proc)
                threading.Thread(target=_reader, args=(proc,), daemon=True).start()
                while True:
                    if run["stop_event"].is_set():
                        tracker.finish("stopped")
                        _record_engine_run(
                            eng, "stopped", tracker.snapshot(), started_dt,
                            run_id=run.get("run_id"),
                        )
                        _emit_terminal(run, "stopped", "Stopped by user.")
                        return
                    try:
                        item = q.get(timeout=0.5)
                    except queue.Empty:
                        _publish(run, {"ping": True}, store=False)
                        continue
                    if item.get("_done"):
                        exit_code = item.get("exit_code")
                        if run["stop_event"].is_set():
                            tracker.finish("stopped")
                            _record_engine_run(
                                eng, "stopped", tracker.snapshot(), started_dt,
                                run_id=run.get("run_id"),
                            )
                            _emit_terminal(run, "stopped", "Stopped by user.")
                            return
                        engine_status = "done" if exit_code == 0 else "failed"
                        tracker.finish(engine_status)
                        last_status = engine_status
                        _record_engine_run(
                            eng, engine_status, tracker.snapshot(), started_dt,
                            run_id=run.get("run_id"),
                        )
                        _publish(run, tracker.snapshot())
                        break
                    if item.get("type") == "_engine_marker":
                        tracker.apply_marker(item.get("marker") or {})
                        _publish(run, tracker.snapshot())
                        continue
                    if item.get("type") == "progress":
                        tracker.apply_tqdm(item.get("pct"))
                        _publish(run, item)
                        _publish(run, tracker.snapshot())
                        continue
                    _publish(run, item)
            except Exception as exc:
                tracker.finish("failed")
                last_status = "failed"
                _record_engine_run(
                    eng, "failed", tracker.snapshot(), started_dt,
                    run_id=run.get("run_id"),
                )
                _publish(run, tracker.snapshot())
                _publish(run, {"line": f"ERROR launching process: {exc}", "exit_code": -1})
        _emit_terminal(run, last_status)
    except Exception as exc:
        _emit_terminal(run, "failed", f"ERROR runner: {exc}")


def _ensure_active_run(engine_name: str) -> "tuple[dict, bool]":
    """Attach to an active same-engine run, or (re)start a new run."""
    global _active_run, _current_run_id
    with _run_control_lock:
        run = _active_run
        if run is not None and run.get("status") == "running":
            if run.get("engine") == engine_name:
                return run, True
            _kill_running()
        _current_run_id += 1
        run = {
            "run_id": _current_run_id,
            "engine": engine_name,
            "engines_to_run": _resolve_engines_to_run(engine_name),
            "proc": None,
            "tracker": None,
            "status": "running",
            "history": [],
            "subscribers": [],
            "lock": threading.RLock(),
            "stop_event": threading.Event(),
            "done_event": threading.Event(),
            "terminal_sent": False,
        }
        _active_run = run
        threading.Thread(target=_engine_worker, args=(run,), daemon=True).start()
        return run, False


def _run_engine_sse(engine_name: str) -> Generator[str, None, None]:
    """Stream live output for an engine run.

    Calling this while the same engine is already active attaches to that run
    (and replays its history) instead of killing/restarting it. A different
    engine replaces the active run.
    """
    run, _attached = _ensure_active_run(engine_name)
    q: queue.Queue = queue.Queue()
    with run["lock"]:
        replay = list(run["history"])
        run["subscribers"].append(q)
        terminal_sent = bool(run.get("terminal_sent"))
    try:
        for payload in replay:
            yield _sse_payload(payload)
        if terminal_sent:
            if not replay or not replay[-1].get("all_done"):
                yield _sse_payload({"all_done": True})
            return
        while True:
            try:
                payload = q.get(timeout=5)
            except queue.Empty:
                yield _sse_payload({"ping": True})
                continue
            yield _sse_payload(payload)
            if payload.get("all_done"):
                break
    finally:
        with run["lock"]:
            if q in run["subscribers"]:
                run["subscribers"].remove(q)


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
