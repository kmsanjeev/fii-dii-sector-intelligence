"""Today's Futures Playbook — transparent long/short screening plans.

Phase 1 deliberately uses only existing EOD datasets (technical indicators,
key levels, F&O intelligence, sector rotation, participant regime and the
nearest F&O contract lot size from the latest NSE F&O bhavcopy).  It produces
bounded, risk-sized LONG and SHORT plans with explicit invalidation and stops.

Important truthfulness boundary:
* Screening scores are NOT calibrated win probabilities.  They are transparent
  heuristics and are marked ``UNCALIBRATED / PAPER ONLY`` until an intraday
  futures backtest and forward paper trading validate each setup.
* Intraday confirmation (5m/15m VWAP/volume) is still required at execution.
* Margin requirement is NOT estimated here; verify with the broker.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from engines.common import config as cfg

IST = timezone(timedelta(hours=5, minutes=30))
CONTRACT_VERSION = "futures-playbook-1.0"
CAPITAL_DEFAULT = 1_000_000.0
RISK_PCT_DEFAULT = 0.5
PER_SIDE_DEFAULT = 3
MIN_SCORE_DEFAULT = 50.0
MIN_TURNOVER_DEFAULT = 5e8       # F&O daily turnover floor (source units)
MIN_VOLUME_DEFAULT = 1_000.0     # contracts traded floor
MIN_ATR_PCT = 0.35
MAX_ATR_PCT = 8.0

LONG_ROTATION = {
    "STRONG_ACCUMULATION": 14.0,
    "EARLY_ROTATION": 12.0,
    "PRICE_LED": 8.0,
    "NEUTRAL": 0.0,
    "DISTRIBUTION": -14.0,
}
SHORT_ROTATION = {
    "DISTRIBUTION": 14.0,
    "NEUTRAL": 0.0,
    "PRICE_LED": -6.0,
    "EARLY_ROTATION": -10.0,
    "STRONG_ACCUMULATION": -14.0,
}
LONG_OI = {
    "LONG_BUILDUP": 12.0,
    "SHORT_COVERING": 6.0,
    "LONG_UNWINDING": -8.0,
    "SHORT_BUILDUP": -14.0,
    "NEUTRAL": 0.0,
}
SHORT_OI = {
    "SHORT_BUILDUP": 14.0,
    "LONG_UNWINDING": 8.0,
    "SHORT_COVERING": -6.0,
    "LONG_BUILDUP": -12.0,
    "NEUTRAL": 0.0,
}


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _round(value: Any, digits: int = 2) -> float | None:
    number = _num(value)
    return round(number, digits) if number is not None else None


def _text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except Exception:
        pass
    return str(value).strip()


def _read_local_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        from engines.common import pg_datasets

        return pg_datasets._ORIG_READ_CSV(path, low_memory=False)
    except Exception:
        return pd.read_csv(path, low_memory=False)


def _latest_fno_bhavcopy(data_dir: Path) -> Path | None:
    root = data_dir / "NSE" / "bhavcopy" / "fno"
    if not root.exists():
        return None
    files = sorted(root.rglob("fo_*.csv"))
    return files[-1] if files else None


def load_playbook_frames(data_dir: Path | None = None) -> dict[str, pd.DataFrame]:
    """Load the EOD frames used by the playbook from local files."""
    root = Path(data_dir) if data_dir is not None else cfg.DATA_DIR
    intel = root / "intelligence"
    fno_path = _latest_fno_bhavcopy(root)
    bhav = _read_local_csv(fno_path) if fno_path is not None else pd.DataFrame()
    if not bhav.empty and "FinInstrmTp" in bhav.columns:
        bhav = bhav[bhav["FinInstrmTp"].astype(str).str.upper().isin({"STF", "IDF"})].copy()
    return {
        "technical": _read_local_csv(intel / "technical_indicators.csv"),
        "key_levels": _read_local_csv(intel / "key_levels.csv"),
        "fno_intelligence": _read_local_csv(intel / "fno_intelligence.csv"),
        "sector_rotation": _read_local_csv(intel / "sector_rotation_intelligence.csv"),
        "participant_intelligence": _read_local_csv(intel / "participant_intelligence.csv"),
        "bull_run": _read_local_csv(intel / "bull_run_probability.csv"),
        "fno_bhavcopy": bhav,
    }


def _by_symbol(frame: pd.DataFrame | None) -> dict[str, Mapping[str, Any]]:
    if frame is None or frame.empty or "symbol" not in frame.columns:
        return {}
    out: dict[str, Mapping[str, Any]] = {}
    for row in frame.to_dict(orient="records"):
        symbol = _text(row.get("symbol")).upper()
        if symbol and symbol not in out:
            out[symbol] = row
    return out


def _parse_day(value: Any) -> date | None:
    text = _text(value)[:10]
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _latest_rotation_map(frame: pd.DataFrame | None) -> tuple[dict[str, Mapping[str, Any]], str | None]:
    if frame is None or frame.empty or "sector" not in frame.columns:
        return {}, None
    if "date" in frame.columns:
        dates = pd.to_datetime(frame["date"], errors="coerce")
        if dates.notna().any():
            latest = dates.max()
            frame = frame[dates == latest]
            as_of = latest.strftime("%Y-%m-%d")
        else:
            as_of = None
    else:
        as_of = None
    out: dict[str, Mapping[str, Any]] = {}
    for row in frame.to_dict(orient="records"):
        sector = _text(row.get("sector")).upper()
        if sector:
            out[sector] = row
    return out, as_of


def _lot_size_map(bhav: pd.DataFrame | None) -> dict[str, int]:
    if bhav is None or bhav.empty or "FinInstrmId" not in bhav.columns:
        return {}
    out: dict[str, int] = {}
    for row in bhav.to_dict(orient="records"):
        contract = _num(row.get("FinInstrmId"))
        lot = _num(row.get("NewBrdLotQty"))
        if contract is not None and lot is not None and lot > 0:
            out[str(int(contract))] = int(lot)
    return out


def _score_long(
    *,
    trend: str,
    rsi: float | None,
    macd_cross: str,
    adx: float | None,
    adx_direction: str,
    adx_strength: str,
    oi_signal: str,
    stale_factor: float,
    rotation: str,
    ret_30d: float | None,
    prox_52w_high: float | None,
    close: float,
    atr: float,
    conf_res_1: float | None,
) -> tuple[float, list[str]]:
    score = 50.0
    reasons: list[str] = []

    if trend == "STRONG_UPTREND":
        score += 18; reasons.append("Daily trend STRONG_UPTREND (above key DMAs)")
    elif trend == "UPTREND":
        score += 12; reasons.append("Daily trend UPTREND")
    elif trend == "CONSOLIDATING":
        score += 3; reasons.append("Daily trend CONSOLIDATING")
    elif trend == "DOWNTREND":
        score -= 18; reasons.append("Daily trend DOWNTREND (long headwind)")
    elif trend == "INSUFFICIENT_DATA":
        score -= 8

    if rsi is not None:
        if 50 <= rsi <= 68:
            score += 8; reasons.append(f"RSI {rsi:.1f} in constructive momentum zone")
        elif 45 <= rsi < 50:
            score += 3
        elif 68 < rsi <= 75:
            score += 2
        elif rsi > 75:
            score -= 3; reasons.append(f"RSI {rsi:.1f} overbought")
        elif rsi < 45:
            score -= 8; reasons.append(f"RSI {rsi:.1f} weak")

    if macd_cross in ("BULLISH", "BULLISH_CROSS"):
        score += 5; reasons.append(f"MACD {macd_cross}")
    elif macd_cross in ("BEARISH", "BEARISH_CROSS"):
        score -= 5

    if adx is not None and adx_strength in ("STRONG_TREND", "MODERATE_TREND"):
        if adx_direction == "BULLISH":
            score += 5; reasons.append(f"ADX {adx:.1f} bullish trend")
        elif adx_direction == "BEARISH":
            score -= 5

    oi_points = LONG_OI.get(oi_signal, 0.0) * stale_factor
    if oi_points:
        score += oi_points
        reasons.append(f"F&O OI signal {oi_signal} ({oi_points:+.1f})")

    rot_points = LONG_ROTATION.get(rotation, 0.0)
    if rot_points:
        score += rot_points
        reasons.append(f"Sector rotation {rotation} ({rot_points:+.0f})")

    if ret_30d is not None:
        if ret_30d > 5:
            score += 5; reasons.append(f"30D relative momentum {ret_30d:+.1f}%")
        elif ret_30d > 0:
            score += 2
        elif ret_30d < -10:
            score -= 5

    if prox_52w_high is not None and prox_52w_high >= -5:
        score += 3; reasons.append(f"Within {abs(prox_52w_high):.1f}% of 52W high")

    if conf_res_1 is not None:
        if close > conf_res_1:
            score += 2
        elif 0 < conf_res_1 - close <= atr:
            score += 4; reasons.append(f"Near breakout level {conf_res_1:.2f}")

    return max(0.0, min(100.0, score)), reasons


def _score_short(
    *,
    trend: str,
    rsi: float | None,
    macd_cross: str,
    adx: float | None,
    adx_direction: str,
    adx_strength: str,
    oi_signal: str,
    stale_factor: float,
    rotation: str,
    ret_30d: float | None,
    prox_52w_high: float | None,
    close: float,
    atr: float,
    conf_sup_1: float | None,
) -> tuple[float, list[str]]:
    score = 50.0
    reasons: list[str] = []

    if trend == "DOWNTREND":
        score += 18; reasons.append("Daily trend DOWNTREND (below key DMAs)")
    elif trend == "CONSOLIDATING":
        score += 3
    elif trend == "UPTREND":
        score -= 12; reasons.append("Daily trend UPTREND (short headwind)")
    elif trend == "STRONG_UPTREND":
        score -= 18; reasons.append("Daily trend STRONG_UPTREND (short headwind)")
    elif trend == "INSUFFICIENT_DATA":
        score -= 8

    if rsi is not None:
        if 32 <= rsi <= 50:
            score += 8; reasons.append(f"RSI {rsi:.1f} weak momentum zone")
        elif 50 < rsi <= 55:
            score += 3
        elif 25 <= rsi < 32:
            score += 2
        elif rsi < 25:
            score -= 3; reasons.append(f"RSI {rsi:.1f} oversold")
        elif rsi > 55:
            score -= 8; reasons.append(f"RSI {rsi:.1f} strong")

    if macd_cross in ("BEARISH", "BEARISH_CROSS"):
        score += 5; reasons.append(f"MACD {macd_cross}")
    elif macd_cross in ("BULLISH", "BULLISH_CROSS"):
        score -= 5

    if adx is not None and adx_strength in ("STRONG_TREND", "MODERATE_TREND"):
        if adx_direction == "BEARISH":
            score += 5; reasons.append(f"ADX {adx:.1f} bearish trend")
        elif adx_direction == "BULLISH":
            score -= 5

    oi_points = SHORT_OI.get(oi_signal, 0.0) * stale_factor
    if oi_points:
        score += oi_points
        reasons.append(f"F&O OI signal {oi_signal} ({oi_points:+.1f})")

    rot_points = SHORT_ROTATION.get(rotation, 0.0)
    if rot_points:
        score += rot_points
        reasons.append(f"Sector rotation {rotation} ({rot_points:+.0f})")

    if ret_30d is not None:
        if ret_30d < -5:
            score += 5; reasons.append(f"30D relative weakness {ret_30d:+.1f}%")
        elif ret_30d < 0:
            score += 2
        elif ret_30d > 10:
            score -= 5

    if prox_52w_high is not None and prox_52w_high <= -30:
        score += 3; reasons.append(f"{abs(prox_52w_high):.1f}% below 52W high")

    if conf_sup_1 is not None:
        if close < conf_sup_1:
            score += 2
        elif 0 < close - conf_sup_1 <= atr:
            score += 4; reasons.append(f"Near breakdown level {conf_sup_1:.2f}")

    return max(0.0, min(100.0, score)), reasons


def _levels(
    direction: str,
    *,
    close: float,
    atr: float,
    conf_res_1: float | None,
    conf_sup_1: float | None,
    target_r1: float = 1.5,
    target_r2: float = 2.5,
) -> dict[str, Any]:
    """Build trigger, entry zone, structural/ATR stop and targets."""
    if direction == "LONG":
        if conf_res_1 is not None and close < conf_res_1 <= close + 1.2 * atr:
            trigger = conf_res_1
        else:
            trigger = close + 0.15 * atr
        trigger = round(trigger, 2)
        zone_low = round(trigger - 0.25 * atr, 2)
        zone_high = round(trigger + 0.15 * atr, 2)
        min_dist = max(0.35 * atr, 0.0025 * trigger)
        max_dist = 1.3 * atr
        stop: float | None = None
        if conf_sup_1 is not None and conf_sup_1 < trigger:
            structural = conf_sup_1 * 0.995
            distance = trigger - structural
            if min_dist <= distance <= max_dist:
                stop = structural
        if stop is None:
            stop = trigger - max(min_dist, min(0.7 * atr, max_dist))
        stop = round(stop, 2)
        risk = round(trigger - stop, 2)
        if risk <= 0:
            risk = round(max(0.35 * atr, 0.0025 * trigger), 2)
            stop = round(trigger - risk, 2)
        t1 = round(trigger + target_r1 * risk, 2)
        t2 = round(trigger + target_r2 * risk, 2)
    else:
        if conf_sup_1 is not None and close - 1.2 * atr <= conf_sup_1 < close:
            trigger = conf_sup_1
        else:
            trigger = close - 0.15 * atr
        trigger = round(trigger, 2)
        zone_low = round(trigger - 0.15 * atr, 2)
        zone_high = round(trigger + 0.25 * atr, 2)
        min_dist = max(0.35 * atr, 0.0025 * trigger)
        max_dist = 1.3 * atr
        stop = None
        if conf_res_1 is not None and conf_res_1 > trigger:
            structural = conf_res_1 * 1.005
            distance = structural - trigger
            if min_dist <= distance <= max_dist:
                stop = structural
        if stop is None:
            stop = trigger + max(min_dist, min(0.7 * atr, max_dist))
        stop = round(stop, 2)
        risk = round(stop - trigger, 2)
        if risk <= 0:
            risk = round(max(0.35 * atr, 0.0025 * trigger), 2)
            stop = round(trigger + risk, 2)
        t1 = round(trigger - target_r1 * risk, 2)
        t2 = round(trigger - target_r2 * risk, 2)

    return {
        "trigger": trigger,
        "zone_low": zone_low,
        "zone_high": zone_high,
        "stop_loss": stop,
        "risk_per_unit": risk,
        "targets": {"t1": t1, "t2": t2, "target_r1": target_r1, "target_r2": target_r2},
    }


def _setup_label(direction: str, trend: str, rotation: str, oi_signal: str) -> str:
    oi_confirms = (
        oi_signal in ("LONG_BUILDUP", "SHORT_COVERING")
        if direction == "LONG"
        else oi_signal in ("SHORT_BUILDUP", "LONG_UNWINDING")
    )
    rotation_positive = (
        rotation in ("STRONG_ACCUMULATION", "EARLY_ROTATION", "PRICE_LED")
        if direction == "LONG"
        else rotation == "DISTRIBUTION"
    )
    if oi_confirms and trend in ("STRONG_UPTREND", "UPTREND", "DOWNTREND"):
        return "TREND + OI CONFIRMATION"
    if rotation_positive:
        return "SECTOR ROTATION MOMENTUM"
    return "TREND CONTINUATION" if direction == "LONG" else "TREND BREAKDOWN"


def _build_plan(
    direction: str,
    *,
    symbol: str,
    sector: str,
    score: float,
    reasons: list[str],
    setup: str,
    levels: dict[str, Any],
    close: float,
    atr: float,
    lot_size: int | None,
    capital: float,
    risk_pct: float,
    rotation: str,
    oi_signal: str,
    trend: str,
    rsi: float | None,
    ret_30d: float | None,
    as_of: dict[str, str | None],
) -> dict[str, Any]:
    risk_budget = capital * risk_pct / 100.0
    risk_per_unit = float(levels["risk_per_unit"])
    one_lot_risk = round(risk_per_unit * lot_size, 2) if lot_size else None
    lots: int | None = None
    qty: int | None = None
    tradable = False
    sizing_note = ""
    if lot_size is None:
        sizing_note = "Lot size unavailable from F&O contract master; verify before ordering."
    elif one_lot_risk and one_lot_risk > 0:
        lots = int(math.floor(risk_budget / one_lot_risk))
        if lots >= 1:
            qty = lots * lot_size
            tradable = True
        else:
            lots = 0
            qty = 0
            sizing_note = (
                f"1 lot risk Rs {one_lot_risk:,.0f} exceeds per-trade budget Rs {risk_budget:,.0f}; "
                "raise capital/risk budget or skip."
            )
    max_loss = round((one_lot_risk if lots in (None, 0) and one_lot_risk else (one_lot_risk or 0) * (lots or 0)), 2) if one_lot_risk else None
    reward_t1 = round(risk_per_unit * 1.5 * (qty if qty else (lot_size or 0)), 2) if lot_size else None
    reward_t2 = round(risk_per_unit * 2.5 * (qty if qty else (lot_size or 0)), 2) if lot_size else None

    if score >= 75:
        grade = "A_WATCH"
    elif score >= 62:
        grade = "B_WATCH"
    elif score >= 52:
        grade = "C_WATCH"
    else:
        grade = "WATCH"

    rationale = list(reasons)
    if not rationale:
        rationale = ["Passed liquidity/ATR filters; awaiting intraday confirmation."]
    invalidation = [
        f"Skip if price cannot trigger/close beyond entry zone ({levels['zone_low']:.2f}-{levels['zone_high']:.2f}).",
        f"Invalid on a 5m/15m close beyond stop {levels['stop_loss']:.2f}.",
        "No fresh entry after 13:00 IST; square off by 15:15 IST for intraday futures.",
        "Skip around earnings/results event or if market regime flips against direction.",
    ]
    return {
        "symbol": symbol,
        "sector": sector,
        "direction": direction,
        "setup": setup,
        "confidence": {
            "screening_score": round(score, 1),
            "grade": grade,
            "status": "UNCALIBRATED",
            "note": "EOD screening heuristic only. Not a win probability; backtest + paper trading required.",
        },
        "entry": {
            "trigger": levels["trigger"],
            "zone_low": levels["zone_low"],
            "zone_high": levels["zone_high"],
        },
        "stop_loss": levels["stop_loss"],
        "stop_distance_pct": round(risk_per_unit / levels["trigger"] * 100.0, 2),
        "targets": levels["targets"],
        "reward_risk": {"t1": 1.5, "t2": 2.5},
        "sizing": {
            "lot_size": lot_size,
            "lots": lots,
            "qty": qty,
            "risk_budget_inr": round(risk_budget, 2),
            "one_lot_risk_inr": one_lot_risk,
            "max_loss_inr": max_loss,
            "reward_t1_inr": reward_t1,
            "reward_t2_inr": reward_t2,
            "tradable": tradable,
            "note": sizing_note or "Risk-based sizing; margin not included — verify with broker.",
        },
        "rationale": rationale,
        "invalidation": invalidation,
        "data": {
            "close": round(close, 2),
            "atr_14": round(atr, 2),
            "atr_pct": round(atr / close * 100.0, 2),
            "trend": trend,
            "rsi": round(rsi, 2) if rsi is not None else None,
            "ret_30d": round(ret_30d, 2) if ret_30d is not None else None,
            "fno_oi_signal": oi_signal,
            "sector_rotation": rotation,
            "as_of_technical": as_of.get("technical"),
            "as_of_fno": as_of.get("fno"),
        },
        "paper_only": True,
    }


def build_playbook(
    frames: Mapping[str, pd.DataFrame] | None = None,
    *,
    data_dir: Path | None = None,
    capital: float = CAPITAL_DEFAULT,
    risk_pct: float = RISK_PCT_DEFAULT,
    per_side: int = PER_SIDE_DEFAULT,
    min_score: float = MIN_SCORE_DEFAULT,
) -> dict[str, Any]:
    """Build today's long/short futures screening plans from EOD frames."""
    data = dict(frames) if frames is not None else load_playbook_frames(data_dir)
    technical = _by_symbol(data.get("technical"))
    key_levels = _by_symbol(data.get("key_levels"))
    fno = _by_symbol(data.get("fno_intelligence"))
    bull = _by_symbol(data.get("bull_run"))
    rotation_map, rotation_as_of = _latest_rotation_map(data.get("sector_rotation"))
    lots_by_contract = _lot_size_map(data.get("fno_bhavcopy"))

    tech_as_of = next(
        (_text(r.get("as_of_date"))[:10] for r in technical.values() if _text(r.get("as_of_date"))),
        None,
    )
    fno_as_of = next(
        (_text(r.get("as_of_date"))[:10] for r in fno.values() if _text(r.get("as_of_date"))),
        None,
    )
    oi_stale_days = 0
    if tech_as_of and fno_as_of:
        t_day, f_day = _parse_day(tech_as_of), _parse_day(fno_as_of)
        if t_day and f_day:
            oi_stale_days = max(0, (t_day - f_day).days)
    oi_stale = oi_stale_days > 2
    stale_factor = 0.5 if oi_stale else 1.0

    participant = data.get("participant_intelligence")
    regime = "UNKNOWN"
    smart_money = None
    participant_date = None
    if participant is not None and not participant.empty:
        frame = participant.copy()
        if "date" in frame.columns:
            frame["_date"] = pd.to_datetime(frame["date"], errors="coerce")
            frame = frame.sort_values("_date")
            latest = frame.iloc[-1]
            participant_date = _text(latest.get("date"))[:10]
        else:
            latest = frame.iloc[-1]
        regime = _text(latest.get("Market_Regime")).upper() or "UNKNOWN"
        smart_money = _round(latest.get("Smart_Money_Score"))
    rot_counts: dict[str, int] = {}
    for row in rotation_map.values():
        signal = _text(row.get("rotation_signal")).upper() or "NEUTRAL"
        rot_counts[signal] = rot_counts.get(signal, 0) + 1

    warnings: list[str] = [
        "Scores are UNCALIBRATED EOD screening heuristics, not win probabilities; paper-trade/backtest first.",
        "Intraday confirmation (5m/15m VWAP + relative volume) is required before entry.",
        "Futures margin is not estimated; verify margin, lot size and contract expiry with your broker.",
    ]
    if oi_stale:
        warnings.append(
            f"F&O snapshot {fno_as_of} is {oi_stale_days} day(s) older than price data {tech_as_of}; "
            "OI contribution is down-weighted 50% and must be refreshed intraday."
        )
    if regime not in ("BULLISH", "UPTREND", "POSITIVE", "NEUTRAL"):
        warnings.append(f"Market regime {regime} is not supportive; reduce size or prefer no-trade.")
    if not technical or not fno:
        return {
            "contract_version": CONTRACT_VERSION,
            "error": "Required EOD frames unavailable (technical/fno_intelligence).",
            "as_of": {"technical": tech_as_of, "fno": fno_as_of, "rotation": rotation_as_of, "participant": participant_date},
            "market_context": {"regime": regime, "smart_money_score": smart_money, "rotation_counts": rot_counts},
            "longs": [], "shorts": [], "no_trade": True,
            "no_trade_reason": "Required EOD frames unavailable.",
            "warnings": warnings,
        }

    scored_long: list[dict[str, Any]] = []
    scored_short: list[dict[str, Any]] = []
    universe = 0
    for symbol, frow in fno.items():
        if _text(frow.get("underlying_type")).upper() != "STOCK":
            continue
        trow = technical.get(symbol)
        if trow is None:
            continue
        krow = key_levels.get(symbol, {})
        brow = bull.get(symbol, {})
        close = _num(trow.get("close_now")) or _num(krow.get("close"))
        atr = _num(trow.get("atr_14")) or _num(krow.get("atr_14"))
        if close is None or close <= 0 or atr is None or atr <= 0:
            continue
        atr_pct = atr / close * 100.0
        if atr_pct < MIN_ATR_PCT or atr_pct > MAX_ATR_PCT:
            continue
        turnover = _num(frow.get("turnover")) or 0.0
        volume = _num(frow.get("contracts_volume")) or 0.0
        if turnover < MIN_TURNOVER_DEFAULT or volume < MIN_VOLUME_DEFAULT:
            continue
        universe += 1
        sector = _text(brow.get("sector")).upper() or _text(krow.get("sector")).upper() or "UNKNOWN"
        rotation = _text((rotation_map.get(sector) or {}).get("rotation_signal")).upper() or "NEUTRAL"
        trend = _text(trow.get("trend_signal")).upper() or "INSUFFICIENT_DATA"
        rsi = _num(trow.get("rsi"))
        macd_cross = _text(trow.get("macd_cross")).upper()
        adx = _num(trow.get("adx"))
        adx_direction = _text(trow.get("adx_direction")).upper()
        adx_strength = _text(trow.get("adx_strength")).upper()
        oi_signal = _text(frow.get("oi_signal")).upper() or "NEUTRAL"
        ret_30d = _num(brow.get("ret_30d"))
        prox_52w_high = _num(trow.get("prox_52w_high"))
        conf_res_1 = _num(krow.get("conf_res_1"))
        conf_sup_1 = _num(krow.get("conf_sup_1"))

        long_score, long_reasons = _score_long(
            trend=trend, rsi=rsi, macd_cross=macd_cross, adx=adx,
            adx_direction=adx_direction, adx_strength=adx_strength,
            oi_signal=oi_signal, stale_factor=stale_factor, rotation=rotation,
            ret_30d=ret_30d, prox_52w_high=prox_52w_high, close=close, atr=atr,
            conf_res_1=conf_res_1,
        )
        short_score, short_reasons = _score_short(
            trend=trend, rsi=rsi, macd_cross=macd_cross, adx=adx,
            adx_direction=adx_direction, adx_strength=adx_strength,
            oi_signal=oi_signal, stale_factor=stale_factor, rotation=rotation,
            ret_30d=ret_30d, prox_52w_high=prox_52w_high, close=close, atr=atr,
            conf_sup_1=conf_sup_1,
        )
        contract = _num(frow.get("contract_id"))
        lot_size = lots_by_contract.get(str(int(contract))) if contract is not None else None
        as_of = {"technical": tech_as_of, "fno": fno_as_of}
        common = dict(
            symbol=symbol, sector=sector, close=close, atr=atr, lot_size=lot_size,
            capital=capital, risk_pct=risk_pct, rotation=rotation, oi_signal=oi_signal,
            trend=trend, rsi=rsi, ret_30d=ret_30d, as_of=as_of,
        )
        if long_score >= min_score:
            levels = _levels("LONG", close=close, atr=atr, conf_res_1=conf_res_1, conf_sup_1=conf_sup_1)
            scored_long.append(_build_plan(
                "LONG", score=long_score, reasons=long_reasons,
                setup=_setup_label("LONG", trend, rotation, oi_signal), levels=levels, **common,
            ))
        if short_score >= min_score:
            levels = _levels("SHORT", close=close, atr=atr, conf_res_1=conf_res_1, conf_sup_1=conf_sup_1)
            scored_short.append(_build_plan(
                "SHORT", score=short_score, reasons=short_reasons,
                setup=_setup_label("SHORT", trend, rotation, oi_signal), levels=levels, **common,
            ))

    def _select(plans: list[dict[str, Any]]) -> list[dict[str, Any]]:
        plans.sort(key=lambda p: (not p["sizing"]["tradable"], -p["confidence"]["screening_score"], p["symbol"]))
        chosen: list[dict[str, Any]] = []
        sectors: set[str] = set()
        for plan in plans:
            if plan["sector"] in sectors and plan["sector"] != "UNKNOWN":
                continue
            chosen.append(plan)
            sectors.add(plan["sector"])
            if len(chosen) >= per_side:
                break
        return chosen

    longs = _select(scored_long)
    shorts = _select(scored_short)
    no_trade = not longs and not shorts
    no_trade_reason = (
        "No stock futures passed the current score/liquidity/ATR filters; stay flat or wait for intraday confirmation."
        if no_trade else None
    )
    if not no_trade:
        warnings.append(
            "Plans are EOD-derived pre-market watchlists; confirm 5m/15m VWAP breakout/breakdown, relative volume and spread before entry."
        )

    return {
        "contract_version": CONTRACT_VERSION,
        "as_of": {
            "technical": tech_as_of,
            "fno": fno_as_of,
            "rotation": rotation_as_of,
            "participant": participant_date,
            "generated_at": datetime.now(IST).strftime("%d %b %Y, %H:%M IST"),
        },
        "market_context": {
            "regime": regime,
            "smart_money_score": smart_money,
            "rotation_counts": rot_counts,
            "stance": "CAUTIOUS" if regime in ("NEUTRAL", "UNKNOWN") else regime,
        },
        "inputs": {
            "capital": round(float(capital), 2),
            "risk_per_trade_pct": round(float(risk_pct), 3),
            "risk_budget_inr": round(float(capital) * float(risk_pct) / 100.0, 2),
            "per_side": int(per_side),
            "min_score": round(float(min_score), 1),
            "filters": {
                "min_turnover": MIN_TURNOVER_DEFAULT,
                "min_contracts_volume": MIN_VOLUME_DEFAULT,
                "atr_pct_range": [MIN_ATR_PCT, MAX_ATR_PCT],
            },
        },
        "universe_scanned": len(fno),
        "universe_eligible": universe,
        "scored_long": len(scored_long),
        "scored_short": len(scored_short),
        "longs": longs,
        "shorts": shorts,
        "no_trade": no_trade,
        "no_trade_reason": no_trade_reason,
        "validation": {
            "status": "UNCALIBRATED",
            "paper_only": True,
            "note": "Phase 1 EOD screening heuristics. No intraday futures backtest/forward calibration yet.",
        },
        "warnings": warnings,
    }
