"""Add PRED-001 durable persistence tables to the research schema.

Revision ID: 20261227_0002
Revises: 20261227_0001
Create Date: 2026-12-27
"""
from __future__ import annotations

from alembic import op

from backend.db.schema import metadata

revision = "20261227_0002"
down_revision = "20261227_0001"
branch_labels = None
depends_on = None

_PRED_TABLES = (
    "pred_predictions",
    "pred_outcomes",
    "pred_evaluations",
    "pred_domain_performance",
    "pred_signal_performance",
    "pred_audit_ledger",
    "pred_human_evaluations",
)


def upgrade() -> None:
    bind = op.get_bind()
    for table_name in _PRED_TABLES:
        metadata.tables[f"research.{table_name}"].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    for table_name in reversed(_PRED_TABLES):
        metadata.tables[f"research.{table_name}"].drop(bind=bind, checkfirst=True)
