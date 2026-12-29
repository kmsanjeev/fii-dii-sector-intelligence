"""Event-driven intraday futures backtest primitives.

First strategy: 15-minute Opening Range Breakout (ORB) with VWAP direction,
relative-volume filter, structural/OR-midpoint stop, R-multiple target,
optional VWAP exit and mandatory intraday square-off.

The backtester consumes bars supplied by the caller (CSV/parquet or broker
intraday feed) and never fetches data itself.  Execution assumptions are
deliberately conservative:
* signal is evaluated on a closed bar and filled at the NEXT bar open,
* if stop and target are both touched in the same bar, stop is assumed first,
* slippage is applied on entry and exit; round-trip fees are charged in bps,
* one trade per symbol per day; no pyramiding/averaging.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import time
from typing import Any

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class OrbVwapConfig:
    or_minutes: int = 15
    bar_minutes: int = 5
    session_start: time = time(9, 15)
    entry_cutoff: time = time(13, 0)
    square_off: time = time(15, 15)
    min_rel_volume: float = 1.5
    target_r: float = 2.0
    allow_long: bool = True
    allow_short: bool = True
    min_or_width_pct: float = 0.15
    max_or_width_pct: float = 3.0
    slippage_bps: float = 3.0
    fee_bps: float = 5.0  # round-trip brokerage/exchange/STT/GST estimate
    vwap_exit: bool = True


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _empty_result(config: OrbVwapConfig, warnings: list[str] | None = None) -> dict[str, Any]:
    return {
        "strategy": "ORB_VWAP",
        "config": {**asdict(config), "session_start": config.session_start.isoformat(),
                   "entry_cutoff": config.entry_cutoff.isoformat(), "square_off": config.square_off.isoformat()},
        "trade_count": 0,
        "metrics": {
            "trades": 0, "wins": 0, "losses": 0, "win_rate_pct": None,
            "gross_total_r": 0.0, "net_total_r": 0.0, "expectancy_r": None,
            "avg_net_r": None, "profit_factor": None, "max_drawdown_r": 0.0,
            "avg_win_r": None, "avg_loss_r": None, "best_r": None, "worst_r": None,
            "long_trades": 0, "short_trades": 0,
            "long_win_rate_pct": None, "short_win_rate_pct": None,
        },
        "by_symbol": {},
        "trades": [],
        "equity_curve_r": [],
        "warnings": list(warnings or []),
    }


def _metrics(trades: list[dict[str, Any]]) -> dict[str, Any]:
    if not trades:
        return _empty_result(OrbVwapConfig())["metrics"]
    ordered = sorted(trades, key=lambda t: (str(t.get("entry_time") or ""), str(t.get("symbol") or "")))
    net = [float(t["net_r"]) for t in ordered]
    gross = [float(t["gross_r"]) for t in ordered]
    wins = [r for r in net if r > 0]
    losses = [r for r in net if r < 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    cumulative = 0.0
    peak = 0.0
    max_dd = 0.0
    for value in net:
        cumulative += value
        peak = max(peak, cumulative)
        max_dd = max(max_dd, peak - cumulative)
    long_trades = [t for t in ordered if t["direction"] == "LONG"]
    short_trades = [t for t in ordered if t["direction"] == "SHORT"]
    return {
        "trades": len(ordered),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / len(ordered) * 100.0, 2),
        "gross_total_r": round(sum(gross), 3),
        "net_total_r": round(sum(net), 3),
        "expectancy_r": round(sum(net) / len(ordered), 3),
        "avg_net_r": round(sum(net) / len(ordered), 3),
        "profit_factor": round(gross_profit / gross_loss, 2) if gross_loss > 0 else None,
        "max_drawdown_r": round(max_dd, 3),
        "avg_win_r": round(sum(wins) / len(wins), 3) if wins else None,
        "avg_loss_r": round(sum(losses) / len(losses), 3) if losses else None,
        "best_r": round(max(net), 3),
        "worst_r": round(min(net), 3),
        "long_trades": len(long_trades),
        "short_trades": len(short_trades),
        "long_win_rate_pct": round(sum(1 for t in long_trades if t["net_r"] > 0) / len(long_trades) * 100.0, 2) if long_trades else None,
        "short_win_rate_pct": round(sum(1 for t in short_trades if t["net_r"] > 0) / len(short_trades) * 100.0, 2) if short_trades else None,
    }


def _simulate_trade(
    *,
    direction: str,
    bars: list[dict[str, Any]],
    signal_idx: int,
    or_high: float,
    or_low: float,
    or_mid: float,
    signal_vwap: float,
    rel_volume: float,
    config: OrbVwapConfig,
) -> dict[str, Any] | None:
    entry_idx = signal_idx + 1
    if entry_idx >= len(bars):
        return None
    direction_sign = 1 if direction == "LONG" else -1
    entry_raw = float(bars[entry_idx]["open"])
    risk_raw = abs(entry_raw - or_mid)
    if entry_raw <= 0 or risk_raw <= 0:
        return None
    slip = config.slippage_bps / 10_000.0
    entry = entry_raw * (1.0 + direction_sign * slip)
    target = entry_raw + direction_sign * config.target_r * risk_raw
    stop = or_mid
    exit_raw: float | None = None
    exit_reason = ""
    exit_idx = entry_idx
    for j in range(entry_idx, len(bars)):
        bar = bars[j]
        op, hi, lo, cl = float(bar["open"]), float(bar["high"]), float(bar["low"]), float(bar["close"])
        bar_time = bar["_time"]
        if direction == "LONG":
            if op <= stop:
                exit_raw, exit_reason = op, "stop_gap"
            elif op >= target:
                exit_raw, exit_reason = op, "target_gap"
            elif lo <= stop and hi >= target:
                exit_raw, exit_reason = stop, "stop_same_bar_conservative"
            elif lo <= stop:
                exit_raw, exit_reason = stop, "stop"
            elif hi >= target:
                exit_raw, exit_reason = target, "target"
            elif config.vwap_exit and _num(bar.get("vwap")) is not None and cl < float(bar["vwap"]):
                exit_raw, exit_reason = cl, "vwap_exit"
        else:
            if op >= stop:
                exit_raw, exit_reason = op, "stop_gap"
            elif op <= target:
                exit_raw, exit_reason = op, "target_gap"
            elif hi >= stop and lo <= target:
                exit_raw, exit_reason = stop, "stop_same_bar_conservative"
            elif hi >= stop:
                exit_raw, exit_reason = stop, "stop"
            elif lo <= target:
                exit_raw, exit_reason = target, "target"
            elif config.vwap_exit and _num(bar.get("vwap")) is not None and cl > float(bar["vwap"]):
                exit_raw, exit_reason = cl, "vwap_exit"
        if exit_raw is not None:
            exit_idx = j
            break
        if bar_time >= config.square_off:
            exit_raw, exit_reason, exit_idx = cl, "square_off", j
            break
    if exit_raw is None:
        last = bars[-1]
        exit_raw, exit_reason, exit_idx = float(last["close"]), "session_end", len(bars) - 1

    exit_adj = exit_raw * (1.0 - direction_sign * slip)
    gross_per_unit = (exit_adj - entry) * direction_sign
    fees_per_unit = entry * config.fee_bps / 10_000.0
    net_per_unit = gross_per_unit - fees_per_unit
    risk_after_slippage = abs(entry - stop)
    gross_r = (exit_raw - entry_raw) * direction_sign / risk_raw
    net_r = net_per_unit / risk_after_slippage if risk_after_slippage > 0 else 0.0
    return {
        "symbol": bars[0]["symbol"],
        "date": bars[0]["date"],
        "direction": direction,
        "setup": "ORB_VWAP",
        "signal_time": str(bars[signal_idx]["timestamp"]),
        "entry_time": str(bars[entry_idx]["timestamp"]),
        "exit_time": str(bars[exit_idx]["timestamp"]),
        "or_high": round(or_high, 2),
        "or_low": round(or_low, 2),
        "or_mid": round(or_mid, 2),
        "signal_vwap": round(signal_vwap, 2),
        "rel_volume": round(rel_volume, 2),
        "entry": round(entry, 3),
        "stop": round(stop, 3),
        "target": round(target, 3),
        "exit": round(exit_adj, 3),
        "exit_reason": exit_reason,
        "risk_per_unit": round(risk_after_slippage, 3),
        "gross_r": round(gross_r, 3),
        "net_r": round(net_r, 3),
        "net_pct": round(net_per_unit / entry * 100.0, 3) if entry else 0.0,
    }


def run_orb_vwap_backtest(
    bars: pd.DataFrame,
    config: OrbVwapConfig | None = None,
) -> dict[str, Any]:
    """Run ORB+VWAP backtest over caller-supplied intraday bars.

    Required columns: timestamp, open, high, low, close, volume (stock/futures
    bar volume) and ``rel_volume`` (time-of-day relative volume supplied by the
    data layer).  ``symbol`` is optional (defaults to ``SINGLE``).
    """
    config = config or OrbVwapConfig()
    if bars is None or bars.empty:
        return _empty_result(config, ["No intraday bars supplied."])
    required = {"timestamp", "open", "high", "low", "close", "volume"}
    missing = required - set(bars.columns)
    if missing:
        return _empty_result(config, [f"Missing bar columns: {sorted(missing)}"])
    df = bars.copy()
    if "symbol" not in df.columns:
        df["symbol"] = "SINGLE"
    if "rel_volume" not in df.columns:
        return _empty_result(
            config,
            ["Missing rel_volume column; cannot evaluate relative-volume filter."],
        )
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    df = df.dropna(subset=["timestamp"]).copy()
    if df.empty:
        return _empty_result(config, ["No valid timestamps in bars."])
    for col in ("open", "high", "low", "close", "volume", "rel_volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).copy()
    if df.empty:
        return _empty_result(config, ["No valid OHLC rows in bars."])

    warnings: list[str] = []
    trades: list[dict[str, Any]] = []
    start_min = _minutes(config.session_start)
    cutoff_min = start_min + int(config.or_minutes)
    entry_cut = _minutes(config.entry_cutoff)

    df["symbol"] = df["symbol"].astype(str).str.upper()
    df["date"] = df["timestamp"].dt.date
    df = df.sort_values(["symbol", "date", "timestamp"]).reset_index(drop=True)
    # Vectorized per-session VWAP (typical price x volume cumulative).
    typical_all = (df["high"] + df["low"] + df["close"]) / 3.0
    vol_all = df["volume"].fillna(0.0).clip(lower=0.0)
    key_all = [df["symbol"], df["date"]]
    cum_pv_all = (typical_all * vol_all).groupby(key_all, sort=False).cumsum()
    cum_v_all = vol_all.groupby(key_all, sort=False).cumsum()
    df["vwap"] = cum_pv_all / cum_v_all.where(cum_v_all > 0)
    df["_minutes"] = df["timestamp"].dt.hour * 60 + df["timestamp"].dt.minute

    square_off_min = _minutes(config.square_off)
    slip = config.slippage_bps / 10_000.0

    for (symbol, day), group in df.groupby(["symbol", "date"], sort=False):
        minutes_arr = group["_minutes"].to_numpy(dtype=np.int64)
        or_mask = (minutes_arr >= start_min) & (minutes_arr < cutoff_min)
        if not or_mask.any():
            continue
        or_idx = np.flatnonzero(or_mask)
        o_arr = group["open"].to_numpy(dtype=float)
        h_arr = group["high"].to_numpy(dtype=float)
        l_arr = group["low"].to_numpy(dtype=float)
        c_arr = group["close"].to_numpy(dtype=float)
        vwap_arr = group["vwap"].to_numpy(dtype=float)
        rvol_arr = group["rel_volume"].to_numpy(dtype=float)
        ts_arr = group["timestamp"].to_list()
        n = len(minutes_arr)

        or_high = float(np.nanmax(h_arr[or_idx]))
        or_low = float(np.nanmin(l_arr[or_idx]))
        or_mid = (or_high + or_low) / 2.0
        if or_low <= 0:
            continue
        width_pct = (or_high - or_low) / or_low * 100.0
        if width_pct < config.min_or_width_pct or width_pct > config.max_or_width_pct:
            continue
        or_rvol_vals = rvol_arr[or_idx]
        valid_rvol = or_rvol_vals[~np.isnan(or_rvol_vals)]
        if valid_rvol.size == 0:
            continue
        or_rvol = float(valid_rvol.max())
        if or_rvol < config.min_rel_volume:
            continue
        or_end_idx = int(or_idx[-1])

        for idx in range(or_end_idx + 1, n):
            minute = int(minutes_arr[idx])
            if minute < cutoff_min:
                continue
            if minute > entry_cut:
                break
            vwap = vwap_arr[idx]
            if not math.isfinite(vwap):
                continue
            close_px = c_arr[idx]
            direction = None
            if config.allow_long and close_px > or_high and close_px > vwap:
                direction = "LONG"
            elif config.allow_short and close_px < or_low and close_px < vwap:
                direction = "SHORT"
            if direction is None:
                continue
            entry_idx = idx + 1
            if entry_idx >= n:
                break
            sign = 1 if direction == "LONG" else -1
            entry_raw = float(o_arr[entry_idx])
            risk_raw = abs(entry_raw - or_mid)
            if entry_raw <= 0 or risk_raw <= 0:
                break
            entry = entry_raw * (1.0 + sign * slip)
            target = entry_raw + sign * config.target_r * risk_raw
            stop = or_mid
            exit_raw: float | None = None
            exit_reason = ""
            exit_idx = entry_idx
            for j in range(entry_idx, n):
                op, hi, lo, cl = float(o_arr[j]), float(h_arr[j]), float(l_arr[j]), float(c_arr[j])
                if direction == "LONG":
                    if op <= stop:
                        exit_raw, exit_reason = op, "stop_gap"
                    elif op >= target:
                        exit_raw, exit_reason = op, "target_gap"
                    elif lo <= stop and hi >= target:
                        exit_raw, exit_reason = stop, "stop_same_bar_conservative"
                    elif lo <= stop:
                        exit_raw, exit_reason = stop, "stop"
                    elif hi >= target:
                        exit_raw, exit_reason = target, "target"
                    elif config.vwap_exit and math.isfinite(vwap_arr[j]) and cl < float(vwap_arr[j]):
                        exit_raw, exit_reason = cl, "vwap_exit"
                else:
                    if op >= stop:
                        exit_raw, exit_reason = op, "stop_gap"
                    elif op <= target:
                        exit_raw, exit_reason = op, "target_gap"
                    elif hi >= stop and lo <= target:
                        exit_raw, exit_reason = stop, "stop_same_bar_conservative"
                    elif hi >= stop:
                        exit_raw, exit_reason = stop, "stop"
                    elif lo <= target:
                        exit_raw, exit_reason = target, "target"
                    elif config.vwap_exit and math.isfinite(vwap_arr[j]) and cl > float(vwap_arr[j]):
                        exit_raw, exit_reason = cl, "vwap_exit"
                if exit_raw is not None:
                    exit_idx = j
                    break
                if int(minutes_arr[j]) >= square_off_min:
                    exit_raw, exit_reason, exit_idx = cl, "square_off", j
                    break
            if exit_raw is None:
                last_idx = n - 1
                exit_raw, exit_reason, exit_idx = float(c_arr[last_idx]), "session_end", last_idx

            exit_adj = exit_raw * (1.0 - sign * slip)
            gross_per_unit = (exit_adj - entry) * sign
            fees_per_unit = entry * config.fee_bps / 10_000.0
            net_per_unit = gross_per_unit - fees_per_unit
            risk_after_slippage = abs(entry - stop)
            gross_r = (exit_raw - entry_raw) * sign / risk_raw
            net_r = net_per_unit / risk_after_slippage if risk_after_slippage > 0 else 0.0
            trades.append({
                "symbol": str(symbol).upper(),
                "date": str(day),
                "direction": direction,
                "setup": "ORB_VWAP",
                "signal_time": str(ts_arr[idx]),
                "entry_time": str(ts_arr[entry_idx]),
                "exit_time": str(ts_arr[exit_idx]),
                "or_high": round(or_high, 2),
                "or_low": round(or_low, 2),
                "or_mid": round(or_mid, 2),
                "signal_vwap": round(float(vwap), 2),
                "rel_volume": round(or_rvol, 2),
                "entry": round(entry, 3),
                "stop": round(stop, 3),
                "target": round(target, 3),
                "exit": round(exit_adj, 3),
                "exit_reason": exit_reason,
                "risk_per_unit": round(risk_after_slippage, 3),
                "gross_r": round(gross_r, 3),
                "net_r": round(net_r, 3),
                "net_pct": round(net_per_unit / entry * 100.0, 3) if entry else 0.0,
            })
            break  # one trade per symbol/day; first breakout only

    if not trades:
        warnings.append("No qualifying ORB+VWAP trades in supplied bars.")
    trades.sort(key=lambda t: (t["entry_time"], t["symbol"]))
    metrics = _metrics(trades)
    by_symbol: dict[str, dict[str, Any]] = {}
    for symbol in sorted({str(t["symbol"]) for t in trades}):
        subset = [t for t in trades if t["symbol"] == symbol]
        net = [float(t["net_r"]) for t in subset]
        by_symbol[symbol] = {
            "trades": len(subset),
            "win_rate_pct": round(sum(1 for r in net if r > 0) / len(net) * 100.0, 2) if net else None,
            "net_total_r": round(sum(net), 3),
        }
    cumulative = 0.0
    curve = []
    for t in trades:
        cumulative += float(t["net_r"])
        curve.append({"time": t["exit_time"], "cumulative_r": round(cumulative, 3)})
    return {
        "strategy": "ORB_VWAP",
        "config": {**asdict(config), "session_start": config.session_start.isoformat(),
                   "entry_cutoff": config.entry_cutoff.isoformat(), "square_off": config.square_off.isoformat()},
        "trade_count": len(trades),
        "metrics": metrics,
        "by_symbol": by_symbol,
        "trades": trades,
        "equity_curve_r": curve,
        "warnings": warnings,
    }
