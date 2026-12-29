"""Tests for the 5m ORB + VWAP + relative-volume confirmation gate."""

from __future__ import annotations

from datetime import datetime

import pandas as pd

from backend.services.playbook_confirmation import (
    ConfirmationConfig,
    build_confirmation_snapshot,
    evaluate_confirmation_from_bars,
)


def _ist(day: int, hour: int, minute: int) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=pd.Timestamp("2026-12-29T00:00:00+05:30").tz)


def _bars(day: str = "2026-12-29", *, rel_volume_last: float = 2.0, include_or: bool = True) -> pd.DataFrame:
    times = ["09:15", "09:20", "09:25", "09:30", "09:35"] if include_or else ["09:30", "09:35"]
    # Opening range 09:15-09:30: high 102, low 100; later bars rise to 103-105.
    opens = [100.5, 100.8, 101.2, 101.8, 102.4]
    highs = [101.0, 102.0, 101.5, 102.8, 105.0]
    lows = [100.0, 100.4, 100.8, 101.2, 102.0]
    closes = [100.8, 101.5, 101.2, 102.5, 104.0]
    volumes = [1000, 1200, 1100, 3000, 4000]
    rel = [2.0, 2.0, 2.0, 2.0, rel_volume_last]
    return pd.DataFrame({
        "timestamp": [f"{day} {t}:00" for t in times],
        "open": opens[: len(times)], "high": highs[: len(times)], "low": lows[: len(times)],
        "close": closes[: len(times)], "volume": volumes[: len(times)],
        "rel_volume": rel[: len(times)],
    })


def _now() -> datetime:
    tz = pd.Timestamp("2026-12-29T00:00:00+05:30").tz
    return datetime(2026, 12, 29, 9, 40, tzinfo=tz)


def test_confirmation_confirms_long_orb_vwap_rvol():
    snap = evaluate_confirmation_from_bars("LONGSTRONG", "LONG", 104.0, 102.0, _bars(), _now())
    assert snap["status"] == "CONFIRMED"
    assert snap["checks"] == {"trigger": True, "vwap": True, "orb": True, "rvol": True}
    assert snap["or_high"] == 102.0 and snap["or_low"] == 100.0
    assert snap["vwap"] is not None and snap["vwap"] < 104.0
    assert snap["rel_volume"] == 2.0
    assert snap["reasons"] == []


def test_confirmation_blocks_low_relative_volume():
    snap = evaluate_confirmation_from_bars(
        "LONGSTRONG", "LONG", 104.0, 102.0, _bars(rel_volume_last=1.0), _now()
    )
    assert snap["status"] == "BLOCKED"
    assert snap["checks"]["rvol"] is False
    assert any("Relative volume" in r for r in snap["reasons"])


def test_confirmation_blocks_short_when_orb_not_broken_or_vwap_wrong():
    snap = evaluate_confirmation_from_bars("SHORTWEAK", "SHORT", 99.0, 100.0, _bars(), _now())
    # price 99 is below OR low 100 and below VWAP, trigger crossed -> confirmed only if RVOL ok.
    assert snap["status"] == "CONFIRMED"
    # Raise price above VWAP/OR low -> blocked.
    snap2 = evaluate_confirmation_from_bars("SHORTWEAK", "SHORT", 101.5, 102.0, _bars(), _now())
    assert snap2["status"] == "BLOCKED"
    assert snap2["checks"]["vwap"] is False or snap2["checks"]["orb"] is False


def test_confirmation_waiting_trigger_and_missing_or_insufficient_bars():
    wait = evaluate_confirmation_from_bars("LONGSTRONG", "LONG", 100.5, 102.0, _bars(), _now())
    assert wait["status"] == "WAITING_TRIGGER"
    assert wait["checks"]["trigger"] is False

    missing = evaluate_confirmation_from_bars("LONGSTRONG", "LONG", 104.0, 102.0, pd.DataFrame(), _now())
    assert missing["status"] == "DATA_UNAVAILABLE"

    wrong_day = evaluate_confirmation_from_bars("LONGSTRONG", "LONG", 104.0, 102.0, _bars(day="2026-12-28"), _now())
    assert wrong_day["status"] == "DATA_UNAVAILABLE"
    assert "latest stored session: 2026-12-28" in " ".join(wrong_day["reasons"])

    insufficient = evaluate_confirmation_from_bars(
        "LONGSTRONG", "LONG", 104.0, 102.0, _bars(include_or=False), _now()
    )
    assert insufficient["status"] == "INSUFFICIENT_BARS"


def test_build_confirmation_snapshot_uses_injected_bars_and_config():
    cfg = ConfirmationConfig(min_rel_volume=3.0)
    snap = build_confirmation_snapshot(
        "LONGSTRONG", "LONG", 104.0, 102.0, _now(), config=cfg, bars=_bars(rel_volume_last=2.0)
    )
    assert snap["status"] == "BLOCKED"
    assert snap["min_rel_volume"] == 3.0
    assert snap["checks"]["rvol"] is False
