"""Dry-run weekly 52-week extreme strategy (52W low = LONG, 52W high = SHORT).

Research-only, no orders/paper-book wiring. Uses the same RSI Cross continuous
futures DuckDB, weekly ISO resampling, next-week-open fills, ATR stops,
₹10L capital rules and suspect-corporate-action event filtering as the RSI Cross
dry runs.  This is a separate strategy module; it does not alter RSI Cross.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from engines.backtest.rsi_cross_strategy import (
    SeedCapitalRules,
    _atr_values,
    _summarize_trades,
    _to_bars,
    simulate_seed_capital,
)
from engines.rsi_cross.indicators import Bar, compute_indicators, resample_weekly


@dataclass(frozen=True)
class WeeklyExtremeConfig:
    name: str = "weekly_52w_extremes"
    timeframe: str = "1W"
    lookback_weeks: int = 52
    direction: str = "BOTH"  # LONG (52W low) | SHORT (52W high) | BOTH
    extreme_mode: str = "proximity"  # proximity | new_extreme
    proximity_pct: float = 3.0  # close within N% of trailing 52W low/high
    max_hold_bars: int = 12
    entry_timing: str = "next_open"  # next_open | signal_close (entry at weekly close)
    stop_mode: str = "atr"  # atr (entry +/- stop_atr*ATR) | sma (weekly price SMA14) | rsi_sma (opposite RSI/RSI-MA cross at close)
    stop_atr: float = 2.0
    atr_len: int = 14
    stop_sma_bars: int = 14
    require_rsi_cross: bool = False  # weekly RSI(14) crossover SMA(14) confirmation
    rsi_len: int = 14
    rsi_ma_len: int = 14
    extreme_window_weeks: int = 0  # 0 = extreme must be on signal bar; N = within last N weeks
    extreme_lag_weeks: int | None = None  # exact lag: extreme must be exactly N weeks before RSI cross
    slippage_bps: float = 3.0
    fee_bps: float = 5.0


def _simulate_extreme_trade(
    *,
    symbol: str,
    bars: Sequence[Bar],
    atr: Sequence[float | None],
    sma_stop_values: Sequence[float | None] | None,
    indicator: Sequence[Any] | None,
    signal_idx: int,
    direction: str,
    config: WeeklyExtremeConfig,
) -> dict[str, Any] | None:
    timing = str(config.entry_timing or "next_open").lower()
    if timing not in ("next_open", "signal_close"):
        raise ValueError(f"unsupported entry_timing: {config.entry_timing!r}")
    entry_idx = signal_idx + 1 if timing == "next_open" else signal_idx
    if entry_idx >= len(bars):
        return None
    entry_raw = float(bars[entry_idx].open) if timing == "next_open" else float(bars[entry_idx].close)
    atr_signal = atr[signal_idx]
    if entry_raw <= 0:
        return None
    slip = config.slippage_bps / 10_000.0
    fee_rate = config.fee_bps / 10_000.0
    sign = 1 if direction == "LONG" else -1
    stop_mode = str(config.stop_mode or "atr").lower()
    if stop_mode == "sma":
        sma_val = sma_stop_values[signal_idx] if sma_stop_values is not None and signal_idx < len(sma_stop_values) else None
        if sma_val is None or not math.isfinite(float(sma_val)) or float(sma_val) <= 0:
            return None
        stop_raw = float(sma_val)
        if direction == "LONG":
            if stop_raw >= entry_raw:
                return None
            entry_exec = entry_raw * (1.0 + slip)
            risk_per_unit = entry_exec - stop_raw
        else:
            if stop_raw <= entry_raw:
                return None
            entry_exec = entry_raw * (1.0 - slip)
            risk_per_unit = stop_raw - entry_exec
        if risk_per_unit <= 0:
            return None
    elif stop_mode == "rsi_sma":
        # Stop/exit is the opposite RSI/SMA(14) crossover at weekly close.
        # 2*ATR is used only as a risk-reference unit for sizing.
        if atr_signal is None or atr_signal <= 0:
            return None
        ref = float(config.stop_atr) * float(atr_signal)
        stop_raw = entry_raw - ref if direction == "LONG" else entry_raw + ref
        entry_exec = entry_raw * (1.0 + sign * slip)
        risk_per_unit = ref
        if risk_per_unit <= 0:
            return None
    else:
        if atr_signal is None or atr_signal <= 0:
            return None
        if direction == "LONG":
            stop_raw = entry_raw - float(config.stop_atr) * float(atr_signal)
            entry_exec = entry_raw * (1.0 + slip)
            risk_per_unit = entry_exec - stop_raw
            if stop_raw <= 0 or risk_per_unit <= 0:
                return None
        else:
            stop_raw = entry_raw + float(config.stop_atr) * float(atr_signal)
            entry_exec = entry_raw * (1.0 - slip)
            risk_per_unit = stop_raw - entry_exec
            if risk_per_unit <= 0:
                return None
    exit_idx = len(bars) - 1
    exit_raw = float(bars[exit_idx].close)
    exit_reason = "data_end"
    scan_start = entry_idx + 1 if timing == "signal_close" else entry_idx
    for j in range(scan_start, len(bars)):
        bar = bars[j]
        op, hi, lo, cl = float(bar.open), float(bar.high), float(bar.low), float(bar.close)
        if stop_mode != "rsi_sma":
            if direction == "LONG":
                if op <= stop_raw:
                    exit_idx, exit_raw, exit_reason = j, op, "stop_gap"
                    break
                if lo <= stop_raw:
                    exit_idx, exit_raw, exit_reason = j, stop_raw, "stop"
                    break
            else:
                if op >= stop_raw:
                    exit_idx, exit_raw, exit_reason = j, op, "stop_gap"
                    break
                if hi >= stop_raw:
                    exit_idx, exit_raw, exit_reason = j, stop_raw, "stop"
                    break
        elif indicator is not None and j < len(indicator):
            if direction == "LONG" and indicator[j].cross_dn:
                exit_idx, exit_raw, exit_reason = j, cl, "rsi_sma_stop"
                break
            if direction == "SHORT" and indicator[j].cross_up:
                exit_idx, exit_raw, exit_reason = j, cl, "rsi_sma_stop"
                break
        held = j - entry_idx if timing == "signal_close" else j - entry_idx + 1
        if held >= int(config.max_hold_bars):
            exit_idx, exit_raw, exit_reason = j, cl, "max_hold"
            break
    exit_exec = exit_raw * (1.0 - sign * slip)
    gross_return_pct = (exit_raw - entry_raw) * sign / entry_raw * 100.0
    net_return_pct = ((exit_exec - entry_exec) * sign / entry_exec - fee_rate) * 100.0
    net_r = ((exit_exec - entry_exec) * sign - entry_exec * fee_rate) / risk_per_unit
    return {
        "symbol": symbol,
        "timeframe": config.timeframe,
        "plan": config.name,
        "direction": direction,
        "signal_date": str(bars[signal_idx].date),
        "entry_date": str(bars[entry_idx].date),
        "exit_date": str(bars[exit_idx].date),
        "entry_raw": round(entry_raw, 4),
        "entry_exec": round(entry_exec, 4),
        "exit_raw": round(exit_raw, 4),
        "exit_exec": round(exit_exec, 4),
        "stop": round(stop_raw, 4),
        "atr": round(float(atr_signal), 4),
        "risk_per_unit": round(risk_per_unit, 4),
        "gross_return_pct": round(gross_return_pct, 3),
        "net_return_pct": round(net_return_pct, 3),
        "net_r": round(net_r, 3),
        "bars_held": int(exit_idx - entry_idx + (1 if timing == "next_open" else 0)),
        "exit_reason": exit_reason,
        "rsi_at_entry": None,
        "rsi_ma_at_entry": None,
        "fee_bps_effective": float(config.fee_bps),
    }


def run_weekly_extremes_plan(
    daily_history: pd.DataFrame,
    *,
    config: WeeklyExtremeConfig,
    capital_rules: SeedCapitalRules | None = None,
    symbols: Sequence[str] | None = None,
    suspect_dates_by_symbol: Mapping[str, Sequence[date]] | None = None,
) -> dict[str, Any]:
    rules = capital_rules or SeedCapitalRules()
    if str(config.direction or "").upper() not in ("LONG", "SHORT", "BOTH"):
        raise ValueError(f"unsupported direction: {config.direction!r}")
    if str(config.extreme_mode or "").lower() not in ("proximity", "new_extreme"):
        raise ValueError(f"unsupported extreme_mode: {config.extreme_mode!r}")
    frame = daily_history
    if symbols:
        wanted = {str(s).upper() for s in symbols}
        frame = frame[frame["symbol"].astype(str).str.upper().isin(wanted)]
    if frame.empty:
        return {"plan": config.name, "config": asdict(config), "trades": [], "metrics": _summarize_trades([])}
    lookback = max(5, int(config.lookback_weeks))
    all_trades: list[dict[str, Any]] = []
    suspects = suspect_dates_by_symbol or {}
    skipped_suspect = 0
    for symbol, group in frame.groupby("symbol", sort=True):
        daily_bars = _to_bars(group.sort_values("trade_date"))
        if len(daily_bars) < 60:
            continue
        bars = resample_weekly(daily_bars)
        if len(bars) < lookback + 2:
            continue
        atr = _atr_values(bars, config.atr_len)
        ind = compute_indicators(bars, rsi_len=config.rsi_len, ma_len=config.rsi_ma_len)
        sma_stop_values: list[float | None] = []
        if str(config.stop_mode).lower() == "sma":
            sma_stop_values = (
                pd.Series([b.close for b in bars], dtype=float)
                .rolling(int(config.stop_sma_bars), min_periods=int(config.stop_sma_bars))
                .mean()
                .tolist()
            )
        lows = [float(b.low) for b in bars]
        highs = [float(b.high) for b in bars]
        closes = [float(b.close) for b in bars]
        # Precompute per-bar 52W-low / 52W-high extreme flags.
        long_extreme = [False] * len(bars)
        short_extreme = [False] * len(bars)
        mode = str(config.extreme_mode).lower()
        tol = float(config.proximity_pct) / 100.0
        for i in range(lookback, len(bars)):
            if mode == "new_extreme":
                prior_low = min(lows[i - lookback: i])
                prior_high = max(highs[i - lookback: i])
                long_extreme[i] = lows[i] <= prior_low
                short_extreme[i] = highs[i] >= prior_high
            else:
                trailing_low = min(lows[i - lookback + 1: i + 1])
                trailing_high = max(highs[i - lookback + 1: i + 1])
                long_extreme[i] = closes[i] <= trailing_low * (1.0 + tol)
                short_extreme[i] = closes[i] >= trailing_high * (1.0 - tol)
        window = max(0, int(config.extreme_window_weeks))
        last_exit_idx = -1
        for idx in range(lookback, len(bars)):
            if idx <= last_exit_idx:
                continue
            lag = config.extreme_lag_weeks
            if lag is not None:
                lag_idx = idx - max(0, int(lag))
                long_ext = bool(lag_idx >= lookback and long_extreme[lag_idx])
                short_ext = bool(lag_idx >= lookback and short_extreme[lag_idx])
            else:
                recent_start = max(lookback, idx - window)
                long_ext = any(long_extreme[recent_start: idx + 1])
                short_ext = any(short_extreme[recent_start: idx + 1])
            if config.require_rsi_cross:
                long_sig = bool(long_ext and ind[idx].cross_up)
                short_sig = bool(short_ext and ind[idx].cross_dn)
            else:
                long_sig = bool(long_extreme[idx])
                short_sig = bool(short_extreme[idx])
            direction = None
            if config.direction in ("LONG", "BOTH") and long_sig:
                direction = "LONG"
            elif config.direction in ("SHORT", "BOTH") and short_sig:
                direction = "SHORT"
            if direction is None:
                continue
            trade = _simulate_extreme_trade(
                symbol=str(symbol), bars=bars, atr=atr, sma_stop_values=sma_stop_values,
                indicator=ind, signal_idx=idx, direction=direction, config=config,
            )
            if trade is None:
                continue
            symbol_suspects = suspects.get(str(symbol).upper()) or []
            if symbol_suspects:
                ws = date.fromisoformat(trade["signal_date"]) - timedelta(days=120)
                we = date.fromisoformat(trade["exit_date"]) + timedelta(days=15)
                if any(ws <= d <= we for d in symbol_suspects):
                    skipped_suspect += 1
                    continue
            exit_idx = next((i for i, b in enumerate(bars) if str(b.date) == str(trade["exit_date"])), idx)
            last_exit_idx = max(last_exit_idx, exit_idx)
            all_trades.append(trade)
    all_trades.sort(key=lambda t: (t["entry_date"], t["symbol"]))
    metrics = _summarize_trades(all_trades)
    portfolio = simulate_seed_capital(all_trades, rules)
    return {
        "plan": config.name,
        "config": asdict(config),
        "metrics": metrics,
        "capital": {k: v for k, v in portfolio.items() if k != "trades"},
        "skipped_suspect_trades": skipped_suspect,
        "trades": all_trades,
        "portfolio_trades": portfolio["trades"],
    }
