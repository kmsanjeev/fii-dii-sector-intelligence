"""Tests for the F&O bhavcopy parser and continuous-futures builder."""

from __future__ import annotations

import csv
from pathlib import Path

import pandas as pd
import pytest

from engines.rsi_cross.futures_builder import (
    apply_corporate_actions,
    build_active_universe,
    detect_suspicious_drops,
    discover_fno_files,
    load_corporate_actions,
    read_fno_file,
    stitch_continuous,
)

LEGACY_HEADER = [
    "INSTRUMENT", "SYMBOL", "EXPIRY_DT", "STRIKE_PR", "OPTION_TYP", "OPEN", "HIGH", "LOW",
    "CLOSE", "SETTLE_PR", "CONTRACTS", "VAL_INLAKH", "OPEN_INT", "CHG_IN_OI", "TIMESTAMP",
]
CURRENT_HEADER = [
    "TradDt", "BizDt", "Sgmt", "Src", "FinInstrmTp", "FinInstrmId", "ISIN", "TckrSymb",
    "SctySrs", "XpryDt", "FininstrmActlXpryDt", "StrkPric", "OptnTp", "FinInstrmNm",
    "OpnPric", "HghPric", "LwPric", "ClsPric", "LastPric", "PrvsClsgPric", "UndrlygPric",
    "SttlmPric", "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol", "TtlTrfVal", "TtlNbOfTxsExctd",
    "SsnId", "NewBrdLotQty",
]


def _write_legacy(path: Path, rows: list[tuple], date_text: str = "01-Jan-2024") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(LEGACY_HEADER)
        for row in rows:
            writer.writerow(row + [date_text])


def _write_current(path: Path, rows: list[tuple], day: str = "2024-01-02") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(CURRENT_HEADER)
        for row in rows:
            writer.writerow(row)


def test_read_fno_file_handles_current_and_legacy_and_filters_stock_futures(tmp_path):
    legacy = tmp_path / "fo_20240101.csv"
    _write_legacy(
        legacy,
        [
            ["FUTSTK", "AAA", "25-Jan-2024", 0, "XX", 100, 102, 99, 101, 101, 1000, 10, 5000, 100],
            ["FUTIDX", "NIFTY", "25-Jan-2024", 0, "XX", 21000, 21100, 20900, 21050, 21050, 5, 10, 100, 10],
            ["OPTSTK", "AAA", "25-Jan-2024", 100, "CE", 5, 6, 4, 5.5, 5.5, 10, 1, 100, 0],
        ],
        date_text="01-Jan-2024",
    )
    legacy_frame = read_fno_file(legacy)
    assert list(legacy_frame["symbol"]) == ["AAA"]
    row = legacy_frame.iloc[0]
    assert str(row["trade_date"])[:10] == "2024-01-01"
    assert str(row["expiry_date"])[:10] == "2024-01-25"
    assert row["open"] == 100 and row["close"] == 101 and row["volume"] == 1000 and row["oi"] == 5000
    assert row["schema_variant"] == "nse_legacy_v1"

    current = tmp_path / "fo_20240102.csv"
    row_current = [
        "2024-01-02", "2024-01-02", "FO", "NSE", "STF", "1", "", "AAA", "", "2024-01-25",
        "2024-01-25", "", "", "AAAFUT", 101, 103, 100, 102, 102, 101, 102, 102, 6000, 1000, 1100,
        0, 10, "F1", 50,
    ]
    row_option = list(row_current)
    row_option[4] = "STO"
    row_option[7] = "BBB"
    row_index = list(row_current)
    row_index[4] = "IDF"
    row_index[7] = "NIFTY"
    _write_current(current, [row_current, row_option, row_index])
    current_frame = read_fno_file(current)
    assert list(current_frame["symbol"]) == ["AAA"]
    row = current_frame.iloc[0]
    assert str(row["trade_date"])[:10] == "2024-01-02"
    assert str(row["expiry_date"])[:10] == "2024-01-25"
    assert row["close"] == 102 and row["volume"] == 1100 and row["oi"] == 6000
    assert row["oi_change"] == 1000 and row["lot_size"] == 50
    assert row["schema_variant"] == "nse_current_v2"
    assert row["source_file"] == "fo_20240102.csv"


def test_discover_fno_files_filters_dates_and_sorts(tmp_path):
    _write_current(tmp_path / "2024" / "fo_20240103.csv", [])
    _write_current(tmp_path / "2024" / "fo_20240102.csv", [])
    _write_current(tmp_path / "bad.csv", [])
    files = discover_fno_files(tmp_path)
    assert [p.name for p in files] == ["fo_20240102.csv", "fo_20240103.csv"]
    filtered = discover_fno_files(tmp_path, start_date=pd.Timestamp("2024-01-03").date())
    assert [p.name for p in filtered] == ["fo_20240103.csv"]


def _contract(symbol, day, expiry, close, *, o=100.0, h=101.0, l=99.0, volume=1000.0, oi=5000.0):
    return {
        "symbol": symbol,
        "trade_date": pd.Timestamp(day),
        "expiry_date": pd.Timestamp(expiry),
        "open": o,
        "high": h,
        "low": l,
        "close": close,
        "volume": volume,
        "oi": oi,
        "oi_change": 0.0,
        "lot_size": 50.0,
        "schema_variant": "test",
        "source_file": "test.csv",
    }


def test_stitch_continuous_roll_flag_and_ratio_backadjust():
    contracts = pd.DataFrame(
        [
            # Near contract expires 2024-01-05; next expires 2024-02-29.
            _contract("AAA", "2024-01-01", "2024-01-05", 100.0, o=99, h=101, l=98, volume=1000, oi=5000),
            _contract("AAA", "2024-01-01", "2024-02-29", 105.0, o=104, h=106, l=103, volume=800, oi=6000),
            _contract("AAA", "2024-01-02", "2024-01-05", 102.0, o=101, h=103, l=100, volume=1100, oi=5100),
            _contract("AAA", "2024-01-02", "2024-02-29", 107.0, o=106, h=108, l=105, volume=850, oi=6200),
            _contract("AAA", "2024-01-03", "2024-02-29", 108.0, o=107, h=109, l=106, volume=900, oi=6300),
            # duplicate row (same symbol/date/expiry) keeps the last row
            _contract("AAA", "2024-01-03", "2024-02-29", 108.5, o=107, h=109, l=106, volume=950, oi=6350),
        ]
    )
    continuous = stitch_continuous(contracts, roll_days=3)
    assert list(continuous["trade_date"].dt.strftime("%Y-%m-%d")) == ["2024-01-01", "2024-01-02", "2024-01-03"]
    # Roll happens on Jan 2 (near expiry has <= 3 calendar days left on Jan 2/3).
    assert list(continuous["roll"]) == [False, True, False]
    assert list(continuous["contract_expiry"].dt.strftime("%Y-%m-%d")) == ["2024-01-05", "2024-02-29", "2024-02-29"]
    assert list(continuous["symbol"]) == ["AAA", "AAA", "AAA"]
    assert continuous["slug"].iloc[0] == "AAA"
    # Ratio = new close on prev day (105) / old close on prev day (100) = 1.05.
    assert continuous["close"].iloc[0] == pytest.approx(105.0)
    assert continuous["close_unadjusted"].iloc[0] == pytest.approx(100.0)
    assert continuous["adj_factor"].iloc[0] == pytest.approx(1.05)
    assert continuous["adj_factor"].iloc[1] == pytest.approx(1.0)
    assert continuous["close"].iloc[1] == pytest.approx(107.0)
    # Return across the roll equals the new contract's real return (107/105 - 1), not 107/100 - 1.
    assert (continuous["close"].iloc[1] / continuous["close"].iloc[0] - 1.0) == pytest.approx(107.0 / 105.0 - 1.0)
    # OI / volume stay raw contract values.
    assert continuous["oi"].iloc[1] == pytest.approx(6200.0)
    assert continuous["volume"].iloc[1] == pytest.approx(850.0)
    assert continuous["volume"].iloc[2] == pytest.approx(950.0)
    assert continuous["oi"].iloc[2] == pytest.approx(6350.0)


def test_stitch_continuous_falls_back_when_only_expiring_contract_exists():
    contracts = pd.DataFrame(
        [
            _contract("ONLY", "2024-01-01", "2024-01-03", 100.0),
            _contract("ONLY", "2024-01-02", "2024-01-03", 101.0),
            _contract("ONLY", "2024-01-03", "2024-01-03", 102.0),
        ]
    )
    continuous = stitch_continuous(contracts, roll_days=3)
    assert list(continuous["trade_date"].dt.strftime("%Y-%m-%d")) == ["2024-01-01", "2024-01-02", "2024-01-03"]
    assert list(continuous["roll"]) == [False, False, False]
    assert continuous["close"].tolist() == pytest.approx([100.0, 101.0, 102.0])


def test_corporate_actions_adjust_prices_volume_and_factor(tmp_path):
    ca_path = tmp_path / "ca.csv"
    ca_path.write_text(
        "symbol,exDate,adjustment_type,adjustment_factor,price_impact,volume_adjustment\n"
        "AAA,03-Jan-2024,SPLIT,0.5,True,True\n"
        "AAA,03-Jan-2024,DIVIDEND,,False,False\n"
        "AAA,05-Jan-2024,BONUS,0.8,True,True\n",
        encoding="utf-8",
    )
    actions = load_corporate_actions(ca_path)
    assert [ratio for _, ratio in actions["AAA"]] == [2.0, 1.25]
    contracts = pd.DataFrame(
        [
            _contract("AAA", "2024-01-02", "2024-02-29", 100.0, o=100, h=110, l=90, volume=1000),
            _contract("AAA", "2024-01-03", "2024-02-29", 50.0, o=50, h=55, l=45, volume=2000),
        ]
    )
    adjusted = apply_corporate_actions(contracts, actions)
    before = adjusted.iloc[0]
    # Both actions (Jan 3 factor 0.5 and Jan 5 factor 0.8) are after Jan 2 -> 0.4 cumulative.
    assert before["close"] == pytest.approx(40.0)
    assert before["high"] == pytest.approx(44.0)
    assert before["volume"] == pytest.approx(2500.0)  # inverse volume adjustment
    assert before["ca_factor"] == pytest.approx(0.4)
    on_ex = adjusted.iloc[1]
    # Jan 3 is on the split ex-date (not adjusted for split) but before the Jan 5 bonus -> 0.8.
    assert on_ex["close"] == pytest.approx(40.0)
    assert on_ex["ca_factor"] == pytest.approx(0.8)

    continuous = stitch_continuous(contracts, roll_days=3, actions_by_symbol=actions)
    assert continuous["close"].tolist() == pytest.approx([40.0, 40.0])
    assert continuous["close_unadjusted"].tolist() == pytest.approx([100.0, 50.0])
    assert continuous["adj_factor"].tolist() == pytest.approx([0.4, 0.8])


def test_detect_suspicious_drops_flags_unadjusted_gaps():
    continuous = pd.DataFrame(
        {
            "symbol": ["AAA", "AAA", "AAA", "BBB", "BBB"],
            "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-01", "2024-01-02"]),
            "close": [100.0, 101.0, 50.5, 100.0, 110.0],
        }
    )
    suspects = detect_suspicious_drops(continuous)
    assert len(suspects) == 1
    item = suspects[0]
    assert item["symbol"] == "AAA" and item["date"] == "2024-01-03"
    assert item["return_pct"] == -50.0 and item["prev_close"] == 101.0 and item["close"] == 50.5
    assert detect_suspicious_drops(continuous, threshold=-0.60) == []


def test_build_active_universe_picks_latest_nearest_expiry_and_sector():
    contracts = pd.DataFrame(
        [
            _contract("AAA", "2024-01-05", "2024-01-25", 100.0, o=100, h=101, l=99),
            _contract("AAA", "2024-01-05", "2024-02-29", 101.0, o=100, h=101, l=99),
            _contract("BBB", "2024-01-05", "2024-02-29", 200.0, o=200, h=201, l=199),
            _contract("OLD", "2024-01-05", "2024-01-04", 50.0, o=50, h=51, l=49),  # expired
        ]
    )
    contracts.loc[contracts["symbol"] == "AAA", "lot_size"] = [50.0, 75.0]
    classification = {"AAA": {"sector": "ALPHA", "theme": "T1", "industry": "I1"}}
    universe = build_active_universe(contracts, classification, latest_date="2024-01-05")
    assert universe["symbol"].tolist() == ["AAA", "BBB"]
    aaa = universe.set_index("symbol").loc["AAA"]
    assert aaa["sector"] == "ALPHA" and aaa["theme"] == "T1" and aaa["industry"] == "I1"
    assert str(aaa["latest_expiry"])[:10] == "2024-01-25"
    assert aaa["lot_size"] == 50.0
    bbb = universe.set_index("symbol").loc["BBB"]
    assert bbb["sector"] == "UNKNOWN"
