"""Scenario 3 weekly dry run on 10 random F&O stocks for the past 1 year.

Deterministic random sample (seed 20261230) from active RSI Cross universe.
Scenario: previous weekly candle RSI(14) cross of SMA(14 of RSI); current
weekly candle breaks previous high +2% (long) / low -2% (short); SL at SMA14;
max hold 12 weeks; costs; suspect-event filter. Logs per-stock metrics and
trades to data/execution/scenario3_random10_last1y.json.
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402

from engines.backtest.intraday_store import IST  # noqa: E402
from engines.backtest.rsi_cross_breakout_strategy import RsiBreakoutConfig, run_rsi_breakout_plan  # noqa: E402
from engines.backtest.rsi_cross_strategy import (  # noqa: E402
    SeedCapitalRules,
    _summarize_trades,
    load_futures_history,
    load_suspect_events,
)

DB = Path("data/rsi_cross/rsi_cross_10y.duckdb")
OUT = Path("data/execution/scenario3_random10_last1y.json")
START = "2025-12-29"
END = "2026-12-28"


def main() -> int:
    con = duckdb.connect(str(DB), read_only=True)
    active = [r[0] for r in con.execute("SELECT symbol FROM universe WHERE is_active ORDER BY symbol").fetchall()]
    con.close()
    picks = sorted(random.Random(20261230).sample(active, 10))
    history = load_futures_history(DB)
    suspects = load_suspect_events(DB)
    rules = SeedCapitalRules(
        capital_inr=1_000_000.0, risk_per_trade_pct=0.5, max_open_positions=3,
        max_open_risk_pct=1.5, max_position_notional_pct=20.0,
        entry_ranking="risk_pct_asc", short_margin_pct=20.0,
    )
    hist = history[
        history["symbol"].isin(picks) & (history["trade_date"] >= date(2024, 6, 1))
    ].copy()
    reports: dict[str, Any] = {}
    for stop_mode in ["price_sma", "rsi_sma"]:
        stocks: list[dict[str, Any]] = []
        all_trades: list[dict[str, Any]] = []
        for sym in picks:
            cfg = RsiBreakoutConfig(
                name=f"s3_{stop_mode}_{sym}", timeframe="1W", breakout_buffer_pct=2.0,
                stop_mode=stop_mode, stop_sma_bars=14, stop_atr=2.0, max_hold_bars=12,
                direction="BOTH", slippage_bps=3.0, fee_bps=5.0,
            )
            res = run_rsi_breakout_plan(
                hist, config=cfg, capital_rules=rules, symbols=[sym],
                suspect_dates_by_symbol=suspects,
            )
            trades = [t for t in res["trades"] if START <= t["entry_date"] <= END]
            m = _summarize_trades(trades)
            stocks.append({
                "symbol": sym,
                "trades": m.get("trades"),
                "wins": m.get("wins"),
                "losses": m.get("losses"),
                "win_rate_pct": m.get("win_rate_pct"),
                "profit_factor": m.get("profit_factor"),
                "expectancy_r": m.get("expectancy_r"),
                "total_r": m.get("total_r"),
                "avg_net_return_pct": m.get("avg_net_return_pct"),
                "median_net_return_pct": m.get("median_net_return_pct"),
                "max_drawdown_r": m.get("max_drawdown_r"),
            })
            all_trades.extend(trades)
        summary = _summarize_trades(all_trades)
        reports[stop_mode] = {
            "stocks": stocks,
            "total": summary,
            "trades": all_trades,
        }
        print(f"=== {stop_mode} total: {summary}")
    payload = {
        "contract_version": "scenario3-random10-1y-1.0",
        "generated_at": datetime.now(IST).strftime("%d %b %Y, %H:%M:%S IST"),
        "selection": {"method": "random.sample(active_universe, 10)", "seed": 20261230, "symbols": picks},
        "period": {"start": START, "end": END, "data_latest": str(history["trade_date"].max())},
        "scenario": {
            "timeframe": "1W", "buffer_pct": 2.0,
            "entry": "previous close RSI cross + current weekly close breaks prev high +2% (long) / prev low -2% (short); entry at trigger/open",
            "stop": "price SMA14 at signal bar (price_sma) or opposite RSI/SMA14 cross close (rsi_sma)",
            "max_hold_bars": 12, "costs": "3 bps slippage/side + 5 bps round-trip fee",
            "rules": rules.__dict__,
        },
        "reports": reports,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(OUT)
    print("saved", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
