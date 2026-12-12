-- Run from apps/backend with psql -X -v ON_ERROR_STOP=1 -f tests/sql/audit_code_sessions.sql.
-- Temporary tables shadow application tables for the duration of this test.
BEGIN;
CREATE TEMP TABLE projects (id int PRIMARY KEY, workspace_id int);
CREATE TEMP TABLE coding_sessions (id int PRIMARY KEY, workspace_id int, project_id int);
CREATE TEMP TABLE coding_runs (
    id int PRIMARY KEY, session_id int, turn int, workspace_id int, project_id int,
    requested_by_id int, source_repo_id bigint, draft_workspace boolean DEFAULT false
);
CREATE TEMP TABLE connected_repos (project_id int, workspace_id int, github_repo_id bigint, installation_ref int);
CREATE TEMP TABLE github_installations (id int, workspace_id int, suspended_at timestamptz);
INSERT INTO projects SELECT i, 1 FROM generate_series(1, 12) i;
INSERT INTO coding_sessions SELECT i, 1, i FROM generate_series(1, 12) i;
INSERT INTO github_installations VALUES (1, 1, NULL), (2, 1, now()), (3, 2, NULL);
INSERT INTO connected_repos SELECT i, 1, 42, 1 FROM generate_series(1, 12) i;
INSERT INTO coding_runs SELECT i, i, 1, 1, i, 7, 42, false FROM generate_series(1, 11) i;
INSERT INTO coding_runs VALUES
    (101, 1, 2, 1, 1, 7, 42), (102, 2, 2, 2, 2, 7, 42),
    (103, 3, 1, 1, 3, 7, 42), (104, 4, 2, 1, 4, NULL, 42),
    (105, 5, 2, 1, 5, 8, 42), (106, 6, 2, 1, 6, 7, 43),
    (112, 12, 2, 1, 12, 7, 42);
UPDATE coding_runs SET draft_workspace = true WHERE id = 7;
UPDATE coding_runs SET source_repo_id = NULL WHERE id = 8;
UPDATE connected_repos SET github_repo_id = 43 WHERE project_id = 9;
UPDATE connected_repos SET installation_ref = 2 WHERE project_id = 10;
UPDATE connected_repos SET installation_ref = 3 WHERE project_id = 11;
-- Read the production SELECT into the query buffer so its result can be asserted.
\set audit_query `cat scripts/audit_code_sessions.sql`
CREATE TEMP TABLE observed AS :audit_query
DO $$
BEGIN
    IF (SELECT jsonb_object_agg(reason, sessions) FROM observed) IS DISTINCT FROM
        '{"consistent_history":1,"scope_conflict":1,"ambiguous_first_turn":1,"missing_requester":1,
          "requester_conflict":1,"source_conflict":1,"draft_workspace":1,"missing_source":1,
          "repository_changed_or_removed":1,"installation_unavailable":2,"missing_first_run":1}'::jsonb
    THEN RAISE EXCEPTION 'Unexpected audit result: %', (SELECT jsonb_agg(observed) FROM observed);
    END IF;
END $$;
ROLLBACK;
