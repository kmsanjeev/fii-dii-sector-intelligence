from __future__ import annotations

import pandas as pd

from engines.intelligence import technical_engine as te


def test_rsi_handles_zero_loss_and_monotonic_series():
    up = pd.Series(range(1, 40), dtype=float)
    assert te._rsi(up) == 100.0

    down = pd.Series(range(40, 1, -1), dtype=float)
    assert te._rsi(down) == 0.0

    flat = pd.Series([10.0] * 40)
    assert te._rsi(flat) == 50.0

    assert te._rsi(pd.Series([10.0, 11.0, 12.0])) is None


def test_run_stamps_per_symbol_data_date_and_stale_flag(tmp_path, monkeypatch):
    adj = tmp_path / "adjusted"
    (adj / "2026").mkdir(parents=True)
    dates = pd.date_range("2026-01-01", periods=25, freq="D")

    for idx, dt in enumerate(dates):
        rows = [{
            "SYMBOL": "AAA", "HIGH_PRICE": 105.0 + idx, "LOW_PRICE": 95.0 + idx,
            "CLOSE_PRICE": 100.0 + idx, "TTL_TRD_QNTY": 1000 + idx,
        }]
        if idx < 10:
            rows.append({
                "SYMBOL": "OLD", "HIGH_PRICE": 55.0 + idx, "LOW_PRICE": 45.0 + idx,
                "CLOSE_PRICE": 50.0 + idx, "TTL_TRD_QNTY": 500 + idx,
            })
        pd.DataFrame(rows).to_parquet(
            adj / "2026" / f"bhavcopy_{dt.strftime('%Y%m%d')}.parquet", index=False
        )

    output = tmp_path / "technical_indicators.csv"
    monkeypatch.setattr(te, "ADJ_DIR", adj)
    monkeypatch.setattr(te, "OUTPUT", output)
    monkeypatch.setattr(te, "_load_equity_universe", lambda: None)

    result = te.run()
    assert result["status"] == "DONE"
    assert result["as_of_date"] == str(dates[-1].date())

    out = pd.read_csv(output).set_index("symbol")
    assert out.loc["AAA", "as_of_date"] == str(dates[-1].date())
    assert out.loc["AAA", "data_as_of_date"] == str(dates[-1].date())
    assert bool(out.loc["AAA", "is_stale"]) is False

    assert out.loc["OLD", "as_of_date"] == str(dates[-1].date())
    assert out.loc["OLD", "data_as_of_date"] == str(dates[9].date())
    assert bool(out.loc["OLD", "is_stale"]) is True
