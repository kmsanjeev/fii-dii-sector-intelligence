"""Dry-run backtest engine for RSI Cross strategies under ₹10L seed-capital rules.

Research-only: no orders, no paper-book wiring.  Signals use the platform's
existing TradingView-style RSI(14) + SMA(14 of RSI) cross definitions from
``engines.rsi_cross.indicators`` on the RSI Cross continuous-futures DuckDB.

Execution assumptions (deliberately conservative):
* signal evaluated on a closed bar, fill at the NEXT bar open;
* stop is checked before a cross-down exit on the same bar;
* gap through stop fills at the open;
* slippage on entry and exit + round-trip bps fee estimate;
* long-only (cash-equity style) sizing under seed-capital risk rules; no
  leverage, no averaging, max concurrent positions / open-risk / notional caps.
* capital simulation uses integer shares (cash-equity mode) so the ₹10 lakh
  rules can be evaluated without the stock-futures minimum-lot distortion.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import pandas as pd

from engines.common import config as cfg
from engines.rsi_cross.indicators import (
    Bar,
    IndicatorBar,
    compute_indicators,
    resample_daily_bars,
    resample_weekly,
)


@dataclass(frozen=True)
class RsiCrossPlanConfig:
    name: str = "rsi_weekly"
    timeframe: str = "1W"  # 1D | 1W | 1M
    rsi_len: int = 14
    ma_len: int = 14
    max_hold_bars: int = 12
    stop_atr: float = 2.0
    atr_len: int = 14
    require_nifty_above_sma200: bool = False
    higher_tf_trend: str | None = None  # e.g. "1W" for daily multi-timeframe plan
    min_entry_rsi: float | None = None
    max_entry_rsi: float | None = None
    require_sma_bars: int | None = None  # signal close must be above SMA(n) of bars
    min_volume_ratio: float | None = None  # signal bar volume / mean(prior N bars)
    volume_lookback: int = 20
    require_breadth_min_pct: float | None = None  # % of universe above 200D SMA
    min_adx: float | None = None  # ADX(adx_len) at signal must be >= this
    adx_len: int = 14
    take_profit_r: float | None = None
    breakeven_after_r: float | None = None
    slippage_bps: float = 3.0
    fee_bps: float = 5.0
    direction: str = "LONG"  # LONG | SHORT | BOTH
    allow_overlapping_same_symbol: bool = False


@dataclass(frozen=True)
class SeedCapitalRules:
    capital_inr: float = 1_000_000.0
    risk_per_trade_pct: float = 0.5
    max_open_positions: int = 3
    max_open_risk_pct: float = 1.5
    max_position_notional_pct: float = 20.0
    entry_ranking: str = "symbol"  # symbol | rsi_gap_desc | rsi_asc | rsi_desc | risk_pct_asc
    short_margin_pct: float = 20.0  # futures-style margin reserved for SHORT positions


def _norm_tf(tf: str) -> str:
    value = str(tf or "1D").strip().upper()
    return value if value in ("1D", "1W", "1M") else "1D"


def load_futures_history(db_path: Path | str | None = None) -> pd.DataFrame:
    """Read continuous futures daily bars from the RSI Cross DuckDB store."""
    import duckdb

    path = Path(db_path or cfg.RSI_CROSS_DB)
    if not path.exists():
        raise FileNotFoundError(f"RSI Cross database not found: {path}")
    con = duckdb.connect(str(path), read_only=True)
    try:
        frame = con.execute(
            "SELECT symbol, trade_date, open, high, low, close, volume, oi "
            "FROM futures_bars ORDER BY symbol, trade_date"
        ).fetchdf()
    finally:
        con.close()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.date
    return frame


def load_suspect_events(db_path: Path | str | None = None) -> dict[str, list[date]]:
    """Builder-flagged suspect-drop events per symbol (possible unadjusted actions)."""
    import json

    import duckdb

    path = Path(db_path or cfg.RSI_CROSS_DB)
    if not path.exists():
        return {}
    out: dict[str, list[date]] = {}
    try:
        con = duckdb.connect(str(path), read_only=True)
        try:
            row = con.execute("SELECT value FROM meta WHERE key = 'suspect_drops'").fetchone()
        finally:
            con.close()
        raw = json.loads(row[0]) if row and row[0] else []
        for item in raw:
            if not isinstance(item, dict):
                continue
            symbol = str(item.get("symbol") or "").upper()
            raw_date = str(item.get("date") or "")[:10]
            if not symbol or not raw_date:
                continue
            try:
                out.setdefault(symbol, []).append(date.fromisoformat(raw_date))
            except ValueError:
                continue
    except Exception:  # noqa: BLE001 - metadata is advisory
        return {}
    return out


def load_suspect_symbols(db_path: Path | str | None = None) -> set[str]:
    """Symbols flagged by the builder for possible unadjusted corporate actions."""
    return set(load_suspect_events(db_path))


def load_nifty_regime(db_path: Path | str | None = None) -> tuple[list[date], list[bool]]:
    """Return sorted dates and whether NIFTY close > SMA200 (known at close)."""
    import duckdb

    path = Path(db_path or cfg.RSI_CROSS_DB)
    con = duckdb.connect(str(path), read_only=True)
    try:
        frame = con.execute("SELECT trade_date, close FROM nifty_daily ORDER BY trade_date").fetchdf()
    finally:
        con.close()
    if frame.empty:
        return [], []
    frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.date
    frame["sma200"] = pd.to_numeric(frame["close"], errors="coerce").rolling(200, min_periods=200).mean()
    dates = frame["trade_date"].tolist()
    flags = [
        bool(pd.notna(c) and pd.notna(s) and c > s)
        for c, s in zip(frame["close"], frame["sma200"])
    ]
    return dates, flags


def _regime_at(day: date, dates: Sequence[date], flags: Sequence[bool]) -> bool:
    if not dates:
        return False
    idx = bisect.bisect_right(dates, day) - 1
    return bool(flags[idx]) if idx >= 0 else False


def _atr_values(bars: Sequence[Bar], length: int = 14) -> list[float | None]:
    n = len(bars)
    out: list[float | None] = [None] * n
    if n == 0 or length <= 0:
        return out
    trs: list[float] = [0.0] * n
    for i, bar in enumerate(bars):
        if i == 0:
            trs[i] = max(0.0, bar.high - bar.low)
        else:
            prev = bars[i - 1].close
            trs[i] = max(bar.high - bar.low, abs(bar.high - prev), abs(bar.low - prev))
    if n < length:
        return out
    atr = sum(trs[:length]) / length
    out[length - 1] = atr
    for i in range(length, n):
        atr = (atr * (length - 1) + trs[i]) / length
        out[i] = atr
    return out


def _adx_values(bars: Sequence[Bar], length: int = 14) -> list[float | None]:
    """Wilder ADX(length) aligned to bars; None until enough history exists."""
    n = len(bars)
    out: list[float | None] = [None] * n
    length = max(1, int(length))
    if n < 2 * length + 1:
        return out
    trs = [0.0] * n
    plus_dm = [0.0] * n
    minus_dm = [0.0] * n
    for i in range(1, n):
        hi, lo, prev_hi, prev_lo, prev_close = (
            float(bars[i].high), float(bars[i].low),
            float(bars[i - 1].high), float(bars[i - 1].low), float(bars[i - 1].close),
        )
        trs[i] = max(hi - lo, abs(hi - prev_close), abs(lo - prev_close))
        up = hi - prev_hi
        down = prev_lo - lo
        plus_dm[i] = up if (up > down and up > 0) else 0.0
        minus_dm[i] = down if (down > up and down > 0) else 0.0
    sm_tr = sum(trs[1:length + 1])
    sm_pdm = sum(plus_dm[1:length + 1])
    sm_mdm = sum(minus_dm[1:length + 1])
    dx_values: list[tuple[int, float]] = []

    def _dx(tr: float, pdm: float, mdm: float) -> float:
        if tr <= 0:
            return 0.0
        pdi = 100.0 * pdm / tr
        mdi = 100.0 * mdm / tr
        total = pdi + mdi
        return (100.0 * abs(pdi - mdi) / total) if total > 0 else 0.0

    dx_values.append((length, _dx(sm_tr, sm_pdm, sm_mdm)))
    for i in range(length + 1, n):
        sm_tr = sm_tr - sm_tr / length + trs[i]
        sm_pdm = sm_pdm - sm_pdm / length + plus_dm[i]
        sm_mdm = sm_mdm - sm_mdm / length + minus_dm[i]
        dx_values.append((i, _dx(sm_tr, sm_pdm, sm_mdm)))
    if len(dx_values) < length:
        return out
    first_adx = sum(v for _, v in dx_values[:length]) / length
    first_idx = dx_values[length - 1][0]
    out[first_idx] = first_adx
    adx = first_adx
    for idx, dx in dx_values[length:]:
        adx = (adx * (length - 1) + dx) / length
        out[idx] = adx
    return out


def _to_bars(group: pd.DataFrame) -> list[Bar]:
    bars: list[Bar] = []
    for row in group.itertuples(index=False):
        oi = None if pd.isna(row.oi) else float(row.oi)
        bars.append(Bar(
            date=row.trade_date,
            open=float(row.open),
            high=float(row.high),
            low=float(row.low),
            close=float(row.close),
            volume=float(row.volume or 0.0),
            oi=oi,
        ))
    return bars


def _higher_tf_trend_map(daily_bars: Sequence[Bar], higher_tf: str) -> tuple[list[date], list[bool]]:
    """Weekly/monthly RSI>MA state keyed by period-end date (no look-ahead)."""
    if higher_tf == "1W":
        htf_bars = resample_weekly(list(daily_bars))
    else:
        htf_bars = resample_daily_bars(list(daily_bars), higher_tf)
    ind = compute_indicators(htf_bars)
    dates: list[date] = []
    flags: list[bool] = []
    for bar in ind:
        if bar.rsi is None or bar.rsi_ma is None:
            dates.append(bar.date)
            flags.append(False)
        else:
            dates.append(bar.date)
            flags.append(bool(bar.rsi > bar.rsi_ma))
    return dates, flags


def _trend_at(day: date, dates: Sequence[date], flags: Sequence[bool]) -> bool:
    if not dates:
        return False
    idx = bisect.bisect_right(dates, day) - 1
    return bool(flags[idx]) if idx >= 0 else False


def _value_at(day: date, dates: Sequence[date], values: Sequence[float]) -> float | None:
    if not dates:
        return None
    idx = bisect.bisect_right(dates, day) - 1
    if idx < 0:
        return None
    value = values[idx]
    return float(value) if value is not None and not (isinstance(value, float) and math.isnan(value)) else None


def _simulate_trade(
    *,
    symbol: str,
    bars: Sequence[Bar],
    indicator: Sequence[IndicatorBar],
    atr: Sequence[float | None],
    signal_idx: int,
    config: RsiCrossPlanConfig,
) -> dict[str, Any] | None:
    """Simulate one long trade from a cross-up signal at next bar open."""
    entry_idx = signal_idx + 1
    if entry_idx >= len(bars):
        return None
    entry_bar = bars[entry_idx]
    entry_raw = float(entry_bar.open)
    atr_signal = atr[signal_idx]
    if entry_raw <= 0 or atr_signal is None or atr_signal <= 0:
        return None
    stop_raw = entry_raw - float(config.stop_atr) * float(atr_signal)
    if stop_raw <= 0 or stop_raw >= entry_raw:
        return None
    slip = config.slippage_bps / 10_000.0
    fee_rate = config.fee_bps / 10_000.0
    entry_exec = entry_raw * (1.0 + slip)
    risk_per_unit = entry_exec - stop_raw
    if risk_per_unit <= 0:
        return None

    exit_idx = len(bars) - 1
    exit_raw = float(bars[exit_idx].close)
    exit_reason = "data_end"
    stop_cur = stop_raw
    target_raw = (
        entry_exec + float(config.take_profit_r) * risk_per_unit
        if config.take_profit_r is not None and float(config.take_profit_r) > 0
        else None
    )
    breakeven_level = (
        entry_exec + float(config.breakeven_after_r) * risk_per_unit
        if config.breakeven_after_r is not None and float(config.breakeven_after_r) > 0
        else None
    )
    for j in range(entry_idx, len(bars)):
        bar = bars[j]
        op, hi, lo, cl = float(bar.open), float(bar.high), float(bar.low), float(bar.close)
        # Stop-first conservatism, gaps fill at the open.
        if op <= stop_cur:
            exit_idx, exit_raw, exit_reason = j, op, "stop_gap"
            break
        if lo <= stop_cur:
            exit_idx, exit_raw = j, stop_cur
            exit_reason = "breakeven_stop" if stop_cur >= entry_exec else "stop"
            break
        if target_raw is not None and op >= target_raw:
            exit_idx, exit_raw, exit_reason = j, op, "target_gap"
            break
        if target_raw is not None and hi >= target_raw:
            exit_idx, exit_raw, exit_reason = j, target_raw, "target"
            break
        held = j - entry_idx + 1
        # Cross-down is a signal at close -> exit at next bar open.
        if indicator[j].cross_dn and j + 1 < len(bars):
            exit_idx = j + 1
            exit_raw = float(bars[j + 1].open)
            exit_reason = "cross_down_exit"
            break
        if held >= int(config.max_hold_bars):
            exit_idx, exit_raw, exit_reason = j, cl, "max_hold"
            break
        # Move stop to breakeven for subsequent bars after the threshold is touched.
        if breakeven_level is not None and hi >= breakeven_level and stop_cur < entry_exec:
            stop_cur = entry_exec
    exit_exec = exit_raw * (1.0 - slip)
    gross_return_pct = (exit_raw / entry_raw - 1.0) * 100.0
    net_return_pct = ((exit_exec - entry_exec) / entry_exec - fee_rate) * 100.0
    net_r = ((exit_exec - entry_exec) - entry_exec * fee_rate) / risk_per_unit
    return {
        "symbol": symbol,
        "timeframe": config.timeframe,
        "plan": config.name,
        "direction": "LONG",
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
        "bars_held": int(exit_idx - entry_idx + 1),
        "exit_reason": exit_reason,
        "rsi_at_entry": round(float(indicator[signal_idx].rsi), 2) if indicator[signal_idx].rsi is not None else None,
        "rsi_ma_at_entry": round(float(indicator[signal_idx].rsi_ma), 2) if indicator[signal_idx].rsi_ma is not None else None,
    }


def _simulate_short_trade(
    *,
    symbol: str,
    bars: Sequence[Bar],
    indicator: Sequence[IndicatorBar],
    atr: Sequence[float | None],
    signal_idx: int,
    config: RsiCrossPlanConfig,
) -> dict[str, Any] | None:
    """Simulate one short trade from a cross-down signal at next bar open."""
    entry_idx = signal_idx + 1
    if entry_idx >= len(bars):
        return None
    entry_raw = float(bars[entry_idx].open)
    atr_signal = atr[signal_idx]
    if entry_raw <= 0 or atr_signal is None or atr_signal <= 0:
        return None
    stop_raw = entry_raw + float(config.stop_atr) * float(atr_signal)
    if stop_raw <= entry_raw:
        return None
    slip = config.slippage_bps / 10_000.0
    fee_rate = config.fee_bps / 10_000.0
    entry_exec = entry_raw * (1.0 - slip)
    risk_per_unit = stop_raw - entry_exec
    if risk_per_unit <= 0 or entry_exec <= 0:
        return None

    exit_idx = len(bars) - 1
    exit_raw = float(bars[exit_idx].close)
    exit_reason = "data_end"
    stop_cur = stop_raw
    target_raw = (
        entry_exec - float(config.take_profit_r) * risk_per_unit
        if config.take_profit_r is not None and float(config.take_profit_r) > 0
        else None
    )
    breakeven_level = (
        entry_exec - float(config.breakeven_after_r) * risk_per_unit
        if config.breakeven_after_r is not None and float(config.breakeven_after_r) > 0
        else None
    )
    for j in range(entry_idx, len(bars)):
        bar = bars[j]
        op, hi, lo, cl = float(bar.open), float(bar.high), float(bar.low), float(bar.close)
        # Stop-first conservatism for shorts.
        if op >= stop_cur:
            exit_idx, exit_raw, exit_reason = j, op, "stop_gap"
            break
        if hi >= stop_cur:
            exit_idx, exit_raw = j, stop_cur
            exit_reason = "breakeven_stop" if stop_cur <= entry_exec else "stop"
            break
        if target_raw is not None and op <= target_raw:
            exit_idx, exit_raw, exit_reason = j, op, "target_gap"
            break
        if target_raw is not None and lo <= target_raw:
            exit_idx, exit_raw, exit_reason = j, target_raw, "target"
            break
        held = j - entry_idx + 1
        # Cross-up is a signal at close -> exit at next bar open (cover short).
        if indicator[j].cross_up and j + 1 < len(bars):
            exit_idx = j + 1
            exit_raw = float(bars[j + 1].open)
            exit_reason = "cross_up_exit"
            break
        if held >= int(config.max_hold_bars):
            exit_idx, exit_raw, exit_reason = j, cl, "max_hold"
            break
        if breakeven_level is not None and lo <= breakeven_level and stop_cur > entry_exec:
            stop_cur = entry_exec
    exit_exec = exit_raw * (1.0 + slip)
    gross_return_pct = (entry_raw - exit_raw) / entry_raw * 100.0
    net_return_pct = ((entry_exec - exit_exec) / entry_exec - fee_rate) * 100.0
    net_r = ((entry_exec - exit_exec) - entry_exec * fee_rate) / risk_per_unit
    return {
        "symbol": symbol,
        "timeframe": config.timeframe,
        "plan": config.name,
        "direction": "SHORT",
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
        "bars_held": int(exit_idx - entry_idx + 1),
        "exit_reason": exit_reason,
        "rsi_at_entry": round(float(indicator[signal_idx].rsi), 2) if indicator[signal_idx].rsi is not None else None,
        "rsi_ma_at_entry": round(float(indicator[signal_idx].rsi_ma), 2) if indicator[signal_idx].rsi_ma is not None else None,
    }


def _summarize_trades(trades: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if not trades:
        return {
            "trades": 0, "wins": 0, "losses": 0, "win_rate_pct": None,
            "gross_win_rate_pct": None, "avg_net_return_pct": None,
            "median_net_return_pct": None, "total_r": 0.0, "expectancy_r": None,
            "profit_factor": None, "max_drawdown_r": 0.0, "avg_bars_held": None,
        }
    ordered = sorted(trades, key=lambda t: (str(t.get("entry_date") or ""), str(t.get("symbol") or "")))
    rets = [float(t.get("net_return_pct") or 0.0) for t in ordered]
    gross_rets = [float(t.get("gross_return_pct") or 0.0) for t in ordered]
    rs = [float(t.get("net_r") or 0.0) for t in ordered]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r < 0]
    cum = 0.0
    peak = 0.0
    dd = 0.0
    for r in rs:
        cum += r
        peak = max(peak, cum)
        dd = max(dd, peak - cum)
    win_ret = [x for x in rets if x > 0]
    loss_ret = [x for x in rets if x < 0]
    return {
        "trades": len(ordered),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / len(ordered) * 100.0, 2),
        "gross_win_rate_pct": round(sum(1 for x in gross_rets if x > 0) / len(gross_rets) * 100.0, 2),
        "avg_net_return_pct": round(sum(rets) / len(rets), 3),
        "median_net_return_pct": round(float(np.median(rets)), 3),
        "avg_win_return_pct": round(sum(win_ret) / len(win_ret), 3) if win_ret else None,
        "avg_loss_return_pct": round(sum(loss_ret) / len(loss_ret), 3) if loss_ret else None,
        "total_r": round(sum(rs), 3),
        "expectancy_r": round(sum(rs) / len(rs), 3),
        "profit_factor": round(sum(wins) / abs(sum(losses)), 2) if losses else None,
        "max_drawdown_r": round(dd, 3),
        "avg_bars_held": round(sum(int(t.get("bars_held") or 0) for t in ordered) / len(ordered), 2),
    }


def simulate_seed_capital(
    trades: Sequence[Mapping[str, Any]],
    rules: SeedCapitalRules,
) -> dict[str, Any]:
    """Chronological long-only cash-equity capital simulation under ₹10L rules."""
    if not trades:
        return {
            "rules": asdict(rules), "taken": 0, "skipped": 0,
            "starting_capital_inr": rules.capital_inr, "ending_capital_inr": rules.capital_inr,
            "net_pnl_inr": 0.0, "return_pct": 0.0, "max_drawdown_pct": 0.0,
            "wins": 0, "losses": 0, "win_rate_pct": None, "trades": [], "skip_reasons": {},
        }
    entries_by_day: dict[str, list[Mapping[str, Any]]] = {}
    exit_days: set[str] = set()
    for t in trades:
        entries_by_day.setdefault(str(t["entry_date"]), []).append(t)
        exit_days.add(str(t["exit_date"]))
    all_days = sorted(set(entries_by_day) | exit_days)
    cash = float(rules.capital_inr)
    open_positions: list[dict[str, Any]] = []
    closed: list[dict[str, Any]] = []
    skipped: dict[str, int] = {}
    peak_equity = cash
    max_dd_pct = 0.0
    fee_rate = 5.0 / 10_000.0  # overridden per trade? uses plan fee embedded? keep default
    fee_rate = float(trades[0].get("fee_bps_effective", 5.0)) / 10_000.0

    def skip(reason: str) -> None:
        skipped[reason] = skipped.get(reason, 0) + 1

    for day in all_days:
        # 1) Exits first (free cash and slots before same-day entries).
        still_open: list[dict[str, Any]] = []
        for pos in open_positions:
            if str(pos["exit_date"]) <= day:
                if pos.get("direction") == "SHORT":
                    pnl = pos["qty"] * (float(pos["entry_exec"]) - float(pos["exit_exec"])) - pos["fee_inr"]
                    cash += pos["reserved_cash"] + pnl
                else:
                    proceeds = pos["qty"] * float(pos["exit_exec"]) - pos["fee_inr"]
                    cash += proceeds
                    pnl = proceeds - pos["qty"] * float(pos["entry_exec"])
                closed.append({
                    **{k: pos[k] for k in (
                        "symbol", "plan", "direction", "entry_date", "exit_date", "entry_exec", "exit_exec",
                        "qty", "planned_risk_inr", "net_r", "exit_reason",
                    )},
                    "realized_pnl_inr": round(pnl, 2),
                })
            else:
                still_open.append(pos)
        open_positions = still_open
        equity = cash + sum(p["reserved_cash"] for p in open_positions)
        peak_equity = max(peak_equity, equity)
        max_dd_pct = max(max_dd_pct, (peak_equity - equity) / peak_equity * 100.0 if peak_equity > 0 else 0.0)

        # 2) Entries on this day, ordered by the configured deterministic rule.
        def _rank_key(t: Mapping[str, Any]) -> tuple:
            mode = str(rules.entry_ranking or "symbol")
            rsi = float(t.get("rsi_at_entry") if t.get("rsi_at_entry") is not None else 0.0)
            rsi_ma = float(t.get("rsi_ma_at_entry") if t.get("rsi_ma_at_entry") is not None else 0.0)
            risk_pct = float(t.get("risk_per_unit") or 0.0) / max(1e-9, float(t.get("entry_exec") or 1.0))
            sym = str(t.get("symbol") or "")
            if mode == "rsi_gap_desc":
                gap = (rsi_ma - rsi) if str(t.get("direction") or "LONG").upper() == "SHORT" else (rsi - rsi_ma)
                return (-gap, sym)
            if mode == "rsi_asc":
                return (rsi, sym)
            if mode == "rsi_desc":
                return (-rsi, sym)
            if mode == "risk_pct_asc":
                return (risk_pct, sym)
            return (sym,)
        for trade in sorted(entries_by_day.get(day, []), key=_rank_key):
            if len(open_positions) >= int(rules.max_open_positions):
                skip("max_open_positions")
                continue
            equity = cash + sum(p["reserved_cash"] for p in open_positions)
            open_risk = sum(float(p["planned_risk_inr"]) for p in open_positions)
            max_open_risk = equity * float(rules.max_open_risk_pct) / 100.0
            per_trade_budget = equity * float(rules.risk_per_trade_pct) / 100.0
            remaining_risk = max_open_risk - open_risk
            risk_budget = min(per_trade_budget, remaining_risk)
            if risk_budget <= 0:
                skip("max_open_risk")
                continue
            notional_cap = equity * float(rules.max_position_notional_pct) / 100.0
            entry_exec = float(trade["entry_exec"])
            risk_per_unit = float(trade["risk_per_unit"])
            direction = str(trade.get("direction") or "LONG").upper()
            margin_factor = (float(rules.short_margin_pct) / 100.0) if direction == "SHORT" else 1.0
            qty = int(min(
                risk_budget / risk_per_unit if risk_per_unit > 0 else 0,
                notional_cap / entry_exec if entry_exec > 0 else 0,
                cash / (entry_exec * margin_factor) if entry_exec > 0 and margin_factor > 0 else 0,
            ))
            if qty < 1:
                skip("capital_or_risk_cap")
                continue
            cost = qty * entry_exec
            fee_inr = cost * fee_rate
            reserved_cash = cost * margin_factor
            cash -= reserved_cash
            planned_risk = qty * risk_per_unit
            open_positions.append({
                "symbol": trade["symbol"],
                "plan": trade["plan"],
                "direction": direction,
                "entry_date": trade["entry_date"],
                "exit_date": trade["exit_date"],
                "entry_exec": entry_exec,
                "exit_exec": float(trade["exit_exec"]),
                "qty": qty,
                "planned_risk_inr": planned_risk,
                "net_r": float(trade["net_r"]),
                "exit_reason": trade.get("exit_reason"),
                "fee_inr": fee_inr,
                "reserved_cash": reserved_cash,
            })

    # Close anything left at end (should not happen).
    for pos in open_positions:
        if pos.get("direction") == "SHORT":
            pnl = pos["qty"] * (float(pos["entry_exec"]) - float(pos["exit_exec"])) - pos["fee_inr"]
            cash += pos["reserved_cash"] + pnl
        else:
            proceeds = pos["qty"] * float(pos["exit_exec"]) - pos["fee_inr"]
            cash += proceeds
            pnl = proceeds - pos["qty"] * float(pos["entry_exec"])
        closed.append({
            **{k: pos[k] for k in (
                "symbol", "plan", "direction", "entry_date", "exit_date", "entry_exec", "exit_exec",
                "qty", "planned_risk_inr", "net_r", "exit_reason",
            )},
            "realized_pnl_inr": round(pnl, 2),
        })
    ending = cash
    pnls = [float(t["realized_pnl_inr"]) for t in closed]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    return {
        "rules": asdict(rules),
        "taken": len(closed),
        "skipped": sum(skipped.values()),
        "skip_reasons": dict(sorted(skipped.items())),
        "starting_capital_inr": round(float(rules.capital_inr), 2),
        "ending_capital_inr": round(ending, 2),
        "net_pnl_inr": round(ending - float(rules.capital_inr), 2),
        "return_pct": round((ending / float(rules.capital_inr) - 1.0) * 100.0, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / len(closed) * 100.0, 2) if closed else None,
        "avg_win_inr": round(sum(wins) / len(wins), 2) if wins else None,
        "avg_loss_inr": round(sum(losses) / len(losses), 2) if losses else None,
        "trades": closed,
    }


def run_rsi_cross_plan(
    daily_history: pd.DataFrame,
    *,
    config: RsiCrossPlanConfig,
    capital_rules: SeedCapitalRules | None = None,
    nifty_dates: Sequence[date] | None = None,
    nifty_flags: Sequence[bool] | None = None,
    symbols: Sequence[str] | None = None,
    suspect_dates_by_symbol: Mapping[str, Sequence[date]] | None = None,
) -> dict[str, Any]:
    """Run one RSI Cross plan across the provided daily continuous futures."""
    rules = capital_rules or SeedCapitalRules()
    tf = _norm_tf(config.timeframe)
    nifty_dates = list(nifty_dates or [])
    nifty_flags = list(nifty_flags or [])
    frame = daily_history
    if symbols:
        wanted = {str(s).upper() for s in symbols}
        frame = frame[frame["symbol"].astype(str).str.upper().isin(wanted)]
    if frame.empty:
        return {"plan": config.name, "config": asdict(config), "trades": [], "metrics": _summarize_trades([])}

    breadth_dates: list[date] = []
    breadth_values: list[float] = []
    if config.require_breadth_min_pct is not None:
        closes = frame.pivot_table(index="trade_date", columns="symbol", values="close", aggfunc="last")
        if not closes.empty:
            sma200 = closes.rolling(200, min_periods=200).mean()
            valid_count = closes.notna().sum(axis=1).replace(0, np.nan)
            breadth = (closes > sma200).sum(axis=1) / valid_count * 100.0
            for day, pct in breadth.items():
                if pd.notna(pct):
                    breadth_dates.append(day if isinstance(day, date) else pd.Timestamp(day).date())
                    breadth_values.append(float(pct))

    all_trades: list[dict[str, Any]] = []
    symbol_counts: dict[str, int] = {}
    suspect_events = suspect_dates_by_symbol or {}
    skipped_suspect = 0
    for symbol, group in frame.groupby("symbol", sort=True):
        daily_bars = _to_bars(group.sort_values("trade_date"))
        if len(daily_bars) < 60:
            continue
        htf_dates: list[date] = []
        htf_flags: list[bool] = []
        if tf == "1D" and config.higher_tf_trend:
            htf_dates, htf_flags = _higher_tf_trend_map(daily_bars, _norm_tf(config.higher_tf_trend))
        bars = list(daily_bars) if tf == "1D" else (
            resample_weekly(daily_bars) if tf == "1W" else resample_daily_bars(daily_bars, "1M")
        )
        if len(bars) < max(20, config.rsi_len + config.ma_len):
            continue
        ind = compute_indicators(bars, rsi_len=config.rsi_len, ma_len=config.ma_len)
        atr = _atr_values(bars, config.atr_len)
        adx = _adx_values(bars, config.adx_len) if config.min_adx is not None else [None] * len(bars)
        sma_values: list[float | None] = []
        if config.require_sma_bars:
            sma_values = (
                pd.Series([b.close for b in bars], dtype=float)
                .rolling(int(config.require_sma_bars), min_periods=int(config.require_sma_bars))
                .mean()
                .tolist()
            )
        vols = [float(b.volume or 0.0) for b in bars]
        last_exit_idx = -1
        direction_mode = str(config.direction or "LONG").upper()
        if direction_mode not in ("LONG", "SHORT", "BOTH"):
            raise ValueError(f"unsupported direction: {config.direction!r}")
        for idx, bar in enumerate(ind):
            if direction_mode == "SHORT":
                if not bar.cross_dn:
                    continue
            elif direction_mode == "BOTH":
                if not (bar.cross_up or bar.cross_dn):
                    continue
            elif not bar.cross_up:
                continue
            is_short_signal = (
                direction_mode == "SHORT"
                or (direction_mode == "BOTH" and bar.cross_dn and not bar.cross_up)
            )
            if not config.allow_overlapping_same_symbol and idx <= last_exit_idx:
                continue
            if config.require_nifty_above_sma200 and not _regime_at(bar.date, nifty_dates, nifty_flags):
                continue
            if config.higher_tf_trend and not _trend_at(bar.date, htf_dates, htf_flags):
                continue
            if config.min_entry_rsi is not None and (bar.rsi is None or bar.rsi < config.min_entry_rsi):
                continue
            if config.max_entry_rsi is not None and (bar.rsi is None or bar.rsi > config.max_entry_rsi):
                continue
            if config.require_sma_bars:
                sma_val = sma_values[idx] if idx < len(sma_values) else None
                if sma_val is None or not math.isfinite(float(sma_val)):
                    continue
                if is_short_signal:
                    if bar.close >= float(sma_val):  # short only below the trend SMA
                        continue
                elif bar.close <= float(sma_val):  # long only above the trend SMA
                    continue
            if config.min_volume_ratio is not None:
                lookback = max(1, int(config.volume_lookback))
                if idx < lookback:
                    continue
                prior = vols[idx - lookback: idx]
                avg_vol = sum(prior) / len(prior) if prior else 0.0
                if avg_vol <= 0 or (vols[idx] / avg_vol) < float(config.min_volume_ratio):
                    continue
            if config.require_breadth_min_pct is not None:
                breadth = _value_at(bar.date, breadth_dates, breadth_values)
                if breadth is None or breadth < float(config.require_breadth_min_pct):
                    continue
            if config.min_adx is not None:
                adx_val = adx[idx] if idx < len(adx) else None
                if adx_val is None or not math.isfinite(float(adx_val)) or float(adx_val) < float(config.min_adx):
                    continue
            trade = (
                _simulate_short_trade(
                    symbol=str(symbol), bars=bars, indicator=ind, atr=atr, signal_idx=idx, config=config
                )
                if is_short_signal
                else _simulate_trade(
                    symbol=str(symbol), bars=bars, indicator=ind, atr=atr, signal_idx=idx, config=config
                )
            )
            if trade is None:
                continue
            if adx[idx] is not None:
                trade["adx_at_entry"] = round(float(adx[idx]), 2)
            # Skip trades whose signal/holding window could be distorted by an
            # unadjusted corporate-action drop (warm-up lookback + holding span).
            symbol_suspects = suspect_events.get(str(symbol).upper()) or []
            if symbol_suspects:
                window_start = date.fromisoformat(trade["signal_date"]) - timedelta(days=120)
                window_end = date.fromisoformat(trade["exit_date"]) + timedelta(days=15)
                if any(window_start <= d <= window_end for d in symbol_suspects):
                    skipped_suspect += 1
                    continue
            # Locate exit index for non-overlap tracking.
            exit_idx = next((i for i, b in enumerate(bars) if str(b.date) == str(trade["exit_date"])), idx)
            last_exit_idx = max(last_exit_idx, exit_idx)
            trade["fee_bps_effective"] = float(config.fee_bps)
            all_trades.append(trade)
            symbol_counts[str(symbol)] = symbol_counts.get(str(symbol), 0) + 1

    all_trades.sort(key=lambda t: (t["entry_date"], t["symbol"]))
    metrics = _summarize_trades(all_trades)
    portfolio = simulate_seed_capital(all_trades, rules)
    return {
        "plan": config.name,
        "config": asdict(config),
        "metrics": metrics,
        "capital": {
            k: v for k, v in portfolio.items() if k != "trades"
        },
        "skipped_suspect_trades": skipped_suspect,
        "trades": all_trades,
        "portfolio_trades": portfolio["trades"],
    }
