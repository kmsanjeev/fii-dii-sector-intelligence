"""Selection-first ORB strategy for Trade Desk intraday futures research.

Difference from the legacy ``OrbVwapConfig`` backtester:
* only a small top-N ranked subset of symbols is traded per session; the
  ranking uses opening-range (OR) information only and is decided at the end
  of the opening range, before any breakout entry (no look-ahead);
* optional OI confirmation (OI at signal above OI at session open) uses the
  real futures open-interest column when available;
* default stop is the opposite side of the opening range (wider, less noise)
  rather than OR midpoint; VWAP breakdown is not used as an exit;
* one trade per selected symbol per session, next-bar open entry, stop-first
  same-bar conservatism, slippage/fees, mandatory square-off.

The module never fetches data; callers pass intraday bars with columns
timestamp/symbol/open/high/low/close/volume/rel_volume and optionally oi.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import time
from typing import Any

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class OrbSelectionConfig:
    or_minutes: int = 15
    bar_minutes: int = 5
    session_start: time = time(9, 15)
    entry_cutoff: time = time(13, 0)
    square_off: time = time(15, 15)
    top_n: int = 5
    min_rel_volume: float = 1.0
    min_or_width_pct: float = 0.15
    max_or_width_pct: float = 3.0
    target_r: float = 2.0
    stop_mode: str = "or_opposite"  # or "or_mid"
    ranking: str = "composite"  # "composite" | "rvol" | "turnover"
    require_vwap_side: bool = True
    require_oi_confirmation: bool = True
    allow_long: bool = True
    allow_short: bool = True
    slippage_bps: float = 3.0
    fee_bps: float = 5.0


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _empty_result(config: OrbSelectionConfig, warnings: list[str] | None = None) -> dict[str, Any]:
    return {
        "strategy": "ORB_SELECTION_OI",
        "config": {
            **asdict(config),
            "session_start": config.session_start.isoformat(),
            "entry_cutoff": config.entry_cutoff.isoformat(),
            "square_off": config.square_off.isoformat(),
        },
        "trade_count": 0,
        "selected_count": 0,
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
        return _empty_result(OrbSelectionConfig())["metrics"]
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


def _rank_candidates(rows: list[dict[str, Any]], mode: str) -> list[dict[str, Any]]:
    """Rank one session's OR candidates; all fields are known at OR end."""
    if not rows:
        return []
    n = len(rows)
    rvol = np.array([float(r.get("or_rvol") or 0.0) for r in rows], dtype=float)
    oi_change = np.array([float(r.get("oi_change_pct") or 0.0) for r in rows], dtype=float)
    turnover = np.array([float(r.get("or_turnover") or 0.0) for r in rows], dtype=float)
    width = np.array([float(r.get("width_pct") or 0.0) for r in rows], dtype=float)

    def pct_rank(values: np.ndarray) -> np.ndarray:
        if n == 1:
            return np.ones(1, dtype=float)
        order = values.argsort(kind="mergesort")
        ranks = np.empty(n, dtype=float)
        ranks[order] = np.arange(n, dtype=float) / max(1, n - 1)
        return ranks

    rvol_r = pct_rank(rvol)
    oi_r = pct_rank(np.clip(oi_change, -0.5, 0.5))
    turnover_r = pct_rank(np.log1p(np.clip(turnover, 0.0, None)))
    # Prefer moderate opening ranges; widths near ~0.6% score best, extremes lower.
    width_score = 1.0 - np.clip(np.abs(width - 0.6) / 1.2, 0.0, 1.0)
    for idx, row in enumerate(rows):
        if mode == "rvol":
            score = float(rvol_r[idx])
        elif mode == "turnover":
            score = float(turnover_r[idx])
        else:
            score = float(0.5 * rvol_r[idx] + 0.3 * oi_r[idx] + 0.2 * turnover_r[idx] + 0.15 * width_score[idx])
        row["selection_score"] = round(score, 6)
    ranked = sorted(
        rows,
        key=lambda r: (
            float(r.get("selection_score") or 0.0),
            float(r.get("or_rvol") or 0.0),
            float(r.get("or_turnover") or 0.0),
            str(r.get("symbol") or ""),
        ),
        reverse=True,
    )
    for rank, row in enumerate(ranked, start=1):
        row["selection_rank"] = rank
    return ranked


def run_orb_selection_backtest(
    bars: pd.DataFrame,
    config: OrbSelectionConfig | None = None,
) -> dict[str, Any]:
    """Run the selection-first ORB strategy on caller-supplied intraday bars."""
    config = config or OrbSelectionConfig()
    if bars is None or bars.empty:
        return _empty_result(config, ["No intraday bars supplied."])
    required = {"timestamp", "open", "high", "low", "close", "volume"}
    missing = required - set(bars.columns)
    if missing:
        return _empty_result(config, [f"Missing bar columns: {sorted(missing)}"])
    if "rel_volume" not in bars.columns:
        return _empty_result(config, ["Missing rel_volume column; cannot rank bonding-range candidates."])
    df = bars.copy()
    if "symbol" not in df.columns:
        df["symbol"] = "SINGLE"
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    df = df.dropna(subset=["timestamp"]).copy()
    if df.empty:
        return _empty_result(config, ["No valid timestamps in bars."])
    for col in ("open", "high", "low", "close", "volume", "rel_volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    if "oi" in df.columns:
        df["oi"] = pd.to_numeric(df["oi"], errors="coerce")
    else:
        df["oi"] = float("nan")
    df = df.dropna(subset=["open", "high", "low", "close"]).copy()
    if df.empty:
        return _empty_result(config, ["No valid OHLC rows in bars."])

    warnings: list[str] = []
    if config.require_oi_confirmation and not df["oi"].notna().any():
        warnings.append("OI column has no usable values; OI confirmation fails closed (no trades).")
    if config.stop_mode not in ("or_opposite", "or_mid"):
        return _empty_result(config, [f"Unsupported stop_mode: {config.stop_mode}"])
    if config.ranking not in ("composite", "rvol", "turnover"):
        return _empty_result(config, [f"Unsupported ranking: {config.ranking}"])

    start_min = _minutes(config.session_start)
    or_end_min = start_min + int(config.or_minutes)
    entry_cut = _minutes(config.entry_cutoff)
    square_off_min = _minutes(config.square_off)
    slip = config.slippage_bps / 10_000.0
    df["symbol"] = df["symbol"].astype(str).str.upper()
    df["date"] = df["timestamp"].dt.date
    df = df.sort_values(["symbol", "date", "timestamp"]).reset_index(drop=True)
    typical_all = (df["high"] + df["low"] + df["close"]) / 3.0
    vol_all = df["volume"].fillna(0.0).clip(lower=0.0)
    key_all = [df["symbol"], df["date"]]
    cum_pv_all = (typical_all * vol_all).groupby(key_all, sort=False).cumsum()
    cum_v_all = vol_all.groupby(key_all, sort=False).cumsum()
    df["vwap"] = cum_pv_all / cum_v_all.where(cum_v_all > 0)
    df["_minutes"] = df["timestamp"].dt.hour * 60 + df["timestamp"].dt.minute

    # Pre-index groups by (symbol, date) to avoid repeated DataFrame filtering.
    trades: list[dict[str, Any]] = []
    selected_count = 0
    for day, day_df in df.groupby("date", sort=True):
        candidates: list[dict[str, Any]] = []
        groups: dict[str, Any] = {}
        for symbol, group in day_df.groupby("symbol", sort=False):
            minutes_arr = group["_minutes"].to_numpy(dtype=np.int64)
            or_mask = (minutes_arr >= start_min) & (minutes_arr < or_end_min)
            if not or_mask.any():
                continue
            group = group.sort_values("timestamp").reset_index(drop=True)
            minutes_arr = group["_minutes"].to_numpy(dtype=np.int64)
            or_mask = (minutes_arr >= start_min) & (minutes_arr < or_end_min)
            or_idx = np.flatnonzero(or_mask)
            if or_idx.size == 0:
                continue
            o_arr = group["open"].to_numpy(dtype=float)
            h_arr = group["high"].to_numpy(dtype=float)
            l_arr = group["low"].to_numpy(dtype=float)
            c_arr = group["close"].to_numpy(dtype=float)
            v_arr = group["volume"].to_numpy(dtype=float)
            vwap_arr = group["vwap"].to_numpy(dtype=float)
            rvol_arr = group["rel_volume"].to_numpy(dtype=float)
            oi_arr = group["oi"].to_numpy(dtype=float)
            ts_arr = group["timestamp"].to_list()
            or_high = float(np.nanmax(h_arr[or_idx]))
            or_low = float(np.nanmin(l_arr[or_idx]))
            if or_low <= 0 or not math.isfinite(or_high) or not math.isfinite(or_low):
                continue
            width_pct = (or_high - or_low) / or_low * 100.0
            if width_pct < config.min_or_width_pct or width_pct > config.max_or_width_pct:
                continue
            valid_rvol = rvol_arr[or_idx][~np.isnan(rvol_arr[or_idx])]
            if valid_rvol.size == 0:
                continue
            or_rvol = float(valid_rvol.max())
            if or_rvol < config.min_rel_volume:
                continue
            or_vol_sum = float(np.nansum(v_arr[or_idx]))
            or_turnover = float(np.nansum(v_arr[or_idx] * c_arr[or_idx]))
            oi_or = oi_arr[or_idx]
            oi_start = _num(oi_or[0])
            oi_end = _num(oi_or[-1])
            oi_change_pct = None
            if oi_start is not None and oi_end is not None and oi_start > 0:
                oi_change_pct = (oi_end - oi_start) / oi_start * 100.0
            candidates.append({
                "symbol": str(symbol),
                "or_high": or_high,
                "or_low": or_low,
                "or_mid": (or_high + or_low) / 2.0,
                "width_pct": width_pct,
                "or_rvol": or_rvol,
                "or_volume_sum": or_vol_sum,
                "or_turnover": or_turnover,
                "oi_start": oi_start,
                "oi_end": oi_end,
                "oi_change_pct": oi_change_pct,
            })
            groups[str(symbol)] = {
                "o": o_arr, "h": h_arr, "l": l_arr, "c": c_arr, "vwap": vwap_arr,
                "oi": oi_arr, "ts": ts_arr, "minutes": minutes_arr,
                "or_idx": or_idx, "or_high": or_high, "or_low": or_low,
                "or_mid": (or_high + or_low) / 2.0, "or_rvol": or_rvol,
                "oi_start": oi_start, "oi_end": oi_end,
            }

        ranked = _rank_candidates(candidates, config.ranking)
        selected = ranked[: max(0, int(config.top_n))]
        selected_count += len(selected)
        for cand in selected:
            symbol = cand["symbol"]
            g = groups[symbol]
            n = len(g["minutes"])
            or_end_idx = int(g["or_idx"][-1])
            for idx in range(or_end_idx + 1, n):
                minute = int(g["minutes"][idx])
                if minute < or_end_min:
                    continue
                if minute > entry_cut:
                    break
                vwap = g["vwap"][idx]
                if not math.isfinite(vwap):
                    continue
                close_px = g["c"][idx]
                direction = None
                if config.allow_long and close_px > g["or_high"] and (not config.require_vwap_side or close_px > vwap):
                    direction = "LONG"
                elif config.allow_short and close_px < g["or_low"] and (not config.require_vwap_side or close_px < vwap):
                    direction = "SHORT"
                if direction is None:
                    continue
                # OI confirmation fails closed when OI is missing.
                if config.require_oi_confirmation:
                    signal_oi = _num(g["oi"][idx])
                    if signal_oi is None or g["oi_start"] is None or signal_oi <= g["oi_start"]:
                        continue
                entry_idx = idx + 1
                if entry_idx >= n:
                    break
                sign = 1 if direction == "LONG" else -1
                entry_raw = float(g["o"][entry_idx])
                if entry_raw <= 0:
                    break
                stop_raw = g["or_low"] if config.stop_mode == "or_opposite" and direction == "LONG" else (
                    g["or_high"] if config.stop_mode == "or_opposite" and direction == "SHORT" else g["or_mid"]
                )
                risk_raw = abs(entry_raw - stop_raw)
                if risk_raw <= 0:
                    break
                entry = entry_raw * (1.0 + sign * slip)
                target = entry_raw + sign * config.target_r * risk_raw
                stop = stop_raw
                exit_raw: float | None = None
                exit_reason = ""
                exit_idx = entry_idx
                for j in range(entry_idx, n):
                    op, hi, lo, cl = float(g["o"][j]), float(g["h"][j]), float(g["l"][j]), float(g["c"][j])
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
                    if exit_raw is not None:
                        exit_idx = j
                        break
                    if int(g["minutes"][j]) >= square_off_min:
                        exit_raw, exit_reason, exit_idx = cl, "square_off", j
                        break
                if exit_raw is None:
                    last_idx = n - 1
                    exit_raw, exit_reason, exit_idx = float(g["c"][last_idx]), "session_end", last_idx

                exit_adj = exit_raw * (1.0 - sign * slip)
                gross_per_unit = (exit_adj - entry) * sign
                fees_per_unit = entry * config.fee_bps / 10_000.0
                net_per_unit = gross_per_unit - fees_per_unit
                risk_after_slippage = abs(entry - stop)
                gross_r = (exit_raw - entry_raw) * sign / risk_raw
                net_r = net_per_unit / risk_after_slippage if risk_after_slippage > 0 else 0.0
                trades.append({
                    "symbol": symbol,
                    "date": str(day),
                    "direction": direction,
                    "setup": "ORB_SELECTION_OI",
                    "signal_time": str(g["ts"][idx]),
                    "entry_time": str(g["ts"][entry_idx]),
                    "exit_time": str(g["ts"][exit_idx]),
                    "or_high": round(g["or_high"], 2),
                    "or_low": round(g["or_low"], 2),
                    "or_mid": round(g["or_mid"], 2),
                    "or_width_pct": round(float(cand["width_pct"]), 3),
                    "signal_vwap": round(float(vwap), 2),
                    "rel_volume": round(float(cand["or_rvol"]), 2),
                    "oi_change_pct": round(float(cand["oi_change_pct"]), 3) if cand.get("oi_change_pct") is not None else None,
                    "selection_rank": int(cand.get("selection_rank") or 0),
                    "selection_score": float(cand.get("selection_score") or 0.0),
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
                break  # one trade per selected symbol/day

    if not trades:
        warnings.append("No qualifying selection-first ORB trades in supplied bars.")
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
        "strategy": "ORB_SELECTION_OI",
        "config": {
            **asdict(config),
            "session_start": config.session_start.isoformat(),
            "entry_cutoff": config.entry_cutoff.isoformat(),
            "square_off": config.square_off.isoformat(),
        },
        "trade_count": len(trades),
        "selected_count": selected_count,
        "metrics": metrics,
        "by_symbol": by_symbol,
        "trades": trades,
        "equity_curve_r": curve,
        "warnings": warnings,
    }
