"""Run the Rs 10L portfolio walk-forward validation for the weekly RSI big-move rule."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import duckdb
import pandas as pd

from engines.backtest.weekly_rsi_portfolio import (
    ANALYSIS_START, CAPITAL, OOS_START, TRAIN_END, compute_metrics, load_weekly_symbols, simulate,
)
from engines.common import config as cfg
from engines.rsi_cross.indicators import Bar, resample_daily_bars

OUT = Path("data/execution/weekly_rsi_portfolio_validation")


def nifty_weekly() -> pd.Series:
    p = Path(cfg.RSI_CROSS_DIR) / "data_daily" / "NIFTY.csv"
    if not p.exists():
        return pd.Series(dtype=float)
    df = pd.read_csv(p)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    bars = [Bar(r.date, float(r.open), float(r.high), float(r.low), float(r.close), float(r.volume or 0))
            for r in df.itertuples(index=False) if r.date >= pd.Timestamp(ANALYSIS_START).date()]
    w = resample_daily_bars(bars, "1W")
    return pd.Series([b.close for b in w], index=pd.to_datetime([b.date for b in w]), name="NIFTY")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(cfg.RSI_CROSS_DB), read_only=True)
    symbols = [r[0] for r in con.execute("SELECT symbol FROM universe WHERE is_active ORDER BY symbol").fetchall()]
    con.close()
    weekly = load_weekly_symbols(symbols, Path(cfg.STOCK_HISTORY_CACHE))
    print(f"loaded weekly history for {len(weekly)}/{len(symbols)} active F&O symbols", flush=True)
    res = simulate(weekly)
    eq = res.equity
    trades = res.trades
    full = compute_metrics(eq, trades)
    train = compute_metrics(eq, trades, start=str(ANALYSIS_START), end=TRAIN_END)
    oos = compute_metrics(eq, trades, start=OOS_START, end=str(eq.index[-1].date()))
    nq = nifty_weekly()
    bench = {}
    for name, (s, e) in {"full": (str(ANALYSIS_START), str(eq.index[-1].date())),
                         "train": (str(ANALYSIS_START), TRAIN_END), "oos": (OOS_START, str(eq.index[-1].date()))}.items():
        sub = nq.loc[s:e]
        if len(sub) > 1:
            bench[name] = {"total_return_pct": round((sub.iloc[-1] / sub.iloc[0] - 1) * 100, 2),
                           "cagr_pct": round(((sub.iloc[-1] / sub.iloc[0]) ** (1 / max((sub.index[-1] - sub.index[0]).days / 365.25, 0.01)) - 1) * 100, 2)}
    summary = {
        "contract_version": "weekly-rsi-portfolio-validation-1.0",
        "universe": {"symbols_requested": len(symbols), "symbols_loaded": len(weekly)},
        "rules": {"capital": CAPITAL, "risk_per_trade": 0.005, "max_positions": 3, "max_open_risk": 0.015,
                  "max_notional_pct": 0.20, "cost_per_side": 0.00055, "execution": "next_week_open"},
        "period": {"start": str(eq.index[0].date()), "end": str(eq.index[-1].date()), "train_end": TRAIN_END, "oos_start": OOS_START},
        "metrics": {"full": full, "train_2016_2021": train, "oos_2022_2026": oos},
        "nifty_benchmark": bench,
        "verdict": "PASS_RESEARCH_CANDIDATE" if (
            (full.get("cagr_pct") or -999) >= 12.0 and (full.get("profit_factor") or 0) > 1.0
            and (oos.get("total_return_pct") or -999) > 0 and (oos.get("profit_factor") or 0) > 1.0
            and (oos.get("cagr_pct") or -999) >= 8.0
        ) else "FAIL",
    }
    eq.to_csv(OUT / "equity_curve.csv", header=["equity"])
    trades.to_csv(OUT / "trades.csv", index=False)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary["metrics"], indent=2))
    print("NIFTY benchmark:", bench)
    print("VERDICT:", summary["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
