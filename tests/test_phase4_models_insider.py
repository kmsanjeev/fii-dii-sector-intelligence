from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from engines.intelligence import insider_trade_engine as ite
from engines.ml import accumulation_model as acc
from engines.ml import bull_run_model as brm
from engines.ml import forward_return_model as frm


def _panel(n_dates=10, date_col="as_of_date"):
    dates = pd.bdate_range("2026-01-01", periods=n_dates)
    return pd.DataFrame({date_col: [d.strftime("%Y-%m-%d") for d in dates] * 2})


def test_accumulation_training_panel_guard():
    assert "missing date" in acc.validate_training_panel(pd.DataFrame({"symbol": ["AAA"]}))
    assert "unique date" in acc.validate_training_panel(_panel(n_dates=1))
    assert acc.validate_training_panel(_panel(n_dates=10)) is None


def test_models_refuse_single_snapshot_matrix(tmp_path, monkeypatch):
    snapshot = tmp_path / "feature_matrix.parquet"
    pd.DataFrame({
        "symbol": ["AAA", "BBB"],
        "as_of_date": ["2026-12-30", "2026-12-30"],
        "label_enc": [3, 4],
    }).to_parquet(snapshot, index=False)
    monkeypatch.setattr(acc, "FEATURE_MATRIX", snapshot)
    assert acc.AccumulationModel().run() is False
    monkeypatch.setattr(brm, "FEATURE_MATRIX", snapshot)
    assert brm.BullRunMLModel().run() is False


def test_bull_run_training_panel_guard_and_class_alignment():
    assert "missing date" in brm.validate_training_panel(pd.DataFrame({"symbol": ["AAA"]}))
    assert "unique date" in brm.validate_training_panel(_panel(n_dates=2))
    assert brm.validate_training_panel(_panel(n_dates=10)) is None

    aligned = brm._align_multiclass_proba(
        np.array([[0.2, 0.8], [0.7, 0.3]]),
        classes=[1, 4],
    )
    assert aligned.shape == (2, 6)
    assert np.allclose(aligned[0], [0, 0.2, 0, 0, 0.8, 0])
    assert np.allclose(aligned[1], [0, 0.7, 0, 0, 0.3, 0])
    scores = (aligned * brm.LABEL_WEIGHTS).sum(axis=1)
    assert list(scores) == [68.0, 38.0]
    assert list(brm.LABEL_NAMES[aligned.argmax(axis=1)]) == ["EMERGING", "NEUTRAL"]


def test_forward_return_prepare_sorts_by_ref_date():
    rows = [
        {"ref_date": "2026-02-01", "rsi_14": 2.0, "macd_hist": 2.0, "bb_pct_b": 2.0,
         "adx_14": 2.0, "vs_dma_200": 2.0, "vol_ratio": 2.0, "is_up_15_45d": 1},
        {"ref_date": "2026-01-01", "rsi_14": 1.0, "macd_hist": 1.0, "bb_pct_b": 1.0,
         "adx_14": 1.0, "vs_dma_200": 1.0, "vol_ratio": 1.0, "is_up_15_45d": 0},
        {"ref_date": "2026-01-15", "rsi_14": 3.0, "macd_hist": 3.0, "bb_pct_b": 3.0,
         "adx_14": 3.0, "vs_dma_200": 3.0, "vol_ratio": 3.0, "is_up_15_45d": 1},
    ]
    labels = pd.DataFrame(rows).sample(frac=1.0, random_state=7).reset_index(drop=True)
    model = frm.ForwardReturnModel.__new__(frm.ForwardReturnModel)
    X, y = model._prepare_training(labels)
    assert list(X["rsi_14"]) == [1.0, 3.0, 2.0]
    assert list(y) == [0, 1, 1]


def test_insider_signals_use_truthful_30d_and_90d_windows():
    today = date(2026, 12, 31)
    trades = pd.DataFrame([
        {"symbol": "AAA", "date": "2026-12-26", "buy_value_cr": 10.0, "sell_value_cr": 0.0,
         "buy_qty": 5, "sell_qty": 0, "acq_name": "A"},
        {"symbol": "AAA", "date": "2026-11-16", "buy_value_cr": 5.0, "sell_value_cr": 1.0,
         "buy_qty": 2, "sell_qty": 1, "acq_name": "B"},
        {"symbol": "BBB", "date": "2026-11-01", "buy_value_cr": 4.0, "sell_value_cr": 0.0,
         "buy_qty": 1, "sell_qty": 0, "acq_name": "C"},
        {"symbol": "OLD", "date": "2026-08-01", "buy_value_cr": 99.0, "sell_value_cr": 0.0,
         "buy_qty": 9, "sell_qty": 0, "acq_name": "D"},
    ])
    out = ite._aggregate_signals(trades, today=today).set_index("symbol")
    assert "OLD" not in out.index
    assert out.loc["AAA", "buy_value_90d_cr"] == 15.0
    assert out.loc["AAA", "sell_value_90d_cr"] == 1.0
    assert out.loc["AAA", "buy_value_30d_cr"] == 10.0
    assert out.loc["AAA", "sell_value_30d_cr"] == 0.0
    assert out.loc["AAA", "net_value_30d_cr"] == 10.0
    assert out.loc["AAA", "net_value_90d_cr"] == 14.0
    assert out.loc["AAA", "buy_count_30d"] == 1
    assert out.loc["AAA", "buy_count_90d"] == 2
    assert out.loc["BBB", "buy_value_90d_cr"] == 4.0
    assert out.loc["BBB", "buy_value_30d_cr"] == 0.0
    assert out.loc["BBB", "buy_count_30d"] == 0
