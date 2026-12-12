"""Add unified_conversation flag to projects.

Revision ID: c0d146a04615
Revises: c0d146a04614
Create Date: 2026-12-03 22:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c0d146a04615"
down_revision: str | None = "c0d146a04614"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("unified_conversation", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("projects", "unified_conversation")
