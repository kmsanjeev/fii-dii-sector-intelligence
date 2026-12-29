from __future__ import annotations

from datetime import date

from engines.fundamentals.shareholding_engine import (
    _filing_window_end,
    _select_recent_pending,
    _window_is_open,
)


def _window(label: str) -> tuple[str, str, str]:
    return ("01-01-2026", "31-12-2026", label)


def test_filing_window_end_tracks_filing_season() -> None:
    assert _filing_window_end("Q1FY27") == date(2026, 9, 30)
    assert _filing_window_end("Q2FY27") == date(2026, 12, 31)
    assert _filing_window_end("Q3FY27") == date(2027, 3, 31)
    assert _filing_window_end("Q4FY27") == date(2027, 6, 30)
    assert _filing_window_end("not-a-quarter") is None


def test_open_window_respects_scheduled_end_not_clamped_date() -> None:
    assert _window_is_open("Q2FY27", date(2026, 12, 27)) is True
    assert _window_is_open("Q2FY27", date(2027, 1, 1)) is False
    assert _window_is_open("Q1FY27", date(2026, 12, 27)) is False


def test_completed_recent_windows_are_skipped_except_open_window() -> None:
    recent = [_window("Q2FY27"), _window("Q1FY27"), _window("Q4FY26"), _window("Q3FY26")]
    done = {"Q2FY27", "Q1FY27", "Q4FY26", "Q3FY26"}
    pending = _select_recent_pending(recent, done, today=date(2026, 12, 27))
    assert [window[2] for window in pending] == ["Q2FY27"]


def test_missing_windows_are_fetched_without_refetching_complete_history() -> None:
    recent = [_window("Q2FY27"), _window("Q1FY27"), _window("Q4FY26"), _window("Q3FY26")]
    done = {"Q1FY27", "Q4FY26", "Q3FY26"}
    pending = _select_recent_pending(recent, done, today=date(2026, 12, 27))
    assert [window[2] for window in pending] == ["Q2FY27"]


def test_explicit_refresh_or_targeted_mode_keeps_selected_windows() -> None:
    recent = [_window("Q2FY27"), _window("Q1FY27"), _window("Q4FY26")]
    done = {"Q2FY27", "Q1FY27", "Q4FY26"}
    assert len(_select_recent_pending(recent, done, today=date(2026, 12, 27), refresh=True)) == 3
    assert len(_select_recent_pending(recent, done, today=date(2026, 12, 27), targeted=True)) == 3


def test_new_open_quarter_is_fetched_after_boundary() -> None:
    recent = [_window("Q3FY27"), _window("Q2FY27"), _window("Q1FY27"), _window("Q4FY26")]
    done = {"Q2FY27", "Q1FY27", "Q4FY26"}
    pending = _select_recent_pending(recent, done, today=date(2027, 1, 5))
    assert [window[2] for window in pending] == ["Q3FY27"]
