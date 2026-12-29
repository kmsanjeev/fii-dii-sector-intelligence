"""Phase 1 unit contracts for SHP mapping, CA share-basis adjustment and scoring."""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from engines.fundamentals.ca_adjust import (
    adjusted_shares_value,
    cumulative_factor,
)
from engines.fundamentals.shareholding_engine import parse_shp_xbrl
from engines.fundamentals.valuation_engine import ValuationEngine


def _shp_xml(facts: dict[str, float]) -> bytes:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" '
             'xmlns:in-bse-shp="http://www.bseindia.com/xbrl/shp/2025-10-31/in-bse-shp">']
    for name, value in facts.items():
        lines.append(
            '<in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares '
            f'contextRef="{name}_ContextI">{value}'
            '</in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares>'
        )
    lines.append('</xbrli:xbrl>')
    return "\n".join(lines).encode("utf-8")


def test_shp_parser_maps_screener_categories_and_validates_reconciliation():
    xml = _shp_xml({
        "ShareholdingOfPromoterAndPromoterGroup": 0.50,
        "InstitutionsDomestic": 0.20,
        "SovereignWealthFundsDomestic": 0.02,
        "InstitutionsForeign": 0.15,
        "OverseasDepositories": 0.05,
        "PublicShareholding": 0.50,
        "NonInstitutions": 0.14,
        "Governments": 0.01,
        "ShareholdingPattern": 1.0,
    })
    parsed = parse_shp_xbrl(xml)
    assert parsed["invalid"] is False
    assert parsed["promoter_pct"] == pytest.approx(50.0, abs=0.01)
    # FII excludes depository receipts; DII excludes domestic SWF; public adds them back.
    assert parsed["fii_pct"] == pytest.approx(10.0, abs=0.01)
    assert parsed["dii_pct"] == pytest.approx(18.0, abs=0.01)
    assert parsed["public_pct"] == pytest.approx(19.0, abs=0.01)


def test_shp_parser_handles_no_promoter_company():
    xml = _shp_xml({
        "InstitutionsDomestic": 0.40,
        "InstitutionsForeign": 0.30,
        "OverseasDepositories": 0.05,
        "PublicShareholding": 1.0,
        "NonInstitutions": 0.30,
        "ShareholdingPattern": 1.0,
    })
    parsed = parse_shp_xbrl(xml)
    assert parsed["invalid"] is False
    assert parsed["promoter_pct"] == 0.0
    assert parsed["fii_pct"] == pytest.approx(25.0, abs=0.01)
    assert parsed["public_pct"] == pytest.approx(35.0, abs=0.01)


def test_ca_factor_only_applies_when_action_post_dates_filing():
    adj = pd.DataFrame([{
        "symbol": "TEST",
        "ex_date": pd.Timestamp("2026-11-30"),
        "adjustment_factor": 0.5,
    }])
    as_of = date(2026, 12, 24)
    # Filing before ex-date reports pre-bonus basis -> apply 0.5.
    assert cumulative_factor("TEST", "2026-09-30", as_of, adj, filing_date="2026-11-02") == pytest.approx(0.5)
    # Filing on/after ex-date already restates bonus/split basis -> do not double-adjust.
    assert cumulative_factor("TEST", "2026-09-30", as_of, adj, filing_date="2026-12-05") == pytest.approx(1.0)
    assert adjusted_shares_value("TEST", 100.0, "2026-09-30", as_of, adj) == pytest.approx(200.0)
    assert cumulative_factor("TEST", "2026-09-30", date(2026, 11, 1), adj) == pytest.approx(1.0)


def test_valuation_score_missing_inputs_default_neutral():
    df = pd.DataFrame([{
        "symbol": "TEST", "sector": "IT", "pe_ratio": np.nan, "pb_ratio": None,
        "roe_pct": np.nan, "revenue_ttm_cr": np.nan, "profit_ttm_cr": np.nan,
        "yoy_revenue_pct": np.nan, "yoy_profit_pct": np.nan,
        "as_of_date": "2026-09-30",
    }])
    out = ValuationEngine()._score(df).iloc[0]
    assert out["pe_score"] == pytest.approx(50.0)
    assert out["roe_score"] == pytest.approx(50.0)
    assert out["growth_score"] == pytest.approx(50.0)
    assert out["valuation_score"] == pytest.approx(50.0)
