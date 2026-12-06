"""Keep private coding drafts and their checked, exportable patches."""

import sqlalchemy as sa
from alembic import op

revision = "a04f7359ce10"
down_revision = "ae25c6d18f04"
branch_labels = None
depends_on = None


_BASE_STATUSES = ("awaiting_approval", "rejected", "queued", "running", "changes_ready", "pr_opened",
                  "no_changes", "failed", "stopped", "recovery_required")


def _status_constraint(statuses: tuple[str, ...]) -> None:
    constraint = op.f("ck_coding_runs_codingrunstatus")
    op.drop_constraint(constraint, "coding_runs", type_="check")
    op.create_check_constraint(constraint, "coding_runs", sa.column("status").in_(statuses))


def upgrade() -> None:
    _status_constraint((*_BASE_STATUSES, "draft_ready"))
    op.add_column("coding_runs", sa.Column("draft_workspace", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("coding_runs", sa.Column("draft_patch", sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    # Older workers cannot interpret draft history. Do not delete it as a side effect of a rollback.
    if op.get_bind().execute(sa.text("SELECT 1 FROM coding_runs WHERE draft_workspace LIMIT 1")).first():
        raise RuntimeError("Export and remove coding drafts before downgrading this migration")
    _status_constraint(_BASE_STATUSES)
    op.drop_column("coding_runs", "draft_patch")
    op.drop_column("coding_runs", "draft_workspace")
