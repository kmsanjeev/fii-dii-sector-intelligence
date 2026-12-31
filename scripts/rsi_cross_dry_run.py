"""Dry-run RSI Cross plans across timeframes under ₹10L seed-capital rules.

Usage:
    py -3.11 -B scripts/rsi_cross_dry_run.py
    py -3.11 -B scripts/rsi_cross_dry_run.py --symbols RELIANCE,TCS
    py -3.11 -B scripts/rsi_cross_dry_run.py --save-trades

Research-only: reads the RSI Cross DuckDB continuous-futures history, runs
RSI(14) vs SMA(14) cross plans on 1D / 1W / 1M (plus weekly-trend + daily
entry multi-timeframe), applies ₹10L cash-equity capital/risk rules, and
persists the summary under data/execution/ (gitignored).  No orders/paper
book writes.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.backtest.rsi_cross_strategy import (  # noqa: E402
    RsiCrossPlanConfig,
    SeedCapitalRules,
    _summarize_trades,
    load_futures_history,
    load_nifty_regime,
    load_suspect_events,
    run_rsi_cross_plan,
    simulate_seed_capital,
)
from engines.backtest.intraday_store import IST  # noqa: E402

OUT_PATH = ROOT / "data" / "execution" / "rsi_cross_dry_run_last.json"

# Chronological sub-periods for robustness checks (filter by entry date).
SUBPERIODS: list[tuple[str, str, str]] = [
    ("2017_2021", "2017-01-01", "2021-12-31"),
    ("2022_2024", "2022-01-01", "2024-12-31"),
    ("2025_2026", "2025-01-01", "2026-12-31"),
]

PLANS: list[RsiCrossPlanConfig] = [
    RsiCrossPlanConfig(name="rsi_weekly_cross", timeframe="1W", max_hold_bars=12, stop_atr=2.0),
    RsiCrossPlanConfig(
        name="rsi_weekly_cross_nifty_regime", timeframe="1W", max_hold_bars=12, stop_atr=2.0,
        require_nifty_above_sma200=True,
    ),
    RsiCrossPlanConfig(name="rsi_daily_cross", timeframe="1D", max_hold_bars=20, stop_atr=2.0),
    RsiCrossPlanConfig(
        name="rsi_daily_cross_nifty_regime", timeframe="1D", max_hold_bars=20, stop_atr=2.0,
        require_nifty_above_sma200=True,
    ),
    RsiCrossPlanConfig(
        name="rsi_mtf_weekly_trend_daily_entry", timeframe="1D", higher_tf_trend="1W",
        max_hold_bars=20, stop_atr=2.0,
    ),
    RsiCrossPlanConfig(
        name="rsi_mtf_weekly_trend_daily_entry_regime", timeframe="1D", higher_tf_trend="1W",
        max_hold_bars=20, stop_atr=2.0, require_nifty_above_sma200=True,
    ),
    RsiCrossPlanConfig(name="rsi_monthly_cross", timeframe="1M", max_hold_bars=3, stop_atr=2.0),
]


def _now_ist() -> str:
    return datetime.now(IST).strftime("%d %b %Y, %H:%M:%S IST")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", default="", help="Optional comma-separated symbol subset")
    parser.add_argument("--save-trades", action="store_true")
    parser.add_argument("--capital", type=float, default=1_000_000.0)
    parser.add_argument("--risk-pct", type=float, default=0.5)
    parser.add_argument("--max-open", type=int, default=3)
    parser.add_argument("--max-open-risk-pct", type=float, default=1.5)
    parser.add_argument("--max-notional-pct", type=float, default=20.0)
    parser.add_argument(
        "--entry-rank", default="rsi_gap_desc",
        choices=["symbol", "rsi_gap_desc", "rsi_asc", "rsi_desc", "risk_pct_asc"],
    )
    parser.add_argument("--db-path", default="", help="Optional RSI Cross DuckDB path (default: config RSI_CROSS_DB)")
    parser.add_argument("--out", default="", help="Optional output JSON path")
    parser.add_argument("--include-suspect", action="store_true", help="Include builder-flagged suspect-drop symbols")
    args = parser.parse_args()

    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()] or None
    rules = SeedCapitalRules(
        capital_inr=args.capital,
        risk_per_trade_pct=args.risk_pct,
        max_open_positions=args.max_open,
        max_open_risk_pct=args.max_open_risk_pct,
        max_position_notional_pct=args.max_notional_pct,
        entry_ranking=args.entry_rank,
    )
    t0 = time.time()
    db_path = Path(args.db_path) if args.db_path else None
    out_path = Path(args.out) if args.out else OUT_PATH
    history = load_futures_history(db_path)
    nifty_dates, nifty_flags = load_nifty_regime(db_path)
    suspect_events = {} if args.include_suspect else load_suspect_events(db_path)
    suspect_event_count = sum(len(v) for v in suspect_events.values())
    print(
        f"[{_now_ist()}] loaded futures rows={len(history)} symbols={history['symbol'].nunique()} "
        f"dates={history['trade_date'].min()}..{history['trade_date'].max()} nifty_days={len(nifty_dates)} "
        f"suspect_events_filtered={suspect_event_count}",
        flush=True,
    )

    plan_reports: list[dict[str, Any]] = []
    for plan in PLANS:
        started = time.time()
        res = run_rsi_cross_plan(
            history, config=plan, capital_rules=rules,
            nifty_dates=nifty_dates, nifty_flags=nifty_flags, symbols=symbols,
            suspect_dates_by_symbol=suspect_events,
        )
        m = res["metrics"]
        cap = res["capital"]
        periods: dict[str, Any] = {}
        for label, start, end in SUBPERIODS:
            subset = [t for t in res["trades"] if start <= str(t.get("entry_date") or "") <= end]
            if not subset:
                continue
            period_cap = simulate_seed_capital(subset, rules)
            periods[label] = {
                "metrics": _summarize_trades(subset),
                "capital": {k: v for k, v in period_cap.items() if k != "trades"},
            }
        report = {
            "plan": plan.name,
            "timeframe": plan.timeframe,
            "config": res["config"],
            "metrics": m,
            "capital": cap,
            "skipped_suspect_trades": res.get("skipped_suspect_trades", 0),
            "periods": periods,
        }
        if args.save_trades:
            report["trades"] = res["trades"]
        plan_reports.append(report)
        print(
            f"[{_now_ist()}] {plan.name} ({plan.timeframe}): trades={m.get('trades')} "
            f"win%={m.get('win_rate_pct')} gross_win%={m.get('gross_win_rate_pct')} "
            f"avgNet%={m.get('avg_net_return_pct')} totalR={m.get('total_r')} "
            f"expR={m.get('expectancy_r')} PF={m.get('profit_factor')} DD_R={m.get('max_drawdown_r')} "
            f"| capital taken={cap.get('taken')} skipped={cap.get('skipped')} "
            f"netPnL=Rs{cap.get('net_pnl_inr')} ret%={cap.get('return_pct')} DD%={cap.get('max_drawdown_pct')} "
            f"({round(time.time() - started, 1)}s)",
            flush=True,
        )

    payload = {
        "contract_version": "rsi-cross-dry-run-1.0",
        "generated_at": _now_ist(),
        "paper_only": True,
        "uncalibrated": True,
        "data": {
            "source": str(db_path or "data/rsi_cross/rsi_cross.duckdb") + " futures_bars",
            "rows": int(len(history)),
            "symbols": int(history["symbol"].nunique()),
            "start": str(history["trade_date"].min()),
            "end": str(history["trade_date"].max()),
            "timeframes": ["1D", "1W", "1M", "1W+1D"],
            "suspect_events_filtered": suspect_event_count,
            "suspect_policy": "exclude trade windows within -120d..+15d of builder suspect-drop events",
        },
        "seed_capital_rules": asdict(rules),
        "plans": plan_reports,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(out_path)
    print(f"saved {out_path} total={round(time.time() - t0, 1)}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
