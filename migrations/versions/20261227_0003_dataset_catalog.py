"""Add processed dataset catalog table in the core schema.

Revision ID: 20261227_0003
Revises: 20261227_0002
Create Date: 2026-12-27
"""
from __future__ import annotations

from alembic import op

from backend.db.schema import metadata

revision = "20261227_0003"
down_revision = "20261227_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    metadata.tables["core.dataset_catalog"].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    metadata.tables["core.dataset_catalog"].drop(bind=bind, checkfirst=True)
