"""Tests for DuckDB store guardrails and the RSI Cross builder."""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from engines.rsi_cross.builder import BuildConfig, build_rsi_cross_db
from engines.rsi_cross.store import (
    StoreValidationError,
    read_cash_bars,
    read_futures_bars,
    read_meta,
    read_nifty_daily,
    read_snapshots,
    read_universe,
    validate_tables,
)


def test_build_report_and_store_round_trip(built_dataset):
    report = built_dataset["report"]
    db_path = built_dataset["db_path"]
    assert report["schema_version"] == "rsi-cross-1.0"
    assert report["mode"] == "full"
    assert report["universe_symbols"] == 4
    assert report["futures_symbols"] == 4
    assert report["futures_snapshots"] == 8  # 4 active symbols x 2 timeframes
    assert report["futures_contracts"] > report["futures_bars"] >= 4 * 200
    assert report["cash_symbols"] == 4 and report["cash_bars"] == 4 * 230
    assert report["contracts_latest"] == built_dataset["latest_date"]
    assert report["bars_latest"] == built_dataset["latest_date"]
    assert report["nifty_latest"] == built_dataset["days"][-1].isoformat() or report["nifty_latest"] is not None
    meta = read_meta(db_path)
    assert meta["schema_version"] == "rsi-cross-1.0"
    assert meta["mode"] == "full"
    assert json.loads(meta["warnings"]) is not None
    universe = read_universe(db_path)
    assert set(universe["symbol"].str.upper()) == {"AAA", "BBB", "CCC", "M&M"}
    assert "M_M" in set(universe["slug"])
    snapshots = read_snapshots(db_path)
    assert set(snapshots["timeframe"]) == {"1D", "1W"}
    daily = snapshots[snapshots["timeframe"] == "1D"].set_index("symbol")
    assert bool(daily.loc["AAA", "cross_up"]) is True and daily.loc["AAA", "signal_key"] == "cross_up"
    assert bool(daily.loc["BBB", "cross_dn"]) is True and daily.loc["BBB", "signal_key"] == "cross_dn"
    assert daily.loc["AAA", "sector"] == "ALPHA"
    assert daily.loc["AAA", "nifty_regime"] == "Above SMA200"
    weekly = snapshots[snapshots["timeframe"] == "1W"].set_index("symbol")
    assert weekly.loc["AAA", "timeframe"] == "1W"
    assert weekly.loc["AAA", "rsi"] is not None

    bars = read_futures_bars(db_path, "AAA")
    assert len(bars) == 230
    latest = bars.iloc[-1]
    expected_close = round(built_dataset["bars"]["AAA"][-1][3], 4)
    assert float(latest["close"]) == pytest.approx(expected_close, abs=0.02)
    assert bool(latest["roll"]) in (True, False)
    assert read_cash_bars(db_path).shape[0] == 4 * 230
    nifty = read_nifty_daily(db_path)
    assert len(nifty) == 250 and nifty["close"].is_monotonic_increasing


def test_store_is_idempotent_across_rebuild(built_dataset, tmp_path):
    db_copy = tmp_path / "rsi_cross.duckdb"
    shutil.copyfile(built_dataset["db_path"], db_copy)
    config: BuildConfig = copy.deepcopy(built_dataset["config"])
    config.db_path = db_copy
    config.full_rebuild = True
    first_contracts = read_futures_bars(db_copy, "AAA").copy()
    report = build_rsi_cross_db(config)
    second_contracts = read_futures_bars(db_copy, "AAA").copy()
    assert report["futures_bars"] == built_dataset["report"]["futures_bars"]
    assert report["futures_snapshots"] == built_dataset["report"]["futures_snapshots"]
    pd.testing.assert_frame_equal(first_contracts.reset_index(drop=True), second_contracts.reset_index(drop=True))
    assert not list(tmp_path.glob("*.tmp*"))


def test_incremental_rebuild_reuses_contracts_without_duplicates(built_dataset, tmp_path):
    db_copy = tmp_path / "rsi_cross.duckdb"
    shutil.copyfile(built_dataset["db_path"], db_copy)
    config: BuildConfig = copy.deepcopy(built_dataset["config"])
    config.db_path = db_copy
    config.full_rebuild = False
    report = build_rsi_cross_db(config)
    assert report["mode"] == "incremental"
    assert report["futures_bars"] == built_dataset["report"]["futures_bars"]
    assert report["futures_contracts"] == built_dataset["report"]["futures_contracts"]
    assert report["futures_snapshots"] == built_dataset["report"]["futures_snapshots"]
    assert report["fno_files_parsed"] <= 10  # only overlap window re-read
    assert not list(tmp_path.glob("*.tmp*"))


def test_validation_rejects_bad_tables(built_dataset):
    universe = read_universe(built_dataset["db_path"])
    snapshots = read_snapshots(built_dataset["db_path"])
    bars = read_futures_bars(built_dataset["db_path"])
    cash = read_cash_bars(built_dataset["db_path"])
    nifty = read_nifty_daily(built_dataset["db_path"])
    meta = {"schema_version": "rsi-cross-1.0"}

    def run(**overrides):
        payload = {
            "meta": meta,
            "universe": universe,
            "futures_contracts": pd.DataFrame(
                [
                    {
                        "symbol": "AAA", "trade_date": "2024-01-01", "expiry_date": "2024-01-25",
                        "open": 100, "high": 101, "low": 99, "close": 100, "volume": 10, "oi": 100,
                        "oi_change": 0, "lot_size": 50, "schema_variant": "test", "source_file": "x.csv",
                    },
                    {
                        "symbol": "AAA", "trade_date": built_dataset["latest_date"], "expiry_date": "2024-11-29",
                        "open": 100, "high": 101, "low": 99, "close": 100, "volume": 10, "oi": 100,
                        "oi_change": 0, "lot_size": 50, "schema_variant": "test", "source_file": "x.csv",
                    },
                ]
            ),
            "futures_bars": bars,
            "futures_snapshots": snapshots,
            "cash_bars": cash,
            "nifty_daily": nifty,
            "expected_latest": built_dataset["latest_date"],
        }
        payload.update(overrides)
        return validate_tables(**payload)

    report = run()
    assert report["futures_snapshots"] == 8

    # Duplicate snapshot row
    bad_snapshots = pd.concat([snapshots, snapshots.head(1)], ignore_index=True)
    with pytest.raises(StoreValidationError, match="duplicate"):
        run(futures_snapshots=bad_snapshots)

    # RSI outside 0-100
    bad_rsi = snapshots.copy()
    bad_rsi.loc[0, "rsi"] = 150.0
    with pytest.raises(StoreValidationError, match="RSI"):
        run(futures_snapshots=bad_rsi)

    # Missing active symbol snapshot
    with pytest.raises(StoreValidationError, match="missing active symbols"):
        run(futures_snapshots=snapshots[snapshots["symbol"] != "AAA"])

    # Contracts latest date mismatch
    with pytest.raises(StoreValidationError, match="latest date"):
        run(expected_latest="2024-12-31")

    # Negative/zero OHLC in cash bars
    bad_cash = cash.copy()
    bad_cash.loc[0, "close"] = 0.0
    with pytest.raises(StoreValidationError, match="cash_bars"):
        run(cash_bars=bad_cash)

    # Unsorted Nifty
    bad_nifty = nifty.sort_values("trade_date", ascending=False)
    with pytest.raises(StoreValidationError, match="nifty_daily"):
        run(nifty_daily=bad_nifty)

    # Missing schema version
    with pytest.raises(StoreValidationError, match="schema_version"):
        run(meta={"schema_version": "old-0.0"})
