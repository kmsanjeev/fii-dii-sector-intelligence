"""
Insider Trade Intelligence Engine — Phase F
Fetches NSE PIT (Prohibition of Insider Trading) disclosures for all F&O stocks,
computes 30-day net buy/sell conviction per symbol.

Source: NSE API  /api/corporates-pit?symbol=X&from_date=DD-MM-YYYY&to_date=DD-MM-YYYY
        Filters to Promoter, Director, KMP transactions only.

Run:
    py -3.11 engines/intelligence/insider_trade_engine.py

Outputs:
    data/intelligence/insider_trades.csv    — raw transaction rows (rolling 90D)
    data/intelligence/insider_signals.csv   — 30D aggregated conviction per symbol
    data/NSE/nsecache/insider_pit/<SYM>.json — per-symbol incremental fetch cache

Guardrails: G-D-02 atomic writes, G-A-01 rate limiting, G-A-02 retry+backoff
"""

import json
import os
import shutil
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger(__name__)

TRADES_PATH  = cfg.INTELLIGENCE_DIR / "insider_trades.csv"
SIGNALS_PATH = cfg.INTELLIGENCE_DIR / "insider_signals.csv"
CACHE_DIR    = cfg.NSE_DIR / "nsecache" / "insider_pit"

LOOKBACK_DAYS  = 90
SIGNAL_DAYS    = 90   # generate signals from full lookback window
SHORT_SIGNAL_DAYS = 30  # truthful 30-day window for *_30d columns
REFRESH_OVERLAP_DAYS = 7
REQUEST_TIMEOUT_S = 8
MAX_CONSECUTIVE_FAILURES = 5
TIME_BUDGET_S = int(os.environ.get("INSIDER_PIT_TIME_BUDGET_S", "600"))
API_DELAY      = cfg.API_DELAY        # 1.0s between requests
MAX_RETRIES    = 2

TRADE_COLUMNS = [
    "symbol", "date", "acq_name", "person_category", "transaction_type",
    "buy_qty", "buy_value_cr", "sell_qty", "sell_value_cr",
    "after_shares_pct", "sec_type", "fetched_at",
]

# Only trust these person categories as informed-insider signals
HIGH_CONVICTION_CATEGORIES = {
    "promoter", "promoter group", "director", "key managerial personnel",
    "managing director", "whole time director", "chairperson", "ceo", "cfo", "coo",
}

NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
    "X-Requested-With": "XMLHttpRequest",
}


def _cache_path(symbol: str) -> Path:
    safe = str(symbol).upper().replace("&", "_").replace("/", "_")
    return CACHE_DIR / f"{safe}.json"


def _load_symbol_cache(symbol: str) -> dict:
    path = _cache_path(symbol)
    if not path.exists():
        return {"symbol": symbol, "last_checked": "", "records": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("records"), list):
            return data
    except Exception as exc:  # noqa: BLE001
        logger.warning("[InsiderTrade] Ignoring corrupt cache %s: %s", path.name, exc)
    return {"symbol": symbol, "last_checked": "", "records": []}


def _save_symbol_cache(symbol: str, payload: dict) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _cache_path(symbol)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(path)


def _trade_key(row: dict) -> tuple:
    return (
        str(row.get("symbol") or "").upper(),
        str(row.get("date") or ""),
        str(row.get("acq_name") or ""),
        str(row.get("person_category") or ""),
        str(row.get("transaction_type") or ""),
        str(row.get("buy_qty") or ""),
        str(row.get("sell_qty") or ""),
        str(row.get("buy_value_cr") or ""),
        str(row.get("sell_value_cr") or ""),
    )


def _merge_trade_rows(existing: list[dict], new: list[dict], cutoff: str) -> list[dict]:
    merged: dict[tuple, dict] = {}
    for row in existing + new:
        if not isinstance(row, dict):
            continue
        row_date = str(row.get("date") or "")
        if not row_date or row_date < cutoff:
            continue
        merged[_trade_key(row)] = row
    return sorted(merged.values(), key=lambda r: (str(r.get("symbol") or ""), str(r.get("date") or "")))


def _aggregate_signals(trades_df: pd.DataFrame, today: date | None = None) -> pd.DataFrame:
    """Build per-symbol insider signals with truthful 90D and 30D windows."""
    if trades_df.empty:
        return pd.DataFrame()
    today = today or date.today()
    df = trades_df.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    cutoff_90 = (today - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    cutoff_30 = (today - timedelta(days=SHORT_SIGNAL_DAYS)).strftime("%Y-%m-%d")
    recent_90 = df[df["date"] >= cutoff_90]
    if recent_90.empty:
        return pd.DataFrame()
    recent_30 = df[df["date"] >= cutoff_30]

    signals = (
        recent_90.groupby("symbol")
        .agg(
            buy_value_90d_cr=("buy_value_cr", "sum"),
            sell_value_90d_cr=("sell_value_cr", "sum"),
            buy_count_90d=("buy_qty", lambda x: (x > 0).sum()),
            sell_count_90d=("sell_qty", lambda x: (x > 0).sum()),
            latest_date=("date", "max"),
            acquirers=("acq_name", lambda x: "|".join(x.unique()[:3])),
        )
        .reset_index()
    )
    signals["net_value_90d_cr"] = signals["buy_value_90d_cr"] - signals["sell_value_90d_cr"]

    if recent_30.empty:
        agg30 = pd.DataFrame(columns=["symbol", "buy_value_30d_cr", "sell_value_30d_cr",
                                      "buy_count_30d", "sell_count_30d"])
    else:
        agg30 = (
            recent_30.groupby("symbol")
            .agg(
                buy_value_30d_cr=("buy_value_cr", "sum"),
                sell_value_30d_cr=("sell_value_cr", "sum"),
                buy_count_30d=("buy_qty", lambda x: (x > 0).sum()),
                sell_count_30d=("sell_qty", lambda x: (x > 0).sum()),
            )
            .reset_index()
        )
    signals = signals.merge(agg30, on="symbol", how="left")
    for col in ("buy_value_30d_cr", "sell_value_30d_cr", "buy_count_30d", "sell_count_30d"):
        signals[col] = pd.to_numeric(signals[col], errors="coerce").fillna(0.0)
    signals["net_value_30d_cr"] = signals["buy_value_30d_cr"] - signals["sell_value_30d_cr"]
    return signals


class InsiderTradeEngine:

    def __init__(self):
        self._session: requests.Session | None = None

    def _get_session(self) -> requests.Session:
        if self._session is None:
            s = requests.Session()
            s.headers.update(NSE_HEADERS)
            s.get("https://www.nseindia.com", timeout=REQUEST_TIMEOUT_S)
            time.sleep(0.5)
            self._session = s
        return self._session

    def _fetch_pit(self, symbol: str, from_dt: str, to_dt: str) -> list[dict] | None:
        url = (
            f"https://www.nseindia.com/api/corporates-pit"
            f"?symbol={symbol}&from_date={from_dt}&to_date={to_dt}"
        )
        for attempt in range(MAX_RETRIES):
            try:
                r = self._get_session().get(url, timeout=REQUEST_TIMEOUT_S)
                if r.status_code == 200:
                    data = r.json()
                    return data.get("data", []) if isinstance(data, dict) else []
                if r.status_code == 429:
                    logger.warning("[InsiderTrade] Rate limited on %s, sleeping 10s", symbol)
                    time.sleep(10)
                else:
                    logger.debug("[InsiderTrade] %s: HTTP %s", symbol, r.status_code)
                    return None
            except requests.RequestException as exc:
                wait = min(6.0, 2.0 * (attempt + 1))
                logger.warning(
                    "[InsiderTrade] %s attempt %s: %s — retry in %.1fs",
                    symbol, attempt + 1, exc, wait,
                )
                time.sleep(wait)
                self._session = None  # reset session on connection error
        return None

    def _is_high_conviction(self, row: dict) -> bool:
        cat = str(row.get("personCategory", "")).lower().strip()
        return any(hc in cat for hc in HIGH_CONVICTION_CATEGORIES)

    def _parse_value(self, v) -> float:
        try:
            return float(str(v).replace(",", "")) if v else 0.0
        except (ValueError, TypeError):
            return 0.0

    def _parse_date(self, raw: str) -> str:
        for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d", "%d-%b-%Y %H:%M"):
            try:
                return datetime.strptime(raw.strip(), fmt).strftime("%Y-%m-%d")
            except (ValueError, AttributeError):
                continue
        return raw[:10] if raw else ""

    def _rows_from_api(self, symbol: str, data: list[dict]) -> list[dict]:
        rows: list[dict] = []
        fetched_at = datetime.now().strftime("%Y-%m-%d")
        for rec in data:
            if not self._is_high_conviction(rec):
                continue
            # NSE PIT API: buyValue/sellValue are always "0"; actual value is in secVal.
            # tdpTransactionType ("Buy"/"Sell") determines direction.
            sec_val = self._parse_value(rec.get("secVal", 0))
            if sec_val == 0:
                continue
            tx_type = str(rec.get("tdpTransactionType", "")).lower()
            buy_val = sec_val if "buy" in tx_type else 0.0
            sell_val = sec_val if "sell" in tx_type else 0.0
            qty = self._parse_value(rec.get("secAcq", rec.get("buyQuantity", rec.get("sellquantity", 0))))
            rows.append({
                "symbol":           symbol,
                "date":             self._parse_date(str(rec.get("intimDt", ""))),
                "acq_name":         str(rec.get("acqName", ""))[:80],
                "person_category":  str(rec.get("personCategory", ""))[:50],
                "transaction_type": str(rec.get("tdpTransactionType", ""))[:10],
                "buy_qty":          qty if buy_val > 0 else 0.0,
                "buy_value_cr":     round(buy_val / 1e7, 4),
                "sell_qty":         qty if sell_val > 0 else 0.0,
                "sell_value_cr":    round(sell_val / 1e7, 4),
                "after_shares_pct": self._parse_value(rec.get("afterAcqSharesPer", 0)),
                "sec_type":         str(rec.get("secType", "Equity"))[:30],
                "fetched_at":       fetched_at,
            })
        return rows

    def _existing_fallback_rows(self, cutoff: str) -> list[dict]:
        if not TRADES_PATH.exists():
            return []
        try:
            df = pd.read_csv(TRADES_PATH, low_memory=False)
        except Exception:
            return []
        if df.empty or "date" not in df.columns:
            return []
        for col in TRADE_COLUMNS:
            if col not in df.columns:
                df[col] = None
        df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
        df = df.dropna(subset=["date"])
        df = df[df["date"] >= cutoff]
        return df[TRADE_COLUMNS].to_dict("records")

    def run(self):
        logger.info("[InsiderTrade] Starting Phase F insider trade intelligence engine")

        # Load F&O universe (most liquid, most relevant for insider activity)
        fno_path = cfg.INTELLIGENCE_DIR / "fno_intelligence.csv"
        bull_path = cfg.INTELLIGENCE_DIR / "bull_run_probability.csv"

        symbols: list[str] = []
        if fno_path.exists():
            fno_df = pd.read_csv(fno_path)
            symbols = fno_df["symbol"].str.upper().dropna().unique().tolist()
            logger.info(f"[InsiderTrade] F&O universe: {len(symbols)} symbols")
        elif bull_path.exists():
            bull_df = pd.read_csv(bull_path)
            # Take top 300 by score for cost/time efficiency
            symbols = (
                bull_df.nlargest(300, "bull_run_score")["symbol"]
                .str.upper().dropna().unique().tolist()
            )
            logger.info(f"[InsiderTrade] Bull-run top-300 fallback: {len(symbols)} symbols")

        if not symbols:
            logger.error("[InsiderTrade] No symbol universe found")
            return None

        to_dt = date.today()
        from_dt = to_dt - timedelta(days=LOOKBACK_DAYS)
        cutoff = from_dt.strftime("%Y-%m-%d")
        to_str = to_dt.strftime("%d-%m-%Y")
        logger.info(
            "[InsiderTrade] Incremental PIT refresh through %s for %s symbols",
            to_str, len(symbols),
        )

        started = time.monotonic()
        consecutive_failures = 0
        fetched_count = 0
        cache_only = 0
        failed_count = 0

        for i, symbol in enumerate(symbols):
            if time.monotonic() - started > TIME_BUDGET_S:
                logger.warning(
                    "[InsiderTrade] Time budget %ss reached at %s/%s symbols; saving partial cache",
                    TIME_BUDGET_S, i, len(symbols),
                )
                break

            cached = _load_symbol_cache(symbol)
            last_checked_str = str(cached.get("last_checked") or "")
            cached_records = [r for r in cached.get("records", []) if isinstance(r, dict)]

            if last_checked_str >= to_dt.isoformat():
                cache_only += 1
                continue

            try:
                last_checked = date.fromisoformat(last_checked_str) if last_checked_str else None
            except ValueError:
                last_checked = None
            if last_checked is not None:
                fetch_from = max(from_dt, last_checked - timedelta(days=REFRESH_OVERLAP_DAYS))
            else:
                fetch_from = from_dt
            from_str = fetch_from.strftime("%d-%m-%Y")

            data = self._fetch_pit(symbol, from_str, to_str)
            time.sleep(API_DELAY)
            if data is None:
                failed_count += 1
                consecutive_failures += 1
                logger.warning(
                    "[InsiderTrade] %s/%s fetch failed for %s (%s consecutive failures)",
                    i + 1, len(symbols), symbol, consecutive_failures,
                )
                if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    logger.warning(
                        "[InsiderTrade] Stopping after %s consecutive NSE failures; keeping cached data",
                        consecutive_failures,
                    )
                    break
                continue

            consecutive_failures = 0
            fetched_count += 1
            new_rows = self._rows_from_api(symbol, data)
            merged = _merge_trade_rows(cached_records, new_rows, cutoff)
            _save_symbol_cache(symbol, {
                "symbol": symbol,
                "last_checked": to_dt.isoformat(),
                "records": merged,
            })
            if (i + 1) % 25 == 0:
                logger.info(
                    "[InsiderTrade] %s/%s checked — %s fetched, %s cached-only, %s failed",
                    i + 1, len(symbols), fetched_count, cache_only, failed_count,
                )

        # Build rolling output from per-symbol caches plus any existing rows
        # still inside the lookback window (keeps partial runs useful).
        all_rows: list[dict] = []
        if CACHE_DIR.exists():
            for path in CACHE_DIR.glob("*.json"):
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                records = payload.get("records") if isinstance(payload, dict) else None
                if isinstance(records, list):
                    all_rows.extend(records)
        all_rows = _merge_trade_rows(self._existing_fallback_rows(cutoff), all_rows, cutoff)

        if not all_rows:
            logger.warning("[InsiderTrade] No insider transactions found in universe")
            print("[InsiderTrade] No insider transactions found")
            return None

        trades_df = pd.DataFrame(all_rows)
        for col in TRADE_COLUMNS:
            if col not in trades_df.columns:
                trades_df[col] = None
        trades_df = trades_df[TRADE_COLUMNS]
        trades_df = trades_df[trades_df["date"] != ""].copy()
        trades_df["date"] = pd.to_datetime(trades_df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
        trades_df = trades_df.dropna(subset=["date"])

        # Atomic write
        tmp = TRADES_PATH.with_suffix(".tmp")
        trades_df.to_csv(tmp, index=False)
        shutil.move(str(tmp), str(TRADES_PATH))
        logger.info(
            "[InsiderTrade] Wrote %s trades to %s (fetched=%s cache_only=%s failed=%s)",
            len(trades_df), TRADES_PATH, fetched_count, cache_only, failed_count,
        )

        # ── 90D conviction signals with truthful 30D subset ─────────────────────
        signals = _aggregate_signals(trades_df)
        if signals.empty:
            logger.warning("[InsiderTrade] No trades in last %d days for signals", LOOKBACK_DAYS)
            return trades_df

        def _conviction(row) -> str:
            net = row["net_value_90d_cr"]
            if net > 5:    return "STRONG_BUY"
            if net > 1:    return "BUY"
            if net > 0:    return "MILD_BUY"
            if net > -1:   return "MILD_SELL"
            if net > -5:   return "SELL"
            return "STRONG_SELL"

        signals["insider_conviction"]  = signals.apply(_conviction, axis=1)
        signals["insider_score"]       = signals["net_value_90d_cr"].clip(-20, 20)
        signals["as_of_date"]          = date.today().strftime("%Y-%m-%d")

        tmp2 = SIGNALS_PATH.with_suffix(".tmp")
        signals.to_csv(tmp2, index=False)
        shutil.move(str(tmp2), str(SIGNALS_PATH))

        # Summary
        buy_syms  = (signals["net_value_90d_cr"] > 0).sum()
        sell_syms = (signals["net_value_90d_cr"] < 0).sum()
        print("\n[InsiderTrade] Phase F insider trade intelligence complete")
        print(f"  Symbols scanned    : {len(symbols)}")
        print(f"  Trades found (90D) : {len(trades_df)}")
        print(f"  Symbols with signal: {len(signals)}")
        print(f"  Net buyers (30D)   : {buy_syms}")
        print(f"  Net sellers (30D)  : {sell_syms}")
        print()
        print("  Top insider BUYS (30D net Cr):")
        top_buys = signals.nlargest(8, "net_value_90d_cr")[["symbol", "net_value_90d_cr", "insider_conviction"]]
        for _, r in top_buys.iterrows():
            print(f"    {r['symbol']:<15} +{r['net_value_90d_cr']:.2f} Cr  {r['insider_conviction']}")

        logger.info(f"[InsiderTrade] Done — {len(signals)} symbol signals written")
        return signals


if __name__ == "__main__":
    engine = InsiderTradeEngine()
    engine.run()
