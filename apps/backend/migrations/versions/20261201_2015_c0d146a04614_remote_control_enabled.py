"""Add remote_control_enabled to users and remote_pairing_tokens table.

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
    op.create_table(
        "remote_pairing_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_key", sa.String(length=24), nullable=True),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("code_hash", name=op.f("uq_remote_pairing_tokens_code_hash")),
    )
    op.create_index(op.f("ix_remote_pairing_tokens_user_id"), "remote_pairing_tokens", ["user_id"])
    op.create_index(op.f("ix_remote_pairing_tokens_code_hash"), "remote_pairing_tokens", ["code_hash"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_remote_pairing_tokens_code_hash"), table_name="remote_pairing_tokens")
    op.drop_index(op.f("ix_remote_pairing_tokens_user_id"), table_name="remote_pairing_tokens")
    op.drop_table("remote_pairing_tokens")
    op.drop_column("users", "remote_control_enabled")
