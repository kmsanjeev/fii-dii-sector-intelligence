"""Small SQLite-compatible connection wrapper around psycopg for repositories.

Existing modules use sqlite-style ``?`` placeholders, dict-like rows and
``with connection as con:`` commit/rollback scopes.  ``PgCompatConnection``
preserves that shape while executing against PostgreSQL.  New code should
still prefer explicit SQLAlchemy/psycopg queries; this is a migration bridge
for the SQLite/DuckDB-era stores.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

import psycopg
from psycopg.rows import dict_row

_INSERT_OR_IGNORE_RE = re.compile(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO", re.IGNORECASE)


def _translate_placeholders(sql: str) -> str:
    # SQLite uses qmark placeholders; psycopg uses %s. These repositories do
    # not contain literal '?' inside SQL string values.
    translated = sql.replace("?", "%s")
    if _INSERT_OR_IGNORE_RE.match(translated):
        translated = _INSERT_OR_IGNORE_RE.sub("INSERT INTO", translated, count=1).rstrip().rstrip(";")
        if "ON CONFLICT" not in translated.upper():
            translated += " ON CONFLICT DO NOTHING"
    return translated


class PgCompatConnection:
    def __init__(self, dsn: str, *, read_only: bool = False):
        self._read_only = read_only
        self._conn = psycopg.connect(dsn, row_factory=dict_row)
        if read_only:
            self._conn.execute("SET TRANSACTION READ ONLY")

    def execute(self, sql: str, params: Iterable[Any] | None = None):
        cur = self._conn.cursor()
        translated = _translate_placeholders(sql)
        if translated.strip().upper().startswith("BEGIN IMMEDIATE"):
            # SQLite write-lock hint; psycopg transactions start implicitly.
            translated = "SELECT 1"
        if params is None:
            cur.execute(translated)
        else:
            cur.execute(translated, tuple(params))
        return cur

    def executescript(self, script: str) -> None:
        # DDL scripts are handled by Alembic/SQLAlchemy in the Postgres path;
        # keep a basic multi-statement fallback for callers that need it.
        with self._conn.cursor() as cur:
            cur.execute(script)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "PgCompatConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        try:
            if exc_type is None:
                self._conn.commit()
            else:
                self._conn.rollback()
        finally:
            self._conn.close()
        return False
