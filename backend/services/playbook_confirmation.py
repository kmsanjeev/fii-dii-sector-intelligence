"""Intraday confirmation gate for Paper Book ARMED -> OPEN entries.

A plan trigger crossing alone is not enough.  Before an ARMED paper trade is
allowed to open, the gate requires latest-session 5m evidence:
  * opening range (first 15 minutes: 09:15-09:30 IST) breakout in trade direction,
  * price on the correct side of session VWAP,
  * relative volume above the configured threshold (default 1.5x).

The gate reads local intraday parquet bars from
``data/intraday/futures/<SYMBOL>/<interval>.parquet`` and derives time-of-day
relative volume from prior sessions.  Missing/insufficient bars fail closed
(``DATA_UNAVAILABLE`` / ``INSUFFICIENT_BARS``), and the evaluation snapshot is
persisted on the paper trade so every entry decision is auditable.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, time
from typing import Any, Mapping

import pandas as pd

from engines.backtest.intraday_store import IST, derive_rel_volume, load_intraday_bars

SESSION_OPEN = time(9, 15)
OR_MINUTES_DEFAULT = 15
MIN_RVOL_DEFAULT = 1.5
BAR_COUNT_FOR_OR = 3  # 15m opening range at 5m bars


@dataclass(frozen=True)
class ConfirmationConfig:
    interval: str = "5m"
    or_minutes: int = OR_MINUTES_DEFAULT
    min_rel_volume: float = MIN_RVOL_DEFAULT
    require_vwap: bool = True
    require_orb: bool = True
    require_rvol: bool = True


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _to_ist_naive(series: pd.Series) -> pd.Series:
    ts = pd.to_datetime(series, errors="coerce")
    if getattr(ts.dt, "tz", None) is not None:
        ts = ts.dt.tz_convert(IST).dt.tz_localize(None)
    return ts


def _fmt(now: datetime) -> str:
    return now.astimezone(IST).strftime("%d %b %Y, %H:%M:%S IST")


def evaluate_confirmation_from_bars(
    symbol: str,
    direction: str,
    price: float,
    entry_trigger: float,
    bars: pd.DataFrame | None,
    now: datetime,
    *,
    config: ConfirmationConfig | None = None,
) -> dict[str, Any]:
    """Evaluate the intraday confirmation gate from an already-loaded bar frame.

    ``bars`` should contain rows for this symbol across one or more sessions with
    columns timestamp/open/high/low/close/volume and ideally rel_volume.  When
    rel_volume is missing, prior-session time-of-day volume is derived.
    """
    cfg = config or ConfirmationConfig()
    symbol = str(symbol or "").strip().upper()
    direction = str(direction or "").upper()
    now_ist = now.astimezone(IST)
    today = now_ist.date().isoformat()
    snapshot: dict[str, Any] = {
        "status": "DATA_UNAVAILABLE",
        "symbol": symbol,
        "direction": direction,
        "checked_at": _fmt(now_ist),
        "session_date": today,
        "price": round(float(price), 2) if _num(price) is not None else None,
        "entry_trigger": round(float(entry_trigger), 2) if _num(entry_trigger) is not None else None,
        "bar_interval": cfg.interval,
        "bar_time": None,
        "bar_close": None,
        "vwap": None,
        "or_high": None,
        "or_low": None,
        "rel_volume": None,
        "min_rel_volume": cfg.min_rel_volume,
        "checks": {"trigger": False, "vwap": False, "orb": False, "rvol": False},
        "reasons": [],
        "config": asdict(cfg),
    }
    if bars is None or bars.empty:
        snapshot["reasons"] = [f"No intraday bars available for {symbol}."]
        return snapshot
    df = bars.copy()
    if "timestamp" not in df.columns:
        snapshot["reasons"] = ["Intraday bars missing timestamp column."]
        return snapshot
    if "symbol" not in df.columns:
        df["symbol"] = symbol
    df["timestamp"] = _to_ist_naive(df["timestamp"])
    for col in ("open", "high", "low", "close", "volume", "rel_volume"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["timestamp", "open", "high", "low", "close"]).sort_values("timestamp")
    if df.empty:
        snapshot["reasons"] = [f"No valid intraday bars for {symbol}."]
        return snapshot
    if "rel_volume" not in df.columns or df["rel_volume"].isna().all():
        df = derive_rel_volume(df)
    else:
        # Fill missing rows from prior sessions while preserving supplied values.
        df = derive_rel_volume(df)
    df["date"] = df["timestamp"].dt.strftime("%Y-%m-%d")
    dates = sorted(df["date"].dropna().unique().tolist())
    session = df[df["date"] == today].copy()
    if session.empty:
        latest = dates[-1] if dates else "none"
        snapshot["status"] = "DATA_UNAVAILABLE"
        snapshot["reasons"] = [
            f"No {cfg.interval} intraday bars for {symbol} on {today} (latest stored session: {latest})."
        ]
        return snapshot

    session = session.reset_index(drop=True)
    minutes = session["timestamp"].dt.hour * 60 + session["timestamp"].dt.minute
    open_min = SESSION_OPEN.hour * 60 + SESSION_OPEN.minute
    or_end = open_min + max(1, int(cfg.or_minutes))
    or_rows = session[(minutes >= open_min) & (minutes < or_end)]
    if len(or_rows) < BAR_COUNT_FOR_OR:
        snapshot["status"] = "INSUFFICIENT_BARS"
        snapshot["reasons"] = [
            f"Need at least {BAR_COUNT_FOR_OR} bars in the {cfg.or_minutes}m opening range for {symbol}; got {len(or_rows)}."
        ]
        return snapshot
    or_high = float(or_rows["high"].max())
    or_low = float(or_rows["low"].min())

    typical = (session["high"] + session["low"] + session["close"]) / 3.0
    volume = session["volume"].fillna(0.0).clip(lower=0.0) if "volume" in session.columns else pd.Series(0.0, index=session.index)
    cum_pv = (typical * volume).cumsum()
    cum_v = volume.cumsum()
    last_idx = max(0, len(session) - 1)
    vwap_val = None
    if float(cum_v.iloc[last_idx]) > 0:
        vwap_val = float(cum_pv.iloc[last_idx] / cum_v.iloc[last_idx])
        vwap = round(vwap_val, 2)
    else:
        vwap = None
    latest = session.iloc[last_idx]
    latest_close = float(latest["close"])
    rel_volume = _num(latest.get("rel_volume"))
    if rel_volume is None:
        rel_volume = 1.0

    price_f = float(price)
    trigger_f = float(entry_trigger)
    long = direction == "LONG"
    trigger_crossed = price_f >= trigger_f if long else price_f <= trigger_f
    vwap_ok = vwap is not None and (price_f > vwap if long else price_f < vwap)
    orb_ok = price_f >= or_high if long else price_f <= or_low
    rvol_ok = rel_volume >= float(cfg.min_rel_volume)

    snapshot.update({
        "bar_time": str(latest["timestamp"]),
        "bar_close": round(latest_close, 2),
        "vwap": vwap,
        "or_high": round(or_high, 2),
        "or_low": round(or_low, 2),
        "rel_volume": round(float(rel_volume), 3),
        "checks": {
            "trigger": bool(trigger_crossed),
            "vwap": bool(vwap_ok),
            "orb": bool(orb_ok),
            "rvol": bool(rvol_ok),
        },
    })
    if not trigger_crossed:
        snapshot["status"] = "WAITING_TRIGGER"
        snapshot["reasons"] = [f"Trigger not crossed ({price_f:.2f} vs {trigger_f:.2f})."]
        return snapshot
    reasons: list[str] = []
    if cfg.require_vwap and not vwap_ok:
        reasons.append(
            f"Price {price_f:.2f} is not {'above' if long else 'below'} VWAP {vwap:.2f}."
            if vwap is not None else "Session VWAP unavailable (zero volume bars)."
        )
    if cfg.require_orb and not orb_ok:
        reasons.append(
            f"Price {price_f:.2f} has not broken the {cfg.or_minutes}m OR {'high' if long else 'low'} "
            f"{or_high:.2f}/{or_low:.2f}."
        )
    if cfg.require_rvol and not rvol_ok:
        reasons.append(f"Relative volume {rel_volume:.2f}x below threshold {cfg.min_rel_volume:.2f}x.")
    snapshot["status"] = "CONFIRMED" if not reasons else "BLOCKED"
    snapshot["reasons"] = reasons
    return snapshot


def load_confirmation_bars(symbol: str, interval: str = "5m") -> pd.DataFrame:
    bars = load_intraday_bars([symbol], interval)
    if bars is None or bars.empty:
        return pd.DataFrame()
    return derive_rel_volume(bars)


def build_confirmation_snapshot(
    symbol: str,
    direction: str,
    price: float,
    entry_trigger: float,
    now: datetime,
    *,
    config: ConfirmationConfig | None = None,
    bars: pd.DataFrame | None = None,
) -> dict[str, Any]:
    cfg = config or ConfirmationConfig()
    frame = bars if bars is not None else load_confirmation_bars(symbol, cfg.interval)
    return evaluate_confirmation_from_bars(symbol, direction, price, entry_trigger, frame, now, config=cfg)
