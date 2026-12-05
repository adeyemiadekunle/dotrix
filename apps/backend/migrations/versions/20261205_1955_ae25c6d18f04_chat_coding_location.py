"""Persist the requester's Kai environment choice on private chat runs."""

import sqlalchemy as sa
from alembic import op

revision = "ae25c6d18f04"
down_revision = "c0d146a04617"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("coding_location", sa.String(8), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_runs", "coding_location")
