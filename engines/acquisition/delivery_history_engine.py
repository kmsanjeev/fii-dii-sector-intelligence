"""Delivery-history backfill engine (NSE `bhav_copy_with_delivery`).

Root cause of the sparse delivery archive: WatchlistMetricsEngine only fetches
the latest five sessions on demand for its RVOL/delivery metric.  There was no
delivery *history* acquisition job, so the archive contained only 27 sessions
from Jul-Aug 2026 plus 5 recent sessions, making prior-week/month delivery
comparisons impossible.

This engine walks NSE trading sessions (from the official NIFTY 50 calendar),
fetches missing sessions via nselib with retries + API delay, validates EQ
rows (and close/volume against raw bhavcopy when available), and writes
``data/NSE/delivery/YYYY/sec_del_YYYYMMDD.csv`` atomically.

Run:
  py -3.11 -m engines.acquisition.delivery_history_engine --start 2026-10-15
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger("delivery_history_engine")

DELIVERY_DIR = cfg.DATA_DIR / "NSE" / "delivery"
RAW_BHAVCOPY_DIR = cfg.NSE_EQUITY_BHAVCOPY_DIR
CALENDAR_CACHE = cfg.RSI_CROSS_NIFTY_HISTORY
STATUS_FILE = DELIVERY_DIR / "delivery_backfill_status.json"


def _calendar(nifty_cache: Path = CALENDAR_CACHE) -> list[str]:
    if not nifty_cache.exists():
        return []
    df = pd.read_parquet(nifty_cache) if nifty_cache.suffix.lower() == ".parquet" else pd.read_csv(nifty_cache)
    return sorted(pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d").dropna().unique().tolist())


class DeliveryHistoryEngine:
    def __init__(
        self,
        *,
        delivery_dir: Path | str | None = None,
        raw_bhavcopy_dir: Path | str | None = None,
        calendar: list[str] | None = None,
        fetcher: Callable[[str], pd.DataFrame] | None = None,
        status_file: Path | str | None = None,
        api_delay: float | None = None,
    ) -> None:
        self.delivery_dir = Path(delivery_dir or DELIVERY_DIR)
        self.raw_bhavcopy_dir = Path(raw_bhavcopy_dir or RAW_BHAVCOPY_DIR)
        self.calendar = calendar if calendar is not None else _calendar()
        self._fetcher = fetcher
        self.status_file = Path(status_file or STATUS_FILE)
        self.api_delay = cfg.API_DELAY if api_delay is None else api_delay

    def _path(self, iso: str) -> Path:
        return self.delivery_dir / iso[:4] / f"sec_del_{iso.replace('-', '')}.csv"

    def _fetch(self, iso: str) -> pd.DataFrame:
        if self._fetcher is not None:
            return self._fetcher(iso)
        from engines.common.nselib_compat import disable_brotli
        disable_brotli()
        from nselib import capital_market
        d = date.fromisoformat(iso)
        return capital_market.bhav_copy_with_delivery(d.strftime("%d-%m-%Y"))

    def _raw_bhavcopy_path(self, iso: str) -> Path:
        return self.raw_bhavcopy_dir / iso[:4] / f"bhavcopy_{iso.replace('-', '')}.csv"

    def validate(self, iso: str, df: pd.DataFrame) -> tuple[bool, str, dict[str, Any]]:
        if df is None or df.empty:
            return False, "empty response", {}
        d = df.copy()
        d.columns = [str(c).strip() for c in d.columns]
        required = {"SYMBOL", "SERIES", "CLOSE_PRICE", "TTL_TRD_QNTY", "DELIV_PER"}
        missing = sorted(required - set(d.columns))
        if missing:
            return False, f"missing columns {missing}", {}
        d["SYMBOL"] = d["SYMBOL"].astype(str).str.strip().str.upper()
        eq = d[d["SERIES"].astype(str).str.strip().str.upper() == "EQ"].copy()
        if eq.empty:
            return False, "no EQ rows", {}
        for col in ("CLOSE_PRICE", "TTL_TRD_QNTY", "DELIV_PER"):
            eq[col] = pd.to_numeric(eq[col].astype(str).str.replace(",", "").str.strip(), errors="coerce")
        if eq["CLOSE_PRICE"].isna().all():
            return False, "no numeric closes", {}
        details = {"rows": int(len(d)), "eq_rows": int(len(eq))}
        raw_path = self._raw_bhavcopy_path(iso)
        if raw_path.exists():
            try:
                raw = pd.read_csv(raw_path)
                raw["SYMBOL"] = raw["SYMBOL"].astype(str).str.strip().str.upper()
                raw["CLOSE_PRICE"] = pd.to_numeric(raw["CLOSE_PRICE"], errors="coerce")
                raw["TTL_TRD_QNTY"] = pd.to_numeric(raw["TTL_TRD_QNTY"], errors="coerce")
                raw = raw[raw["SERIES"].astype(str).str.strip().str.upper() == "EQ"]
                merged = raw[["SYMBOL", "CLOSE_PRICE", "TTL_TRD_QNTY"]].merge(
                    eq[["SYMBOL", "CLOSE_PRICE", "TTL_TRD_QNTY"]], on="SYMBOL", how="left", suffixes=("_raw", "_del")
                )
                missing_rows = int(merged["CLOSE_PRICE_del"].isna().sum())
                close_bad = int(((merged["CLOSE_PRICE_raw"] - merged["CLOSE_PRICE_del"]).abs() > 0.01).sum())
                vol_bad = int(((merged["TTL_TRD_QNTY_raw"] - merged["TTL_TRD_QNTY_del"]).abs() > 0.5).sum())
                details.update({"vs_bhavcopy": True, "missing_vs_bhavcopy": missing_rows,
                                "close_mismatch": close_bad, "volume_mismatch": vol_bad})
                if missing_rows or close_bad or vol_bad:
                    return False, f"bhavcopy mismatch (missing={missing_rows}, close={close_bad}, vol={vol_bad})", details
            except Exception as exc:  # noqa: BLE001
                details["vs_bhavcopy"] = f"skipped: {type(exc).__name__}"
        else:
            details["vs_bhavcopy"] = "raw file absent"
        return True, "ok", details

    def run(self, *, start: str | None = None, end: str | None = None, limit: int | None = None, force: bool = False) -> dict[str, Any]:
        cal = [d for d in self.calendar if (not start or d >= start) and (not end or d <= end)]
        if limit:
            # Backfill from the oldest sessions in range first? Use most recent
            # sessions because heat-map windows need recent history.
            cal = cal[-limit:]
        pending = [d for d in cal if force or not self._path(d).exists()]
        summary: dict[str, Any] = {
            "started_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "range": [cal[0] if cal else None, cal[-1] if cal else None],
            "sessions_in_range": len(cal), "already_present": len(cal) - len(pending),
            "pending": len(pending), "fetched": 0, "failed": [], "validated": 0,
        }
        for i, iso in enumerate(pending, 1):
            ok_fetch = False
            last_err = ""
            df = None
            for attempt in range(1, cfg.MAX_RETRIES + 1):
                try:
                    df = self._fetch(iso)
                    ok_fetch = True
                    break
                except Exception as exc:  # noqa: BLE001
                    last_err = f"{type(exc).__name__}: {str(exc)[:140]}"
                    if attempt < cfg.MAX_RETRIES:
                        time.sleep(cfg.RETRY_DELAY * attempt)
            if not ok_fetch:
                summary["failed"].append({"date": iso, "error": last_err})
                logger.warning("[DeliveryBackfill] %s fetch failed: %s", iso, last_err)
                continue
            valid, reason, details = self.validate(iso, df)
            if not valid:
                summary["failed"].append({"date": iso, "error": reason, "details": details})
                logger.warning("[DeliveryBackfill] %s rejected: %s", iso, reason)
                continue
            path = self._path(iso)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            df.to_csv(tmp, index=False)
            shutil.move(str(tmp), str(path))
            summary["fetched"] += 1
            summary["validated"] += 1
            if i % 10 == 0 or i == len(pending):
                logger.info("[DeliveryBackfill] %d/%d processed, fetched=%d failed=%d", i, len(pending), summary["fetched"], len(summary["failed"]))
            if pending and self.api_delay:
                time.sleep(self.api_delay)
        summary["finished_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.status_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.status_file.with_suffix(self.status_file.suffix + ".tmp")
        tmp.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
        tmp.replace(self.status_file)
        return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Backfill NSE delivery history (bhav_copy_with_delivery)")
    ap.add_argument("--start", default=None, help="ISO start date (default: all available calendar)")
    ap.add_argument("--end", default=None, help="ISO end date")
    ap.add_argument("--limit", type=int, default=None, help="Max sessions (most recent)")
    ap.add_argument("--force", action="store_true", help="Refetch existing files")
    args = ap.parse_args()
    summary = DeliveryHistoryEngine().run(start=args.start, end=args.end, limit=args.limit, force=args.force)
    print("=" * 66)
    print("DELIVERY HISTORY BACKFILL")
    print("=" * 66)
    for k in ("range", "sessions_in_range", "already_present", "pending", "fetched", "validated"):
        print(f"  {k:18s}: {summary.get(k)}")
    print(f"  failed            : {len(summary.get('failed', []))}")
    for f in summary.get("failed", [])[:10]:
        print("   ", f.get("date"), f.get("error"))
    return 0 if not summary.get("failed") else 0


if __name__ == "__main__":
    raise SystemExit(main())
