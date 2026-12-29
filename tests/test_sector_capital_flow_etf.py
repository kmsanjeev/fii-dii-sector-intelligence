"""Sector capital-flow attribution must exclude ETF instruments."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from engines.participant.sector_capital_flow_engine import (
    FNO_FLOW_COLS,
    SectorCapitalFlowEngine,
)


def test_process_one_file_excludes_etf_symbols(tmp_path: Path) -> None:
    bfile = tmp_path / "bhavcopy_20261224.csv"
    pd.DataFrame(
        [
            {"SYMBOL": "AAA", "SERIES": "EQ", "CLOSE_PRICE": 100.0, "TTL_TRD_QNTY": 1000.0},
            {"SYMBOL": "SILVERBEES", "SERIES": "EQ", "CLOSE_PRICE": 100.0, "TTL_TRD_QNTY": 1000.0},
            {"SYMBOL": "FAKEETF", "SERIES": "EQ", "CLOSE_PRICE": 50.0, "TTL_TRD_QNTY": 500.0},
        ]
    ).to_csv(bfile, index=False)

    engine = SectorCapitalFlowEngine.__new__(SectorCapitalFlowEngine)
    engine.sector_map = {"AAA": "AUTO"}
    engine.etf_symbols = {"SILVERBEES"}
    engine.fno = pd.DataFrame(
        [{column: 10.0 for column in FNO_FLOW_COLS}],
        index=pd.Index(["2026-12-24"]),
    )

    rows = engine._process_one_file(bfile)
    by_sector = {row["sector"]: row for row in rows}

    assert by_sector["AUTO"]["symbol_count"] == 1
    assert by_sector["AUTO"]["sector_turnover_cr"] == 0.01
    assert by_sector["OTHER"]["symbol_count"] == 0
    assert by_sector["OTHER"]["sector_turnover_cr"] == 0.0
    assert by_sector["AUTO"]["sector_weight"] == 1.0
