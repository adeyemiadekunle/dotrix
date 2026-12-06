"""Add swarm_sessions, swarm_members, and swarm_messages tables for Swarm Slice 1."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e4f5a6b7c804"
down_revision = "d3e4f5a6b703"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "swarm_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("coordinator_run_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="active", nullable=False),
        sa.Column("max_active_workers", sa.Integer(), server_default="5", nullable=False),
        sa.Column("max_wakeups", sa.Integer(), server_default="30", nullable=False),
        sa.Column("wakeup_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["coordinator_run_id"], ["agent_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_swarm_sessions_coordinator_run_id"), "swarm_sessions", ["coordinator_run_id"])
    op.create_index(op.f("ix_swarm_sessions_owner_user_id"), "swarm_sessions", ["owner_user_id"])
    op.create_index(op.f("ix_swarm_sessions_project_id"), "swarm_sessions", ["project_id"])
    op.create_index(op.f("ix_swarm_sessions_status"), "swarm_sessions", ["status"])
    op.create_index(op.f("ix_swarm_sessions_thread_id"), "swarm_sessions", ["thread_id"])
    op.create_index(
        "ix_swarm_sessions_thread_owner",
        "swarm_sessions",
        ["workspace_id", "thread_id", "owner_user_id", "status"],
    )
    op.create_index(op.f("ix_swarm_sessions_workspace_id"), "swarm_sessions", ["workspace_id"])

    op.create_table(
        "swarm_members",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("swarm_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("role_kind", sa.String(length=20), server_default="author", nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("brief", sa.Text(), nullable=False),
        sa.Column("owned_paths", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("state", sa.String(length=24), server_default="waiting", nullable=False),
        sa.Column("wakeup_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_seen_seq", sa.Integer(), server_default="0", nullable=False),
        sa.Column("encrypted_session", sa.Text(), nullable=True),
        sa.Column("last_summary", sa.Text(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["swarm_id"], ["swarm_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("swarm_id", "name"),
    )
    op.create_index(op.f("ix_swarm_members_state"), "swarm_members", ["state"])
    op.create_index(op.f("ix_swarm_members_swarm_id"), "swarm_members", ["swarm_id"])
    op.create_index(op.f("ix_swarm_members_workspace_id"), "swarm_members", ["workspace_id"])

    op.create_table(
        "swarm_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("swarm_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("sender", sa.String(length=32), nullable=False),
        sa.Column("mentions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("kind", sa.String(length=24), server_default="message", nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["swarm_id"], ["swarm_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("swarm_id", "seq"),
    )
    op.create_index(op.f("ix_swarm_messages_swarm_id"), "swarm_messages", ["swarm_id"])
    op.create_index(op.f("ix_swarm_messages_workspace_id"), "swarm_messages", ["workspace_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_swarm_messages_workspace_id"), table_name="swarm_messages")
    op.drop_index(op.f("ix_swarm_messages_swarm_id"), table_name="swarm_messages")
    op.drop_table("swarm_messages")

    op.drop_index(op.f("ix_swarm_members_workspace_id"), table_name="swarm_members")
    op.drop_index(op.f("ix_swarm_members_swarm_id"), table_name="swarm_members")
    op.drop_index(op.f("ix_swarm_members_state"), table_name="swarm_members")
    op.drop_table("swarm_members")

    op.drop_index(op.f("ix_swarm_sessions_workspace_id"), table_name="swarm_sessions")
    op.drop_index("ix_swarm_sessions_thread_owner", table_name="swarm_sessions")
    op.drop_index(op.f("ix_swarm_sessions_thread_id"), table_name="swarm_sessions")
    op.drop_index(op.f("ix_swarm_sessions_status"), table_name="swarm_sessions")
    op.drop_index(op.f("ix_swarm_sessions_project_id"), table_name="swarm_sessions")
    op.drop_index(op.f("ix_swarm_sessions_owner_user_id"), table_name="swarm_sessions")
    op.drop_index(op.f("ix_swarm_sessions_coordinator_run_id"), table_name="swarm_sessions")
    op.drop_table("swarm_sessions")
