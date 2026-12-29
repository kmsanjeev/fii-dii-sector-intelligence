"""Database engine/session helpers for the PostgreSQL system of record.

The connection URL comes from ``DATABASE_URL`` in the environment (``.env`` is
loaded by ``engines.common.config``).  This project uses a dedicated
PostgreSQL instance (Docker container ``veda-postgres`` on port 5433); it is
intentionally independent from any other local PostgreSQL server.
"""
from __future__ import annotations

import os
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

# Importing config loads the project's .env (without overriding real env vars).
from engines.common import config as _cfg  # noqa: F401


def get_database_url() -> str:
    url = (os.getenv("DATABASE_URL") or "").strip()
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Provision the dedicated PostgreSQL "
            "instance and set DATABASE_URL in .env."
        )
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def get_psycopg_dsn() -> str:
    """Return a plain libpq DSN accepted by ``psycopg.connect``."""
    return get_database_url().replace("postgresql+psycopg://", "postgresql://", 1)


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return create_engine(
        get_database_url(),
        pool_pre_ping=True,
        future=True,
    )


@lru_cache(maxsize=1)
def get_session_factory():
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False, expire_on_commit=False)


def reset_engine_cache() -> None:
    """Clear cached engine/session factory (useful in tests/after env changes)."""
    get_engine.cache_clear()
    get_session_factory.cache_clear()
