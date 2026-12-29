"""Phase 0 harness tests (FIX-29/FIX-30) — offline, no network."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from scripts import audit_stock_page as audit


def _write_screener_html(path: Path, periods: list[str], price: str = "₹ 1,229", consolidated: bool = True) -> None:
    header = "".join(f"<th>{p}</th>" for p in periods)
    cols = "".join("<td>100</td>" for _ in periods)
    cons_attr = ' data-consolidated="true"' if consolidated else ""
    html = f"""<html><body>
    <div id="company-info"{cons_attr}></div>
    <ul id="top-ratios"><li><span class="name">Current Price</span><span class="value">{price}</span></li>
    <li><span class="name">Stock P/E</span><span class="value">20.2</span></li></ul>
    <section id="quarters"><table>
      <tr><th></th>{header}</tr>
      <tr><td>Sales</td>{cols}</tr>
      <tr><td>Net Profit</td>{cols}</tr>
      <tr><td>EPS in Rs</td>{cols}</tr>
    </table></section><!-- padding -->""" + (" " * 21000) + "</body></html>"
    path.write_text(html, encoding="utf-8")


def test_fixture_mode_passes():
    assert audit.run_fixture_self_checks() == 0
    assert audit.main(["fixtures"]) == 0


def test_window_and_numeric_helpers():
    assert audit.window_from_date("2026-09-30") == "Q2FY27"
    assert audit.window_from_date("2026-03-31") == "Q4FY26"
    assert audit.window_from_date("2026-06-30") == "Q1FY27"
    assert audit.pct_diff(110, 100) == 10.0
    assert audit.pct_diff(90, 100) == -10.0
    assert audit.diff(10, 7) == 3.0


def test_screener_quality_detects_current_and_rejects_blank_or_old(tmp_path):
    cur = tmp_path / "cur.html"
    _write_screener_html(cur, ["Mar 2026", "Jun 2026", "Sep 2026"])
    assert audit._screener_latest_period_label(cur) == "Sep 2026"
    assert audit._period_label_to_ts("Sep 2026").strftime("%Y-%m-%d") == "2026-09-30"
    assert audit.screener_page_is_usable(cur, pd.Timestamp("2026-12-26"))

    blank = tmp_path / "blank.html"
    _write_screener_html(blank, [])
    assert not audit.screener_page_is_usable(blank, pd.Timestamp("2026-12-26"))

    old = tmp_path / "old.html"
    _write_screener_html(old, ["Mar 2023", "Jun 2023", "Mar 2024"])
    assert not audit.screener_page_is_usable(old, pd.Timestamp("2026-12-26"))

    no_price = tmp_path / "noprice.html"
    _write_screener_html(no_price, ["Sep 2026"], price="₹")
    assert not audit.screener_page_is_usable(no_price, pd.Timestamp("2026-12-26"))


def test_screener_source_basis_from_html(tmp_path):
    cons = tmp_path / "cons.html"
    _write_screener_html(cons, ["Sep 2026"], consolidated=True)
    assert audit.screener_source_basis(cons) == "CONSOLIDATED"
    stand = tmp_path / "stand.html"
    _write_screener_html(stand, ["Sep 2026"], consolidated=False)
    assert audit.screener_source_basis(stand) == "STANDALONE_FALLBACK"
    assert audit.screener_source_basis(tmp_path / "missing.html") == "CONSOLIDATED"


def test_offline_cache_requires_all_three_assets(tmp_path, monkeypatch):
    spec = pd.DataFrame([{"symbol": "RELIANCE", "company_name": "Reliance", "industry_nse": "Refineries", "universe": "NIFTY50"}])

    def _no_network(*args, **kwargs):
        raise AssertionError("offline mode must never perform network I/O")

    monkeypatch.setattr(audit.requests, "get", _no_network)
    with pytest.raises(FileNotFoundError) as exc:
        audit.ensure_caches(spec, tmp_path, mode="offline", api_base="http://127.0.0.1:8001", audit_dt=pd.Timestamp("2026-12-26"))
    assert "RELIANCE" in str(exc.value)

    (tmp_path / "api_RELIANCE.json").write_text(json.dumps({"symbol": "RELIANCE", "close_now": 1228.8}), encoding="utf-8")
    (tmp_path / "ca_RELIANCE.json").write_text(json.dumps({"symbol": "RELIANCE", "actions": []}), encoding="utf-8")
    _write_screener_html(tmp_path / "screener_RELIANCE.html", ["Sep 2026"])
    audit.ensure_caches(spec, tmp_path, mode="offline", api_base="http://127.0.0.1:8001", audit_dt=pd.Timestamp("2026-12-26"))
    assert not (tmp_path / "cache_meta.json").exists()
    assert not (tmp_path / "screener_parsed_full.json").exists()


def test_diff_verdicts_classifies_improved_regressed_unchanged(tmp_path):
    cols = ["metric_id", "check", "all_150_problem_pct", "all_150_pass", "all_150_fail", "all_150_warn", "all_150_missing", "all_150_na"]
    base = pd.DataFrame([
        {"metric_id": "a", "check": "A", "all_150_problem_pct": 50.0, "all_150_pass": 5, "all_150_fail": 5, "all_150_warn": 0, "all_150_missing": 0, "all_150_na": 0},
        {"metric_id": "b", "check": "B", "all_150_problem_pct": 10.0, "all_150_pass": 9, "all_150_fail": 1, "all_150_warn": 0, "all_150_missing": 0, "all_150_na": 0},
        {"metric_id": "c", "check": "C", "all_150_problem_pct": 20.0, "all_150_pass": 8, "all_150_fail": 2, "all_150_warn": 0, "all_150_missing": 0, "all_150_na": 0},
    ])[cols]
    cur = pd.DataFrame([
        {"metric_id": "a", "check": "A", "all_150_problem_pct": 10.0, "all_150_pass": 9, "all_150_fail": 1, "all_150_warn": 0, "all_150_missing": 0, "all_150_na": 0},
        {"metric_id": "b", "check": "B", "all_150_problem_pct": 30.0, "all_150_pass": 7, "all_150_fail": 3, "all_150_warn": 0, "all_150_missing": 0, "all_150_na": 0},
        {"metric_id": "c", "check": "C", "all_150_problem_pct": 20.0, "all_150_pass": 8, "all_150_fail": 2, "all_150_warn": 0, "all_150_missing": 0, "all_150_na": 0},
    ])[cols]
    base.to_csv(tmp_path / "base.csv", index=False)
    cur.to_csv(tmp_path / "cur.csv", index=False)
    out = audit.diff_verdicts(tmp_path / "base.csv", tmp_path / "cur.csv", tmp_path / "diff.csv")
    st = out.set_index("metric_id")["status"].to_dict()
    assert st == {"a": "IMPROVED", "b": "REGRESSED", "c": "UNCHANGED"}
    assert float(out.set_index("metric_id").loc["a", "delta_pp"]) == -40.0


def test_default_universe_file_is_deterministic_150():
    spec = pd.read_csv(audit.DEFAULT_UNIVERSE)
    assert len(spec) == 150
    assert spec["symbol"].nunique() == 150
    assert spec["universe"].value_counts().to_dict() == {"NIFTY50": 50, "MIDCAP50": 50, "SMALLCAP50": 50}
