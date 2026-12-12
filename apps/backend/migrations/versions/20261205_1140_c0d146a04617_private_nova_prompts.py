"""Keep Nova suggestions with the private run that produced them."""

import sqlalchemy as sa
from alembic import op

revision = "c0d146a04617"
down_revision = "c0d146a04616"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("next_prompts", sa.ARRAY(sa.String(160)), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_runs", "next_prompts")
