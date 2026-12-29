"""Market heat-map snapshot engine (evidence-first, EOD only).

Builds one JSON snapshot consumed by ``GET /api/heatmap`` and the Heat Map page.
Three maps share a fixed trading-session calendar and three rolling windows:

* ``1D``  = 1 session (T vs T-1; prior T-1 vs T-2)
* ``1W``  = 5 sessions (T vs T-5; prior T-5 vs T-10)
* ``1M``  = 20 sessions (T vs T-20; prior T-20 vs T-40)

Data rules (see ADR-029):
* Stock prices come from corporate-action-adjusted ``stock_history`` parquet.
* Returns are calendar-aligned; a missing endpoint makes the window ``null``
  (relisting/gap series are never bridged by row count).
* Sector price return is the compounded equal-weight mean of daily constituent
  returns (matches the existing sector rotation 1D/5D convention).
* Benchmark is the official NIFTY 50 series refreshed from NSE MCP
  ``get_index_history`` (``nifty50_daily.parquet``); no equal-weight proxy and
  no yfinance.
* ETFs are excluded. Non-ETF symbols without a platform sector stay in OTHER
  ("Others (unclassified)") and remain visible.
* Every sector tile ships its stock-level contribution decomposition so the UI
  can open "which stocks moved this heat" without recomputation; the build
  fails its internal checkpoint if contributions do not reconcile to the tile.

Output: ``data/intelligence/market_heatmap_snapshot.json`` (atomic write).
"""

from __future__ import annotations

import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger("heatmap_engine")

SCHEMA_VERSION = "heatmap-1.0"
PERIODS: tuple[tuple[str, int, str], ...] = (
    ("1D", 1, "Daily"),
    ("1W", 5, "Weekly"),
    ("1M", 20, "Monthly (20 sessions)"),
)
DEFAULT_PERIOD = "1W"
MAX_K = max(k for _, k, _ in PERIODS)
WINDOW_SESSIONS = 2 * MAX_K + 1  # 41 price dates (T-40 .. T)

UNCLASSIFIED_SECTOR = "OTHER"
UNCLASSIFIED_LABEL = "Others (unclassified)"
LIQUIDITY_TOP_N = 500

# ETF / exchange-traded commodity exclusions.  Kept in one place so the
# classification refresh and heat map use the same rule.
ETF_SYMBOL_RE = re.compile(
    r"(?:BEES$|ETF$|IETF$|^LIQUID|^GOLD1$|^SILVER1$|^GOLDIETF$|^SILVERIETF$|"
    r"^LIQUIDCASE$|^LIQUIDADD$|^LIQUIDPLUS$|^LIQUIDBETF$|^TATAGOLD$|"
    r"^HDFCSILVER$|^CPSEETF$)"
)

PRICE_DISTORTING_CA_RE = re.compile(
    r"(?:split|bonus|face value|sub-division|subdivision|rights)", re.I
)


def is_etf_symbol(symbol: str) -> bool:
    return bool(ETF_SYMBOL_RE.search(str(symbol or "").upper().strip()))


def _iso_date(value: Any) -> str | None:
    try:
        ts = pd.Timestamp(value)
        if pd.isna(ts):
            return None
        return ts.strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001
        return None


def _num(value: Any) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _r(value: float | None, digits: int = 4) -> float | None:
    v = _num(value)
    return None if v is None else round(v, digits)


def _safe_mean(series: pd.Series) -> float | None:
    s = pd.to_numeric(series, errors="coerce").dropna()
    return float(s.mean()) if len(s) else None


def _pct_change(cur: float | None, prev: float | None) -> float | None:
    if cur is None or prev is None or prev <= 0:
        return None
    return (cur / prev - 1.0) * 100.0


class HeatmapEngine:
    """Build the three-map heat-map snapshot from local governed data."""

    def __init__(
        self,
        *,
        stock_dir: Path | str | None = None,
        nifty_cache: Path | str | None = None,
        classification_file: Path | str | None = None,
        nifty_constituents_file: Path | str | None = None,
        universe_file: Path | str | None = None,
        snapshot_file: Path | str | None = None,
        external_checkpoints_file: Path | str | None = None,
    ) -> None:
        self.stock_dir = Path(stock_dir or cfg.STOCK_HISTORY_CACHE)
        self.nifty_cache = Path(nifty_cache or cfg.RSI_CROSS_NIFTY_HISTORY)
        self.classification_file = Path(
            classification_file or cfg.REFERENCE_DIR / "company_classification_v5.csv"
        )
        if not self.classification_file.exists():
            self.classification_file = cfg.REFERENCE_DIR / "company_classification_v4.csv"
        self.nifty_constituents_file = Path(
            nifty_constituents_file or cfg.INDICES_DIR / "nifty_50_constituents.csv"
        )
        self.universe_file = Path(universe_file or cfg.INTELLIGENCE_DIR / "bull_run_probability.csv")
        self.snapshot_file = Path(snapshot_file or cfg.INTELLIGENCE_DIR / "market_heatmap_snapshot.json")
        self.external_checkpoints_file = Path(
            external_checkpoints_file or cfg.INTELLIGENCE_DIR / "data_checkpoints.json"
        )
        self.checkpoints: list[dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Inputs
    # ------------------------------------------------------------------
    def _load_calendar(self) -> tuple[list[str], pd.DataFrame]:
        if not self.nifty_cache.exists():
            raise FileNotFoundError(f"Nifty 50 calendar cache missing: {self.nifty_cache}")
        if self.nifty_cache.suffix.lower() == ".parquet":
            frame = pd.read_parquet(self.nifty_cache)
        else:
            frame = pd.read_csv(self.nifty_cache)
        frame = frame.copy()
        frame["date"] = frame["date"].map(_iso_date)
        frame = frame.dropna(subset=["date"])
        frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
        frame = frame.dropna(subset=["close"]).sort_values("date").drop_duplicates("date", keep="last")
        dates = frame["date"].tolist()
        if len(dates) < WINDOW_SESSIONS:
            raise ValueError(
                f"Nifty calendar needs at least {WINDOW_SESSIONS} sessions for 1M prior comparison; got {len(dates)}"
            )
        return dates, frame.reset_index(drop=True)

    def _load_classification(self) -> dict[str, dict[str, str]]:
        if not self.classification_file.exists():
            raise FileNotFoundError(f"Classification file missing: {self.classification_file}")
        df = pd.read_csv(self.classification_file, low_memory=False)
        df.columns = [str(c).strip().upper() for c in df.columns]
        out: dict[str, dict[str, str]] = {}
        for _, row in df.iterrows():
            sym = str(row.get("SYMBOL", "")).strip().upper()
            if not sym or sym == "NAN":
                continue
            sector = str(row.get("SECTOR", "")).strip().upper()
            if not sector or sector == "NAN":
                sector = UNCLASSIFIED_SECTOR
            out[sym] = {
                "sector": sector,
                "name": str(row.get("COMPANY_NAME", "") or "").strip(),
                "industry": str(row.get("INDUSTRY_NSE", "") or "").strip(),
                "source": str(row.get("SOURCE", "") or "").strip(),
            }
        return out

    def _load_nifty_constituents(self) -> list[str]:
        if not self.nifty_constituents_file.exists():
            return []
        df = pd.read_csv(self.nifty_constituents_file, low_memory=False)
        col = next((c for c in ("symbol", "SYMBOL", "Symbol") if c in df.columns), None)
        if not col:
            return []
        return [
            s for s in (str(v).strip().upper() for v in df[col].dropna())
            if s and s != "NAN"
        ]

    def _universe_candidates(self, classification: dict[str, dict[str, str]], nifty50: list[str]) -> set[str]:
        symbols: set[str] = set()
        if self.universe_file.exists():
            try:
                df = pd.read_csv(self.universe_file, usecols=["symbol"])
                symbols.update(str(v).strip().upper() for v in df["symbol"].dropna())
            except Exception as exc:  # noqa: BLE001
                logger.warning("Could not read universe file %s: %s", self.universe_file, exc)
        symbols.update(classification.keys())
        symbols.update(nifty50)
        return {s for s in symbols if s and s != "NAN"}

    def _load_universe(self, classification: dict[str, dict[str, str]], nifty50: list[str]) -> list[str]:
        return sorted(s for s in self._universe_candidates(classification, nifty50) if not is_etf_symbol(s))

    def _latest_eq_symbols(self) -> set[str]:
        """Symbols that traded in the latest raw NSE EQ bhavcopy session.

        Classification includes SME/other-series names (series SM/ST) that never
        appear in the NSE EQ archive and therefore cannot have EQ history.
        Those are reported separately instead of failing history coverage.
        """
        try:
            base = Path(cfg.NSE_EQUITY_BHAVCOPY_DIR)
            if not base.exists():
                return set()
            year_dirs = sorted(p for p in base.iterdir() if p.is_dir())
            for year_dir in reversed(year_dirs):
                csvs = sorted(year_dir.glob("bhavcopy_*.csv"))
                if not csvs:
                    continue
                df = pd.read_csv(csvs[-1], usecols=["SYMBOL"])
                return {
                    str(v).strip().upper() for v in df["SYMBOL"].dropna()
                    if str(v).strip()
                }
        except Exception as exc:  # noqa: BLE001
            logger.debug("Could not read latest raw bhavcopy universe: %s", exc)
        return set()

    def _load_stock(self, symbol: str, window_dates: list[str]) -> dict[str, Any] | None:
        path = self.stock_dir / f"{symbol}.parquet"
        if not path.exists():
            return None
        try:
            df = pd.read_parquet(path)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Could not read %s: %s", path, exc)
            return None
        if df.empty or "date" not in df.columns or "close" not in df.columns:
            return None
        df = df.copy()
        df["date"] = df["date"].map(_iso_date)
        df["close"] = pd.to_numeric(df["close"], errors="coerce")
        df = df.dropna(subset=["date", "close"])
        df = df[df["date"].isin(set(window_dates))].sort_values("date").drop_duplicates("date", keep="last")
        if df.empty:
            return None
        for col in ("open", "high", "low", "volume"):
            if col not in df.columns:
                df[col] = np.nan
            df[col] = pd.to_numeric(df[col], errors="coerce")
        if "ca_info" not in df.columns:
            df["ca_info"] = ""
        df["ca_info"] = df["ca_info"].fillna("").astype(str)
        # Traded value for tile sizing/weighting: close x volume in rupees.
        # Adjusted history also carries `turnover` (lakhs) from raw bhavcopy,
        # but close x volume keeps a single consistent unit across all years.
        df["tv"] = df["close"] * df["volume"].fillna(0.0)
        span = (df["high"] - df["low"]).replace(0, np.nan)
        mfm = ((df["close"] - df["low"]) - (df["high"] - df["close"])) / span
        df["mfm"] = mfm.fillna(0.0).clip(-1.0, 1.0)
        df["mfm_tv"] = df["mfm"] * df["tv"]
        return df

    # ------------------------------------------------------------------
    # Sector math
    # ------------------------------------------------------------------
    @staticmethod
    def _sector_return_and_contrib(
        daily_ret: pd.DataFrame,
        cols: list[str],
        window_dates: list[str],
    ) -> tuple[float | None, dict[str, float], int]:
        """Compounded equal-weight sector return + exact stock contributions."""
        if not cols:
            return None, {}, 0
        sub = daily_ret.reindex(index=window_dates, columns=cols)
        valid_counts = sub.notna().sum(axis=1)
        usable = int(sub.notna().any(axis=0).sum())
        if usable == 0 or valid_counts.sum() == 0:
            return None, {c: 0.0 for c in cols}, 0
        mean_d = sub.mean(axis=1, skipna=True)
        gross = (1.0 + mean_d.fillna(0.0) / 100.0).to_numpy(dtype=float)
        # Day with no usable constituents is neutral (factor 1.0).
        gross = np.where(valid_counts.to_numpy() > 0, gross, 1.0)
        suffix = np.ones(len(gross), dtype=float)
        for i in range(len(gross) - 2, -1, -1):
            suffix[i] = suffix[i + 1] * gross[i + 1]
        sector_return = (float(np.prod(gross)) - 1.0) * 100.0
        contrib: dict[str, float] = {}
        n = valid_counts.to_numpy(dtype=float)
        for c in cols:
            vals = sub[c].to_numpy(dtype=float)
            mask = np.isfinite(vals) & (n > 0)
            if not mask.any():
                contrib[c] = 0.0
                continue
            # Each day's equal-weight contribution scaled by the remaining
            # days' gross return so contributions telescope to sector return.
            contrib[c] = float(np.nansum(vals[mask] / 100.0 / n[mask] * suffix[mask]) * 100.0)
        return sector_return, contrib, usable

    # ------------------------------------------------------------------
    # Checkpoints
    # ------------------------------------------------------------------
    def _checkpoint(self, cid: str, status: str, message: str, details: dict[str, Any] | None = None) -> None:
        self.checkpoints.append({
            "id": cid,
            "status": status,
            "message": message,
            "details": details or {},
        })

    def _nifty_meta(self) -> dict[str, Any]:
        meta_path = self.nifty_cache.with_name(self.nifty_cache.stem + ".meta.json")
        if not meta_path.exists():
            return {}
        try:
            payload = json.loads(meta_path.read_text(encoding="utf-8"))
            return payload if isinstance(payload, dict) else {}
        except Exception:  # noqa: BLE001
            return {}

    def _load_external_checkpoints(self) -> list[dict[str, Any]]:
        if not self.external_checkpoints_file.exists():
            return []
        try:
            payload = json.loads(self.external_checkpoints_file.read_text(encoding="utf-8"))
            checks = payload.get("checkpoints") if isinstance(payload, dict) else payload
            return [c for c in (checks or []) if isinstance(c, dict) and c.get("id")]
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not read external checkpoints: %s", exc)
            return []

    # ------------------------------------------------------------------
    # Build
    # ------------------------------------------------------------------
    def build(self) -> dict[str, Any]:
        self.checkpoints = []
        all_dates, nifty_frame = self._load_calendar()
        window_dates = all_dates[-WINDOW_SESSIONS:]
        t0 = all_dates[-1]
        nifty_close = {
            str(r["date"]): float(r["close"]) for _, r in nifty_frame.iterrows()
        }
        nifty_meta = self._nifty_meta()

        classification = self._load_classification()
        nifty50 = [s for s in self._load_nifty_constituents() if not is_etf_symbol(s)]
        candidates = self._universe_candidates(classification, nifty50)
        universe = sorted(s for s in candidates if not is_etf_symbol(s))
        etf_excluded_count = sum(1 for s in candidates if is_etf_symbol(s))
        universe_set = set(universe)
        eq_traded = self._latest_eq_symbols()

        # Per-symbol recent frames (all non-ETF universe + Nifty 50 members).
        frames: dict[str, pd.DataFrame] = {}
        missing_files: list[str] = []
        outside_eq_universe: list[str] = []
        for sym in sorted(universe_set | set(nifty50)):
            df = self._load_stock(sym, window_dates)
            if df is None:
                if eq_traded and sym not in eq_traded:
                    outside_eq_universe.append(sym)
                else:
                    missing_files.append(sym)
            else:
                frames[sym] = df
        loaded_symbols = [s for s in universe if s in frames]

        # Matrices on the fixed session calendar.
        close_cols = {s: df.set_index("date")["close"] for s, df in frames.items()}
        prices = pd.DataFrame(close_cols).reindex(window_dates)
        tv = pd.DataFrame({s: df.set_index("date")["tv"] for s, df in frames.items()}).reindex(window_dates)
        mfm_tv = pd.DataFrame({s: df.set_index("date")["mfm_tv"] for s, df in frames.items()}).reindex(window_dates)
        ca_by_symbol: dict[str, set[str]] = {}
        for s, df in frames.items():
            bad = df.loc[df["ca_info"].str.contains(PRICE_DISTORTING_CA_RE, na=False), "date"]
            ca_by_symbol[s] = set(bad.tolist())
        any_ca_by_symbol: dict[str, set[str]] = {
            s: set(df.loc[df["ca_info"].str.len() > 1, "date"].tolist()) for s, df in frames.items()
        }

        # Daily simple returns aligned to return_dates = window_dates[1:].
        return_dates = window_dates[1:]
        # Daily simple returns in percent (same unit as stock endpoint returns).
        daily_ret = prices.pct_change(fill_method=None).iloc[1:] * 100.0
        # Replace inf (zero/negative previous close) with NaN.
        daily_ret = daily_ret.replace([np.inf, -np.inf], np.nan)

        def endpoint_return(sym: str, k: int) -> tuple[float | None, float | None, list[str]]:
            flags: list[str] = []
            if sym not in prices.columns:
                return None, None, ["missing_history"]
            cur_d, mid_d, start_d = window_dates[-1], window_dates[-1 - k], window_dates[-1 - 2 * k]
            c_cur, c_mid, c_start = (
                _num(prices.at[cur_d, sym]) if cur_d in prices.index else None,
                _num(prices.at[mid_d, sym]) if mid_d in prices.index else None,
                _num(prices.at[start_d, sym]) if start_d in prices.index else None,
            )
            cur = _pct_change(c_cur, c_mid)
            prior = _pct_change(c_mid, c_start)
            if cur is None:
                flags.append("n/a_current")
            if prior is None:
                flags.append("n/a_prior")
            # Gap/relisting: any missing session inside either window period.
            needed = window_dates[-1 - 2 * k:]
            present = set(frames[sym]["date"]) if sym in frames else set()
            if any(d not in present for d in needed) and "n/a_prior" not in flags:
                flags.append("partial_history")
            if any(d in ca_by_symbol.get(sym, set()) for d in needed):
                flags.append("corporate_action_in_window")
            return cur, prior, flags

        def stock_metrics(sym: str, k: int) -> dict[str, Any]:
            cur, prior, flags = endpoint_return(sym, k)
            delta = (cur - prior) if (cur is not None and prior is not None) else None
            # 20D average traded value (liquidity sizing, stable across periods)
            tv20 = _safe_mean(tv[sym].iloc[-20:]) if sym in tv.columns else None
            cur_dates = window_dates[-k:]
            prev_dates = window_dates[-2 * k:-k]
            cmf_cur = _cmf(sym, cur_dates)
            cmf_prior = _cmf(sym, prev_dates)
            return {
                "return_pct": _r(cur, 3),
                "prior_return_pct": _r(prior, 3),
                "delta_pp": _r(delta, 3),
                "tv20_cr": _r((tv20 or 0.0) / 1e7, 2) if tv20 is not None else None,
                "cmf_cur": _r(cmf_cur, 4),
                "cmf_prior": _r(cmf_prior, 4),
                "cmf_delta_pp": _r((cmf_cur - cmf_prior) * 100.0 if cmf_cur is not None and cmf_prior is not None else None, 3),
                "flags": flags,
            }

        def _cmf(sym: str, dates: list[str]) -> float | None:
            if sym not in tv.columns:
                return None
            denom = float(tv.reindex(dates)[sym].fillna(0.0).sum())
            if denom <= 0:
                return None
            numer = float(mfm_tv.reindex(dates)[sym].fillna(0.0).sum())
            return numer / denom

        # Benchmark returns (official NIFTY 50 closes, simple close-to-close).
        benchmark: dict[str, Any] = {
            "name": "NIFTY 50",
            "source": nifty_meta.get("source") or "cache",
            "fetched_at_utc": nifty_meta.get("fetched_at_utc"),
            "as_of": t0,
            "close": _r(nifty_close.get(t0), 2),
            "returns": {},
        }
        for code, k, _ in PERIODS:
            cur_d, mid_d, start_d = window_dates[-1], window_dates[-1 - k], window_dates[-1 - 2 * k]
            cur = _pct_change(nifty_close.get(cur_d), nifty_close.get(mid_d))
            prior = _pct_change(nifty_close.get(mid_d), nifty_close.get(start_d))
            benchmark["returns"][code] = {
                "current_pct": _r(cur, 3),
                "prior_pct": _r(prior, 3),
                "delta_pp": _r(cur - prior, 3) if cur is not None and prior is not None else None,
                "current_window": {"start": mid_d, "end": cur_d},
                "prior_window": {"start": start_d, "end": mid_d},
            }
        calendar_windows = {}
        for code, k, label in PERIODS:
            calendar_windows[code] = {
                "label": label,
                "sessions": k,
                "current_window": {"start": window_dates[-1 - k], "end": window_dates[-1]},
                "prior_window": {"start": window_dates[-1 - 2 * k], "end": window_dates[-1 - k]},
            }

        # Classification coverage (loaded universe only; ETF excluded).
        mapped_syms = [s for s in loaded_symbols if classification.get(s, {}).get("sector") not in (None, "", UNCLASSIFIED_SECTOR)]
        others_syms = [s for s in loaded_symbols if s not in set(mapped_syms)]
        # Sector symbols include all loaded non-ETF symbols; unclassified -> OTHER.
        sector_groups: dict[str, list[str]] = {}
        for sym in loaded_symbols:
            sector = classification.get(sym, {}).get("sector") or UNCLASSIFIED_SECTOR
            if sector == UNCLASSIFIED_SECTOR:
                sector_groups.setdefault(UNCLASSIFIED_SECTOR, []).append(sym)
            else:
                sector_groups.setdefault(sector, []).append(sym)
        # Nifty50 members without a classification still belong to OTHER for sector map.
        for sym in nifty50:
            if sym in frames and sym not in loaded_symbols:
                sector = classification.get(sym, {}).get("sector") or UNCLASSIFIED_SECTOR
                sector_groups.setdefault(sector, []).append(sym)
                if sector == UNCLASSIFIED_SECTOR:
                    others_syms.append(sym)

        sector_order = sorted(s for s in sector_groups if s != UNCLASSIFIED_SECTOR)
        if UNCLASSIFIED_SECTOR in sector_groups:
            sector_order.append(UNCLASSIFIED_SECTOR)

        # --- Stock tiles (all periods) ---
        stock_periods: dict[str, dict[str, Any]] = {}
        stock_tile_by_period: dict[str, dict[str, dict[str, Any]]] = {}
        for code, k, _ in PERIODS:
            tiles = []
            by_sym: dict[str, dict[str, Any]] = {}
            for sym in loaded_symbols:
                info = classification.get(sym, {})
                sector = info.get("sector") or UNCLASSIFIED_SECTOR
                m = stock_metrics(sym, k)
                tile = {
                    "symbol": sym,
                    "name": info.get("name") or sym,
                    "sector": sector,
                    "sector_label": UNCLASSIFIED_LABEL if sector == UNCLASSIFIED_SECTOR else sector.replace("_", " ").title(),
                    "is_unclassified": sector == UNCLASSIFIED_SECTOR,
                    **m,
                }
                tiles.append(tile)
                by_sym[sym] = tile
            stock_tile_by_period[code] = by_sym
            tiles.sort(key=lambda x: (x["tv20_cr"] is None, -(x["tv20_cr"] or 0.0), x["symbol"]))
            stock_periods[code] = {
                "tiles": tiles,
                "liquidity_top_n": LIQUIDITY_TOP_N,
                "universe": len(tiles),
                "top_liquid": [t["symbol"] for t in tiles[:LIQUIDITY_TOP_N]],
            }

        # --- Sector tiles + stock evidence per period ---
        sector_periods: dict[str, dict[str, Any]] = {}
        contribution_errors: list[dict[str, Any]] = []
        for code, k, _ in PERIODS:
            cur_ret_dates = return_dates[-k:]
            prev_ret_dates = return_dates[-2 * k:-k]
            cur_tv_dates = window_dates[-k:]
            prev_tv_dates = window_dates[-2 * k:-k]
            bench = benchmark["returns"][code]
            bench_cur = bench.get("current_pct")
            bench_prior = bench.get("prior_pct")

            # Market turnover shares per stock (for exact delta decomposition).
            stock_tv_cur = tv.reindex(cur_tv_dates).mean(axis=0, skipna=True)
            stock_tv_prev = tv.reindex(prev_tv_dates).mean(axis=0, skipna=True)
            mkt_cur = float(stock_tv_cur.sum(skipna=True))
            mkt_prev = float(stock_tv_prev.sum(skipna=True))

            sec_tiles: list[dict[str, Any]] = []
            evidence: dict[str, dict[str, Any]] = {}
            for sector in sector_order:
                cols = sector_groups.get(sector, [])
                ret_cur, contrib_cur, usable_cur = self._sector_return_and_contrib(daily_ret, cols, cur_ret_dates)
                ret_prev, contrib_prev, usable_prev = self._sector_return_and_contrib(daily_ret, cols, prev_ret_dates)
                delta_pp = (ret_cur - ret_prev) if ret_cur is not None and ret_prev is not None else None
                rel_cur = (ret_cur - bench_cur) if ret_cur is not None and bench_cur is not None else None
                rel_prev = (ret_prev - bench_prior) if ret_prev is not None and bench_prior is not None else None

                sec_tv_cur = float(stock_tv_cur.reindex(cols).sum(skipna=True))
                sec_tv_prev = float(stock_tv_prev.reindex(cols).sum(skipna=True))
                share_cur = (sec_tv_cur / mkt_cur * 100.0) if mkt_cur > 0 else None
                share_prev = (sec_tv_prev / mkt_prev * 100.0) if mkt_prev > 0 else None
                share_delta = (share_cur - share_prev) if share_cur is not None and share_prev is not None else None

                cmf_num_cur = float(mfm_tv.reindex(cur_tv_dates)[cols].sum().sum(skipna=True))
                cmf_den_cur = float(tv.reindex(cur_tv_dates)[cols].sum().sum(skipna=True))
                cmf_num_prev = float(mfm_tv.reindex(prev_tv_dates)[cols].sum().sum(skipna=True))
                cmf_den_prev = float(tv.reindex(prev_tv_dates)[cols].sum().sum(skipna=True))
                cmf_cur = cmf_num_cur / cmf_den_cur if cmf_den_cur > 0 else None
                cmf_prev = cmf_num_prev / cmf_den_prev if cmf_den_prev > 0 else None
                cmf_delta_pp = (cmf_cur - cmf_prev) * 100.0 if cmf_cur is not None and cmf_prev is not None else None

                # Stock-level evidence rows with exact contributions.
                rows: list[dict[str, Any]] = []
                for sym in cols:
                    info = classification.get(sym, {})
                    m = stock_metrics(sym, k)
                    tv_cur_s = _num(stock_tv_cur.get(sym))
                    tv_prev_s = _num(stock_tv_prev.get(sym))
                    s_share_cur = (tv_cur_s / mkt_cur * 100.0) if (tv_cur_s is not None and mkt_cur > 0) else None
                    s_share_prev = (tv_prev_s / mkt_prev * 100.0) if (tv_prev_s is not None and mkt_prev > 0) else None
                    if s_share_cur is not None or s_share_prev is not None:
                        # A name with no prior-window traded value contributes its
                        # entire current share as a positive delta (and vice versa).
                        s_tv_delta_contrib = (s_share_cur or 0.0) - (s_share_prev or 0.0)
                    else:
                        s_tv_delta_contrib = None
                    num_cur_s = float(mfm_tv.reindex(cur_tv_dates)[sym].sum()) if sym in mfm_tv.columns else 0.0
                    num_prev_s = float(mfm_tv.reindex(prev_tv_dates)[sym].sum()) if sym in mfm_tv.columns else 0.0
                    cmf_c_contrib = (num_cur_s / cmf_den_cur * 100.0) if cmf_den_cur > 0 else None
                    cmf_p_contrib = (num_prev_s / cmf_den_prev * 100.0) if cmf_den_prev > 0 else None
                    cmf_delta_contrib = (
                        (cmf_c_contrib - cmf_p_contrib) if cmf_c_contrib is not None and cmf_p_contrib is not None else None
                    )
                    rows.append({
                        "symbol": sym,
                        "name": info.get("name") or sym,
                        "sector": sector,
                        "return_pct": m["return_pct"],
                        "prior_return_pct": m["prior_return_pct"],
                        "delta_pp": m["delta_pp"],
                        "return_contribution_pp": _r(contrib_cur.get(sym, 0.0), 6),
                        "prior_return_contribution_pp": _r(contrib_prev.get(sym, 0.0), 6),
                        "tv20_cr": m["tv20_cr"],
                        "tv_cr": _r((tv_cur_s or 0.0) / 1e7, 2) if tv_cur_s is not None else None,
                        "turnover_share_pct": _r(s_share_cur, 5),
                        "turnover_share_delta_pp": _r(s_tv_delta_contrib, 6),
                        "cmf_cur": m["cmf_cur"],
                        "cmf_prior": m["cmf_prior"],
                        "cmf_delta_pp": m["cmf_delta_pp"],
                        "cmf_contribution_pp": _r(cmf_delta_contrib, 6),
                        "flags": m["flags"],
                    })
                rows.sort(key=lambda x: (x["return_contribution_pp"] is None, -(x["return_contribution_pp"] or 0.0), x["symbol"]))

                # Reconcile contributions to the tile metric.
                def _sum(key: str) -> float:
                    return float(sum((r[key] or 0.0) for r in rows))

                if ret_cur is not None:
                    err = abs(_sum("return_contribution_pp") - ret_cur)
                    if err > 0.02:
                        contribution_errors.append({"sector": sector, "metric": "return", "period": code, "error": round(err, 4)})
                if share_delta is not None:
                    err = abs(_sum("turnover_share_delta_pp") - share_delta)
                    if err > 0.02:
                        contribution_errors.append({"sector": sector, "metric": "turnover_share", "period": code, "error": round(err, 4)})
                if cmf_delta_pp is not None:
                    err = abs(_sum("cmf_contribution_pp") - cmf_delta_pp)
                    if err > 0.02:
                        contribution_errors.append({"sector": sector, "metric": "cmf", "period": code, "error": round(err, 4)})

                tile = {
                    "sector": sector,
                    "label": UNCLASSIFIED_LABEL if sector == UNCLASSIFIED_SECTOR else sector.replace("_", " ").title(),
                    "is_unclassified": sector == UNCLASSIFIED_SECTOR,
                    "return_pct": _r(ret_cur, 3),
                    "prior_return_pct": _r(ret_prev, 3),
                    "delta_pp": _r(delta_pp, 3),
                    "relative_return_pct": _r(rel_cur, 3),
                    "prior_relative_return_pct": _r(rel_prev, 3),
                    "turnover_cr": _r(sec_tv_cur / 1e7, 2) if sec_tv_cur else 0.0,
                    "turnover_share_pct": _r(share_cur, 3),
                    "prior_turnover_share_pct": _r(share_prev, 3),
                    "turnover_share_delta_pp": _r(share_delta, 3),
                    "cmf_cur": _r(cmf_cur, 4),
                    "cmf_prior": _r(cmf_prev, 4),
                    "cmf_delta_pp": _r(cmf_delta_pp, 3),
                    "constituents": len(cols),
                    "usable_current": usable_cur,
                    "usable_prior": usable_prev,
                }
                sec_tiles.append(tile)
                evidence[sector] = {"metric_definitions": {
                    "return": "contribution to compounded equal-weight sector return (pct points)",
                    "turnover": "contribution to sector turnover-share change (pp)",
                    "cmf": "contribution to sector CMF change (pp); price-volume proxy, not institutional flow",
                }, "rows": rows}
            sec_tiles.sort(key=lambda x: (x["is_unclassified"], -(x["return_pct"] if x["return_pct"] is not None else -1e9), x["sector"]))
            sector_periods[code] = {
                "tiles": sec_tiles,
                "evidence": evidence,
                "market_turnover_cr": _r(mkt_cur / 1e7, 2),
                "market_turnover_prior_cr": _r(mkt_prev / 1e7, 2),
            }

        # --- NIFTY 50 map ---
        nifty_periods: dict[str, dict[str, Any]] = {}
        for code, k, _ in PERIODS:
            bench = benchmark["returns"][code]
            rows = []
            for sym in nifty50:
                if sym not in frames:
                    continue
                m = stock_metrics(sym, k)
                rows.append({"symbol": sym, "name": classification.get(sym, {}).get("name") or sym,
                             "sector": classification.get(sym, {}).get("sector") or UNCLASSIFIED_SECTOR, **m})
            tv_sum = sum((r["tv20_cr"] or 0.0) for r in rows) or 0.0
            for r in rows:
                w = (r["tv20_cr"] or 0.0) / tv_sum if tv_sum > 0 else 0.0
                r["weight_proxy_pct"] = _r(w * 100.0, 3)
                r["impact_contribution_pp"] = _r((r["return_pct"] or 0.0) * w, 4) if r["return_pct"] is not None else None
                r["impact_prior_pp"] = _r((r["prior_return_pct"] or 0.0) * w, 4) if r["prior_return_pct"] is not None else None
            rows.sort(key=lambda x: (x["impact_contribution_pp"] is None, -(x["impact_contribution_pp"] or 0.0), x["symbol"]))
            nifty_periods[code] = {
                "index": {
                    "name": "NIFTY 50",
                    "close": benchmark.get("close"),
                    "return_pct": bench.get("current_pct"),
                    "prior_return_pct": bench.get("prior_pct"),
                    "delta_pp": bench.get("delta_pp"),
                    "source": benchmark.get("source"),
                    "contribution_note": "Impact proxy = stock return x 20D traded-value weight (official free-float weights are not available via NSE MCP/nselib).",
                },
                "tiles": rows,
                "constituents_source": str(self.nifty_constituents_file.name),
                "universe": len(rows),
            }

        # --- Checkpoints ---
        self._checkpoint(
            "calendar_alignment", "PASS",
            f"Trading calendar aligned to {t0}; 1M prior uses T-40.",
            {"as_of": t0, "window_sessions": WINDOW_SESSIONS, "calendar_size": len(all_dates)},
        )
        meta_source = (nifty_meta.get("source") or "").lower()
        if meta_source in {"nse_mcp", "nselib", "provider"} and nifty_meta.get("as_of") == t0:
            self._checkpoint(
                "nifty50_benchmark", "PASS",
                f"NIFTY 50 benchmark from official {meta_source} history as of {t0}.",
                {"source": meta_source, "as_of": t0, "close": benchmark["close"]},
            )
        else:
            self._checkpoint(
                "nifty50_benchmark", "WARN",
                "NIFTY 50 cache has no official-source provenance matching the heat-map session; refresh via NSE MCP.",
                {"source": meta_source or "unknown", "meta_as_of": nifty_meta.get("as_of"), "as_of": t0},
            )

        cls_source = self.classification_file.name
        if "v5" in cls_source:
            self._checkpoint("classification_coverage", "PASS",
                             f"Classification source {cls_source}: {len(mapped_syms)} mapped, {len(others_syms)} in Others (unclassified).",
                             {"source": cls_source, "mapped": len(mapped_syms), "others": len(others_syms), "etf_excluded": etf_excluded_count})
        else:
            self._checkpoint("classification_coverage", "WARN",
                             f"Classification source {cls_source} predates NSE-industry enrichment; {len(others_syms)} symbols in Others.",
                             {"source": cls_source, "mapped": len(mapped_syms), "others": len(others_syms)})
        if missing_files:
            self._checkpoint("history_coverage", "WARN",
                             f"{len(missing_files)} NSE EQ-tradable symbols have no usable recent price history.",
                             {
                                 "missing": missing_files[:25],
                                 "missing_count": len(missing_files),
                                 "outside_eq_universe_count": len(outside_eq_universe),
                                 "etf_excluded": etf_excluded_count,
                             })
        else:
            outside_note = (
                f"; {len(outside_eq_universe)} non-EQ/SME or inactive symbols excluded"
                if outside_eq_universe else ""
            )
            self._checkpoint("history_coverage", "PASS",
                             f"All NSE EQ-tradable universe symbols loaded ({len(loaded_symbols)}){outside_note}.",
                             {
                                 "universe_loaded": len(loaded_symbols),
                                 "outside_eq_universe_count": len(outside_eq_universe),
                                 "outside_eq_universe_sample": outside_eq_universe[:25],
                                 "etf_excluded": etf_excluded_count,
                             })
        if not nifty50:
            self._checkpoint("nifty50_constituents", "FAIL",
                             "NIFTY 50 constituent list is empty or missing; NIFTY 50 map cannot be plotted.",
                             {"file": str(self.nifty_constituents_file)})
        else:
            self._checkpoint("nifty50_constituents", "PASS",
                             f"NIFTY 50 constituent list loaded with {len(nifty50)} symbols.",
                             {"file": str(self.nifty_constituents_file.name), "count": len(nifty50)})
        if contribution_errors:
            self._checkpoint("contribution_reconciliation", "FAIL",
                             "Stock contribution rows do not reconcile to sector tile values.",
                             {"errors": contribution_errors[:25]})
        else:
            self._checkpoint("contribution_reconciliation", "PASS",
                             "Stock contributions reconcile to sector return, turnover-share delta and CMF delta for every sector/period.")

        # Merge external checkpoints (bulk/block NSE parity, delivery, FPI, etc.).
        external = self._load_external_checkpoints()
        for chk in external:
            chk = dict(chk)
            chk["source"] = chk.get("source") or "external_checkpoint"
            self.checkpoints.append(chk)

        snapshot = {
            "schema_version": SCHEMA_VERSION,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "as_of": t0,
            "default_period": DEFAULT_PERIOD,
            "periods": [{"code": code, "sessions": k, "label": label} for code, k, label in PERIODS],
            "calendar": {"source": "official NIFTY 50 cache", "window_sessions": WINDOW_SESSIONS, "windows": calendar_windows},
            "benchmark": benchmark,
            "classification": {
                "source": cls_source,
                "mapped_symbols": len(mapped_syms),
                "others_symbols": len(others_syms),
                "etf_excluded": etf_excluded_count,
                "others_label": UNCLASSIFIED_LABEL,
            },
            "checkpoints": self.checkpoints,
            "maps": {
                "stocks": {"method": "adjusted stock history; calendar-aligned returns; traded value = close x volume (20D avg for sizing)", "periods": stock_periods},
                "sectors": {"method": "compounded equal-weight sector return; turnover share of non-ETF universe; CMF directional turnover proxy", "periods": sector_periods},
                "nifty50": {"method": "current NIFTY 50 constituents; index return from official NSE MCP history; traded-value impact proxy", "periods": nifty_periods},
            },
        }
        return snapshot

    def run(self) -> bool:
        try:
            snapshot = self.build()
        except Exception as exc:  # noqa: BLE001
            logger.error("[Heatmap] build failed: %s", exc)
            raise
        self.snapshot_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.snapshot_file.with_suffix(self.snapshot_file.suffix + ".tmp")
        tmp.write_text(json.dumps(snapshot, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        tmp.replace(self.snapshot_file)
        n_sectors = len(snapshot["maps"]["sectors"]["periods"].get(DEFAULT_PERIOD, {}).get("tiles", []))
        n_stocks = snapshot["maps"]["stocks"]["periods"].get(DEFAULT_PERIOD, {}).get("universe", 0)
        n_nifty = snapshot["maps"]["nifty50"]["periods"].get(DEFAULT_PERIOD, {}).get("universe", 0)
        failed = [c["id"] for c in snapshot["checkpoints"] if c.get("status") == "FAIL"]
        logger.info("[Heatmap] snapshot written: %s (as_of=%s stocks=%d sectors=%d nifty50=%d failed_checks=%s)",
                    self.snapshot_file, snapshot["as_of"], n_stocks, n_sectors, n_nifty, failed or "none")
        return True


def main() -> int:
    engine = HeatmapEngine()
    engine.run()
    snap = json.loads(engine.snapshot_file.read_text(encoding="utf-8"))
    print("=" * 66)
    print("MARKET HEATMAP SNAPSHOT")
    print("=" * 66)
    print(f"as_of       : {snap['as_of']}")
    print(f"generated   : {snap['generated_at_utc']}")
    print(f"benchmark   : {snap['benchmark']['name']} close={snap['benchmark']['close']} source={snap['benchmark']['source']}")
    for code in [p["code"] for p in snap["periods"]]:
        sec = snap["maps"]["sectors"]["periods"][code]["tiles"]
        st = snap["maps"]["stocks"]["periods"][code]
        nf = snap["maps"]["nifty50"]["periods"][code]
        print(f"  {code:2s}: stocks={st['universe']} sectors={len(sec)} nifty50={nf['universe']} index={nf['index']['return_pct']}%")
    for c in snap["checkpoints"]:
        print(f"  [{c['status']}] {c['id']}: {c['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
