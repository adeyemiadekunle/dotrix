"""Permit repository-backed private cloud turns without a project."""

import sqlalchemy as sa
from alembic import op

revision = "b7c8d9e0f217"
down_revision = "a6b7c8d9e106"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint(
        "private_turn_source", "coding_runs",
        "project_id IS NOT NULL OR (issue_id IS NULL AND source_repo_id IS NOT NULL AND source_sha IS NOT NULL)",
    )
    op.alter_column("coding_runs", "project_id", nullable=True)


def downgrade() -> None:
    op.execute("LOCK TABLE coding_runs IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT FROM coding_runs WHERE project_id IS NULL)")):
        raise RuntimeError("Preserve private Code turns before downgrading")
    op.alter_column("coding_runs", "project_id", nullable=False)
    op.drop_constraint("private_turn_source", "coding_runs", type_="check")
