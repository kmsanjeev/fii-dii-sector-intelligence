"""Phase 2: mirror processed CSV/Parquet datasets into PostgreSQL.

Usage:
    py -3.11 -B scripts/migrate_csv_parquet_to_postgres.py
    py -3.11 -B scripts/migrate_csv_parquet_to_postgres.py --force --verify
    py -3.11 -B scripts/migrate_csv_parquet_to_postgres.py --include-stock-history

Existing files remain untouched as rollback backups.  The managed dataset
set covers data/intelligence, data/NSE/results, shareholding, equity_master,
corporate_actions, delivery, indices, fpi, reference, historical, BSE and the
other small processed directories.  Raw bhavcopy archives, adjusted_equity
daily partitions and stock_history are handled separately; stock_history can
be rebuilt with ``--include-stock-history``.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.common import config as cfg  # noqa: E402,F401 - loads .env and installs bridge
from engines.common import pg_datasets  # noqa: E402
from engines.common import pg_stock_history  # noqa: E402


def _verify_datasets() -> dict:
    import psycopg
    from psycopg.rows import dict_row

    from backend.db.engine import get_psycopg_dsn

    root = Path(cfg.DATA_DIR)
    checked = 0
    mismatches: list[dict] = []
    verified = []
    with psycopg.connect(get_psycopg_dsn(), row_factory=dict_row) as con:
        rows = con.execute(
            "SELECT * FROM core.dataset_catalog ORDER BY dataset_key"
        ).fetchall()
        for row in rows:
            key = row["dataset_key"]
            path = root / key
            checked += 1
            try:
                if not path.exists():
                    mismatches.append(
                        {"dataset_key": key, "issues": ["source file missing (PG-only dataset)"]}
                    )
                    continue
                if row["format"] == "csv":
                    original = pg_datasets._ORIG_READ_CSV(path, low_memory=False)
                else:
                    original = pg_datasets._ORIG_READ_PARQUET(path)
                frame = pg_datasets._read_from_pg(con, row)
                issues = []
                if original.shape != frame.shape:
                    issues.append(f"shape {original.shape} != {frame.shape}")
                if list(original.columns) != list(frame.columns):
                    issues.append("column names differ")
                if not issues and len(original):
                    index = min(1, len(original) - 1)
                    for column in original.columns[:5]:
                        left = original.iloc[index][column]
                        right = frame.iloc[index][column]
                        try:
                            if left == right or (left != left and right != right):
                                continue
                            if abs(float(left) - float(right)) < 1e-6:
                                continue
                        except Exception:
                            pass
                        issues.append(f"sample mismatch in column {column}")
                        break
                if issues:
                    mismatches.append({"dataset_key": key, "issues": issues[:3]})
                verified.append(
                    {
                        "dataset_key": key,
                        "rows": int(frame.shape[0]),
                        "columns": int(frame.shape[1]),
                        "status": "PASS" if not issues else "MISMATCH",
                    }
                )
            except Exception as exc:  # noqa: BLE001
                mismatches.append(
                    {"dataset_key": key, "issues": [f"{type(exc).__name__}: {exc}"]}
                )
                verified.append({"dataset_key": key, "status": "ERROR"})
    return {
        "checked": checked,
        "mismatches": mismatches,
        "datasets": verified,
        "status": "PASS" if not mismatches else "FAIL",
    }


def _verify_stock_history() -> dict:
    import psycopg
    from psycopg.rows import dict_row

    from backend.db.engine import get_psycopg_dsn

    root = Path(cfg.STOCK_HISTORY_CACHE)
    files = sorted(p for p in root.glob("*.parquet") if ".tmp" not in p.name.lower())
    mismatches: list[dict] = []
    with psycopg.connect(get_psycopg_dsn(), row_factory=dict_row) as con:
        total = con.execute("SELECT COUNT(*) AS n FROM core.stock_history").fetchone()["n"]
        symbols = con.execute(
            "SELECT COUNT(DISTINCT symbol) AS n FROM core.stock_history"
        ).fetchone()["n"]
        catalog_count = con.execute(
            "SELECT COUNT(*) AS n FROM core.stock_history_catalog"
        ).fetchone()["n"]
    for path in files[:20]:
        symbol = path.stem.upper()
        try:
            original = pg_datasets._ORIG_READ_PARQUET(path)
            got = pg_stock_history.try_read_stock_history(path)
            if got is None:
                mismatches.append({"symbol": symbol, "issues": ["PG read returned None"]})
                continue
            issues = []
            if original.shape != got.shape:
                issues.append(f"shape {original.shape} != {got.shape}")
            if list(original.columns) != list(got.columns):
                issues.append("column names differ")
            if issues:
                mismatches.append({"symbol": symbol, "issues": issues})
        except Exception as exc:  # noqa: BLE001
            mismatches.append({"symbol": symbol, "issues": [str(exc)]})
    return {
        "files": len(files),
        "pg_rows": int(total),
        "pg_symbols": int(symbols),
        "catalog_rows": int(catalog_count),
        "sample_checked": min(20, len(files)),
        "mismatches": mismatches,
        "status": "PASS" if not mismatches and int(catalog_count) == len(files) else "FAIL",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Re-sync unchanged files too")
    parser.add_argument("--verify", action="store_true", help="Verify catalogs after sync")
    parser.add_argument(
        "--include-stock-history",
        action="store_true",
        help="Rebuild core.stock_history from per-symbol parquet files",
    )
    parser.add_argument(
        "--skip-datasets",
        action="store_true",
        help="Only run selected extra steps (e.g. stock history)",
    )
    parser.add_argument("--report", default=None, help="Write JSON report to this path")
    args = parser.parse_args()

    started = time.time()
    report: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "force": args.force,
    }
    if not args.skip_datasets:
        sync = pg_datasets.sync_all_datasets(force=args.force)
        report["datasets_sync"] = {
            "synced": len(sync["synced"]),
            "errors": sync["errors"],
            "rows": sum(int(item.get("row_count") or 0) for item in sync["synced"]),
            "synced_items": sync["synced"],
        }
    if args.include_stock_history:
        report["stock_history_sync"] = pg_stock_history.rebuild_stock_history_from_parquet()
    if args.verify:
        if not args.skip_datasets:
            report["datasets_verify"] = _verify_datasets()
        if args.include_stock_history:
            report["stock_history_verify"] = _verify_stock_history()
    report["elapsed_s"] = round(time.time() - started, 1)
    errors = list((report.get("datasets_sync") or {}).get("errors") or [])
    status = "PASS"
    if errors:
        status = "PASS_WITH_EMPTY_FILES" if all(
            "EmptyDataError" in error.get("error", "") for error in errors
        ) else "FAIL"
    for key in ("datasets_verify", "stock_history_verify"):
        if key in report and report[key].get("status") != "PASS":
            status = "FAIL"
    report["status"] = status
    if args.report:
        Path(args.report).write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "datasets_sync"} | {
        "datasets_sync": {
            "synced": report.get("datasets_sync", {}).get("synced"),
            "rows": report.get("datasets_sync", {}).get("rows"),
            "errors": report.get("datasets_sync", {}).get("errors"),
        }
    }, indent=2, default=str))
    return 0 if status in {"PASS", "PASS_WITH_EMPTY_FILES"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
