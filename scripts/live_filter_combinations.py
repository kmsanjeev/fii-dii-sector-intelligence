"""Live filter-combination screener on the active F&O universe (research only).

Reads the live NSE MCP snapshot (data/execution/live_snapshot_20261230_1155.json),
merges today's live partial bar into repaired daily CSVs from
D:/Projects/rsi-cross/data_daily, computes daily + weekly indicators and tests
combinations of trend / momentum / relative-strength / volume / squeeze filters.
Outputs data/execution/live_filter_combinations_20261230.json.
"""
from __future__ import annotations

import json
import math
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd

from engines.common import config as cfg
from engines.rsi_cross.indicators import Bar, compute_indicators, resample_daily_bars

SNAP = Path("data/execution/live_snapshot_20261230_1155.json")
DATA_DIR = Path(cfg.RSI_CROSS_DIR) / "data_daily"
OUT = Path("data/execution/live_filter_combinations_20261230.json")
TODAY = date(2026, 12, 30)
SESSION_MIN = 375.0  # 09:15 -> 15:30


def sma_series(values: list[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= n:
            s -= values[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def std_series(values: list[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    for i in range(n - 1, len(values)):
        w = values[i - n + 1: i + 1]
        m = sum(w) / n
        out[i] = math.sqrt(sum((x - m) ** 2 for x in w) / n)
    return out


def elapsed_fraction(quote_time: str | None) -> float:
    try:
        hh, mm, ss = [int(x) for x in str(quote_time).split(":")]
        mins = max(0.0, (hh * 60 + mm + ss / 60.0) - (9 * 60 + 15))
        return min(1.0, max(0.05, mins / SESSION_MIN))
    except Exception:  # noqa: BLE001
        return 0.5


def atr_pct(bars: list[Bar], length: int = 14) -> float | None:
    if len(bars) < length + 2:
        return None
    trs = []
    for i in range(1, len(bars)):
        h, l, pc = bars[i].high, bars[i].low, bars[i - 1].close
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    atr = sum(trs[:length]) / length
    for tr in trs[length:]:
        atr = (atr * (length - 1) + tr) / length
    return atr / bars[-1].close * 100.0 if bars[-1].close else None


def load_daily(sym: str, quote: dict[str, Any]) -> list[Bar] | None:
    p = DATA_DIR / f"{sym}.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df = df[df["date"] < TODAY]
    bars = [Bar(r.date, float(r.open), float(r.high), float(r.low), float(r.close), float(r.volume or 0.0))
            for r in df.itertuples(index=False)]
    # today's live partial bar
    bars.append(Bar(TODAY, float(quote["open"]), float(quote["high"]), float(quote["low"]),
                    float(quote["ltp"]), float(quote.get("volume") or 0.0)))
    return bars


def build_row(sym: str, quote: dict[str, Any]) -> dict[str, Any] | None:
    bars = load_daily(sym, quote)
    if bars is None or len(bars) < 130:
        return None
    closes = [b.close for b in bars]
    ltp = closes[-1]
    n = len(closes)
    sma20 = sma_series(closes, 20)
    sma50 = sma_series(closes, 50)
    sma200 = sma_series(closes, 200)
    std20 = std_series(closes, 20)
    s20, s50, sd = sma20[-1], sma50[-1], std20[-1]
    upper = (s20 + 2 * sd) if (s20 is not None and sd is not None) else None
    lower = (s20 - 2 * sd) if (s20 is not None and sd is not None) else None
    # Bollinger squeeze (previous day condition, matching weekly_momentum_test.py)
    widths = [None if (sma20[i] in (None, 0) or std20[i] is None) else 4 * std20[i] / sma20[i] for i in range(n)]
    squeeze = False
    if n >= 55 and all(w is not None for w in widths[-54:]):
        recent4 = [w for w in widths[-5:-1] if w is not None]  # 4 days before today
        prior52 = [w for w in widths[-54:-5] if w is not None]
        if len(recent4) == 4 and len(prior52) >= 40:
            squeeze = min(recent4) <= 1.1 * min(prior52)

    ind_d = compute_indicators(bars, 14, 14)
    rsi_d = ind_d[-1].rsi
    rsi_d_prev = ind_d[-2].rsi
    rsi_d_ma = ind_d[-1].rsi_ma

    prev_day = bars[-2]
    prev20 = bars[-21:-1]
    high20 = max(b.high for b in prev20)
    low20 = min(b.low for b in prev20)
    last252 = bars[-252:] if len(bars) >= 252 else bars
    high52 = max(b.high for b in last252)
    low52 = min(b.low for b in last252)

    avg20_vol = float(np.mean([b.volume for b in prev20])) if prev20 else 0.0
    frac = elapsed_fraction(quote.get("quote_time"))
    today_vol = float(quote.get("volume") or 0.0)
    vol_pace = (today_vol / (avg20_vol * frac)) if avg20_vol > 0 else None

    def ret(k: int) -> float | None:
        return (ltp / closes[-1 - k] - 1) * 100.0 if n > k else None

    atrp = atr_pct(bars)

    # weekly series including current live partial week
    w = resample_daily_bars(bars, "1W")
    wc = [b.close for b in w]
    ind_w = compute_indicators(w, 14, 14)
    sma20w = sma_series(wc, 20)
    sma50w = sma_series(wc, 50)
    wr, wrm = ind_w[-1].rsi, ind_w[-1].rsi_ma
    wr_prev, wrm_prev = ind_w[-2].rsi, ind_w[-2].rsi_ma
    w2_above = all(x is not None for x in (wr, wrm, wr_prev, wrm_prev)) and wr > wrm and wr_prev > wrm_prev
    w2_below = all(x is not None for x in (wr, wrm, wr_prev, wrm_prev)) and wr < wrm and wr_prev < wrm_prev
    # last completed weekly cross (exclude current partial bar)
    last_cross, last_cross_weeks = "", None
    for off, ib in enumerate(reversed(ind_w[:-1])):
        if ib.cross_up:
            last_cross, last_cross_weeks = "up", off + 1
            break
        if ib.cross_dn:
            last_cross, last_cross_weeks = "dn", off + 1
            break

    row: dict[str, Any] = {
        "symbol": sym,
        "ltp": round(ltp, 2),
        "day_change_pct": round(float(quote.get("change_pct") or 0.0), 2),
        "quote_time": quote.get("quote_time"),
        "sma20": round(s20, 2) if s20 else None,
        "sma50": round(s50, 2) if s50 else None,
        "sma200": round(sma200[-1], 2) if sma200[-1] else None,
        "above_20d": bool(s50 is not None and ltp > s20),
        "above_50d": bool(s50 is not None and ltp > s50),
        "above_200d": bool(sma200[-1] is not None and ltp > sma200[-1]),
        "dist_50d_pct": round((ltp / s50 - 1) * 100, 2) if s50 else None,
        "rsi_d": round(rsi_d, 1) if rsi_d is not None else None,
        "rsi_d_prev": round(rsi_d_prev, 1) if rsi_d_prev is not None else None,
        "rsi_d_ma": round(rsi_d_ma, 1) if rsi_d_ma is not None else None,
        "rsi_d_above_ma": bool(rsi_d is not None and rsi_d_ma is not None and rsi_d > rsi_d_ma),
        "upper_band": round(upper, 2) if upper else None,
        "lower_band": round(lower, 2) if lower else None,
        "squeeze": bool(squeeze),
        "width_now_pct": round(widths[-1] * 100, 2) if widths[-1] is not None else None,
        "vol_pace": round(vol_pace, 2) if vol_pace is not None else None,
        "vol_today": today_vol,
        "avg20_vol": round(avg20_vol, 0),
        "ret_5d": round(ret(5), 2) if ret(5) is not None else None,
        "ret_20d": round(ret(20), 2) if ret(20) is not None else None,
        "ret_65d": round(ret(65), 2) if ret(65) is not None else None,
        "ret_126d": round(ret(126), 2) if ret(126) is not None else None,
        "atr_pct": round(atrp, 2) if atrp is not None else None,
        "high_52w": round(high52, 2),
        "low_52w": round(low52, 2),
        "dist_52w_high_pct": round((ltp / high52 - 1) * 100, 2) if high52 else None,
        "dist_52w_low_pct": round((ltp / low52 - 1) * 100, 2) if low52 else None,
        "breakout_20d": bool(ltp > high20),
        "breakdown_20d": bool(ltp < low20),
        "prev_high": round(prev_day.high, 2),
        "prev_low": round(prev_day.low, 2),
        "sma20w": round(sma50w and sma20w[-1], 2) if False else (round(sma20w[-1], 2) if sma20w[-1] else None),
        "sma50w": round(sma50w[-1], 2) if sma50w[-1] else None,
        "above_50w": bool(sma50w[-1] is not None and ltp > sma50w[-1]),
        "dist_50w_pct": round((ltp / sma50w[-1] - 1) * 100, 2) if sma50w[-1] else None,
        "rsi_w": round(wr, 1) if wr is not None else None,
        "rsi_w_ma": round(wrm, 1) if wrm is not None else None,
        "rsi_w_prev": round(wr_prev, 1) if wr_prev is not None else None,
        "rsi_w_ma_prev": round(wrm_prev, 1) if wrm_prev is not None else None,
        "w2_above": bool(w2_above),
        "w2_below": bool(w2_below),
        "last_weekly_cross": last_cross,
        "last_weekly_cross_weeks": last_cross_weeks,
        "pullback_low_3d_below_20d": bool(min(b.low for b in bars[-4:-1]) <= s20) if s20 else False,
    }
    return row


def main() -> int:
    snap = json.loads(SNAP.read_text(encoding="utf-8"))
    quotes = snap["quotes"]
    idx = snap.get("indices") or {}

    # NIFTY regime
    nq = idx.get("NIFTY 50") or {}
    nifty_df = pd.read_csv(DATA_DIR / "NIFTY.csv")
    nifty_df["date"] = pd.to_datetime(nifty_df["date"]).dt.date
    nifty_df = nifty_df[nifty_df["date"] < TODAY]
    nb = [Bar(r.date, float(r.open), float(r.high), float(r.low), float(r.close), float(r.volume or 0))
          for r in nifty_df.itertuples(index=False)]
    if nq:
        nb.append(Bar(TODAY, float(nq["open"]), float(nq["high"]), float(nq["low"]), float(nq["price"]), 0.0))
    nc = [b.close for b in nb]
    n_sma50 = sma_series(nc, 50)[-1]
    n_sma200 = sma_series(nc, 200)[-1]
    nw = resample_daily_bars(nb, "1W")
    nwc = [b.close for b in nw]
    n_sma40w = sma_series(nwc, 40)[-1]
    nifty_info = {
        "ltp": float(nq.get("price")) if nq else nc[-1],
        "change_pct": float(nq.get("change_pct") or 0) if nq else 0,
        "above_50d": bool(n_sma50 and nc[-1] > n_sma50),
        "above_200d": bool(n_sma200 and nc[-1] > n_sma200),
        "above_40w": bool(n_sma40w and nc[-1] > n_sma40w),
        "sma40w": round(n_sma40w, 2) if n_sma40w else None,
        "sma50d": round(n_sma50, 2) if n_sma50 else None,
        "sma200d": round(n_sma200, 2) if n_sma200 else None,
    }

    rows = []
    skipped = []
    for sym, q in quotes.items():
        if not q or q.get("ltp") is None:
            skipped.append(sym)
            continue
        try:
            r = build_row(sym, q)
        except Exception as exc:  # noqa: BLE001
            skipped.append(f"{sym}:{type(exc).__name__}")
            continue
        if r is None:
            skipped.append(sym)
            continue
        rows.append(r)
    df = pd.DataFrame(rows)
    # cross-sectional rank percentiles (higher = stronger)
    df["rs_rank_126"] = df["ret_126d"].rank(pct=True)
    df["rs_rank_65"] = df["ret_65d"].rank(pct=True)
    df["rs_rank_20"] = df["ret_20d"].rank(pct=True)
    # add rows back to list of dicts
    rows = df.to_dict(orient="records")

    def passes(r: dict[str, Any], name: str) -> bool:
        rsi = r["rsi_d"]; wr = r["rsi_w"]; vp = r["vol_pace"]; atrp = r["atr_pct"]
        rs126 = r["rs_rank_126"]; rs65 = r["rs_rank_65"]
        if name == "L1_weekly_trend_rsi2":
            return bool(r["above_50w"] and r["above_20d"] and wr is not None and wr > 50 and r["w2_above"] and wr < 70 and rsi is not None and rsi > 45)
        if name == "L2_daily_momentum_rs":
            return bool(r["above_50d"] and r["above_20d"] and rsi is not None and 55 <= rsi <= 70 and vp is not None and vp >= 0.8 and rs126 >= 0.80)
        if name == "L3_squeeze_breakout":
            return bool(r["squeeze"] and r["above_50d"] and r["ltp"] > (r["upper_band"] or 1e18))
        if name == "L4_pullback_resumption":
            return bool(r["above_50d"] and r["above_50w"] and r["pullback_low_3d_below_20d"] and r["ltp"] > r["prev_high"] and rsi is not None and rsi >= 50)
        if name == "L5_rs_leader_near_high":
            return bool(rs126 >= 0.90 and r["dist_52w_high_pct"] is not None and r["dist_52w_high_pct"] >= -5 and r["above_20d"] and rsi is not None and 50 <= rsi <= 75 and vp is not None and vp >= 0.7)
        if name == "L6_low_vol_trend":
            return bool(atrp is not None and atrp <= 3.5 and r["above_50d"] and (r["ret_20d"] or 0) > 0 and rsi is not None and 50 <= rsi <= 65 and rs65 >= 0.70 and vp is not None and vp >= 0.6)
        if name == "L7_volume_breakout":
            return bool(vp is not None and vp >= 1.5 and r["breakout_20d"] and r["above_50d"] and rsi is not None and rsi >= 55)
        if name == "S1_weekly_downtrend_rsi2":
            return bool((not r["above_50w"]) and (not r["above_20d"]) and wr is not None and wr < 50 and r["w2_below"] and wr > 30 and rsi is not None and rsi < 55)
        if name == "S2_daily_weak_momentum":
            return bool((not r["above_50d"]) and (not r["above_20d"]) and rsi is not None and 30 <= rsi <= 45 and vp is not None and vp >= 0.8 and rs126 <= 0.20)
        if name == "S3_squeeze_breakdown":
            return bool(r["squeeze"] and (not r["above_50d"]) and r["ltp"] < (r["lower_band"] or -1e18))
        if name == "S4_weak_near_low":
            return bool(rs126 <= 0.10 and r["dist_52w_low_pct"] is not None and r["dist_52w_low_pct"] <= 5 and (not r["above_20d"]) and rsi is not None and rsi <= 50 and vp is not None and vp >= 0.7)
        if name == "S5_volume_breakdown":
            return bool(vp is not None and vp >= 1.5 and r["breakdown_20d"] and (not r["above_50d"]) and rsi is not None and rsi <= 45)
        return False

    combo_names = [
        "L1_weekly_trend_rsi2", "L2_daily_momentum_rs", "L3_squeeze_breakout",
        "L4_pullback_resumption", "L5_rs_leader_near_high", "L6_low_vol_trend",
        "L7_volume_breakout",
        "S1_weekly_downtrend_rsi2", "S2_daily_weak_momentum", "S3_squeeze_breakdown",
        "S4_weak_near_low", "S5_volume_breakdown",
    ]
    combo_hits: dict[str, list[str]] = {}
    for r in rows:
        r["combos"] = [c for c in combo_names if passes(r, c)]
    for c in combo_names:
        hits = [r for r in rows if c in r["combos"]]
        hits.sort(key=lambda x: x["rs_rank_126"] if c.startswith("L") else -x["rs_rank_126"], reverse=True)
        combo_hits[c] = [h["symbol"] for h in hits]

    # Composite long score 0-100 (trend + RS + momentum + volume, penalize extreme ATR/overextension)
    for r in rows:
        rs = (r["rs_rank_126"] or 0.5) * 100
        rs65 = (r["rs_rank_65"] or 0.5) * 100
        trend = 100 * ((1 if r["above_20d"] else 0) + (1 if r["above_50d"] else 0) + (1 if r["above_50w"] else 0)) / 3
        rsi = r["rsi_d"] if r["rsi_d"] is not None else 50
        rsi_score = max(0.0, 100 - abs(rsi - 60) * 4)  # best around 60
        vp = min(max(r["vol_pace"] or 0, 0), 2.0) / 2.0 * 100
        atrp = r["atr_pct"] if r["atr_pct"] is not None else 5.0
        dist20 = ((r["ltp"] / r["sma20"] - 1) * 100) if r["sma20"] else 0
        overext = max(0.0, dist20 - 12) * 3
        vol_pen = max(0.0, atrp - 6) * 5
        r["long_score"] = round(0.35 * rs + 0.15 * rs65 + 0.20 * trend + 0.10 * rsi_score + 0.20 * vp - overext - vol_pen, 1)
        # composite short score: weak RS, below MAs, RSI ~40, volume, near low, low overextension
        s_rs = (1 - (r["rs_rank_126"] or 0.5)) * 100
        s_rs65 = (1 - (r["rs_rank_65"] or 0.5)) * 100
        s_trend = 100 * ((1 if not r["above_20d"] else 0) + (1 if not r["above_50d"] else 0) + (1 if not r["above_50w"] else 0)) / 3
        s_rsi = max(0.0, 100 - abs(rsi - 40) * 4)
        near_low = max(0.0, 100 - max(0.0, (r["dist_52w_low_pct"] or 50)) * 4)
        r["short_score"] = round(0.35 * s_rs + 0.15 * s_rs65 + 0.20 * s_trend + 0.10 * s_rsi + 0.10 * near_low + 0.10 * vp, 1)

    rows_sorted = sorted(rows, key=lambda x: x["long_score"], reverse=True)
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "snapshot_updated_at": snap.get("updated_at"),
        "today": str(TODAY),
        "universe_size": len(quotes),
        "rows_used": len(rows),
        "skipped": skipped,
        "nifty": nifty_info,
        "combo_names": combo_names,
        "combo_hits": combo_hits,
        "rows": sorted(rows, key=lambda x: x["symbol"]),
    }
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("NIFTY", nifty_info)
    print(f"rows used {len(rows)} skipped {skipped}")
    print("\n== COMBO HITS ==")
    for c in combo_names:
        h = combo_hits[c]
        print(f"{c:28s} {len(h):2d}  {', '.join(h[:20])}")
    print("\n== TOP LONG SCORE ==")
    for r in rows_sorted[:12]:
        print(f"{r['symbol']:12s} ltp={r['ltp']:>9.2f} chg={r['day_change_pct']:>6.2f}% rsiD={r['rsi_d']} rsiW={r['rsi_w']} "
              f"d50w={r['dist_50w_pct']}% d52h={r['dist_52w_high_pct']}% vp={r['vol_pace']} atr%={r['atr_pct']} "
              f"rs126={round(r['rs_rank_126'],2)} score={r['long_score']} combos={r['combos']}")
    print("\n== TOP SHORT SCORE ==")
    for r in sorted(rows, key=lambda x: x["short_score"], reverse=True)[:10]:
        print(f"{r['symbol']:12s} ltp={r['ltp']:>9.2f} chg={r['day_change_pct']:>6.2f}% rsiD={r['rsi_d']} rsiW={r['rsi_w']} "
              f"d50w={r['dist_50w_pct']}% d52l={r['dist_52w_low_pct']}% vp={r['vol_pace']} atr%={r['atr_pct']} "
              f"rs126={round(r['rs_rank_126'],2)} score={r['short_score']} combos={r['combos']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
