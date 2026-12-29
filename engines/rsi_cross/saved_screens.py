"""Per-user saved RSI Cross screens.

Production uses the PostgreSQL ``rsi_cross.saved_screens`` table.  An explicit
non-default sqlite path (used by isolated tests/legacy tooling) keeps the
stdlib SQLite implementation.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from engines.common import config as cfg

from .indicators import normalize_timeframe

_DEFAULT_SQLITE_PATH = Path(cfg.RSI_CROSS_SAVED_SCREENS_DB)

MAX_NAME_LENGTH = 80
MIN_NAME_LENGTH = 2
MAX_QUERY_LENGTH = 1000


class SavedScreenError(RuntimeError):
    """Base error for saved-screen operations."""


class SavedScreenExists(SavedScreenError):
    """Raised when the user already has a screen with the same name."""


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "user_id": str(row["user_id"]),
        "name": str(row["name"]),
        "query_string": str(row["query_string"] or ""),
        "timeframe": str(row["timeframe"] or "1D"),
        "created_at": str(row["created_at"]),
    }


class SavedScreensStore:
    def __init__(self, db_path: Path | str | None = None):
        self.db_path = Path(db_path) if db_path is not None else Path(cfg.RSI_CROSS_SAVED_SCREENS_DB)
        self._use_postgres = (
            bool((os.environ.get("DATABASE_URL") or "").strip())
            and self.db_path == _DEFAULT_SQLITE_PATH
        )
        if not self._use_postgres:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @property
    def _table(self) -> str:
        return "rsi_cross.saved_screens" if self._use_postgres else "saved_screens"

    def _connect(self):
        if self._use_postgres:
            from backend.db.compat import PgCompatConnection
            from backend.db.engine import get_psycopg_dsn

            return PgCompatConnection(get_psycopg_dsn())
        con = sqlite3.connect(str(self.db_path), timeout=10)
        con.row_factory = sqlite3.Row
        return con

    def _init_db(self) -> None:
        if self._use_postgres:
            from sqlalchemy import text as sa_text

            from backend.db.engine import get_engine
            from backend.db.schema import saved_screens as saved_screens_table

            engine = get_engine()
            with engine.begin() as c:
                c.execute(sa_text("CREATE SCHEMA IF NOT EXISTS rsi_cross"))
            saved_screens_table.create(engine, checkfirst=True)
            return
        with self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS saved_screens (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id      TEXT NOT NULL,
                    name         TEXT NOT NULL,
                    query_string TEXT NOT NULL DEFAULT '',
                    timeframe    TEXT NOT NULL DEFAULT '1D',
                    created_at   TEXT NOT NULL,
                    UNIQUE (user_id, name)
                )
                """
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_saved_screens_user ON saved_screens(user_id, created_at)"
            )

    def list(self, user_id: str) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                f"SELECT * FROM {self._table} WHERE user_id = ? ORDER BY created_at DESC, id DESC",
                (str(user_id),),
            ).fetchall()
        return [_row_to_dict(row) for row in rows]

    def create(
        self,
        user_id: str,
        name: str,
        query_string: str = "",
        timeframe: str = "1D",
    ) -> dict[str, Any]:
        clean_name = str(name or "").strip()
        if len(clean_name) < MIN_NAME_LENGTH or len(clean_name) > MAX_NAME_LENGTH:
            raise ValueError(f"Screen name must be between {MIN_NAME_LENGTH} and {MAX_NAME_LENGTH} characters.")
        clean_query = str(query_string or "").strip().lstrip("?")
        if "\n" in clean_query or "\r" in clean_query:
            raise ValueError("Screen query must be a single line.")
        if len(clean_query) > MAX_QUERY_LENGTH:
            raise ValueError(f"Screen query must be at most {MAX_QUERY_LENGTH} characters.")
        clean_timeframe = normalize_timeframe(timeframe)
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as con:
            if self._use_postgres:
                try:
                    row = con.execute(
                        f"INSERT INTO {self._table} (user_id, name, query_string, timeframe, created_at) "
                        "VALUES (?, ?, ?, ?, ?) RETURNING id",
                        (str(user_id), clean_name, clean_query, clean_timeframe, created_at),
                    ).fetchone()
                except Exception as exc:
                    if getattr(exc, "sqlstate", None) == "23505":
                        raise SavedScreenExists("You already have a saved screen with that name.") from exc
                    raise
                screen_id = int(row["id"])
            else:
                try:
                    cur = con.execute(
                        f"INSERT INTO {self._table} (user_id, name, query_string, timeframe, created_at) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (str(user_id), clean_name, clean_query, clean_timeframe, created_at),
                    )
                except sqlite3.IntegrityError as exc:
                    raise SavedScreenExists("You already have a saved screen with that name.") from exc
                screen_id = int(cur.lastrowid)
        return {
            "id": screen_id,
            "user_id": str(user_id),
            "name": clean_name,
            "query_string": clean_query,
            "timeframe": clean_timeframe,
            "created_at": created_at,
        }

    def delete(self, user_id: str, screen_id: int) -> bool:
        with self._connect() as con:
            cur = con.execute(
                f"DELETE FROM {self._table} WHERE id = ? AND user_id = ?",
                (int(screen_id), str(user_id)),
            )
            return bool(cur.rowcount)
