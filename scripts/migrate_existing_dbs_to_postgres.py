"""Phase 1 migration: existing SQLite + DuckDB databases -> PostgreSQL.

Sources (read-only):
  data/auth/users.db
  data/rsi_cross/saved_screens.sqlite3
  data/rsi_cross/rsi_cross.duckdb
  data/research/runtime/research_platform.sqlite3

Target: dedicated PostgreSQL configured by DATABASE_URL (default project
container veda-postgres on 127.0.0.1:5433).  The migration is transactional
and idempotent (truncates only managed target tables before reloading).
"""
from __future__ import annotations

import json
import math
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

import duckdb
import psycopg
from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db.engine import get_psycopg_dsn  # noqa: E402
from backend.db.schema import metadata, table_columns  # noqa: E402

AUTH_DB = ROOT / "data" / "auth" / "users.db"
SAVED_SCREENS_DB = ROOT / "data" / "rsi_cross" / "saved_screens.sqlite3"
RSI_DUCKDB = ROOT / "data" / "rsi_cross" / "rsi_cross.duckdb"
RESEARCH_DB = ROOT / "data" / "research" / "runtime" / "research_platform.sqlite3"
REPORT_PATH = ROOT / "docs" / "audits" / "POSTGRES_PHASE1_MIGRATION_2026-12-27.json"

RSI_TABLES = [
    "universe", "cash_bars", "futures_bars", "futures_contracts",
    "futures_snapshots", "nifty_daily", "meta",
]


def _pg_value(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, (bytes, bytearray)):
        return v.decode("utf-8", errors="replace")
    if isinstance(v, (datetime, date, bool, int, float, str)):
        return v
    return str(v)


def _copy_rows(cur, schema: str, table: str, columns: list[str], rows_iter) -> int:
    ident = f'"{schema}"."{table}"'
    col_sql = ", ".join(f'"{c}"' for c in columns)
    n = 0
    with cur.copy(f"COPY {ident} ({col_sql}) FROM STDIN") as copy:
        for row in rows_iter:
            copy.write_row(tuple(_pg_value(v) for v in row))
            n += 1
    return n


def _sqlite_rows(con: sqlite3.Connection, table: str, columns: list[str], bool_cols=()):
    col_sql = ", ".join(f'"{c}"' for c in columns)
    for row in con.execute(f'SELECT {col_sql} FROM "{table}"'):
        out = []
        for c, v in zip(columns, row):
            if c in bool_cols and v is not None:
                v = bool(v)
            out.append(v)
        yield tuple(out)


def _run_alembic() -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("prepend_sys_path", str(ROOT))
    command.upgrade(cfg, "head")


def _truncate_all(cur) -> None:
    names = []
    for key in metadata.tables:
        schema, table = key.split(".", 1)
        names.append(f'"{schema}"."{table}"')
    cur.execute("TRUNCATE TABLE " + ", ".join(names) + " RESTART IDENTITY CASCADE")


def _migrate_auth(cur) -> dict:
    con = sqlite3.connect(f"file:{AUTH_DB}?mode=ro", uri=True)
    counts = {}
    try:
        specs = [
            ("auth", "users", ["id", "email", "password_hash", "salt", "role", "active", "created_at"], ("active",)),
            ("auth", "sessions", ["token", "user_id", "created_at", "expires_at"], ()),
            ("auth", "api_keys", ["id", "user_id", "name", "key_prefix", "key_hash", "created_at", "last_used_at", "active"], ("active",)),
        ]
        for schema, table, cols, bool_cols in specs:
            counts[f"{schema}.{table}"] = _copy_rows(
                cur, schema, table, cols, _sqlite_rows(con, table, cols, bool_cols)
            )
    finally:
        con.close()
    return counts


def _migrate_saved_screens(cur) -> dict:
    con = sqlite3.connect(f"file:{SAVED_SCREENS_DB}?mode=ro", uri=True)
    try:
        cols = table_columns("rsi_cross", "saved_screens")
        n = _copy_rows(
            cur, "rsi_cross", "saved_screens", cols,
            _sqlite_rows(con, "saved_screens", cols),
        )
    finally:
        con.close()
    cur.execute(
        "SELECT setval(pg_get_serial_sequence('rsi_cross.saved_screens','id'), "
        "COALESCE((SELECT max(id) FROM rsi_cross.saved_screens), 0) + 1, false)"
    )
    return {"rsi_cross.saved_screens": n}


def _migrate_research(cur) -> dict:
    con = sqlite3.connect(f"file:{RESEARCH_DB}?mode=ro", uri=True)
    counts = {}
    try:
        source_tables = {
            r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        research_tables = [
            key.split(".", 1)[1]
            for key in metadata.tables
            if key.startswith("research.")
        ]
        for table in research_tables:
            if table not in source_tables:
                counts[f"research.{table}"] = 0
                continue
            cols = table_columns("research", table)
            source_cols = {
                r[1] for r in con.execute(f'PRAGMA table_info("{table}")')
            }
            select_cols = [c for c in cols if c in source_cols]
            # Preserve target column order; fill missing columns with NULL.
            raw_rows = con.execute(
                "SELECT " + ", ".join(f'"{c}"' for c in select_cols) + f' FROM "{table}"'
            ).fetchall()

            def _gen(raw_rows=raw_rows, cols=cols, select_cols=select_cols):
                idx = {c: i for i, c in enumerate(select_cols)}
                for raw in raw_rows:
                    yield tuple(raw[idx[c]] if c in idx else None for c in cols)

            counts[f"research.{table}"] = _copy_rows(cur, "research", table, cols, _gen())
    finally:
        con.close()
    return counts


def _migrate_rsi_cross(cur) -> dict:
    counts = {}
    con = duckdb.connect(str(RSI_DUCKDB), read_only=True)
    try:
        for table in RSI_TABLES:
            cols = table_columns("rsi_cross", table)
            cur_src = con.execute(f'SELECT {", ".join(chr(34)+c+chr(34) for c in cols)} FROM "{table}"')
            def _gen(cur_src=cur_src):
                while True:
                    chunk = cur_src.fetchmany(10000)
                    if not chunk:
                        break
                    for row in chunk:
                        yield row
            counts[f"rsi_cross.{table}"] = _copy_rows(cur, "rsi_cross", table, cols, _gen())
    finally:
        con.close()
    return counts


def _verify(existing_counts: dict) -> tuple[dict, list[str]]:
    """Compare source and target row counts for every migrated table."""
    expected: dict[str, int] = {}
    auth_con = sqlite3.connect(f"file:{AUTH_DB}?mode=ro", uri=True)
    for t in ("users", "sessions", "api_keys"):
        expected[f"auth.{t}"] = auth_con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
    auth_con.close()
    ss_con = sqlite3.connect(f"file:{SAVED_SCREENS_DB}?mode=ro", uri=True)
    expected["rsi_cross.saved_screens"] = ss_con.execute("SELECT count(*) FROM saved_screens").fetchone()[0]
    ss_con.close()
    rs_con = sqlite3.connect(f"file:{RESEARCH_DB}?mode=ro", uri=True)
    for (t,) in rs_con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall():
        if f"research.{t}" in existing_counts:
            expected[f"research.{t}"] = rs_con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
    rs_con.close()
    dcon = duckdb.connect(str(RSI_DUCKDB), read_only=True)
    for t in RSI_TABLES:
        expected[f"rsi_cross.{t}"] = dcon.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
    dcon.close()
    mismatches = [k for k, v in expected.items() if existing_counts.get(k) != v]
    return expected, mismatches


def main() -> int:
    print("Running Alembic migrations ...", flush=True)
    _run_alembic()
    print("Connecting to target PostgreSQL ...", flush=True)
    dsn = get_psycopg_dsn()
    counts: dict[str, int] = {}
    with psycopg.connect(dsn) as con:
        with con.cursor() as cur:
            _truncate_all(cur)
            counts.update(_migrate_auth(cur))
            counts.update(_migrate_saved_screens(cur))
            counts.update(_migrate_rsi_cross(cur))
            counts.update(_migrate_research(cur))
        con.commit()
        with con.cursor() as cur:
            # Verify target counts directly from Postgres.
            target_counts: dict[str, int] = {}
            for key in sorted(counts):
                schema, table = key.split(".", 1)
                cur.execute(f'SELECT count(*) FROM "{schema}"."{table}"')
                target_counts[key] = cur.fetchone()[0]
            expected, mismatches = _verify(target_counts)
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "database": "dedicated veda-postgres (127.0.0.1:5433/veda)",
        "tables": target_counts,
        "expected": expected,
        "mismatches": mismatches,
        "status": "PASS" if not mismatches else "FAIL",
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\nMigrated tables:")
    for k in sorted(target_counts):
        print(f"  {k:42s} {target_counts[k]:>8d} / expected {expected.get(k, -1):>8d}")
    print(f"\nStatus: {report['status']}  mismatches={mismatches}")
    print(f"Report: {REPORT_PATH}")
    return 0 if not mismatches else 1


if __name__ == "__main__":
    raise SystemExit(main())
