"""
Stocks Router — Phase 10
GET /api/stocks/watchlist             — EMERGING+ watchlist (sorted by score)
GET /api/stocks/{symbol}              — full bull run breakdown for one symbol
GET /api/stocks/{symbol}/momentum     — price momentum detail
GET /api/stocks                       — all 2441 symbols (paginated)
"""

import json
import math
import re
import threading
import time

from pathlib import Path

import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse

from backend.routers.report_generator import generate_report_html
from backend.services import data_loader
from backend.services.stock_intelligence import build_stock_intelligence_contract
from engines.common.astrology_safety import present_astrofinance_signal

# ── Announcement summary cache (seq_id → summary text) ───────────────────────
_SUMMARY_CACHE_PATH = Path("data/intelligence/announcement_summaries.json")
_summary_cache: dict[str, str] = {}
_summary_lock = threading.Lock()

def _load_summary_cache():
    global _summary_cache
    if _SUMMARY_CACHE_PATH.exists():
        try:
            with open(_SUMMARY_CACHE_PATH, encoding="utf-8") as f:
                _summary_cache = json.load(f)
        except Exception:
            _summary_cache = {}

def _save_summary_cache():
    try:
        _SUMMARY_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _SUMMARY_CACHE_PATH.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_summary_cache, f, ensure_ascii=False, indent=2)
        import shutil
        shutil.move(str(tmp), str(_SUMMARY_CACHE_PATH))
    except Exception:
        pass

_load_summary_cache()

# ── News article summary cache (article_id → summary text) ───────────────────
_NEWS_CACHE_PATH = Path("data/intelligence/news_article_summaries.json")
_news_cache: dict[str, str] = {}
_news_lock = threading.Lock()

def _load_news_cache():
    global _news_cache
    if _NEWS_CACHE_PATH.exists():
        try:
            with open(_NEWS_CACHE_PATH, encoding="utf-8") as f:
                _news_cache = json.load(f)
        except Exception:
            _news_cache = {}

def _save_news_cache():
    try:
        _NEWS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _NEWS_CACHE_PATH.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_news_cache, f, ensure_ascii=False, indent=2)
        import shutil
        shutil.move(str(tmp), str(_NEWS_CACHE_PATH))
    except Exception:
        pass

_load_news_cache()

try:
    from engines.common.config import STOCK_HISTORY_CACHE as _CACHE_DIR
except Exception:
    _CACHE_DIR = Path("data/NSE/nsecache/stock_history")

try:
    import numpy as _np
    _NP_INT   = _np.integer
    _NP_FLOAT = _np.floating
except ImportError:
    _NP_INT   = type(None)
    _NP_FLOAT = type(None)


def _safe(v):
    """Coerce pandas/numpy scalars to JSON-safe Python primitives."""
    if isinstance(v, _NP_INT):
        return int(v)
    if isinstance(v, _NP_FLOAT):
        return None if _np.isnan(v) else float(v)
    if isinstance(v, float) and math.isnan(v):
        return None
    return v


def _clean(records):
    return [{k: _safe(v) for k, v in rec.items()} for rec in records]


def _compute_short_returns(sym: str) -> dict:
    """Read per-symbol OHLCV parquet and return 1D / 7D / 15D returns."""
    result: dict = {}
    try:
        cache_path = _CACHE_DIR / f"{sym}.parquet"
        if not cache_path.exists():
            return result
        df = pd.read_parquet(cache_path)
        if df.empty:
            return result
        close_col = next((c for c in df.columns if c.lower() == "close"), None)
        if close_col is None:
            return result
        df = df.sort_index()
        closes = df[close_col].dropna()
        if len(closes) < 2:
            return result
        curr = float(closes.iloc[-1])
        # 1-day
        prev1 = float(closes.iloc[-2])
        if prev1 > 0:
            result["change_1d_abs"] = round(curr - prev1, 2)
            result["change_1d_pct"] = round((curr - prev1) / prev1 * 100, 2)
            result["prev_close"]    = round(prev1, 2)
        # 7D and 15D by calendar date
        try:
            curr_dt = pd.Timestamp(closes.index[-1])
            for days, key in [(7, "ret_7d"), (15, "ret_15d")]:
                target = curr_dt - pd.Timedelta(days=days)
                subset = closes[closes.index <= target]
                if not subset.empty:
                    pv = float(subset.iloc[-1])
                    if pv > 0:
                        result[key] = round((curr - pv) / pv * 100, 2)
        except Exception:
            for row_back, key in [(5, "ret_7d"), (11, "ret_15d")]:
                if key not in result and len(closes) > row_back:
                    pv = float(closes.iloc[-1 - row_back])
                    if pv > 0:
                        result[key] = round((curr - pv) / pv * 100, 2)
    except Exception:
        pass
    return result


def _fmt_cr(v) -> str:
    """Format crore value as readable string."""
    if v is None:
        return "N/A"
    try:
        v = float(v)
        if v >= 100_000:
            return f"{v/100_000:.1f}L Cr"
        if v >= 1_000:
            return f"{v/1_000:.1f}K Cr"
        return f"{v:.0f} Cr"
    except Exception:
        return "N/A"


def _extended_fundamentals(sym: str, close_now: float | None, qr_df, tech_df=None) -> dict:
    """Compute extra fundamental metrics from technical indicators + quarterly results."""
    extras: dict = {}

    # ── 52W High + Down from 52W High (from technical_indicators.csv) ────────
    # Using 52W High rather than all-time high avoids unadjusted pre-split prices
    # (e.g. SBIN showed ₹3515 from a 2010 pre-bonus trade; technical_indicators
    # is computed on the last 252 adjusted sessions and is always correct).
    if tech_df is not None and "symbol" in tech_df.columns:
        t_row = tech_df[tech_df["symbol"].str.upper() == sym]
        if not t_row.empty:
            h52 = _safe(t_row.iloc[0].get("high_52w"))
            if h52 is not None and h52 > 0:
                extras["high_52w"] = h52
                if close_now and h52 > 0:
                    extras["down_from_ath_pct"] = round((close_now - h52) / h52 * 100, 2)

    # ── Market Cap (approximate) ──────────────────────────────────────────────
    # Shares outstanding ≈ net_profit_cr × 1e7 / eps  (when quarterly data available)
    if qr_df is not None and "symbol" in qr_df.columns:
        sym_qr = qr_df[qr_df["symbol"].str.upper() == sym].copy()
        if not sym_qr.empty:
            sym_qr["_dt"] = pd.to_datetime(sym_qr.get("date_end", sym_qr.get("date_start", "")), errors="coerce")
            # Use one canonical reporting basis (Consolidated if available at latest period).
            if "standalone_or_consolidated" in sym_qr.columns:
                sym_qr["_basis"] = sym_qr["standalone_or_consolidated"].astype(str).str.upper()
                valid_dates = sym_qr["_dt"].dropna()
                if not valid_dates.empty:
                    latest_dt_all = valid_dates.max()
                    at_latest = sym_qr[sym_qr["_dt"] == latest_dt_all]
                    chosen = "CONSOLIDATED" if at_latest["_basis"].str.contains("CONSOL", na=False).any() else (
                        "STANDALONE" if at_latest["_basis"].str.contains("STAND", na=False).any() else ""
                    )
                    if chosen:
                        cons_mask = sym_qr["_basis"].str.contains("CONSOL", na=False) if chosen == "CONSOLIDATED" else sym_qr["_basis"].str.contains("STAND", na=False)
                        filtered = sym_qr[cons_mask]
                        if not filtered.empty:
                            sym_qr = filtered.copy()
            sym_qr = sym_qr.sort_values("_dt").drop_duplicates("_dt", keep="last")
            if "eps" in sym_qr.columns and "net_profit_cr" in sym_qr.columns:
                # Use most recent row with both eps and net_profit_cr non-null
                for _, r in sym_qr.sort_values("_dt", ascending=False).iterrows():
                    eps = r.get("eps")
                    pat = r.get("net_profit_cr")
                    if eps and pat and float(eps) != 0 and not (isinstance(eps, float) and math.isnan(eps)):
                        shares_cr = abs(float(pat) * 1e7 / float(eps)) / 1e7  # shares in crores
                        if close_now and shares_cr > 0:
                            extras["market_cap_cr"] = round(close_now * shares_cr, 0)
                            extras["shares_outstanding_cr"] = round(shares_cr, 2)
                        break

        # ── Quarterly growth (YOY preferred, QOQ fallback) ────────────────────
        if len(sym_qr) >= 2:
            sym_qr = sym_qr.sort_values("_dt")
            latest = sym_qr.iloc[-1]
            latest_dt = latest["_dt"]
            prior = None
            growth_period = None
            if pd.notna(latest_dt):
                # Try YoY first (same quarter ~365 days ago)
                target_yoy = latest_dt - pd.Timedelta(days=350)
                yoy_window = sym_qr[sym_qr["_dt"].between(target_yoy - pd.Timedelta(days=30), target_yoy + pd.Timedelta(days=30))]
                if not yoy_window.empty:
                    prior = yoy_window.iloc[-1]
                    growth_period = "YOY"
                else:
                    # Fall back to QoQ only for a consecutive quarter (~90 days)
                    prev_dt = sym_qr.iloc[-2]["_dt"]
                    if pd.notna(prev_dt) and 75 <= (latest_dt - prev_dt).days <= 105:
                        prior = sym_qr.iloc[-2]
                        growth_period = "QOQ"
            if prior is not None:
                r_now  = _safe(latest.get("revenue_cr"))
                r_prev = _safe(prior.get("revenue_cr"))
                p_now  = _safe(latest.get("net_profit_cr"))
                p_prev = _safe(prior.get("net_profit_cr"))
                if r_now is not None and r_prev and float(r_prev) != 0:
                    extras["qtr_sales_growth_pct"]   = round((float(r_now) - float(r_prev)) / abs(float(r_prev)) * 100, 1)
                if p_now is not None and p_prev and float(p_prev) != 0:
                    extras["qtr_profit_growth_pct"]  = round((float(p_now) - float(p_prev)) / abs(float(p_prev)) * 100, 1)
                if growth_period:
                    extras["qtr_growth_period"] = growth_period
    return extras


def _generate_insights(sym: str, row, fundamentals: dict, technical: dict,
                       shareholding: dict, holding_trends: list, fno: dict,
                       management: dict | None = None,
                       ml_scores: dict | None = None) -> list:
    """
    Generate 6-8 plain-English investment insights with:
    - Conflict resolution: why the verdict holds despite contradicting signals
    - Weighting: which factors dominated the call
    - Actionable levels: support/resistance from technicals
    - Score explanation: what Bull Run Score and ML Rating mean
    - Valuation context: P/E + ROE + ROCE vs quality threshold
    """
    if management is None:
        management = {}
    if ml_scores is None:
        ml_scores = {}

    insights = []
    label      = str(row.get("label", ""))
    score      = float(row.get("bull_run_score", 0) or 0)
    ret365     = _safe(row.get("ret_365d"))
    sector     = str(row.get("sector", "")).upper()
    close      = technical.get("close_now") or _safe(row.get("close_now"))

    # ── Scores ────────────────────────────────────────────────────────────────
    ml_bull    = ml_scores.get("ml_bull_run_score")

    # ── Technicals ────────────────────────────────────────────────────────────
    vs_200     = technical.get("vs_dma_200")
    vs_50      = technical.get("vs_dma_50")
    dma_200    = technical.get("dma_200")
    dma_50     = technical.get("dma_50")
    high_52w   = technical.get("high_52w")
    low_52w    = technical.get("low_52w")
    trend      = technical.get("trend_signal", "")

    # ── Fundamentals ──────────────────────────────────────────────────────────
    pe         = fundamentals.get("pe_ratio")
    roe        = fundamentals.get("roe_pct")
    roce       = fundamentals.get("roce_pct")
    opm        = fundamentals.get("opm_pct")
    val_label  = fundamentals.get("valuation_label", "")
    yoy_profit = fundamentals.get("yoy_profit_pct")
    sales_cagr = fundamentals.get("sales_growth_3y_pct")

    # ── Holding trends ─────────────────────────────────────────────────────────
    fii_d = dii_d = pro_d = period_lbl = None
    if holding_trends:
        latest    = holding_trends[-1]
        fii_d     = latest.get("fii_delta")
        dii_d     = latest.get("dii_delta")
        pro_d     = latest.get("promoter_delta")
        period_lbl = latest.get("period", "latest quarter")

    # ── Mgmt / F&O ────────────────────────────────────────────────────────────
    mgmt_label = management.get("management_label", "")
    oi_signal  = fno.get("oi_signal", "")

    # ════════════════════════════════════════════════════════════════════════════
    # 1 — INVESTMENT THESIS (verdict + conflict resolution + dominant factors)
    # ════════════════════════════════════════════════════════════════════════════
    bullish_signals = []
    bearish_signals = []

    if dii_d is not None and dii_d > 0.2:
        bullish_signals.append(f"DII buying (+{dii_d:.2f}%)")
    if fii_d is not None and fii_d > 0.2:
        bullish_signals.append(f"FII accumulation (+{fii_d:.2f}%)")
    if pro_d is not None and pro_d > 0.3:
        bullish_signals.append(f"promoter buying (+{pro_d:.2f}%)")
    if mgmt_label in ("BULLISH", "STRONG_BULLISH"):
        bullish_signals.append("positive management tone")
    if oi_signal in ("LONG_BUILDUP",):
        bullish_signals.append("F&O long buildup")
    if oi_signal in ("SHORT_COVERING",):
        bullish_signals.append("short covering")

    if fii_d is not None and fii_d < -0.3:
        bearish_signals.append(f"FII exit (-{abs(fii_d):.2f}%)")
    if vs_200 is not None and vs_200 < -8:
        bearish_signals.append(f"price {abs(vs_200):.0f}% below 200DMA")
    if ret365 is not None and ret365 < -15:
        bearish_signals.append(f"{abs(ret365):.0f}% decline over 1 year")
    if oi_signal == "SHORT_BUILDUP":
        bearish_signals.append("F&O short buildup")
    if val_label == "EXPENSIVE":
        bearish_signals.append("stretched valuation")

    # Build verdict sentence
    score_meaning = (
        "ML models trained on 24 factors rate this" if ml_bull is not None
        else "The platform's 4-factor composite rates this"
    )
    # Taxonomy fix (Phase V-DATA-2): was STRONG_CANDIDATE/AVOID, which
    # bull_run_probability_engine.py stopped producing a while back --
    # BULL_RUN stocks (the platform's BEST label) and MARKDOWN stocks were
    # both silently falling through to the bare "else" branch below,
    # getting the least informative thesis of any label. ACCUMULATION had
    # no branch at all either.
    if label == "BULL_RUN":
        thesis = f"Bull Run Score {score:.0f}/100 — {score_meaning} a strong accumulation candidate. "
        if bullish_signals:
            thesis += f"Dominant drivers: {', '.join(bullish_signals[:3])}."
        if bearish_signals:
            thesis += f" Risks to monitor: {', '.join(bearish_signals[:2])}."
    elif label == "EMERGING":
        thesis = f"Bull Run Score {score:.0f}/100 — early-stage opportunity. {score_meaning} an emerging setup. "
        if bullish_signals:
            thesis += f"Building signals: {', '.join(bullish_signals[:2])}."
        if bearish_signals:
            thesis += f" Not yet confirmed because: {', '.join(bearish_signals[:2])}."
    elif label == "ACCUMULATION":
        thesis = f"Bull Run Score {score:.0f}/100 — quiet institutional base-building. {score_meaning} early accumulation, before broad price momentum. "
        if bullish_signals:
            thesis += f"Supporting signals: {', '.join(bullish_signals[:2])}. "
        if bearish_signals:
            thesis += f"Watch for: {', '.join(bearish_signals[:2])}."
    elif label in ("MARKDOWN", "NEUTRAL"):
        thesis = f"Bull Run Score {score:.0f}/100 — "
        if label == "MARKDOWN":
            thesis += "caution advised — declining trend. "
        else:
            thesis += "no actionable signal. "
        # Conflict resolution: explain why bearish dominates despite bullish signals
        if bullish_signals and bearish_signals:
            thesis += (
                f"Despite {', '.join(bullish_signals[:2])}, the call is driven by: "
                f"{', '.join(bearish_signals[:3])}. "
                "Price trend and technical structure outweigh ownership signals in the model weighting."
            )
        elif bearish_signals:
            thesis += f"Primary drag: {', '.join(bearish_signals[:3])}."
    elif label == "WATCHLIST":
        thesis = f"Bull Run Score {score:.0f}/100 — on watch. Interesting setup but needs confirmation. "
        if bullish_signals:
            thesis += f"Positives: {', '.join(bullish_signals[:2])}. "
        if bearish_signals:
            thesis += f"Blockers: {', '.join(bearish_signals[:2])}."
    else:
        thesis = f"Bull Run Score {score:.0f}/100."

    if ml_bull is not None:
        thesis += f" ML Bull Run Rating: {ml_bull:.0f}/100 (XGBoost+LightGBM ensemble trained on price + flow + F&O patterns)."
    insights.append(thesis)

    # ════════════════════════════════════════════════════════════════════════════
    # 2 — ACTIONABLE LEVELS: support, resistance, key DMA crossovers
    # ════════════════════════════════════════════════════════════════════════════
    if close and dma_200 and high_52w and low_52w:
        resistance = []
        support    = []

        # Resistance: 200DMA (if price below), 52W high
        if vs_200 is not None and vs_200 < 0 and dma_200:
            resistance.append(f"200DMA at Rs {dma_200:,.0f}")
        if vs_50 is not None and vs_50 < 0 and dma_50:
            resistance.append(f"50DMA at Rs {dma_50:,.0f}")
        if high_52w:
            resistance.append(f"52W high Rs {high_52w:,.0f}")

        # Support: 200DMA (if price above), 52W low
        if vs_200 is not None and vs_200 > 0 and dma_200:
            support.append(f"200DMA Rs {dma_200:,.0f}")
        if low_52w:
            support.append(f"52W low Rs {low_52w:,.0f}")

        level_parts = []
        if resistance:
            level_parts.append(f"Resistance: {' → '.join(resistance[:2])}")
        if support:
            level_parts.append(f"Support: {' → '.join(support[:2])}")

        if level_parts:
            trend_note = {
                "STRONG_UPTREND": "Strong uptrend intact",
                "UPTREND":        "Uptrend in place",
                "CONSOLIDATING":  "Consolidating — direction unclear",
                "DOWNTREND":      "Downtrend — avoid fresh buys until price reclaims 200DMA",
                "STRONG_DOWNTREND": "Strong downtrend — high-risk zone",
            }.get(trend, "")
            level_str = " | ".join(level_parts)
            if trend_note:
                insights.append(f"Key levels: {level_str}. Trend: {trend_note}.")
            else:
                insights.append(f"Key levels: {level_str}.")

    # ════════════════════════════════════════════════════════════════════════════
    # 3 — VALUATION + QUALITY (P/E, ROE, ROCE with context)
    # ════════════════════════════════════════════════════════════════════════════
    val_parts = []
    if pe is not None:
        pe_context = (
            "cheap vs sector average of 20-25x" if pe < 15
            else "in-line with market" if pe < 25
            else "premium — growth must justify it"
        )
        val_parts.append(f"P/E {pe:.1f}x ({pe_context})")
    if roe is not None:
        roe_note = "strong capital efficiency" if roe >= 15 else "below-par returns on equity"
        val_parts.append(f"ROE {roe:.1f}% ({roe_note})")
    if roce is not None:
        roce_note = "good capital allocation" if roce >= 12 else "marginal returns on capital"
        val_parts.append(f"ROCE {roce:.1f}% ({roce_note})")
    if opm is not None:
        opm_note = "healthy margins" if opm >= 15 else "thin margins — cost-sensitive"
        val_parts.append(f"OPM {opm:.1f}% ({opm_note})")

    if val_parts:
        val_str = " | ".join(val_parts)
        if yoy_profit is not None:
            profit_dir = f"Profit {'up' if yoy_profit >= 0 else 'down'} {abs(yoy_profit):.0f}% YoY"
            if sales_cagr is not None:
                profit_dir += f", revenue CAGR {sales_cagr:.0f}% over available history"
            insights.append(f"Valuation: {val_str}. {profit_dir}.")
        else:
            insights.append(f"Valuation: {val_str}.")

    # ════════════════════════════════════════════════════════════════════════════
    # 4 — INSTITUTIONAL FLOW (with conflict context if verdict is bearish)
    # ════════════════════════════════════════════════════════════════════════════
    if fii_d is not None or dii_d is not None:
        flow_parts = []
        if fii_d is not None:
            dir_fii = f"+{fii_d:.2f}%" if fii_d >= 0 else f"{fii_d:.2f}%"
            flow_parts.append(f"FII {dir_fii}")
        if dii_d is not None:
            dir_dii = f"+{dii_d:.2f}%" if dii_d >= 0 else f"{dii_d:.2f}%"
            flow_parts.append(f"DII {dir_dii}")
        if pro_d is not None and abs(pro_d) > 0.1:
            dir_pro = f"+{pro_d:.2f}%" if pro_d >= 0 else f"{pro_d:.2f}%"
            flow_parts.append(f"Promoter {dir_pro}")

        flow_str = ", ".join(flow_parts) + f" in {period_lbl}" if period_lbl else ", ".join(flow_parts)
        shp = shareholding
        stake_str = ""
        if shp.get("fii_pct") and shp.get("dii_pct"):
            stake_str = f" (current stake: FII {shp['fii_pct']:.1f}%, DII {shp['dii_pct']:.1f}%)"

        # Context: if bullish flow but bearish verdict, explain it
        if (fii_d is not None and fii_d > 0.2 or dii_d is not None and dii_d > 0.2) and label in ("MARKDOWN", "NEUTRAL"):
            insights.append(
                f"Ownership flow: {flow_str}{stake_str}. "
                "Note: institutional buying is a positive but lagging signal — "
                "funds accumulate over months while price can continue falling. "
                "The model weights current price trend higher than ownership delta."
            )
        elif flow_parts:
            interp = (
                "Both camps accumulating — very strong conviction signal."
                if (fii_d or 0) > 0.3 and (dii_d or 0) > 0.3
                else "Smart money reducing exposure — watch closely."
                if (fii_d or 0) < -0.3
                else "Selective institutional interest."
            )
            insights.append(f"Ownership flow: {flow_str}{stake_str}. {interp}")

    # ════════════════════════════════════════════════════════════════════════════
    # 5 — SEGMENT / SECTOR CATALYSTS
    # ════════════════════════════════════════════════════════════════════════════
    segment_map = {
        "ENERGY":       ("O2C refining margins, Jio subscriber growth (target 700M users), Retail store expansion, and New Energy capex timeline", "Key triggers: Jio tariff hikes, O2C GRM recovery, Reliance Retail IPO timeline."),
        "BANKING":      ("NIM trajectory, GNPA ratio, credit growth, and RBI policy", "Key triggers: rate cut cycle, credit demand, asset quality quarterly prints."),
        "IT":           ("deal wins, attrition rates, and discretionary spend recovery", "Key triggers: US tech budget commentary and deal TCV guidance."),
        "PHARMA":       ("US FDA approvals, ANDA pipeline, and India formulation growth", "Key triggers: USFDA inspection outcomes and US generic pricing."),
        "AUTO":         ("EV transition pace, volume growth, and margin expansion", "Key triggers: quarterly volume data and EV launch timelines."),
        "FMCG":         ("rural demand recovery, volume growth, and gross margin expansion", "Key triggers: monsoon quality, CPI print, and raw material costs."),
        "METALS":       ("global commodity prices, China demand, and domestic infrastructure spend", "Key triggers: LME price moves and government capex data."),
        "INFRASTRUCTURE": ("order inflows, execution pace, and working capital cycle", "Key triggers: government capex allocation and project award announcements."),
        "TELECOM":      ("ARPU growth, subscriber additions, and 5G monetisation", "Key triggers: tariff revision cycle and spectrum auction outcomes."),
    }
    seg_data = segment_map.get(sector)
    if seg_data:
        drivers, triggers = seg_data
        insights.append(f"Business drivers ({sector}): Performance tracks {drivers}. {triggers}")

    # ════════════════════════════════════════════════════════════════════════════
    # 6 — F&O + 1-YEAR RETURN CONTEXT (concise)
    # ════════════════════════════════════════════════════════════════════════════
    fno_mgmt_parts = []
    if oi_signal == "LONG_BUILDUP":
        fno_mgmt_parts.append("F&O: Long Buildup — descriptive price/OI direction on the selected contract")
    elif oi_signal == "SHORT_BUILDUP":
        fno_mgmt_parts.append("F&O: Short Buildup — descriptive price/OI direction on the selected contract")
    elif oi_signal == "SHORT_COVERING":
        fno_mgmt_parts.append("F&O: Short Covering — descriptive price/OI direction on the selected contract")
    elif oi_signal == "LONG_UNWINDING":
        fno_mgmt_parts.append("F&O: Long Unwinding — descriptive price/OI direction on the selected contract")

    if mgmt_label:
        mgmt_map = {
            "STRONG_BULLISH": "Management tone: strongly positive (recent announcements bullish)",
            "BULLISH":        "Management tone: positive",
            "NEUTRAL":        "Management tone: neutral",
            "BEARISH":        "Management tone: cautious",
        }
        mgmt_note = mgmt_map.get(mgmt_label)
        if mgmt_note:
            fno_mgmt_parts.append(mgmt_note)

    if ret365 is not None:
        worth = 1 + ret365 / 100
        if ret365 >= 30:
            fno_mgmt_parts.append(f"1Y return: +{ret365:.0f}% (Rs 1L → Rs {worth:.1f}L)")
        elif ret365 >= 0:
            fno_mgmt_parts.append(f"1Y return: +{ret365:.0f}% (below Nifty if <15%)")
        else:
            fno_mgmt_parts.append(f"1Y return: {ret365:.0f}% (capital erosion — requires strong recovery thesis)")

    if fno_mgmt_parts:
        insights.append(" | ".join(fno_mgmt_parts) + ".")

    return insights[:8]


def _build_structured_thesis(sym: str, row, fundamentals: dict, technical: dict,
                              shareholding: dict, holding_trends: list, fno: dict,
                              management: dict | None = None,
                              ml_scores: dict | None = None) -> dict:
    """Return structured thesis dict: verdict badge + signal chips + conflict note."""
    if management is None:
        management = {}
    if ml_scores is None:
        ml_scores = {}

    label      = str(row.get("label", ""))
    score      = float(row.get("bull_run_score", 0) or 0)
    ret365     = _safe(row.get("ret_365d"))
    vs_200     = technical.get("vs_dma_200")
    val_label  = fundamentals.get("valuation_label", "")
    oi_signal  = fno.get("oi_signal", "")
    mgmt_label = management.get("management_label", "")
    ml_bull    = ml_scores.get("ml_bull_run_score")

    fii_d = dii_d = pro_d = None
    if holding_trends:
        latest     = holding_trends[-1]
        fii_d      = latest.get("fii_delta")
        dii_d      = latest.get("dii_delta")
        pro_d      = latest.get("promoter_delta")

    bull_signals: list[str] = []
    bear_signals: list[str] = []

    if dii_d is not None and dii_d > 0.2:
        bull_signals.append(f"DII buying (+{dii_d:.2f}%)")
    if fii_d is not None and fii_d > 0.2:
        bull_signals.append(f"FII accumulation (+{fii_d:.2f}%)")
    if pro_d is not None and pro_d > 0.3:
        bull_signals.append(f"Promoter buying (+{pro_d:.2f}%)")
    if mgmt_label in ("BULLISH", "STRONG_BULLISH"):
        bull_signals.append("Positive management tone")
    if oi_signal == "LONG_BUILDUP":
        bull_signals.append("F&O long buildup")
    if oi_signal == "SHORT_COVERING":
        bull_signals.append("Short covering")
    if vs_200 is not None and vs_200 > 5:
        bull_signals.append(f"Price +{vs_200:.0f}% above 200DMA")
    if ret365 is not None and ret365 > 20:
        bull_signals.append(f"+{ret365:.0f}% 1Y return")

    if fii_d is not None and fii_d < -0.3:
        bear_signals.append(f"FII exit (-{abs(fii_d):.2f}%)")
    if vs_200 is not None and vs_200 < -8:
        bear_signals.append(f"Price {abs(vs_200):.0f}% below 200DMA")
    if ret365 is not None and ret365 < -15:
        bear_signals.append(f"{abs(ret365):.0f}% decline (1Y)")
    if oi_signal == "SHORT_BUILDUP":
        bear_signals.append("F&O short buildup")
    if val_label == "EXPENSIVE":
        bear_signals.append("Stretched valuation")
    if pro_d is not None and pro_d < -0.5:
        bear_signals.append(f"Promoter selling ({pro_d:.2f}%)")

    conflict_note = ""
    if bull_signals and bear_signals and label in ("MARKDOWN", "NEUTRAL", "WATCHLIST"):
        conflict_note = (
            f"Despite {bull_signals[0].lower()}, the model is cautious because "
            f"{', '.join(s.lower() for s in bear_signals[:2])}. "
            "Price trend and technicals carry more weight than ownership changes in the current regime."
        )
    elif bull_signals and label in ("BULL_RUN", "EMERGING") and bear_signals:
        conflict_note = (
            f"Risk to monitor: {bear_signals[0].lower()}. "
            "Positive thesis holds while price stays above key support."
        )

    dominant = ""
    if label in ("BULL_RUN", "EMERGING", "WATCHLIST"):
        components = {
            "Price Momentum": float(row.get("price_score",       0) or 0),
            "Sector Flow":    float(row.get("sector_flow_score", 0) or 0),
            "Block Deals":    float(row.get("deal_score",        0) or 0),
            "Corp Events":    float(row.get("corporate_score",   0) or 0),
        }
        dominant_key = max(components, key=lambda k: components[k])
        dominant = f"{dominant_key} ({components[dominant_key]:.0f}/100) is the primary driver"

    signal_count = len(bull_signals) + len(bear_signals)
    confidence   = "HIGH" if signal_count >= 4 else "MEDIUM" if signal_count >= 2 else "LOW"

    ml_note = ""
    if ml_bull is not None:
        ml_note = f"ML ensemble (XGBoost + LightGBM, 24 features): {ml_bull:.0f}/100"

    return {
        "verdict":          label,
        "score":            round(score, 1),
        "bull_signals":     bull_signals,
        "bear_signals":     bear_signals,
        "conflict_note":    conflict_note,
        "dominant_factor":  dominant,
        "confidence":       confidence,
        "ml_note":          ml_note,
    }


router = APIRouter(prefix="/api/stocks", tags=["stocks"])


def _enrich_bulk(df: pd.DataFrame) -> pd.DataFrame:
    """Merge technical / F&O / ML / conviction columns into a bulk stock dataframe."""
    tech_df = data_loader.get("technical")
    if tech_df is not None:
        cols = [c for c in ["symbol", "trend_signal", "vs_dma_50", "vs_dma_200", "prox_52w_high"] if c in tech_df.columns]
        df = df.merge(tech_df[cols], on="symbol", how="left")

    # Phase WL-1: watchlist decision metrics (RVOL, RS vs NIFTY, delivery 5d)
    wm_df = data_loader.get("watchlist_metrics")
    if wm_df is not None and "symbol" in wm_df.columns:
        wm_cols = [c for c in ["symbol", "rvol", "rs_30d", "delivery_5d_pct"] if c in wm_df.columns]
        df = df.merge(wm_df[wm_cols], on="symbol", how="left")

    fno_df = data_loader.get("fno_intel")
    if fno_df is not None and "symbol" in fno_df.columns and "oi_signal" in fno_df.columns:
        df = df.merge(fno_df[["symbol", "oi_signal"]], on="symbol", how="left")

    ml_df = data_loader.get("ml_scores")
    if ml_df is not None:
        ml_cols = [c for c in ["symbol", "ml_bull_run_score", "accumulation_score"] if c in ml_df.columns]
        df = df.merge(ml_df[ml_cols], on="symbol", how="left")

    fwd_df = data_loader.get("fwd_return_scores")
    if fwd_df is not None and "symbol" in fwd_df.columns and "forward_return_score" in fwd_df.columns:
        df = df.merge(fwd_df[["symbol", "forward_return_score"]], on="symbol", how="left")

    conv_df = data_loader.get("trade_conviction")
    if conv_df is not None and "symbol" in conv_df.columns:
        conv_cols = ["symbol"]
        if "score" in conv_df.columns:
            conv_cols.append("score")
        if "action" in conv_df.columns:
            conv_cols.append("action")
        merged = df.merge(conv_df[conv_cols], on="symbol", how="left")
        if "score" in conv_df.columns:
            merged = merged.rename(columns={"score": "conviction_score"})
        df = merged

    return df


@router.get("/announcement-summary")
def get_announcement_summary(
    pdf_url: str = Query(..., description="Full NSE archive PDF URL"),
    seq_id:  str = Query("", description="Announcement seq_id for caching"),
    title:   str = Query("", description="Announcement title for context"),
    mode:    str = Query("", description="Optional style: 'two_line' for a 2-line symbol/lifecycle summary"),
):
    """
    Fetch an NSE announcement PDF, extract text, and return an AI-generated
    crux summary. Results are cached by seq_id/mode to avoid repeated LLM calls.
    """
    two_line = str(mode or "").strip().lower() == "two_line"
    cache_key = (seq_id.strip() or pdf_url) + ("|two_line" if two_line else "")

    # Serve from cache if available
    with _summary_lock:
        if cache_key in _summary_cache:
            return {"summary": _summary_cache[cache_key], "cached": True}

    # ── 1. Fetch PDF ──────────────────────────────────────────────────────────
    try:
        import requests
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120",
            "Accept": "application/pdf,*/*",
            "Referer": "https://www.nseindia.com/",
        }
        r = requests.get(pdf_url, headers=headers, timeout=20)
        r.raise_for_status()
        pdf_bytes = r.content
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not fetch PDF: {exc}")

    # ── 2. Extract text ───────────────────────────────────────────────────────
    try:
        import pdfplumber, io
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            pages_text = []
            for page in pdf.pages[:6]:          # first 6 pages is enough
                t = page.extract_text() or ""
                pages_text.append(t)
            raw_text = "\n".join(pages_text).strip()
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"PDF text extraction failed: {exc}")

    if not raw_text:
        raise HTTPException(status_code=422, detail="PDF has no extractable text (may be scanned image)")

    # Trim to ~3500 chars to stay within LLM context
    text_chunk = raw_text[:3500]

    # ── 3. Call LLM ───────────────────────────────────────────────────────────
    try:
        import sys
        from pathlib import Path as _P
        sys.path.insert(0, str(_P(__file__).resolve().parent.parent.parent))
        from engines.common.llm_client import call_llm
    except ImportError:
        raise HTTPException(status_code=503, detail="LLM client not available")

    if two_line:
        system_prompt = (
            "You summarise an NSE corporate filing about a stock's symbol, name, ISIN or corporate lifecycle change "
            "(renaming, merger, demerger, takeover, delisting, etc.) for a retail investor. "
            "Respond in EXACTLY TWO short lines and nothing else. No intro, no heading labels, no outro:\n"
            "Line 1: What changed - old symbol/name to new symbol/name, event type and effective date if stated in the filing.\n"
            "Line 2: Why it matters - one sentence on the impact for shareholders or how it helps trace this stock's history.\n"
            "Use plain language, be factual, do not invent details that are not in the filing."
        )
    else:
        system_prompt = (
            "You summarise NSE corporate announcements for retail investors aged 15 and above who understand basic concepts "
            "like profit, shares, and debt but are not finance professionals. "
            "Given the text of an NSE filing, respond with exactly three labelled points — no intro line, no outro: "
            "**What happened:** One or two sentences. State the specific event with key numbers, dates, or counterparty names from the document. "
            "**What this means for the company:** One or two sentences. Explain the business or financial impact in plain terms — revenue, costs, debt, leadership, growth, etc. "
            "**Why you should care:** One or two sentences. Tell a shareholder what changed in the outlook, or whether this is good, bad, or neutral news and what to watch. "
            "Use clear, direct language. Avoid dense jargon but do not over-simplify. No filler phrases."
        )
    user_prompt = f"Announcement title: {title}\n\nPDF content:\n{text_chunk}"

    summary = call_llm(system=system_prompt, user=user_prompt, max_tokens=300, temperature=0.1)

    if not summary:
        raise HTTPException(status_code=503, detail="LLM providers unavailable — try again shortly")

    # ── 4. Cache and return ───────────────────────────────────────────────────
    with _summary_lock:
        _summary_cache[cache_key] = summary
        _save_summary_cache()

    return {"summary": summary, "cached": False}


@router.get("/news-article-summary")
def get_news_article_summary(
    url:        str = Query(..., description="Full article URL"),
    article_id: str = Query("",  description="Unique article ID for caching"),
    headline:   str = Query("",  description="Article headline for context"),
    themes:     str = Query("",  description="Comma-separated themes for context"),
):
    """
    Fetch a news article, extract its text, and return a plain-English AI summary.
    Falls back to headline+themes if the article cannot be scraped.
    Results cached by article_id.
    """
    cache_key = article_id.strip() or url
    with _news_lock:
        if cache_key in _news_cache:
            return {"summary": _news_cache[cache_key], "cached": True}

    # ── 1. Fetch article HTML ─────────────────────────────────────────────────
    article_text = ""
    try:
        import requests
        from bs4 import BeautifulSoup
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,*/*",
            "Accept-Language": "en-US,en;q=0.9",
        }
        r = requests.get(url, headers=headers, timeout=15)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        # Remove noise
        for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
            tag.decompose()
        # Extract paragraphs
        paragraphs = [p.get_text(strip=True) for p in soup.find_all("p") if len(p.get_text(strip=True)) > 60]
        article_text = " ".join(paragraphs[:30])[:4000]
    except Exception:
        article_text = ""  # fall back to headline-only context

    # ── 2. Build LLM prompt ───────────────────────────────────────────────────
    try:
        import sys
        from pathlib import Path as _P
        sys.path.insert(0, str(_P(__file__).resolve().parent.parent.parent))
        from engines.common.llm_client import call_llm
    except ImportError:
        raise HTTPException(status_code=503, detail="LLM client not available")

    if article_text:
        user_prompt = f"Headline: {headline}\nThemes: {themes}\n\nArticle text:\n{article_text}"
    else:
        user_prompt = f"Headline: {headline}\nThemes: {themes}\n\n(Full article text could not be retrieved. Summarise based on the headline and themes only.)"

    system_prompt = (
        "You summarise financial news articles for retail investors aged 15 and above who understand basic concepts "
        "like profit, shares, and markets but are not finance professionals. "
        "Respond with exactly three labelled points — no intro line, no outro: "
        "**What happened:** One or two sentences. State the specific event with key numbers, dates, or names. "
        "**What this means for the company:** One or two sentences. Explain the business or financial impact in plain terms. "
        "**Why you should care:** One or two sentences. Tell a shareholder what changed in the outlook or what to watch next. "
        "Use clear, direct language. No jargon without explanation. No filler phrases."
    )

    summary = call_llm(system=system_prompt, user=user_prompt, max_tokens=300, temperature=0.1)
    if not summary:
        raise HTTPException(status_code=503, detail="LLM returned empty response")

    with _news_lock:
        _news_cache[cache_key] = summary
        _save_news_cache()

    return {"summary": summary, "cached": False}


@router.get("/watchlist")
def get_watchlist(label: str = "EMERGING", limit: int = 50):
    # EMERGING label: use pre-filtered watchlist CSV (faster); other labels: full bull_run dataset
    if label == "EMERGING":
        df = data_loader.get("bull_run_watchlist")
        if df is None or df.empty:
            raise HTTPException(status_code=503, detail="bull_run_watchlist not loaded")
        filtered = df if label == "ALL" else df[df["label"] == label]
    else:
        df = data_loader.get("bull_run")
        if df is None or df.empty:
            raise HTTPException(status_code=503, detail="bull_run_probability not loaded")
        filtered = df if label == "ALL" else df[df["label"] == label]

    filtered = filtered.nlargest(limit, "bull_run_score")
    filtered = _enrich_bulk(filtered)
    return {
        "label": label,
        "count": len(filtered),
        "stocks": _clean(filtered.to_dict(orient="records")),
    }


@router.get("")
def get_all_stocks(
    label: str = Query(None, description="Filter by label (BULL_RUN, EMERGING, WATCHLIST, NEUTRAL, ACCUMULATION, MARKDOWN)"),
    sector: str = Query(None),
    page: int = 1,
    per_page: int = 100,
):
    df = data_loader.get("bull_run")
    if df is None or df.empty:
        raise HTTPException(status_code=503, detail="bull_run_probability not loaded")

    if label:
        df = df[df["label"] == label]
    if sector:
        df = df[df["sector"].str.upper() == sector.upper()]

    df = df.sort_values("bull_run_score", ascending=False)
    total = len(df)
    start = (page - 1) * per_page
    page_df = _enrich_bulk(df.iloc[start: start + per_page].copy())

    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "stocks": _clean(page_df.to_dict(orient="records")),
    }


def _trust_out_of_scope_detail(sym: str) -> str | None:
    """Return an explicit out-of-scope message for REIT/InvIT trust units.

    Trust units (REITs/InvITs) are not part of the equity master / equity
    series and have no equity stock page.  They must fail with an explicit
    state instead of a silent generic 404.
    """
    name = ""
    try:
        cls = pd.read_csv(
            "data/reference/company_classification_v5.csv",
            dtype=str,
            usecols=["SYMBOL", "COMPANY_NAME"],
        )
        hit = cls[cls["SYMBOL"].astype(str).str.upper() == sym]
        if not hit.empty:
            name = str(hit.iloc[0].get("COMPANY_NAME") or "")
    except (OSError, ValueError, KeyError):
        pass
    tokens = ("reit", "invit", "real estate trust", "infrastructure trust", "highways trust", "office parks")
    lower = name.lower()
    if sym in {"BIRET", "EMBASSY", "MINDSPACE", "NXST", "PGINVIT", "INDIGRID", "IRBINVIT", "CUBEINVIT"} or any(t in lower for t in tokens):
        label = name or sym
        kind = "InvIT" if ("invit" in lower or "infrastructure trust" in lower or "highways trust" in lower) else "REIT"
        return (
            f"Symbol '{sym}' ({label}) is a {kind}/trust unit and is out of scope "
            "for the equity stock page (N/A)."
        )
    return None


# ─── Symbol / corporate lifecycle history derived from announcements ──────────
# Same source and evidence chain as the Governance Signal card: company
# announcements (already ingested) -> matching NSE filing PDF -> optional AI
# 2-line summary.  Nothing is downloaded or stored locally for this card.

_LIFECYCLE_SCAN_RE = re.compile(
    r"(?:symbol|trading\s+symbol).{0,120}(?:chang|renam)"
    r"|(?:chang|renam).{0,120}(?:symbol|trading\s+symbol)"
    r"|\bchange\s+of\s+name\b|\bchange\s+in\s+(?:the\s+)?name\b"
    r"|\bname\s+(?:of\s+the\s+company|and\s+symbol|has\s+been\s+changed|will\s+be\s+changed|shall\s+be\s+changed)\b"
    r"|\bcompany\s+name\b.{0,60}\bchang"
    r"|\bnew\s+isin\b|\bisin\b.{0,100}\b(?:chang|replac)"
    r"|\bdelist\w*\b|\bremoval\s+from\s+trading\b"
    r"|\bmerger\b|\bamalgamat\w*\b|\bdemerger\b|\bscheme\s+of\s+arrangement\b|\bspin[- ]?off\b"
    r"|\bopen\s+offer\b|\btakeover\s+offer\b|\bcompulsory\s+acquisition\b",
    re.I,
)
_LIFECYCLE_SYMBOL_RE = re.compile(
    r"\b(?:symbol|trading\s+symbol)\b.{0,120}\b(?:chang\w*|renam\w*)\b"
    r"|\b(?:chang\w*|renam\w*)\b.{0,120}\b(?:symbol|trading\s+symbol)\b"
    r"|\bsymbol\s+of\b.{0,120}\b(?:will\s+be\s+|be\s+)?changed\b",
    re.I,
)
_LIFECYCLE_NAME_RE = re.compile(
    r"\bname\s+of\s+the\s+company\b|\bname\s+and\s+symbol\b"
    r"|\bchange\s+of\s+name\b|\bchange\s+in\s+(?:the\s+)?name\b"
    r"|\bname\s+(?:has\s+been|will\s+be|shall\s+be|is)\s+changed\b"
    r"|\bcompany\s+name\b.{0,60}\bchang",
    re.I,
)
_LIFECYCLE_ISIN_RE = re.compile(r"\bnew\s+isin\b|\bisin\b.{0,100}\b(?:chang\w*|replac\w*)\b", re.I)
_LIFECYCLE_DELIST_RE = re.compile(r"\bdelist\w*\b|\bremoval\s+from\s+trading\b", re.I)
_LIFECYCLE_MERGER_RE = re.compile(r"\bmerger\b|\bamalgamat\w*\b|\bdemerger\b|\bscheme\s+of\s+arrangement\b|\bspin[- ]?off\b", re.I)
_LIFECYCLE_TAKEOVER_RE = re.compile(r"\bopen\s+offer\b|\btakeover\s+offer\b|\bcompulsory\s+acquisition\b", re.I)
_SYMBOL_PAIR_RE = re.compile(r"\bfrom\s+([A-Z0-9][A-Z0-9&\-]{1,24})\s+to\s+([A-Z0-9][A-Z0-9&\-]{1,24})\b", re.I)

_LIFECYCLE_CAND_CACHE: dict = {"ts": 0.0, "df": None}
_SYMBOL_HISTORY_RESULT_CACHE: dict[str, tuple[float, list[dict]]] = {}
_SYMBOL_HISTORY_LOCK = threading.Lock()


def _classify_lifecycle_event(text: str) -> str | None:
    blob = str(text or "")
    if _LIFECYCLE_ISIN_RE.search(blob):
        return "ISIN_CHANGE"
    if _LIFECYCLE_DELIST_RE.search(blob):
        return "DELISTING"
    if _LIFECYCLE_MERGER_RE.search(blob):
        return "MERGER_DEMERGER"
    if _LIFECYCLE_TAKEOVER_RE.search(blob):
        return "TAKEOVER"
    sym = bool(_LIFECYCLE_SYMBOL_RE.search(blob))
    name = bool(_LIFECYCLE_NAME_RE.search(blob))
    if sym and name:
        return "NAME_SYMBOL_CHANGE"
    if sym:
        return "SYMBOL_CHANGE"
    if name:
        return "NAME_CHANGE"
    return None


def _extract_symbol_pair(text: str) -> tuple[str | None, str | None]:
    for m in _SYMBOL_PAIR_RE.finditer(str(text or "")):
        old, new = m.group(1).upper(), m.group(2).upper()
        if old != new:
            return old, new
    return None, None


def _build_symbol_history_from_df(ann: pd.DataFrame | None, symbol: str, limit: int = 10) -> list[dict]:
    """Derive symbol/name/ISIN/lifecycle history for ``symbol`` from announcements."""
    sym = str(symbol or "").strip().upper()
    if ann is None or getattr(ann, "empty", True) or not sym:
        return []
    df = ann.copy()
    for col in ("symbol", "date", "announcement_type", "title_snippet", "desc_raw", "seq_id", "pdf_url"):
        if col not in df.columns:
            df[col] = ""
    sym_s = df["symbol"].fillna("").astype(str).str.strip().str.upper()
    title = df["title_snippet"].fillna("").astype(str)
    desc = df["desc_raw"].fillna("").astype(str)
    text = title + " | " + desc

    # Own-symbol filings or filings that mention this symbol (covers a new
    # symbol referenced in an announcement filed under the old symbol).
    sym_re = rf"(?<![A-Z0-9]){re.escape(sym)}(?![A-Z0-9])"
    own = sym_s == sym
    mention = text.str.contains(sym_re, case=False, regex=True, na=False)
    rows = df[own | mention].copy()
    if rows.empty:
        return []

    # Keep only rows whose text is a lifecycle/symbol/name change filing.
    mask = text[rows.index].str.contains(_LIFECYCLE_SCAN_RE, case=False, regex=True, na=False)
    rows = rows[mask].copy()
    if rows.empty:
        return []

    # Deduplicate by seq_id (NSE feeds repeat rows); fall back to date/url/text.
    seq_key = rows["seq_id"].astype(str).str.strip()
    pdf_key = rows["pdf_url"].fillna("").astype(str).str.strip()
    date_key = rows["date"].fillna("").astype(str).str.strip().str[:10]
    title_key = rows["title_snippet"].fillna("").astype(str).str.strip().str[:160]
    rows["_k"] = seq_key.where(~seq_key.isin(["", "nan", "None"]),
                               date_key + "|" + pdf_key + "|" + title_key)
    rows = rows.sort_values("date", ascending=False).drop_duplicates("_k", keep="first")

    events: list[dict] = []
    for _, r in rows.head(limit).iterrows():
        t_clean = _clean_ann_text(str(r.get("title_snippet", "")))
        d_clean = _clean_ann_text(str(r.get("desc_raw", "")))
        blob = f"{d_clean} | {t_clean}"
        event_type = _classify_lifecycle_event(blob)
        if not event_type:
            continue
        headline, description = (t_clean, d_clean) if len(t_clean) >= len(d_clean) else (d_clean, t_clean)
        old_sym, new_sym = _extract_symbol_pair(blob)
        pdf_url = str(r.get("pdf_url", "") or "").strip()
        if pdf_url in ("", "nan", "None"):
            pdf_url = ""
        events.append({
            "date": str(r.get("date", ""))[:10],
            "event_type": event_type,
            "old_symbol": old_sym,
            "new_symbol": new_sym,
            "headline": headline[:300],
            "description": description[:300],
            "announcement_type": str(r.get("announcement_type", "") or ""),
            "seq_id": str(r.get("seq_id", "") or ""),
            "pdf_url": pdf_url or None,
            "source": "NSE announcement",
        })
    return events


def _lifecycle_announcements() -> pd.DataFrame | None:
    """Small cached subset of announcements that look like lifecycle filings."""
    global _LIFECYCLE_CAND_CACHE
    now = time.time()
    if _LIFECYCLE_CAND_CACHE["df"] is not None and now - _LIFECYCLE_CAND_CACHE["ts"] < 300:
        return _LIFECYCLE_CAND_CACHE["df"]
    ann = data_loader.get("announcements")
    if ann is None or getattr(ann, "empty", True):
        # Fallback for standalone/test processes where DataLoader has not been
        # initialised yet; the backend runtime normally serves this from cache.
        try:
            from engines.common import config as _cfg
            p = Path(_cfg.INTELLIGENCE_DIR) / "company_announcements.csv"
            if p.exists():
                ann = pd.read_csv(p, low_memory=False)
        except Exception:
            ann = None
    if ann is None or getattr(ann, "empty", True):
        return None
    title = ann.get("title_snippet", pd.Series("", index=ann.index)).fillna("").astype(str)
    desc = ann.get("desc_raw", pd.Series("", index=ann.index)).fillna("").astype(str)
    text = title + " | " + desc
    cand = ann[text.str.contains(_LIFECYCLE_SCAN_RE, case=False, regex=True, na=False)].copy()
    _LIFECYCLE_CAND_CACHE = {"ts": now, "df": cand}
    return cand


def _build_symbol_history(symbol: str) -> list[dict]:
    sym = str(symbol or "").strip().upper()
    if not sym:
        return []
    now = time.time()
    with _SYMBOL_HISTORY_LOCK:
        cached = _SYMBOL_HISTORY_RESULT_CACHE.get(sym)
        if cached and now - cached[0] < 300:
            return cached[1]
    events = _build_symbol_history_from_df(_lifecycle_announcements(), sym)
    with _SYMBOL_HISTORY_LOCK:
        _SYMBOL_HISTORY_RESULT_CACHE[sym] = (now, events)
    return events


@router.get("/{symbol}")
def get_stock_detail(symbol: str):
    bull_df = data_loader.get("bull_run")
    sym = symbol.upper()
    matched = (
        bull_df[bull_df["symbol"].str.upper() == sym]
        if bull_df is not None and not bull_df.empty
        else pd.DataFrame()
    )
    if matched.empty:
        # The equity master is the identity/universe authority.  A missing
        # legacy bull-run row must not make otherwise available price or
        # technical intelligence look like an unknown symbol.
        master_path = Path("data/NSE/equity_master/equity_master.csv")
        try:
            master = pd.read_csv(master_path, dtype=str, usecols=["SYMBOL"])
            known = master[master["SYMBOL"].astype(str).str.upper() == sym]
        except (OSError, ValueError, KeyError):
            known = pd.DataFrame()
        if known.empty:
            if bull_df is None or bull_df.empty:
                raise HTTPException(status_code=503, detail="stock identity sources not loaded")
            out_of_scope = _trust_out_of_scope_detail(sym)
            if out_of_scope:
                raise HTTPException(status_code=404, detail=out_of_scope)
            raise HTTPException(status_code=404, detail=f"Symbol '{sym}' not found")
        technical_master = data_loader.get("technical")
        technical_row = (
            technical_master[technical_master["symbol"].str.upper() == sym].iloc[0]
            if technical_master is not None
            and not technical_master.empty
            and not technical_master[technical_master["symbol"].str.upper() == sym].empty
            else pd.Series(dtype=object)
        )
        row = pd.Series(
            {
                "symbol": sym,
                "sector": "UNKNOWN",
                "close_now": technical_row.get("close_now"),
                "as_of_date": technical_row.get("as_of_date", ""),
            }
        )
    else:
        row = matched.iloc[0]

    # Deal signals
    deal_df = data_loader.get("deal_signals")
    deal_info = {}
    if deal_df is not None:
        deal_row = deal_df[deal_df["symbol"].str.upper() == sym]
        if not deal_row.empty:
            deal_info = deal_row.iloc[0].to_dict()

    # Corporate confidence
    corp_df = data_loader.get("corporate_confidence")
    corp_info = {}
    if corp_df is not None:
        corp_row = corp_df[corp_df["symbol"].str.upper() == sym]
        if not corp_row.empty:
            corp_info = corp_row.iloc[0].to_dict()

    # Phase 15B — Valuation
    fundamentals: dict = {}
    val_df = data_loader.get("valuation_scores")
    if val_df is not None:
        val_row = val_df[val_df["symbol"].str.upper() == sym]
        if not val_row.empty:
            r = val_row.iloc[0]
            fundamentals = {
                "pe_ratio":         _safe(r.get("pe_ratio")),
                "pb_ratio":         _safe(r.get("pb_ratio")),
                "roe_pct":          _safe(r.get("roe_pct")),
                "net_margin_pct":   _safe(r.get("net_margin_pct")),
                "roe_basis":        str(r.get("roe_basis", "") or ""),
                "pe_basis":         str(r.get("pe_basis", "") or ""),
                "eps_ttm":          _safe(r.get("eps_ttm")),
                "valuation_score":  _safe(r.get("valuation_score")),
                "valuation_label":  str(r.get("valuation_label", "")),
                "revenue_ttm_cr":   _safe(r.get("revenue_ttm_cr")),
                "profit_ttm_cr":    _safe(r.get("profit_ttm_cr")),
                "yoy_revenue_pct":  _safe(r.get("yoy_revenue_pct")),
                "yoy_profit_pct":   _safe(r.get("yoy_profit_pct")),
                "as_of_date":       str(r.get("as_of_date", "")),
                "price_date":       str(r.get("price_date", "") or ""),
                "ttm_contiguous":   bool(r.get("ttm_contiguous")) if pd.notna(r.get("ttm_contiguous")) else None,
                "ttm_status":       str(r.get("ttm_status", "") or ""),
                "ttm_periods":      str(r.get("ttm_periods", "") or ""),
                "ttm_basis":        str(r.get("ttm_basis", "") or ""),
            }

    # Extended fundamentals (market cap, 52W High, quarterly growth)
    close_now_val = _safe(row.get("close_now"))
    qr_df_ref  = data_loader.get("quarterly_results")
    tech_df_ref = data_loader.get("technical")
    fundamentals.update(_extended_fundamentals(sym, close_now_val, qr_df_ref, tech_df_ref))

    # Phase 15B — OPM, ROCE, Book Value, Sales Growth 3Y
    ext_df = data_loader.get("extended_financials")
    if ext_df is not None and "symbol" in ext_df.columns:
        ext_row = ext_df[ext_df["symbol"].str.upper() == sym]
        if not ext_row.empty:
            r = ext_row.iloc[0]
            # Book Value per share
            bvps = _safe(r.get("book_value_per_share"))
            if bvps is not None:
                fundamentals["book_value_per_share"] = bvps
            # OPM
            opm = _safe(r.get("opm_pct"))
            if opm is not None:
                fundamentals["opm_pct"] = opm
            # ROCE
            roce = _safe(r.get("roce_pct"))
            if roce is not None:
                fundamentals["roce_pct"] = roce
            # Sales Growth (CAGR over available history)
            sg = _safe(r.get("sales_growth_cagr_pct"))
            sg_years = _safe(r.get("sales_growth_years"))
            if sg is not None:
                fundamentals["sales_growth_3y_pct"]   = sg
                fundamentals["sales_growth_years"]     = sg_years
            # Additional balance sheet context
            cap_emp = _safe(r.get("capital_employed_cr"))
            if cap_emp is not None:
                fundamentals["capital_employed_cr"] = cap_emp
            total_eq = _safe(r.get("total_equity_cr"))
            if total_eq is not None:
                fundamentals["total_equity_cr"] = total_eq
            # Current-basis share count (reflects bonus/split actions after period end).
            shares_cur = _safe(r.get("shares_cr_current"))
            if shares_cur is not None and shares_cur > 0 and close_now_val:
                fundamentals["shares_outstanding_cr"] = round(shares_cur, 2)
                fundamentals["market_cap_cr"] = round(close_now_val * shares_cur, 0)
            fundamentals["extended_as_of_date"] = str(r.get("as_of_date", "") or "")
            fundamentals["balance_sheet_basis"] = str(r.get("basis", "") or "")

    # Sector-aware fundamentals note — banks/NBFCs file XBRL under IndAS Banking
    # taxonomy (Net Interest Income, NIM, etc.) which Phase 15 doesn't parse yet.
    _BANKING_SECTORS = {"BANKING", "BANK", "FINANCIAL SERVICES", "NBFC"}
    sym_sector_upper = str(row.get("sector", "")).upper()
    if sym_sector_upper in _BANKING_SECTORS and not fundamentals.get("revenue_ttm_cr"):
        fundamentals["_sector_note"] = "BANKING_XBRL_PENDING"

    # Phase 15C — Shareholding (latest quarter per symbol)
    shareholding: dict = {}
    shp_df = data_loader.get("shareholding")
    if shp_df is not None:
        shp_rows = shp_df[shp_df["symbol"].str.upper() == sym].copy()
        if not shp_rows.empty:
            shp_rows["_shp_date"] = pd.to_datetime(
                shp_rows["quarter_end_date"], format="mixed", dayfirst=True, errors="coerce"
            )
            shp_rows = shp_rows.sort_values(["_shp_date", "quarter_end_date"], kind="mergesort")
            r = shp_rows.iloc[-1]
            shareholding = {
                "promoter_pct":     _safe(r.get("promoter_pct")),
                "fii_pct":          _safe(r.get("fii_pct")),
                "dii_pct":          _safe(r.get("dii_pct")),
                "public_pct":       _safe(r.get("public_pct")),
                "quarter_end_date": str(r.get("quarter_end_date", "")),
                "window_label":     str(r.get("window_label", "")),
            }

    # Phase 16 — Holding Trends (all quarters, sorted oldest first)
    holding_trends: list = []
    ht_df = data_loader.get("holding_trends")
    if ht_df is not None:
        ht_rows = ht_df[ht_df["symbol"].str.upper() == sym].copy()
        if not ht_rows.empty:
            ht_rows["_sort"] = pd.to_datetime(ht_rows["quarter_end_date"], format="%d-%b-%Y", errors="coerce")
            ht_rows = ht_rows.sort_values("_sort").drop(columns=["_sort"])
            for _, r in ht_rows.iterrows():
                holding_trends.append({
                    "period":           str(r.get("period", "")),
                    "quarter_end_date": str(r.get("quarter_end_date", "")),
                    "promoter_pct":     _safe(r.get("promoter_pct")),
                    "fii_pct":          _safe(r.get("fii_pct")),
                    "dii_pct":          _safe(r.get("dii_pct")),
                    "public_pct":       _safe(r.get("public_pct")),
                    "promoter_delta":   _safe(r.get("promoter_delta")),
                    "fii_delta":        _safe(r.get("fii_delta")),
                    "dii_delta":        _safe(r.get("dii_delta")),
                    "conviction_signal": str(r.get("conviction_signal", "")),
                })

    # Phase 16 — Management Sentiment
    management: dict = {}
    ms_df = data_loader.get("management_sentiment")
    if ms_df is not None:
        ms_row = ms_df[ms_df["symbol"].str.upper() == sym]
        if not ms_row.empty:
            r = ms_row.iloc[0]
            management = {
                "holding_signal":      str(r.get("holding_signal", "")),
                "holding_score":       _safe(r.get("holding_score")),
                "announcement_score":  _safe(r.get("announcement_score")),
                "ai_tone_score":       _safe(r.get("ai_tone_score")),
                "management_score":    _safe(r.get("management_score")),
                "management_label":    str(r.get("management_label", "")),
                "announcement_types":  str(r.get("announcement_types", "")),
                "as_of_date":          str(r.get("as_of_date", "")),
            }

    # ML scores
    ml_scores: dict = {}
    ml_df = data_loader.get("ml_scores")
    if ml_df is not None:
        ml_row = ml_df[ml_df["symbol"].str.upper() == sym]
        if not ml_row.empty:
            r = ml_row.iloc[0]
            ml_scores = {
                "accumulation_score": _safe(r.get("accumulation_score")),
                "ml_bull_run_score":  _safe(r.get("ml_bull_run_score")),
            }
    # Phase 12C — forward return score (trained on realized returns)
    fwd_df = data_loader.get("fwd_return_scores")
    if fwd_df is not None:
        fwd_row = fwd_df[fwd_df["symbol"].str.upper() == sym]
        if not fwd_row.empty:
            r = fwd_row.iloc[0]
            ml_scores["forward_return_score"] = _safe(r.get("forward_return_score"))
            ml_scores["forward_return_prob"]  = _safe(r.get("forward_return_prob"))

    # Technical indicators
    technical: dict = {}
    tech_df = data_loader.get("technical")
    if tech_df is not None:
        tech_row = tech_df[tech_df["symbol"].str.upper() == sym]
        if not tech_row.empty:
            r = tech_row.iloc[0]
            technical = {
                "close_now":      _safe(r.get("close_now")),
                "high_52w":       _safe(r.get("high_52w")),
                "low_52w":        _safe(r.get("low_52w")),
                "prox_52w_high":  _safe(r.get("prox_52w_high")),
                "prox_52w_low":   _safe(r.get("prox_52w_low")),
                "dma_20":         _safe(r.get("dma_20")),
                "dma_50":         _safe(r.get("dma_50")),
                "dma_200":        _safe(r.get("dma_200")),
                "vs_dma_20":      _safe(r.get("vs_dma_20")),
                "vs_dma_50":      _safe(r.get("vs_dma_50")),
                "vs_dma_200":     _safe(r.get("vs_dma_200")),
                "trend_signal":   str(r.get("trend_signal", "")),
                "vol_20d_avg":    _safe(r.get("vol_20d_avg")),
                # RSI
                "rsi":            _safe(r.get("rsi")),
                "rsi_signal":     str(r.get("rsi_signal", "")),
                # MACD
                "macd_line":      _safe(r.get("macd_line")),
                "macd_signal":    _safe(r.get("macd_signal")),
                "macd_hist":      _safe(r.get("macd_hist")),
                "macd_cross":     str(r.get("macd_cross", "")),
                # ATR
                "atr_14":         _safe(r.get("atr_14")),
                "atr_pct":        _safe(r.get("atr_pct")),
                # Bollinger Bands
                "bb_upper":       _safe(r.get("bb_upper")),
                "bb_lower":       _safe(r.get("bb_lower")),
                "bb_mid":         _safe(r.get("bb_mid")),
                "bb_pct":         _safe(r.get("bb_pct")),
                "bb_width":       _safe(r.get("bb_width")),
                "bb_signal":      str(r.get("bb_signal", "")),
                "bb_squeeze":     bool(r.get("bb_squeeze", False)),
                # OBV
                "obv_signal":     str(r.get("obv_signal", "")),
                # ADX
                "adx":            _safe(r.get("adx")),
                "adx_plus_di":    _safe(r.get("adx_plus_di")),
                "adx_minus_di":   _safe(r.get("adx_minus_di")),
                "adx_strength":   str(r.get("adx_strength", "")),
                "adx_direction":  str(r.get("adx_direction", "")),
                "as_of_date":     str(r.get("as_of_date", "")),
            }

    # F&O intelligence
    fno: dict = {}
    fno_df = data_loader.get("fno_intel")
    if fno_df is not None:
        fno_row = fno_df[fno_df["symbol"].str.upper() == sym]
        if not fno_row.empty:
            r = fno_row.iloc[0]
            fno = {
                "futures_oi":  _safe(r.get("futures_oi")),
                "oi_1d":       _safe(r.get("oi_1d")),
                "oi_5d":       _safe(r.get("oi_5d")),
                "oi_signal":   str(r.get("oi_signal", "")),
                "fut_close":   _safe(r.get("fut_close")),
                "expiry":      str(r.get("expiry", "")),
                "as_of_date":  str(r.get("as_of_date", "")),
                "underlying_id": str(r.get("underlying_id", "")),
                "roll_detected": bool(r.get("roll_detected", False)),
                "evidence_quality": str(r.get("evidence_quality", "")),
                "data_status": str(r.get("data_status", "EOD")),
            }

    # Quarterly results (last 4 quarters) + extended history (last 8) for charts
    quarterly_results: list = []
    quarterly_history: list = []
    qr_df = data_loader.get("quarterly_results")
    if qr_df is not None and "symbol" in qr_df.columns:
        qr_rows = qr_df[qr_df["symbol"].str.upper() == sym].copy()
        if not qr_rows.empty:
            date_col = next(
                (c for c in ["date_end", "period_end_date", "period", "quarter_end_date", "date"] if c in qr_rows.columns),
                None,
            )
            if date_col:
                qr_rows["_sort"] = pd.to_datetime(qr_rows[date_col], errors="coerce")
                qr_rows = qr_rows.sort_values("_sort", ascending=False).drop(columns=["_sort"])
            _QR_KEEP = {
                "quarter_label", "window_label", "date_end", "date_start",
                "period", "period_end_date", "quarter_end_date",
                "revenue", "revenue_cr", "net_profit", "net_profit_cr",
                "net_profit_attributable_cr",
                "eps", "total_income", "total_expenses",
                "yoy_revenue_pct", "yoy_profit_pct", "qoq_revenue_pct", "qoq_profit_pct",
                "standalone_or_consolidated",
            }
            def _qr_dict(r):
                return {
                    k: (_safe(v) if isinstance(v, float) else str(v) if not isinstance(v, (int, type(None))) else v)
                    for k, v in r.items()
                    if k in _QR_KEEP
                }
            quarterly_results = [_qr_dict(r) for _, r in qr_rows.head(4).iterrows()]
            quarterly_history = [_qr_dict(r) for _, r in qr_rows.head(8).iterrows()]

    # Sector rotation signal for this stock's sector
    sector_rotation_signal = ""
    rot_df = data_loader.get("sector_rotation")
    if rot_df is not None and "sector" in rot_df.columns:
        sym_sector = str(row.get("sector", "")).upper()
        rot_row = rot_df[rot_df["sector"].str.upper() == sym_sector]
        if not rot_row.empty:
            sector_rotation_signal = str(rot_row.iloc[0].get("rotation_signal", ""))

    # Next catalyst
    catalyst: dict = {}
    cat_df = data_loader.get("upcoming_catalysts")
    if cat_df is not None:
        cat_row = cat_df[cat_df["symbol"].str.upper() == sym] if "symbol" in cat_df.columns else pd.DataFrame()
        if not cat_row.empty:
            r = cat_row.iloc[0]
            catalyst = {
                "event_date":    str(r.get("event_date", "")),
                "purpose_type":  str(r.get("purpose_type", "")),
                "catalyst_score": _safe(r.get("catalyst_score")),
            }

    # Phase F — News sentiment (7-day rolling)
    news_signal: dict = {}
    news_df = data_loader.get("news_signals")
    if news_df is not None and "symbol" in news_df.columns:
        news_row = news_df[news_df["symbol"].str.upper() == sym]
        if not news_row.empty:
            r = news_row.iloc[0]
            news_signal = {
                "news_count_7d":   _safe(r.get("news_count_7d")),
                "sentiment_7d":    _safe(r.get("sentiment_7d")),
                "sentiment_label": str(r.get("sentiment_label", "")),
                "bullish_count":   _safe(r.get("bullish_count")),
                "bearish_count":   _safe(r.get("bearish_count")),
                "top_theme":       str(r.get("top_theme", "")),
                "latest_headline": str(r.get("latest_headline", "")),
                "latest_date":     str(r.get("latest_date", "")),
                "recent_articles": [],
            }
            # Attach per-article links from news_sentiment (last 30 days only)
            sent_df = data_loader.get("news_sentiment")
            if sent_df is not None and "symbol" in sent_df.columns:
                cutoff = (pd.Timestamp.now() - pd.Timedelta(days=365)).strftime("%Y-%m-%d")
                art_rows = sent_df[
                    (sent_df["symbol"].str.upper() == sym) &
                    (sent_df["date"].astype(str) >= cutoff)
                ].sort_values("date", ascending=False).head(5)
                news_signal["recent_articles"] = [
                    {
                        "headline":   str(ar.get("headline", "")),
                        "source":     str(ar.get("source", "")),
                        "date":       str(ar.get("date", ""))[:10],
                        "sentiment":  str(ar.get("sentiment", "")),
                        "link":       str(ar.get("link", "")),
                        "article_id": str(ar.get("article_id", "") or ar.get("link", "")),
                        "themes":     str(ar.get("themes", "")),
                    }
                    for _, ar in art_rows.iterrows()
                    if str(ar.get("link", "")).startswith("http")
                ]

    # Phase F — Insider trade signals (30-day)
    insider_signal: dict = {}
    ins_df = data_loader.get("insider_signals")
    if ins_df is not None and "symbol" in ins_df.columns:
        ins_row = ins_df[ins_df["symbol"].str.upper() == sym]
        if not ins_row.empty:
            r = ins_row.iloc[0]
            insider_signal = {
                "buy_value_30d_cr":   _safe(r.get("buy_value_30d_cr")),
                "sell_value_30d_cr":  _safe(r.get("sell_value_30d_cr")),
                "net_value_30d_cr":   _safe(r.get("net_value_30d_cr")),
                "buy_count_30d":      _safe(r.get("buy_count_30d")),
                "sell_count_30d":     _safe(r.get("sell_count_30d")),
                "insider_conviction": str(r.get("insider_conviction", "")),
                "insider_score":      _safe(r.get("insider_score")),
                "acquirers":          str(r.get("acquirers", "")),
                "latest_date":        str(r.get("latest_date", "")),
            }

    # Phase G — Multi-signal consensus
    consensus: dict = {}
    con_df = data_loader.get("consensus_scores")
    if con_df is not None and "symbol" in con_df.columns:
        con_row = con_df[con_df["symbol"].str.upper() == sym]
        if not con_row.empty:
            r = con_row.iloc[0]
            consensus = {
                "consensus_score":   _safe(r.get("consensus_score")),
                "consensus_label":   str(r.get("consensus_label", "")),
                "signals_used":      str(r.get("signals_used", "")),
                "concall_norm":      _safe(r.get("concall_norm")),
                "insider_norm":      _safe(r.get("insider_norm")),
                "news_norm":         _safe(r.get("news_norm")),
                "deal_norm":         _safe(r.get("deal_norm")),
                "as_of_date":        str(r.get("as_of_date", "")),
            }

    # Phase F — Concall / earnings call signals
    concall_signal: dict = {}
    cc_df = data_loader.get("concall_summary")
    if cc_df is not None and "symbol" in cc_df.columns:
        cc_row = cc_df[cc_df["symbol"].str.upper() == sym]
        if not cc_row.empty:
            r = cc_row.iloc[0]
            concall_signal = {
                "date":               str(r.get("date", "")),
                "sentiment":          str(r.get("sentiment", "")),
                "sentiment_score":    _safe(r.get("sentiment_score")),
                "guidance_direction": str(r.get("guidance_direction", "")),
                "guidance_score":     _safe(r.get("guidance_score")),
                "capex_signal":       str(r.get("capex_signal", "")),
                "capex_amount_cr":    _safe(r.get("capex_amount_cr")),
                "themes":             str(r.get("themes", "")),
                "key_statement":      str(r.get("key_statement", "")),
                "concall_score":      _safe(r.get("concall_score")),
            }

    # Phase H — AGM / governance signals
    agm_signal: dict = {}
    agm_df = data_loader.get("agm_signals")
    if agm_df is not None and "symbol" in agm_df.columns:
        agm_row = agm_df[agm_df["symbol"].str.upper() == sym]
        if not agm_row.empty:
            r = agm_row.iloc[0]
            agm_signal = {
                "date":              str(r.get("date", "")),
                "announcement_type": str(r.get("announcement_type", "")),
                "governance_risk":   str(r.get("governance_risk", "")),
                "governance_score":  int(r.get("governance_score") or 50),
                "dividend_signal":   str(r.get("dividend_signal", "")),
                "capex_confirm":     str(r.get("capex_confirm", "")),
                "management_change": str(r.get("management_change", "")),
                "sentiment":         str(r.get("sentiment", "")),
                "sentiment_score":   int(r.get("sentiment_score") or 0),
                "key_decision":      str(r.get("key_decision", "")),
                "pdf_url":           None,
                "seq_id":            None,
            }
            # Look up the source PDF from company_announcements
            ann_df = data_loader.get("announcements")
            if ann_df is not None and "symbol" in ann_df.columns:
                agm_date = str(r.get("date", ""))
                agm_type = str(r.get("announcement_type", ""))
                match = ann_df[
                    (ann_df["symbol"].str.upper() == sym) &
                    (ann_df["date"].astype(str).str[:10] == agm_date[:10]) &
                    (ann_df["announcement_type"] == agm_type) &
                    (ann_df["pdf_url"].notna())
                ]
                if match.empty:
                    # relax: same symbol + date, any announcement with a PDF
                    match = ann_df[
                        (ann_df["symbol"].str.upper() == sym) &
                        (ann_df["date"].astype(str).str[:10] == agm_date[:10]) &
                        (ann_df["pdf_url"].notna())
                    ]
                if not match.empty:
                    agm_signal["pdf_url"] = str(match.iloc[0]["pdf_url"])
                    agm_signal["seq_id"]  = str(match.iloc[0].get("seq_id", ""))

    # Symbol/name/ISIN lifecycle history derived from existing announcements
    # (same evidence + AI flow as Governance Signal; no local download/store).
    symbol_history = _build_symbol_history(sym)

    # ── Structured thesis (visual card data) ─────────────────────────────────
    structured_thesis = _build_structured_thesis(
        sym, row, fundamentals, technical, shareholding, holding_trends,
        fno, management, ml_scores
    )

    # ── Key levels (Phase D — confluence engine) ──────────────────────────────
    key_levels_data: dict = {}
    kl_df = data_loader.get("key_levels")
    if kl_df is not None and "symbol" in kl_df.columns:
        kl_row = kl_df[kl_df["symbol"].str.upper() == sym]
        if not kl_row.empty:
            r = kl_row.iloc[0]
            key_levels_data = {
                "close":           _safe(r.get("close")),
                "atr_14":          _safe(r.get("atr_14")),
                "conf_res_1":      _safe(r.get("conf_res_1")),
                "conf_res_1_score": _safe(r.get("conf_res_1_score")),
                "conf_res_1_tags": str(r.get("conf_res_1_tags", "")),
                "conf_res_2":      _safe(r.get("conf_res_2")),
                "conf_res_2_score": _safe(r.get("conf_res_2_score")),
                "conf_res_2_tags": str(r.get("conf_res_2_tags", "")),
                "conf_sup_1":      _safe(r.get("conf_sup_1")),
                "conf_sup_1_score": _safe(r.get("conf_sup_1_score")),
                "conf_sup_1_tags": str(r.get("conf_sup_1_tags", "")),
                "conf_sup_2":      _safe(r.get("conf_sup_2")),
                "conf_sup_2_score": _safe(r.get("conf_sup_2_score")),
                "conf_sup_2_tags": str(r.get("conf_sup_2_tags", "")),
                "entry_zone_low":  _safe(r.get("entry_zone_low")),
                "entry_zone_high": _safe(r.get("entry_zone_high")),
                "stop_loss":       _safe(r.get("stop_loss")),
                "target_1atr":     _safe(r.get("target_1atr")),
                "target_2atr":     _safe(r.get("target_2atr")),
                "as_of_date":      str(r.get("as_of_date", "")),
            }

    # ── Sector peer valuation (median P/E, ROE, ROCE for sector) ─────────────
    sector_peer_val: dict = {}
    val_df_all = data_loader.get("valuation_scores")
    if val_df_all is not None and "symbol" in val_df_all.columns and "sector" in val_df_all.columns:
        sym_sector = str(row.get("sector", ""))
        peers = val_df_all[val_df_all["sector"].str.upper() == sym_sector.upper()]
        if len(peers) >= 3:
            for col, key in [("pe_ratio", "sector_pe"), ("roe_pct", "sector_roe"), ("roce_pct", "sector_roce")]:
                if col in peers.columns:
                    import numpy as _np2
                    vals = pd.to_numeric(peers[col], errors="coerce").dropna()
                    if len(vals) >= 3:
                        sector_peer_val[key] = round(float(_np2.nanmedian(vals)), 1)
            sector_peer_val["peer_count"] = int(len(peers))
            sector_peer_val["sector"]     = sym_sector

    # ── Phase AF — AstroFinance signal for this symbol's sector ─────────────────
    astro_signal: dict = {}
    astro_df = data_loader.get("astro_signals")
    sym_sector = str(row.get("sector", ""))
    if astro_df is not None and "sector" in astro_df.columns and sym_sector:
        astro_match = astro_df[astro_df["sector"].str.upper() == sym_sector.upper()]
        if astro_match.empty:
            astro_match = astro_df[astro_df["sector"].str.upper() == "UNCATEGORIZED"]
        if not astro_match.empty:
            r = astro_match.iloc[0]
            astro_signal = {
                "sector":            str(r.get("sector", "")),
                "ruling_planets":    str(r.get("ruling_planets", "")),
                "primary_planet":    str(r.get("primary_planet", "")),
                "planet_sign":       str(r.get("planet_sign", "")),
                "planet_state":      str(r.get("planet_state", "")),
                "planet_retrograde": bool(r.get("planet_retrograde", False)),
                "key_aspects":       str(r.get("key_aspects", "")),
                "astro_score":       round(float(r.get("astro_score", 0) or 0), 1),
                "astro_action":      str(r.get("astro_action", "HOLD")),
                "astro_reason":      str(r.get("astro_reason", "")),
                "moon_phase":        str(r.get("moon_phase", "")),
                "eclipse_active":    bool(r.get("eclipse_active", False)),
                "as_of_date":        str(r.get("as_of_date", "")),
            }
        # Attach market-level planetary context
        astro_ctx = data_loader.get_astro_context()
        astro_signal["market_astro_signal"] = astro_ctx.get("market_astro_signal", "")
        astro_signal["mercury_retrograde"]  = bool(astro_ctx.get("mercury_retrograde", False))
        astro_signal["venus_retrograde"]    = bool(astro_ctx.get("venus_retrograde", False))
        astro_signal["moon_illumination"]   = astro_ctx.get("moon_illumination")
        astro_signal["jupiter_sign"]        = astro_ctx.get("jupiter_sign", "")
        astro_signal["saturn_sign"]         = astro_ctx.get("saturn_sign", "")
        astro_signal["reversal_note"]       = astro_ctx.get("reversal_note")
        astro_signal = present_astrofinance_signal(astro_signal)

    # ── Upcoming events from event_calendar (next 90 days for this symbol) ───
    upcoming_events: list = []
    ev_df = data_loader.get("event_calendar")
    if ev_df is not None and "symbol" in ev_df.columns and "event_date" in ev_df.columns:
        today   = pd.Timestamp.now().normalize()
        cutoff  = today + pd.Timedelta(days=90)
        ev_dates = pd.to_datetime(ev_df["event_date"], errors="coerce")
        ev_mask  = (
            (ev_df["symbol"].str.upper() == sym) &
            (ev_dates >= today) &
            (ev_dates <= cutoff)
        )
        ev_rows = ev_df[ev_mask].copy()
        if not ev_rows.empty:
            ev_rows["_dt"] = pd.to_datetime(ev_rows["event_date"], errors="coerce")
            ev_rows = ev_rows.sort_values("_dt").head(5)
            for _, er in ev_rows.iterrows():
                upcoming_events.append({
                    "event_date":   str(er.get("event_date", ""))[:10],
                    "purpose_type": str(er.get("purpose_type", "")),
                    "bm_desc":      str(er.get("bm_desc", ""))[:300],
                })

    stock_intelligence = build_stock_intelligence_contract(
        sym,
        row,
        fundamentals=fundamentals,
        technical=technical,
        shareholding=shareholding,
        holding_trends=holding_trends,
        deal_info=deal_info,
        upcoming_events=upcoming_events,
    )

    return {
        "symbol":             str(row.get("symbol", "")),
        "contract_version":   stock_intelligence["contract_version"],
        "sector":             str(row.get("sector", "")),
        "close_now":          _safe(row.get("close_now")),
        "cmp_close_inr":      _safe(row.get("close_now")),
        "bull_run_score":     _safe(row.get("bull_run_score")),
        "label":              str(row.get("label", "")),
        "market_regime":      str(row.get("market_regime", "")),
        "regime_multiplier":  _safe(row.get("regime_multiplier")),
        "driving_participant": str(row.get("driving_participant", "UNKNOWN") or "UNKNOWN"),
        "ath_proximity_score": _safe(row.get("ath_proximity_score")),
        "components": {
            "price_score":         _safe(row.get("price_score")),
            "ath_proximity_score": _safe(row.get("ath_proximity_score")),
            "sector_flow_score":   _safe(row.get("sector_flow_score")),
            "deal_score":          _safe(row.get("deal_score")),
            "corporate_score":     _safe(row.get("corporate_score")),
        },
        "price": {
            "ret_30d":        _safe(row.get("ret_30d")),
            "ret_90d":        _safe(row.get("ret_90d")),
            "ret_365d":       _safe(row.get("ret_365d")),
            "vol_ratio":      _safe(row.get("vol_ratio")),
            **_compute_short_returns(sym),
        },
        "as_of_date":           str(row.get("as_of_date", "")),
        "deal_signals":         deal_info,
        "corporate_confidence": corp_info,
        "fundamentals":         fundamentals,
        "shareholding":         shareholding,
        "holding_trends":       holding_trends,
        "management":           management,
        "ml_scores":               ml_scores,
        "technical":               technical,
        "fno":                     fno,
        "catalyst":                catalyst,
        "sector_rotation_signal":  sector_rotation_signal,
        "quarterly_results":       quarterly_results,
        "quarterly_history":       quarterly_history,
        "analyst_insights":        _generate_insights(sym, row, fundamentals, technical, shareholding, holding_trends, fno, management, ml_scores),
        # Phase D — four new intelligence cards
        "structured_thesis":       structured_thesis,
        "key_levels":              key_levels_data,
        "sector_peer_valuation":   sector_peer_val,
        "upcoming_events":         upcoming_events,
        # Phase F alt-data
        "news":    news_signal,
        "insider": insider_signal,
        "concall": concall_signal,
        "agm":     agm_signal,
        "symbol_history": symbol_history,
        # Phase G consensus
        "consensus": consensus,
        "stock_intelligence": stock_intelligence,
        # Phase AF — AstroFinance
        "astro":    astro_signal,
        "data_status": data_loader.freshness_for(
            ("bull_run",),
            (
                "deal_signals",
                "corporate_confidence",
                "technical",
                "fno_intel",
                "sector_rotation",
                "announcements",
                "quarterly_results",
                "valuation_scores",
                "extended_financials",
                "shareholding",
                "holding_trends",
                "key_levels",
                "news_signals",
                "news_sentiment",
                "consensus_scores",
                "agm_signals",
            ),
        ),
    }


@router.get("/{symbol}/report", response_class=HTMLResponse)
def get_stock_report(symbol: str):
    """Generate a self-contained interactive HTML intelligence report for a stock."""
    data = get_stock_detail(symbol)
    html = generate_report_html(symbol, data)
    return HTMLResponse(content=html, media_type="text/html")


@router.get("/{symbol}/momentum")
def get_stock_momentum(symbol: str):
    df = data_loader.get("price_momentum")
    if df is None or df.empty:
        raise HTTPException(status_code=503, detail="price_momentum not loaded")

    sym = symbol.upper()
    matched = df[df["symbol"].str.upper() == sym]
    if matched.empty:
        raise HTTPException(status_code=404, detail=f"Symbol '{sym}' not found in momentum data")

    return matched.iloc[0].to_dict()


def _clean_ann_text(s: str) -> str:
    """Strip UTF-8 mojibake artifacts (e.g. 'Â ' from NBSP mis-encoding) and extra whitespace."""
    import re
    s = s.replace("Â ", " ").replace("Â", "").replace(" ", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


@router.get("/{symbol}/announcements")
def get_stock_announcements(symbol: str, limit: int = Query(20, ge=1, le=100)):
    """Return latest N corporate announcements for a symbol, with NSE PDF link."""
    df = data_loader.get("announcements")
    if df is None or df.empty:
        return {"symbol": symbol.upper(), "announcements": [], "total": 0}

    sym = symbol.upper()
    rows = df[df["symbol"].str.upper() == sym].copy()
    if rows.empty:
        return {"symbol": sym, "announcements": [], "total": 0}

    # NSE announcement feeds can contain duplicate rows for the same seq_id;
    # deduplicate before limiting so unique older items are not crowded out.
    seq_key = (
        rows["seq_id"].astype(str).str.strip()
        if "seq_id" in rows.columns
        else pd.Series("", index=rows.index)
    )
    fallback_key = (
        rows.get("date", pd.Series("", index=rows.index)).astype(str).str.strip()
        + "|"
        + rows.get("announcement_type", pd.Series("", index=rows.index)).astype(str).str.strip()
        + "|"
        + rows.get("title_snippet", pd.Series("", index=rows.index)).astype(str).str.strip().str[:120]
    )
    rows["_dedupe_key"] = seq_key.where(~seq_key.isin(["", "nan", "None"]), fallback_key)
    rows = (
        rows.sort_values("date", ascending=False)
            .drop_duplicates(subset=["_dedupe_key"], keep="first")
    )
    total_unique = int(len(rows))
    rows = rows.head(limit)

    announcements = []
    for _, r in rows.iterrows():
        seq = str(r.get("seq_id", "")).strip()
        # Use the stored full URL from NSE archives (attchmntFile field).
        # Falls back to None if missing — no constructed URLs (they were all 404).
        stored_url = str(r.get("pdf_url", "")).strip()
        pdf_url = stored_url if stored_url and stored_url not in ("", "nan") else None

        title_raw = _clean_ann_text(str(r.get("title_snippet", "")))
        desc_raw  = _clean_ann_text(str(r.get("desc_raw", "")))
        # Prefer the longer/more descriptive of the two for display
        if len(title_raw) >= len(desc_raw):
            display_title, display_desc = title_raw[:200], desc_raw[:300]
        else:
            display_title, display_desc = desc_raw[:200], title_raw[:300]
        announcements.append({
            "date":              str(r.get("date", "")),
            "announcement_type": str(r.get("announcement_type", "")),
            "signal_score":      _safe(r.get("signal_score")),
            "title":             display_title,
            "desc":              display_desc,
            "seq_id":            seq,
            "pdf_url":           pdf_url,
        })

    return {
        "symbol":        sym,
        "announcements": _clean(announcements),
        "total":         total_unique,
    }


@router.get("/{symbol}/corporate-actions")
def get_stock_corp_actions(
    symbol: str,
    years: int = Query(5, ge=1, le=10, description="Years of history to return"),
    types: str = Query(
        "DIVIDEND,BONUS,SPLIT,BUYBACK,RIGHTS",
        description="Comma-separated action types to include",
    ),
):
    """Return corporate actions (dividend/bonus/split/buyback/rights) for a symbol."""
    df = data_loader.get("corp_actions")
    if df is None or df.empty:
        return {"symbol": symbol.upper(), "actions": [], "summary": {}}

    sym = symbol.upper()
    allowed = {t.strip().upper() for t in types.split(",")}

    rows = df[
        (df["symbol"].str.upper() == sym) &
        (df["action_type"].str.upper().isin(allowed))
    ].copy()

    if rows.empty:
        return {"symbol": sym, "actions": [], "summary": {}}

    # Filter to requested years window
    cutoff = (pd.Timestamp.now() - pd.DateOffset(years=years)).strftime("%Y-%m-%d")
    rows = rows[rows["ex_date"] >= cutoff].sort_values("ex_date", ascending=False)

    actions = []
    for _, r in rows.iterrows():
        atype = str(r.get("action_type", "")).upper()
        actions.append({
            "ex_date":      str(r.get("ex_date", ""))[:10],
            "rec_date":     str(r.get("rec_date", ""))[:10] if pd.notna(r.get("rec_date")) else None,
            "action_type":  atype,
            "dividend_rs":  _safe(r.get("dividend_rs")),
            "bonus_ratio":  _safe(r.get("bonus_ratio")),
            "split_new_fv": _safe(r.get("split_new_fv")),
            "subject":      str(r.get("subject", ""))[:200],
        })

    # Build summary
    type_counts: dict[str, int] = {}
    total_div = 0.0
    for a in actions:
        t = a["action_type"]
        type_counts[t] = type_counts.get(t, 0) + 1
        if t == "DIVIDEND" and a["dividend_rs"] is not None:
            total_div += a["dividend_rs"]

    return {
        "symbol":  sym,
        "years":   years,
        "count":   len(actions),
        "actions": actions,
        "summary": {
            **type_counts,
            "total_dividend_rs": round(total_div, 2) if total_div else None,
        },
    }
