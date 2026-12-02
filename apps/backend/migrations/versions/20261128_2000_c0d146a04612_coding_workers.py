"""Kai's workers, tunable: each worker's model and effort level for a workspace and a project, and what a coding
session pinned (`coding/workers.py`).
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c0d146a04612"
down_revision = "c0d146a04611"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("workspaces", "projects"):
        op.add_column(table, sa.Column("coding_workers", postgresql.JSONB(none_as_null=True), nullable=True))
    op.add_column("coding_runs", sa.Column("workers_snapshot", postgresql.JSONB(none_as_null=True), nullable=True))


def downgrade() -> None:
    op.drop_column("coding_runs", "workers_snapshot")
    for table in ("projects", "workspaces"):
        op.drop_column(table, "coding_workers")
