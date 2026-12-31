"""
Backtest Metrics -- Phase 21
Performance analytics over a list of trade result dicts.

Metric basis:
- Return statistics are cross-sectional per-trade statistics, not a daily
  portfolio time series, so Sharpe/Sortino are reported per trade without
  fake annualisation.
- Profit factor is None when there are wins but no losing trades (undefined).
- Max drawdown is only estimated when every trade has a parseable entry_date
  and the holding windows are non-overlapping (sequential all-in). Otherwise
  it is None; overlapping trade lists cannot produce a portfolio drawdown by
  compounding trades as if they were sequential.
"""

import numpy as np
import pandas as pd


def _horizon_days(ret_col: str, default: int = 90) -> int:
    try:
        return max(int(str(ret_col).replace("ret_", "").replace("d", "")), 1)
    except (TypeError, ValueError):
        return default


def _sequential_drawdown(trades: list[dict], rets: pd.Series, hold_days: int) -> tuple[float | None, str, bool]:
    """Return (max_drawdown_pct, basis, had_overlap)."""
    if "entry_date" not in trades[0] or len(trades) != len(rets):
        return None, "not_estimable_missing_dates", False
    entries = []
    for trade in trades:
        val = trade.get("entry_date")
        ts = pd.to_datetime(val, errors="coerce") if val is not None else pd.NaT
        if pd.isna(ts):
            return None, "not_estimable_missing_dates", False
        entries.append(ts)
    order = sorted(range(len(entries)), key=lambda i: entries[i])
    sorted_rets = rets.iloc[order].reset_index(drop=True)
    sorted_entries = [entries[i] for i in order]
    overlap = False
    for prev, nxt in zip(sorted_entries, sorted_entries[1:]):
        if nxt < prev + pd.Timedelta(days=hold_days):
            overlap = True
            break
    if overlap:
        return None, "not_estimable_overlapping_trades", True
    equity = (1.0 + sorted_rets / 100.0).cumprod()
    max_dd = round(float((equity / equity.cummax() - 1.0).min() * 100), 2)
    return max_dd, "sequential_non_overlapping", False


def compute_metrics(trades: list[dict], ret_col: str = "ret_90d") -> dict:
    """
    Aggregate performance metrics from a list of trade result dicts.
    ret_col: which return column to use as the primary metric.
    Silently drops trades where ret_col is None (open / horizon not yet reached).
    """
    all_rets = pd.to_numeric(
        pd.Series([t.get(ret_col) for t in trades]), errors="coerce"
    )
    valid_mask = all_rets.notna()
    rets = all_rets[valid_mask].reset_index(drop=True)

    if len(rets) == 0:
        return _empty(total_trades=len(trades))

    n = len(rets)
    wins = int((rets > 0).sum())
    losses = int((rets < 0).sum())
    hold_days = _horizon_days(ret_col)

    # Per-trade risk ratios (no fake daily annualisation of cross-sectional returns).
    std = float(rets.std()) if n > 1 else 0.0
    sharpe = round(float(rets.mean() / std), 2) if n > 1 and std > 0 else None

    downside = rets[rets < 0]
    downside_dev = float(np.sqrt(np.mean(np.minimum(rets.to_numpy(dtype=float), 0.0) ** 2))) if n else 0.0
    if downside_dev > 0:
        sortino = round(float(rets.mean() / downside_dev), 2)
    elif float(rets.mean()) > 0:
        sortino = None  # no downside observations; ratio undefined
    else:
        sortino = 0.0

    # Profit factor: gross wins / gross losses; None when losses are zero with wins.
    gross_win = float(rets[rets > 0].sum())
    gross_loss = float(-rets[rets < 0].sum())
    if gross_loss > 0:
        profit_factor = round(gross_win / gross_loss, 2)
    elif gross_win > 0:
        profit_factor = None
    else:
        profit_factor = 0.0

    avg_win = round(float(rets[rets > 0].mean()), 2) if wins else 0.0
    avg_loss = round(float(rets[rets < 0].mean()), 2) if losses else 0.0

    valid_trades = [t for t, ok in zip(trades, valid_mask.tolist()) if ok]
    max_drawdown, drawdown_basis, had_overlap = _sequential_drawdown(valid_trades, rets, hold_days)

    return {
        "trade_count": n,
        "total_trades": len(trades),
        "dropped_trades": len(trades) - n,
        "win_count": wins,
        "loss_count": losses,
        "hit_rate": round(float(wins / n * 100), 1),
        "avg_return": round(float(rets.mean()), 2),
        "median_return": round(float(rets.median()), 2),
        "best_trade": round(float(rets.max()), 2),
        "worst_trade": round(float(rets.min()), 2),
        "std_return": round(std, 2),
        "sharpe": sharpe,
        "sortino": sortino,
        "sharpe_basis": "per_trade_no_annualization",
        "sortino_basis": "per_trade_downside_dev_no_annualization",
        "annualized": False,
        "profit_factor": profit_factor,
        "profit_factor_basis": "gross_wins_over_gross_losses_none_if_no_losses",
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "max_drawdown": max_drawdown,
        "drawdown_basis": drawdown_basis,
        "overlapping_trades": had_overlap,
    }


def _empty(total_trades: int = 0) -> dict:
    return {
        "trade_count": 0, "total_trades": total_trades, "dropped_trades": total_trades,
        "win_count": 0, "loss_count": 0,
        "hit_rate": 0.0, "avg_return": 0.0, "median_return": 0.0,
        "best_trade": 0.0, "worst_trade": 0.0, "std_return": 0.0, "sharpe": 0.0,
        "sortino": 0.0,
        "sharpe_basis": "per_trade_no_annualization",
        "sortino_basis": "per_trade_downside_dev_no_annualization",
        "annualized": False,
        "profit_factor": 0.0,
        "profit_factor_basis": "gross_wins_over_gross_losses_none_if_no_losses",
        "avg_win": 0.0, "avg_loss": 0.0, "max_drawdown": 0.0,
        "drawdown_basis": "empty",
        "overlapping_trades": False,
    }
