"""Add acp_subagents table for One-Agent ACP Slice 4 bounded on-demand helpers."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d3e4f5a6b703"
down_revision = "c2d3e4f5a602"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "acp_subagents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("parent_run_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("brief", sa.Text(), nullable=False),
        sa.Column("mode", sa.String(length=16), server_default="read_only", nullable=False),
        sa.Column("write_paths", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="queued", nullable=False),
        sa.Column("stop_requested", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("approval_id", sa.Uuid(), nullable=True),
        sa.Column("result_summary", sa.Text(), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("input_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["approval_id"], ["agent_approvals.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_acp_subagents_approval_id"), "acp_subagents", ["approval_id"])
    op.create_index(op.f("ix_acp_subagents_owner_user_id"), "acp_subagents", ["owner_user_id"])
    op.create_index(op.f("ix_acp_subagents_parent_run_id"), "acp_subagents", ["parent_run_id"])
    op.create_index(op.f("ix_acp_subagents_project_id"), "acp_subagents", ["project_id"])
    op.create_index(op.f("ix_acp_subagents_status"), "acp_subagents", ["status"])
    op.create_index(op.f("ix_acp_subagents_thread_id"), "acp_subagents", ["thread_id"])
    op.create_index(
        "ix_acp_subagents_thread_status",
        "acp_subagents",
        ["workspace_id", "thread_id", "owner_user_id", "status"],
    )
    op.create_index(op.f("ix_acp_subagents_workspace_id"), "acp_subagents", ["workspace_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_acp_subagents_workspace_id"), table_name="acp_subagents")
    op.drop_index("ix_acp_subagents_thread_status", table_name="acp_subagents")
    op.drop_index(op.f("ix_acp_subagents_thread_id"), table_name="acp_subagents")
    op.drop_index(op.f("ix_acp_subagents_status"), table_name="acp_subagents")
    op.drop_index(op.f("ix_acp_subagents_project_id"), table_name="acp_subagents")
    op.drop_index(op.f("ix_acp_subagents_parent_run_id"), table_name="acp_subagents")
    op.drop_index(op.f("ix_acp_subagents_owner_user_id"), table_name="acp_subagents")
    op.drop_index(op.f("ix_acp_subagents_approval_id"), table_name="acp_subagents")
    op.drop_table("acp_subagents")
