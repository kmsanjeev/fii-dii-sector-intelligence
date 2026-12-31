"""Portfolio-level walk-forward validation of the weekly RSI big-move rule.

Rule (frozen from research, champion confirm2_trend50_sma20exit):
  * weekly RSI(14) crosses above/below its SMA(14)
  * 2 consecutive weekly closes with RSI on the signal side
  * long only if weekly close > 50-week SMA; short only if close < 50-week SMA
  * entry at next week's open after confirmation
  * exit when weekly close crosses the 20-week SMA against the position
  * 104-week safety time cap

Portfolio rules: Rs 10L initial capital, 0.5% equity risk per trade, max 3
concurrent positions, max 1.5% aggregate open risk, max 20% notional per
position, no leverage/averaging, 11 bps round-trip cost (5.5 bps per side),
whole shares, next-week-open execution (no same-bar lookahead).

Research only. Paper/live wiring is intentionally not included.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from engines.rsi_cross.indicators import Bar, compute_indicators, resample_daily_bars

CAPITAL = 1_000_000.0
RISK_PER_TRADE = 0.005
MAX_OPEN_RISK = 0.015
MAX_POSITIONS = 3
MAX_NOTIONAL_PCT = 0.20
COST_PER_SIDE = 0.00055
ANALYSIS_START = date(2016, 1, 1)
TRAIN_END = "2021-12-31"
OOS_START = "2022-01-01"
WARMUP_WEEKS = 60


@dataclass
class Position:
    symbol: str
    side: int
    qty: int
    entry_price: float
    entry_week: int
    risk_per_share: float
    entry_cost: float
    signal_sma20w: float | None = None


@dataclass
class PortfolioResult:
    equity: pd.Series
    trades: pd.DataFrame
    metrics: dict[str, Any] = field(default_factory=dict)


def load_weekly_symbols(symbols: list[str], cache_dir: Path, start_year: int = 2014) -> dict[str, list[Bar]]:
    out: dict[str, list[Bar]] = {}
    for sym in symbols:
        p = cache_dir / f"{sym}.parquet"
        if not p.exists():
            continue
        try:
            df = pd.read_parquet(p, columns=["date", "open", "high", "low", "close", "volume"])
        except Exception:  # noqa: BLE001
            continue
        if df.empty:
            continue
        df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
        df = df.dropna(subset=["date", "open", "high", "low", "close"]).sort_values("date")
        bars = [
            Bar(r.date, float(r.open), float(r.high), float(r.low), float(r.close), float(r.volume or 0.0))
            for r in df.itertuples(index=False)
            if r.date >= date(start_year, 1, 1)
        ]
        if len(bars) < 150:
            continue
        w = resample_daily_bars(bars, "1W")
        if len(w) >= WARMUP_WEEKS + 20:
            out[sym] = w
    return out


def _series_frame(weekly: dict[str, list[Bar]]) -> dict[str, pd.DataFrame]:
    all_dates = sorted({b.date for bars in weekly.values() for b in bars})
    idx = pd.DatetimeIndex(pd.to_datetime(all_dates))
    syms = list(weekly)
    frames = {f: pd.DataFrame(index=idx, columns=syms, dtype=float) for f in ("open", "high", "low", "close")}
    rsi = pd.DataFrame(index=idx, columns=syms, dtype=float)
    rsi_ma = pd.DataFrame(index=idx, columns=syms, dtype=float)
    cross_up = pd.DataFrame(False, index=idx, columns=syms)
    cross_dn = pd.DataFrame(False, index=idx, columns=syms)
    sma20w = pd.DataFrame(index=idx, columns=syms, dtype=float)
    sma50w = pd.DataFrame(index=idx, columns=syms, dtype=float)
    for sym, bars in weekly.items():
        ind = compute_indicators(bars, 14, 14)
        closes = [b.close for b in bars]
        s20 = pd.Series(closes, dtype=float).rolling(20).mean().to_numpy()
        s50 = pd.Series(closes, dtype=float).rolling(50).mean().to_numpy()
        dates = pd.to_datetime([b.date for b in bars])
        for col, vals in (("open", [b.open for b in bars]), ("high", [b.high for b in bars]),
                          ("low", [b.low for b in bars]), ("close", closes)):
            frames[col].loc[dates, sym] = vals
        rsi.loc[dates, sym] = [np.nan if x.rsi is None else x.rsi for x in ind]
        rsi_ma.loc[dates, sym] = [np.nan if x.rsi_ma is None else x.rsi_ma for x in ind]
        cross_up.loc[dates, sym] = [bool(x.cross_up) for x in ind]
        cross_dn.loc[dates, sym] = [bool(x.cross_dn) for x in ind]
        sma20w.loc[dates, sym] = s20
        sma50w.loc[dates, sym] = s50
    return {"open": frames["open"], "close": frames["close"], "rsi": rsi, "rsi_ma": rsi_ma,
            "cross_up": cross_up, "cross_dn": cross_dn, "sma20w": sma20w, "sma50w": sma50w}


def simulate(weekly: dict[str, list[Bar]], *, capital: float = CAPITAL) -> PortfolioResult:
    sf = _series_frame(weekly)
    dates = sf["close"].index
    syms = list(sf["close"].columns)
    op = sf["open"].to_numpy(float)
    cl = sf["close"].to_numpy(float)
    rsi = sf["rsi"].to_numpy(float)
    rma = sf["rsi_ma"].to_numpy(float)
    cu = sf["cross_up"].to_numpy(bool)
    cd = sf["cross_dn"].to_numpy(bool)
    s20 = sf["sma20w"].to_numpy(float)
    s50 = sf["sma50w"].to_numpy(float)

    n_weeks, n_syms = cl.shape
    realized = float(capital)          # realized equity: capital + closed P&L - all costs
    positions: dict[int, Position] = {}
    pending_exits: dict[int, str] = {}
    pending_entries: dict[int, int] = {}
    trades: list[dict[str, Any]] = []
    equity_vals = np.full(n_weeks, np.nan, dtype=float)
    start_idx = int(np.searchsorted(dates, pd.Timestamp(ANALYSIS_START)))
    last_idx = n_weeks - 1

    def mark_equity(i: int, price_row: np.ndarray | None = None) -> float:
        eq = realized
        px_row = cl[i] if price_row is None else price_row
        for j, p in positions.items():
            px = px_row[j]
            if not np.isfinite(px):
                px = p.entry_price
            eq += p.qty * p.side * (px - p.entry_price)
        return eq

    for i in range(n_weeks):
        if i < start_idx:
            equity_vals[i] = capital
            continue

        # ---- week open: execute queued exits, then queued entries ----
        if pending_exits:
            for j, reason in list(pending_exits.items()):
                p = positions.pop(j, None)
                if p is None:
                    continue
                px = op[i, j]
                if not np.isfinite(px):
                    px = p.entry_price
                gross_pnl = p.qty * p.side * (px - p.entry_price)
                exit_cost = p.qty * px * COST_PER_SIDE
                net_pnl = gross_pnl - p.entry_cost - exit_cost
                realized += gross_pnl - exit_cost  # entry_cost already deducted at entry
                trades.append({
                    "symbol": syms[j], "side": "LONG" if p.side > 0 else "SHORT",
                    "entry_date": str(dates[p.entry_week].date()), "exit_date": str(dates[i].date()),
                    "entry_price": round(p.entry_price, 2), "exit_price": round(px, 2),
                    "qty": p.qty, "weeks": int(i - p.entry_week),
                    "return_pct": round(net_pnl / (p.qty * p.entry_price) * 100, 3),
                    "gross_pnl": round(gross_pnl, 2), "net_pnl": round(net_pnl, 2), "reason": reason,
                })
            pending_exits.clear()

        if pending_entries and i < last_idx:
            eq_now = mark_equity(i, op[i])
            open_risk = sum(p.qty * p.risk_per_share for p in positions.values())
            for j, side in list(pending_entries.items()):
                if len(positions) >= MAX_POSITIONS or j in positions:
                    continue
                px = op[i, j]
                if not np.isfinite(px) or px <= 0:
                    continue
                sma20 = s20[i - 1, j] if i > 0 else np.nan
                risk_ref = sma20 if (np.isfinite(sma20) and sma20 > 0) else px
                rps = max(abs(px - risk_ref), 0.01 * px)
                risk_amt = RISK_PER_TRADE * eq_now
                if open_risk + risk_amt > MAX_OPEN_RISK * eq_now + 1e-6:
                    continue
                qty = int(math.floor(risk_amt / rps))
                qty = min(qty, int(math.floor(MAX_NOTIONAL_PCT * eq_now / px)))
                if qty < 1:
                    continue
                actual_risk = qty * rps
                if open_risk + actual_risk > MAX_OPEN_RISK * eq_now + 1e-6:
                    continue
                entry_cost = qty * px * COST_PER_SIDE
                realized -= entry_cost
                positions[j] = Position(syms[j], side, qty, px, i, rps, entry_cost,
                                        float(risk_ref) if np.isfinite(risk_ref) else None)
                open_risk += actual_risk
            pending_entries.clear()

        equity_vals[i] = mark_equity(i)

        # ---- week close: queue exits and next week's entries ----
        for j, p in list(positions.items()):
            if i - p.entry_week >= 104:
                pending_exits[j] = "time_cap"
                continue
            sm = s20[i, j]
            if not np.isfinite(sm) or sm <= 0:
                continue
            if (p.side > 0 and cl[i, j] < sm) or (p.side < 0 and cl[i, j] > sm):
                pending_exits[j] = "sma20_cross"

        if i == last_idx:
            break
        if i >= WARMUP_WEEKS and i + 1 <= last_idx:
            cands: list[tuple[float, int, int]] = []
            for j in range(n_syms):
                if j in positions or j in pending_exits:
                    continue
                if not np.isfinite(cl[i, j]) or not np.isfinite(cl[i - 1, j]):
                    continue
                recent = cl[max(0, i - 8): i + 1, j]
                if len(recent) > 1:
                    with np.errstate(divide="ignore", invalid="ignore"):
                        rr = np.abs(np.diff(recent) / recent[:-1])
                    if np.nanmax(rr) > 0.35:
                        continue  # skip likely unadjusted corporate action / extreme event
                side = 0
                if (cu[i - 1, j] and np.isfinite(rsi[i - 1, j]) and np.isfinite(rma[i - 1, j])
                        and rsi[i - 1, j] > rma[i - 1, j] and np.isfinite(rsi[i, j]) and rsi[i, j] > rma[i, j]
                        and np.isfinite(s50[i, j]) and cl[i, j] > s50[i, j]):
                    side = 1
                elif (cd[i - 1, j] and np.isfinite(rsi[i - 1, j]) and np.isfinite(rma[i - 1, j])
                      and rsi[i - 1, j] < rma[i - 1, j] and np.isfinite(rsi[i, j]) and rsi[i, j] < rma[i, j]
                      and np.isfinite(s50[i, j]) and cl[i, j] < s50[i, j]):
                    side = -1
                if side == 0:
                    continue
                mom = (cl[i, j] / cl[i - 26, j] - 1) if i >= 26 and cl[i - 26, j] > 0 else 0.0
                cands.append((side * mom, j, side))
            cands.sort(key=lambda x: (-x[0], x[1]))
            for _, j, side in cands:
                pending_entries[j] = side

    # Final liquidation at last close
    if positions:
        for j, p in list(positions.items()):
            px = cl[last_idx, j]
            if not np.isfinite(px):
                px = p.entry_price
            gross_pnl = p.qty * p.side * (px - p.entry_price)
            exit_cost = p.qty * px * COST_PER_SIDE
            net_pnl = gross_pnl - p.entry_cost - exit_cost
            realized += gross_pnl - exit_cost
            trades.append({
                "symbol": syms[j], "side": "LONG" if p.side > 0 else "SHORT",
                "entry_date": str(dates[p.entry_week].date()), "exit_date": str(dates[last_idx].date()),
                "entry_price": round(p.entry_price, 2), "exit_price": round(px, 2), "qty": p.qty,
                "weeks": int(last_idx - p.entry_week),
                "return_pct": round(net_pnl / (p.qty * p.entry_price) * 100, 3),
                "gross_pnl": round(gross_pnl, 2), "net_pnl": round(net_pnl, 2), "reason": "end_of_test",
            })
            del positions[j]
        equity_vals[last_idx] = realized

    eq_series = pd.Series(equity_vals, index=dates, name="equity").ffill()
    return PortfolioResult(equity=eq_series, trades=pd.DataFrame(trades))


def compute_metrics(equity: pd.Series, trades: pd.DataFrame, start: str | None = None, end: str | None = None) -> dict[str, Any]:
    eq = equity.loc[start:end] if (start or end) else equity
    if eq.empty:
        return {}
    eq = eq[eq > 0]
    if eq.empty:
        return {}
    start_val, end_val = float(eq.iloc[0]), float(eq.iloc[-1])
    weeks = max((eq.index[-1] - eq.index[0]).days / 7.0, 1.0)
    years = weeks / 52.0
    total_ret = end_val / start_val - 1
    cagr = (end_val / start_val) ** (1 / years) - 1 if years > 0 and end_val > 0 else None
    running_max = eq.cummax()
    dd = eq / running_max - 1
    rets = eq.pct_change().dropna()
    sharpe = float(rets.mean() / rets.std() * math.sqrt(52)) if len(rets) > 2 and rets.std() > 0 else None
    t = trades
    if len(t):
        t = t[(t["exit_date"] >= (start or "0000")) & (t["exit_date"] <= (end or "9999"))]
    wins = t[t["net_pnl"] > 0] if len(t) else t
    losses = t[t["net_pnl"] <= 0] if len(t) else t
    return {
        "start": str(eq.index[0].date()), "end": str(eq.index[-1].date()),
        "start_equity": round(start_val, 2), "end_equity": round(end_val, 2),
        "total_return_pct": round(total_ret * 100, 2),
        "cagr_pct": round(cagr * 100, 2) if cagr is not None else None,
        "max_drawdown_pct": round(float(dd.min()) * 100, 2),
        "weekly_sharpe": round(sharpe, 2) if sharpe is not None else None,
        "trades": int(len(t)), "win_rate_pct": round(len(wins) / len(t) * 100, 2) if len(t) else None,
        "profit_factor": round(float(wins["net_pnl"].sum() / abs(losses["net_pnl"].sum())), 2)
        if len(t) and len(losses) and losses["net_pnl"].sum() != 0 else None,
        "avg_win_inr": round(float(wins["net_pnl"].mean()), 2) if len(wins) else None,
        "avg_loss_inr": round(float(losses["net_pnl"].mean()), 2) if len(losses) else None,
        "net_pnl_inr": round(float(t["net_pnl"].sum()), 2) if len(t) else 0.0,
        "avg_holding_weeks": round(float(t["weeks"].mean()), 1) if len(t) else None,
        "long_trades": int((t["side"] == "LONG").sum()) if len(t) else 0,
        "short_trades": int((t["side"] == "SHORT").sum()) if len(t) else 0,
    }
