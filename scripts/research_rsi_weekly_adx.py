"""Research ADX(14) > 20 checkpoint with weekly RSI(14) crossover SMA(14).

Usage:
    py -3.11 -B scripts/research_rsi_weekly_adx.py

Research-only dry run on the 10-year RSI Cross DuckDB. Saves full return
summaries (including sub-periods) to data/execution/rsi_weekly_adx_10y.json.
"""

from __future__ import annotations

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

from engines.backtest.intraday_store import IST  # noqa: E402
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

DB_PATH = ROOT / "data" / "rsi_cross" / "rsi_cross_10y.duckdb"
OUT_PATH = ROOT / "data" / "execution" / "rsi_weekly_adx_10y.json"
PERIODS = [
    ("2017_2021", "2017-01-01", "2021-12-31"),
    ("2022_2024", "2022-01-01", "2024-12-31"),
    ("2025_2026", "2025-01-01", "2026-12-31"),
]
VARIANTS: list[tuple[str, dict[str, Any]]] = [
    ("baseline_rsi_cross", {}),
    ("adx_gt_20", {"min_adx": 20.0}),
    ("adx_gt_20_rsi_lt_65", {"min_adx": 20.0, "max_entry_rsi": 65.0}),
    ("adx_gt_20_sma50", {"min_adx": 20.0, "require_sma_bars": 50}),
    ("adx_gt_20_sma50_rsi_lt_65", {"min_adx": 20.0, "require_sma_bars": 50, "max_entry_rsi": 65.0}),
    ("adx_gt_25_sma50_rsi_lt_65", {"min_adx": 25.0, "require_sma_bars": 50, "max_entry_rsi": 65.0}),
    ("adx_gt_20_sma50_hold16", {"min_adx": 20.0, "require_sma_bars": 50, "max_hold_bars": 16}),
]


def _now() -> str:
    return datetime.now(IST).strftime("%d %b %Y, %H:%M:%S IST")


def main() -> int:
    t0 = time.time()
    history = load_futures_history(DB_PATH)
    nifty_dates, nifty_flags = load_nifty_regime(DB_PATH)
    suspects = load_suspect_events(DB_PATH)
    rules = SeedCapitalRules(
        capital_inr=1_000_000.0, risk_per_trade_pct=0.5,
        max_open_positions=3, max_open_risk_pct=1.5,
        max_position_notional_pct=20.0, entry_ranking="rsi_gap_desc",
    )
    print(f"[{_now()}] loaded rows={len(history)} symbols={history['symbol'].nunique()}", flush=True)
    reports: list[dict[str, Any]] = []
    for name, overrides in VARIANTS:
        started = time.time()
        kwargs: dict[str, Any] = {"name": name, "timeframe": "1W", "max_hold_bars": 12, "stop_atr": 2.0}
        kwargs.update(overrides)
        cfg = RsiCrossPlanConfig(**kwargs)
        res = run_rsi_cross_plan(
            history, config=cfg, capital_rules=rules,
            nifty_dates=nifty_dates, nifty_flags=nifty_flags,
            suspect_dates_by_symbol=suspects,
        )
        m = res["metrics"]
        c = res["capital"]
        periods: dict[str, Any] = {}
        for label, start, end in PERIODS:
            subset = [t for t in res["trades"] if start <= str(t.get("entry_date") or "") <= end]
            if not subset:
                continue
            cap = simulate_seed_capital(subset, rules)
            pm = _summarize_trades(subset)
            periods[label] = {
                "trades": pm.get("trades"), "win_pct": pm.get("win_rate_pct"),
                "pf": pm.get("profit_factor"), "exp_r": pm.get("expectancy_r"),
                "total_r": pm.get("total_r"), "cap_taken": cap.get("taken"),
                "cap_ret_pct": cap.get("return_pct"), "cap_dd_pct": cap.get("max_drawdown_pct"),
            }
        report = {
            "variant": name,
            "overrides": overrides,
            "config": asdict(cfg),
            "metrics": m,
            "capital": {k: v for k, v in c.items() if k not in ("trades", "rules")},
            "periods": periods,
            "skipped_suspect_trades": res.get("skipped_suspect_trades", 0),
            "latency_s": round(time.time() - started, 1),
        }
        reports.append(report)
        print(
            f"[{_now()}] {name}: trades={m.get('trades')} win%={m.get('win_rate_pct')} "
            f"PF={m.get('profit_factor')} expR={m.get('expectancy_r')} totalR={m.get('total_r')} "
            f"avgNet%={m.get('avg_net_return_pct')} | cap taken={c.get('taken')} ret%={c.get('return_pct')} "
            f"DD%={c.get('max_drawdown_pct')} | 17-21={periods.get('2017_2021', {}).get('exp_r')} "
            f"22-24={periods.get('2022_2024', {}).get('exp_r')} 25-26={periods.get('2025_2026', {}).get('exp_r')} "
            f"({round(time.time() - started, 1)}s)",
            flush=True,
        )
    payload = {
        "contract_version": "rsi-weekly-adx-1.0",
        "generated_at": _now(),
        "db_path": str(DB_PATH),
        "rules": asdict(rules),
        "variants": reports,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(OUT_PATH)
    print(f"saved {OUT_PATH} total={round(time.time() - t0, 1)}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
