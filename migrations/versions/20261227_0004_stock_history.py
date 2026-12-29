"""Add stock history mirror tables in the core schema.

Revision ID: 20261227_0004
Revises: 20261227_0003
Create Date: 2026-12-27
"""
from __future__ import annotations

from alembic import op

from backend.db.schema import metadata

revision = "20261227_0004"
down_revision = "20261227_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    metadata.tables["core.stock_history"].create(bind=bind, checkfirst=True)
    metadata.tables["core.stock_history_catalog"].create(bind=bind, checkfirst=True)
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_stock_history_symbol_date "
        "ON core.stock_history (symbol, date)"
    )


def downgrade() -> None:
    bind = op.get_bind()
    op.execute("DROP INDEX IF EXISTS core.idx_stock_history_symbol_date")
    metadata.tables["core.stock_history_catalog"].drop(bind=bind, checkfirst=True)
    metadata.tables["core.stock_history"].drop(bind=bind, checkfirst=True)
