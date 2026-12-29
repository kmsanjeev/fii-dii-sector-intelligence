"""
Valuation Engine -- Phase 15B / Phase 1 rebuild (FIX-07, FIX-10, FIX-11, FIX-12)
Computes P/E, P/B, true ROE, net margin and valuation scores from financial
results + current price data + extended balance-sheet aggregates.

Reads:
  data/NSE/results/quarterly_results.csv   <- canonical quarterly results
  data/NSE/results/extended_financials.csv <- equity, book value, ROCE/OPM
  data/intelligence/bull_run_probability.csv <- sector
  data/NSE/nsecache/stock_history/<SYMBOL>.parquet|csv <- latest close/date

Output: data/NSE/results/valuation_scores.csv

Guardrails:
  - Contiguous last-4-quarter TTM only; fail closed on gaps (no annualizing partial TTM).
  - ROE = TTM attributable PAT / latest total equity (NOT net margin); net margin is separate.
  - Bonus/split actions after period end adjust EPS and shares to the current basis.
  - NaN/missing scoring inputs default to neutral 50 (no truthiness bug).
  - Atomic writes; no empty DataFrame writes; never fillna(0) on ratios.
"""

import json
import math
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger
from engines.common.progress import progress
from engines.common.run_progress import emit_progress
from engines.fundamentals.ca_adjust import cumulative_factor

logger = get_logger(__name__)

RESULTS_PATH  = cfg.NSE_DIR / "results" / "quarterly_results.csv"
EXTENDED_PATH = cfg.NSE_DIR / "results" / "extended_financials.csv"
SCORES_PATH   = cfg.NSE_DIR / "results" / "valuation_scores.csv"
BULL_RUN_PATH = cfg.INTELLIGENCE_DIR / "bull_run_probability.csv"
STOCK_CACHE   = cfg.STOCK_HISTORY_CACHE

SCORE_CLIP_LOW  = 0.0
SCORE_CLIP_HIGH = 100.0

# Checkpoint + parallel execution settings
CHECKPOINT_PATH = _ROOT / "data" / "cache" / "valuation_engine_checkpoint.json"
CHECKPOINT_VERSION = 1
CHECKPOINT_TTL_S = 24 * 3600
CHECKPOINT_SAVE_EVERY = 25
CHECKPOINT_SAVE_SECONDS = 5.0
PRICE_WORKERS = min(12, max(8, (os.cpu_count() or 4) * 2))
TTM_WORKERS = min(8, max(2, os.cpu_count() or 4))
TTM_CHUNK_SIZE = 200


def _json_value(value):
    if value is None:
        return None
    if isinstance(value, (bool, str)):
        return value
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (int, float, np.floating)):
        out = float(value)
        return out if math.isfinite(out) else None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    try:
        if pd.isna(value):
            return None
    except Exception:
        pass
    return str(value)


def _clean_row(row: dict) -> dict:
    return {str(k): _json_value(v) for k, v in (row or {}).items()}


def _input_fingerprint() -> dict:
    files = {
        "results": RESULTS_PATH,
        "extended": EXTENDED_PATH,
        "corporate_actions": cfg.NSE_DIR / "equity_master" / "nse_corporate_actions_derived.csv",
    }
    out = {}
    for key, path in files.items():
        try:
            st = path.stat()
            out[key] = [st.st_mtime_ns, st.st_size]
        except OSError:
            out[key] = None
    return out


def _load_checkpoint(fingerprint: dict) -> Optional[dict]:
    if not CHECKPOINT_PATH.exists():
        return None
    try:
        data = json.loads(CHECKPOINT_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("version") != CHECKPOINT_VERSION:
            return None
        if data.get("fingerprint") != fingerprint:
            logger.info("[ValuationEngine] Checkpoint ignored: input files changed")
            return None
        updated = float(data.get("updated_at") or 0)
        if time.time() - updated > CHECKPOINT_TTL_S:
            logger.info("[ValuationEngine] Checkpoint ignored: expired")
            return None
        return data
    except Exception as exc:
        logger.warning("[ValuationEngine] Could not load checkpoint: %s", exc)
        return None


def _write_checkpoint(state: dict) -> None:
    try:
        CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CHECKPOINT_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=True, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, CHECKPOINT_PATH)
    except Exception as exc:
        logger.warning("[ValuationEngine] Could not save checkpoint: %s", exc)


def _read_price_row(symbol: str) -> dict:
    """Read latest positive close for one symbol without double-reading parquet."""
    cache_file = STOCK_CACHE / f"{symbol}.parquet"
    if not cache_file.exists():
        cache_file = STOCK_CACHE / f"{symbol}.csv"
        if not cache_file.exists():
            return {"symbol": symbol, "latest_close": None, "price_date": None}
    try:
        if cache_file.suffix == ".parquet":
            try:
                import pyarrow.parquet as pq
                schema_cols = list(pq.ParquetFile(cache_file).schema_arrow.names)
            except Exception:
                schema_cols = list(pd.read_parquet(cache_file).columns)
            lower_map = {str(c).lower(): c for c in schema_cols}
            if "close" not in lower_map:
                return {"symbol": symbol, "latest_close": None, "price_date": None}
            cols = [lower_map["close"]]
            if "date" in lower_map:
                cols.insert(0, lower_map["date"])
            hist = pd.read_parquet(cache_file, columns=cols)
        else:
            hist = pd.read_csv(cache_file)
        close_col = next((c for c in hist.columns if str(c).lower() == "close"), None)
        date_col = next((c for c in hist.columns if str(c).lower() == "date"), None)
        if close_col is None or hist.empty:
            return {"symbol": symbol, "latest_close": None, "price_date": None}
        if date_col is not None:
            hist["_date"] = pd.to_datetime(hist[date_col], errors="coerce")
            hist = hist.sort_values("_date")
        hist[close_col] = pd.to_numeric(hist[close_col], errors="coerce")
        valid = hist[hist[close_col].notna() & (hist[close_col] > 0)]
        if valid.empty:
            return {"symbol": symbol, "latest_close": None, "price_date": None}
        last = valid.iloc[-1]
        price_date = None
        if "_date" in valid.columns and pd.notna(last.get("_date")):
            price_date = last["_date"].date().isoformat()
        return {
            "symbol": symbol,
            "latest_close": round(float(last[close_col]), 4),
            "price_date": price_date,
        }
    except Exception:
        return {"symbol": symbol, "latest_close": None, "price_date": None}


def _num(value) -> Optional[float]:
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


class ValuationEngine:
    """Scores stocks on valuation metrics: P/E, P/B, true ROE and growth."""

    def run(self) -> bool:
        logger.info("[ValuationEngine] Starting valuation scoring")

        if not RESULTS_PATH.exists():
            logger.error(f"[ValuationEngine] quarterly_results.csv not found: {RESULTS_PATH}")
            return False

        results = pd.read_csv(RESULTS_PATH, low_memory=False)
        if results.empty:
            logger.error("[ValuationEngine] quarterly_results.csv is empty")
            return False
        results["symbol"] = results["symbol"].astype(str).str.strip().str.upper()
        symbols = sorted(results["symbol"].dropna().unique())
        if not symbols:
            logger.error("[ValuationEngine] No symbols found in quarterly_results.csv")
            return False

        fingerprint = _input_fingerprint()
        checkpoint = _load_checkpoint(fingerprint) or {}
        cached_prices = checkpoint.get("prices") if isinstance(checkpoint.get("prices"), dict) else {}
        cached_ttm = checkpoint.get("ttm_rows") if isinstance(checkpoint.get("ttm_rows"), dict) else {}
        cached_done = checkpoint.get("ttm_completed") if isinstance(checkpoint.get("ttm_completed"), list) else []

        symbol_set = set(symbols)
        prices_map = {
            s: _clean_row(cached_prices[s]) for s in symbols
            if isinstance(cached_prices.get(s), dict)
        }
        ttm_rows_map = {
            s: _clean_row(cached_ttm[s]) for s in symbols
            if isinstance(cached_ttm.get(s), dict)
        }
        ttm_completed = {str(s) for s in cached_done if str(s) in symbol_set}
        ttm_completed.update(ttm_rows_map.keys())
        resumed = bool(prices_map or ttm_completed)
        if resumed:
            logger.info(
                "[ValuationEngine] Resuming checkpoint: %d/%d prices, %d/%d TTM",
                len(prices_map), len(symbols), len(ttm_completed), len(symbols),
            )

        state = {
            "version": CHECKPOINT_VERSION,
            "created_at": float(checkpoint.get("created_at") or time.time()),
            "updated_at": time.time(),
            "fingerprint": fingerprint,
            "symbols_total": len(symbols),
            "prices": prices_map,
            "ttm_rows": ttm_rows_map,
            "ttm_completed": sorted(ttm_completed),
        }
        last_save_time = time.time()
        last_save_count = 0
        progress_count = 0

        def save_checkpoint(force: bool = False) -> None:
            nonlocal last_save_time, last_save_count
            now = time.time()
            if not force and (progress_count - last_save_count < CHECKPOINT_SAVE_EVERY and now - last_save_time < CHECKPOINT_SAVE_SECONDS):
                return
            state["updated_at"] = now
            state["prices"] = prices_map
            state["ttm_rows"] = ttm_rows_map
            state["ttm_completed"] = sorted(ttm_completed)
            _write_checkpoint(state)
            last_save_time = now
            last_save_count = progress_count

        # Build TTM chunks from symbols not yet completed in the checkpoint.
        ttm_remaining = [s for s in symbols if s not in ttm_completed]
        chunks = [ttm_remaining[i:i + TTM_CHUNK_SIZE] for i in range(0, len(ttm_remaining), TTM_CHUNK_SIZE)]
        chunk_results = [results[results["symbol"].isin(set(chunk))] for chunk in chunks]
        chunk_idx_by_symbol = {s: idx for idx, chunk in enumerate(chunks) for s in chunk}
        missing_price_symbols = [s for s in symbols if s not in prices_map]
        missing_counts = [0] * len(chunks)
        for sym in missing_price_symbols:
            idx = chunk_idx_by_symbol.get(sym)
            if idx is not None:
                missing_counts[idx] += 1

        price_pool = ThreadPoolExecutor(max_workers=PRICE_WORKERS)
        ttm_pool = ThreadPoolExecutor(max_workers=TTM_WORKERS)
        ttm_futures: dict = {}
        submitted_chunks: set[int] = set()

        def submit_chunk(idx: int) -> None:
            if idx in submitted_chunks:
                return
            submitted_chunks.add(idx)
            chunk_syms = chunks[idx]
            as_of_map = {
                s: prices_map.get(s, {}).get("price_date")
                for s in chunk_syms if s in prices_map
            }
            fut = ttm_pool.submit(self._compute_ttm, chunk_results[idx], as_of_map, False)
            ttm_futures[fut] = idx

        def collect_ttm_future(fut) -> None:
            idx = ttm_futures.pop(fut)
            ttm_df = fut.result()
            for sym in chunks[idx]:
                ttm_completed.add(sym)
            if ttm_df is not None and not ttm_df.empty:
                for row in ttm_df.to_dict("records"):
                    ttm_rows_map[str(row.get("symbol"))] = _clean_row(row)

        try:
            # Submit chunks whose prices are already fully available (checkpoint resume).
            for idx in range(len(chunks)):
                if missing_counts[idx] == 0:
                    submit_chunk(idx)

            detail1 = f"{len(symbols)} symbols"
            if resumed and prices_map:
                detail1 += f" · resumed {len(prices_map)}/{len(symbols)} cached"
            emit_progress(
                phase="Loading prices", phase_index=1, phases_total=3,
                done=len(prices_map), total=len(symbols), unit="symbols",
                detail=detail1, keep_sub=True,
            )
            last_price_marker = len(prices_map)
            price_futures = {price_pool.submit(_read_price_row, sym): sym for sym in missing_price_symbols}
            if price_futures:
                for fut in progress(as_completed(price_futures), total=len(price_futures), desc="Loading prices"):
                    sym = price_futures[fut]
                    try:
                        row = fut.result()
                    except Exception:
                        row = {"symbol": sym, "latest_close": None, "price_date": None}
                    prices_map[sym] = _clean_row(row)
                    idx = chunk_idx_by_symbol.get(sym)
                    if idx is not None:
                        missing_counts[idx] -= 1
                        if missing_counts[idx] <= 0:
                            submit_chunk(idx)
                    progress_count += 1
                    # Drain TTM chunks that finished while prices were loading (overlap).
                    for tf in list(ttm_futures.keys()):
                        if tf.done():
                            collect_ttm_future(tf)
                            progress_count += 1
                    if len(prices_map) - last_price_marker >= 25 or len(prices_map) == len(symbols):
                        emit_progress(
                            phase="Loading prices", phase_index=1, phases_total=3,
                            done=len(prices_map), total=len(symbols), unit="symbols",
                            detail=f"{len(symbols)} symbols", keep_sub=True,
                        )
                        last_price_marker = len(prices_map)
                    save_checkpoint()
            for idx in range(len(chunks)):
                if missing_counts[idx] <= 0:
                    submit_chunk(idx)
            if last_price_marker != len(prices_map) or not price_futures:
                emit_progress(
                    phase="Loading prices", phase_index=1, phases_total=3,
                    done=len(prices_map), total=len(symbols), unit="symbols",
                    detail=f"{len(symbols)} symbols", keep_sub=True,
                )

            emit_progress(
                phase="TTM aggregation", phase_index=2, phases_total=3,
                done=len(ttm_completed), total=len(symbols), unit="symbols",
                detail=f"{len(results)} quarterly rows",
            )
            last_ttm_marker = len(ttm_completed)
            remaining_futures = list(ttm_futures.keys())
            if remaining_futures:
                for fut in progress(as_completed(remaining_futures), total=len(remaining_futures), desc="Computing TTM"):
                    collect_ttm_future(fut)
                    progress_count += 1
                    if len(ttm_completed) - last_ttm_marker >= TTM_CHUNK_SIZE or len(ttm_completed) >= len(symbols):
                        emit_progress(
                            phase="TTM aggregation", phase_index=2, phases_total=3,
                            done=len(ttm_completed), total=len(symbols), unit="symbols",
                            detail=f"{len(results)} quarterly rows", keep_sub=True,
                        )
                        last_ttm_marker = len(ttm_completed)
                    save_checkpoint()
            if last_ttm_marker != len(ttm_completed):
                emit_progress(
                    phase="TTM aggregation", phase_index=2, phases_total=3,
                    done=len(ttm_completed), total=len(symbols), unit="symbols",
                    detail=f"{len(results)} quarterly rows", keep_sub=True,
                )
            save_checkpoint(force=True)
        except BaseException:
            save_checkpoint(force=True)
            price_pool.shutdown(wait=False, cancel_futures=True)
            ttm_pool.shutdown(wait=False, cancel_futures=True)
            raise
        else:
            price_pool.shutdown(wait=True)
            ttm_pool.shutdown(wait=True)

        price_rows = [prices_map[s] for s in symbols if s in prices_map]
        prices = pd.DataFrame(price_rows) if price_rows else pd.DataFrame(columns=["symbol", "latest_close", "price_date"])
        ttm_rows = [ttm_rows_map[s] for s in symbols if s in ttm_rows_map]
        ttm = pd.DataFrame(ttm_rows)
        if ttm.empty:
            logger.error("[ValuationEngine] No TTM data computed")
            return False
        df = ttm.merge(prices, on="symbol", how="left")

        # Extended financials (latest balance-sheet equity, book value, ROCE/OPM).
        ext = self._load_extended()
        if not ext.empty:
            keep = [c for c in [
                "symbol", "total_equity_cr", "book_value_per_share",
                "roce_pct", "opm_pct", "shares_cr_current", "as_of_date",
            ] if c in ext.columns]
            ext = ext[keep].drop_duplicates("symbol", keep="last")
            ext = ext.rename(columns={"as_of_date": "extended_as_of_date"})
            df = df.merge(ext, on="symbol", how="left", suffixes=("", "_ext"))
            for col in ("total_equity_cr", "book_value_per_share",
                        "shares_cr_current", "roce_pct", "opm_pct"):
                ext_col = f"{col}_ext"
                if ext_col in df.columns:
                    if col in df.columns:
                        df[col] = df[col].where(df[col].notna(), df[ext_col])
                    else:
                        df[col] = df[ext_col]
                    df = df.drop(columns=[ext_col])

        # Sector context.
        if BULL_RUN_PATH.exists():
            try:
                br = pd.read_csv(BULL_RUN_PATH, usecols=["symbol", "sector"])
                br["symbol"] = br["symbol"].astype(str).str.strip().str.upper()
                br = br.drop_duplicates("symbol", keep="last")
                if "sector" in df.columns:
                    df = df.drop(columns=["sector"])
                df = df.merge(br, on="symbol", how="left")
            except Exception as exc:
                logger.warning("[ValuationEngine] sector merge failed: %s", exc)
                if "sector" not in df.columns:
                    df["sector"] = None
        elif "sector" not in df.columns:
            df["sector"] = None

        emit_progress(
            phase="Scoring & saving", phase_index=3, phases_total=3,
            done=0, total=len(df), unit="symbols", detail=f"{len(df)} symbols",
        )
        df = self._compute_ratios(df)
        df = self._score(df)

        if df.empty:
            logger.error("[ValuationEngine] No valuation data computed")
            return False

        self._save(df)
        try:
            CHECKPOINT_PATH.unlink(missing_ok=True)
        except OSError:
            pass
        logger.info(f"[ValuationEngine] Scored {len(df)} symbols")
        return True

    # ------------------------------------------------------------------
    # TTM
    # ------------------------------------------------------------------
    def _compute_ttm(self, results: pd.DataFrame, as_of_map: Optional[dict] = None, show_progress: bool = True) -> pd.DataFrame:
        date_col = "date_end" if "date_end" in results.columns else "date"
        df = results.copy()
        df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
        df["_date"] = pd.to_datetime(df[date_col], errors="coerce").dt.normalize()
        df = df.dropna(subset=["_date"]).copy()
        if df.empty:
            return pd.DataFrame()

        for col in ("revenue_cr", "net_profit_cr", "net_profit_attributable_cr",
                    "eps", "shares_cr", "filing_date"):
            if col in df.columns and col != "filing_date":
                df[col] = pd.to_numeric(df[col], errors="coerce")

        if "standalone_or_consolidated" in df.columns:
            raw_basis = df["standalone_or_consolidated"].astype(str).str.upper()
            df["_basis"] = np.where(
                raw_basis.str.contains("CONSOL", na=False), "Consolidated",
                np.where(raw_basis.str.contains("STAND", na=False), "Standalone", ""),
            )
        else:
            df["_basis"] = ""

        today = date.today()
        ttm_rows = []

        groups = list(df.groupby("symbol", sort=True))
        iterator = progress(groups, desc="Computing TTM") if show_progress else groups
        for symbol, grp in iterator:
            grp = grp.sort_values(["_date"], kind="mergesort")

            # One canonical basis per symbol: Consolidated if available at latest period.
            chosen_basis = ""
            at_latest = grp[grp["_date"] == grp["_date"].max()]
            if (at_latest["_basis"] == "Consolidated").any():
                chosen_basis = "Consolidated"
            elif (at_latest["_basis"] == "Standalone").any():
                chosen_basis = "Standalone"
            elif at_latest["_basis"].astype(str).str.len().gt(0).any():
                chosen_basis = str(at_latest["_basis"].iloc[-1])

            base = grp[grp["_basis"] == chosen_basis] if chosen_basis else grp
            if base.empty:
                base = grp
            base = (
                base.drop_duplicates(subset=["_date"], keep="last")
                .sort_values("_date", kind="mergesort")
                .reset_index(drop=True)
            )
            if base.empty:
                continue

            as_of_raw = None
            if as_of_map:
                as_of_raw = as_of_map.get(symbol)
            as_of_ts = pd.Timestamp(as_of_raw).normalize() if as_of_raw is not None and pd.notna(as_of_raw) else pd.Timestamp(today)

            last4 = base.tail(4)
            periods = [d.strftime("%Y-%m-%d") for d in last4["_date"]] if len(last4) else []
            contiguous = False
            if len(last4) == 4:
                dates = list(last4["_date"])
                gaps = [(dates[i + 1] - dates[i]).days for i in range(3)]
                quarter_ends = all(d.month in (3, 6, 9, 12) and d.day >= 28 for d in dates)
                contiguous = bool(quarter_ends and all(80 <= g <= 100 for g in gaps))

            revenue_ttm = None
            profit_ttm = None
            eps_ttm = None
            shares_current = None
            yoy_rev = None
            yoy_pft = None
            profit_col = None

            def _complete_sum(frame: pd.DataFrame, col: str) -> Optional[float]:
                if col not in frame.columns:
                    return None
                vals = [_num(v) for v in frame[col].tolist()]
                if len(vals) == 4 and all(v is not None for v in vals):
                    return round(float(sum(vals)), 4)
                return None

            if contiguous:
                rev_val = _complete_sum(last4, "revenue_cr")
                if rev_val is not None:
                    revenue_ttm = round(rev_val, 2)

                attr_val = _complete_sum(last4, "net_profit_attributable_cr")
                if attr_val is not None:
                    profit_ttm = round(attr_val, 2)
                    profit_col = "net_profit_attributable_cr"
                else:
                    total_val = _complete_sum(last4, "net_profit_cr")
                    if total_val is not None:
                        profit_ttm = round(total_val, 2)
                        profit_col = "net_profit_cr"

                eps_vals = []
                for _, r in last4.iterrows():
                    e = _num(r.get("eps"))
                    if e is None:
                        eps_vals = []
                        break
                    src = str(r.get("source", "")).lower()
                    if "yfinance" in src:
                        factor = 1.0
                    else:
                        factor = cumulative_factor(
                            symbol, r["_date"], as_of_ts,
                            filing_date=r.get("filing_date"),
                        )
                    eps_vals.append(e * factor)
                if len(eps_vals) == 4:
                    eps_ttm = round(float(sum(eps_vals)), 4)

                sh_latest_row = last4.iloc[-1]
                sh_latest = _num(sh_latest_row.get("shares_cr"))
                if sh_latest and sh_latest > 0:
                    src = str(sh_latest_row.get("source", "")).lower()
                    if "yfinance" in src:
                        factor = 1.0
                    else:
                        factor = cumulative_factor(
                            symbol, sh_latest_row["_date"], as_of_ts,
                            filing_date=sh_latest_row.get("filing_date"),
                        )
                    if factor > 0:
                        shares_current = round(sh_latest / factor, 4)

                # YoY requires a contiguous 8-quarter window on the same basis.
                if len(base) >= 8:
                    last8 = base.tail(8)
                    d8 = list(last8["_date"])
                    gaps8 = [(d8[i + 1] - d8[i]).days for i in range(7)]
                    qe8 = all(d.month in (3, 6, 9, 12) and d.day >= 28 for d in d8)
                    if qe8 and all(80 <= g <= 100 for g in gaps8):
                        cur4 = last8.iloc[4:]
                        prev4 = last8.iloc[:4]
                        cur_rev = _complete_sum(cur4, "revenue_cr")
                        prev_rev = _complete_sum(prev4, "revenue_cr")
                        if cur_rev is not None and prev_rev not in (None, 0):
                            yoy_rev = round((cur_rev - prev_rev) / abs(prev_rev) * 100, 2)
                        use_col = profit_col or "net_profit_cr"
                        cur_p = _complete_sum(cur4, use_col)
                        prev_p = _complete_sum(prev4, use_col)
                        if cur_p is not None and prev_p not in (None, 0):
                            yoy_pft = round((cur_p - prev_p) / abs(prev_p) * 100, 2)

            latest_row = last4.iloc[-1] if len(last4) else base.iloc[-1]
            prof_q = _num(latest_row.get("net_profit_cr"))
            ttm_rows.append({
                "symbol": symbol,
                "revenue_ttm_cr": revenue_ttm,
                "profit_ttm_cr": profit_ttm,
                "eps_ttm": eps_ttm,
                "shares_cr_current": shares_current,
                "eps_q": _num(latest_row.get("eps")),
                "profit_cr_q": round(prof_q, 2) if prof_q is not None else None,
                "num_quarters": int(len(last4)),
                "yoy_revenue_pct": yoy_rev,
                "yoy_profit_pct": yoy_pft,
                "as_of_date": base["_date"].max().date().isoformat(),
                "ttm_contiguous": contiguous,
                "ttm_status": "OK" if contiguous else "INCOMPLETE",
                "ttm_periods": ";".join(periods),
                "ttm_basis": chosen_basis or "Unknown",
            })

        return pd.DataFrame(ttm_rows)

    # ------------------------------------------------------------------
    # Prices
    # ------------------------------------------------------------------
    def _load_prices(self, symbols: list[str]) -> pd.DataFrame:
        """Load latest positive close and its trading date from stock history cache."""
        if not symbols:
            return pd.DataFrame(columns=["symbol", "latest_close", "price_date"])
        n_workers = min(PRICE_WORKERS, max(1, len(symbols)))
        rows = [None] * len(symbols)
        with ThreadPoolExecutor(max_workers=n_workers) as ex:
            futures = {ex.submit(_read_price_row, sym): i for i, sym in enumerate(symbols)}
            for fut in progress(as_completed(futures), total=len(futures), desc="Loading prices"):
                rows[futures[fut]] = fut.result()
        return pd.DataFrame(rows)

    def _load_extended(self) -> pd.DataFrame:
        if not EXTENDED_PATH.exists():
            return pd.DataFrame()
        try:
            ext = pd.read_csv(EXTENDED_PATH, low_memory=False)
            if ext.empty or "symbol" not in ext.columns:
                return pd.DataFrame()
            ext["symbol"] = ext["symbol"].astype(str).str.strip().str.upper()
            return ext
        except Exception as exc:
            logger.warning("[ValuationEngine] could not load extended financials: %s", exc)
            return pd.DataFrame()

    # ------------------------------------------------------------------
    # Ratios
    # ------------------------------------------------------------------
    def _compute_ratios(self, df: pd.DataFrame) -> pd.DataFrame:
        """Compute P/E, P/B, true ROE and net margin."""
        df = df.copy()
        pe_list, pb_list, margin_list, roe_list = [], [], [], []
        pe_basis_list, roe_basis_list = [], []

        for _, row in df.iterrows():
            close = _num(row.get("latest_close"))
            revenue = _num(row.get("revenue_ttm_cr"))
            profit = _num(row.get("profit_ttm_cr"))
            equity = _num(row.get("total_equity_cr"))
            eps_ttm = _num(row.get("eps_ttm"))
            shares_current = _num(row.get("shares_cr_current"))
            bvps = _num(row.get("book_value_per_share"))

            margin = None
            if profit is not None and revenue is not None and revenue > 0:
                margin = round((profit / revenue) * 100.0, 2)

            roe = None
            roe_basis = None
            if profit is not None and equity is not None and equity > 0:
                roe = round((profit / equity) * 100.0, 2)
                roe_basis = "TTM_ATTRIBUTABLE_PAT/PERIOD_EQUITY"

            pe = None
            pe_basis = None
            if close is not None and close > 0:
                if eps_ttm is not None and eps_ttm > 0:
                    pe = round(close / eps_ttm, 2)
                    pe_basis = "PRICE/TTM_EPS_ADJUSTED"
                elif shares_current is not None and shares_current > 0 and profit is not None and profit > 0:
                    pe = round((close * shares_current) / profit, 2)
                    pe_basis = "MARKET_CAP/TTM_ATTRIBUTABLE_PAT"
                else:
                    # Backward-compatible fallback for callers passing legacy
                    # fixture columns (eps_q/profit_cr_q/num_quarters).
                    eps_q = _num(row.get("eps_q"))
                    prof_q = _num(row.get("profit_cr_q"))
                    nq = _num(row.get("num_quarters"))
                    if (nq == 4 and eps_q and eps_q > 0 and prof_q and prof_q > 0
                            and profit is not None and profit > 0):
                        shares_cr = prof_q / eps_q
                        if shares_cr > 0:
                            pe = round((close * shares_cr) / profit, 2)
                            pe_basis = "MARKET_CAP/TTM_ATTRIBUTABLE_PAT"

            pb = None
            if close is not None and close > 0 and bvps is not None and bvps > 0:
                pb = round(close / bvps, 2)

            pe_list.append(pe)
            pb_list.append(pb)
            margin_list.append(margin)
            roe_list.append(roe)
            pe_basis_list.append(pe_basis)
            roe_basis_list.append(roe_basis)

        df["pe_ratio"] = pe_list
        df["pb_ratio"] = pb_list
        df["net_margin_pct"] = margin_list
        df["roe_pct"] = roe_list
        df["pe_basis"] = pe_basis_list
        df["roe_basis"] = roe_basis_list
        return df

    # ------------------------------------------------------------------
    # Scoring
    # ------------------------------------------------------------------
    def _score(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        n = len(out)

        pe_series = pd.to_numeric(out["pe_ratio"], errors="coerce") if "pe_ratio" in out.columns else pd.Series([np.nan] * n)
        valid_pe = pe_series[pe_series.notna() & (pe_series > 0)]
        pe_90 = float(valid_pe.quantile(0.90)) if not valid_pe.empty else None

        def _pe_score(value) -> float:
            v = _num(value)
            if v is None or v <= 0 or not pe_90 or pe_90 <= 0:
                return 50.0
            return round(max(0.0, min(100.0, 100.0 * (1.0 - (v / pe_90)))), 2)

        def _roe_score(value) -> float:
            v = _num(value)
            if v is None:
                return 50.0
            return round(max(0.0, min(100.0, (v / 25.0) * 100.0)), 2)

        def _growth_score(value) -> float:
            v = _num(value)
            if v is None:
                return 50.0
            return round(max(0.0, min(100.0, 50.0 + v)), 2)

        roe_series = out["roe_pct"] if "roe_pct" in out.columns else pd.Series([np.nan] * n)
        growth_series = out["yoy_profit_pct"] if "yoy_profit_pct" in out.columns else pd.Series([np.nan] * n)

        out["pe_score"] = pe_series.map(_pe_score)
        out["roe_score"] = pd.to_numeric(roe_series, errors="coerce").map(_roe_score)
        out["growth_score"] = pd.to_numeric(growth_series, errors="coerce").map(_growth_score)

        out["valuation_score"] = (
            0.40 * out["pe_score"]
            + 0.40 * out["roe_score"]
            + 0.20 * out["growth_score"]
        ).clip(SCORE_CLIP_LOW, SCORE_CLIP_HIGH).round(2)
        out["valuation_label"] = out["valuation_score"].map(_label)

        cols = [
            "symbol", "sector", "pe_ratio", "pb_ratio", "roe_pct", "net_margin_pct",
            "pe_basis", "roe_basis", "pe_score", "roe_score", "growth_score",
            "valuation_score", "valuation_label", "revenue_ttm_cr", "profit_ttm_cr",
            "eps_ttm", "yoy_revenue_pct", "yoy_profit_pct", "as_of_date",
            "price_date", "latest_close", "ttm_contiguous", "ttm_status",
            "ttm_periods", "ttm_basis", "total_equity_cr", "book_value_per_share",
            "roce_pct", "opm_pct", "shares_cr_current", "num_quarters",
            "eps_q", "profit_cr_q",
        ]
        for c in cols:
            if c not in out.columns:
                out[c] = None
        return out[cols]

    def _save(self, df: pd.DataFrame):
        tmp = SCORES_PATH.with_suffix(".tmp.csv")
        df.to_csv(tmp, index=False)
        shutil.move(str(tmp), str(SCORES_PATH))
        logger.info(f"[ValuationEngine] Saved -> {SCORES_PATH}")


def _label(score: float) -> str:
    try:
        score = float(score)
    except (TypeError, ValueError):
        return "UNRATED"
    if not math.isfinite(score):
        return "UNRATED"
    if score >= 75:
        return "CHEAP_QUALITY"
    if score >= 55:
        return "FAIR_VALUE"
    if score >= 35:
        return "MODERATE"
    return "EXPENSIVE_OR_WEAK"


def _isnan(v) -> bool:
    try:
        return math.isnan(float(v))
    except (TypeError, ValueError):
        return False


if __name__ == "__main__":
    engine = ValuationEngine()
    engine.run()
    if SCORES_PATH.exists():
        df = pd.read_csv(SCORES_PATH)
        print(f"Valuation scores: {len(df)} symbols")
        if not df.empty:
            print(df.nlargest(10, "valuation_score")[
                ["symbol", "pe_ratio", "roe_pct", "net_margin_pct", "valuation_score", "valuation_label"]
            ].to_string())
