"""Walk-forward evaluation helpers for Trade Desk intraday strategies.

The helpers in this module are deliberately strategy-agnostic: callers supply
pre-computed trades per config (the backtester runs once over all sessions)
and this module slices trades into chronological train/test folds.

Why trades can be sliced after a single backtest run:
* the backtester has no cross-day position state (one trade per symbol/day),
* relative volume is derived only from prior sessions, never future sessions,
* fold boundaries are whole trading sessions.

Selection is done strictly on each fold's training window; the test window is
reported as out-of-sample.  No claim of validation is made for proxy bars.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping, Sequence

DEFAULT_TRAIN_SESSIONS = 25
DEFAULT_TEST_SESSIONS = 10
DEFAULT_STEP_SESSIONS = 10
DEFAULT_HOLDOUT_SESSIONS = 0
DEFAULT_MIN_TRAIN_TRADES = 50
DEFAULT_SELECTION_METRIC = "net_total_r"


def _sessions_from_rows(rows: Iterable[Mapping[str, Any]]) -> list[str]:
    days = {
        str(row.get("date") or "")[:10]
        for row in rows or []
        if str(row.get("date") or "").strip()
    }
    return sorted(d for d in days if d)


def build_walkforward_folds(
    sessions: Sequence[str],
    *,
    train_sessions: int = DEFAULT_TRAIN_SESSIONS,
    test_sessions: int = DEFAULT_TEST_SESSIONS,
    step_sessions: int = DEFAULT_STEP_SESSIONS,
    holdout_sessions: int = DEFAULT_HOLDOUT_SESSIONS,
) -> dict[str, Any]:
    """Build expanding-window train/test folds over ordered trading sessions.

    Example with 63 sessions, train=25, test=10, step=10, holdout=8:
    the last 8 sessions are kept untouched and 3 non-overlapping 10-session
    test windows are evaluated with expanding training history.
    """
    ordered = sorted({str(s)[:10] for s in sessions if str(s).strip()})
    train_sessions = max(2, int(train_sessions))
    test_sessions = max(1, int(test_sessions))
    step_sessions = max(1, int(step_sessions))
    holdout_sessions = max(0, int(holdout_sessions))

    if len(ordered) <= train_sessions:
        raise ValueError(
            f"Need more than {train_sessions} sessions for walk-forward; got {len(ordered)}."
        )
    if holdout_sessions >= len(ordered) - train_sessions:
        raise ValueError(
            "holdout_sessions leaves no room for a test fold "
            f"(sessions={len(ordered)}, train={train_sessions}, holdout={holdout_sessions})."
        )

    available = ordered[: len(ordered) - holdout_sessions] if holdout_sessions else list(ordered)
    folds: list[dict[str, Any]] = []
    test_start = train_sessions
    fold_no = 1
    while test_start + test_sessions <= len(available):
        train_dates = available[:test_start]
        test_dates = available[test_start : test_start + test_sessions]
        folds.append(
            {
                "fold": fold_no,
                "train_start": train_dates[0],
                "train_end": train_dates[-1],
                "test_start": test_dates[0],
                "test_end": test_dates[-1],
                "train_sessions": len(train_dates),
                "test_sessions": len(test_dates),
                "train_dates": train_dates,
                "test_dates": test_dates,
            }
        )
        fold_no += 1
        test_start += step_sessions

    if not folds:
        raise ValueError(
            "No walk-forward folds could be built: "
            f"sessions={len(ordered)}, train={train_sessions}, test={test_sessions}, "
            f"holdout={holdout_sessions}."
        )

    holdout_dates = ordered[len(ordered) - holdout_sessions :] if holdout_sessions else []
    return {
        "sessions_total": len(ordered),
        "available_sessions": len(available),
        "folds": folds,
        "holdout_dates": holdout_dates,
        "holdout_sessions": len(holdout_dates),
        "first_test_start": folds[0]["test_start"],
        "last_test_end": folds[-1]["test_end"],
    }


def _trade_date(trade: Mapping[str, Any]) -> str:
    return str(trade.get("date") or "")[:10]


def slice_trades(
    trades: Sequence[Mapping[str, Any]], start_date: str, end_date: str
) -> list[Mapping[str, Any]]:
    start = str(start_date)[:10]
    end = str(end_date)[:10]
    return [t for t in trades or [] if start <= _trade_date(t) <= end]


def metrics_for_trades(trades: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute the same core metrics reported by the ORB backtester."""
    if not trades:
        return {
            "trades": 0,
            "wins": 0,
            "losses": 0,
            "win_rate_pct": None,
            "gross_total_r": 0.0,
            "net_total_r": 0.0,
            "expectancy_r": None,
            "avg_net_r": None,
            "profit_factor": None,
            "max_drawdown_r": 0.0,
            "avg_win_r": None,
            "avg_loss_r": None,
            "best_r": None,
            "worst_r": None,
        }
    ordered = sorted(
        trades, key=lambda t: (str(t.get("entry_time") or ""), str(t.get("symbol") or ""))
    )
    net = [float(t.get("net_r") or 0.0) for t in ordered]
    gross = [float(t.get("gross_r") or 0.0) for t in ordered]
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
    }


def _selection_sort_key(metrics: Mapping[str, Any], metric: str) -> tuple:
    primary = _finite(metrics.get(metric))
    pf = _finite(metrics.get("profit_factor"))
    dd = _finite(metrics.get("max_drawdown_r"))
    trades = _finite(metrics.get("trades"))
    return (
        primary,
        pf if pf is not None else -1.0,
        -dd,
        trades,
    )


def _finite(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return -1e18
    return number if math.isfinite(number) else -1e18


def select_config(
    train_metrics_by_config: Mapping[str, Mapping[str, Any]],
    *,
    min_train_trades: int = DEFAULT_MIN_TRAIN_TRADES,
    selection_metric: str = DEFAULT_SELECTION_METRIC,
) -> tuple[str | None, dict[str, Any]]:
    """Pick the best config whose training window has enough trades."""
    eligible: list[tuple[tuple, str]] = []
    rejected: dict[str, str] = {}
    for config_id, metrics in train_metrics_by_config.items():
        trades = int(metrics.get("trades") or 0)
        if trades < int(min_train_trades):
            rejected[config_id] = f"train trades {trades} < {int(min_train_trades)}"
            continue
        eligible.append((_selection_sort_key(metrics, selection_metric), config_id))
    if not eligible:
        return None, {"eligible": 0, "rejected": rejected, "reason": "no_config_meets_min_train_trades"}
    eligible.sort(key=lambda item: item[0], reverse=True)
    return eligible[0][1], {
        "eligible": len(eligible),
        "rejected": rejected,
        "reason": "selected",
    }


def evaluate_walkforward(
    trades_by_config: Mapping[str, Sequence[Mapping[str, Any]]],
    fold_plan: Mapping[str, Any],
    *,
    min_train_trades: int = DEFAULT_MIN_TRAIN_TRADES,
    selection_metric: str = DEFAULT_SELECTION_METRIC,
) -> dict[str, Any]:
    """Run config selection on train windows and report test-window results."""
    if not trades_by_config:
        raise ValueError("trades_by_config is empty.")
    folds = list(fold_plan.get("folds") or [])
    if not folds:
        raise ValueError("fold_plan contains no folds.")

    fold_results: list[dict[str, Any]] = []
    oos_trades: list[Mapping[str, Any]] = []
    for fold in folds:
        train_metrics: dict[str, dict[str, Any]] = {}
        test_metrics: dict[str, dict[str, Any]] = {}
        test_slices: dict[str, list[Mapping[str, Any]]] = {}
        for config_id, trades in trades_by_config.items():
            train_slice = slice_trades(trades, fold["train_start"], fold["train_end"])
            test_slice = slice_trades(trades, fold["test_start"], fold["test_end"])
            train_metrics[config_id] = metrics_for_trades(train_slice)
            test_metrics[config_id] = metrics_for_trades(test_slice)
            test_slices[config_id] = test_slice
        selected, selection_info = select_config(
            train_metrics,
            min_train_trades=min_train_trades,
            selection_metric=selection_metric,
        )
        selected_test_metrics = test_metrics.get(selected) if selected else metrics_for_trades([])
        selected_test_trades = test_slices.get(selected, []) if selected else []
        oos_trades.extend(selected_test_trades)
        fold_results.append(
            {
                "fold": fold["fold"],
                "train": {
                    "start": fold["train_start"],
                    "end": fold["train_end"],
                    "sessions": fold["train_sessions"],
                },
                "test": {
                    "start": fold["test_start"],
                    "end": fold["test_end"],
                    "sessions": fold["test_sessions"],
                },
                "selected_config": selected,
                "selection": selection_info,
                "selected_train_metrics": train_metrics.get(selected) if selected else None,
                "selected_test_metrics": selected_test_metrics,
                "config_test_metrics": test_metrics,
                "config_train_metrics": train_metrics,
            }
        )

    oos_metrics = metrics_for_trades(oos_trades)
    fold_nets = [
        float((f.get("selected_test_metrics") or {}).get("net_total_r") or 0.0)
        for f in fold_results
    ]
    pf = oos_metrics.get("profit_factor")
    no_losses_with_trades = (
        int(oos_metrics.get("trades") or 0) > 0 and int(oos_metrics.get("losses") or 0) == 0
    )
    gate = {
        "min_oos_trades": 100,
        "oos_trades_ok": int(oos_metrics.get("trades") or 0) >= 100,
        "oos_net_r_positive": float(oos_metrics.get("net_total_r") or 0.0) > 0,
        "oos_profit_factor_gt_1_2": (pf is not None and float(pf) > 1.2) or no_losses_with_trades,
        "all_folds_profitable": all(v > 0 for v in fold_nets) if fold_nets else False,
    }
    status = "WALKFORWARD_RESEARCH_PASS" if all(
        gate[k] for k in ("oos_trades_ok", "oos_net_r_positive", "oos_profit_factor_gt_1_2", "all_folds_profitable")
    ) else "NOT_VALIDATED"
    return {
        "fold_plan": {
            "sessions_total": fold_plan.get("sessions_total"),
            "available_sessions": fold_plan.get("available_sessions"),
            "holdout_dates": fold_plan.get("holdout_dates") or [],
            "holdout_sessions": fold_plan.get("holdout_sessions", 0),
            "first_test_start": fold_plan.get("first_test_start"),
            "last_test_end": fold_plan.get("last_test_end"),
        },
        "settings": {
            "min_train_trades": int(min_train_trades),
            "selection_metric": selection_metric,
            "expanding_window": True,
        },
        "folds": fold_results,
        "oos_summary": oos_metrics,
        "gate": gate,
        "status": status,
    }
