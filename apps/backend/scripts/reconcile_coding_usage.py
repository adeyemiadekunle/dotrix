"""Report aggregate coding usage, cost reconciliation, and sandbox state (read-only).

Outputs aggregate counts and totals only — never prompts, diffs, transcripts, or credentials.
Use this report to reconcile platform metering against Docker Cloud and provider invoices.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from kunl_backend.core.settings import get_database_settings
from kunl_backend.db.session import create_engine

# Terminal statuses where a cloud run is expected to have released its sandbox handle
# once the session leaves WARM state.
TERMINAL_STATUSES = (
    "draft_ready",
    "pr_opened",
    "no_changes",
    "failed",
    "recovery_required",
    "stopped",
    "rejected",
)


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def _build_filters(
    *,
    workspace_id: uuid.UUID | None,
    since: datetime | None,
    until: datetime | None,
    column_prefix: str = "",
) -> tuple[str, dict[str, Any]]:
    clauses: list[str] = []
    params: dict[str, Any] = {}
    if workspace_id is not None:
        clauses.append(f"{column_prefix}workspace_id = :workspace_id")
        params["workspace_id"] = str(workspace_id)
    if since is not None:
        clauses.append(f"{column_prefix}created_at >= :since")
        params["since"] = since
    if until is not None:
        clauses.append(f"{column_prefix}created_at < :until")
        params["until"] = until
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, params


def summarize_report(
    *,
    run_rows: list[tuple[Any, ...]],
    sandbox_rows: list[tuple[Any, ...]],
) -> dict[str, Any]:
    """Fold raw aggregate SQL rows into a JSON-serializable reconciliation report."""
    by_status: dict[str, dict[str, Any]] = {}
    total_runs = 0
    total_input_tokens = 0
    total_output_tokens = 0
    total_cost_usd = 0.0
    runs_missing_cost = 0
    recovery_required_runs = 0

    for status, location, run_count, input_tokens, output_tokens, cost_usd, missing_cost in run_rows:
        count = int(run_count or 0)
        inp = int(input_tokens or 0)
        out = int(output_tokens or 0)
        cost = float(cost_usd or 0.0)
        missing = int(missing_cost or 0)

        total_runs += count
        total_input_tokens += inp
        total_output_tokens += out
        total_cost_usd += cost
        runs_missing_cost += missing
        if status == "recovery_required":
            recovery_required_runs += count

        key = f"{status}:{location}"
        by_status[key] = {
            "status": status,
            "location": location,
            "runs": count,
            "input_tokens": inp,
            "output_tokens": out,
            "reported_cost_usd": round(cost, 4),
            "runs_missing_cost": missing,
        }

    sandboxes_by_state: dict[str, int] = {}
    potential_orphan_sandboxes = 0
    for state, has_handle, count in sandbox_rows:
        c = int(count or 0)
        sandboxes_by_state[state] = sandboxes_by_state.get(state, 0) + c
        # A closed session still carrying a sandbox handle indicates cleanup may be incomplete.
        if state == "closed" and bool(has_handle):
            potential_orphan_sandboxes += c

    return {
        "totals": {
            "runs": total_runs,
            "input_tokens": total_input_tokens,
            "output_tokens": total_output_tokens,
            "reported_cost_usd": round(total_cost_usd, 4),
            "runs_missing_cost": runs_missing_cost,
            "recovery_required_runs": recovery_required_runs,
            "potential_orphan_sandboxes": potential_orphan_sandboxes,
        },
        "by_status_and_location": dict(sorted(by_status.items())),
        "sessions_by_state": dict(sorted(sandboxes_by_state.items())),
    }


async def reconcile_usage(
    connection: AsyncConnection,
    *,
    workspace_id: uuid.UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> dict[str, Any]:
    """Run aggregate read-only queries against coding_runs and coding_sessions."""
    run_where, run_params = _build_filters(workspace_id=workspace_id, since=since, until=until)
    run_query = text(f"""
        SELECT status,
               location,
               count(*) AS run_count,
               COALESCE(sum(input_tokens), 0) AS input_tokens,
               COALESCE(sum(output_tokens), 0) AS output_tokens,
               COALESCE(sum(cost_usd), 0) AS cost_usd,
               count(*) FILTER (
                   WHERE cost_usd IS NULL
                     AND status = ANY(:terminal_statuses)
               ) AS missing_cost
        FROM coding_runs
        {run_where}
        GROUP BY status, location
        ORDER BY status, location
    """)
    run_params["terminal_statuses"] = list(TERMINAL_STATUSES)
    run_rows = list((await connection.execute(run_query, run_params)).tuples().all())

    session_where, session_params = _build_filters(workspace_id=workspace_id, since=since, until=until)
    session_query = text(f"""
        SELECT state,
               (sandbox_handle IS NOT NULL) AS has_handle,
               count(*) AS session_count
        FROM coding_sessions
        {session_where}
        GROUP BY state, (sandbox_handle IS NOT NULL)
        ORDER BY state
    """)
    sandbox_rows = list((await connection.execute(session_query, session_params)).tuples().all())

    report = summarize_report(run_rows=run_rows, sandbox_rows=sandbox_rows)
    report["filters"] = {
        "workspace_id": str(workspace_id) if workspace_id else None,
        "since": since.isoformat() if since else None,
        "until": until.isoformat() if until else None,
    }
    return report


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace-id", type=uuid.UUID, default=None, help="Filter to a single workspace UUID")
    parser.add_argument("--since", type=str, default=None, help="Inclusive ISO-8601 start timestamp (UTC)")
    parser.add_argument("--until", type=str, default=None, help="Exclusive ISO-8601 end timestamp (UTC)")
    args = parser.parse_args()

    since = _parse_iso(args.since)
    until = _parse_iso(args.until)
    if since and until and since >= until:
        parser.error("--since must be earlier than --until")

    engine = create_engine(get_database_settings().database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("SET TRANSACTION READ ONLY"))
            report = await reconcile_usage(
                connection,
                workspace_id=args.workspace_id,
                since=since,
                until=until,
            )
        print(json.dumps(report, indent=2, sort_keys=True))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
