"""Adapted backtest of D:/Projects/rsi-cross/intraday_orb_replay.py on real NFO
futures 5-minute bars (data/intraday/futures_real, 218 symbols, 24 sessions
2026-11-25..2026-12-29).

Differences from the attached 1-minute script (forced by available data):
  * bars are 5-minute real futures bars (HDFC Sky) instead of 1-minute;
  * opening-range completeness guard is 6 five-minute bars (09:15-09:45)
    instead of 20 one-minute bars;
  * no 3-month holdout exists in 24 sessions: first 16 sessions are treated as
    development and last 8 sessions as a time-split holdout slice.
All other rules are preserved: 30-min OR break confirmed at 5m close beyond
range and VWAP, next-bar open entry, VWAP stop, 2R target, max 1-lot risk
Rs 3,000, max 2 trades/day, flat 15:00, 2 bps slippage/side + same charges
formula, actual F&O lot sizes.
"""
from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import duckdb
import numpy as np
import pandas as pd

from engines.common import config as cfg

MAX_RISK, MAX_TRADES_DAY, TARGET_R = 3000, 2, 2.0
SLIPPAGE = 0.0002
RANDOM_RUNS, SEED = 2000, 7
OPEN, RANGE_END, FLAT = 9 * 60 + 15, 9 * 60 + 45, 15 * 60
DATA_ROOT = Path("data/intraday/futures_real")
OUT = Path("data/execution/intraday_orb_replay_5m")


def charges(buy: float, sell: float) -> float:
    brokerage = 40.0
    exchange = 0.0000183 * (buy + sell)
    sebi = 0.000001 * (buy + sell)
    return (brokerage + exchange + sebi + 0.18 * (brokerage + exchange + sebi)
            + 0.0005 * sell + 0.00002 * buy)


def net_rupees(side: int, entry: float, exit_: float, lot: int) -> float:
    e, x = entry * (1 + side * SLIPPAGE), exit_ * (1 - side * SLIPPAGE)
    buy, sell = (e, x) if side > 0 else (x, e)
    return (sell - buy) * lot - charges(buy * lot, sell * lot)


def load_days(path: Path) -> dict[pd.Timestamp, dict[str, np.ndarray]]:
    d = pd.read_parquet(path, columns=["timestamp", "open", "high", "low", "close", "volume"])
    d["datetime"] = pd.to_datetime(d["timestamp"])
    d = d.drop_duplicates("datetime", keep="last").sort_values("datetime")
    d["minute"] = d.datetime.dt.hour * 60 + d.datetime.dt.minute
    d = d[(d.minute >= OPEN) & (d.minute < 15 * 60 + 30)]
    days: dict[pd.Timestamp, dict[str, np.ndarray]] = {}
    for day, g in d.groupby(d.datetime.dt.normalize()):
        a = {k: g[k].to_numpy(float) for k in ("open", "high", "low", "close", "volume")}
        a["minute"] = g.minute.to_numpy()
        days[day] = a
    return days


def exit_trade(a: dict[str, np.ndarray], i: int, side: int, stop: float, target: float) -> tuple[float, int, str]:
    for k in range(i, len(a["open"])):
        o, h, l, m = a["open"][k], a["high"][k], a["low"][k], a["minute"][k]
        if m >= FLAT:
            return o, int(m), "time"
        if (l <= stop) if side > 0 else (h >= stop):
            return (min(o, stop) if side > 0 else max(o, stop)), int(m), "stop"
        if (h >= target) if side > 0 else (l <= target):
            return target, int(m), "target"
    return float(a["close"][-1]), int(a["minute"][-1]), "data_end"


def find_signal(a: dict[str, np.ndarray], lot: int) -> dict[str, Any] | None:
    m = a["minute"]
    first = m < RANGE_END
    if first.sum() < 6 or a["volume"].sum() <= 0:
        return None
    hi, lo = a["high"][first].max(), a["low"][first].min()
    typical = (a["high"] + a["low"] + a["close"]) / 3
    cum_vol = np.cumsum(a["volume"])
    vwap = np.cumsum(typical * a["volume"]) / np.where(cum_vol == 0, np.nan, cum_vol)
    for start in range(RANGE_END, FLAT - 5, 5):
        idx = np.flatnonzero((m >= start) & (m < start + 5))
        if not len(idx):
            continue
        last = idx[-1]
        close, v = a["close"][last], vwap[last]
        if not np.isfinite(v):
            continue
        side = 1 if close > hi and close > v else -1 if close < lo and close < v else 0
        if not side:
            continue
        i = last + 1
        if i >= len(m) or m[i] >= FLAT:
            return None
        entry = a["open"][i]
        if side * (entry - v) <= 0:
            continue
        if -net_rupees(side, entry, v, lot) > MAX_RISK:
            continue
        return dict(i=int(i), minute=int(m[i]), side=side, entry=float(entry), stop=float(v),
                    target=float(entry + TARGET_R * (entry - v)), stop_pct=abs(entry - v) / entry)
    return None


def replay(data: dict[str, dict[pd.Timestamp, dict[str, np.ndarray]]], lots: dict[str, int],
           dates: list[pd.Timestamp]) -> pd.DataFrame:
    trades = []
    for day in dates:
        found = []
        for sym, days in data.items():
            if day in days:
                s = find_signal(days[day], lots[sym])
                if s:
                    found.append((s["minute"], sym, s))
        for _, sym, s in sorted(found, key=lambda x: x[:2])[:MAX_TRADES_DAY]:
            px, minute, reason = exit_trade(data[sym][day], s["i"], s["side"], s["stop"], s["target"])
            gross = (px - s["entry"]) * s["side"] * lots[sym]
            trades.append(dict(date=day.date(), symbol=sym, side=s["side"], entry_min=s["minute"],
                               entry=s["entry"], stop=s["stop"], target=s["target"], exit=px,
                               exit_min=int(minute), reason=reason, stop_pct=s["stop_pct"],
                               lot=lots[sym], gross=float(gross),
                               net=float(net_rupees(s["side"], s["entry"], px, lots[sym]))))
    return pd.DataFrame(trades)


def random_p(trades: pd.DataFrame, data: dict[str, Any], lots: dict[str, int], dates: list[pd.Timestamp]) -> float:
    rng = np.random.default_rng(SEED)
    pool = [(s, d) for s, days in data.items() for d in dates if d in days]
    actual, draws = [], np.zeros(RANDOM_RUNS)
    per_trade = 200
    for t in trades.itertuples():
        sample = []
        for _ in range(per_trade * 3):
            sym, day = pool[rng.integers(len(pool))]
            a = data[sym][day]
            i = int(np.searchsorted(a["minute"], t.entry_min))
            if i >= len(a["minute"]) or a["minute"][i] >= FLAT:
                continue
            entry = a["open"][i]
            risk = entry * t.stop_pct
            px, _, _ = exit_trade(a, i, t.side, entry - t.side * risk, entry + t.side * TARGET_R * risk)
            sample.append(net_rupees(t.side, entry, px, lots[sym]) / (risk * lots[sym]))
            if len(sample) == per_trade:
                break
        if not sample:
            continue
        draws += rng.choice(sample, RANDOM_RUNS)
        actual.append(t.net / (t.entry * t.stop_pct * lots[t.symbol]))
    if not actual:
        return 1.0
    return float((1 + (draws / len(actual) >= np.mean(actual)).sum()) / (1 + RANDOM_RUNS))


def summarise(trades: pd.DataFrame, p: float) -> dict[str, Any]:
    if trades.empty:
        return dict(trades=0, win_rate=0.0, net_total=0.0, net_per_trade=0.0, max_drawdown=0.0, p_vs_random=p)
    eq = trades.net.cumsum()
    wins = trades[trades.net > 0]
    losses = trades[trades.net <= 0]
    pf = float(wins.net.sum() / abs(losses.net.sum())) if len(losses) and losses.net.sum() < 0 else None
    return dict(trades=int(len(trades)), win_rate=float((trades.net > 0).mean()),
                net_total=float(eq.iloc[-1]), net_per_trade=float(trades.net.mean()),
                gross_total=float(trades.gross.sum()), profit_factor=pf,
                max_drawdown=float((eq - eq.cummax().clip(lower=0)).min()), p_vs_random=p,
                avg_win=float(wins.net.mean()) if len(wins) else 0.0,
                avg_loss=float(losses.net.mean()) if len(losses) else 0.0)


def main() -> int:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(cfg.RSI_CROSS_DB), read_only=True)
    lot_rows = con.execute("SELECT symbol, lot_size FROM universe WHERE is_active ORDER BY symbol").fetchall()
    con.close()
    lots = {str(s): int(round(float(l))) for s, l in lot_rows if l}
    data: dict[str, Any] = {}
    files = sorted(DATA_ROOT.glob("*/5m.parquet"))
    for p in files:
        sym = p.parent.name.upper()
        if sym not in lots:
            continue
        days = load_days(p)
        if days:
            data[sym] = days
    dates = sorted({d for days in data.values() for d in days})
    dev_dates = dates[:16]
    hold_dates = dates[16:]
    print(f"loaded {len(data)} symbols, {len(dates)} sessions {dates[0].date()}..{dates[-1].date()} in {time.time()-t0:.1f}s", flush=True)

    full = replay(data, lots, dates)
    dev = full[full["date"].astype(str) <= str(dev_dates[-1].date())].copy() if not full.empty else full.copy()
    hold = full[full["date"].astype(str) > str(dev_dates[-1].date())].copy() if not full.empty else full.copy()
    # recompute periods explicitly from signal replay (to preserve per-period max 2/day behavior)
    dev = replay(data, lots, dev_dates)
    hold = replay(data, lots, hold_dates)
    # full-period replay is the union of both periods; use that as full for consistency
    full = pd.concat([dev, hold], ignore_index=True) if len(dev) or len(hold) else full

    periods = {"development_16_sessions": (dev, dev_dates), "holdout_8_sessions": (hold, hold_dates), "full_24_sessions": (full, dates)}
    rows = []
    for name, (t, ds) in periods.items():
        p = random_p(t, data, lots, ds) if len(t) else 1.0
        s = summarise(t, p)
        s["period"] = name
        s["start"] = str(ds[0].date())
        s["end"] = str(ds[-1].date())
        rows.append(s)
        print(name, {k: round(v, 4) if isinstance(v, float) else v for k, v in s.items() if k in ("trades", "win_rate", "net_total", "net_per_trade", "gross_total", "profit_factor", "max_drawdown", "p_vs_random", "start", "end")}, flush=True)
        if len(t):
            t.assign(period=name).to_csv(OUT / f"trades_{name}.csv", index=False)
    summary = pd.DataFrame(rows)[["period", "start", "end", "trades", "win_rate", "net_total", "gross_total", "net_per_trade", "profit_factor", "max_drawdown", "p_vs_random", "avg_win", "avg_loss"]]
    summary.to_csv(OUT / "summary.csv", index=False)
    full.to_csv(OUT / "trades.csv", index=False)

    # per-symbol results on full period
    per_symbol = []
    for sym in sorted(data):
        ts = full[full.symbol == sym] if len(full) else pd.DataFrame()
        if len(ts):
            per_symbol.append(dict(symbol=sym, trades=len(ts), wins=int((ts.net > 0).sum()),
                                   win_rate=round(float((ts.net > 0).mean()), 3),
                                   net_total=round(float(ts.net.sum()), 2),
                                   gross_total=round(float(ts.gross.sum()), 2),
                                   reasons=";".join(f"{k}:{v}" for k, v in ts.reason.value_counts().items())))
    ps = pd.DataFrame(per_symbol).sort_values("net_total", ascending=False)
    ps.to_csv(OUT / "per_symbol.csv", index=False)
    print(f"symbols with trades: {len(ps)}/{len(data)}; total trades {len(full)}; elapsed {time.time()-t0:.1f}s", flush=True)

    # randomly pick one stock that traded, with transparent seed
    rng = random.Random(20261230)
    pool = sorted(ps.symbol.tolist())
    picked = rng.choice(pool) if pool else None
    print("random pick (seed=20261230) from symbols with trades:", picked, flush=True)
    payload = {"contract_version": "intraday-orb-5m-adapted-1.0", "source_script": "scripts/backtest_intraday_orb_replay_5m.py",
               "data": str(DATA_ROOT), "sessions": [str(d.date()) for d in dates], "universe": len(data),
               "dev_sessions": [str(d.date()) for d in dev_dates], "holdout_sessions": [str(d.date()) for d in hold_dates],
               "adaptation": "5m real futures bars; OR guard 6 bars; dev/holdout = 16/8 sessions (no 3-month holdout)",
               "summary": summary.to_dict(orient="records"), "random_pick": picked,
               "per_symbol_with_trades": len(pool)}
    (OUT / "summary.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(summary.round(3).to_string(index=False))
    print("top symbols:")
    print(ps.head(10).to_string(index=False))
    print("bottom symbols:")
    print(ps.tail(5).to_string(index=False))
    if picked:
        print("picked trades:")
        print(full[full.symbol == picked][["date", "symbol", "side", "entry_min", "entry", "stop", "target", "exit", "exit_min", "reason", "lot", "gross", "net"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
