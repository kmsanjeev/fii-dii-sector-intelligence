"""Build the RSI Cross DuckDB store from platform datasets.

Sources (read-only):
  - data/NSE/bhavcopy/fno/YYYY/fo_YYYYMMDD.csv  (legacy + UDiFF bhavcopy)
  - data/NSE/nsecache/stock_history/<SYMBOL>.parquet
  - data/reference/company_classification_v4.csv (sector/theme tags)
  - data/NSE/equity_master/nse_corporate_actions_derived.csv (split/bonus)
  - NSE historical index API / yfinance -> data/rsi_cross/cache/nifty50_daily.parquet

Output: data/rsi_cross/rsi_cross.duckdb (atomic write; gitignored).
Run manually: ``py -3.11 -m engines.rsi_cross.builder --years 5``.
Incremental by default when the DB already exists (recent FNO files are re-read,
all raw contracts kept in the DB, continuous series/snapshots recomputed).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from engines.common import config as cfg

from .cash_loader import load_cash_bars, load_classification, symbol_metadata
from .futures_builder import (
    FuturesBuildError,
    bars_from_continuous,
    build_active_universe,
    detect_suspicious_drops,
    discover_fno_files,
    file_window_start,
    fno_file_date,
    load_corporate_actions,
    load_futures_contracts,
    stitch_continuous,
)
from .indicators import build_screener_row, compute_indicators, resample_weekly
from .nifty import load_nifty_regime, refresh_nifty_cache
from .store import (
    CASH_BAR_COLUMNS,
    NIFTY_COLUMNS,
    SCHEMA_VERSION,
    StoreError,
    is_postgres_store,
    read_futures_contracts,
    write_db,
)

LOG = logging.getLogger("engines.rsi_cross.builder")

DEFAULT_CLASSIFICATION = cfg.REFERENCE_DIR / "company_classification_v4.csv"
DEFAULT_CORPORATE_ACTIONS = cfg.NSE_DIR / "equity_master" / "nse_corporate_actions_derived.csv"
INCREMENTAL_OVERLAP_DAYS = 7


@dataclass
class BuildConfig:
    fno_dir: Path = field(default_factory=lambda: Path(cfg.NSE_FNO_BHAVCOPY_DIR))
    stock_history_dir: Path = field(default_factory=lambda: Path(cfg.STOCK_HISTORY_CACHE))
    classification_path: Path = field(default_factory=lambda: Path(DEFAULT_CLASSIFICATION))
    corporate_actions_path: Path = field(default_factory=lambda: Path(DEFAULT_CORPORATE_ACTIONS))
    nifty_cache_path: Path = field(default_factory=lambda: Path(cfg.RSI_CROSS_NIFTY_HISTORY))
    db_path: Path = field(default_factory=lambda: Path(cfg.RSI_CROSS_DB))
    years: int = 5
    roll_days: int = 3
    cash_history_bars: int = 500
    max_workers: int = 6
    full_rebuild: bool = False
    fetch_nifty: bool = True
    nifty_fetcher: Callable[[str, str], pd.DataFrame] | None = None
    nifty_end_date: str | None = None
    build_cash: bool = True
    build_nifty: bool = True


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _existing_contracts(db_path: Path) -> pd.DataFrame | None:
    if not is_postgres_store(db_path) and not db_path.exists():
        return None
    try:
        frame = read_futures_contracts(db_path)
    except Exception as exc:  # noqa: BLE001 - unusable DB falls back to a full rebuild
        LOG.warning("Existing RSI Cross DB could not be reused: %s", exc)
        return None
    return frame if not frame.empty else None


def _cash_bars_frame(
    stock_history_dir: Path,
    symbols: list[str],
    *,
    limit: int,
) -> tuple[pd.DataFrame, list[str]]:
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    for symbol in symbols:
        bars, warning = load_cash_bars(stock_history_dir, symbol, limit=limit)
        if warning:
            warnings.append(warning)
            continue
        for bar in bars:
            rows.append(
                {
                    "symbol": symbol,
                    "trade_date": pd.Timestamp(bar.date),
                    "open": bar.open,
                    "high": bar.high,
                    "low": bar.low,
                    "close": bar.close,
                    "volume": bar.volume,
                }
            )
    frame = pd.DataFrame(rows, columns=CASH_BAR_COLUMNS)
    if not frame.empty:
        frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.normalize()
    return frame, warnings


def _snapshot_rows(
    continuous: pd.DataFrame,
    universe: pd.DataFrame,
    nifty: dict[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    nested = nifty.get("nifty") if isinstance(nifty.get("nifty"), dict) else nifty
    nifty_regime = nested.get("regime", "Unavailable") if isinstance(nested, dict) else "Unavailable"
    nifty_close = nested.get("close") if isinstance(nested, dict) else None
    nifty_sma200 = nested.get("sma200") if isinstance(nested, dict) else None

    grouped_bars: dict[str, list] = {}
    for symbol, frame in continuous.groupby("symbol", sort=False):
        grouped_bars[str(symbol).upper()] = bars_from_continuous(frame)

    universe_records = universe.to_dict("records")
    for meta in universe_records:
        symbol = str(meta["symbol"]).upper()
        daily = grouped_bars.get(symbol) or []
        if not daily:
            continue
        weekly = resample_weekly(daily)
        for timeframe, bars in (("1D", daily), ("1W", weekly)):
            if not bars:
                continue
            indicators = compute_indicators(bars)
            row = build_screener_row(
                symbol=symbol,
                slug=str(meta.get("slug") or symbol.replace("&", "_")),
                timeframe=timeframe,
                series=indicators,
                universe="F&O Stock Futures",
                sector=str(meta.get("sector") or "UNKNOWN"),
                theme=str(meta.get("theme") or ""),
                nifty_regime=nifty_regime,
                nifty_close=nifty_close,
                nifty_sma200=nifty_sma200,
                live_used=False,
            )
            rows.append(row)
    return rows


def _snapshots_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    frame["date"] = pd.to_datetime(frame["date"]).dt.normalize()
    return frame


def build_rsi_cross_db(
    config: BuildConfig | None = None,
    *,
    now: Callable[[], str] | None = None,
) -> dict[str, Any]:
    """Build/refresh the RSI Cross DuckDB store and return a build report."""
    cfg_build = config or BuildConfig()
    started = time.perf_counter()
    built_at = (now or _now_iso)()
    fno_files = discover_fno_files(cfg_build.fno_dir)
    if not fno_files:
        raise FuturesBuildError(f"No F&O bhavcopy files found under {cfg_build.fno_dir}")
    latest_date = fno_file_date(fno_files[-1])
    if latest_date is None:
        raise FuturesBuildError("Latest F&O bhavcopy file has no parseable date")

    warnings: list[str] = []
    existing: pd.DataFrame | None = None
    mode = "full"
    if not cfg_build.full_rebuild:
        existing = _existing_contracts(cfg_build.db_path)
        if existing is not None:
            existing_latest = pd.to_datetime(existing["trade_date"]).max()
            if existing_latest.date() <= latest_date:
                overlap_start = existing_latest.date() - timedelta(days=INCREMENTAL_OVERLAP_DAYS)
                files_to_parse = [
                    path for path in fno_files if (fno_file_date(path) or date.min) >= overlap_start
                ]
                mode = "incremental"
    if mode == "full":
        window_start = file_window_start(latest_date, cfg_build.years)
        files_to_parse = [
            path for path in fno_files if (fno_file_date(path) or date.min) >= window_start
        ]
        existing = None
    if not files_to_parse:
        raise FuturesBuildError("No F&O files selected for the build window")

    LOG.info("[RSI Cross] reading %d F&O files (%s build)", len(files_to_parse), mode)
    new_contracts, read_warnings = load_futures_contracts(files_to_parse, max_workers=cfg_build.max_workers)
    warnings.extend(read_warnings[:25] if len(read_warnings) > 25 else read_warnings)
    if len(read_warnings) > 25:
        warnings.append(f"{len(read_warnings) - 25} more F&O file read warnings")
    if new_contracts.empty and existing is None:
        raise FuturesBuildError("No stock-futures rows found in selected F&O bhavcopy files")

    if existing is not None and not existing.empty:
        contracts = pd.concat([existing, new_contracts], ignore_index=True) if not new_contracts.empty else existing.copy()
        contracts["symbol"] = contracts["symbol"].astype(str).str.upper()
        contracts["trade_date"] = pd.to_datetime(contracts["trade_date"]).dt.normalize()
        contracts["expiry_date"] = pd.to_datetime(contracts["expiry_date"]).dt.normalize()
        contracts = contracts.sort_values(["symbol", "trade_date", "expiry_date"])
        contracts = contracts.drop_duplicates(subset=["symbol", "trade_date", "expiry_date"], keep="last")
        contracts = contracts.reset_index(drop=True)
    else:
        contracts = new_contracts.copy()

    latest_file_latest = pd.to_datetime(contracts["trade_date"]).max().date()
    if latest_file_latest != latest_date:
        raise FuturesBuildError(
            f"Latest raw futures trade date {latest_file_latest} != latest bhavcopy date {latest_date}"
        )

    LOG.info("[RSI Cross] stitching continuous futures for %d symbols", contracts["symbol"].nunique())
    actions = load_corporate_actions(cfg_build.corporate_actions_path)
    continuous = stitch_continuous(contracts, roll_days=cfg_build.roll_days, actions_by_symbol=actions)
    if continuous.empty:
        raise FuturesBuildError("Continuous futures build produced no rows")
    suspect_drops = detect_suspicious_drops(continuous)
    if suspect_drops:
        preview = ", ".join(
            f"{item['symbol']} {item['date']} {item['return_pct']:.1f}%" for item in suspect_drops[:12]
        )
        warnings.append(
            f"{len(suspect_drops)} symbol(s) have single-day drops <= -25% after corporate-action "
            f"adjustment (possible unadjusted actions; refresh corporate actions): {preview}"
            + (" ..." if len(suspect_drops) > 12 else "")
        )

    classification = load_classification(cfg_build.classification_path)
    universe = build_active_universe(contracts, classification, latest_date=latest_date)
    if universe.empty:
        raise FuturesBuildError("No active stock-futures universe found for the latest bhavcopy date")
    active_symbols = [str(s) for s in universe["symbol"].tolist()]
    missing_sector = [s for s in active_symbols if symbol_metadata(classification, s)["sector"] == "UNKNOWN"]
    if missing_sector:
        warnings.append(f"{len(missing_sector)} active symbols have no sector tag: {', '.join(missing_sector[:8])}")

    nifty_regime: dict[str, Any] = {"date": None, "close": None, "sma200": None, "regime": "Unavailable"}
    nifty_source = "unavailable"
    nifty_store = pd.DataFrame(columns=NIFTY_COLUMNS)
    if cfg_build.build_nifty:
        LOG.info("[RSI Cross] refreshing Nifty 50 history cache")
        nifty_frame, nifty_source, nifty_warnings = refresh_nifty_cache(
            cfg_build.nifty_cache_path,
            years=cfg_build.years,
            end_date=cfg_build.nifty_end_date or latest_date.isoformat(),
            fetcher=cfg_build.nifty_fetcher,
            allow_network=cfg_build.fetch_nifty and cfg_build.nifty_fetcher is None,
        )
        warnings.extend(nifty_warnings)
        nifty_regime = load_nifty_regime(cfg_build.nifty_cache_path)
        if not nifty_frame.empty:
            nifty_store = nifty_frame.rename(columns={"date": "trade_date"}).copy()
            nifty_store["trade_date"] = pd.to_datetime(nifty_store["trade_date"]).dt.normalize()
            nifty_store = nifty_store[NIFTY_COLUMNS].sort_values("trade_date").reset_index(drop=True)
    if nifty_regime.get("regime") == "Unavailable":
        warnings.append("Nifty 50 SMA(200) regime unavailable (no Nifty history)")

    snapshot_rows = _snapshot_rows(continuous, universe, nifty_regime)
    snapshots = _snapshots_frame(snapshot_rows)
    active_in_snapshots = set(snapshots["symbol"].str.upper()) if not snapshots.empty else set()
    dropped = sorted(set(active_symbols) - active_in_snapshots)
    if dropped:
        raise FuturesBuildError(f"Active symbols missing continuous bars on latest session: {dropped[:10]}")

    cash = pd.DataFrame(columns=CASH_BAR_COLUMNS)
    if cfg_build.build_cash:
        LOG.info("[RSI Cross] loading platform cash history for %d symbols", len(active_symbols))
        cash, cash_warnings = _cash_bars_frame(
            cfg_build.stock_history_dir, active_symbols, limit=cfg_build.cash_history_bars
        )
        warnings.extend(cash_warnings[:25] if len(cash_warnings) > 25 else cash_warnings)
        if len(cash_warnings) > 25:
            warnings.append(f"{len(cash_warnings) - 25} more stock_history warnings")

    meta: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "built_at": built_at,
        "mode": mode,
        "years": cfg_build.years,
        "roll_days": cfg_build.roll_days,
        "source_fno_latest": latest_date.isoformat(),
        "source_fno_first": pd.to_datetime(contracts["trade_date"]).min().date().isoformat(),
        "fno_files_parsed": len(files_to_parse),
        "futures_contract_rows": int(len(contracts)),
        "futures_bar_rows": int(len(continuous)),
        "futures_symbols_active": len(active_symbols),
        "nifty_source": nifty_source,
        "nifty_regime": nifty_regime.get("regime", "Unavailable"),
        "nifty_latest": nifty_regime.get("date"),
        "nifty_close": nifty_regime.get("close"),
        "nifty_sma200": nifty_regime.get("sma200"),
        "suspect_drops": suspect_drops,
        "warnings": warnings,
    }
    _pg = is_postgres_store(cfg_build.db_path)
    LOG.info(
        "[RSI Cross] writing %s (%d contracts, %d continuous bars, %d snapshot rows, %d cash bars)",
        "PostgreSQL" if _pg else "DuckDB",
        len(contracts), len(continuous), len(snapshots), len(cash),
    )
    report = write_db(
        cfg_build.db_path,
        meta=meta,
        universe=universe,
        futures_contracts=contracts,
        futures_bars=continuous,
        futures_snapshots=snapshots,
        cash_bars=cash,
        nifty_daily=nifty_store,
        expected_latest=latest_date.isoformat(),
    )
    elapsed = round(time.perf_counter() - started, 2)
    result = {
        **report,
        "db_path": "postgresql:rsi_cross" if _pg else str(cfg_build.db_path),
        "backend": "postgresql" if _pg else "duckdb",
        "mode": mode,
        "built_at": built_at,
        "elapsed_s": elapsed,
        "fno_files_parsed": len(files_to_parse),
        "futures_contract_rows": int(len(contracts)),
        "futures_bar_rows": int(len(continuous)),
        "futures_symbols_active": len(active_symbols),
        "nifty_source": nifty_source,
        "nifty_regime": nifty_regime.get("regime", "Unavailable"),
        "suspect_drops": suspect_drops,
        "warnings": warnings,
    }
    LOG.info("[RSI Cross] build complete in %.2fs: %s", elapsed, result["db_path"])
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build/refresh the RSI Cross DuckDB store")
    parser.add_argument("--years", type=int, default=5, help="History window in years for a full build (default 5)")
    parser.add_argument("--roll-days", type=int, default=3, help="Switch expiries when <= this many calendar days remain")
    parser.add_argument("--full", action="store_true", help="Force a full rebuild instead of incremental refresh")
    parser.add_argument("--skip-nifty-fetch", action="store_true", help="Use the existing Nifty cache only")
    parser.add_argument("--db-path", default=None, help="Override store path (forces DuckDB for a custom path)")
    parser.add_argument("--cash-bars", type=int, default=500, help="Cash bars per symbol to store (default 500)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    config = BuildConfig(
        years=max(1, args.years),
        roll_days=max(0, args.roll_days),
        cash_history_bars=max(60, args.cash_bars),
        full_rebuild=bool(args.full),
        fetch_nifty=not args.skip_nifty_fetch,
        db_path=Path(args.db_path) if args.db_path else Path(cfg.RSI_CROSS_DB),
    )
    try:
        report = build_rsi_cross_db(config)
    except (FuturesBuildError, StoreError) as exc:
        LOG.error("RSI Cross build failed: %s", exc)
        return 1
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(json.dumps(report, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
