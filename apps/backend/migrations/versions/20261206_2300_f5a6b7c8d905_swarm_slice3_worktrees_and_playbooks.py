"""Add Swarm Slice 3 per-worker slice worktree metadata and optional Swarm playbook mode on automations."""

import sqlalchemy as sa
from alembic import op

revision = "f5a6b7c8d905"
down_revision = "e4f5a6b7c804"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("swarm_members", sa.Column("slice_branch", sa.String(length=120), nullable=True))
    op.add_column(
        "swarm_members",
        sa.Column("workspace_status", sa.String(length=24), server_default="shared", nullable=False),
    )
    op.add_column("swarm_members", sa.Column("slice_diff_sha", sa.String(length=64), nullable=True))
    op.add_column(
        "automations",
        sa.Column("mode", sa.String(length=20), server_default="single", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("automations", "mode")
    op.drop_column("swarm_members", "slice_diff_sha")
    op.drop_column("swarm_members", "workspace_status")
    op.drop_column("swarm_members", "slice_branch")
