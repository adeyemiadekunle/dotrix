"""Add default_experience column to users table."""

import sqlalchemy as sa
from alembic import op

revision = "c8d9e0f1a218"
down_revision = "b7c8d9e0f217"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("default_experience", sa.String(length=16), nullable=False, server_default="projects"),
    )


def downgrade() -> None:
    op.drop_column("users", "default_experience")
