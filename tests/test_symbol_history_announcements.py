"""Symbol/corporate history derived from existing announcements (no local download)."""
from __future__ import annotations

import pandas as pd

from backend.routers.stocks import _build_symbol_history_from_df, _classify_lifecycle_event


def _ann(rows):
    cols = ["symbol", "date", "announcement_type", "signal_score", "desc_raw", "title_snippet", "seq_id", "pdf_url"]
    return pd.DataFrame(rows, columns=cols)


def test_symbol_change_visible_for_new_symbol_via_old_symbol_filing():
    df = _ann([
        ["TCIEXP", "2026-12-24", "OTHER", 0, "Symbol Change of company",
         ": Members of the Exchange are hereby informed that the symbol of TCI Express Limited will be changed from TCIEXP to TCIEXG w.e.f. December 30, 2026.",
         "106895566", "https://nsearchives.nseindia.in/corporate/notice.pdf"],
    ])
    events = _build_symbol_history_from_df(df, "TCIEXG")
    assert len(events) == 1
    e = events[0]
    assert e["event_type"] == "SYMBOL_CHANGE"
    assert e["old_symbol"] == "TCIEXP" and e["new_symbol"] == "TCIEXG"
    assert e["pdf_url"].endswith("notice.pdf")


def test_name_and_symbol_change_and_dedupes_repeated_seq_id():
    row = ["KRISHNAGVK", "2026-12-14", "OTHER", 0, "Name and Symbol Change",
           "TAJGVK: Members of the Exchange are hereby informed that the name of the Company will be changed from Taj GVK Hotels to KRISHNA GVK and symbol will be changed from TAJGVK to KRISHNAGVK",
           "106885162", "https://nsearchives.nseindia.in/corporate/name.pdf"]
    df = _ann([row, row])
    events = _build_symbol_history_from_df(df, "KRISHNAGVK")
    assert len(events) == 1
    assert events[0]["event_type"] == "NAME_SYMBOL_CHANGE"


def test_routine_sast_disclosure_is_not_a_takeover_event():
    text = "Disclosure under Regulation 31(4) of the SEBI (Substantial Acquisition of Shares and Takeovers) Regulations, 2011"
    assert _classify_lifecycle_event(text) is None
    df = _ann([["BHARTIARTL", "2026-06-12", "REGULATORY", 0, "Updates", text, "1", "https://x/1.pdf"]])
    assert _build_symbol_history_from_df(df, "BHARTIARTL") == []
