from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from engines.participant import sector_capital_flow_engine as scf


def _bhav_file(tmp_path):
    path = tmp_path / "bhavcopy_20260102.csv"
    pd.DataFrame([{
        "SYMBOL": "AAA", "SERIES": "EQ", "CLOSE_PRICE": 100.0, "TTL_TRD_QNTY": 1_000_000,
    }]).to_csv(path, index=False)
    return path


def _engine(fno_df):
    eng = scf.SectorCapitalFlowEngine.__new__(scf.SectorCapitalFlowEngine)
    eng.sector_map = {"AAA": "IT"}
    eng.etf_symbols = set()
    eng.full_rebuild = False
    eng.fno = fno_df
    return eng


def test_absent_sector_is_zero_only_when_fno_values_exist(tmp_path):
    fno = pd.DataFrame(
        [{col: 5.0 for col in scf.FNO_FLOW_COLS}],
        index=pd.Index(["2026-01-02"]),
    )
    rows = _engine(fno)._process_one_file(_bhav_file(tmp_path))
    assert len(rows) == len(scf.PLATFORM_SECTORS)
    by_sector = {r["sector"]: r for r in rows}
    assert by_sector["IT"]["FII_OI_Net_attr"] == 5.0
    assert by_sector["AUTO"]["FII_OI_Net_attr"] == 0.0
    assert by_sector["AUTO"]["symbol_count"] == 0


def test_absent_sector_is_nan_when_fno_values_missing(tmp_path):
    fno = pd.DataFrame(
        [{col: np.nan for col in scf.FNO_FLOW_COLS}],
        index=pd.Index(["2026-01-02"]),
    )
    rows = _engine(fno)._process_one_file(_bhav_file(tmp_path))
    by_sector = {r["sector"]: r for r in rows}
    assert pd.isna(by_sector["IT"]["FII_OI_Net_attr"])
    assert pd.isna(by_sector["AUTO"]["FII_OI_Net_attr"])
    assert all(pd.isna(r["FII_OI_Net_attr"]) for r in rows)


def test_date_not_in_fno_history_is_skipped(tmp_path):
    fno = pd.DataFrame(
        [{col: 5.0 for col in scf.FNO_FLOW_COLS}],
        index=pd.Index(["2026-01-01"]),
    )
    assert _engine(fno)._process_one_file(_bhav_file(tmp_path)) == []


def test_logger_and_print_lines_are_ascii_safe():
    src = Path(scf.__file__).read_text(encoding="utf-8")
    for lineno, line in enumerate(src.splitlines(), start=1):
        if "logger." in line or "print(" in line:
            assert all(ord(ch) < 128 for ch in line), f"non-ASCII output line {lineno}: {line}"
