"""Effort levels: what each model of a person's key can do, and the level each coding turn ran at.

`user_model_keys.efforts` keeps the levels the provider's models API reported for that key (`core/model_effort.py`),
`efforts_checked_at` when it last answered. `coding_runs.effort` is the level a turn asked for; null sends none.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c0d146a04611"
down_revision = "c0d146a04610"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_model_keys", sa.Column("efforts", postgresql.JSONB(), nullable=True))
    op.add_column("user_model_keys", sa.Column("efforts_checked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("coding_runs", sa.Column("effort", sa.String(24), nullable=True))


def downgrade() -> None:
    op.drop_column("coding_runs", "effort")
    op.drop_column("user_model_keys", "efforts_checked_at")
    op.drop_column("user_model_keys", "efforts")
