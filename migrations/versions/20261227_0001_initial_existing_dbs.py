"""Initial PostgreSQL schema for auth, RSI Cross, saved screens and research.

Revision ID: 20261227_0001
Revises:
Create Date: 2026-12-27
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

from backend.db.schema import metadata

revision = "20261227_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    for schema_name in ("auth", "rsi_cross", "research", "core"):
        op.execute(sa.text(f'CREATE SCHEMA IF NOT EXISTS "{schema_name}"'))
    metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    metadata.drop_all(bind=bind, checkfirst=True)
