"""Add nullable Code ownership and workspace-scoped GitHub repository identities."""

import sqlalchemy as sa
from alembic import op

revision = "f5a6b7c8d905"
down_revision = "e4f5a6b7c804"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "coding_repository_bindings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("github_repo_id", sa.BigInteger(), nullable=False),
        sa.Column("installation_id", sa.BigInteger(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("workspace_id", "id"),
        sa.UniqueConstraint("workspace_id", "github_repo_id", "installation_id"),
        sa.CheckConstraint("github_repo_id > 0 AND installation_id > 0", name="positive_github_ids"),
    )
    op.create_index("ix_coding_repository_bindings_workspace_id", "coding_repository_bindings", ["workspace_id"])
    op.add_column("coding_sessions", sa.Column("owner_user_id", sa.Uuid()))
    op.add_column("coding_sessions", sa.Column("binding_id", sa.Uuid()))
    op.create_foreign_key("fk_coding_sessions_owner_user_id_users", "coding_sessions", "users",
                          ["owner_user_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_coding_sessions_workspace_binding", "coding_sessions", "coding_repository_bindings",
                          ["workspace_id", "binding_id"], ["workspace_id", "id"])
    op.create_index("ix_coding_sessions_owner_history", "coding_sessions",
                    ["workspace_id", "owner_user_id", "last_active_at", "id"],
                    postgresql_where=sa.text("owner_user_id IS NOT NULL"))
    op.create_index("ix_coding_sessions_binding_id", "coding_sessions", ["binding_id"],
                    postgresql_where=sa.text("binding_id IS NOT NULL"))


def downgrade() -> None:
    # An application rollback keeps the additive schema. Never discard populated provenance.
    op.execute("LOCK TABLE coding_sessions, coding_repository_bindings IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text(
        "SELECT EXISTS (SELECT FROM coding_repository_bindings) OR "
        "EXISTS (SELECT FROM coding_sessions WHERE owner_user_id IS NOT NULL OR binding_id IS NOT NULL)"
    )):
        raise RuntimeError("Code ownership data exists. Retain the additive schema during application rollback.")
    op.drop_index("ix_coding_sessions_binding_id", table_name="coding_sessions")
    op.drop_index("ix_coding_sessions_owner_history", table_name="coding_sessions")
    op.drop_constraint("fk_coding_sessions_workspace_binding", "coding_sessions", type_="foreignkey")
    op.drop_constraint("fk_coding_sessions_owner_user_id_users", "coding_sessions", type_="foreignkey")
    op.drop_column("coding_sessions", "binding_id")
    op.drop_column("coding_sessions", "owner_user_id")
    op.drop_table("coding_repository_bindings")
