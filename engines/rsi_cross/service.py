"""Service layer for the native RSI Cross module.

Reads derived data from the DuckDB store and provides:
  - futures EOD snapshots (1D / 1W) with filters, sorting, pagination
  - live cash screener using platform stock_history cash bars + NSE MCP quotes
  - cash pulse / live quotes / live symbol snapshot (NSE MCP read-only layer)
  - symbol detail (futures continuous series + RSI/SMA chart payload/SVG)
  - CSV export, lookup, dashboard aggregates

No Flask/session/CSRF code is ported; authentication is handled by the
platform FastAPI router (``require_auth``).
"""

from __future__ import annotations

import csv
import io
import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from engines.common import config as cfg

from .futures_builder import bars_from_continuous
from .indicators import (
    Bar,
    IndicatorBar,
    build_chart_payload,
    build_chart_svg,
    build_screener_row,
    chart_legend,
    compute_indicators,
    format_volume,
    normalize_timeframe,
    resample_weekly,
)
from .nse_mcp import (
    IST,
    NseMcpError,
    NseMcpService,
    _is_market_open,
    merge_live_bar,
    normalize_live_timeframe,
)
from .store import (
    StoreError,
    is_postgres_store,
    read_build_stamp,
    read_cash_bars,
    read_futures_bars,
    read_meta,
    read_nifty_daily,
    read_snapshots,
    read_universe,
)

LOG = logging.getLogger("engines.rsi_cross.service")

SIGNAL_CHOICES = (
    ("all", "All signals"),
    ("cross_up", "Crossed up"),
    ("cross_dn", "Crossed down"),
    ("above_ma", "RSI above MA"),
    ("below_ma", "RSI below MA"),
)
TREND_CHOICES = (
    ("all", "All trends"),
    ("above", "RSI above MA"),
    ("below", "RSI below MA"),
)
SOURCE_CHOICES = (("cash", "Live cash"), ("futures", "Futures EOD"))
SORT_COLUMNS = (
    "symbol", "sector", "close", "change_1d_pct", "change_5d_pct", "volume", "rsi",
    "rsi_ma", "rsi_gap", "rsi_change", "signal", "oi", "oi_change_pct", "pos_52w",
    "bars_since_cross", "universe", "date", "trend", "nifty_regime",
)
DASH_ROW_LIMIT = 5
DASH_VIEWS = {
    "daily_up": {"label": "Daily cross-ups", "tab": "Crossed up", "timeframe": "1D", "signal": "cross_up",
                 "direction": "asc", "order": "lowest RSI first"},
    "daily_down": {"label": "Daily cross-downs", "tab": "Crossed down", "timeframe": "1D", "signal": "cross_dn",
                   "direction": "desc", "order": "highest RSI first"},
    "weekly_up": {"label": "Weekly cross-ups", "tab": "Weekly up", "timeframe": "1W", "signal": "cross_up",
                  "direction": "asc", "order": "lowest RSI first"},
    "weekly_down": {"label": "Weekly cross-downs", "tab": "Weekly down", "timeframe": "1W", "signal": "cross_dn",
                    "direction": "desc", "order": "highest RSI first"},
}
_SIGNAL_LABELS = dict(SIGNAL_CHOICES)
_TREND_LABELS = dict(TREND_CHOICES)


def _float_or_none(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def parse_filters(args: Mapping[str, Any]) -> dict[str, Any]:
    """Parse shared screener filters from query params/mapping."""
    raw_timeframe = args.get("timeframe")
    timeframe = normalize_timeframe(raw_timeframe)
    raw_source = str(args.get("source") or "").strip().lower()
    if raw_source not in ("cash", "futures"):
        # Default to live NSE cash; a legacy saved Weekly screen without `source` stays futures.
        raw_source = "futures" if timeframe == "1W" and raw_timeframe else "cash"
    source = raw_source
    if source == "cash":
        timeframe = "1D"
    signal = str(args.get("signal") or "all")
    if signal not in {value for value, _ in SIGNAL_CHOICES}:
        signal = "all"
    trend = str(args.get("trend") or "all")
    if trend not in {value for value, _ in TREND_CHOICES}:
        trend = "all"
    rsi_min = _float_or_none(args.get("rsi_min"))
    rsi_max = _float_or_none(args.get("rsi_max"))
    if rsi_min is not None and rsi_min < 0:
        rsi_min = 0.0
    if rsi_max is not None and rsi_max > 100:
        rsi_max = 100.0
    return {
        "q": str(args.get("q") or "").strip()[:80],
        "sector": str(args.get("sector") or "").strip()[:60],
        "universe": "all",
        "signal": signal,
        "trend": trend,
        "rsi_min": "" if rsi_min is None else f"{rsi_min:g}",
        "rsi_max": "" if rsi_max is None else f"{rsi_max:g}",
        "timeframe": timeframe,
        "source": source,
    }


def _sort_direction(args: Mapping[str, Any]) -> tuple[str, str]:
    sort = str(args.get("sort") or "symbol")
    if sort not in SORT_COLUMNS:
        sort = "symbol"
    direction = str(args.get("dir") or "asc").lower()
    if direction not in ("asc", "desc"):
        direction = "asc"
    return sort, direction


def _num_text(value: Any, decimals: int = 2) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):,.{decimals}f}"
    except (TypeError, ValueError):
        return "—"


def _signed_pct_text(value: Any, decimals: int = 2) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):+.{decimals}f}%"
    except (TypeError, ValueError):
        return "—"


def _signed_num_text(value: Any, decimals: int = 2) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value):+.{decimals}f}"
    except (TypeError, ValueError):
        return "-"


def _volume_text(value: Any) -> str:
    if value is None:
        return "-"
    try:
        return format_volume(float(value))
    except (TypeError, ValueError):
        return "-"


def _whole_pct_text(value: Any) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value):.0f}%"
    except (TypeError, ValueError):
        return "-"


def _range_52w_title(row: dict[str, Any]) -> str:
    high = row.get("high_52w")
    low = row.get("low_52w")
    pos = row.get("pos_52w")
    if high is None or low is None or pos is None:
        return ""
    return f"52W range: {_num_text(low)} – {_num_text(high)} · LTP at {_whole_pct_text(pos)} of range"


def cash_row_display(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "date": row.get("date") or "-",
        "close": _num_text(row.get("close")),
        "change_1d_pct": _signed_pct_text(row.get("change_1d_pct")),
        "change_5d_pct": _signed_pct_text(row.get("change_5d_pct")),
        "volume": _volume_text(row.get("volume")),
        "volume_change_pct": _signed_pct_text(row.get("volume_change_pct"), 1),
        "rsi": _num_text(row.get("rsi")),
        "rsi_ma": _num_text(row.get("rsi_ma")),
        "rsi_gap": _signed_num_text(row.get("rsi_gap")),
        "rsi_change": _signed_num_text(row.get("rsi_change")),
        "signal": row.get("signal") or "No data",
        "signal_key": row.get("signal_key") or "none",
        "trend": row.get("trend") or "Unavailable",
        "trend_key": row.get("trend_key") or "",
        "last_cross": row.get("last_cross") or "",
        "bars_since_cross": row.get("bars_since_cross"),
        "pos_52w": _whole_pct_text(row.get("pos_52w")),
        "range_52w_title": _range_52w_title(row),
    }


def _fmt_num(value: Any) -> str:
    if value is None:
        return ""
    return f"{value:.4f}" if isinstance(value, float) else str(value)


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _json_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return None
        return value
    if isinstance(value, (pd.Timestamp, datetime)):
        return pd.Timestamp(value).date().isoformat()
    if hasattr(value, "isoformat") and not isinstance(value, str):
        try:
            return value.isoformat()[:10]
        except Exception:  # noqa: BLE001
            return str(value)
    if hasattr(value, "item"):
        try:
            return _json_value(value.item())
        except Exception:  # noqa: BLE001
            return value
    if value != value:  # pandas NA / NaT
        return None
    return value


def _clean_record(record: dict[str, Any]) -> dict[str, Any]:
    return {str(key): _json_value(value) for key, value in record.items()}


def indicator_to_dict(bar: IndicatorBar) -> dict[str, Any]:
    return {
        "date": bar.date.isoformat(),
        "open": round(bar.open, 2),
        "high": round(bar.high, 2),
        "low": round(bar.low, 2),
        "close": round(bar.close, 2),
        "volume": round(bar.volume or 0.0, 2),
        "rsi": round(bar.rsi, 2) if bar.rsi is not None else None,
        "rsi_ma": round(bar.rsi_ma, 2) if bar.rsi_ma is not None else None,
        "cross_up": bool(bar.cross_up),
        "cross_dn": bool(bar.cross_dn),
        "oi": round(bar.oi, 2) if bar.oi else 0.0,
        "roll": bool(bar.roll),
        "contract_expiry": bar.contract_expiry,
    }


def _decode_meta(raw: dict[str, str]) -> dict[str, Any]:
    meta: dict[str, Any] = dict(raw)
    for key in ("warnings", "suspect_drops"):
        if key in meta and isinstance(meta[key], str):
            try:
                meta[key] = json.loads(meta[key])
            except (TypeError, ValueError):
                meta[key] = [meta[key]] if key == "warnings" else []
    for key in (
        "years", "roll_days", "fno_files_parsed", "futures_contract_rows",
        "futures_bar_rows", "futures_symbols_active",
    ):
        if key in meta:
            try:
                meta[key] = int(float(meta[key]))
            except (TypeError, ValueError):
                pass
    for key in ("nifty_close", "nifty_sma200"):
        if key in meta and meta[key] not in (None, "None", "null", ""):
            try:
                meta[key] = float(meta[key])
            except (TypeError, ValueError):
                meta[key] = None
        elif key in meta:
            meta[key] = None
    return meta


def _nifty_from_state(meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "date": meta.get("nifty_latest"),
        "close": meta.get("nifty_close"),
        "sma200": meta.get("nifty_sma200"),
        "regime": meta.get("nifty_regime") or "Unavailable",
    }


def _nifty_regime_from_frame(frame: pd.DataFrame) -> dict[str, Any]:
    if frame is None or frame.empty:
        return {"date": None, "close": None, "sma200": None, "regime": "Unavailable"}
    frame = frame.sort_values("trade_date")
    latest = frame.iloc[-1]
    closes = [float(v) for v in frame["close"].tail(200).tolist()]
    sma200 = sum(closes) / len(closes) if len(closes) == 200 else None
    latest_close = float(latest["close"])
    if sma200 is None:
        regime = "Unavailable"
    elif latest_close >= sma200:
        regime = "Above SMA200"
    else:
        regime = "Below SMA200"
    return {
        "date": pd.Timestamp(latest["trade_date"]).date().isoformat(),
        "close": round(latest_close, 2),
        "sma200": round(sma200, 2) if sma200 is not None else None,
        "regime": regime,
    }


class RsiCrossService:
    """In-memory view over the DuckDB store + NSE MCP live layer."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        *,
        nse_mcp: Any | None = None,
        refresh_seconds: int = 20,
    ) -> None:
        self.db_path = Path(db_path) if db_path else Path(cfg.RSI_CROSS_DB)
        self._postgres = is_postgres_store(self.db_path)
        self._nse = nse_mcp
        self.refresh_seconds = int(refresh_seconds)
        self._lock = threading.RLock()
        self._state: dict[str, Any] | None = None
        self._mtime: Any = None

    # ------------------------------------------------------------------ state
    def _nse_service(self) -> Any:
        if self._nse is None:
            self._nse = NseMcpService(Path(cfg.RSI_CROSS_NSE_MCP_CACHE_DIR))
        return self._nse

    def _empty_state(self, error: str | None = None) -> dict[str, Any]:
        return {
            "loaded": False,
            "loaded_at": None,
            "meta": {},
            "universe": [],
            "universe_by_symbol": {},
            "universe_by_slug": {},
            "snapshots": {"1D": [], "1W": []},
            "cash_bars": {},
            "nifty": {"date": None, "close": None, "sma200": None, "regime": "Unavailable"},
            "warnings": [],
            "last_error": error,
        }

    def _load_state_locked(self, force: bool = False) -> dict[str, Any]:
        if self._postgres:
            try:
                mtime = read_build_stamp(self.db_path)
            except Exception as exc:  # noqa: BLE001 - DB/table unavailable must not crash API
                self._state = self._empty_state(f"RSI Cross PostgreSQL unavailable: {exc}")
                self._mtime = None
                return self._state
            if mtime is None:
                self._state = self._empty_state("RSI Cross PostgreSQL store not built yet")
                self._mtime = None
                return self._state
        else:
            if not self.db_path.exists():
                self._state = self._empty_state(f"RSI Cross DuckDB not built yet ({self.db_path})")
                self._mtime = None
                return self._state
            try:
                mtime = self.db_path.stat().st_mtime
            except OSError:
                mtime = None
        if not force and self._state is not None and mtime == self._mtime and self._state.get("loaded"):
            return self._state
        try:
            meta = _decode_meta(read_meta(self.db_path))
            universe_df = read_universe(self.db_path)
            snapshots_df = read_snapshots(self.db_path)
            cash_df = read_cash_bars(self.db_path)
            nifty_df = read_nifty_daily(self.db_path)
        except Exception as exc:  # noqa: BLE001 - corrupt DB must not crash the API
            LOG.warning("RSI Cross store load failed: %s", exc)
            self._state = self._empty_state(f"RSI Cross store unavailable: {exc}")
            self._mtime = mtime
            return self._state

        universe = [_clean_record(row) for row in universe_df.to_dict("records")]
        by_symbol: dict[str, dict[str, Any]] = {}
        by_slug: dict[str, dict[str, Any]] = {}
        for row in universe:
            symbol = str(row.get("symbol") or "").upper()
            slug = str(row.get("slug") or symbol.replace("&", "_")).upper()
            row["symbol"] = symbol
            row["slug"] = slug
            by_symbol[symbol] = row
            by_slug[slug] = row

        quotient = {"1D": [], "1W": []}
        for row in snapshots_df.to_dict("records"):
            cleaned = _clean_record(row)
            cleaned["symbol"] = str(cleaned.get("symbol") or "").upper()
            cleaned["slug"] = str(cleaned.get("slug") or cleaned["symbol"].replace("&", "_")).upper()
            tf = str(cleaned.get("timeframe") or "1D")
            if tf in quotient:
                quotient[tf].append(cleaned)
        for rows in quotient.values():
            rows.sort(key=lambda r: str(r.get("symbol") or ""))

        cash_bars: dict[str, list[Bar]] = {}
        for row in cash_df.to_dict("records"):
            symbol = str(row.get("symbol") or "").upper()
            day = pd.Timestamp(row.get("trade_date")).date()
            cash_bars.setdefault(symbol, []).append(
                Bar(
                    day,
                    float(row.get("open") or 0.0),
                    float(row.get("high") or 0.0),
                    float(row.get("low") or 0.0),
                    float(row.get("close") or 0.0),
                    float(row.get("volume") or 0.0),
                )
            )
        for bars in cash_bars.values():
            bars.sort(key=lambda b: b.date)

        nifty = _nifty_from_state(meta)
        if not nifty.get("date") and nifty_df is not None and not nifty_df.empty:
            nifty = _nifty_regime_from_frame(nifty_df)
        state = {
            "loaded": True,
            "loaded_at": meta.get("built_at"),
            "meta": meta,
            "universe": universe,
            "universe_by_symbol": by_symbol,
            "universe_by_slug": by_slug,
            "snapshots": quotient,
            "cash_bars": cash_bars,
            "nifty": nifty,
            "warnings": list(meta.get("warnings") or []),
            "last_error": None,
        }
        self._state = state
        self._mtime = mtime
        return state

    def _state_now(self) -> dict[str, Any]:
        with self._lock:
            return self._load_state_locked(force=False)

    def reload(self) -> dict[str, Any]:
        with self._lock:
            self._load_state_locked(force=True)
            return self.info(ensure=False)

    # ------------------------------------------------------------------ info
    def info(self, ensure: bool = True) -> dict[str, Any]:
        state = self._state_now() if ensure else (self._state or self._empty_state())
        meta = state.get("meta") or {}
        rows_daily = state["snapshots"]["1D"]
        rows_weekly = state["snapshots"]["1W"]
        universe = state["universe"]
        latest_dates = [r.get("date") for r in rows_daily if r.get("date")]
        total_snapshots = len(rows_daily) + len(rows_weekly)
        return {
            "loaded": bool(state.get("loaded")),
            "loaded_at": state.get("loaded_at"),
            "db_path": "postgresql:rsi_cross" if self._postgres else str(self.db_path),
            "backend": "postgresql" if self._postgres else "duckdb",
            "instruments": len(universe),
            "active_symbols": len(universe),
            "total_bars": int(meta.get("futures_bar_rows") or meta.get("futures_contract_rows") or 0),
            "futures_bar_rows": meta.get("futures_bar_rows"),
            "futures_contract_rows": meta.get("futures_contract_rows"),
            "cash_symbols": len(state.get("cash_bars") or {}),
            "snapshot_rows": total_snapshots,
            "latest_date": max(latest_dates) if latest_dates else meta.get("source_fno_latest"),
            "source_fno_latest": meta.get("source_fno_latest"),
            "schema_version": meta.get("schema_version"),
            "mode": meta.get("mode"),
            "nifty": dict(state.get("nifty") or {}),
            "suspect_drops": list(meta.get("suspect_drops") or []),
            "warnings": list(state.get("warnings") or []),
            "errors": list(state.get("warnings") or []),
            "last_error": state.get("last_error"),
        }

    # ------------------------------------------------------------------ helpers
    def snapshot(self, timeframe: str = "1D") -> list[dict[str, Any]]:
        tf = normalize_timeframe(timeframe)
        state = self._state_now()
        return [dict(row) for row in state["snapshots"].get(tf, [])]

    def aggregates(self, timeframe: str = "1D") -> dict[str, Any]:
        rows = self.snapshot(timeframe)
        state = self._state_now()
        return {
            "instruments": len(rows),
            "cross_up": sum(1 for r in rows if r.get("cross_up")),
            "cross_dn": sum(1 for r in rows if r.get("cross_dn")),
            "above_ma": sum(1 for r in rows if r.get("trend_key") == "above"),
            "below_ma": sum(1 for r in rows if r.get("trend_key") == "below"),
            "oversold": sum(1 for r in rows if r.get("rsi") is not None and r["rsi"] < 30),
            "overbought": sum(1 for r in rows if r.get("rsi") is not None and r["rsi"] > 70),
            "nifty": dict(state.get("nifty") or {}),
            "latest_date": max((r["date"] for r in rows if r.get("date")), default=None),
        }

    def filter_rows(self, rows: list[dict[str, Any]], filters: Mapping[str, Any]) -> list[dict[str, Any]]:
        q = str(filters.get("q", "") or "").strip().lower()
        sector = str(filters.get("sector", "") or "").strip().lower()
        signal = str(filters.get("signal", "all") or "all")
        trend = str(filters.get("trend", "all") or "all")
        rsi_min = _float_or_none(filters.get("rsi_min"))
        rsi_max = _float_or_none(filters.get("rsi_max"))
        out: list[dict[str, Any]] = []
        for row in rows:
            symbol = str(row.get("symbol") or "").lower()
            slug = str(row.get("slug") or symbol).lower()
            if q and q not in symbol and q not in slug:
                continue
            if sector and sector != "all" and str(row.get("sector") or "").lower() != sector:
                continue
            if signal != "all" and row.get("signal_key") != signal:
                continue
            if trend in ("above", "below") and row.get("trend_key") != trend:
                continue
            rsi = row.get("rsi")
            if rsi_min is not None and (rsi is None or rsi < rsi_min):
                continue
            if rsi_max is not None and (rsi is None or rsi > rsi_max):
                continue
            out.append(row)
        return out

    @staticmethod
    def sort_rows(rows: list[dict[str, Any]], sort_key: str, direction: str = "asc") -> list[dict[str, Any]]:
        key = sort_key if sort_key in SORT_COLUMNS else "symbol"
        reverse = str(direction).lower() == "desc"

        def sort_value(row: dict[str, Any]):
            value = row.get(key)
            if value is None:
                return (0, "")
            if isinstance(value, (int, float)):
                return (1, float(value))
            return (1, str(value).lower())

        return sorted(rows, key=lambda r: (sort_value(r), str(r.get("symbol", "")).lower()), reverse=reverse)

    # ------------------------------------------------------------------ cash
    def _resolve_symbol_meta(self, slug: str) -> dict[str, Any] | None:
        key = str(slug or "").strip().upper()
        if not key:
            return None
        state = self._state_now()
        return state["universe_by_slug"].get(key) or state["universe_by_symbol"].get(key)

    def _cash_row(self, meta: dict[str, Any], quote: dict[str, Any] | None, state: dict[str, Any]) -> tuple[dict[str, Any] | None, bool]:
        symbol = str(meta["symbol"]).upper()
        bars = state["cash_bars"].get(symbol)
        if not bars:
            return None, False
        merged, used = merge_live_bar(bars, quote)
        indicators = compute_indicators(merged)
        if not indicators:
            return None, False
        nifty = state["nifty"]
        high_52w = _float_or_none(quote.get("fifty_two_week_high")) if quote else None
        low_52w = _float_or_none(quote.get("fifty_two_week_low")) if quote else None
        row = build_screener_row(
            symbol=symbol,
            slug=str(meta.get("slug") or symbol.replace("&", "_")),
            timeframe="1D",
            series=indicators,
            universe="F&O Stock Futures",
            sector=str(meta.get("sector") or "UNKNOWN"),
            theme=str(meta.get("theme") or ""),
            nifty_regime=nifty.get("regime", "Unavailable"),
            nifty_close=nifty.get("close"),
            nifty_sma200=nifty.get("sma200"),
            high_52w=high_52w,
            low_52w=low_52w,
            live_used=used,
        )
        return row, used

    def cash_screener(self) -> dict[str, Any]:
        """Compute live 1D cash screener rows from platform cash bars + NSE MCP quotes."""
        state = self._state_now()
        if not state["loaded"]:
            raise NseMcpError(state.get("last_error") or "RSI Cross data is unavailable.")
        meta_by_symbol = state["universe_by_symbol"]
        symbols = sorted(meta_by_symbol)
        if not state["cash_bars"]:
            raise NseMcpError("No RSI Cross cash history is available. Run the RSI Cross builder first.")
        warnings: list[str] = []
        quote_data: dict[str, Any] = {
            "quotes": {}, "warnings": [], "stale": False,
            "fetched_at": datetime.now(timezone.utc).timestamp(), "updated_at": "",
        }
        try:
            raw = self._nse_service().raw_quotes(symbols)
            if isinstance(raw, dict):
                quote_data = raw
            warnings.extend(quote_data.get("warnings") or [])
        except Exception as exc:  # noqa: BLE001 - fall back to EOD cash bars
            message = str(exc) if isinstance(exc, NseMcpError) else "NSE live quotes are unavailable."
            LOG.warning("RSI Cross cash live quotes failed: %s", exc)
            warnings.append(f"{message} Showing cash data through the last EOD bar.")
        quotes = quote_data.get("quotes") or {}
        rows: dict[str, dict[str, Any]] = {}
        missing: list[str] = []
        live_count = 0
        for symbol in symbols:
            meta = meta_by_symbol[symbol]
            quote = quotes.get(symbol)
            row, used = self._cash_row(meta, quote, state)
            if row is None:
                missing.append(symbol)
                continue
            rows[symbol] = row
            if used:
                live_count += 1
        if not rows:
            raise NseMcpError("No cash rows could be computed from platform history.")
        latest_date = max((r.get("date") for r in rows.values() if r.get("date")), default=None)
        now_ist = datetime.now(IST)
        fetched_at = float(quote_data.get("fetched_at") or datetime.now(timezone.utc).timestamp())
        fetched_ist = datetime.fromtimestamp(fetched_at, IST)
        quote_time_display = next(
            (q.get("timestamp_display") for q in quotes.values() if q and q.get("timestamp_display")),
            None,
        )
        market_open = _is_market_open(now_ist)
        return {
            "rows": rows,
            "missing": missing,
            "warnings": warnings,
            "history_symbols": len([s for s in symbols if state["cash_bars"].get(s)]),
            "live_symbols": live_count,
            "latest_date": latest_date or "—",
            "quote_time_display": quote_time_display,
            "fetched_at_ist": fetched_ist.strftime("%d %b %Y, %H:%M:%S IST"),
            "fetched_time_ist": fetched_ist.strftime("%H:%M:%S IST"),
            "updated_at": str(quote_data.get("updated_at") or ""),
            "market_open": market_open,
            "status_text": "Market open" if market_open else "Market closed",
            "status_class": "badge-green" if market_open else "badge-slate",
            "refresh_seconds": self.refresh_seconds,
            "stale_quotes": bool(quote_data.get("stale")),
        }

    def _load_cash_screener(self) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
        cash = self.cash_screener()
        rows = [dict(row) for row in cash["rows"].values()]
        state = self._state_now()
        return rows, cash, dict(state["nifty"])

    def cash_rows_api(self) -> dict[str, Any]:
        rows, cash, _ = self._load_cash_screener()
        return {
            "rows": {row["symbol"]: cash_row_display(row) for row in rows},
            "refresh_seconds": cash["refresh_seconds"],
            "fetched_at_ist": cash["fetched_at_ist"],
            "fetched_time_ist": cash["fetched_time_ist"],
            "quote_time_display": cash.get("quote_time_display"),
            "status_text": cash["status_text"],
            "status_class": cash["status_class"],
            "market_open": cash["market_open"],
            "warnings": cash.get("warnings") or [],
            "missing": cash.get("missing") or [],
            "stale_quotes": bool(cash.get("stale_quotes")),
            "live_symbols": cash.get("live_symbols", 0),
            "history_symbols": cash.get("history_symbols", 0),
        }

    def cash_pulse_api(self) -> dict[str, Any]:
        rows, cash, _ = self._load_cash_screener()
        cross_up = sum(1 for row in rows if row.get("signal_key") == "cross_up")
        cross_dn = sum(1 for row in rows if row.get("signal_key") == "cross_dn")
        advancers = sum(1 for row in rows if (row.get("change_1d_pct") or 0) > 0)
        decliners = sum(1 for row in rows if (row.get("change_1d_pct") or 0) < 0)
        quote_display = str(cash.get("quote_time_display") or "")
        quote_ist = quote_display.rsplit(",", 1)[-1].strip() if "," in quote_display else quote_display.strip()
        return {
            "refresh_seconds": cash["refresh_seconds"],
            "market_open": cash["market_open"],
            "status_text": cash["status_text"],
            "status_class": cash["status_class"],
            "quote_time_display": quote_display,
            "quote_time_ist": quote_ist,
            "fetched_time_ist": cash["fetched_time_ist"],
            "latest_date": cash.get("latest_date") or "",
            "live_symbols": cash.get("live_symbols", 0),
            "history_symbols": cash.get("history_symbols", 0),
            "cash_cross_up": cross_up,
            "cash_cross_dn": cross_dn,
            "advancers": advancers,
            "decliners": decliners,
            "unchanged": max(0, len(rows) - advancers - decliners),
            "warnings": cash.get("warnings") or [],
            "stale_quotes": bool(cash.get("stale_quotes")),
        }

    # ------------------------------------------------------------------ screener
    def screen(
        self,
        *,
        source: str = "futures",
        timeframe: str = "1D",
        filters: Mapping[str, Any] | None = None,
        sort: str = "symbol",
        direction: str = "asc",
        page: int = 1,
        per_page: int = 25,
    ) -> dict[str, Any]:
        params = dict(filters or {})
        params["source"] = source
        params["timeframe"] = timeframe
        filters_parsed = parse_filters(params)
        state = self._state_now()
        fallback_notice = None
        cash_meta = None
        nifty = dict(state.get("nifty") or {})
        if filters_parsed["source"] == "cash":
            try:
                cash_rows, cash_meta, nifty = self._load_cash_screener()
                rows = self.filter_rows(cash_rows, filters_parsed)
            except NseMcpError as exc:
                fallback_notice = f"Live NSE cash screener unavailable ({exc}); showing Futures EOD data instead."
                filters_parsed["source"] = "futures"
                filters_parsed["timeframe"] = "1D"
                rows = self.filter_rows(self.snapshot("1D"), filters_parsed)
                nifty = self.aggregates("1D").get("nifty") or {}
            except Exception:  # noqa: BLE001 - keep API alive like standalone fallback
                LOG.exception("RSI Cross cash screener failed")
                fallback_notice = "Live NSE cash screener unavailable; showing Futures EOD data instead."
                filters_parsed["source"] = "futures"
                filters_parsed["timeframe"] = "1D"
                rows = self.filter_rows(self.snapshot("1D"), filters_parsed)
                nifty = self.aggregates("1D").get("nifty") or {}
        else:
            rows = self.filter_rows(self.snapshot(filters_parsed["timeframe"]), filters_parsed)
        sort_key = sort if sort in SORT_COLUMNS else "symbol"
        direction_key = direction if direction in ("asc", "desc") else "asc"
        rows = self.sort_rows(rows, sort_key, direction_key)
        total = len(rows)
        per_page = max(1, min(int(per_page or 25), 500))
        pages = max(1, (total + per_page - 1) // per_page)
        page_num = min(max(1, int(page or 1)), pages)
        start = (page_num - 1) * per_page
        page_rows = rows[start : start + per_page]
        return {
            "rows": page_rows,
            "total": total,
            "page": page_num,
            "pages": pages,
            "per_page": per_page,
            "sort": sort_key,
            "direction": direction_key,
            "filters": filters_parsed,
            "source": filters_parsed["source"],
            "timeframe": filters_parsed["timeframe"],
            "nifty": nifty,
            "cash_meta": cash_meta,
            "fallback_notice": fallback_notice,
            "info": self.info(ensure=False),
        }

    def export_csv(
        self,
        *,
        source: str = "futures",
        timeframe: str = "1D",
        filters: Mapping[str, Any] | None = None,
        sort: str = "symbol",
        direction: str = "asc",
    ) -> tuple[str, str, int]:
        params = dict(filters or {})
        params["source"] = source
        params["timeframe"] = timeframe
        filters_parsed = parse_filters(params)
        if filters_parsed["source"] == "cash":
            try:
                cash_rows, _, _ = self._load_cash_screener()
                rows = self.filter_rows(cash_rows, filters_parsed)
            except Exception:  # noqa: BLE001 - mirror the page's graceful futures fallback
                filters_parsed["source"] = "futures"
                filters_parsed["timeframe"] = "1D"
                rows = self.filter_rows(self.snapshot("1D"), filters_parsed)
        else:
            rows = self.filter_rows(self.snapshot(filters_parsed["timeframe"]), filters_parsed)
        sort_key = sort if sort in SORT_COLUMNS else "symbol"
        direction_key = direction if direction in ("asc", "desc") else "asc"
        rows = self.sort_rows(rows, sort_key, direction_key)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Symbol", "Universe", "Timeframe", "Date", "Close", "Change 1D %", "Change 5D %",
            "RSI", "RSI MA", "Signal", "Trend", "Nifty Regime", "RSI Gap", "Volume", "OI",
            "OI Change %", "Bars Since Cross", "52W Position %", "Volume Change %", "RSI Change",
            "Sector", "Theme",
        ])
        for row in rows:
            writer.writerow([
                row.get("symbol"), row.get("universe"), row.get("timeframe"), row.get("date"),
                row.get("close"), _fmt_num(row.get("change_1d_pct")), _fmt_num(row.get("change_5d_pct")),
                _fmt_num(row.get("rsi")), _fmt_num(row.get("rsi_ma")), row.get("signal"),
                row.get("trend"), row.get("nifty_regime"), _fmt_num(row.get("rsi_gap")),
                _fmt_num(row.get("volume")), _fmt_num(row.get("oi")), _fmt_num(row.get("oi_change_pct")),
                _fmt_num(row.get("bars_since_cross")), _fmt_num(row.get("pos_52w")),
                _fmt_num(row.get("volume_change_pct")), _fmt_num(row.get("rsi_change")),
                row.get("sector"), row.get("theme"),
            ])
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"screener_{filters_parsed['timeframe'].lower()}_{stamp}.csv"
        return output.getvalue(), filename, len(rows)

    # ------------------------------------------------------------------ lookup/detail
    def lookup(self, query: str) -> dict[str, Any]:
        raw = str(query or "").strip()
        state = self._state_now()
        if not raw:
            return {"found": False, "query": raw}
        candidates = [raw.upper(), raw.upper().replace("&", "_"), raw.upper().replace(" ", "")]
        for candidate in candidates:
            meta = state["universe_by_symbol"].get(candidate) or state["universe_by_slug"].get(candidate)
            if meta:
                return {
                    "found": True,
                    "symbol": meta["symbol"],
                    "slug": meta["slug"],
                    "sector": meta.get("sector"),
                    "theme": meta.get("theme"),
                }
        return {"found": False, "query": raw}

    def symbol_detail(self, slug: str, timeframe: str = "1D") -> dict[str, Any] | None:
        meta = self._resolve_symbol_meta(slug)
        if meta is None:
            return None
        state = self._state_now()
        symbol = meta["symbol"]
        tf = normalize_timeframe(timeframe)
        try:
            frame = read_futures_bars(self.db_path, symbol)
        except StoreError:
            return None
        if frame is None or frame.empty:
            return None
        daily = bars_from_continuous(frame)
        if not daily:
            return None
        bars = resample_weekly(daily) if tf == "1W" else daily
        indicators = compute_indicators(bars)
        nifty = state["nifty"]
        row = build_screener_row(
            symbol=symbol,
            slug=meta["slug"],
            timeframe=tf,
            series=indicators,
            universe="F&O Stock Futures",
            sector=meta.get("sector") or "UNKNOWN",
            theme=meta.get("theme") or "",
            nifty_regime=nifty.get("regime", "Unavailable"),
            nifty_close=nifty.get("close"),
            nifty_sma200=nifty.get("sma200"),
            live_used=False,
        )
        chart_series = indicators[-120:]
        chart_payload = build_chart_payload(chart_series, tf)
        chart_legend_payload = chart_legend(chart_series, tf) if chart_series else {}
        recent_bars = [indicator_to_dict(bar) for bar in reversed(indicators[-15:])]
        crosses: list[dict[str, Any]] = []
        for bar in reversed(indicators):
            if bar.cross_up or bar.cross_dn:
                crosses.append(
                    {
                        "date": bar.date.isoformat(),
                        "close": round(bar.close, 2),
                        "rsi": round(bar.rsi, 2) if bar.rsi is not None else None,
                        "rsi_ma": round(bar.rsi_ma, 2) if bar.rsi_ma is not None else None,
                        "kind": "Crossed up" if bar.cross_up else "Crossed down",
                        "direction": "up" if bar.cross_up else "down",
                    }
                )
            if len(crosses) >= 10:
                break
        svg = build_chart_svg(
            chart_series,
            width=1040,
            height=532,
            symbol=symbol,
            timeframe=tf,
            price_label="Futures continuous (ratio back-adjusted) · INR",
        )
        return {
            "record": {
                "symbol": symbol,
                "slug": meta["slug"],
                "universe": "F&O Stock Futures",
                "sector": meta.get("sector") or "UNKNOWN",
                "theme": meta.get("theme") or "",
                "industry": meta.get("industry") or "",
            },
            "row": row,
            "timeframe": tf,
            "recent_bars": recent_bars,
            "recent_crosses": crosses,
            "chart_svg": svg,
            "chart_payload": chart_payload,
            "chart_legend": chart_legend_payload,
            "chart_count": len(chart_series),
            "bar_count": len(indicators),
        }

    # ------------------------------------------------------------------ live
    def live_quotes(self) -> dict[str, Any]:
        state = self._state_now()
        symbols = sorted(state["universe_by_symbol"])
        if not symbols:
            raise NseMcpError("RSI Cross universe is empty. Run the RSI Cross builder first.")
        return self._nse_service().live_quotes(symbols)

    def live_snapshot(self, slug: str, timeframe: str = "1D") -> dict[str, Any] | None:
        meta = self._resolve_symbol_meta(slug)
        if meta is None:
            return None
        tf = normalize_live_timeframe(timeframe)
        return self._nse_service().live_snapshot(meta["symbol"], tf)

    # ------------------------------------------------------------------ dashboard
    def dashboard(self, view: str = "daily_up", *, rows_limit: int = DASH_ROW_LIMIT) -> dict[str, Any]:
        info = self.info()
        state = self._state_now()
        daily = self.aggregates("1D")
        weekly = self.aggregates("1W")
        snapshot_daily = self.snapshot("1D")
        if view not in DASH_VIEWS:
            view = "daily_up"
        spec = DASH_VIEWS[view]
        candidates = self.filter_rows(self.snapshot(spec["timeframe"]), {"signal": spec["signal"]})
        candidates = self.sort_rows(candidates, "rsi", spec["direction"])
        view_total = len(candidates)
        signal_rows = candidates[: max(1, int(rows_limit))]
        tabs = [
            {"key": "daily_up", "label": "Crossed up", "count": daily["cross_up"]},
            {"key": "daily_down", "label": "Crossed down", "count": daily["cross_dn"]},
            {"key": "weekly_up", "label": "Weekly up", "count": weekly["cross_up"]},
            {"key": "weekly_down", "label": "Weekly down", "count": weekly["cross_dn"]},
        ]
        total_ma = daily["below_ma"] + daily["above_ma"]
        below_pct = round(daily["below_ma"] / total_ma * 100.0, 1) if total_ma else 0.0
        above_pct = round(100.0 - below_pct, 1) if total_ma else 0.0
        weekly_total_ma = weekly["below_ma"] + weekly["above_ma"]
        weekly_below_pct = round(weekly["below_ma"] / weekly_total_ma * 100.0, 1) if weekly_total_ma else 0.0
        weekly_above_pct = round(100.0 - weekly_below_pct, 1) if weekly_total_ma else 0.0
        buckets = {"oversold": 0, "low": 0, "high": 0, "overbought": 0}
        for row in snapshot_daily:
            rsi = row.get("rsi")
            if rsi is None:
                continue
            if rsi < 30:
                buckets["oversold"] += 1
            elif rsi < 50:
                buckets["low"] += 1
            elif rsi <= 70:
                buckets["high"] += 1
            else:
                buckets["overbought"] += 1
        loaded_at = info.get("loaded_at")
        loaded_ist = "not loaded"
        if loaded_at:
            try:
                parsed = datetime.fromisoformat(str(loaded_at).replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                loaded_ist = parsed.astimezone(IST).strftime("%d %b, %H:%M IST")
            except ValueError:
                loaded_ist = str(loaded_at)
        return {
            "info": info,
            "daily": daily,
            "weekly": weekly,
            "nifty": dict(state["nifty"]),
            "signal_rows": signal_rows,
            "view": view,
            "view_spec": spec,
            "view_total": view_total,
            "tabs": tabs,
            "buckets": buckets,
            "below_pct": below_pct,
            "above_pct": above_pct,
            "weekly_below_pct": weekly_below_pct,
            "weekly_above_pct": weekly_above_pct,
            "weekly_total_ma": weekly_total_ma,
            "saved_cards": [],
            "saved_total": 0,
            "loaded_ist": loaded_ist,
            "market_open": _is_market_open(datetime.now(IST)),
        }


_SERVICE_LOCK = threading.Lock()
_SERVICE: RsiCrossService | None = None


def get_rsi_cross_service() -> RsiCrossService:
    """Process-wide lazy service singleton (FastAPI dependency)."""
    global _SERVICE
    with _SERVICE_LOCK:
        if _SERVICE is None:
            _SERVICE = RsiCrossService(Path(cfg.RSI_CROSS_DB))
        return _SERVICE


def reset_rsi_cross_service() -> None:
    global _SERVICE
    with _SERVICE_LOCK:
        _SERVICE = None
