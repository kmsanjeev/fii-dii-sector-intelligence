"""Phase 0 known-bug regression tests (FIX-07..FIX-24).

Each test asserts the intended post-fix contract. They are marked xfail(strict=True)
because the bugs are not fixed yet (Phase 0 freeze). Once a fix lands, pytest reports
XPASS(strict) and the marker must be removed as part of that fix task.

These tests read repository artifacts (never write) and/or exercise pure engine
methods on synthetic fixtures; no network calls.
"""
from __future__ import annotations

from pathlib import Path
import re

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]


# ── Unit-level engine contracts ──────────────────────────────────────────────
def test_fix07_ttm_rejects_non_contiguous_quarters():
    from engines.fundamentals.valuation_engine import ValuationEngine

    rows = [
        ("2025-03-31", 100.0, 10.0, 1.0),
        ("2025-06-30", 100.0, 10.0, 1.0),
        # Sep-2025 missing (gap)
        ("2025-12-31", 100.0, 10.0, 1.0),
        ("2026-03-31", 100.0, 10.0, 1.0),
    ]
    df = pd.DataFrame([
        {"symbol": "TEST", "date_start": "x", "date_end": d, "window_label": "", "revenue_cr": rev,
         "net_profit_cr": prof, "eps": eps, "standalone_or_consolidated": "Consolidated"}
        for d, rev, prof, eps in rows
    ])
    out = ValuationEngine()._compute_ttm(df)
    assert len(out) == 1
    row = out.iloc[0]
    flagged = (
        bool(row.get("ttm_contiguous") is False)
        or pd.isna(row.get("revenue_ttm_cr"))
        or str(row.get("ttm_status", "")).upper() in {"INCOMPLETE", "STALE", "INVALID"}
    )
    assert flagged, "Non-contiguous 4 quarters must not be presented as valid TTM"

    # Contiguous four quarters remain valid.
    df_ok = df.copy()
    df_ok["date_end"] = ["2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31"]
    out_ok = ValuationEngine()._compute_ttm(df_ok)
    assert len(out_ok) == 1 and out_ok.iloc[0].get("revenue_ttm_cr") == pytest.approx(400.0)


def test_fix10_roe_comes_from_equity_not_net_margin():
    from engines.fundamentals.valuation_engine import ValuationEngine

    df = pd.DataFrame([{
        "symbol": "TEST", "sector": "IT", "latest_close": 100.0,
        "revenue_ttm_cr": 1000.0, "profit_ttm_cr": 200.0,
        "eps_q": 5.0, "profit_cr_q": 50.0, "num_quarters": 4,
        "total_equity_cr": 800.0,
    }])
    out = ValuationEngine()._compute_ratios(df).iloc[0]
    assert "roe_pct" in out
    assert out["roe_pct"] == pytest.approx(25.0, abs=0.1)  # 200 / 800
    if "net_margin_pct" in out:
        assert out["net_margin_pct"] == pytest.approx(20.0, abs=0.1)


def test_fix11_growth_score_nan_defaults_neutral_50():
    from engines.fundamentals.valuation_engine import ValuationEngine

    df = pd.DataFrame([{
        "symbol": "TEST", "sector": "IT", "pe_ratio": 20.0, "pb_ratio": None,
        "roe_pct": 10.0, "revenue_ttm_cr": 1000.0, "profit_ttm_cr": 200.0,
        "yoy_revenue_pct": np.nan, "yoy_profit_pct": np.nan,
        "as_of_date": "2026-03-31",
    }])
    out = ValuationEngine()._score(df).iloc[0]
    assert out["growth_score"] == pytest.approx(50.0, abs=0.01)


def test_fix19_ca_agm_dividend_classified_as_dividend():
    from engines.corporate.corporate_action_intelligence_engine import _classify_action

    assert _classify_action("Annual General Meeting/Dividend - Rs 9 Per Share") == "DIVIDEND"
    assert _classify_action("AGM/Dividend - Rs 10 Per Share") == "DIVIDEND"
    assert _classify_action("Annual General Meeting") == "AGM_EGM"


# ── Pipeline artifact contracts ──────────────────────────────────────────────
def test_fix14_shareholding_public_pct_matches_actual_public():
    df = pd.read_csv(ROOT / "data/NSE/shareholding/quarterly_shp.csv", low_memory=False)
    df["symbol"] = df["symbol"].astype(str).str.upper()
    r = df[(df["symbol"] == "RELIANCE") & (df["quarter_end_date"].astype(str).str.upper() == "31-MAR-2026")]
    assert len(r) == 1
    # Actual public float for Mar-2026 quarter = 10.70% (non-promoter 50.00% is wrong).
    assert float(r.iloc[0]["public_pct"]) == pytest.approx(10.70, abs=0.25)


def test_fix14_shareholding_quarters_fresh_and_valid_dates():
    universe = set(pd.read_csv(ROOT / "scripts/audit_data/stock_page_audit_universe_150.csv")["symbol"].astype(str).str.upper())
    df = pd.read_csv(ROOT / "data/NSE/shareholding/quarterly_shp.csv", low_memory=False)
    df = df[df["symbol"].astype(str).str.upper().isin(universe)].copy()
    dts = pd.to_datetime(df["quarter_end_date"], format="mixed", dayfirst=True, errors="coerce")
    assert dts.notna().all(), "Unparseable quarter_end_date values present"
    bad = df[~dts.dt.month.isin([3, 6, 9, 12]) | ~dts.dt.day.ge(28)]
    assert bad.empty, f"{len(bad)} non-quarter-end dates e.g. {bad[['symbol', 'quarter_end_date', 'source']].head().to_dict('records')}"
    assert dts.max() >= pd.Timestamp("2026-09-30"), f"Latest shareholding quarter is {dts.max().date()}"


def test_fix15_holding_trends_quarter_end_dates_valid():
    df = pd.read_csv(ROOT / "data/NSE/shareholding/holding_trends.csv", low_memory=False)
    df["symbol"] = df["symbol"].astype(str).str.upper()
    rel = df[df["symbol"] == "RELIANCE"].copy()
    assert len(rel) > 0
    dts = pd.to_datetime(rel["quarter_end_date"], format="mixed", dayfirst=True, errors="coerce")
    assert dts.notna().all(), "Unparseable quarter_end_date"
    assert set(dts.dt.month) <= {3, 6, 9, 12}, f"Non-quarter-end dates: {rel.loc[~dts.dt.month.isin([3,6,9,12]), ['period','quarter_end_date']].to_dict('records')}"
    assert (dts.dt.day >= 28).all()


def test_fix17_momentum_bonus_split_uses_adjusted_prices():
    pm = pd.read_csv(ROOT / "data/intelligence/price_momentum.csv", low_memory=False)
    pm["symbol"] = pm["symbol"].astype(str).str.upper()
    pm = pm.set_index("symbol")
    adjusted_files = sorted((ROOT / "data/NSE/adjusted_equity").glob("*/bhavcopy_*.csv"))
    dated = [m.group(1) for p in adjusted_files if (m := re.fullmatch(r"bhavcopy_(\d{8})", p.stem))]
    if not dated:
        pytest.skip("no dated adjusted_equity files available")
    trade_date = pd.Timestamp(dated[-1])

    def cal_return(sym: str, target: pd.Timestamp) -> float:
        h = pd.read_parquet(ROOT / f"data/NSE/nsecache/stock_history/{sym}.parquet", columns=["date", "close"])
        h["date"] = pd.to_datetime(h["date"])
        h = h.sort_values("date")
        cur = h[h["date"] <= trade_date].iloc[-1]["close"]
        base = h[h["date"] <= target].iloc[-1]["close"]
        return float(cur / base - 1.0) * 100.0

    techm_cal = cal_return("TECHM", trade_date - pd.Timedelta(days=30))
    kotak_cal = cal_return("KOTAKBANK", trade_date - pd.Timedelta(days=365))
    mcx_cal = cal_return("MCX", trade_date - pd.Timedelta(days=365))
    lici_cal = cal_return("LICI", trade_date - pd.Timedelta(days=365))
    assert abs(float(pm.loc["TECHM", "ret_30d"]) - techm_cal) <= 1.0
    assert abs(float(pm.loc["KOTAKBANK", "ret_365d"]) - kotak_cal) <= 1.0
    assert abs(float(pm.loc["MCX", "ret_365d"]) - mcx_cal) <= 1.0
    assert abs(float(pm.loc["LICI", "ret_365d"]) - lici_cal) <= 1.0


def test_fix20_corporate_confidence_as_of_not_future():
    df = pd.read_csv(ROOT / "data/intelligence/corporate_confidence_scores.csv", low_memory=False)
    dts = pd.to_datetime(df["as_of_date"], errors="coerce").dropna()
    assert len(dts) > 0
    assert dts.max() <= pd.Timestamp.now().normalize(), f"Future as_of_date: {dts.max().date()}"


def test_fix24_agm_signals_are_actual_agm_or_egm():
    df = pd.read_csv(ROOT / "data/intelligence/agm_signals.csv", low_memory=False)
    if df.empty:
        pytest.skip("no agm signals")
    types = set(df["announcement_type"].dropna().astype(str).str.upper())
    assert types <= {"AGM", "EGM", "AGM_EGM"}, f"Non-AGM governance types in AGM signals: {sorted(types)}"


def test_fix23_consensus_signals_no_empty_tokens():
    df = pd.read_csv(ROOT / "data/intelligence/consensus_scores.csv", low_memory=False)
    vals = df["signals_used"].dropna().astype(str)
    assert len(vals) > 0
    bad = vals[vals.str.contains(r"\|\||^\||\|$", regex=True)]
    assert len(bad) == 0, f"Malformed signals_used: {bad.tolist()[:5]}"


def test_fix21_key_levels_fresh_to_latest_session():
    adj = sorted((ROOT / "data/NSE/adjusted_equity").glob("**/*.parquet"))
    latest = pd.Timestamp(adj[-1].stem.replace("bhavcopy_", "")).strftime("%Y-%m-%d")
    kl = pd.read_csv(ROOT / "data/intelligence/key_levels.csv", low_memory=False)
    assert pd.to_datetime(kl["as_of_date"]).min().strftime("%Y-%m-%d") == latest
    assert pd.to_datetime(kl["as_of_date"]).max().strftime("%Y-%m-%d") == latest


def test_fix21_key_levels_support_resistance_around_close():
    kl = pd.read_csv(ROOT / "data/intelligence/key_levels.csv", low_memory=False)
    tech = pd.read_csv(ROOT / "data/intelligence/technical_indicators.csv", low_memory=False,
                       usecols=["symbol", "close_now"])
    tech["symbol"] = tech["symbol"].astype(str).str.upper()
    kl["symbol"] = kl["symbol"].astype(str).str.upper()
    m = kl.merge(tech, on="symbol", how="left")
    m = m[m["close_now"].notna() & m["conf_sup_1"].notna() & m["conf_res_1"].notna()]
    bad = m[~((m["conf_sup_1"] < m["close_now"]) & (m["close_now"] < m["conf_res_1"]))]
    assert bad.empty, f"{len(bad)} stocks with support/resistance on wrong side of close e.g. {bad['symbol'].head().tolist()}"


def test_fix08_extended_financials_fresh_and_sane():
    df = pd.read_csv(ROOT / "data/NSE/results/extended_financials.csv", low_memory=False)
    df["symbol"] = df["symbol"].astype(str).str.upper()
    dts = pd.to_datetime(df["as_of_date"], errors="coerce").dropna()
    assert len(dts) > 0 and dts.max() >= pd.Timestamp("2026-06-30"), f"Latest extended_financials as_of={dts.max()}"
    infy = df[df["symbol"] == "INFY"]
    if len(infy):
        r = infy.iloc[0]
        assert 100.0 <= float(r["book_value_per_share"]) <= 600.0
        assert 0.0 <= float(r["roce_pct"]) <= 150.0


def test_fix07_valuation_scores_latest_period_fresh():
    df = pd.read_csv(ROOT / "data/NSE/results/valuation_scores.csv", low_memory=False)
    dts = pd.to_datetime(df["as_of_date"], errors="coerce").dropna()
    assert len(dts) > 0 and dts.max() >= pd.Timestamp("2026-06-30"), f"Latest valuation as_of={dts.max()}"


def test_fix19_corporate_action_signal_keeps_agm_dividend_amount():
    df = pd.read_csv(ROOT / "data/intelligence/corporate_action_signals.csv", low_memory=False)
    df["symbol"] = df["symbol"].astype(str).str.upper()
    r = df[(df["symbol"] == "APOLLOHOSP") & (df["ex_date"].astype(str).str[:10] == "2023-08-18")]
    assert len(r) == 1
    assert str(r.iloc[0]["action_type"]).upper() == "DIVIDEND"
    assert float(r.iloc[0]["dividend_rs"]) == pytest.approx(9.0, abs=0.01)


# ── Freshness gate / coverage contracts ─────────────────────────────────────
def _load_api_data_once():
    from backend.services import data_loader

    if data_loader.get("bull_run") is None:
        data_loader._load_all()
    return data_loader


def test_fix04_data_status_covers_all_displayed_datasets():
    _load_api_data_once()
    from backend.routers import stocks

    detail = stocks.get_stock_detail("RELIANCE")
    datasets = set(detail.get("data_status", {}).get("datasets", {}).keys())
    expected = {
        "quarterly_results", "valuation_scores", "extended_financials",
        "shareholding", "holding_trends", "key_levels",
        "news_signals", "news_sentiment", "consensus_scores", "agm_signals",
        "corporate_confidence",
    }
    missing = expected - datasets
    assert not missing, f"data_status hides displayed datasets: {sorted(missing)}"


def test_fix28_biret_has_full_page_or_explicit_out_of_scope_state():
    _load_api_data_once()
    from fastapi import HTTPException
    from backend.routers import stocks

    try:
        detail = stocks.get_stock_detail("BIRET")
    except HTTPException as exc:
        msg = str(exc.detail).lower()
        assert any(tok in msg for tok in ("reit", "invit", "trust", "out of scope", "out-of-scope", "n/a", "not applicable")), (
            f"BIRET still returns a silent {exc.status_code} 404: {exc.detail!r}"
        )
    else:
        assert detail.get("symbol") == "BIRET"
        # Full page must expose real data or an explicit N/A coverage state, never blank/404.
        assert detail.get("cmp_close_inr") is not None or detail.get("data_status", {}).get("state") in {"N/A", "UNAVAILABLE"}
