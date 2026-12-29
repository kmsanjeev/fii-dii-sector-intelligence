from __future__ import annotations

from datetime import date

import pandas as pd


def test_insider_engine_caches_and_skips_same_day_refetch(monkeypatch, tmp_path) -> None:
    from engines.intelligence import insider_trade_engine as module

    intel = tmp_path / "intelligence"
    cache = tmp_path / "cache"
    intel.mkdir()
    pd.DataFrame({"symbol": ["TEST"]}).to_csv(intel / "fno_intelligence.csv", index=False)

    monkeypatch.setattr(module.cfg, "INTELLIGENCE_DIR", intel)
    monkeypatch.setattr(module, "TRADES_PATH", intel / "insider_trades.csv")
    monkeypatch.setattr(module, "SIGNALS_PATH", intel / "insider_signals.csv")
    monkeypatch.setattr(module, "CACHE_DIR", cache)
    monkeypatch.setattr(module, "API_DELAY", 0)
    monkeypatch.setattr(module, "TIME_BUDGET_S", 30)

    calls = []

    def fake_fetch(self, symbol, from_dt, to_dt):
        calls.append((symbol, from_dt, to_dt))
        return [{
            "acqName": "TEST PROMOTER",
            "personCategory": "Promoter",
            "tdpTransactionType": "Buy",
            "secVal": "10000000",
            "secAcq": "1000",
            "intimDt": date.today().strftime("%d-%b-%Y"),
            "afterAcqSharesPer": "55.0",
            "secType": "Equity Shares",
        }]

    monkeypatch.setattr(module.InsiderTradeEngine, "_fetch_pit", fake_fetch)

    engine = module.InsiderTradeEngine()
    result = engine.run()
    assert len(calls) == 1
    assert result is not None and int(result["net_value_90d_cr"].sum()) == 1
    assert (intel / "insider_trades.csv").exists()
    assert (intel / "insider_signals.csv").exists()
    assert list(cache.glob("*.json"))

    # Same-day rerun uses the per-symbol cache and must not call NSE again.
    calls.clear()
    engine2 = module.InsiderTradeEngine()
    result2 = engine2.run()
    assert calls == []
    assert result2 is not None and "TEST" in set(result2["symbol"])
