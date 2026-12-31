"""Build (or verify) the governed PostgreSQL market schema on veda-postgres :5433.

Usage:
  py -3.11 -B scripts/create_market_schema.py
  py -3.11 -B scripts/create_market_schema.py --snapshot data/cache/market_schema_snapshot.json

This creates schema `market` with:
  market.schema_meta
  market.migration_runs
  market.source_file_catalog
  market.equity_bhavcopy_raw        (+ _default partition; yearly _pYYYY created by migration)
  market.fno_bhavcopy_raw           (+ _default partition)
  market.equity_bhavcopy_adjusted   (+ _default partition)
It is idempotent and does not load any source files.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg
from psycopg.rows import dict_row

from backend.db.engine import get_psycopg_dsn
from engines.common import pg_market


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default="data/cache/market_schema_snapshot.json")
    args = ap.parse_args()
    with psycopg.connect(get_psycopg_dsn(), row_factory=dict_row) as con:
        pg_market.ensure_market_schema(con)
        info = pg_market.describe_schema(con)
        server = con.execute(
            "SELECT current_database() AS db, current_setting('server_version') AS version, "
            "current_setting('port') AS port"
        ).fetchone()
    snapshot = {"server": server, "schema": pg_market.SCHEMA, "schema_version": pg_market.SCHEMA_VERSION, **info}
    out = Path(args.snapshot)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snapshot, indent=2, default=str), encoding="utf-8")
    print(f"schema={pg_market.SCHEMA} version={pg_market.SCHEMA_VERSION} tables={len(info['tables'])} snapshot={out}")
    for t in info["tables"]:
        print(f"  {t['table_name']:34s} kind={t['relkind']} parent={t['parent_table'] or '-'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
