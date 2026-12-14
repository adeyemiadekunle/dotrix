"""Add project_handoffs table for E09 explicit Code-to-Projects evidence handoff."""

import sqlalchemy as sa
from alembic import op

revision = "d9e0f1a2b319"
down_revision = "c8d9e0f1a218"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_handoffs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("source_session_id", sa.Uuid(), nullable=False),
        sa.Column("source_run_id", sa.Uuid(), nullable=False),
        sa.Column("destination_project_id", sa.Uuid(), nullable=False),
        sa.Column("destination_issue_id", sa.Uuid(), nullable=False),
        sa.Column("destination_issue_key", sa.String(length=32), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("client_request_id", sa.String(length=128), nullable=False),
        sa.Column("payload_digest", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("created_issue", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["destination_project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["destination_issue_id"], ["issues.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "actor_user_id", "client_request_id", name="uq_project_handoffs_idempotency"),
    )
    op.create_index("ix_project_handoffs_workspace_id", "project_handoffs", ["workspace_id"])
    op.create_index("ix_project_handoffs_source_session_id", "project_handoffs", ["source_session_id"])
    op.create_index("ix_project_handoffs_source_run_id", "project_handoffs", ["source_run_id"])
    op.create_index("ix_project_handoffs_destination_project_id", "project_handoffs", ["destination_project_id"])
    op.create_index("ix_project_handoffs_destination_issue_id", "project_handoffs", ["destination_issue_id"])
    op.create_index("ix_project_handoffs_actor_user_id", "project_handoffs", ["actor_user_id"])


def downgrade() -> None:
    op.drop_table("project_handoffs")
