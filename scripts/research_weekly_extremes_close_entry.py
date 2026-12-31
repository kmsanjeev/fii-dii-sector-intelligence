"""Recompute 52W extreme + weekly RSI cross with entry at signal-week close.

Compares two interpretations of "SL at SMA14":
1) price_sma14: initial stop = weekly SMA(14) of price close at signal bar.
2) rsi_sma14: exit when weekly RSI crosses back below/above its SMA(14)
   (opposite cross at weekly close); 2*ATR used only as sizing risk-reference.
Entry = weekly close of the RSI cross bar. Research-only; logs to
data/execution/weekly_52w_extremes_close_entry_10y.json.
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
    SeedCapitalRules,
    _summarize_trades,
    load_futures_history,
    load_suspect_events,
    simulate_seed_capital,
)
from engines.backtest.weekly_extremes_strategy import (  # noqa: E402
    WeeklyExtremeConfig,
    run_weekly_extremes_plan,
)

DB_PATH = ROOT / "data" / "rsi_cross" / "rsi_cross_10y.duckdb"
OUT_PATH = ROOT / "data" / "execution" / "weekly_52w_extremes_close_entry_10y.json"
PERIODS = [
    ("2017_2021", "2017-01-01", "2021-12-31"),
    ("2022_2024", "2022-01-01", "2024-12-31"),
    ("2025_2026", "2025-01-01", "2026-12-31"),
]
LAGS = [0, 1, 2, 4, 8, 12, 26, 52]
MODES = ["price_sma14", "rsi_sma14"]


def _now() -> str:
    return datetime.now(IST).strftime("%d %b %Y, %H:%M:%S IST")


def main() -> int:
    t0 = time.time()
    history = load_futures_history(DB_PATH)
    suspects = load_suspect_events(DB_PATH)
    rules = SeedCapitalRules(
        capital_inr=1_000_000.0, risk_per_trade_pct=0.5, max_open_positions=3,
        max_open_risk_pct=1.5, max_position_notional_pct=20.0,
        entry_ranking="risk_pct_asc", short_margin_pct=20.0,
    )
    variants: list[dict[str, Any]] = []
    for mode in MODES:
        for lag in LAGS:
            for direction in ["LONG", "SHORT", "BOTH"]:
                variants.append({
                    "variant": f"{mode}_lag{lag}_{direction.lower()}",
                    "stop_mode": "sma" if mode == "price_sma14" else "rsi_sma",
                    "extreme_mode": "proximity", "proximity_pct": 3.0,
                    "extreme_lag_weeks": lag, "direction": direction,
                })
    print(f"[{_now()}] loaded rows={len(history)} symbols={history['symbol'].nunique()} variants={len(variants)}", flush=True)
    reports: list[dict[str, Any]] = []
    for spec in variants:
        name = spec["variant"]
        started = time.time()
        cfg = WeeklyExtremeConfig(
            name=name, timeframe="1W", lookback_weeks=52, max_hold_bars=12,
            entry_timing="signal_close", stop_mode=spec["stop_mode"], stop_sma_bars=14,
            stop_atr=2.0, direction=spec["direction"], extreme_mode="proximity",
            proximity_pct=3.0, require_rsi_cross=True, extreme_lag_weeks=spec["extreme_lag_weeks"],
        )
        res = run_weekly_extremes_plan(
            history, config=cfg, capital_rules=rules, suspect_dates_by_symbol=suspects,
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
        reports.append({
            "variant": name, "spec": spec, "config": asdict(cfg),
            "metrics": m, "capital": {k: v for k, v in c.items() if k not in ("trades", "rules")},
            "periods": periods, "skipped_suspect_trades": res.get("skipped_suspect_trades", 0),
            "latency_s": round(time.time() - started, 1),
        })
        print(
            f"[{_now()}] {name}: trades={m.get('trades')} win%={m.get('win_rate_pct')} "
            f"PF={m.get('profit_factor')} expR={m.get('expectancy_r')} totalR={m.get('total_r')} "
            f"capRet%={c.get('return_pct')} capDD%={c.get('max_drawdown_pct')} | "
            f"17-21={periods.get('2017_2021', {}).get('exp_r')} 22-24={periods.get('2022_2024', {}).get('exp_r')} "
            f"25-26={periods.get('2025_2026', {}).get('exp_r')} ({round(time.time() - started, 1)}s)",
            flush=True,
        )
    payload = {
        "contract_version": "weekly-52w-extremes-close-entry-1.0",
        "generated_at": _now(), "db_path": str(DB_PATH), "rules": asdict(rules),
        "entry_rule": "entry at weekly close of RSI crossover bar",
        "stop_interpretations": {
            "price_sma14": "initial stop = weekly SMA(14) of price close at signal bar",
            "rsi_sma14": "exit when weekly RSI crosses back below/above SMA(14 of RSI) at weekly close; 2ATR sizing reference",
        },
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
