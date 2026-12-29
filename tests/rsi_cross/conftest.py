"""Shared fixtures for the native RSI Cross tests (synthetic data only, no network)."""

from __future__ import annotations

import csv
import math
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from engines.rsi_cross.builder import BuildConfig, build_rsi_cross_db
from engines.rsi_cross.nse_mcp import NseMcpError

N_DAYS = 230
ROLL_DAYS = 3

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


def weekdays(count: int, start: date = date(2024, 1, 1)) -> list[date]:
    days: list[date] = []
    day = start
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def series(shift: float, last: float, n: int = N_DAYS) -> list[float]:
    base = [100.0 + 8.0 * math.sin(i / 2.5 + shift) + 0.05 * i for i in range(n - 1)]
    return base + [last]


def last_weekday(year: int, month: int) -> date:
    if month == 12:
        day = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        day = date(year, month + 1, 1) - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def monthly_expiries() -> list[date]:
    expiries: list[date] = []
    for year in (2024, 2025):
        for month in range(1, 13):
            expiries.append(last_weekday(year, month))
    return expiries


def ohlcv_for_closes(closes: list[float]) -> list[tuple[float, float, float, float, float]]:
    rows: list[tuple[float, float, float, float, float]] = []
    for index, close in enumerate(closes):
        final_close = close * 0.999
        open_price = final_close - 0.6 if index % 2 == 0 else final_close + 0.6
        high = max(open_price, final_close) + 1.0
        low = min(open_price, final_close) - 1.0
        rows.append((round(open_price, 4), round(high, 4), round(low, 4), round(final_close, 4), float(1000 + index * 10)))
    return rows


def _write_fno_legacy(path: Path, day: date, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(LEGACY_HEADER)
        for row in rows:
            writer.writerow([
                "FUTSTK", row["symbol"], row["expiry"].strftime("%d-%b-%Y"), 0, "XX",
                row["open"], row["high"], row["low"], row["close"], row["close"],
                row["volume"], 0, row["oi"], row["oi_change"], day.strftime("%d-%b-%Y"),
            ])
        # Option rows must be ignored by the stock-futures parser.
        first = rows[0]
        writer.writerow([
            "OPTSTK", first["symbol"], first["expiry"].strftime("%d-%b-%Y"), first["close"], "CE",
            first["open"], first["high"], first["low"], first["close"], first["close"],
            10, 0, 100, 0, day.strftime("%d-%b-%Y"),
        ])


def _write_fno_current(path: Path, day: date, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(CURRENT_HEADER)
        for index, row in enumerate(rows):
            writer.writerow([
                day.isoformat(), day.isoformat(), "FO", "NSE", "STF", f"ID{index}", "", row["symbol"],
                "", row["expiry"].isoformat(), row["expiry"].isoformat(), "", "", f"{row['symbol']}FUT",
                row["open"], row["high"], row["low"], row["close"], row["close"], row["close"],
                row["close"], row["close"], row["oi"], row["oi_change"], row["volume"], 0, 10,
                "F1", 50,
            ])
        first = rows[0]
        writer.writerow([
            day.isoformat(), day.isoformat(), "FO", "NSE", "STO", "OPT1", "", first["symbol"],
            "", first["expiry"].isoformat(), first["expiry"].isoformat(), first["close"], "CE",
            f"{first['symbol']}OPT", first["open"], first["high"], first["low"], first["close"],
            first["close"], first["close"], first["close"], first["close"], 100, 0, 10, 0, 10, "F1", 50,
        ])


def _make_quote(symbol: str, day: str, ltp: float) -> dict:
    open_ = ltp - 5.0
    prev = ltp - 3.0
    change = ltp - prev
    return {
        "symbol": symbol,
        "series": "EQ",
        "ltp": ltp,
        "open": open_,
        "high": ltp + 2.0,
        "low": open_ - 2.0,
        "prev_close": prev,
        "change": change,
        "change_pct": change / prev * 100.0,
        "volume": 1234567.0,
        "fifty_two_week_high": 200.0,
        "fifty_two_week_low": 80.0,
        "quote_date": day,
        "quote_time": "14:05:00",
        "timestamp_display": "18 Nov 2024, 14:05:00 IST",
        "updated_at": "2024-11-18T08:35:00Z",
        "source": "NSE MCP cm-market",
        "stale": False,
    }


class FakeNse:
    """Small stand-in for NseMcpService used by service/router tests."""

    def __init__(self, *, quotes: dict[str, dict] | None = None, fail_quotes: bool = False,
                 fail_snapshot: bool = False, live_snapshot_payload: dict | None = None):
        self.quotes = quotes or {}
        self.fail_quotes = fail_quotes
        self.fail_snapshot = fail_snapshot
        self.live_snapshot_payload = live_snapshot_payload
        self.calls: list[str] = []

    def raw_quotes(self, symbols):
        self.calls.append("raw_quotes")
        if self.fail_quotes:
            raise NseMcpError("NSE live quotes test outage.")
        return {
            "quotes": {s: self.quotes.get(s) for s in symbols},
            "warnings": [],
            "stale": False,
            "fetched_at": datetime(2024, 11, 18, 8, 35, tzinfo=timezone_utc()).timestamp(),
            "updated_at": "2024-11-18T08:35:00Z",
        }

    def live_quotes(self, symbols):
        self.calls.append("live_quotes")
        if self.fail_quotes:
            raise NseMcpError("NSE bulk quotes test outage.")
        formatted = {}
        missing = []
        for symbol in symbols:
            quote = self.quotes.get(symbol)
            if not quote:
                missing.append(symbol)
                continue
            display = _display_quote(quote)
            formatted[symbol] = display
        return {
            "quotes": formatted,
            "missing": missing,
            "fetched_at_ist": "18 Nov 2024, 14:05:00 IST",
            "fetched_time_ist": "14:05:00 IST",
            "updated_at": "2024-11-18T08:35:00Z",
            "market_open": False,
            "status_text": "Market closed",
            "status_class": "badge-slate",
            "refresh_seconds": 20,
            "warnings": [],
            "stale": False,
        }

    def live_snapshot(self, symbol, timeframe="1D"):
        self.calls.append("live_snapshot")
        if self.fail_snapshot:
            raise NseMcpError("NSE MCP test outage.")
        if self.live_snapshot_payload is not None:
            return dict(self.live_snapshot_payload)
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "timeframe_label": "Daily",
            "chart_svg": "<svg></svg>",
            "chart_payload": {"timeframe": timeframe, "bars": [{"d": "2024-11-18", "c": 123.45}]},
            "chart_legend": {"close": "123.45"},
            "chart_key": "abcdef123456",
            "chart_count": 1,
            "quote": self.quotes.get(symbol),
            "quote_display": _display_quote(self.quotes.get(symbol) or {}),
            "warnings": [],
            "fetched_at_ist": "18 Nov 2024, 14:05:00 IST",
            "market_open": False,
            "status_text": "Market closed",
            "status_class": "badge-slate",
            "refresh_seconds": 20,
            "used_live_quote": True,
            "history_from": "2024-01-01",
            "history_to": "2024-11-18",
            "price_basis": "NSE cash · unadjusted (INR)",
            "price_adjusted": False,
        }


def timezone_utc():
    from datetime import timezone

    return timezone.utc


def _display_quote(quote: dict) -> dict:
    ltp = float(quote.get("ltp") or 0)
    change = float(quote.get("change") or 0)
    change_pct = float(quote.get("change_pct") or 0)
    direction = "up" if change > 0 else ("down" if change < 0 else "flat")
    return {
        "ltp": f"{ltp:,.2f}",
        "change": f"{change:+,.2f}",
        "change_pct": f"{change_pct:+.2f}%",
        "direction": direction,
        "timestamp": str(quote.get("timestamp_display") or "—"),
        "stale": bool(quote.get("stale")),
    }


def make_quote(symbol: str, day: str = "2024-11-18", ltp: float = 123.45) -> dict:
    return _make_quote(symbol, day, ltp)


@pytest.fixture(scope="module")
def synthetic_dataset(tmp_path_factory) -> dict:
    root = tmp_path_factory.mktemp("rsi_cross_synth")
    fno_dir = root / "fno"
    stock_history_dir = root / "stock_history"
    cache_dir = root / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    stock_history_dir.mkdir(parents=True, exist_ok=True)

    days = weekdays(N_DAYS)
    expiries = monthly_expiries()
    closes_by_symbol = {
        "AAA": series(0.0, 115.0),
        "BBB": series(3.0, 80.0),
        "CCC": series(2.0, 108.0),
        "M&M": series(1.0, 111.0),
    }
    bars_by_symbol = {symbol: ohlcv_for_closes(closes) for symbol, closes in closes_by_symbol.items()}

    for index, day in enumerate(days):
        future_expiries = [e for e in expiries if e >= day][:2]
        rows: list[dict] = []
        for symbol, bars in bars_by_symbol.items():
            o, h, l, c, v = bars[index]
            for offset, expiry in enumerate(future_expiries):
                oi = float(100000 + index * 1000 + offset * 50000)
                rows.append(
                    {
                        "symbol": symbol,
                        "expiry": expiry,
                        "open": o,
                        "high": h,
                        "low": l,
                        "close": c,
                        "volume": v,
                        "oi": oi,
                        "oi_change": 1000.0,
                    }
                )
        path = fno_dir / str(day.year) / f"fo_{day.strftime('%Y%m%d')}.csv"
        if index < 20:
            _write_fno_legacy(path, day, rows)
        else:
            _write_fno_current(path, day, rows)

    # Platform-style stock_history parquet (strings dates, M&M file keeps '&').
    for symbol, bars in bars_by_symbol.items():
        frame = pd.DataFrame(
            {
                "date": [d.isoformat() for d in days],
                "open": [b[0] for b in bars],
                "high": [b[1] for b in bars],
                "low": [b[2] for b in bars],
                "close": [b[3] for b in bars],
                "volume": [b[4] for b in bars],
                "prev_close": [None] * len(days),
                "turnover": [None] * len(days),
                "trades": [None] * len(days),
                "isin": [None] * len(days),
                "ca_info": [""] * len(days),
            }
        )
        frame.to_parquet(stock_history_dir / f"{symbol}.parquet", index=False)

    classification = root / "classification.csv"
    with classification.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["SYMBOL", "COMPANY_NAME", "SECTOR", "THEME", "INDUSTRY_NSE", "SOURCE", "LAST_UPDATED"])
        for symbol, sector in (("AAA", "ALPHA"), ("BBB", "BETA"), ("CCC", "GAMMA"), ("M&M", "TEST")):
            writer.writerow([symbol, f"{symbol} Ltd", sector, "TEST_THEME", "INDUSTRY", "TEST", "2024-11-15"])

    corporate_actions = root / "corporate_actions.csv"
    corporate_actions.write_text(
        "symbol,exDate,adjustment_type,adjustment_factor,price_impact\n"
        "ZZZ,15-Jun-2024,BONUS,0.5,True\n"
        "ZZZ,15-Jun-2024,SPLIT,0.5,True\n",
        encoding="utf-8",
    )

    nifty_days = weekdays(N_DAYS + 20)
    nifty_rows = []
    for i, day in enumerate(nifty_days):
        close = 20000.0 + i * 5.0
        nifty_rows.append([day.isoformat(), close, close + 10, close - 10, close, 1000000])
    nifty_cache = cache_dir / "nifty50_daily.parquet"
    pd.DataFrame(nifty_rows, columns=["date", "open", "high", "low", "close", "volume"]).to_parquet(
        nifty_cache, index=False
    )

    return {
        "root": root,
        "fno_dir": fno_dir,
        "stock_history_dir": stock_history_dir,
        "classification_path": classification,
        "corporate_actions_path": corporate_actions,
        "nifty_cache_path": nifty_cache,
        "days": days,
        "bars": bars_by_symbol,
        "latest_date": days[-1].isoformat(),
    }


@pytest.fixture(scope="module")
def built_dataset(synthetic_dataset, tmp_path_factory):
    db_path = tmp_path_factory.mktemp("rsi_cross_db") / "rsi_cross.duckdb"
    config = BuildConfig(
        fno_dir=synthetic_dataset["fno_dir"],
        stock_history_dir=synthetic_dataset["stock_history_dir"],
        classification_path=synthetic_dataset["classification_path"],
        corporate_actions_path=synthetic_dataset["corporate_actions_path"],
        nifty_cache_path=synthetic_dataset["nifty_cache_path"],
        db_path=db_path,
        years=1,
        roll_days=ROLL_DAYS,
        max_workers=2,
        full_rebuild=True,
        fetch_nifty=False,
        build_cash=True,
        build_nifty=True,
    )
    report = build_rsi_cross_db(config)
    return {**synthetic_dataset, "db_path": db_path, "report": report, "config": config}


@pytest.fixture()
def fake_nse(built_dataset) -> FakeNse:
    quotes = {
        "AAA": make_quote("AAA", built_dataset["latest_date"], 123.45),
        "BBB": make_quote("BBB", built_dataset["latest_date"], 95.5),
        "CCC": make_quote("CCC", built_dataset["latest_date"], 100.2),
        "M&M": make_quote("M&M", built_dataset["latest_date"], 3450.0),
    }
    return FakeNse(quotes=quotes)


@pytest.fixture()
def service(built_dataset, fake_nse):
    from engines.rsi_cross.service import RsiCrossService

    return RsiCrossService(built_dataset["db_path"], nse_mcp=fake_nse)
