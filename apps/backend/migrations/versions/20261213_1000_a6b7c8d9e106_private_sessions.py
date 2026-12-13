"""Allow repository-bound Code sessions without a project."""

import sqlalchemy as sa
from alembic import op

revision = "a6b7c8d9e106"
down_revision = "f5a6b7c8d905"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("coding_sessions", sa.Column("private_model", sa.String(100)))
    op.add_column("coding_sessions", sa.Column("private_approval_mode", sa.String(16)))
    op.add_column("coding_sessions", sa.Column("initial_branch", sa.String(255)))
    op.add_column("coding_sessions", sa.Column("initial_sha", sa.String(40)))
    op.create_check_constraint(
        "private_source", "coding_sessions",
        "project_id IS NOT NULL OR (binding_id IS NOT NULL AND issue_id IS NULL)",
    )
    op.alter_column("coding_sessions", "project_id", nullable=True)


def downgrade() -> None:
    op.execute("LOCK TABLE coding_sessions IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT FROM coding_sessions WHERE project_id IS NULL)")):
        raise RuntimeError("Preserve private Code sessions before downgrading")
    op.alter_column("coding_sessions", "project_id", nullable=False)
    op.drop_constraint("private_source", "coding_sessions", type_="check")
    op.drop_column("coding_sessions", "initial_sha")
    op.drop_column("coding_sessions", "initial_branch")
    op.drop_column("coding_sessions", "private_model")
    op.drop_column("coding_sessions", "private_approval_mode")
