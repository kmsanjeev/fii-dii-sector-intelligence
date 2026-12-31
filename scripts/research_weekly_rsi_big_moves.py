"""Deep research: capture big weekly moves after RSI(14) cross of SMA(14 of RSI).

Universe: active F&O cash symbols from RSI Cross, using adjusted NSE cash daily
history (`data/NSE/nsecache/stock_history/<SYMBOL>.parquet`), resampled weekly.
Analysis entries: 2016-01-01 .. 2026-12-24; train 2016-2021 vs OOS 2022-2026.

For each RSI cross we simulate variants of:
  entry: immediate cross close, or K-week RSI persistence confirmation
  filters: 50-week price trend, ADX(14) >= 20/25
  exits: opposite RSI cross close, confirmed 2-close opposite, 20W SMA close
  cooldown: optional 8-week (2-month) cooldown after exit

Big-move label: max favorable excursion (high/low over next 26 weeks) >= 15%.
Outputs per-variant full/train/OOS metrics + big-move capture stats to
data/execution/weekly_rsi_big_moves_research.json.
"""
from __future__ import annotations

import json
import math
import random
import sys
import time
from dataclasses import asdict, dataclass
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
from engines.backtest.rsi_cross_strategy import _adx_values, _atr_values
from engines.rsi_cross.indicators import Bar, compute_indicators, resample_daily_bars

DB = Path(cfg.RSI_CROSS_DB)
STOCK_HISTORY = Path(cfg.STOCK_HISTORY_CACHE)
OUT = Path("data/execution/weekly_rsi_big_moves_research.json")
ANALYSIS_START = date(2016, 1, 1)
ANALYSIS_END = date(2026, 12, 24)
TRAIN_END = date(2021, 12, 31)
COST_PCT = 0.11  # 3 bps slippage/side + 5 bps round-trip fee estimate


@dataclass(frozen=True)
class Variant:
    name: str
    confirm_weeks: int = 1
    trend_sma_weeks: int | None = None
    min_adx: float | None = None
    exit_mode: str = "opposite_cross"  # opposite_cross | confirm2 | sma20_close
    cooldown_weeks: int = 0
    allow_same_bar_reverse: bool = False


VARIANTS = [
    Variant("base_cross", confirm_weeks=1, allow_same_bar_reverse=True),
    Variant("confirm2", confirm_weeks=2, allow_same_bar_reverse=False),
    Variant("confirm3", confirm_weeks=3, allow_same_bar_reverse=False),
    Variant("confirm2_exit2", confirm_weeks=2, exit_mode="confirm2"),
    Variant("confirm2_trend50", confirm_weeks=2, trend_sma_weeks=50),
    Variant("confirm2_trend50_exit2", confirm_weeks=2, trend_sma_weeks=50, exit_mode="confirm2"),
    Variant("confirm2_adx20", confirm_weeks=2, min_adx=20.0),
    Variant("confirm2_trend50_adx20", confirm_weeks=2, trend_sma_weeks=50, min_adx=20.0),
    Variant("confirm2_trend50_sma20exit", confirm_weeks=2, trend_sma_weeks=50, exit_mode="sma20_close"),
    Variant("confirm2_trend50_cooldown8", confirm_weeks=2, trend_sma_weeks=50, cooldown_weeks=8),
    Variant("confirm3_trend50_exit2", confirm_weeks=3, trend_sma_weeks=50, exit_mode="confirm2"),
]


def load_weekly_history() -> dict[str, Any]:
    con = duckdb.connect(str(DB), read_only=True)
    active = [r[0] for r in con.execute("SELECT symbol FROM universe WHERE is_active ORDER BY symbol").fetchall()]
    con.close()
    out: dict[str, Any] = {}
    for sym in active:
        p = STOCK_HISTORY / f"{sym}.parquet"
        if not p.exists():
            continue
        try:
            df = pd.read_parquet(p, columns=["date", "open", "high", "low", "close", "volume"])
        except Exception:
            continue
        df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
        df = df.dropna(subset=["date"]).sort_values("date")
        if len(df) < 120:
            continue
        bars = [
            Bar(r.date, float(r.open), float(r.high), float(r.low), float(r.close), float(r.volume or 0.0))
            for r in df.itertuples(index=False)
            if r.date >= date(2013, 1, 1)
        ]
        if len(bars) < 100:
            continue
        w = resample_daily_bars(bars, "1W")
        if len(w) < 80:
            continue
        ind = compute_indicators(w, 14, 14)
        closes = pd.Series([b.close for b in w], dtype=float)
        out[sym] = {
            "bars": w,
            "ind": ind,
            "adx": _adx_values(w, 14),
            "sma20": closes.rolling(20, min_periods=20).mean().tolist(),
            "sma50": closes.rolling(50, min_periods=50).mean().tolist(),
        }
    return out


def _exit_trade(*, w: list[Bar], ind: list[Any], entry_idx: int, direction: str, exit_mode: str,
                sma20: list[float | None]) -> tuple[int, float, str]:
    sign = 1 if direction == "LONG" else -1
    opp_streak = 0
    for j in range(entry_idx + 1, len(w)):
        rsi, ma = ind[j].rsi, ind[j].rsi_ma
        opposite = (direction == "LONG" and ind[j].cross_dn) or (direction == "SHORT" and ind[j].cross_up)
        if exit_mode == "opposite_cross":
            if opposite:
                return j, w[j].close, "opposite_cross"
        elif exit_mode == "confirm2":
            if rsi is not None and ma is not None:
                on_opp = (direction == "LONG" and rsi < ma) or (direction == "SHORT" and rsi > ma)
                opp_streak = opp_streak + 1 if on_opp else 0
                if opp_streak >= 2:
                    return j, w[j].close, "confirm2_opposite"
        elif exit_mode == "sma20_close":
            sma = sma20[j]
            if sma is not None and math.isfinite(sma):
                if (direction == "LONG" and w[j].close < sma) or (direction == "SHORT" and w[j].close > sma):
                    return j, w[j].close, "sma20_close"
        # safety: max 104 weeks holding
        if j - entry_idx >= 104:
            return j, w[j].close, "time_cap"
    return len(w) - 1, w[-1].close, "data_end"


def run_variant(data: dict[str, Any], v: Variant) -> list[dict[str, Any]]:
    trades: list[dict[str, Any]] = []
    for sym, s in data.items():
        w: list[Bar] = s["bars"]
        ind = s["ind"]
        adx = s["adx"]
        sma20 = s["sma20"]
        sma50 = s["sma50"]
        n = len(w)
        i = 1
        cooldown_until = -1
        while i < n - 1:
            sig_dir = "LONG" if ind[i].cross_up else ("SHORT" if ind[i].cross_dn else None)
            if sig_dir is None:
                i += 1
                continue
            if not (ANALYSIS_START <= w[i].date <= ANALYSIS_END):
                i += 1
                continue
            if i < cooldown_until:
                i += 1
                continue
            # Entry confirmation: K consecutive weekly closes on signal side,
            # starting with the cross bar; entry at close of the K-th bar.
            k = max(1, int(v.confirm_weeks))
            if i + k - 1 >= n - 1:
                i += 1
                continue
            ok = True
            for t in range(i, i + k):
                r, m = ind[t].rsi, ind[t].rsi_ma
                if r is None or m is None:
                    ok = False
                    break
                if sig_dir == "LONG" and not (r > m):
                    ok = False
                    break
                if sig_dir == "SHORT" and not (r < m):
                    ok = False
                    break
            if not ok:
                i += 1
                continue
            entry_idx = i + k - 1
            if entry_idx <= i and v.confirm_weeks > 1:
                i += 1
                continue
            # trend and ADX filters evaluated at entry close
            if v.trend_sma_weeks is not None:
                sma = sma50[entry_idx] if v.trend_sma_weeks == 50 else sma20[entry_idx]
                if sma is None or not math.isfinite(sma):
                    i += 1
                    continue
                if sig_dir == "LONG" and not (w[entry_idx].close > sma):
                    i += 1
                    continue
                if sig_dir == "SHORT" and not (w[entry_idx].close < sma):
                    i += 1
                    continue
            if v.min_adx is not None:
                a = adx[entry_idx]
                if a is None or not math.isfinite(a) or a < v.min_adx:
                    i += 1
                    continue
            entry_raw = w[entry_idx].close
            sign = 1 if sig_dir == "LONG" else -1
            exit_idx, exit_raw, exit_reason = _exit_trade(
                w=w, ind=ind, entry_idx=entry_idx, direction=sig_dir, exit_mode=v.exit_mode, sma20=sma20
            )
            if exit_idx <= entry_idx:
                i = entry_idx + 1
                continue
            gross = (exit_raw - entry_raw) * sign / entry_raw * 100.0
            net = gross - COST_PCT
            # 26-week MFE after entry
            hi_slice = w[entry_idx + 1: min(n, entry_idx + 27)]
            if hi_slice:
                if sign > 0:
                    mfe = (max(b.high for b in hi_slice) - entry_raw) / entry_raw * 100.0
                else:
                    mfe = (entry_raw - min(b.low for b in hi_slice)) / entry_raw * 100.0
            else:
                mfe = 0.0
            trades.append({
                "symbol": sym, "direction": sig_dir,
                "signal_date": str(w[i].date), "entry_date": str(w[entry_idx].date),
                "exit_date": str(w[exit_idx].date),
                "entry": round(entry_raw, 2), "exit": round(exit_raw, 2),
                "gross_return_pct": round(gross, 3), "net_return_pct": round(net, 3),
                "holding_weeks": int(exit_idx - entry_idx),
                "exit_reason": exit_reason,
                "mfe_pct": round(mfe, 2),
                "big_move": bool(mfe >= 15.0),
                "capture_ratio_pct": round(net / mfe * 100.0, 1) if mfe >= 15 else None,
                "rsi_gap": round((float(ind[i].rsi or 0) - float(ind[i].rsi_ma or 0)), 2),
                "adx": round(float(adx[entry_idx]), 1) if adx[entry_idx] is not None else None,
            })
            # next loop: optionally allow reversal at the exit bar, else wait
            cooldown_until = exit_idx + int(v.cooldown_weeks)
            i = exit_idx if v.allow_same_bar_reverse and v.cooldown_weeks == 0 else max(exit_idx + 1, cooldown_until)
    return trades


def summarize(trades: list[dict[str, Any]], *, start: str | None = None, end: str | None = None) -> dict[str, Any]:
    if start:
        trades = [t for t in trades if start <= t["entry_date"] <= (end or "9999")]
    if not trades:
        return {"trades": 0}
    rets = [t["net_return_pct"] for t in trades]
    wins = [x for x in rets if x > 0]
    losses = [x for x in rets if x < 0]
    big = [t for t in trades if t["big_move"]]
    big_net = [t["net_return_pct"] for t in big]
    big_capture = [t["capture_ratio_pct"] for t in big if t["capture_ratio_pct"] is not None]
    cum = 0.0
    peak = 0.0
    dd = 0.0
    for x in rets:
        cum += x
        peak = max(peak, cum)
        dd = max(dd, peak - cum)
    return {
        "trades": len(trades),
        "win_rate_pct": round(len(wins) / len(trades) * 100.0, 2),
        "avg_net_return_pct": round(sum(rets) / len(rets), 3),
        "median_net_return_pct": round(float(np.median(rets)), 3),
        "profit_factor": round(sum(wins) / abs(sum(losses)), 2) if losses else None,
        "total_sum_return_pct": round(sum(rets), 2),
        "max_dd_sum_pct": round(dd, 2),
        "avg_holding_weeks": round(sum(t["holding_weeks"] for t in trades) / len(trades), 1),
        "big_move_trades": len(big),
        "big_move_rate_pct": round(len(big) / len(trades) * 100.0, 2),
        "big_move_avg_net_pct": round(sum(big_net) / len(big_net), 2) if big_net else None,
        "big_move_win_rate_pct": round(sum(1 for x in big_net if x > 0) / len(big_net) * 100.0, 1) if big_net else None,
        "big_move_avg_capture_pct": round(sum(big_capture) / len(big_capture), 1) if big_capture else None,
        "avg_net_per_big_move_pct": round(sum(big_net) / len(big), 2) if big else None,
    }


def main() -> int:
    t0 = time.time()
    data = load_weekly_history()
    print(f"loaded {len(data)} symbols weekly history in {round(time.time()-t0,1)}s", flush=True)
    results: list[dict[str, Any]] = []
    for v in VARIANTS:
        s = time.time()
        trades = run_variant(data, v)
        results.append({
            "variant": v.name, "config": asdict(v),
            "all": summarize(trades),
            "train_2016_2021": summarize(trades, start="2016-01-01", end="2021-12-31"),
            "oos_2022_2026": summarize(trades, start="2022-01-01", end="2026-12-31"),
        })
        a = results[-1]["all"]
        print(
            f"[{round(time.time()-t0,1)}s] {v.name}: trades={a.get('trades')} "
            f"win%={a.get('win_rate_pct')} avg%={a.get('avg_net_return_pct')} PF={a.get('profit_factor')} "
            f"sum%={a.get('total_sum_return_pct')} bigN={a.get('big_move_trades')} "
            f"bigRate%={a.get('big_move_rate_pct')} bigAvg%={a.get('big_move_avg_net_pct')} "
            f"capture%={a.get('big_move_avg_capture_pct')} ({round(time.time()-s,1)}s)",
            flush=True,
        )
    payload = {
        "contract_version": "weekly-rsi-big-moves-research-1.0",
        "period": {"start": "2016-01-01", "end": "2026-12-24", "train_end": "2021-12-31"},
        "universe_symbols": len(data), "cost_pct_per_trade": COST_PCT,
        "big_move_definition": "26-week forward max favorable excursion >= 15%",
        "variants": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(OUT)
    print(f"saved {OUT} total={round(time.time()-t0,1)}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
