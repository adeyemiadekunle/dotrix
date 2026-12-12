"""Persist a person's explicit memory separately for each project."""

import sqlalchemy as sa
from alembic import op

revision = "98e1bd72af90"
down_revision = "d3e4f5a6b703"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_memory_notes",
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("note", sa.String(1200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM project_memory_notes LIMIT 1")).first():
        raise RuntimeError("Export or forget saved workspace memory before downgrading")
    op.drop_table("project_memory_notes")
