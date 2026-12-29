"""
Daily Intelligence Refresh -- Phase 19
Runs the full intelligence + RAG pipeline in dependency order.

Kill mechanism: create data/pipeline.stop to abort between stages.
Status:         data/pipeline_status.json  (polled by frontend every 5s)
Log:            data/intelligence/refresh_log.csv  (per-stage rows)

Run manually:   py -3.11 -m engines.orchestration.daily_refresh
"""

import json
import os
import queue
import shutil
import subprocess
import sys
import time
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger(__name__)

# ── Paths ─────────────────────────────────────────────────────────────────────

STATUS_FILE = Path("data/pipeline_status.json")
STOP_FLAG   = Path("data/pipeline.stop")
REFRESH_LOG = cfg.INTELLIGENCE_DIR / "refresh_log.csv"

# ── Completion callbacks ──────────────────────────────────────────────────────
# Registered in-process hooks (e.g. backend DataLoader reload) invoked once a
# pipeline run reaches a terminal state.
_completion_callbacks: list[Callable[[str, str], None]] = []
_callbacks_lock = threading.Lock()


def register_completion_callback(cb: Callable[[str, str], None]) -> None:
    """Register a callback(run_id, final_state) invoked after a pipeline run."""
    with _callbacks_lock:
        if cb not in _completion_callbacks:
            _completion_callbacks.append(cb)


def _notify_completion(run_id: str, final_state: str) -> None:
    with _callbacks_lock:
        callbacks = list(_completion_callbacks)
    for cb in callbacks:
        try:
            cb(run_id, final_state)
        except Exception as exc:
            logger.warning("[Pipeline] Completion callback failed: %s", exc)

# ── Pipeline definition ───────────────────────────────────────────────────────
# (stage_id, module_path, label, timeout_seconds)

STAGES = [
    # ── SECTION 1: DAILY ACQUISITION ─────────────────────────────────────────
    # Download today's raw files from NSE, then build the adjusted+cached datasets
    # that all intelligence engines depend on.
    ("1A_bhavcopy_equity",  "engines.acquisition.nse_equity_acquisition_engine",              "NSE Equity Bhavcopy Download",          600),
    ("1B_bhavcopy_fno",     "engines.acquisition.nse_fno_acquisition_engine",                 "NSE F&O Bhavcopy Download",             600),
    ("1C_corp_actions",     "engines.acquisition.nse_corporate_actions_acquisition_engine",   "Corporate Actions Update",              300),
    ("1D_equity_master",    "engines.equity_master_engine",                                   "Equity Master Refresh",                 120),
    # Price Adjustment MUST run after bhavcopy download and before stock_history_builder.
    # Converts raw bhavcopy → split/bonus-adjusted OHLCV in data/NSE/adjusted_equity/
    ("1E_price_adjust",     "engines.analytics.price_adjustment_engine",                      "Price Adjustment (adjusted OHLCV)",     300),
    # Stock History Cache reads from adjusted_equity - must come after 1E
    ("1F_stock_history",    "engines.acquisition.stock_history_builder",                      "Stock History Cache (incremental)",     600),
    # Native RSI Cross derived DuckDB (continuous futures + snapshots + cash bars + Nifty)
    ("1G_rsi_cross",        "engines.rsi_cross.builder",                                      "RSI Cross DuckDB Build (incremental)", 900),

    # ── SECTION 1B: FUNDAMENTALS & OWNERSHIP ─────────────────────────────────
    # NSE Integrated Filing financials feed extended metrics then valuation.
    # Shareholding feeds holding trends. Never run valuation before extended.
    ("15A_financial_results",  "engines.fundamentals.financial_results_engine",   "Financial Results Acquisition (7 integrated windows)", 7200),
    ("15B_extended_financials", "engines.fundamentals.extended_financials_engine", "Extended Financials (OPM/ROCE/BV)",                1800),
    ("15C_valuation",          "engines.fundamentals.valuation_engine",           "Valuation Scores (P/E, ROE)",                      300),
    ("15D_shareholding",       "engines.fundamentals.shareholding_engine",        "Shareholding Acquisition (8 quarters)",            7200),
    ("15E_holding_trends",     "engines.management.holding_trend_engine",         "Holding Trends (QoQ deltas)",                      300),

    # ── SECTION 2: INTELLIGENCE GATHERING ────────────────────────────────────
    # Foundational reference data
    ("17_symbol_change",            "engines.foundation.symbol_change_engine",                "Symbol Change History",                 120),
    # Participant flows — critical path: all sector/intelligence engines depend on fresh 5A data
    ("5A_participant_acquisition",  "engines.participant.participant_acquisition_engine",      "Participant Acquisition (NSE API)",     600),
    ("5B_participant_flow",         "engines.participant.participant_flow_engine",             "Participant Flow Scores",               60),
    ("5C_participant_intelligence", "engines.participant.participant_intelligence_engine",     "Participant Intelligence",              60),
    # Sector flows (depend on 5A/5B)
    ("6A_sector_capital_flow",      "engines.participant.sector_capital_flow_engine",          "Sector Capital Flow",                   300),
    ("6B_sector_flow_scores",       "engines.participant.sector_flow_score_engine",            "Sector Flow Scores",                    30),
    # FPI fortnightly ownership data (NSDL/CDSL/SEBI) — depends on nothing; skips on non-fortnight days
    ("FPI_A_sector_fpi_fetch",      "engines.fpi.sector_fpi_engine",                          "FPI Sector AUC Fetch (fortnightly)",    300),
    ("FPI_B_sector_fpi_signals",    "engines.fpi.fpi_sector_signal_engine",                   "FPI Sector Signals (Z-scores)",          30),
    ("6C_sector_rotation",          "engines.participant.sector_rotation_intelligence_engine", "Sector Rotation Intelligence (3-factor)", 120),
    # Corporate data (independent of participant flow)
    ("7A_block_bulk_deals",         "engines.corporate.block_bulk_deal_engine",               "Block/Bulk Deals (NSE API)",             300),
    ("7B_event_calendar",           "engines.corporate.corporate_event_calendar_engine",      "Event Calendar + Catalysts",            300),
    ("7C_corp_action_intel",        "engines.corporate.corporate_action_intelligence_engine", "Corporate Action Intelligence",         120),
    ("18A_announcements",           "engines.corporate.announcement_intelligence_engine",     "Corporate Announcements (incremental)", 600),
    # Alt-data intelligence (announcements/RSS/NSE PIT — non-critical, failures tolerated)
    ("H1_agm_intelligence",         "engines.intelligence.agm_intelligence_engine",           "AGM/EGM Intelligence",                  300),
    ("F1_news_sentiment",           "engines.intelligence.news_sentiment_engine",             "News Sentiment (RSS + LLM)",            1800),
    ("F2_concall_signals",          "engines.intelligence.concall_signal_engine",             "Concall Signals (LLM)",                 1800),
    ("F3_insider_trades",           "engines.intelligence.insider_trade_engine",              "Insider Trades (NSE PIT)",              1200),
    # Management Intelligence (uses Anthropic API — non-critical, failures tolerated)
    ("16A_management_sentiment",    "engines.management.management_sentiment_engine",         "Management Sentiment (Claude AI)",      300),
    # Technical + F&O signals (depend on fresh stock_history_cache from 1F)
    ("A1_technical_indicators",     "engines.intelligence.technical_engine",                  "Technical Indicators",                  120),
    ("A2_fno_intelligence",         "engines.intelligence.fno_engine",                        "F&O Intelligence (PCR + OI signals)",   60),
    # Watchlist decision metrics (Phase WL-1: RVOL, RS vs NIFTY, delivery 5d)
    ("WL1_watchlist_metrics",       "engines.intelligence.watchlist_metrics_engine",          "Watchlist Metrics (RVOL/RS/delivery)", 300),
    # Key S/R confluence (depends on A1 technical + fresh stock_history)
    ("KL1_key_levels",              "engines.intelligence.key_levels_engine",                 "Key Levels (S/R confluence)",            900),
    # Price scoring (depends on 5B sector flow + 7A deals + 7C corporate confidence)
    ("8A_price_momentum",           "engines.intelligence.price_momentum_engine",             "Price Momentum",                        120),
    ("8B_bull_run_probability",     "engines.intelligence.bull_run_probability_engine",       "Bull Run Probability",                  60),
    # Multi-signal consensus (depends on 7A deals + F1/F2/F3 + 8B universe)
    ("G1_consensus",                "engines.intelligence.consensus_engine",                  "Multi-Signal Consensus",                120),
    # ML feature build + inference (no model retrain)
    ("ML0_feature_engineering",     "engines.ml.feature_engineering",                         "ML Feature Engineering",                300),
    ("12_ml_scorer",                "engines.ml.ml_scorer",                                  "ML Scorer (inference)",                 60),
    # Trade Conviction (depends on technical A1, F&O A2, sector rotation 6C, ML 12)
    ("C1_trade_conviction",         "engines.intelligence.trade_conviction_engine",           "Trade Conviction Scores",               60),
    # AstroFinance planetary signals (depends on sector rotation 6C; runs before RAG so signals are indexed)
    ("AF_astro_engine",             "engines.intelligence.astro_engine",                     "AstroFinance Planetary Signals",        60),
    # Vedic Kundli + Gann (natal charts for all NSE stocks; depends on equity_master + price_momentum)
    ("KU_kundli_engine",            "engines.intelligence.kundli_engine",                    "Vedic Kundli Natal Charts",            180),
    ("KU_gann_engine",              "engines.intelligence.gann_engine",                      "Gann Square of 9 Price Levels",         60),
    # RAG indexes (rebuilt from fresh intelligence CSVs above)
    ("13A_document_builder",        "engines.ai.knowledge.document_builder",                 "RAG Document Builder",                  30),
    ("13B_faiss_indexer",           "engines.ai.knowledge.faiss_indexer",                    "FAISS Indexer (embedding)",             180),
    ("13C_bm25_indexer",            "engines.ai.knowledge.bm25_indexer",                     "BM25 Indexer",                          30),
    # Portfolio overlay (fresh intelligence applied to holdings)
    ("20_portfolio",                "engines.portfolio.portfolio_engine",                    "Portfolio Intelligence Rebuild",        30),
    # Portfolio risk (VaR/ES/component risk; depends on 1F cache + 20 positions)
    ("R1_portfolio_risk",           "engines.risk.portfolio_risk_engine",                    "Portfolio Risk (VaR/ES)",               60),
    # Stress scenarios + factor model (Phase R2; depend on 1F cache + 20 positions)
    ("R2a_stress_test",             "engines.risk.stress_test_engine",                       "Stress Scenarios (2008/2020 replay)",  120),
    ("R2b_factor_model",            "engines.risk.factor_model_engine",                      "Factor Model (Barra-lite)",            180),
    # Monte Carlo VaR (Phase R3; 100k correlated paths, 1d + 10d horizons)
    ("R3_monte_carlo",              "engines.risk.monte_carlo_engine",                       "Monte Carlo VaR (100k paths)",         120),
    # Transaction Cost Analysis (Phase R4; benchmarks every filled order)
    ("R4_tca",                      "engines.execution.tca_engine",                          "TCA (execution slippage)",              60),
    # Score snapshot retention (Phase SA-1; point-in-time archive for efficacy)
    ("SA1_score_snapshot",          "engines.research.score_snapshot_engine",                "Score Snapshot (history archive)",      60),
    # High-conviction investment screener (Phase SA-1; efficacy-weighted)
    ("SA1_conviction_screener",     "engines.research.conviction_screener_engine",           "Conviction Screener (invest list)",     60),
    # Chat demand analytics (Phase V2; aggregates conversation_log.csv)
    ("V2_chat_analytics",           "engines.research.chat_analytics_engine",                "Chat Analytics (demand dataset)",       60),
    # Alerts — always last, fires on fully-refreshed intelligence
    ("9_alert_engine",              "alerts.alert_engine",                                   "Alert Engine (Telegram push)",          60),
]

# Extra CLI args per stage (STAGES stays a 4-tuple registry).
# Daily refresh must rebuild enough history to repair stale symbols, not just
# append the latest two quarters: valuation TTM needs 4 contiguous quarters
# and holding trends needs recent-quarter deltas.
STAGE_ARGS = {
    # 7 recent integrated windows cover TTM (4Q) + YoY + history; legacy
    # pre-Apr-2025 quarters are already in the normalized history and are
    # cached separately if an explicit backfill requests them.
    "15A_financial_results": ["--windows", "7"],
    "15D_shareholding": ["--windows", "8"],
}

# Stage-to-section mapping for UI grouping
STAGE_SECTIONS = {
    "Daily Acquisition":      ["1A_bhavcopy_equity", "1B_bhavcopy_fno", "1C_corp_actions",
                                "1D_equity_master", "1E_price_adjust", "1F_stock_history",
                                "1G_rsi_cross"],
    "Fundamentals & Ownership": ["15A_financial_results", "15B_extended_financials",
                                "15C_valuation", "15D_shareholding", "15E_holding_trends"],
    "Intelligence Gathering": ["17_symbol_change", "5A_participant_acquisition",
                                "5B_participant_flow", "5C_participant_intelligence",
                                "6A_sector_capital_flow", "6B_sector_flow_scores",
                                "FPI_A_sector_fpi_fetch", "FPI_B_sector_fpi_signals", "6C_sector_rotation",
                                "7A_block_bulk_deals", "7B_event_calendar", "7C_corp_action_intel", "18A_announcements",
                                "H1_agm_intelligence", "F1_news_sentiment", "F2_concall_signals", "F3_insider_trades",
                                "16A_management_sentiment", "A1_technical_indicators",
                                "A2_fno_intelligence", "WL1_watchlist_metrics", "KL1_key_levels",
                                "8A_price_momentum", "8B_bull_run_probability",
                                "G1_consensus", "ML0_feature_engineering",
                                "12_ml_scorer", "C1_trade_conviction",
                                "AF_astro_engine",
                                "KU_kundli_engine", "KU_gann_engine",
                                "13A_document_builder", "13B_faiss_indexer", "13C_bm25_indexer",
                                "20_portfolio", "R1_portfolio_risk", "R2a_stress_test",
                                "R2b_factor_model", "R3_monte_carlo", "R4_tca",
                                "SA1_score_snapshot", "SA1_conviction_screener",
                                "V2_chat_analytics", "9_alert_engine"],
}


def merge_stage_status(saved_stages: dict | None) -> dict:
    """Return the current stage registry merged with a saved run snapshot.

    ``data/pipeline_status.json`` only contains stages that existed when that
    run executed.  A stage added later (for example ``1G_rsi_cross``) would be
    invisible until the next full pipeline run.  Merge the saved snapshot with
    the current ``STAGES`` / ``STAGE_SECTIONS`` so the API and DataControl
    always show every registered stage, ordered and grouped for display.
    """
    saved = dict(saved_stages or {})
    order = 0
    merged: dict[str, dict] = {}
    for stage_id, _module, label, timeout in STAGES:
        order += 1
        entry = dict(saved.get(stage_id) or {})
        entry["label"] = label
        entry["status"] = entry.get("status") or "PENDING"
        entry["timeout_s"] = entry.get("timeout_s") or timeout
        entry["order"] = order
        merged[stage_id] = entry

    section_by_id = {
        stage_id: section
        for section, stage_ids in STAGE_SECTIONS.items()
        for stage_id in stage_ids
    }
    for stage_id, entry in merged.items():
        entry["section"] = section_by_id.get(stage_id, "Other")

    # Preserve retired/unknown stages from older snapshots at the end so the
    # history of a past run stays visible without polluting the active order.
    for stage_id, raw in saved.items():
        if stage_id in merged:
            continue
        order += 1
        entry = dict(raw or {})
        entry["label"] = entry.get("label") or stage_id
        entry["status"] = entry.get("status") or "UNKNOWN"
        entry["section"] = "Other"
        entry["order"] = order
        merged[stage_id] = entry
    return merged

# ── Shared state (guarded by _lock) ──────────────────────────────────────────

_lock        = threading.Lock()
_stop_event  = threading.Event()
_run_thread: threading.Thread | None = None
_proc_lock   = threading.Lock()
_active_proc: subprocess.Popen | None = None


# ── Status helpers ────────────────────────────────────────────────────────────

def _now_ist() -> str:
    """Return current time as IST string (UTC+5:30)."""
    from datetime import timedelta
    utc = datetime.now(timezone.utc)
    ist = utc + timedelta(hours=5, minutes=30)
    return ist.strftime("%Y-%m-%d %H:%M:%S IST")


def _write_status(state: dict) -> None:
    tmp = STATUS_FILE.with_suffix(".tmp.json")
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    shutil.move(str(tmp), str(STATUS_FILE))


def _terminate_process_tree(proc_or_pid: subprocess.Popen | int) -> None:
    """Terminate a stage and all descendants, including Windows workers."""
    pid = proc_or_pid.pid if isinstance(proc_or_pid, subprocess.Popen) else proc_or_pid
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                check=False,
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
    if isinstance(proc_or_pid, subprocess.Popen):
        try:
            if proc_or_pid.poll() is None:
                proc_or_pid.kill()
        except OSError:
            pass


def _wait_for_process(proc: subprocess.Popen, timeout: float = 10.0) -> int | None:
    """Wait for a terminated stage without letting the pipeline thread hang."""
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except OSError:
            pass
        try:
            return proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            logger.warning("[Pipeline] Stage process %s did not exit after kill", proc.pid)
            return None


def _set_active_pid(pid: int | None) -> None:
    """Persist the current stage PID so reload recovery can clean it up."""
    try:
        with open(STATUS_FILE, encoding="utf-8") as f:
            status = json.load(f)
        if pid is None:
            status.pop("active_pid", None)
        else:
            status["active_pid"] = pid
        _write_status(status)
    except (OSError, json.JSONDecodeError):
        pass


def _pid_exists(pid: int | None) -> bool:
    """Return whether a process ID currently exists without raising."""
    if not pid or pid <= 0:
        return False
    try:
        if os.name == "nt":
            result = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                check=False,
            )
            return f'"{pid}"' in result.stdout
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def _recover_stale_status() -> None:
    """Recover a run left behind by a dead controller, once at admission time.

    Status polling must remain read-only.  Killing a child from GET /status can
    race the live pipeline and was the source of the repeated exit-code-1
    failures.  Recovery is therefore performed only before admitting a new
    run or a scheduled run.
    """
    if not STATUS_FILE.exists():
        return
    try:
        with open(STATUS_FILE, encoding="utf-8") as f:
            status = json.load(f)
    except (OSError, json.JSONDecodeError):
        return

    if status.get("state") != "RUNNING":
        return

    owner_pid = status.get("owner_pid")
    if owner_pid == os.getpid():
        owner_live = is_running()
    else:
        owner_live = _pid_exists(owner_pid)
    if owner_live:
        return

    active_pid = status.get("active_pid")
    if active_pid and _pid_exists(int(active_pid)):
        _terminate_process_tree(int(active_pid))

    status.update({
        "state": "FAILED",
        "current_stage": None,
        "current_label": None,
        "last_run_at": _now_ist(),
        "stale_reason": "Recovered persisted RUNNING state after controller exit",
    })
    status.pop("active_pid", None)
    _write_status(status)


def read_status() -> dict:
    if STATUS_FILE.exists():
        try:
            with open(STATUS_FILE, encoding="utf-8") as f:
                status = json.load(f)
            # A controller can die between the subprocess log append and the
            # final status write.  Reconcile only terminal snapshots from the
            # append-only refresh log; never mutate the file during polling.
            if status.get("state") != "RUNNING":
                run_id = status.get("run_id")
                log_rows = read_log(500)
                for stage_id, stage in status.get("stages", {}).items():
                    if stage.get("status") != "RUNNING":
                        continue
                    matches = [
                        row for row in log_rows
                        if row.get("run_id") == run_id
                        and row.get("stage_id") == stage_id
                    ]
                    if matches:
                        row = matches[-1]
                        stage.update({
                            "status": row.get("status", "FAILED"),
                            "finished_at": row.get("finished_at") or status.get("last_run_at"),
                            "duration_s": float(row["duration_s"]) if row.get("duration_s") else None,
                            "error": row.get("error", ""),
                        })
                    else:
                        stage.update({
                            "status": "FAILED",
                            "finished_at": status.get("last_run_at"),
                            "error": stage.get("error") or "Orphaned RUNNING stage in terminal snapshot",
                        })
            return status
        except Exception:
            pass
    return {"state": "IDLE", "last_run_at": None, "current_stage": None, "stages": {}}


def is_running() -> bool:
    with _lock:
        return _run_thread is not None and _run_thread.is_alive()


# ── Log helpers ───────────────────────────────────────────────────────────────

def _append_log(run_id: str, stage_id: str, label: str, status: str,
                started_at: str, finished_at: str, duration_s: float,
                error: str = "") -> None:
    REFRESH_LOG.parent.mkdir(parents=True, exist_ok=True)
    header = not REFRESH_LOG.exists()
    with open(REFRESH_LOG, "a", encoding="utf-8") as f:
        if header:
            f.write("run_id,stage_id,label,status,started_at,finished_at,duration_s,error\n")
        err = error.replace('"', "'").replace("\n", " ")
        f.write(f'"{run_id}","{stage_id}","{label}","{status}",'
                f'"{started_at}","{finished_at}",{duration_s:.1f},"{err}"\n')


def read_log(n: int = 100) -> list[dict]:
    if not REFRESH_LOG.exists():
        return []
    import csv
    rows = []
    with open(REFRESH_LOG, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
    return rows[-n:]


def _estimate_stage_seconds(stage_id: str, timeout_s: int) -> tuple[float, str]:
    """Estimate normal stage duration from recent successful runs."""
    durations: list[float] = []
    for row in read_log(500):
        if row.get("stage_id") != stage_id or row.get("status") != "DONE":
            continue
        try:
            value = float(row.get("duration_s", ""))
        except (TypeError, ValueError):
            continue
        if value > 0:
            durations.append(value)
    if not durations:
        return float(timeout_s), "timeout_budget"
    durations.sort()
    return durations[len(durations) // 2], "recent_success_median"


def _update_live_stage_progress(
    stage_id: str,
    elapsed_s: float,
    estimate_s: float,
    estimate_basis: str,
    timeout_s: int,
    process_alive: bool,
    last_output: str,
) -> None:
    """Publish a read-only heartbeat for the active child process."""
    try:
        with open(STATUS_FILE, encoding="utf-8") as f:
            status = json.load(f)
        if status.get("state") != "RUNNING" or status.get("current_stage") != stage_id:
            return
        stage = status.setdefault("stages", {}).setdefault(stage_id, {})
        expected = max(1.0, estimate_s)
        stage.update({
            "elapsed_s": round(elapsed_s, 1),
            "estimate_s": round(expected, 1),
            "eta_s": round(max(0.0, expected - elapsed_s), 1),
            "progress_pct": round(min(99.0, elapsed_s / expected * 100.0), 1),
            "progress_basis": estimate_basis,
            "timeout_s": timeout_s,
            "process_alive": process_alive,
            "last_output": last_output[-240:] if last_output else "",
        })
        status["heartbeat_at"] = _now_ist()
        _write_status(status)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        # Progress must never interrupt or fail the stage itself.
        return


# ── Stage runner ──────────────────────────────────────────────────────────────

def _run_stage(run_id: str, stage_id: str, module: str, label: str, timeout: int) -> tuple[str, str]:
    """
    Run one stage as a subprocess.
    Returns (status, error_msg): status is DONE | FAILED | TIMEOUT | STOPPED.
    Subprocess is killed if stop_event is set mid-run.
    """
    started_at = _now_ist()
    t0 = time.monotonic()

    global _active_proc
    proc = subprocess.Popen(
        [sys.executable, "-m", module, *STAGE_ARGS.get(stage_id, [])],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    with _proc_lock:
        _active_proc = proc
    _set_active_pid(proc.pid)

    output_lines: list[str] = []
    output_queue: queue.Queue[str | None] = queue.Queue()
    estimate_s, estimate_basis = _estimate_stage_seconds(stage_id, timeout)
    last_progress_at = 0.0
    last_output = ""

    def _read_output() -> None:
        try:
            for line in proc.stdout or ():
                output_queue.put(line.rstrip())
        finally:
            output_queue.put(None)

    reader = threading.Thread(target=_read_output, name=f"pipeline-output-{stage_id}", daemon=True)
    reader.start()

    while True:
        if _stop_event.is_set():
            _terminate_process_tree(proc)
            _wait_for_process(proc)
            _set_active_pid(None)
            with _proc_lock:
                if _active_proc is proc:
                    _active_proc = None
            elapsed = time.monotonic() - t0
            finished_at = _now_ist()
            _append_log(run_id, stage_id, label, "STOPPED", started_at, finished_at, elapsed)
            return "STOPPED", "Stop flag set by user"

        elapsed = time.monotonic() - t0
        if elapsed - last_progress_at >= 1.0:
            _update_live_stage_progress(
                stage_id=stage_id,
                elapsed_s=elapsed,
                estimate_s=estimate_s,
                estimate_basis=estimate_basis,
                timeout_s=timeout,
                process_alive=proc.poll() is None,
                last_output=last_output,
            )
            last_progress_at = elapsed
        if elapsed > timeout:
            _terminate_process_tree(proc)
            _wait_for_process(proc)
            _set_active_pid(None)
            with _proc_lock:
                if _active_proc is proc:
                    _active_proc = None
            finished_at = _now_ist()
            _append_log(run_id, stage_id, label, "TIMEOUT", started_at, finished_at, elapsed,
                        f"Exceeded {timeout}s timeout")
            return "TIMEOUT", f"Exceeded {timeout}s timeout"

        try:
            line = output_queue.get(timeout=0.25)
        except queue.Empty:
            if proc.poll() is not None:
                break
            continue
        if line is None:
            if proc.poll() is not None:
                break
            continue
        output_lines.append(line)
        last_output = line
        logger.debug("[Pipeline][%s] %s", stage_id, line)

    rc = proc.wait()
    with _proc_lock:
        if _active_proc is proc:
            _active_proc = None
    _set_active_pid(None)
    elapsed = time.monotonic() - t0
    finished_at = _now_ist()
    status = "DONE" if rc == 0 else "FAILED"
    error  = "" if rc == 0 else f"exit code {rc}. Last output: {output_lines[-3:] if output_lines else ''}"
    _append_log(run_id, stage_id, label, status, started_at, finished_at, elapsed, error)
    return status, error


# ── Pipeline runner ───────────────────────────────────────────────────────────

def _pipeline_body() -> None:
    """Runs in a background thread. Writes status JSON throughout."""
    global _run_thread

    # Clear any leftover stop flag from a previous kill
    if STOP_FLAG.exists():
        STOP_FLAG.unlink()
    _stop_event.clear()

    run_id  = datetime.now().strftime("%Y%m%d_%H%M%S")
    started = _now_ist()
    stage_statuses: dict[str, dict] = {}

    _write_status({
        "state":        "RUNNING",
        "run_id":       run_id,
        "started_at":   started,
        "last_run_at":  None,
        "current_stage": None,
        "stages":       stage_statuses,
        "owner_pid":    os.getpid(),
    })

    logger.info("[Pipeline] Run %s started at %s", run_id, started)
    final_state = "DONE"

    for stage_id, module, label, timeout in STAGES:
        # Check stop before each stage
        if _stop_event.is_set() or STOP_FLAG.exists():
            _stop_event.set()
            logger.info("[Pipeline] Stopped before stage %s", stage_id)
            final_state = "STOPPED"
            break

        estimate_s, estimate_basis = _estimate_stage_seconds(stage_id, timeout)
        stage_statuses[stage_id] = {
            "label": label,
            "status": "RUNNING",
            "started_at": _now_ist(),
            "elapsed_s": 0.0,
            "estimate_s": round(estimate_s, 1),
            "eta_s": round(estimate_s, 1),
            "progress_pct": 0.0,
            "progress_basis": estimate_basis,
            "timeout_s": timeout,
            "process_alive": True,
        }
        _write_status({
            "state":         "RUNNING",
            "run_id":        run_id,
            "started_at":    started,
            "last_run_at":   None,
            "current_stage": stage_id,
            "current_label": label,
            "stages":        stage_statuses,
            "owner_pid":     os.getpid(),
        })

        logger.info("[Pipeline] Starting stage: %s (%s)", stage_id, label)
        t0 = time.monotonic()
        status, error = _run_stage(run_id, stage_id, module, label, timeout)
        elapsed = time.monotonic() - t0

        stage_statuses[stage_id].update({
            "status":      status,
            "finished_at": _now_ist(),
            "duration_s":  round(elapsed, 1),
            "elapsed_s":   round(elapsed, 1),
            "eta_s":       0.0,
            "progress_pct": 100.0 if status == "DONE" else round(
                min(99.0, elapsed / max(1.0, stage_statuses[stage_id].get("estimate_s", timeout)) * 100.0), 1
            ),
            "timeout_s":   timeout,
            "process_alive": False,
            "progress_basis": "completed" if status == "DONE" else stage_statuses[stage_id].get("progress_basis", "timeout_budget"),
            "error":       error,
        })

        if status in ("FAILED", "TIMEOUT"):
            logger.error("[Pipeline] Stage %s %s: %s", stage_id, status, error)
            # Critical gates: abort the entire run if these fail.
            # 5A: participant data is the spine — everything downstream is stale without it.
            # All others are non-critical: log and continue.
            if stage_id == "5A_participant_acquisition":
                final_state = "FAILED"
                break
        elif status == "STOPPED":
            final_state = "STOPPED"
            break
        else:
            logger.info("[Pipeline] Stage %s done in %.1fs", stage_id, elapsed)

    finished = _now_ist()
    _write_status({
        "state":         final_state,
        "run_id":        run_id,
        "started_at":    started,
        "last_run_at":   finished,
        "current_stage": None,
        "stages":        stage_statuses,
        "owner_pid":     os.getpid(),
    })
    logger.info("[Pipeline] Run %s finished: %s at %s", run_id, final_state, finished)

    try:
        if STOP_FLAG.exists():
            STOP_FLAG.unlink()
    except OSError:
        pass
    # Reload consumers (backend DataLoader, etc.) only after the whole run has
    # finished, so the API never snapshots half-updated intelligence files.
    if final_state == "DONE":
        _notify_completion(run_id, final_state)
    with _lock:
        _run_thread = None


# ── Public API ────────────────────────────────────────────────────────────────

def start_pipeline() -> tuple[bool, str]:
    """
    Start the pipeline in a background thread.
    Returns (started: bool, message: str).
    """
    global _run_thread
    with _lock:
        if _run_thread is not None and _run_thread.is_alive():
            return False, "Pipeline already running"

    _recover_stale_status()

    t = threading.Thread(target=_pipeline_body, daemon=True, name="daily-refresh")
    with _lock:
        if _run_thread is not None and _run_thread.is_alive():
            return False, "Pipeline already running"
        _run_thread = t
        t.start()
    return True, "Pipeline started"


def _clear_stale_running_status() -> bool:
    """Mark a persisted RUNNING snapshot as STOPPED when no controller is alive."""
    if not STATUS_FILE.exists():
        return False
    try:
        with open(STATUS_FILE, encoding="utf-8") as f:
            status = json.load(f)
    except (OSError, json.JSONDecodeError):
        return False
    if status.get("state") != "RUNNING":
        return False
    active_pid = status.get("active_pid")
    if active_pid:
        try:
            pid = int(active_pid)
        except (TypeError, ValueError):
            pid = 0
        if pid > 0 and _pid_exists(pid):
            _terminate_process_tree(pid)
    now = _now_ist()
    status.update({
        "state": "STOPPED",
        "current_stage": None,
        "current_label": None,
        "last_run_at": now,
        "stale_reason": "Stopped via kill switch after controller exit",
    })
    status.pop("active_pid", None)
    for stage in status.get("stages", {}).values():
        if isinstance(stage, dict) and stage.get("status") == "RUNNING":
            stage.update({
                "status": "STOPPED",
                "finished_at": now,
                "process_alive": False,
                "error": "Stopped via kill switch after controller exit",
            })
    _write_status(status)
    return True


def stop_pipeline() -> tuple[bool, str]:
    """
    Signal the pipeline to stop after the current stage finishes.
    Also writes the stop sentinel file so any hung subprocess can be killed.
    If the controller has already exited (stale RUNNING snapshot), clear it.
    """
    global _active_proc
    _stop_event.set()
    with _proc_lock:
        proc = _active_proc
    if proc is not None and proc.poll() is None:
        _terminate_process_tree(proc)
    if is_running():
        STOP_FLAG.touch()
        return True, "Stop signal sent - active stage is being terminated"

    # No live in-process controller. A persisted active_pid may still be alive
    # after a backend restart/crash, so terminate it and close the stale run.
    if STATUS_FILE.exists():
        try:
            with open(STATUS_FILE, encoding="utf-8") as f:
                stored = json.load(f)
            stored_pid = stored.get("active_pid")
            if stored_pid and _pid_exists(int(stored_pid)):
                _terminate_process_tree(int(stored_pid))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass
    cleared = _clear_stale_running_status()
    try:
        if STOP_FLAG.exists():
            STOP_FLAG.unlink()
    except OSError:
        pass
    _stop_event.clear()
    if cleared:
        return True, "Stale running pipeline stopped and status cleared"
    return True, "Pipeline was not running; stop flag cleared"


# ── CLI entry point ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    ok, msg = start_pipeline()
    print(msg)
    # Block until done
    with _lock:
        t = _run_thread
    if t:
        t.join()
    status = read_status()
    print(f"Final state: {status['state']}")
    if status.get("stages"):
        for sid, s in status["stages"].items():
            dur = s.get("duration_s", "?")
            print(f"  {sid:40s}  {s['status']:8s}  {dur}s")
