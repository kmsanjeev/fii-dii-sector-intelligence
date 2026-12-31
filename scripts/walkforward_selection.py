"""Walk-forward research runner for the selection-first ORB + OI strategy.

Usage:
    py -3.11 -B scripts/walkforward_selection.py --store real_futures --train-sessions 15 --test-sessions 3
    py -3.11 -B scripts/walkforward_selection.py --store proxy --train-sessions 25 --test-sessions 10 --holdout-sessions 8

The runner loads the selected store, runs a bounded set of OrbSelectionConfig
variants once each, and evaluates expanding-window walk-forward folds.  The
same session-slicing property as the legacy runner applies: the strategy has
no cross-day position state, so one full-period run can be sliced per fold.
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

from engines.backtest.intraday_store import (  # noqa: E402
    INTRADAY_REAL_FUTURES_DIR,
    IST,
    derive_rel_volume,
    load_intraday_bars,
    normalize_interval,
)
from engines.backtest.orb_selection_backtest import (  # noqa: E402
    OrbSelectionConfig,
    run_orb_selection_backtest,
)
from engines.backtest.walkforward import (  # noqa: E402
    build_walkforward_folds,
    evaluate_walkforward,
    metrics_for_trades,
)

OUT_DIR = ROOT / "data" / "execution"
CONFIGS: list[tuple[str, dict[str, Any]]] = [
    ("selection_default_top5", {}),
    ("selection_top3", {"top_n": 3}),
    ("selection_top10", {"top_n": 10}),
    ("selection_turnover_top5", {"ranking": "turnover"}),
    ("selection_turnover_or30", {"ranking": "turnover", "or_minutes": 30}),
    ("selection_turnover_top10", {"ranking": "turnover", "top_n": 10}),
    ("selection_no_oi_top5", {"require_oi_confirmation": False}),
    ("selection_or_mid_top5", {"stop_mode": "or_mid"}),
]


def _config_kwargs(raw: dict[str, Any]) -> dict[str, Any]:
    allowed = {f.name for f in fields(OrbSelectionConfig)}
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


def _save(payload: dict[str, Any], path: Path) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception as exc:  # noqa: BLE001
        print(f"WARN could not persist {path}: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval", default="5m")
    parser.add_argument("--store", choices=["proxy", "real_futures"], default="real_futures")
    parser.add_argument("--train-sessions", type=int, default=15)
    parser.add_argument("--test-sessions", type=int, default=3)
    parser.add_argument("--step-sessions", type=int, default=3)
    parser.add_argument("--holdout-sessions", type=int, default=0)
    parser.add_argument("--min-train-trades", type=int, default=8)
    parser.add_argument("--symbols", default="")
    args = parser.parse_args()

    tf = normalize_interval(args.interval)
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()] or None
    root = INTRADAY_REAL_FUTURES_DIR if args.store == "real_futures" else None
    t0 = time.time()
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
        f"[{_now_ist()}] store={args.store} loaded rows={len(bars)} symbols={bars['symbol'].nunique()} "
        f"sessions={len(sessions)} folds={len(fold_plan['folds'])} has_oi={bool('oi' in bars.columns and bars['oi'].notna().any())}",
        flush=True,
    )

    trades_by_config: dict[str, list[dict[str, Any]]] = {}
    config_reports: list[dict[str, Any]] = []
    for config_id, raw in CONFIGS:
        started = time.time()
        cfg = OrbSelectionConfig(**_config_kwargs(raw))
        result = run_orb_selection_backtest(bars, cfg)
        trades = list(result.get("trades") or [])
        trades_by_config[config_id] = trades
        metrics = result.get("metrics") or metrics_for_trades(trades)
        config_reports.append(
            {
                "id": config_id,
                "overrides": raw,
                "config": result.get("config"),
                "selected_count": result.get("selected_count"),
                "full_metrics": metrics,
                "latency_s": round(time.time() - started, 1),
            }
        )
        print(
            f"[{_now_ist()}] {config_id}: selected={result.get('selected_count')} "
            f"trades={metrics.get('trades')} win%={metrics.get('win_rate_pct')} "
            f"grossR={metrics.get('gross_total_r')} netR={metrics.get('net_total_r')} "
            f"exp={metrics.get('expectancy_r')} PF={metrics.get('profit_factor')} "
            f"DD={metrics.get('max_drawdown_r')} ({round(time.time() - started, 1)}s)",
            flush=True,
        )

    wf = evaluate_walkforward(trades_by_config, fold_plan, min_train_trades=args.min_train_trades)
    warnings: list[str] = []
    if proxy_only:
        warnings.append("Legacy cash-equity proxy bars only; not futures validation.")
    if real_futures_only:
        warnings.append(
            "Real NFO stock-futures contract bars (HDFC Sky) with OI; single December 2026 expiry, 24 sessions, "
            "contract-roll behaviour and live slippage/impact remain unvalidated."
        )
    warnings.append(
        "Selection-first ORB+OI is an experimental redesign under walk-forward research; paper-only until "
        "the aggregate OOS gate passes on real futures data and forward-collected sessions confirm it."
    )
    status = wf["status"]
    if proxy_only:
        status = "PROXY_ONLY_NOT_VALIDATED"
    out_path = OUT_DIR / f"playbook_walkforward_selection_{args.store}_last.json"
    payload = {
        "contract_version": "trade-desk-walkforward-selection-1.0",
        "strategy": "ORB_SELECTION_OI",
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
            "sources_count": len(sources),
            "proxy_only": proxy_only,
            "real_futures_only": real_futures_only,
            "has_oi": "oi" in bars.columns and bool(bars["oi"].notna().any()),
        },
        "walkforward": wf,
        "configs": config_reports,
        "warnings": warnings,
    }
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
