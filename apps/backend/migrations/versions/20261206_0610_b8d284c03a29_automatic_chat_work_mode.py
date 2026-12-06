"""Record whether Nova chose the turn's work mode."""

import sqlalchemy as sa
from alembic import op

revision = "b8d284c03a29"
down_revision = "a04f7359ce10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("automatic_work_mode", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    op.drop_column("agent_runs", "automatic_work_mode")
