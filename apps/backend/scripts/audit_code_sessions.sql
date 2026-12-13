-- Run with psql -X -v ON_ERROR_STOP=1 -f audit_code_sessions.sql.
-- One statement gives a consistent snapshot. Counts describe historical evidence
-- only. Even a consistent session needs current authorization before any use.
WITH evidence AS (
    SELECT s.id,
        CASE
            WHEN first_run.id IS NULL THEN 'missing_first_run'
            WHEN bool_or(r.workspace_id <> s.workspace_id OR r.project_id <> s.project_id)
                OR p.workspace_id IS DISTINCT FROM s.workspace_id THEN 'scope_conflict'
            WHEN count(*) FILTER (WHERE r.turn = 1) <> 1 THEN 'ambiguous_first_turn'
            WHEN bool_or(r.requested_by_id IS NULL) THEN 'missing_requester'
            WHEN bool_or(r.requested_by_id <> first_run.requested_by_id) THEN 'requester_conflict'
            WHEN bool_or(r.draft_workspace) THEN 'draft_workspace'
            WHEN bool_or(r.source_repo_id IS NULL OR r.source_repo_id <= 0) THEN 'missing_source'
            WHEN bool_or(r.source_repo_id <> first_run.source_repo_id) THEN 'source_conflict'
            WHEN repo.github_repo_id IS DISTINCT FROM first_run.source_repo_id THEN 'repository_changed_or_removed'
            WHEN installation.id IS NULL OR installation.suspended_at IS NOT NULL THEN 'installation_unavailable'
            ELSE 'consistent_history'
        END AS reason
    FROM coding_sessions s
    LEFT JOIN coding_runs first_run
        ON first_run.id = s.id AND first_run.session_id = s.id AND first_run.turn = 1
    LEFT JOIN coding_runs r ON r.session_id = s.id
    LEFT JOIN projects p ON p.id = s.project_id
    LEFT JOIN connected_repos repo ON repo.project_id = s.project_id AND repo.workspace_id = s.workspace_id
    LEFT JOIN github_installations installation
        ON installation.id = repo.installation_ref AND installation.workspace_id = s.workspace_id
    WHERE s.project_id IS NOT NULL  -- Only legacy project sessions require first-run reconciliation.
    GROUP BY s.id, s.workspace_id, s.project_id, first_run.id, first_run.requested_by_id,
             first_run.source_repo_id, p.workspace_id, repo.github_repo_id, installation.id, installation.suspended_at
    UNION ALL
    -- Pending approvals and early failures can exist before a worker creates
    -- the session row. Count each such history once without inferring ownership.
    SELECT DISTINCT r.session_id, 'missing_session_row'
    FROM coding_runs r
    WHERE NOT EXISTS (SELECT 1 FROM coding_sessions s WHERE s.id = r.session_id)
)
-- Aggregate report
SELECT reason, count(*) AS sessions FROM evidence GROUP BY reason ORDER BY reason;
