"""Add fx_acp chat runtime, unified approval/activity IDs, tool receipts, and scratch workspaces."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b1c2d3e4f501"
down_revision = "a04f7359ce10"
branch_labels = None
depends_on = None

_BASE_RUNTIMES = ("deepagents", "fx")


def _runtime_constraint(runtimes: tuple[str, ...]) -> None:
    constraint = op.f("ck_agent_runs_chatruntime")
    op.drop_constraint(constraint, "agent_runs", type_="check")
    op.create_check_constraint(constraint, "agent_runs", sa.column("chat_runtime").in_(runtimes))


def upgrade() -> None:
    _runtime_constraint((*_BASE_RUNTIMES, "fx_acp"))
    op.add_column("agent_approvals", sa.Column("activity_id", sa.String(length=128), nullable=True))
    op.create_index(op.f("ix_agent_approvals_activity_id"), "agent_approvals", ["activity_id"])
    op.add_column("agent_runtime_calls", sa.Column("receipt", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("notifications", sa.Column("approval_id", sa.Uuid(), nullable=True))
    op.add_column("notifications", sa.Column("activity_id", sa.String(length=128), nullable=True))
    op.create_index(op.f("ix_notifications_approval_id"), "notifications", ["approval_id"])
    op.create_foreign_key(
        op.f("fk_notifications_approval_id_agent_approvals"),
        "notifications",
        "agent_approvals",
        ["approval_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_table(
        "scratch_workspaces",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("files_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("revision", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("thread_id", "owner_user_id"),
    )
    op.create_index(op.f("ix_scratch_workspaces_owner_user_id"), "scratch_workspaces", ["owner_user_id"])
    op.create_index(op.f("ix_scratch_workspaces_project_id"), "scratch_workspaces", ["project_id"])
    op.create_index(op.f("ix_scratch_workspaces_thread_id"), "scratch_workspaces", ["thread_id"])
    op.create_index(op.f("ix_scratch_workspaces_workspace_id"), "scratch_workspaces", ["workspace_id"])


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM agent_runs WHERE chat_runtime = 'fx_acp' LIMIT 1")).first():
        raise RuntimeError("Archive or remove fx_acp runs before downgrading this migration")
    op.drop_index(op.f("ix_scratch_workspaces_workspace_id"), table_name="scratch_workspaces")
    op.drop_index(op.f("ix_scratch_workspaces_thread_id"), table_name="scratch_workspaces")
    op.drop_index(op.f("ix_scratch_workspaces_project_id"), table_name="scratch_workspaces")
    op.drop_index(op.f("ix_scratch_workspaces_owner_user_id"), table_name="scratch_workspaces")
    op.drop_table("scratch_workspaces")
    op.drop_constraint(op.f("fk_notifications_approval_id_agent_approvals"), "notifications", type_="foreignkey")
    op.drop_index(op.f("ix_notifications_approval_id"), table_name="notifications")
    op.drop_column("notifications", "activity_id")
    op.drop_column("notifications", "approval_id")
    op.drop_column("agent_runtime_calls", "receipt")
    op.drop_index(op.f("ix_agent_approvals_activity_id"), table_name="agent_approvals")
    op.drop_column("agent_approvals", "activity_id")
    _runtime_constraint(_BASE_RUNTIMES)
