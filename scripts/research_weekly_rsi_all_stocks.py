"""Confirm the weekly RSI big-move rule across all active NSE cash stocks.

Universe: equity_master active EQ/BE/BZ minus ETF registry, 2,652 symbols with
stock_history. Parallel workers build weekly bars, indicators and simulate four
variants:
  base_cross, confirm2_trend50, confirm2_trend50_exit2,
  confirm2_trend50_sma20exit (champion).
Outputs full/train/OOS, yearly stats, bootstrap confidence interval, F&O vs
non-F&O split, and outlier robustness to
data/execution/weekly_rsi_big_moves_all_stocks.json.
"""
from __future__ import annotations

import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import duckdb
import numpy as np
import pandas as pd

from engines.common import config as cfg
from engines.backtest.rsi_cross_strategy import _adx_values
from engines.rsi_cross.indicators import Bar, compute_indicators, resample_daily_bars

STOCK_HISTORY = Path(cfg.STOCK_HISTORY_CACHE)
OUT = Path("data/execution/weekly_rsi_big_moves_all_stocks.json")
ANALYSIS_START = date(2016, 1, 1)
ANALYSIS_END = date(2026, 12, 24)
COST_PCT = 0.11
VARIANTS = {
    "base_cross": {"confirm_weeks": 1, "trend_sma": False, "exit_mode": "opposite_cross", "reverse": True},
    "confirm2_trend50": {"confirm_weeks": 2, "trend_sma": True, "exit_mode": "opposite_cross", "reverse": False},
    "confirm2_trend50_exit2": {"confirm_weeks": 2, "trend_sma": True, "exit_mode": "confirm2", "reverse": False},
    "confirm2_trend50_sma20exit": {"confirm_weeks": 2, "trend_sma": True, "exit_mode": "sma20_close", "reverse": False},
}


def _month_key(d: str) -> str:
    return d[:7]


def _exit_trade(w, ind, entry_idx, direction, exit_mode, sma20):
    for j in range(entry_idx + 1, len(w)):
        if exit_mode == "opposite_cross":
            if (direction == "LONG" and ind[j].cross_dn) or (direction == "SHORT" and ind[j].cross_up):
                return j, w[j].close
        elif exit_mode == "confirm2":
            ok = 0
            for k in (j - 1, j):
                if k <= entry_idx:
                    continue
                r, m = ind[k].rsi, ind[k].rsi_ma
                if r is None or m is None:
                    continue
                if (direction == "LONG" and r < m) or (direction == "SHORT" and r > m):
                    ok += 1
            if ok == 2:
                return j, w[j].close
        elif exit_mode == "sma20_close":
            s = sma20[j]
            if s is not None and math.isfinite(s):
                if (direction == "LONG" and w[j].close < s) or (direction == "SHORT" and w[j].close > s):
                    return j, w[j].close
        if j - entry_idx >= 104:
            return j, w[j].close
    return len(w) - 1, w[-1].close


def simulate_symbol(sym: str) -> dict[str, list[dict[str, Any]]]:
    p = STOCK_HISTORY / f"{sym}.parquet"
    if not p.exists():
        return {}
    try:
        df = pd.read_parquet(p, columns=["date", "open", "high", "low", "close", "volume"])
    except Exception:
        return {}
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    df = df.dropna(subset=["date"]).sort_values("date")
    if len(df) < 120:
        return {}
    bars = [Bar(r.date, float(r.open), float(r.high), float(r.low), float(r.close), float(r.volume or 0.0))
            for r in df.itertuples(index=False) if r.date >= date(2013, 1, 1)]
    if len(bars) < 100:
        return {}
    w = resample_daily_bars(bars, "1W")
    if len(w) < 80:
        return {}
    ind = compute_indicators(w, 14, 14)
    closes = pd.Series([b.close for b in w], dtype=float)
    sma20 = closes.rolling(20, min_periods=20).mean().tolist()
    sma50 = closes.rolling(50, min_periods=50).mean().tolist()
    out: dict[str, list[dict[str, Any]]] = {k: [] for k in VARIANTS}
    for vname, v in VARIANTS.items():
        n = len(w)
        i = 1
        while i < n - 1:
            sig_dir = "LONG" if ind[i].cross_up else ("SHORT" if ind[i].cross_dn else None)
            if sig_dir is None or not (ANALYSIS_START <= w[i].date <= ANALYSIS_END):
                i += 1
                continue
            k = v["confirm_weeks"]
            if i + k - 1 >= n - 1:
                i += 1
                continue
            ok = True
            for t in range(i, i + k):
                r, m = ind[t].rsi, ind[t].rsi_ma
                if r is None or m is None or (sig_dir == "LONG" and not r > m) or (sig_dir == "SHORT" and not r < m):
                    ok = False
                    break
            if not ok:
                i += 1
                continue
            entry_idx = i + k - 1
            if v["trend_sma"]:
                sma = sma50[entry_idx]
                if sma is None or not math.isfinite(sma):
                    i += 1
                    continue
                if (sig_dir == "LONG" and not w[entry_idx].close > sma) or (sig_dir == "SHORT" and not w[entry_idx].close < sma):
                    i += 1
                    continue
            entry_raw = w[entry_idx].close
            sign = 1 if sig_dir == "LONG" else -1
            exit_idx, exit_raw = _exit_trade(w, ind, entry_idx, sig_dir, v["exit_mode"], sma20)
            if exit_idx <= entry_idx:
                i = entry_idx + 1
                continue
            gross = (exit_raw - entry_raw) * sign / entry_raw * 100.0
            net = gross - COST_PCT
            hi = w[entry_idx + 1: min(n, entry_idx + 27)]
            if hi:
                mfe = (max(b.high for b in hi) - entry_raw) / entry_raw * 100.0 if sign > 0 else (entry_raw - min(b.low for b in hi)) / entry_raw * 100.0
            else:
                mfe = 0.0
            big = mfe >= 15.0
            out[vname].append({
                "symbol": sym, "direction": sig_dir, "entry_date": str(w[entry_idx].date),
                "exit_date": str(w[exit_idx].date), "entry": round(entry_raw, 2), "exit": round(exit_raw, 2),
                "net_return_pct": round(net, 3), "holding_weeks": int(exit_idx - entry_idx),
                "mfe_pct": round(mfe, 2), "big_move": bool(big),
                "capture_ratio_pct": round(net / mfe * 100.0, 1) if big and mfe > 0 else None,
            })
            i = exit_idx if (v["reverse"] and not v["trend_sma"] and v["exit_mode"] == "opposite_cross") else exit_idx + 1
    return out


def _worker(symbols: list[str]) -> dict[str, list[dict[str, Any]]]:
    merged: dict[str, list[dict[str, Any]]] = {k: [] for k in VARIANTS}
    for s in symbols:
        r = simulate_symbol(s)
        for k in VARIANTS:
            merged[k].extend(r.get(k, []))
    return merged


def summarize(trades: list[dict[str, Any]], **filters: Any) -> dict[str, Any]:
    if "start" in filters and filters["start"]:
        trades = [t for t in trades if filters["start"] <= t["entry_date"] <= filters.get("end", "9999")]
    if "subset" in filters:
        wanted = filters["subset"]
        trades = [t for t in trades if t["symbol"] in wanted]
    if not trades:
        return {"trades": 0}
    rets = [t["net_return_pct"] for t in trades]
    wins = [x for x in rets if x > 0]
    losses = [x for x in rets if x < 0]
    big = [t for t in trades if t["big_move"]]
    big_net = [t["net_return_pct"] for t in big]
    big_cap = [t["capture_ratio_pct"] for t in big if t["capture_ratio_pct"] is not None]
    return {
        "trades": len(trades),
        "win_rate_pct": round(len(wins) / len(trades) * 100.0, 2),
        "avg_net_return_pct": round(sum(rets) / len(rets), 3),
        "median_net_return_pct": round(float(np.median(rets)), 3),
        "profit_factor": round(sum(wins) / abs(sum(losses)), 2) if losses else None,
        "total_sum_return_pct": round(sum(rets), 2),
        "big_move_trades": len(big),
        "big_move_rate_pct": round(len(big) / len(trades) * 100.0, 2),
        "big_move_avg_net_pct": round(sum(big_net) / len(big_net), 2) if big_net else None,
        "big_move_avg_capture_pct": round(sum(big_cap) / len(big_cap), 1) if big_cap else None,
        "avg_holding_weeks": round(sum(t["holding_weeks"] for t in trades) / len(trades), 1),
    }


def main() -> int:
    t0 = time.time()
    em = pd.read_csv("data/NSE/equity_master/equity_master.csv")
    etf = pd.read_csv("data/reference/etf_instruments.csv")
    ex = set(etf["SYMBOL"].astype(str).str.upper())
    symbols = [s for s in em["SYMBOL"].astype(str).str.upper().tolist() if s not in ex and (STOCK_HISTORY / f"{s}.parquet").exists()]
    symbols = sorted(set(symbols))
    con = duckdb.connect(str(cfg.RSI_CROSS_DB), read_only=True)
    fo = {r[0] for r in con.execute("SELECT symbol FROM universe WHERE is_active").fetchall()}
    con.close()
    print(f"universe={len(symbols)} symbols (F&O={len(set(symbols)&fo)}, non-F&O={len(set(symbols)-fo)})", flush=True)
    n_workers = 6
    chunks = [symbols[i::n_workers] for i in range(n_workers)]
    merged: dict[str, list[dict[str, Any]]] = {k: [] for k in VARIANTS}
    # ProcessPool on Windows requires picklable top-level funcs; fallback sequential on error
    try:
        with ProcessPoolExecutor(max_workers=n_workers) as pool:
            for idx, part in enumerate(pool.map(_worker, chunks)):
                for k in VARIANTS:
                    merged[k].extend(part.get(k, []))
                print(f"worker chunk {idx+1}/{n_workers} done at {round(time.time()-t0,1)}s", flush=True)
    except Exception as exc:  # noqa: BLE001
        print("parallel failed, sequential fallback:", exc, flush=True)
        merged = _worker(symbols)
    results: dict[str, Any] = {}
    rng = np.random.default_rng(20261230)
    for vname in VARIANTS:
        trades = merged[vname]
        rets = np.array([t["net_return_pct"] for t in trades], dtype=float)
        # bootstrap 95% CI for mean net return per trade
        boot = []
        if len(rets):
            for _ in range(2000):
                sample = rets[rng.integers(0, len(rets), len(rets))]
                boot.append(float(sample.mean()))
        years: dict[str, Any] = {}
        for y in range(2016, 2027):
            sub = [t for t in trades if t["entry_date"].startswith(str(y))]
            if sub:
                m = summarize(sub)
                years[str(y)] = {k: m.get(k) for k in ("trades", "win_rate_pct", "avg_net_return_pct", "profit_factor", "total_sum_return_pct")}
        # symbol-level aggregate for champion
        sym_stats = {}
        for sym in {t["symbol"] for t in trades}:
            sub = [t for t in trades if t["symbol"] == sym]
            sym_stats[sym] = sum(t["net_return_pct"] for t in sub)
        sorted_vals = sorted(sym_stats.values())
        trimmed_rets = sorted(t["net_return_pct"] for t in trades)[int(len(trades) * 0.01): max(1, int(len(trades) * 0.99) - 1)]
        results[vname] = {
            "all": summarize(trades),
            "train_2016_2021": summarize(trades, start="2016-01-01", end="2021-12-31"),
            "oos_2022_2026": summarize(trades, start="2022-01-01", end="2026-12-31"),
            "fno_subset": summarize(trades, subset=fo),
            "non_fno_subset": summarize(trades, subset=set(symbols) - fo),
            "bootstrap_mean_ci95_pct": [round(float(np.percentile(boot, 2.5)), 3), round(float(np.percentile(boot, 97.5)), 3)] if boot else None,
            "symbols_traded": len(sym_stats),
            "pct_symbols_positive": round(sum(1 for v in sym_stats.values() if v > 0) / len(sym_stats) * 100.0, 1) if sym_stats else None,
            "median_symbol_sum_pct": round(sorted_vals[len(sorted_vals)//2], 2) if sorted_vals else None,
            "trimmed_1pct_avg_net_pct": round(sum(trimmed_rets) / len(trimmed_rets), 3) if trimmed_rets else None,
            "yearly": years,
        }
        a = results[vname]["all"]
        print(f"== {vname}: {a}", flush=True)
        print(f"   train={results[vname]['train_2016_2021']}", flush=True)
        print(f"   oos={results[vname]['oos_2022_2026']}", flush=True)
        print(f"   CI95={results[vname]['bootstrap_mean_ci95_pct']} pos_syms%={results[vname]['pct_symbols_positive']} median_sym%={results[vname]['median_symbol_sum_pct']} trimmed_avg%={results[vname]['trimmed_1pct_avg_net_pct']}", flush=True)
        print(f"   years={ {y: (v['trades'], v['avg_net_return_pct'], v['profit_factor']) for y, v in years.items()} }", flush=True)
    payload = {
        "contract_version": "weekly-rsi-big-moves-all-stocks-1.0",
        "universe": {"symbols_loaded": len(symbols), "fno_symbols": len(set(symbols) & fo), "non_fno_symbols": len(set(symbols) - fo), "source": "equity_master active minus ETF registry + stock_history parquet"},
        "period": {"start": "2016-01-01", "end": "2026-12-24"},
        "cost_pct_per_trade": COST_PCT,
        "results": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(OUT)
    print(f"saved {OUT} total={round(time.time()-t0,1)}s")
    return 0


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    raise SystemExit(main())
