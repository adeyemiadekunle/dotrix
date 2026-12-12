# dotrix

Dotrix — The AI workspace for building software.

"Dotrix is inspired by linear algebra — dots represent specialised components, while the matrix represents the relationships between them. Dotrix brings AI agents, knowledge, tasks and tools together into one coordinated workspace"

One primary AI assistant works across your project's documents, board, graph, connected codebases, and private sandboxes, while dedicated **Codes** sessions handle branch-and-PR coding turns with **Kai**. People decide what goes through without asking, and every change is in the audit log.

- **One assistant with tools instead of specialist personas:**
  - Project Chat runs a single primary Kai Runtime `fx acp` session per turn with server-authorized MCP tools for Knowledge, Board, Graph, pinned Skills (`read_skill`), connected-repository reads, opt-in web research (SearXNG), private scratch drafting, and isolated Cloud or Local repository editing (`repo_patch`, `repo_diff`, `repo_exec`, `repo_review`).
  - When parallel research, review, or disjoint coding helps, the assistant can launch optional **bounded ACP subagents** (`DOTRIX_ONE_AGENT_SUBAGENTS_ENABLED=true`): host-admitted up to 5 active at once, read-only by default, disjoint or serialized write scopes, zero nesting, shared token budget, and coordinated Stop cancellation.
  - Legacy specialist role profiles remain readable in Settings (read-only while unified ACP is enabled); embedded `libfx` (`ChatRuntime.FX`) stays available only as the admission rollback/drain runtime via `DOTRIX_ONE_AGENT_ACP=false`, while DeepAgents is retired.
- **Kai in Codes:** standalone branch-and-PR coding runs triggered from an issue, Build mode, or Codes (`fx` `0.0.19-kai.1` by default for compatible models, plus Claude Code, Codex, and OpenCode where configured).
- **Your own model keys:** every person connects their own provider key (Account -> Your models). Every run, chat or coding, uses only that key: there are no workspace or server keys.
- **One source of truth per project:** a versioned `.dotrix/` knowledge store (requirements, architecture, decisions, research, the repository's wiki), a board, and a project graph that links them.
- **You decide what goes through:** approval modes (`Manual`, `Accept edits`, `Auto`) work the same in chat and coding, sharing one canonical `activity_id` + `approval_id` across the timeline, bell, and Inbox with typed `ToolReceipt`s. The workspace's owners cap them, and a pause means Manual for everyone. Closing issues, merging, and agent rules always need a person. Every change is audited.
- **Runs that survive:** a run whose worker stops resumes from its checkpoint on another worker without re-applying changes (`AgentRuntimeCall` idempotency). A coding run whose push or PR is uncertain is settled from what GitHub shows.
- **Automations and layered guidance:** automations run on a schedule or project events (existing retired-role automations keep working; new ones target the primary assistant `Auto`); workspace rules layer under each project's rules and reusable skills, and personal instructions/models stay editable for the primary assistant (`project-manager`).

Product, onboarding and beta roadmap: [Product and release readiness](docs/product.md).
One-agent ACP architecture & rollout plan: [One-agent ACP plan](plans/one-agent-acp.md).
System design, planning, parallel work and skills: [Architecture and agents](docs/architecture.md).
Contributor rules and runtime support matrix: [CLAUDE.md](CLAUDE.md).

## What you can do today

- **Unified Project Chat** (or from Home's ask box):
  - Pick a project when you start, or `@`-mention projects; "All projects" asks across several at once, read-only.
  - **Work modes:** each message is `Discuss`, `Plan`, `Build`, or `Review`. Plan saves versions of the conversation's plan with "Build this plan".
  - **Lazy workspaces & on-demand work panel:** ordinary questions allocate zero sandboxes. Drafting without a repository uses a lazy private scratch workspace (`scratch_*`); connected repositories open an isolated Cloud or Local `.acp` worktree only when needed (`repo_*`, with no silent Cloud fallback if Local is offline) and stream results into an on-demand 4-tab work panel (`Changes`, `Files`, `Terminal`, `Self-review`).
  - **Approvals:** `Manual`, `Accept edits`, or `Auto` (only modes you may use). Modifying actions, CI-sensitive paths, and shell commands pause cleanly and sync across chat, Inbox, and bell.
  - Queue follow-ups or steer live mid-turn (`_meta.fx.steer`); Stop cancels the primary session, active/queued helpers, workspace commands, and pending approvals.
  - **Runtimes:** unified `fx acp` is the default for new interactive Project Chat sessions outside `env="test"`, with `DOTRIX_ONE_AGENT_ACP=false` kept for admission rollback to embedded `libfx` while legacy sessions drain.
- **Coding with Kai** (Codes, below Chat in the sidebar):
  - Start from "Start coding" on an issue, or "New session" in Codes.
  - **Where it codes:** a remote sandbox (Docker Cloud in staging/production, OpenShell in development), or your own computer through the desktop app or `dotrix runner`.
  - **The model** is picked per session, and the engine follows it (your preferred engine in Account -> Your models where supported, with Kai runtime `fx` `0.0.19-kai.1` default for compatible models, plus Claude Code, Codex, and OpenCode). People only ever see Kai.
  - Every session has its own branch and PR; follow-ups add commits to it. Changes to files CI runs always wait for a person; a pushed turn can be reverted.
  - Automated PR review inspects diffs and posts findings on GitHub without certifying an independent human review, and reads failed CI logs when checks fail.
  - Guardrails: sandboxes never hold GitHub tokens, nothing is pushed to the default branch, `.dotrix/` and CI configuration writes are refused, and a person merges.
- **Plan and track:** Board and List for each project with Overview and Activity; My Tasks across the workspace; ⌘K search over issues, documents, projects, people, and workspace items.
- **Keep knowledge current:**
  - Documents with full history, restore, and export.
  - Uploads converted to Markdown.
  - Hybrid search (keywords and meaning, with pgvector).
  - The project graph: what relates to what, what a change affects, and which documents may be out of date.
- **Explain the repository** (Knowledge -> Coverage):
  - Each push takes an inventory of tracked files and the knowledge domains they cover.
  - Generate `docs/wiki/` pages cited as `path:line` and refresh stale pages when cited code changes.
  - Dependencies come from manifests and lockfiles, checked against OSV for known vulnerabilities.
- **Research** on the web (SearXNG): opt-in search and page reader with source checks.
- **Notifications:** approvals waiting, decisions, mentions, assignments, findings, changes to issues you watch, runs stopped at a limit, and stale wiki pages arrive in Inbox and by email.
- **Teams:** Personal and Team workspaces, roles, invites, restricted projects, password/email/GitHub sign-in, and per-workspace upload storage limits (1 GB default in Settings -> Workspace).
- **Desktop app:** wraps the web app and runs local coding turns on your computer with live worktrees and the Browser pane. (See `CLAUDE.md` for Windows x64 build/release status and macOS/Linux verification notes.)
- **CLI and MCP:** chat, coding sessions, board, local worktree command execution (`dotrix runner`), and an MCP server exposing the board, documents, and graph to external coding tools.
- **Admin console:** platform-wide observability across every workspace without ever showing user text (`agent` titles, messages, briefs, or diffs):
  - **Overview / Health**, **Alerts** (emailed to operators and cleared on recovery), **Runs**, **Failures**, **Coding**, **Models**, **Workspaces**, **Resources** (live process memory/CPU/threads), **Audit**, **Admin activity trail**, and **`GET /v1/admin/observe/legacy-drain`** rollout drain telemetry.
  - Operator admin accounts (owners/viewers), two-factor TOTP sign-in, and CLI bootstrap/recovery (`python -m dotrix_backend.admin_cli`).

## What's next

Active engineering and release work is tracked in [`docs/product.md#roadmap`](docs/product.md#roadmap) and [`plans/one-agent-acp.md`](plans/one-agent-acp.md). In short:

- **Before beta / deployment verification:**
  - Paid-model end-to-end checks on Anthropic, OpenAI, and Google, plus a real Docker Cloud turn and OpenShell gateway verification for project host policies.
  - Production domain + HTTPS setup on Dokploy ([infra/deployment/dokploy/README.md](infra/deployment/dokploy/README.md)) and live rollback rehearsal ([docs/runbooks/kai-runtime-rollback.md](docs/runbooks/kai-runtime-rollback.md)).
  - Multi-user key queueing/429 backoff and distributed cross-worker limits.
- **Local & desktop parity:**
  - Real-machine verification on macOS Seatbelt and Windows AppContainer / WSL 2, plus Windows installer signing and macOS/Linux desktop packaging.
  - Real-host Docker Sandboxes (`sbx`) validation and local-only projects without a remote.
- **Unified chat acceptance & legacy adapter removal:**
  - End-to-end phone/desktop acceptance verification (`plans/one-agent-acp.md`) and removing embedded `libfx`/legacy chat adapters once `legacy-drain` telemetry shows existing sessions drained.

## Monorepo layout

```text
apps/
  backend/      FastAPI platform API: accounts, workspaces, projects, knowledge, issues, agents,
                agent definitions, approvals, automations, notifications, graph, coding, connectors, admin (Python)
  cli/          `dotrix` terminal client, local coding runner, worktree command executor, and MCP server (Python)
  web/          Web app, app.dotrix.cc (Vite + React, feature-first architecture under src/features/)
  desktop/      Desktop app around the web app; codes local turns & hosts Browser pane (Electron)
  admin/        Admin console for operators (Vite + React)
  site/         Public site, dotrix.cc (Vite + React, prerendered)
packages/
  engine/       UI-agnostic agent engine: contracts, skills, tools, `fx acp` runtime, workspace guardrails (Python)
  execution/    Isolated sandbox providers, coding engine adapters, checkpoints, telemetry & repo/scratch execution (Python)
  api-client/   Typed client for the backend API, generated from its OpenAPI schema
  ui/           shadcn/ui components, shared chat kit, and design tokens
infra/          Local Postgres/Redis/RustFS/SearXNG compose files, app Dockerfiles, coding sandbox image
                & OpenShell policies (`infra/coding`), Dokploy VPS deployment (`infra/deployment/dokploy`),
                and Cloudflare staging gateway (`infra/cloudflare/gateway`)
deploy/         Redirect note pointing to the consolidated deployment files under `infra/`
docs/           Product/release readiness (`docs/product.md`), architecture (`docs/architecture.md`),
                environments (`docs/cloud-environments.md`), and runbooks (`docs/runbooks/`)
plans/          Implementation plans (historical 001–046, `architecture-v2/`, `one-agent-acp.md`)
```

Python is managed with [uv](https://docs.astral.sh/uv/); TypeScript is managed with [pnpm](https://pnpm.io/) and [Turborepo](https://turbo.build/). Web, desktop, admin, and CLI all talk to one backend API. Architectural DAG and import boundaries are enforced in CI by `scripts/check_boundaries.py` and `scripts/check-boundaries.mjs`.

## Getting started

You need Python 3.11+, uv, Node 22+, pnpm 11, and Docker (for Postgres, Redis, RustFS, and SearXNG).

```bash
uv sync                  # Python workspace: engine, execution, cli, backend + dev tools
pnpm install             # TypeScript apps and packages
cp .env.example .env     # then replace every change-me
```

Run it locally:

```bash
pnpm db:up && pnpm db:migrate   # Postgres, Redis, RustFS (localhost only), then migrations
pnpm dev:backend                # API on http://localhost:8000
pnpm dev:worker                 # with DOTRIX_JOBS=worker: runs survive API and worker restarts
pnpm dev:web                    # web app on http://localhost:3000
pnpm dev:desktop                # Electron desktop window
uv run dotrix --help            # CLI
```

Or run the full Docker stack:

```bash
pnpm docker:up           # web http://localhost:3080, admin :3300, site :3200, API :8000, worker
```

Sign up, open **Account -> Your models**, and add your provider key.

**Key configuration** (all documented in [.env.example](.env.example)):

- **Required:**
  - `DOTRIX_JWT_SECRET`: at least 32 random characters (`python -c "import secrets; print(secrets.token_urlsafe(48))"`).
  - `DOTRIX_ENCRYPTION_KEY`: Fernet key encrypting personal model keys, runtime state, and coding transcripts.
  - Postgres and storage credentials.
- **Unified Agent & Rollout flags:**
  - `DOTRIX_ONE_AGENT_ACP`: defaults on outside `env="test"` (`true` -> unified `fx acp`); set `false` to route new interactive chat admissions back to embedded `libfx` while keeping existing runs on their recorded runtime (see [docs/runbooks/kai-runtime-rollback.md](docs/runbooks/kai-runtime-rollback.md)).
  - `DOTRIX_ONE_AGENT_SUBAGENTS_ENABLED` (default `false`) and `DOTRIX_ONE_AGENT_MAX_SUBAGENTS` (default `5`, max `5`): enable and bound on-demand ACP helpers.
- **Coding Sandboxes & Images:**
  - `DOTRIX_CODING_SANDBOX`: `docker-cloud` (staging/production), `openshell` (development), `local` (unconfined dev only), or `off`. (Legacy worker Docker sandbox was removed on 2026-11-28.)
  - `DOTRIX_CODING_FORK_OWNER`: fork organization required for staging/production PR branches.
  - `KAI_PACKAGES_TOKEN`: classic GitHub PAT (`read:packages`) needed when building `backend.Dockerfile` or `infra/coding` images against `@kunemi-group/*`. See [infra/coding/README.md](infra/coding/README.md).
- **Optional integrations:** `DOTRIX_EMBEDDING_MODEL`, `SEARXNG_SECRET` / `DOTRIX_SEARXNG_URL` (`http://127.0.0.1:8081` locally), `DOTRIX_SENDLY_API_KEY`, GitHub App settings, `DOTRIX_SPECIALIST_CONTINUITY`.

### Local admin demo & Chat UI preview

- **Admin demo:** run `pnpm --filter @dotrix/admin dev` and open http://localhost:3300/demo.
- **Chat UI preview:** run `pnpm --filter @dotrix/web dev` and open http://localhost:3000/dev/chat-ui (components live under `packages/ui/src/components/chat`).

## Deploying

Production runs on one VPS with Dokploy ([infra/deployment/dokploy/README.md](infra/deployment/dokploy/README.md)), alongside the Cloudflare + Railway staging deployment ([infra/cloudflare/gateway/README.md](infra/cloudflare/gateway/README.md)).

- Every deploy applies database migrations before the API and worker start (`infra/deployment/dokploy/migrate.sh status | backup | upgrade | check`).
- Locally, `pnpm db:migrate` applies migrations and `pnpm db:revision "what changed"` creates a new revision.

## Install the CLI

The `dotrix` CLI depends on workspace packages (`dotrix-engine`, `dotrix-execution`) that aren't published to PyPI, so install from a release or a checkout:

- **Release download:** standalone binaries (Windows x64, plus Linux/macOS standalone CLI where attached) are published on [GitHub releases](https://github.com/adeyemiadekunle/dotrix/releases).
- **From a checkout:** run `uv sync`, then `uv run dotrix`.
- Point it at a remote server via `DOTRIX_API_URL` (default `http://127.0.0.1:8000`) or `--api-url` on `dotrix login`.

## The CLI with the platform

```bash
dotrix login                                   # device login (OS keychain; DOTRIX_TOKEN for CI)
cd ~/code/kunemi && dotrix connect             # link this checkout to its project
dotrix pull                                    # refresh the .dotrix/ mirror
dotrix chat --mode plan --approvals manual     # chat from terminal; /mode, /approvals, /continue
dotrix brief                                   # read-only summary of recent changes
dotrix triage "Drivers see the wrong zone"     # triage a report into an issue (waits for approval)
dotrix review KUN-12                           # review an issue against acceptance criteria
dotrix issue list --mine                       # your issues
dotrix code KUN-42 --cloud --wait              # start a Codes turn (local without --cloud)
dotrix codes                                   # inspect, follow, approve, stop, revert, or recover sessions
dotrix runner                                  # execute local Codes turns & ACP .acp worktree commands
dotrix handoff install --register              # connect external CLIs to Dotrix MCP (board, docs, graph)
dotrix logout
```

**Local turns** (`dotrix runner`, or the desktop app) run in isolated git worktrees under `~/.dotrix/worktrees` (including `.acp` worktrees for Project Chat repo commands) so your main working copy stays untouched. Native Claude Code and `fx` runs enforce OS sandboxes (`bwrap` on Linux, Seatbelt `sandbox-exec` on macOS, AppContainer / WSL 2 on Windows) with no unconfined fallback; Docker Sandboxes (`sbx`) is available via `--isolation auto|sbx|none`.

## API documentation

With the backend running (`pnpm dev:backend`):

- **Swagger UI:** http://localhost:8000/docs (authorize with an `access_token` from `/v1/auth/login`)
- **ReDoc:** http://localhost:8000/redoc
- **OpenAPI schema:** http://localhost:8000/openapi.json (committed at [packages/api-client/openapi.json](packages/api-client/openapi.json))

After changing any backend route or schema, run `pnpm openapi` and commit both `openapi.json` and `packages/api-client/src/schema.ts`.

## Branches and releases

Branch from `staging` and open pull requests into `staging` (`.github/workflows/release-flow.yml` enforces that only `staging` opens release PRs into `main`); every behavioral change adds an entry to [CHANGELOG.md](CHANGELOG.md) under `Unreleased`. Merging `staging` into `main` tags and publishes the release. See [CLAUDE.md](CLAUDE.md#branches-and-releases).

## Checks

```bash
uv run ruff check apps packages scripts && uv run pytest   # lint + unit/integration tests
pnpm lint && pnpm format:check                             # ESLint, Ruff, boundary guards, Prettier
pnpm check:boundaries && pnpm test:tooling                 # AST domain/package boundaries & script tests
pnpm build && pnpm typecheck && pnpm test                  # TS builds, types, and Vitest unit tests
pnpm knip                                                  # unused files, exports, and dependencies
pnpm --filter @dotrix/web e2e                              # browser E2E suite on fake/rule model
uv run python scripts/release.py check                     # validate release groups & changelogs
```

Cloud/local environment guidance and SearXNG setup: [coding environments](docs/cloud-environments.md).
