from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from engines.common import config as cfg
from engines.intelligence import bull_run_probability_engine as br
from engines.intelligence import fno_engine as fno
from engines.intelligence import price_momentum_engine as pm
from engines.participant import sector_flow_score_engine as sfs
from engines.risk import factor_model_engine as fm
from engines.risk import monte_carlo_engine as mc
from engines.risk import portfolio_risk_engine as pr
from engines.risk import stress_test_engine as st
from engines.risk.multi_factor_risk_engine import portfolio_variance
from engines.risk.risk_engine_mode import resolve_risk_engine_mode
from engines.risk.risk_reconciliation import compare_metric


def test_price_momentum_helpers():
    assert pm._file_date(Path("bhavcopy_20260102.parquet")) == pd.Timestamp("2026-01-02")
    assert pm._file_date(Path("nonsense.parquet")) is None
    ranked = pm._pct_rank(pd.Series([10.0, 20.0, 30.0, np.nan]))
    assert abs(ranked.iloc[0] - 100 / 3) < 1e-9
    assert ranked.iloc[2] == 100.0
    assert pd.isna(ranked.iloc[3])


def test_bull_run_probability_helpers():
    ranked = br._pct_rank_0_100(pd.Series([1.0, 2.0, np.nan]))
    assert ranked.iloc[1] == 100.0 and pd.isna(ranked.iloc[2])
    assert abs(sum(br.WEIGHTS.values()) - 1.0) < 1e-12
    assert br._label_score(60) == "BULL_RUN"
    assert br._label_score(52) == "EMERGING"
    assert br._label_score(40) == "WATCHLIST"
    assert br._label_score(25) == "NEUTRAL"
    assert br._label_score(10, sector_flow_score=50, price_score=50, deal_score=50) == "ACCUMULATION"
    assert br._label_score(10, sector_flow_score=0, price_score=0, deal_score=0) == "MARKDOWN"


def test_fno_engine_writes_context_with_uninterpreted_pcr(tmp_path, monkeypatch):
    monkeypatch.setattr(fno, "FNO_OUTPUT", tmp_path / "fno_intelligence.csv")
    monkeypatch.setattr(fno, "CTX_OUTPUT", tmp_path / "market_context.json")
    monkeypatch.setattr(fno, "build_governed_fno_intelligence", lambda **kwargs: {
        "status": "AVAILABLE",
        "as_of_date": "2026-12-30",
        "futures": [{"symbol": "AAA", "oi_signal": "LONG_BUILDUP"}],
        "pcr": {"stock_options_oi": {"pcr_oi": 1.2, "call_oi": 10, "put_oi": 12}},
        "contract_version": "test",
        "data_status": {},
        "limitations": ["descriptive only"],
    })
    result = fno.run()
    assert result["status"] == "DONE" and result["symbols"] == 1
    assert (tmp_path / "fno_intelligence.csv").exists()
    import json
    ctx = json.loads((tmp_path / "market_context.json").read_text(encoding="utf-8"))
    assert ctx["pcr_signal"] == "UNINTERPRETED"
    assert ctx["pcr_semantics"] == "AGGREGATE_STOCK_OPTION_OI_PCR_ALL_ACTIVE_EXPIRIES"
    assert list(tmp_path.glob("*.tmp*")) == []

    monkeypatch.setattr(fno, "build_governed_fno_intelligence", lambda **kwargs: {"status": "UNAVAILABLE"})
    assert fno.run()["status"] == "ERROR"


def test_sector_flow_score_helpers_and_ascii_output():
    assert sfs.INTELLIGENCE_DIR == cfg.INTELLIGENCE_DIR
    series = pd.Series(np.sin(np.arange(300) / 7.0) * 100)
    scored = sfs._zscore_norm(series, 252).dropna()
    assert len(scored) > 0
    assert scored.between(-100, 100).all()
    src = Path(sfs.__file__).read_text(encoding="utf-8")
    for line in src.splitlines():
        if "logger." in line or "print(" in line:
            assert all(ord(ch) < 128 for ch in line), line


def test_risk_helper_contracts():
    z = fm.FactorModelEngine._zscore(np.array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, np.nan], dtype=float))
    assert len(z) == 13
    assert z[-1] == 0.0
    assert np.isfinite(z).all()
    assert np.abs(z).max() <= 3.0
    assert np.all(fm.FactorModelEngine._zscore(np.array([1.0, 2.0, 3.0])) == 0.0)

    assert resolve_risk_engine_mode("invalid") == "legacy"
    assert compare_metric("x", 1.0, 1.0).status == "MATCH"

    beta = np.eye(2)
    factor_cov = np.eye(2) * 0.04
    specific = np.eye(2) * 0.01
    var = portfolio_variance([0.5, 0.5], beta, factor_cov, specific)
    assert abs(var - (0.25 * 0.04 * 2 + 0.25 * 0.01 * 2)) < 1e-12


def test_risk_engines_skip_cleanly_without_positions(tmp_path, monkeypatch):
    missing = tmp_path / "missing_positions.csv"
    monkeypatch.setattr(mc, "POSITIONS_CSV", missing)
    mc_engine = mc.MonteCarloEngine(n_paths=11, seed=1)
    assert mc_engine.n_paths == 10
    assert mc_engine.run() is True

    monkeypatch.setattr(pr, "POSITIONS_CSV", missing)
    assert pr.PortfolioRiskEngine().run() is True

    monkeypatch.setattr(st.StressTestEngine, "_load_positions", lambda self: None)
    assert st.StressTestEngine().run() is True
