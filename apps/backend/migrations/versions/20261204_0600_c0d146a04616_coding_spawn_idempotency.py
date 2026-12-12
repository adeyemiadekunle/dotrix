"""Add spawn idempotency_key and context refs to coding_runs.

Revision ID: c0d146a04616
Revises: c0d146a04615
Create Date: 2026-12-04 06:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c0d146a04616"
down_revision: str | None = "c0d146a04615"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("coding_runs", sa.Column("idempotency_key", sa.String(length=128), nullable=True))
    op.add_column("coding_runs", sa.Column("spawn_context_refs", postgresql.JSONB(), nullable=True))
    op.create_index(
        "uq_coding_runs_workspace_idempotency_key",
        "coding_runs",
        ["workspace_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_coding_runs_workspace_idempotency_key", table_name="coding_runs")
    op.drop_column("coding_runs", "spawn_context_refs")
    op.drop_column("coding_runs", "idempotency_key")
