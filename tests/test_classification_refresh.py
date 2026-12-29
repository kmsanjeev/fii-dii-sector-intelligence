"""Classification v5 enrichment tests (NSE index industry -> platform sector)."""

from __future__ import annotations

import pandas as pd

from pathlib import Path

from engines.analytics.classification_refresh_engine import (
    NSE_INDUSTRY_TO_SECTOR,
    aggregate_symbol_industries,
    apply_screener_verified_overlay,
    build_classification_v5,
    map_nse_industry,
    refresh_nifty50_file,
)


def test_nse_industry_mapping_is_conservative_for_ambiguous_industries():
    assert map_nse_industry("Information Technology") == "IT"
    assert map_nse_industry("Oil Gas & Consumable Fuels") == "ENERGY"
    assert map_nse_industry("Automobile and Auto Components") == "AUTO"
    # Broad services industries stay in OTHER rather than guessing.
    assert map_nse_industry("Services") == "OTHER"
    assert map_nse_industry("Consumer Services") == "OTHER"
    assert map_nse_industry("Some Unknown Industry") == "OTHER"
    assert "information technology" in NSE_INDUSTRY_TO_SECTOR


def test_build_classification_v5_appends_only_new_non_etf_symbols():
    v4 = pd.DataFrame([
        {"SYMBOL": "AAA", "COMPANY_NAME": "Alpha", "SECTOR": "AUTO", "THEME": "T", "INDUSTRY_NSE": "Auto", "SOURCE": "v4", "LAST_UPDATED": "2026-06-01"},
    ])
    symbol_industries = {
        "AAA": {"industry": "Information Technology", "name": "Should Not Overwrite", "index_memberships": 3},
        "ACME": {"industry": "Information Technology", "name": "Acme Tech", "index_memberships": 2},
        "PRISMOYO": {"industry": "Consumer Services", "name": "Oravel Stays", "index_memberships": 1},
        "NIFTYBEES": {"industry": "Financial Services", "name": "ETF", "index_memberships": 0},
    }
    v5, report = build_classification_v5(v4, symbol_industries, as_of="2026-12-26")
    by_sym = v5.set_index("SYMBOL")

    assert by_sym.loc["AAA", "SECTOR"] == "AUTO"  # existing label preserved
    assert by_sym.loc["ACME", "SECTOR"] == "IT"
    assert by_sym.loc["ACME", "SOURCE"] == "NSE_INDEX_CONSTITUENTS"
    assert by_sym.loc["ACME", "LAST_UPDATED"] == "2026-12-26"
    assert by_sym.loc["PRISMOYO", "SECTOR"] == "OTHER"
    assert by_sym.loc["PRISMOYO", "INDUSTRY_NSE"] == "Consumer Services"
    assert "NIFTYBEES" not in by_sym.index
    assert report["v4_symbols"] == 1
    assert report["added_symbols"] == 2
    assert report["added_mapped"] == 1
    assert report["added_remaining_other"] == 1
    assert report["total_symbols"] == 3


def test_aggregate_symbol_industries_majority_vote_and_etf_exclusion():
    lists = [
        {"index": "Nifty 500", "rows": [{"symbol": "ACME", "industry": "Information Technology", "name": "Acme"}]},
        {"index": "Nifty IT", "rows": [{"symbol": "ACME", "industry": "Information Technology", "name": "Acme"}]},
        {"index": "Nifty 50", "rows": [{"symbol": "ACME", "industry": "Capital Goods", "name": "Acme"}]},
        {"index": "Nifty 50", "rows": [{"symbol": "GOLDBEES", "industry": "Financial Services", "name": "Gold ETF"}]},
    ]
    out = aggregate_symbol_industries(lists)
    assert "GOLDBEES" not in out
    assert out["ACME"]["industry"] == "Information Technology"
    assert out["ACME"]["index_memberships"] == 3
    assert out["ACME"]["industry_confidence"] == 0.667


def test_refresh_nifty50_file_schema():
    df = refresh_nifty50_file(
        [{"symbol": "BSE", "industry": "Financial Services", "name": "BSE Ltd"}],
        as_of="2026-12-26",
    )
    assert list(df.columns) == ["symbol", "company_name", "industry_nse", "index_name", "index_slug", "sector_hint", "downloaded_date"]
    assert df["symbol"].tolist() == ["BSE"]
    assert df["downloaded_date"].tolist() == ["2026-12-26"]


def test_screener_verified_overlay_updates_and_appends_stocks_only(tmp_path: Path):
    v5 = pd.DataFrame([
        {"SYMBOL": "OLD", "COMPANY_NAME": "Old Name", "SECTOR": "OTHER", "THEME": "UNCLASSIFIED",
         "INDUSTRY_NSE": "", "SOURCE": "NSE_INDEX_CONSTITUENTS", "LAST_UPDATED": "2026-12-26"},
        {"SYMBOL": "KEEP", "COMPANY_NAME": "Keep", "SECTOR": "IT", "THEME": "DIGITAL_INDIA",
         "INDUSTRY_NSE": "Information Technology", "SOURCE": "INDUSTRY_MASTER", "LAST_UPDATED": "2026-06-30"},
    ])
    verified = pd.DataFrame([
        {"SYMBOL": "OLD", "COMPANY_NAME": "Old Screener", "INSTRUMENT_TYPE": "STOCK", "SECTOR": "PHARMA",
         "THEME": "HEALTHCARE_EXPANSION", "INDUSTRY_SCREENER": "Pharmaceuticals", "LAST_UPDATED": "2026-12-28"},
        {"SYMBOL": "NEW", "COMPANY_NAME": "New Screener", "INSTRUMENT_TYPE": "STOCK", "SECTOR": "AUTO",
         "THEME": "EV_TRANSITION", "INDUSTRY_SCREENER": "Auto Components & Equipments", "LAST_UPDATED": "2026-12-28"},
        {"SYMBOL": "GOLDETF", "COMPANY_NAME": "Gold ETF", "INSTRUMENT_TYPE": "ETF", "SECTOR": "",
         "THEME": "", "INDUSTRY_SCREENER": "", "LAST_UPDATED": "2026-12-28"},
    ])
    vf = tmp_path / "verified.csv"
    verified.to_csv(vf, index=False)
    out, report = apply_screener_verified_overlay(v5, vf, as_of="2026-12-28")
    by_sym = out.set_index("SYMBOL")

    assert by_sym.loc["OLD", "SECTOR"] == "PHARMA"
    assert by_sym.loc["OLD", "SOURCE"] == "SCREENER_VERIFIED"
    assert by_sym.loc["NEW", "SECTOR"] == "AUTO"
    assert by_sym.loc["KEEP", "SECTOR"] == "IT"
    assert "GOLDETF" not in by_sym.index
    assert report["screener_verified_updated"] == 1
    assert report["screener_verified_added"] == 1
