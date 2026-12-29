"""Pre-plot data checkpoints (evidence before rendering).

Every layer plotted or shown as evidence must pass explicit checks.  Results
are written to ``data/intelligence/data_checkpoints.json`` and merged into the
heat-map snapshot by ``engines/analytics/heatmap_engine.py``.  A FAIL blocks the
affected layer in the UI; WARN is surfaced without hiding verified data.

Checks implemented here (network verified when the CLI runs):
  * bulk_block_nse_parity   local block/bulk deals vs NSE nselib (rows, keys, value sums)
  * delivery_nse_parity     latest local delivery file vs NSE bhav_copy_with_delivery (EQ rows, close, volume)
  * delivery_coverage       delivery files available for the 1M (40-session) heat-map span
  * fpi_nsdl_latest         local latest FPI fortnight == latest NSDL dropdown date; queue state
  * nifty50_nse_parity      cache tail == NSE MCP official get_index_history tail
  * bhavcopy_schema         latest raw bhavcopy still carries full UDiFF fields (turnover, prev close/delivery)

Run:  py -3.11 -m engines.common.data_checkpoints
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger("data_checkpoints")

OUTPUT_FILE = cfg.INTELLIGENCE_DIR / "data_checkpoints.json"
BULK_BLOCK_FILE = cfg.INTELLIGENCE_DIR / "block_bulk_deals.csv"
FPI_FILE = cfg.FPI_DIR / "sector_fpi_fortnightly.csv"
FPI_RECOVERY_FILE = cfg.FPI_DIR / "fpi_recovery_queue.csv"
DELIVERY_DIR = cfg.DATA_DIR / "NSE" / "delivery"
RAW_BHAVCOPY_DIR = cfg.NSE_EQUITY_BHAVCOPY_DIR
NIFTY_CACHE = cfg.RSI_CROSS_NIFTY_HISTORY

REQUIRED_BHAVCOPY_COLUMNS = {"SYMBOL", "SERIES", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY", "TRADE_DATE"}
FULL_BHAVCOPY_COLUMNS = {"PREV_CLOSE", "TURNOVER_LACS", "NO_OF_TRADES", "DELIV_QTY", "DELIV_PER", "ISIN"}


def _cp(cid: str, status: str, message: str, details: dict[str, Any] | None = None, *, source: str = "checkpoint") -> dict[str, Any]:
    return {
        "id": cid, "status": status, "message": message, "details": details or {},
        "source": source, "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def _parse_qty(val: Any) -> float | None:
    try:
        v = float(str(val).replace(",", "").strip())
        return v if pd.notna(v) else None
    except (TypeError, ValueError):
        return None


def _nse_date(val: Any) -> str | None:
    try:
        return pd.to_datetime(str(val), dayfirst=True).strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001
        return None


def normalize_nse_deals(df: pd.DataFrame, deal_type: str) -> pd.DataFrame:
    """Normalize raw NSE block/bulk rows to the engine's deal-key schema."""
    if df is None or df.empty:
        return pd.DataFrame(columns=["date", "symbol", "deal_type", "client_name", "direction", "qty", "price"])
    d = df.copy()
    d.columns = [str(c).strip() for c in d.columns]
    rows = []
    for _, r in d.iterrows():
        day = _nse_date(r.get("Date"))
        sym = str(r.get("Symbol", "")).strip().upper()
        if not day or not sym:
            continue
        direction = "BUY" if "BUY" in str(r.get("Buy/Sell", "")).upper() else "SELL"
        rows.append({
            "date": day,
            "symbol": sym,
            "deal_type": deal_type,
            "client_name": str(r.get("ClientName", "")).strip(),
            "direction": direction,
            "qty": round(_parse_qty(r.get("QuantityTraded")) or 0.0, 2),
            "price": round(_parse_qty(r.get("TradePrice/Wght.Avg.Price")) or 0.0, 2),
        })
    return pd.DataFrame(rows)


def _deal_keys(df: pd.DataFrame) -> Counter:
    keys = Counter()
    for _, r in df.iterrows():
        keys[(
            str(r["date"]), str(r["symbol"]), str(r["deal_type"]), str(r["client_name"]),
            str(r["direction"]), round(float(r.get("qty") or 0.0), 2), round(float(r.get("price") or 0.0), 2),
        )] += 1
    return keys


def compare_bulk_block(local: pd.DataFrame, nse_bulk: pd.DataFrame, nse_block: pd.DataFrame, dates: list[str]) -> dict[str, Any]:
    """Exact parity of local block/bulk deals with NSE for ``dates``."""
    local_dates = set(dates)
    loc = local[local["date"].astype(str).isin(local_dates)].copy()
    if loc.empty:
        return _cp("bulk_block_nse_parity", "FAIL", f"No local bulk/block rows for {sorted(local_dates)}.", {"dates": sorted(local_dates)})
    for col in ("qty", "price"):
        loc[col] = pd.to_numeric(loc[col], errors="coerce").fillna(0.0)
    nse = pd.concat([normalize_nse_deals(nse_bulk, "BULK"), normalize_nse_deals(nse_block, "BLOCK")], ignore_index=True)
    nse = nse[nse["date"].isin(local_dates)] if not nse.empty else nse

    lk, nk = _deal_keys(loc), _deal_keys(nse)
    missing_in_nse = lk - nk
    extra_in_nse = nk - lk
    loc_val = round(float((loc["qty"] * loc["price"] / 1e7).sum()), 2)
    nse_val = round(float((nse["qty"] * nse["price"] / 1e7).sum()), 2) if not nse.empty else 0.0
    ok = (not missing_in_nse) and (not extra_in_nse) and (len(loc) == len(nse)) and abs(loc_val - nse_val) <= 0.01
    details = {
        "dates": sorted(local_dates),
        "local_rows": int(len(loc)), "nse_rows": int(len(nse)),
        "local_by_type": loc["deal_type"].value_counts().to_dict(),
        "nse_by_type": nse["deal_type"].value_counts().to_dict() if not nse.empty else {},
        "local_value_cr": loc_val, "nse_value_cr": nse_val,
        "missing_in_nse": len(missing_in_nse), "extra_in_nse": len(extra_in_nse),
    }
    if ok:
        return _cp("bulk_block_nse_parity", "PASS",
                   f"Bulk/block rows match NSE exactly for {len(local_dates)} sessions ({len(loc)} rows, Rs {loc_val:,.2f} cr).",
                   details, source="nse_nselib")
    return _cp("bulk_block_nse_parity", "FAIL",
               f"Bulk/block parity mismatch: local {len(loc)} rows vs NSE {len(nse)} rows; missing {len(missing_in_nse)}, extra {len(extra_in_nse)}.",
               details, source="nse_nselib")


def compare_delivery(local: pd.DataFrame, nse: pd.DataFrame, session: str) -> dict[str, Any]:
    """Compare one local delivery bhavcopy with NSE ``bhav_copy_with_delivery``."""
    def _eq(df: pd.DataFrame) -> pd.DataFrame:
        d = df.copy()
        d.columns = [str(c).strip() for c in d.columns]
        d["SYMBOL"] = d["SYMBOL"].astype(str).str.strip().str.upper()
        d = d[d["SERIES"].astype(str).str.strip().str.upper() == "EQ"]
        for c in ("CLOSE_PRICE", "TTL_TRD_QNTY"):
            d[c] = pd.to_numeric(d[c].astype(str).str.replace(",", "").str.strip(), errors="coerce")
        return d.dropna(subset=["SYMBOL", "CLOSE_PRICE", "TTL_TRD_QNTY"]).drop_duplicates("SYMBOL", keep="last")

    l_eq, n_eq = _eq(local), _eq(nse)
    merged = l_eq[["SYMBOL", "CLOSE_PRICE", "TTL_TRD_QNTY"]].merge(
        n_eq[["SYMBOL", "CLOSE_PRICE", "TTL_TRD_QNTY"]], on="SYMBOL", how="outer", suffixes=("_local", "_nse"), indicator=True
    )
    unmatched_symbol = int((merged["_merge"] != "both").sum())
    close_diff = int(((merged["_merge"] == "both") & ((merged["CLOSE_PRICE_local"] - merged["CLOSE_PRICE_nse"]).abs() > 0.01)).sum())
    vol_diff = int(((merged["_merge"] == "both") & ((merged["TTL_TRD_QNTY_local"] - merged["TTL_TRD_QNTY_nse"]).abs() > 0.5)).sum())
    ok = unmatched_symbol == 0 and close_diff == 0 and vol_diff == 0 and len(l_eq) > 0
    details = {
        "session": session, "local_rows": int(len(local)), "nse_rows": int(len(nse)),
        "local_eq": int(len(l_eq)), "nse_eq": int(len(n_eq)),
        "unmatched_symbols": unmatched_symbol, "close_mismatches": close_diff, "volume_mismatches": vol_diff,
    }
    if ok:
        return _cp("delivery_nse_parity", "PASS",
                   f"Delivery file {session} matches NSE: {len(l_eq)} EQ rows, close/volume exact.",
                   details, source="nse_nselib")
    return _cp("delivery_nse_parity", "FAIL",
               f"Delivery file {session} differs from NSE (unmatched={unmatched_symbol}, close={close_diff}, vol={vol_diff}).",
               details, source="nse_nselib")


def delivery_coverage_check(delivery_dir: Path, calendar: list[str], sessions_needed: int = 40) -> dict[str, Any]:
    if len(calendar) < sessions_needed:
        needed = calendar
    else:
        needed = calendar[-sessions_needed:]
    present = 0
    for d in needed:
        y = d[:4]
        p = delivery_dir / y / f"sec_del_{d.replace('-', '')}.csv"
        if p.exists():
            present += 1
    details = {"sessions_needed": len(needed), "sessions_present": present, "latest_needed": needed[-1] if needed else None}
    if len(needed) >= sessions_needed and present == len(needed):
        return _cp("delivery_coverage", "PASS", f"Delivery history covers all {present}/{len(needed)} sessions in the 1M prior window.", details)
    return _cp("delivery_coverage", "WARN",
               f"Delivery history covers {present}/{len(needed)} sessions in the 1M prior window; delivery change stays disabled until backfilled.",
               details)


def fpi_checkpoint(fpi_df: pd.DataFrame, nsdl_reports: dict[str, str], recovery_dates: list[str], today: str | None = None) -> dict[str, Any]:
    today = today or date.today().isoformat()
    if fpi_df is None or fpi_df.empty:
        return _cp("fpi_nsdl_latest", "FAIL", "FPI fortnightly dataset is empty.", {})
    local_latest = str(fpi_df["date"].astype(str).max())[:10]
    published = [d for d in nsdl_reports if str(d) <= today]
    expected = max(published) if published else None
    pending = sorted(set(recovery_dates or []))
    details = {"local_latest": local_latest, "nsdl_latest_published": expected, "nsdl_dropdown_total": len(nsdl_reports), "recovery_count": len(pending), "recovery_sample": pending[:10]}
    if expected and local_latest == expected:
        warn_suffix = f" ({len(pending)} older recovery date(s) remain)" if pending else ""
        return _cp("fpi_nsdl_latest", "PASS", f"FPI data is current with NSDL latest fortnight {local_latest}{warn_suffix}.", details, source="nsdl")
    return _cp("fpi_nsdl_latest", "FAIL",
               f"FPI local latest {local_latest} != NSDL latest published {expected}; run sector_fpi_engine.",
               details, source="nsdl")


def nifty_parity_check(cache_frame: pd.DataFrame, official_rows: list[dict[str, Any]]) -> dict[str, Any]:
    if cache_frame is None or cache_frame.empty or not official_rows:
        return _cp("nifty50_nse_parity", "WARN", "NIFTY 50 parity check skipped (no cache/official rows).", {})
    cache_last = cache_frame.sort_values("date").iloc[-1]
    off_last = official_rows[-1]
    c_date = str(cache_last["date"])[:10]
    o_date = str(off_last.get("date"))[:10]
    c_close = round(float(cache_last["close"]), 2)
    o_close = round(float(off_last.get("close")), 2)
    ok = c_date == o_date and abs(c_close - o_close) <= 0.01
    details = {"cache_date": c_date, "cache_close": c_close, "nse_mcp_date": o_date, "nse_mcp_close": o_close}
    if ok:
        return _cp("nifty50_nse_parity", "PASS", f"NIFTY 50 cache tail matches NSE MCP ({c_date} close {c_close}).", details, source="nse_mcp")
    return _cp("nifty50_nse_parity", "FAIL", f"NIFTY 50 cache ({c_date} @ {c_close}) differs from NSE MCP ({o_date} @ {o_close}).", details, source="nse_mcp")


def bhavcopy_schema_check(latest_file: Path) -> dict[str, Any]:
    if not latest_file.exists():
        return _cp("bhavcopy_schema", "FAIL", f"Latest raw bhavcopy missing: {latest_file.name}", {})
    try:
        cols = set(pd.read_csv(latest_file, nrows=1).columns.str.strip().str.upper())
    except Exception as exc:  # noqa: BLE001
        return _cp("bhavcopy_schema", "FAIL", f"Could not read raw bhavcopy: {type(exc).__name__}", {})
    missing_required = sorted(REQUIRED_BHAVCOPY_COLUMNS - cols)
    missing_full = sorted(FULL_BHAVCOPY_COLUMNS - cols)
    details = {"file": latest_file.name, "columns": sorted(cols), "missing_required": missing_required, "missing_full_schema": missing_full}
    if missing_required:
        return _cp("bhavcopy_schema", "FAIL", f"Raw bhavcopy missing required columns: {missing_required}", details)
    if missing_full:
        return _cp("bhavcopy_schema", "WARN",
                   f"Raw bhavcopy is the compact 8-column schema; missing {', '.join(missing_full[:4])}{'...' if len(missing_full) > 4 else ''}.",
                   details)
    return _cp("bhavcopy_schema", "PASS", "Raw bhavcopy carries the full UDiFF schema.", details)


def load_calendar(nifty_cache: Path = NIFTY_CACHE) -> list[str]:
    if not nifty_cache.exists():
        return []
    df = pd.read_parquet(nifty_cache) if nifty_cache.suffix.lower() == ".parquet" else pd.read_csv(nifty_cache)
    return sorted(pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d").dropna().unique().tolist())


def _atomic_write(payload: dict[str, Any], path: Path = OUTPUT_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


class DataCheckpointEngine:
    """Run live NSE/NSDL parity checks and write the checkpoint file."""

    def __init__(
        self,
        *,
        output_file: Path | None = None,
        calendar: list[str] | None = None,
        bulk_fetcher: Callable[[str, str], pd.DataFrame] | None = None,
        block_fetcher: Callable[[str, str], pd.DataFrame] | None = None,
        delivery_fetcher: Callable[[str], pd.DataFrame] | None = None,
        nifty_fetcher: Callable[[str, str], list[dict[str, Any]]] | None = None,
        nsdl_reports: dict[str, str] | None = None,
    ) -> None:
        self.output_file = Path(output_file or OUTPUT_FILE)
        self.calendar = calendar if calendar is not None else load_calendar()
        self._bulk_fetcher = bulk_fetcher
        self._block_fetcher = block_fetcher
        self._delivery_fetcher = delivery_fetcher
        self._nifty_fetcher = nifty_fetcher
        self._nsdl_reports = nsdl_reports

    def _nselib(self):
        try:
            from engines.common.nselib_compat import disable_brotli
            disable_brotli()
        except Exception:  # noqa: BLE001
            pass
        from nselib import capital_market
        return capital_market

    def run(self, *, verify_live: bool = True) -> list[dict[str, Any]]:
        checks: list[dict[str, Any]] = []
        cal = self.calendar
        today = date.today().isoformat()

        # 1. Bulk / block parity against NSE for the latest 5 trading sessions.
        if verify_live or self._bulk_fetcher or self._block_fetcher:
            if len(cal) >= 1:
                dates = cal[-5:]
                from_d, to_d = dates[0][8:10] + "-" + dates[0][5:7] + "-" + dates[0][:4], dates[-1][8:10] + "-" + dates[-1][5:7] + "-" + dates[-1][:4]
                try:
                    cm = self._nselib()
                    bulk = (self._bulk_fetcher or (lambda f, t: cm.bulk_deal_data(from_date=f, to_date=t)))(from_d, to_d)
                    block = (self._block_fetcher or (lambda f, t: cm.block_deals_data(from_date=f, to_date=t)))(from_d, to_d)
                    local = pd.read_csv(BULK_BLOCK_FILE) if BULK_BLOCK_FILE.exists() else pd.DataFrame(columns=["date", "symbol", "deal_type", "client_name", "direction", "qty", "price"])
                    checks.append(compare_bulk_block(local, bulk, block, dates))
                except Exception as exc:  # noqa: BLE001
                    checks.append(_cp("bulk_block_nse_parity", "WARN", f"NSE bulk/block verification unavailable: {type(exc).__name__}: {str(exc)[:120]}", {"dates": dates}))
            else:
                checks.append(_cp("bulk_block_nse_parity", "WARN", "Trading calendar unavailable; bulk/block parity not verified.", {}))

        # 2. Delivery parity for latest local file + coverage checkpoint.
        checks.append(delivery_coverage_check(DELIVERY_DIR, cal, sessions_needed=40))
        if verify_live or self._delivery_fetcher:
            files = sorted(DELIVERY_DIR.glob("*/*.csv")) if DELIVERY_DIR.exists() else []
            if files:
                latest = files[-1]
                dstr = latest.stem.replace("sec_del_", "")
                try:
                    iso = f"{dstr[:4]}-{dstr[4:6]}-{dstr[6:]}"
                    nse_date = latest.stem.replace("sec_del_", "")
                    nse_arg = f"{nse_date[6:8]}-{nse_date[4:6]}-{nse_date[:4]}"
                    cm = self._nselib()
                    nse_df = (self._delivery_fetcher or (lambda d: cm.bhav_copy_with_delivery(d)))(nse_arg)
                    checks.append(compare_delivery(pd.read_csv(latest), nse_df, iso))
                except Exception as exc:  # noqa: BLE001
                    checks.append(_cp("delivery_nse_parity", "WARN", f"NSE delivery verification unavailable: {type(exc).__name__}: {str(exc)[:120]}", {"file": latest.name}))
            else:
                checks.append(_cp("delivery_nse_parity", "WARN", "No local delivery files to verify.", {}))

        # 3. FPI NSDL latest.
        try:
            fpi_df = pd.read_csv(FPI_FILE) if FPI_FILE.exists() else pd.DataFrame()
            reports = self._nsdl_reports
            if reports is None:
                from engines.fpi.sector_fpi_engine import discover_nsdl_reports
                reports = discover_nsdl_reports()
            recovery: list[str] = []
            if FPI_RECOVERY_FILE.exists():
                rdf = pd.read_csv(FPI_RECOVERY_FILE)
                if "date" in rdf.columns:
                    recovery = [str(v)[:10] for v in rdf["date"].dropna()]
            checks.append(fpi_checkpoint(fpi_df, reports or {}, recovery, today=today))
        except Exception as exc:  # noqa: BLE001
            checks.append(_cp("fpi_nsdl_latest", "WARN", f"NSDL FPI availability check failed: {type(exc).__name__}: {str(exc)[:120]}", {}))

        # 4. NIFTY 50 cache vs official NSE MCP tail.
        try:
            cache = pd.read_parquet(NIFTY_CACHE) if NIFTY_CACHE.exists() else pd.DataFrame()
            if not cache.empty:
                tail_start = str(pd.to_datetime(cache["date"]).max().date() - timedelta(days=10))
                tail_end = str(pd.to_datetime(cache["date"]).max().date())
                if self._nifty_fetcher is not None:
                    rows = self._nifty_fetcher(tail_start, tail_end)
                elif verify_live:
                    from engines.rsi_cross.nse_mcp import fetch_nse_mcp_index_history
                    rows = fetch_nse_mcp_index_history("Nifty 50", tail_start, tail_end)
                else:
                    rows = []
                checks.append(nifty_parity_check(cache, rows))
            else:
                checks.append(_cp("nifty50_nse_parity", "WARN", "NIFTY 50 cache missing.", {}))
        except Exception as exc:  # noqa: BLE001
            checks.append(_cp("nifty50_nse_parity", "WARN", f"NSE MCP NIFTY 50 verification unavailable: {type(exc).__name__}: {str(exc)[:120]}", {}))

        # 5. Raw bhavcopy schema.
        try:
            year_dir = RAW_BHAVCOPY_DIR / date.today().strftime("%Y")
            if not year_dir.exists() and RAW_BHAVCOPY_DIR.exists():
                years = sorted([p for p in RAW_BHAVCOPY_DIR.iterdir() if p.is_dir()])
                year_dir = years[-1] if years else year_dir
            csvs = sorted(year_dir.glob("bhavcopy_*.csv"))
            if csvs:
                checks.append(bhavcopy_schema_check(csvs[-1]))
            else:
                checks.append(_cp("bhavcopy_schema", "WARN", "No raw bhavcopy files found.", {}))
        except Exception as exc:  # noqa: BLE001
            checks.append(_cp("bhavcopy_schema", "WARN", f"Bhavcopy schema check failed: {type(exc).__name__}", {}))

        payload = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "as_of": cal[-1] if cal else None,
            "checkpoints": checks,
        }
        _atomic_write(payload, self.output_file)
        logger.info("[Checkpoints] wrote %s: %s", self.output_file,
                    ", ".join(f"{c['id']}={c['status']}" for c in checks))
        return checks


def main() -> int:
    engine = DataCheckpointEngine()
    checks = engine.run(verify_live=True)
    print("=" * 66)
    print("PRE-PLOT DATA CHECKPOINTS")
    print("=" * 66)
    for c in checks:
        print(f"  [{c['status']}] {c['id']}: {c['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
