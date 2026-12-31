"""Scenario 2 dry-run: previous-bar RSI cross + next-bar candle breakout.

Rules:
* previous closed bar: RSI(14) crosses above SMA(14 of RSI) -> LONG setup;
  crosses below -> SHORT setup.
* current bar must trade through previous bar's high +0.5% (LONG) or
  previous bar's low -0.5% (SHORT); entry at trigger (or open if gapped beyond).
* initial stop = weekly/daily/monthly SMA(14) of price at the signal bar
  (or optional RSI-SMA14 opposite-cross exit); max hold 12 bars.
* next-bar/trigger-bar conservative stop handling, costs, suspect-event filter
  and ₹10L capital rules are identical to the other dry-run modules.
Research-only; no orders/paper-book wiring.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any, Mapping, Sequence

import pandas as pd

from engines.backtest.rsi_cross_strategy import (
    SeedCapitalRules,
    _atr_values,
    _summarize_trades,
    _to_bars,
    simulate_seed_capital,
)
from engines.rsi_cross.indicators import (
    Bar,
    compute_indicators,
    resample_daily_bars,
    resample_weekly,
)


@dataclass(frozen=True)
class RsiBreakoutConfig:
    name: str = "rsi_cross_breakout"
    timeframe: str = "1W"  # 1D | 1W | 1M
    rsi_len: int = 14
    ma_len: int = 14
    breakout_buffer_pct: float = 0.5
    stop_mode: str = "price_sma"  # price_sma | rsi_sma | price_sma_close | prev_extreme
    stop_sma_bars: int = 14
    stop_atr: float = 2.0
    atr_len: int = 14
    max_hold_bars: int | None = 12
    direction: str = "BOTH"  # LONG | SHORT | BOTH
    slippage_bps: float = 3.0
    fee_bps: float = 5.0
    allow_overlapping_same_symbol: bool = False


def _timing_tf(tf: str) -> str:
    v = str(tf or "1W").upper()
    return v if v in ("1D", "1W", "1M") else "1W"


def _resample_for_timeframe(daily_bars: Sequence[Bar], tf: str) -> list[Bar]:
    if tf == "1D":
        return list(daily_bars)
    if tf == "1W":
        return resample_weekly(list(daily_bars))
    return resample_daily_bars(list(daily_bars), "1M")


def _simulate_breakout_trade(
    *,
    symbol: str,
    bars: Sequence[Bar],
    indicator: Sequence[Any],
    sma_stop_values: Sequence[float | None],
    atr: Sequence[float | None],
    signal_idx: int,
    direction: str,
    config: RsiBreakoutConfig,
) -> dict[str, Any] | None:
    entry_idx = signal_idx + 1
    if entry_idx >= len(bars):
        return None
    prev = bars[signal_idx]
    bar = bars[entry_idx]
    buf = float(config.breakout_buffer_pct) / 100.0
    slip = config.slippage_bps / 10_000.0
    fee_rate = config.fee_bps / 10_000.0
    sign = 1 if direction == "LONG" else -1
    if direction == "LONG":
        trigger = float(prev.high) * (1.0 + buf)
        if float(bar.high) < trigger:
            return None
        entry_raw = max(float(bar.open), trigger)
        entry_exec = entry_raw * (1.0 + slip)
    else:
        trigger = float(prev.low) * (1.0 - buf)
        if float(bar.low) > trigger:
            return None
        entry_raw = min(float(bar.open), trigger)
        entry_exec = entry_raw * (1.0 - slip)
    if entry_raw <= 0:
        return None
    stop_mode = str(config.stop_mode or "price_sma").lower()
    if stop_mode == "price_sma":
        sma_val = sma_stop_values[signal_idx] if signal_idx < len(sma_stop_values) else None
        if sma_val is None or not math.isfinite(float(sma_val)) or float(sma_val) <= 0:
            return None
        stop_raw = float(sma_val)
        if direction == "LONG":
            if stop_raw >= entry_raw:
                return None
            risk_per_unit = entry_exec - stop_raw
        else:
            if stop_raw <= entry_raw:
                return None
            risk_per_unit = stop_raw - entry_exec
        if risk_per_unit <= 0:
            return None
    elif stop_mode == "prev_extreme":
        stop_raw = float(prev.low) if direction == "LONG" else float(prev.high)
        if direction == "LONG":
            if stop_raw >= entry_raw:
                return None
            risk_per_unit = entry_exec - stop_raw
        else:
            if stop_raw <= entry_raw:
                return None
            risk_per_unit = stop_raw - entry_exec
        if risk_per_unit <= 0:
            return None
    elif stop_mode == "price_sma_close":
        # Exit-only mode: no intrabar stop; exit at weekly close on price/SMA14 cross.
        atr_signal = atr[signal_idx]
        if atr_signal is None or atr_signal <= 0:
            return None
        ref = float(config.stop_atr) * float(atr_signal)
        stop_raw = entry_raw - ref if direction == "LONG" else entry_raw + ref
        risk_per_unit = ref
    else:
        atr_signal = atr[signal_idx]
        if atr_signal is None or atr_signal <= 0:
            return None
        ref = float(config.stop_atr) * float(atr_signal)
        stop_raw = entry_raw - ref if direction == "LONG" else entry_raw + ref
        risk_per_unit = ref
    exit_idx = len(bars) - 1
    exit_raw = float(bars[exit_idx].close)
    exit_reason = "data_end"
    for j in range(entry_idx, len(bars)):
        b = bars[j]
        op, hi, lo, cl = float(b.open), float(b.high), float(b.low), float(b.close)
        if stop_mode not in ("rsi_sma", "price_sma_close"):
            if direction == "LONG":
                if j == entry_idx:
                    if lo <= stop_raw:
                        exit_idx, exit_raw, exit_reason = j, stop_raw, "stop"
                        break
                elif op <= stop_raw:
                    exit_idx, exit_raw, exit_reason = j, op, "stop_gap"
                    break
                elif lo <= stop_raw:
                    exit_idx, exit_raw, exit_reason = j, stop_raw, "stop"
                    break
            else:
                if j == entry_idx:
                    if hi >= stop_raw:
                        exit_idx, exit_raw, exit_reason = j, stop_raw, "stop"
                        break
                elif op >= stop_raw:
                    exit_idx, exit_raw, exit_reason = j, op, "stop_gap"
                    break
                elif hi >= stop_raw:
                    exit_idx, exit_raw, exit_reason = j, stop_raw, "stop"
                    break
        elif stop_mode == "price_sma_close":
            sma_j = sma_stop_values[j] if j < len(sma_stop_values) else None
            if sma_j is not None and math.isfinite(float(sma_j)) and float(sma_j) > 0:
                if direction == "LONG" and cl < float(sma_j):
                    exit_idx, exit_raw, exit_reason = j, cl, "price_sma_close_exit"
                    break
                if direction == "SHORT" and cl > float(sma_j):
                    exit_idx, exit_raw, exit_reason = j, cl, "price_sma_close_exit"
                    break
        else:
            if j > entry_idx and j < len(indicator):
                if direction == "LONG" and indicator[j].cross_dn:
                    exit_idx, exit_raw, exit_reason = j, cl, "rsi_sma_stop"
                    break
                if direction == "SHORT" and indicator[j].cross_up:
                    exit_idx, exit_raw, exit_reason = j, cl, "rsi_sma_stop"
                    break
        held = j - entry_idx + 1
        if config.max_hold_bars and int(config.max_hold_bars) > 0 and held >= int(config.max_hold_bars):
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
        "signal_date": str(prev.date),
        "entry_date": str(bars[entry_idx].date),
        "exit_date": str(bars[exit_idx].date),
        "trigger": round(trigger, 4),
        "entry_raw": round(entry_raw, 4),
        "entry_exec": round(entry_exec, 4),
        "exit_raw": round(exit_raw, 4),
        "exit_exec": round(exit_exec, 4),
        "stop": round(stop_raw, 4),
        "risk_per_unit": round(risk_per_unit, 4),
        "gross_return_pct": round(gross_return_pct, 3),
        "net_return_pct": round(net_return_pct, 3),
        "net_r": round(net_r, 3),
        "bars_held": int(exit_idx - entry_idx + 1),
        "exit_reason": exit_reason,
        "rsi_at_entry": round(float(indicator[signal_idx].rsi), 2) if indicator[signal_idx].rsi is not None else None,
        "rsi_ma_at_entry": round(float(indicator[signal_idx].rsi_ma), 2) if indicator[signal_idx].rsi_ma is not None else None,
        "fee_bps_effective": float(config.fee_bps),
    }


def run_rsi_breakout_plan(
    daily_history: pd.DataFrame,
    *,
    config: RsiBreakoutConfig,
    capital_rules: SeedCapitalRules | None = None,
    symbols: Sequence[str] | None = None,
    suspect_dates_by_symbol: Mapping[str, Sequence[date]] | None = None,
) -> dict[str, Any]:
    rules = capital_rules or SeedCapitalRules()
    tf = _timing_tf(config.timeframe)
    direction_mode = str(config.direction or "BOTH").upper()
    if direction_mode not in ("LONG", "SHORT", "BOTH"):
        raise ValueError(f"unsupported direction: {config.direction!r}")
    frame = daily_history
    if symbols:
        wanted = {str(s).upper() for s in symbols}
        frame = frame[frame["symbol"].astype(str).str.upper().isin(wanted)]
    if frame.empty:
        return {"plan": config.name, "config": asdict(config), "trades": [], "metrics": _summarize_trades([])}
    suspects = suspect_dates_by_symbol or {}
    all_trades: list[dict[str, Any]] = []
    skipped_suspect = 0
    for symbol, group in frame.groupby("symbol", sort=True):
        daily_bars = _to_bars(group.sort_values("trade_date"))
        if len(daily_bars) < 60:
            continue
        bars = _resample_for_timeframe(daily_bars, tf)
        if len(bars) < max(35, config.rsi_len + config.ma_len + 2):
            continue
        ind = compute_indicators(bars, rsi_len=config.rsi_len, ma_len=config.ma_len)
        sma_values = (
            pd.Series([b.close for b in bars], dtype=float)
            .rolling(int(config.stop_sma_bars), min_periods=int(config.stop_sma_bars))
            .mean()
            .tolist()
        )
        atr = _atr_values(bars, config.atr_len)
        last_exit_idx = -1
        for sig_idx in range(1, len(bars) - 1):
            if not config.allow_overlapping_same_symbol and sig_idx <= last_exit_idx:
                continue
            bar_sig = ind[sig_idx]
            direction = None
            if direction_mode in ("LONG", "BOTH") and bar_sig.cross_up:
                direction = "LONG"
            elif direction_mode in ("SHORT", "BOTH") and bar_sig.cross_dn:
                direction = "SHORT"
            if direction is None:
                continue
            trade = _simulate_breakout_trade(
                symbol=str(symbol), bars=bars, indicator=ind,
                sma_stop_values=sma_values, atr=atr,
                signal_idx=sig_idx, direction=direction, config=config,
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
            exit_idx = next((i for i, b in enumerate(bars) if str(b.date) == str(trade["exit_date"])), sig_idx)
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
