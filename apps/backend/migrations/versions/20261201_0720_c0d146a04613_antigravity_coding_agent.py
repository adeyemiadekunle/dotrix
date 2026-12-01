"""Antigravity as a coding agent.

Revision ID: c0d146a04613
Revises: c0d146a04612
Create Date: 2026-12-01 07:20:00.000000
"""
from collections.abc import Sequence

from alembic import op

revision: str = "c0d146a04613"
down_revision: str | None = "c0d146a04612"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_AGENTS = ("claude-code", "codex", "opencode", "fx")
NEW_AGENTS = (*OLD_AGENTS, "antigravity")
TABLES = ("coding_runs", "coding_sessions")


def _agent_check(values: tuple[str, ...]) -> str:
    return "agent IN (" + ", ".join(f"'{value}'" for value in values) + ")"


def _replace(values: tuple[str, ...]) -> None:
    for table in TABLES:
        op.drop_constraint(op.f(f"ck_{table}_codingagent"), table, type_="check")
        op.create_check_constraint(op.f(f"ck_{table}_codingagent"), table, _agent_check(values))


def upgrade() -> None:
    _replace(NEW_AGENTS)


def downgrade() -> None:
    for table in TABLES:
        op.execute(
            f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM {table} WHERE agent = 'antigravity') THEN "
            f"RAISE EXCEPTION '{table} has antigravity rows; delete them before downgrading'; END IF; END $$"
        )
    _replace(OLD_AGENTS)
