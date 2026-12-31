"""Walk-forward research runner for Trade Desk ORB configurations.

Usage:
    py -3.11 -B scripts/walkforward_playbook.py
    py -3.11 -B scripts/walkforward_playbook.py --interval 5m --train-sessions 25 --test-sessions 10

The runner loads the local intraday store, runs a bounded set of ORB+VWAP
configurations once each, and evaluates expanding-window walk-forward folds
(selection only on training trades; test folds reported out-of-sample).
Results are research-only and persisted under data/execution/ (gitignored).
Proxy cash-equity bars never produce a validated status.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import fields
from datetime import datetime, time as dtime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.backtest.intraday_futures_backtest import (  # noqa: E402
    OrbVwapConfig,
    run_orb_vwap_backtest,
)
from engines.backtest.intraday_store import (  # noqa: E402
    INTRADAY_REAL_FUTURES_DIR,
    IST,
    derive_rel_volume,
    load_intraday_bars,
    normalize_interval,
)
from engines.backtest.walkforward import (  # noqa: E402
    DEFAULT_HOLDOUT_SESSIONS,
    DEFAULT_MIN_TRAIN_TRADES,
    DEFAULT_STEP_SESSIONS,
    DEFAULT_TEST_SESSIONS,
    DEFAULT_TRAIN_SESSIONS,
    build_walkforward_folds,
    evaluate_walkforward,
    metrics_for_trades,
)

OUT_PATH = ROOT / "data" / "execution" / "playbook_walkforward_last.json"
REAL_OUT_PATH = ROOT / "data" / "execution" / "playbook_walkforward_real_futures_last.json"

CONFIGS: list[tuple[str, dict[str, Any]]] = [
    ("default_vwap_exit", {}),
    ("no_vwap_exit", {"vwap_exit": False}),
    ("no_vwap_exit_t1_5", {"vwap_exit": False, "target_r": 1.5}),
    ("no_vwap_exit_t2_5", {"vwap_exit": False, "target_r": 2.5}),
    ("no_vwap_rvol2_5", {"vwap_exit": False, "min_rel_volume": 2.5}),
    ("or30_no_vwap", {"vwap_exit": False, "or_minutes": 30}),
    ("no_vwap_cut11", {"vwap_exit": False, "entry_cutoff": "11:00"}),
    ("no_vwap_narrow_or", {"vwap_exit": False, "max_or_width_pct": 1.0}),
]


def _config_kwargs(raw: dict[str, Any]) -> dict[str, Any]:
    allowed = {f.name for f in fields(OrbVwapConfig)}
    kwargs: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in allowed:
            continue
        if key in ("entry_cutoff", "square_off", "session_start") and isinstance(value, str):
            kwargs[key] = dtime.fromisoformat(value)
        else:
            kwargs[key] = value
    return kwargs


def _now_ist() -> str:
    return datetime.now(IST).strftime("%d %b %Y, %H:%M:%S IST")


def _save(payload: dict[str, Any], path: Path = OUT_PATH) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception as exc:  # noqa: BLE001 - CLI still prints result
        print(f"WARN could not persist {path}: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval", default="5m")
    parser.add_argument("--store", choices=["proxy", "real_futures"], default="proxy")
    parser.add_argument("--train-sessions", type=int, default=DEFAULT_TRAIN_SESSIONS)
    parser.add_argument("--test-sessions", type=int, default=DEFAULT_TEST_SESSIONS)
    parser.add_argument("--step-sessions", type=int, default=DEFAULT_STEP_SESSIONS)
    parser.add_argument("--holdout-sessions", type=int, default=DEFAULT_HOLDOUT_SESSIONS)
    parser.add_argument("--min-train-trades", type=int, default=DEFAULT_MIN_TRAIN_TRADES)
    parser.add_argument("--symbols", default="", help="Optional comma-separated symbol subset")
    args = parser.parse_args()

    tf = normalize_interval(args.interval)
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()] or None
    t0 = time.time()
    root = INTRADAY_REAL_FUTURES_DIR if args.store == "real_futures" else None
    bars = load_intraday_bars(symbols, tf, root=root)
    if bars is None or bars.empty:
        print(f"No intraday bars found in local store (store={args.store}).")
        return 1
    if "rel_volume" not in bars.columns or bars["rel_volume"].isna().any():
        bars = derive_rel_volume(bars)
    sessions = sorted({str(d)[:10] for d in bars["date"].dropna().unique()})
    fold_plan = build_walkforward_folds(
        sessions,
        train_sessions=args.train_sessions,
        test_sessions=args.test_sessions,
        step_sessions=args.step_sessions,
        holdout_sessions=args.holdout_sessions,
    )
    sources = sorted({str(s) for s in bars.get("source", []).dropna().unique()}) if "source" in bars.columns else []
    proxy_only = bool(sources) and all("equity_proxy" in s for s in sources)
    real_futures_only = bool(sources) and all(":futures:" in s for s in sources)
    print(
        f"[{_now_ist()}] loaded rows={len(bars)} symbols={bars['symbol'].nunique()} "
        f"sessions={len(sessions)} folds={len(fold_plan['folds'])} sources={sources}",
        flush=True,
    )

    trades_by_config: dict[str, list[dict[str, Any]]] = {}
    config_reports: list[dict[str, Any]] = []
    for config_id, raw in CONFIGS:
        started = time.time()
        cfg = OrbVwapConfig(**_config_kwargs(raw))
        result = run_orb_vwap_backtest(bars, cfg)
        trades = list(result.get("trades") or [])
        trades_by_config[config_id] = trades
        metrics = result.get("metrics") or metrics_for_trades(trades)
        config_reports.append(
            {
                "id": config_id,
                "overrides": raw,
                "config": result.get("config"),
                "full_metrics": metrics,
                "latency_s": round(time.time() - started, 1),
            }
        )
        print(
            f"[{_now_ist()}] {config_id}: trades={metrics.get('trades')} "
            f"win%={metrics.get('win_rate_pct')} netR={metrics.get('net_total_r')} "
            f"exp={metrics.get('expectancy_r')} PF={metrics.get('profit_factor')} "
            f"({round(time.time() - started, 1)}s)",
            flush=True,
        )

    wf = evaluate_walkforward(
        trades_by_config,
        fold_plan,
        min_train_trades=args.min_train_trades,
    )
    warnings: list[str] = []
    if proxy_only:
        warnings.append(
            "Stored bars are cash-equity proxy candles (equity_proxy), not real futures contract bars; "
            "walk-forward results are directional research only and cannot validate futures execution."
        )
    if real_futures_only:
        warnings.append(
            "Bars are real NFO stock-futures contract bars (HDFC Sky) with OI; contract-roll continuity and "
            "slippage/impact on actual futures depth remain to be broker-verified."
        )
    warnings.append(
        "Walk-forward is in-sample exploratory research on a short history; paper-trade 4-8 weeks and "
        "re-run on real futures bars + OI before any live order."
    )
    status = wf["status"]
    if proxy_only:
        status = "PROXY_ONLY_NOT_VALIDATED"
    payload = {
        "contract_version": "trade-desk-walkforward-1.0",
        "generated_at": _now_ist(),
        "interval": tf,
        "store": args.store,
        "status": status,
        "paper_only": True,
        "data": {
            "rows": int(len(bars)),
            "symbols": int(bars["symbol"].nunique()),
            "sessions": len(sessions),
            "start": sessions[0],
            "end": sessions[-1],
            "sources": sources,
            "proxy_only": proxy_only,
            "real_futures_only": real_futures_only,
            "has_oi": "oi" in bars.columns and bool(bars["oi"].notna().any()),
        },
        "walkforward": wf,
        "configs": config_reports,
        "warnings": warnings,
    }
    out_path = REAL_OUT_PATH if args.store == "real_futures" else OUT_PATH
    _save(payload, out_path)
    oos = wf["oos_summary"]
    print(
        f"[{_now_ist()}] WALKFORWARD status={status} oos_trades={oos.get('trades')} "
        f"oos_netR={oos.get('net_total_r')} oos_exp={oos.get('expectancy_r')} PF={oos.get('profit_factor')} "
        f"DD={oos.get('max_drawdown_r')} total={round(time.time() - t0, 1)}s",
        flush=True,
    )
    for fold in wf["folds"]:
        tm = fold.get("selected_test_metrics") or {}
        print(
            f"  fold {fold['fold']}: train={fold['train']['start']}..{fold['train']['end']} "
            f"test={fold['test']['start']}..{fold['test']['end']} selected={fold['selected_config']} "
            f"test_trades={tm.get('trades')} test_netR={tm.get('net_total_r')} PF={tm.get('profit_factor')}",
            flush=True,
        )
    print(f"saved {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
