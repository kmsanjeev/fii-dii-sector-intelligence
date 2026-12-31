"""Scenario 2 dry-run across timeframes: previous-bar RSI crossover + current-bar
breakout of previous high/low +/- 0.5%, stop at SMA14.

Timeframes: 1W, 1D, 1M on the 10-year RSI Cross futures DB.
Directions: LONG, SHORT, BOTH.
Stop interpretations: price_sma (weekly/period price SMA14 at signal bar) and
rsi_sma (exit on opposite RSI/SMA14 cross at close). Research-only; results
logged to data/execution/rsi_breakout_scenario2_multi_tf_10y.json.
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
from engines.backtest.rsi_cross_breakout_strategy import (  # noqa: E402
    RsiBreakoutConfig,
    run_rsi_breakout_plan,
)

DB_PATH = ROOT / "data" / "rsi_cross" / "rsi_cross_10y.duckdb"
OUT_PATH = ROOT / "data" / "execution" / "rsi_breakout_scenario2_multi_tf_10y.json"
PERIODS = [
    ("2017_2021", "2017-01-01", "2021-12-31"),
    ("2022_2024", "2022-01-01", "2024-12-31"),
    ("2025_2026", "2025-01-01", "2026-12-31"),
]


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
    specs: list[dict[str, Any]] = []
    for stop_mode in ["price_sma", "rsi_sma"]:
        for tf in ["1W", "1D", "1M"]:
            for direction in ["LONG", "SHORT", "BOTH"]:
                specs.append({
                    "variant": f"{stop_mode}_{tf.lower()}_{direction.lower()}",
                    "stop_mode": stop_mode, "timeframe": tf, "direction": direction,
                })
    print(f"[{_now()}] loaded rows={len(history)} symbols={history['symbol'].nunique()} variants={len(specs)}", flush=True)
    reports: list[dict[str, Any]] = []
    for spec in specs:
        name = spec["variant"]
        started = time.time()
        cfg = RsiBreakoutConfig(
            name=name, timeframe=spec["timeframe"], rsi_len=14, ma_len=14,
            breakout_buffer_pct=0.5, stop_mode=spec["stop_mode"],
            stop_sma_bars=14, stop_atr=2.0, max_hold_bars=12,
            direction=spec["direction"], slippage_bps=3.0, fee_bps=5.0,
        )
        res = run_rsi_breakout_plan(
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
            f"capTaken={c.get('taken')} capRet%={c.get('return_pct')} capDD%={c.get('max_drawdown_pct')} | "
            f"17-21={periods.get('2017_2021', {}).get('exp_r')} 22-24={periods.get('2022_2024', {}).get('exp_r')} "
            f"25-26={periods.get('2025_2026', {}).get('exp_r')} ({round(time.time() - started, 1)}s)",
            flush=True,
        )
    payload = {
        "contract_version": "rsi-breakout-scenario2-multi-tf-1.0",
        "generated_at": _now(), "db_path": str(DB_PATH), "rules": asdict(rules),
        "scenario": "previous closed bar RSI(14) cross above/below SMA(14 of RSI); current bar breaks previous high+0.5% (long) / low-0.5% (short); entry at trigger/open; SL at SMA14; max hold 12 bars",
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
