"""Classification v5 enrichment from official NSE index constituent lists.

The platform's ``company_classification_v4.csv`` covers 2,123 symbols; newer
listings (and some smallcaps) fall into the catch-all OTHER bucket.  NSE's
official index constituent CSVs publish an ``Industry`` field for every member.
This engine fetches those lists through nselib, takes the majority NSE Industry
per symbol and maps it to the 27 platform sectors using a reviewed table.

Rules:
* ETFs are never classified or included (official identifier: ETF name pattern;
  they are also absent from broad NSE equity index lists).
* Only symbols NOT already in v4 are appended; v4 labels are never overwritten.
* Ambiguous broad NSE industries (Services, Consumer Services) stay in OTHER;
  the raw NSE industry is retained for audit.
* Remaining unknown symbols stay in OTHER — no guessing.

Outputs (atomic writes):
  data/reference/company_classification_v5.csv
  data/reference/company_classification_v5_meta.json
  data/NSE/nsecache/classification_refresh/nifty_50_constituents.csv
    (current official NIFTY 50 snapshot, derived cache; raw files are never overwritten)

Run:  py -3.11 -m engines.analytics.classification_refresh_engine
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.analytics.heatmap_engine import is_etf_symbol
from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger("classification_refresh_engine")

V4_FILE = cfg.REFERENCE_DIR / "company_classification_v4.csv"
V5_FILE = cfg.REFERENCE_DIR / "company_classification_v5.csv"
META_FILE = cfg.REFERENCE_DIR / "company_classification_v5_meta.json"
# Raw NSE index files under cfg.INDICES_DIR are immutable inputs. The refresh
# writes its NIFTY 50 snapshot to a derived cache path instead.
NIFTY50_DERIVED_FILE = cfg.CACHE_DIR / "classification_refresh" / "nifty_50_constituents.csv"
SCREENER_VERIFIED_FILE = cfg.REFERENCE_DIR / "company_classification_screener_verified.csv"
ETF_REGISTRY_FILE = cfg.REFERENCE_DIR / "etf_instruments.csv"

# NSE index constituent "Industry" -> platform 27-sector taxonomy.
# Ambiguous broad industries deliberately map to OTHER so we do not guess.
NSE_INDUSTRY_TO_SECTOR: dict[str, str] = {
    "automobile and auto components": "AUTO",
    "capital goods": "CAPITAL_GOODS",
    "chemicals": "CHEMICALS",
    "construction": "INFRASTRUCTURE",
    "construction materials": "CEMENT",
    "consumer durables": "CAPITAL_GOODS",
    "diversified": "DIVERSIFIED",
    "fast moving consumer goods": "FMCG",
    "financial services": "FINANCIAL_SERVICES",
    "forest materials": "CHEMICALS",
    "healthcare": "HEALTHCARE",
    "information technology": "IT",
    "media entertainment & publication": "MEDIA",
    "metals & mining": "METAL",
    "oil gas & consumable fuels": "ENERGY",
    "power": "POWER",
    "realty": "REALTY",
    "telecommunication": "TELECOM",
    "textiles": "TEXTILES",
    "utilities": "INFRASTRUCTURE",
    # "services" and "consumer services" are intentionally absent -> OTHER.
}


def map_nse_industry(industry: str) -> str:
    return NSE_INDUSTRY_TO_SECTOR.get(str(industry or "").strip().lower(), "OTHER")


def build_classification_v5(
    v4: pd.DataFrame,
    symbol_industries: dict[str, dict[str, Any]],
    *,
    as_of: str | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Append NSE-industry-classified symbols not already present in v4.

    ``symbol_industries`` maps SYMBOL -> {"industry": majority NSE Industry,
    "name": company name, "indices": count of index memberships}.
    """
    as_of = as_of or date.today().isoformat()
    existing = v4.copy()
    existing["SYMBOL"] = existing["SYMBOL"].astype(str).str.strip().str.upper()
    known = set(existing["SYMBOL"])

    additions: list[dict[str, Any]] = []
    diagnostics = Counter()
    for sym, info in sorted(symbol_industries.items()):
        sym_u = str(sym).strip().upper()
        if not sym_u or sym_u in known or is_etf_symbol(sym_u):
            continue
        industry = str(info.get("industry") or "").strip()
        sector = map_nse_industry(industry)
        diagnostics["nse_industry_available"] += 1
        if sector == "OTHER":
            diagnostics["ambiguous_or_other_industry"] += 1
        else:
            diagnostics[f"mapped_{sector}"] += 1
        additions.append({
            "SYMBOL": sym_u,
            "COMPANY_NAME": str(info.get("name") or sym_u).strip(),
            "SECTOR": sector,
            "THEME": "UNCLASSIFIED",
            "INDUSTRY_NSE": industry,
            "SOURCE": "NSE_INDEX_CONSTITUENTS",
            "LAST_UPDATED": as_of,
        })

    if additions:
        new_df = pd.DataFrame(additions)
        for column in existing.columns:
            if column not in new_df.columns:
                new_df[column] = None
        extra_columns = [column for column in new_df.columns if column not in existing.columns]
        new_df = new_df.reindex(columns=[*existing.columns, *extra_columns])
        out = pd.concat([existing, new_df], ignore_index=True, sort=False)
    else:
        out = existing
    out = out.drop_duplicates(subset="SYMBOL", keep="first").reset_index(drop=True)

    added = out[out["SOURCE"] == "NSE_INDEX_CONSTITUENTS"]
    report = {
        "as_of": as_of,
        "v4_symbols": int(len(existing)),
        "added_symbols": int(len(additions)),
        "total_symbols": int(len(out)),
        "added_mapped": int((added["SECTOR"] != "OTHER").sum()) if len(added) else 0,
        "added_remaining_other": int((added["SECTOR"] == "OTHER").sum()) if len(added) else 0,
        "nse_industry_available": int(diagnostics["nse_industry_available"]),
        "ambiguous_or_other_industry": int(diagnostics["ambiguous_or_other_industry"]),
        "nse_industry_to_sector": NSE_INDUSTRY_TO_SECTOR,
    }
    return out, report


def apply_screener_verified_overlay(
    df: pd.DataFrame,
    verified_file: Path | None = None,
    *,
    as_of: str | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Overlay Screener-verified non-ETF classifications onto v5.

    The verified file is the durable output of Screener.in validation for
    previously unclassified/OTHER symbols.  Only ``INSTRUMENT_TYPE == STOCK``
    rows with a non-empty canonical sector are applied; ETFs remain excluded
    from the sector taxonomy.  Existing v5 rows are updated for the verified
    symbols, and missing stocks are appended.
    """
    as_of = as_of or date.today().isoformat()
    path = Path(verified_file or SCREENER_VERIFIED_FILE)
    out = df.copy()
    out["SYMBOL"] = out["SYMBOL"].astype(str).str.strip().str.upper()
    report: dict[str, Any] = {
        "screener_verified_stocks": 0,
        "screener_verified_updated": 0,
        "screener_verified_added": 0,
        "screener_verified_etfs_excluded": 0,
    }
    if not path.exists():
        return out, report

    verified = pd.read_csv(path, dtype=str, keep_default_na=False)
    verified["SYMBOL"] = verified["SYMBOL"].astype(str).str.strip().str.upper()
    verified["INSTRUMENT_TYPE"] = verified.get("INSTRUMENT_TYPE", "").astype(str).str.strip().str.upper()
    verified["SECTOR"] = verified.get("SECTOR", "").astype(str).str.strip().str.upper()
    verified = verified[
        (verified["INSTRUMENT_TYPE"] == "STOCK")
        & (verified["SYMBOL"] != "")
        & (~verified["SECTOR"].isin({"", "NAN", "UNCLASSIFIED"}))
    ].drop_duplicates("SYMBOL", keep="last")
    report["screener_verified_stocks"] = int(len(verified))

    # ETFs are never sector-classified, even if a stale row is present.
    etf_symbols: set[str] = set()
    if ETF_REGISTRY_FILE.exists():
        etf_df = pd.read_csv(ETF_REGISTRY_FILE, usecols=["SYMBOL"], dtype=str)
        etf_symbols = {
            str(v).strip().upper() for v in etf_df["SYMBOL"].dropna() if str(v).strip()
        }
    if etf_symbols:
        before = len(out)
        out = out[~out["SYMBOL"].isin(etf_symbols)].copy()
        report["screener_verified_etfs_excluded"] = int(before - len(out))

    by_symbol = {row["SYMBOL"]: row for _, row in verified.iterrows()}
    rows: list[pd.Series] = []
    existing_symbols = set(out["SYMBOL"])
    for _, row in out.iterrows():
        sym = row["SYMBOL"]
        if sym in by_symbol:
            vr = by_symbol[sym]
            row = row.copy()
            row["COMPANY_NAME"] = str(vr.get("COMPANY_NAME") or row.get("COMPANY_NAME") or sym).strip()
            row["SECTOR"] = vr["SECTOR"]
            row["THEME"] = str(vr.get("THEME") or row.get("THEME") or "UNCLASSIFIED").strip() or "UNCLASSIFIED"
            row["INDUSTRY_NSE"] = str(vr.get("INDUSTRY_SCREENER") or row.get("INDUSTRY_NSE") or "").strip()
            row["SOURCE"] = "SCREENER_VERIFIED"
            row["LAST_UPDATED"] = as_of
            report["screener_verified_updated"] += 1
        rows.append(row)

    columns = list(out.columns)
    for _, vr in verified.iterrows():
        sym = str(vr["SYMBOL"]).strip().upper()
        if not sym or sym in existing_symbols:
            continue
        rows.append(pd.Series({
            "SYMBOL": sym,
            "COMPANY_NAME": str(vr.get("COMPANY_NAME") or sym).strip(),
            "SECTOR": vr["SECTOR"],
            "THEME": str(vr.get("THEME") or "UNCLASSIFIED").strip() or "UNCLASSIFIED",
            "INDUSTRY_NSE": str(vr.get("INDUSTRY_SCREENER") or "").strip(),
            "SOURCE": "SCREENER_VERIFIED",
            "LAST_UPDATED": as_of,
        }))
        existing_symbols.add(sym)
        report["screener_verified_added"] += 1

    out = pd.DataFrame(rows, columns=columns).drop_duplicates("SYMBOL", keep="first").reset_index(drop=True)
    return out, report


def fetch_all_nse_constituents(max_workers: int = 6) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Fetch every NSE index constituent list exposed by nselib.

    Fails closed with an error entry (no network writes, no crash) when the
    optional nselib index configuration is unavailable.
    """
    try:
        from nselib.indices import index_data
        from engines.common.nselib_compat import disable_brotli
    except Exception as exc:  # noqa: BLE001
        return [], [{"category": "import", "index": "nselib.indices", "error": f"{type(exc).__name__}: {str(exc)[:120]}"}]
    disable_brotli()
    conf = getattr(index_data, "conf", None)
    if conf is None:
        return [], [{"category": "config", "index": "index_data.conf", "error": "nselib index config unavailable"}]
    tasks: list[tuple[str, str]] = []
    for cat in ("BroadMarketIndices", "SectoralIndices", "StrategyIndices", "ThematicIndices"):
        cls = getattr(conf, f"Nifty{cat}", None)
        if cls is None:
            continue
        for name in getattr(cls, "index_constituent_list_urls", {}).keys():
            tasks.append((cat, name))

    def _one(cat: str, name: str) -> tuple[str, str, list[dict[str, Any]]]:
        df = index_data.constituent_stock_list(index_category=cat, index_name=name)
        sym_col = next((c for c in df.columns if str(c).lower() == "symbol"), None)
        ind_col = next((c for c in df.columns if str(c).lower() == "industry"), None)
        name_col = next((c for c in df.columns if "company" in str(c).lower()), None)
        rows = []
        if sym_col:
            for _, r in df.iterrows():
                rows.append({
                    "symbol": str(r[sym_col]).strip().upper(),
                    "industry": str(r[ind_col]).strip() if ind_col else "",
                    "name": str(r[name_col]).strip() if name_col else "",
                })
        return cat, name, rows

    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {pool.submit(_one, cat, name): (cat, name) for cat, name in tasks}
        for fut in as_completed(futs):
            cat, name = futs[fut]
            try:
                _, _, rows = fut.result()
                results.append({"category": cat, "index": name, "rows": rows})
            except Exception as exc:  # noqa: BLE001
                errors.append({"category": cat, "index": name, "error": f"{type(exc).__name__}: {str(exc)[:120]}"})
    return results, errors


def aggregate_symbol_industries(lists: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    votes: dict[str, Counter] = {}
    names: dict[str, str] = {}
    memberships: Counter = Counter()
    for entry in lists:
        for row in entry.get("rows", []):
            sym = str(row.get("symbol") or "").strip().upper()
            if not sym or is_etf_symbol(sym):
                continue
            memberships[sym] += 1
            ind = str(row.get("industry") or "").strip()
            if ind:
                votes.setdefault(sym, Counter())[ind] += 1
            if row.get("name") and sym not in names:
                names[sym] = str(row["name"]).strip()
    out: dict[str, dict[str, Any]] = {}
    for sym, counter in votes.items():
        industry, count = counter.most_common(1)[0]
        total = sum(counter.values())
        out[sym] = {
            "industry": industry,
            "industry_confidence": round(count / total, 3) if total else 0.0,
            "name": names.get(sym, sym),
            "index_memberships": int(memberships.get(sym, 0)),
        }
    return out


def _atomic_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    df.to_csv(tmp, index=False)
    tmp.replace(path)


def _atomic_json(payload: dict[str, Any], path: Path) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


def refresh_nifty50_file(nifty_rows: list[dict[str, Any]], *, as_of: str) -> pd.DataFrame:
    """Write the current official NIFTY 50 constituent CSV (same schema as legacy)."""
    rows = []
    for r in nifty_rows:
        rows.append({
            "symbol": str(r["symbol"]).upper().strip(),
            "company_name": r.get("name") or r.get("company_name") or "",
            "industry_nse": r.get("industry") or "",
            "index_name": "NIFTY 50",
            "index_slug": "nifty_50",
            "sector_hint": None,
            "downloaded_date": as_of,
        })
    # Preserve legacy column order.
    cols = ["symbol", "company_name", "industry_nse", "index_name", "index_slug", "sector_hint", "downloaded_date"]
    return pd.DataFrame(rows, columns=cols)


class ClassificationRefreshEngine:
    def __init__(self, *, v4_file: Path | None = None, v5_file: Path | None = None,
                 meta_file: Path | None = None, nifty50_file: Path | None = None,
                 verified_file: Path | None = None):
        self.v4_file = Path(v4_file or V4_FILE)
        self.v5_file = Path(v5_file or V5_FILE)
        self.meta_file = Path(meta_file or META_FILE)
        self.nifty50_file = Path(nifty50_file or NIFTY50_DERIVED_FILE)
        self.verified_file = Path(verified_file or SCREENER_VERIFIED_FILE)

    def run(self) -> bool:
        v4 = pd.read_csv(self.v4_file, low_memory=False)
        lists, errors = fetch_all_nse_constituents()
        if not lists:
            logger.error("[ClassificationV5] No NSE index constituent lists fetched; refusing to write v5")
            return False
        symbol_inds = aggregate_symbol_industries(lists)
        as_of = date.today().isoformat()
        v5, report = build_classification_v5(v4, symbol_inds, as_of=as_of)
        v5, verified_report = apply_screener_verified_overlay(
            v5, self.verified_file, as_of=as_of
        )
        report.update(verified_report)
        report["total_symbols"] = int(len(v5))
        _atomic_csv(v5, self.v5_file)

        nifty_entry = next((e for e in lists if str(e.get("index", "")).lower() == "nifty 50"), None)
        nifty_count = 0
        if nifty_entry and nifty_entry.get("rows"):
            n50 = refresh_nifty50_file(nifty_entry["rows"], as_of=as_of)
            _atomic_csv(n50, self.nifty50_file)
            nifty_count = len(n50)

        meta = {
            **report,
            "fetched_at_utc": pd.Timestamp.utcnow().isoformat(),
            "index_lists_fetched": len(lists),
            "index_list_errors": errors[:25],
            "index_list_error_count": len(errors),
            "nifty50_constituents_written": nifty_count,
            "v5_file": str(self.v5_file),
        }
        _atomic_json(meta, self.meta_file)
        logger.info("[ClassificationV5] v4=%d added=%d mapped=%d other=%d total=%d; nifty50=%d",
                    report["v4_symbols"], report["added_symbols"], report["added_mapped"],
                    report["added_remaining_other"], report["total_symbols"], nifty_count)
        return True


def main() -> int:
    engine = ClassificationRefreshEngine()
    ok = engine.run()
    if not ok:
        return 1
    meta = json.loads(engine.meta_file.read_text(encoding="utf-8"))
    print("=" * 66)
    print("CLASSIFICATION V5 REFRESH")
    print("=" * 66)
    for k in ("as_of", "v4_symbols", "added_symbols", "added_mapped", "added_remaining_other", "total_symbols",
              "index_lists_fetched", "index_list_error_count", "nifty50_constituents_written"):
        print(f"  {k:28s}: {meta.get(k)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
