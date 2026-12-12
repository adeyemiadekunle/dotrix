"""Report Code provenance candidates. Use --apply only during a reviewed maintenance window."""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from dotrix_backend.core.settings import get_database_settings
from dotrix_backend.db.session import create_engine

# Use the same evidence classification as the standalone, pre-migration psql report.
AUDIT = Path(__file__).with_name("audit_code_sessions.sql").read_text(encoding="utf-8")
EVIDENCE, SEPARATOR, _ = AUDIT.partition("-- Aggregate report")
if not SEPARATOR:
    raise RuntimeError("Missing audit report boundary")

CANDIDATES = EVIDENCE + """
SELECT e.id, s.workspace_id, first_run.requested_by_id AS owner_id, repo.github_repo_id,
       installation.installation_id, binding.id AS binding_id,
       CASE
         WHEN e.reason <> 'consistent_history' THEN e.reason
         WHEN repo.connected_at > first_run.created_at OR installation.created_at > first_run.created_at
              OR installation.installation_id <= 0 THEN 'unverified_installation'
         WHEN binding.revoked_at IS NOT NULL THEN 'revoked_binding'
         WHEN s.owner_user_id IS NULL AND s.binding_id IS NULL THEN 'eligible'
         WHEN s.owner_user_id = first_run.requested_by_id AND s.binding_id = binding.id THEN 'already_bound'
         ELSE 'existing_provenance_conflict'
       END AS outcome
FROM evidence e
LEFT JOIN coding_sessions s ON s.id = e.id
LEFT JOIN coding_runs first_run ON first_run.id = s.id
LEFT JOIN connected_repos repo ON repo.project_id = s.project_id AND repo.workspace_id = s.workspace_id
LEFT JOIN github_installations installation
    ON installation.id = repo.installation_ref AND installation.workspace_id = s.workspace_id
LEFT JOIN coding_repository_bindings binding
    ON binding.workspace_id = s.workspace_id AND binding.github_repo_id = repo.github_repo_id
    AND binding.installation_id = installation.installation_id
"""


async def reconcile(connection: AsyncConnection, *, apply: bool = False) -> dict[str, int]:
    """Caller owns the transaction. Only aggregate counts leave the database."""
    if apply:
        # Block writers during classification and assignment, including new turns and revocations.
        await connection.execute(text("SET LOCAL lock_timeout = '3s'"))
        await connection.execute(text("""
            LOCK TABLE projects, connected_repos, github_installations, coding_sessions,
                       coding_runs, coding_repository_bindings IN SHARE ROW EXCLUSIVE MODE
        """))
        await connection.execute(text("CREATE TEMP TABLE code_candidates ON COMMIT DROP AS " + CANDIDATES))
        source = "code_candidates"
    else:
        source = f"({CANDIDATES}) AS candidates"
    rows = await connection.execute(text(f"SELECT outcome, count(*) FROM {source} GROUP BY outcome"))
    counts = dict(rows.tuples().all())
    if not apply:
        return counts

    await connection.execute(text("""
        INSERT INTO coding_repository_bindings (id, workspace_id, github_repo_id, installation_id)
        SELECT gen_random_uuid(), workspace_id, github_repo_id, installation_id
        FROM code_candidates WHERE outcome = 'eligible' AND binding_id IS NULL
        GROUP BY workspace_id, github_repo_id, installation_id
    """))
    updated = await connection.execute(text("""
        UPDATE coding_sessions s SET owner_user_id = c.owner_id, binding_id = b.id
        FROM code_candidates c JOIN coding_repository_bindings b
          ON b.workspace_id = c.workspace_id AND b.github_repo_id = c.github_repo_id
          AND b.installation_id = c.installation_id AND b.revoked_at IS NULL
        WHERE c.outcome = 'eligible' AND s.id = c.id AND s.workspace_id = c.workspace_id
          AND s.owner_user_id IS NULL AND s.binding_id IS NULL
    """))
    if updated.rowcount != counts.get("eligible", 0):
        raise RuntimeError("Session reconciliation count mismatch")
    await connection.execute(text("DROP TABLE pg_temp.code_candidates"))
    counts["updated"] = counts.pop("eligible", 0)
    return counts


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Commit verified ownership and repository bindings")
    args = parser.parse_args()
    engine = create_engine(get_database_settings().database_url)
    try:
        async with engine.begin() as connection:
            if not args.apply:
                await connection.execute(text("SET TRANSACTION READ ONLY"))
            counts = await reconcile(connection, apply=args.apply)
        print(json.dumps({"mode": "apply" if args.apply else "dry_run", "sessions": counts}, sort_keys=True))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
