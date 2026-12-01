"""Add remote_control_enabled to users.

Revision ID: c0d146a04614
Revises: c0d146a04613
Create Date: 2026-12-01 20:15:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c0d146a04614"
down_revision: str | None = "c0d146a04613"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("remote_control_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("users", "remote_control_enabled")
