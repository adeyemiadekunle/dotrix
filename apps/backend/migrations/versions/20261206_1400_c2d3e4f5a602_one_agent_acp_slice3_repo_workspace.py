"""Add thread_repo_workspaces and workspace_commands tables for One-Agent ACP Slice 3."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c2d3e4f5a602"
down_revision = "b1c2d3e4f501"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "thread_repo_workspaces",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("repo_full_name", sa.String(length=200), nullable=False),
        sa.Column("base_branch", sa.String(length=120), nullable=False),
        sa.Column("base_sha", sa.String(length=64), nullable=True),
        sa.Column("location", sa.String(length=16), nullable=False),
        sa.Column("runner_id", sa.Uuid(), nullable=True),
        sa.Column("runner_name", sa.String(length=120), nullable=True),
        sa.Column("sandbox_ref", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="ready", nullable=False),
        sa.Column("diff_text", sa.Text(), server_default="", nullable=False),
        sa.Column("files_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("tree_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("terminal_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("review_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("revision", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["runner_id"], ["coding_runners.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("thread_id", "owner_user_id"),
    )
    op.create_index(op.f("ix_thread_repo_workspaces_owner_user_id"), "thread_repo_workspaces", ["owner_user_id"])
    op.create_index(op.f("ix_thread_repo_workspaces_project_id"), "thread_repo_workspaces", ["project_id"])
    op.create_index(op.f("ix_thread_repo_workspaces_runner_id"), "thread_repo_workspaces", ["runner_id"])
    op.create_index(op.f("ix_thread_repo_workspaces_thread_id"), "thread_repo_workspaces", ["thread_id"])
    op.create_index(op.f("ix_thread_repo_workspaces_workspace_id"), "thread_repo_workspaces", ["workspace_id"])

    op.create_table(
        "workspace_commands",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("thread_workspace_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("runner_id", sa.Uuid(), nullable=True),
        sa.Column("repo_full_name", sa.String(length=200), nullable=False),
        sa.Column("base_branch", sa.String(length=120), nullable=False),
        sa.Column("base_sha", sa.String(length=64), nullable=True),
        sa.Column("op", sa.String(length=16), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="queued", nullable=False),
        sa.Column("lease_token", sa.Integer(), server_default="0", nullable=False),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stop_requested", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("result_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["runner_id"], ["coding_runners.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["thread_workspace_id"], ["thread_repo_workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_workspace_commands_owner_user_id"), "workspace_commands", ["owner_user_id"])
    op.create_index(op.f("ix_workspace_commands_project_id"), "workspace_commands", ["project_id"])
    op.create_index(op.f("ix_workspace_commands_run_id"), "workspace_commands", ["run_id"])
    op.create_index(op.f("ix_workspace_commands_runner_id"), "workspace_commands", ["runner_id"])
    op.create_index(op.f("ix_workspace_commands_status"), "workspace_commands", ["status"])
    op.create_index(
        op.f("ix_workspace_commands_thread_workspace_id"), "workspace_commands", ["thread_workspace_id"]
    )
    op.create_index(op.f("ix_workspace_commands_workspace_id"), "workspace_commands", ["workspace_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_workspace_commands_workspace_id"), table_name="workspace_commands")
    op.drop_index(op.f("ix_workspace_commands_thread_workspace_id"), table_name="workspace_commands")
    op.drop_index(op.f("ix_workspace_commands_status"), table_name="workspace_commands")
    op.drop_index(op.f("ix_workspace_commands_runner_id"), table_name="workspace_commands")
    op.drop_index(op.f("ix_workspace_commands_run_id"), table_name="workspace_commands")
    op.drop_index(op.f("ix_workspace_commands_project_id"), table_name="workspace_commands")
    op.drop_index(op.f("ix_workspace_commands_owner_user_id"), table_name="workspace_commands")
    op.drop_table("workspace_commands")

    op.drop_index(op.f("ix_thread_repo_workspaces_workspace_id"), table_name="thread_repo_workspaces")
    op.drop_index(op.f("ix_thread_repo_workspaces_thread_id"), table_name="thread_repo_workspaces")
    op.drop_index(op.f("ix_thread_repo_workspaces_runner_id"), table_name="thread_repo_workspaces")
    op.drop_index(op.f("ix_thread_repo_workspaces_project_id"), table_name="thread_repo_workspaces")
    op.drop_index(op.f("ix_thread_repo_workspaces_owner_user_id"), table_name="thread_repo_workspaces")
    op.drop_table("thread_repo_workspaces")
