# Changelog

Every notable change to dotrix, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
versions follow [Semantic Versioning](https://semver.org/): before 1.0, a minor version can change the API or the database.

Add each change under **Unreleased** in the PR that makes it (Added, Changed, Fixed, Removed, Security). A release turns
Unreleased into a version (`python scripts/release.py bump X.Y.Z` on `stage`); merging `stage` into `main` tags it and
publishes the GitHub release. See [Branches and releases](CLAUDE.md#branches-and-releases).

## [Unreleased]

### Added
- Added `google_genai:gemini-helium` (`minimal`–`xhigh`), `openai:gpt-6.3-astra`, and `openai:gpt-6.3-astra-fast` (`low`–`max`) to fallback model and thinking-effort catalogs, and defaulted all models supporting `medium` effort to `medium` (user-selectable) (#549).
- E10 operational readiness tracker (`docs/kunl/E10.md`) and read-only `reconcile_coding_usage.py` aggregate cost and orphan-sandbox report (#543).
- GHCR mirror workflow (`.github/workflows/mirror-ci-images.yml`) for CI Postgres (`pgvector`) and Redis service images (#540).
- Added a Cloud Code preview that isolates repository configuration and preserves encrypted session history.
- Swarm web UI (Slice 2): `/swarm` slash autocomplete and active mode badge in the Project Chat composer, auto-open Swarm right-dock tab (`ScratchWorkPanel`), live roster (`waiting · 0 tokens`, `working`, `killed`) with Kill/Stop controls, and ordered public message board timeline (`SwarmPane`).
- Swarm backend (`DOTRIX_SWARM_ENABLED`): `/swarm` coordinator turns, disjoint `owned_paths` author admission, read-only `@verifier`, public team board, sleep/wake `fx acp` workers, host stall detection, and owner-scoped Swarm API endpoints (Slice 1).
- One-Agent `Default` and read-only `Plan` modes in Project Chat (#441).
- One-Agent ACP Project Chat (`DOTRIX_ONE_AGENT_ACP`): unified single-agent `fx acp` conversations, private scratch and connected-repository workspaces (`Changes`, `Files`, `Terminal`, `Review`), bounded ACP subagents, and legacy specialist retirement controls (#434, #435, #437, #438, #439).
- Workspace Memory in Project Overview: save or forget a private project correction, and see package-manager evidence tied to the connected repository’s current index.

### Changed
- Renamed ACP/fx run correlation ID prefix from `dotrix-run:` to `kunl-run:` and added `.fx/skills` discovery to `kunl skills import`.
- Prepared for `fx v0.0.21`: accept renamed ACP/libfx usage token fields (`cachedReadTokens`, `cachedWriteTokens`, `thoughtTokens`) alongside legacy names and bump `upstream-fx.json` candidate pin to `0.0.21` (#546).
- Switched CI and Live workflow service containers to pull `pgvector` and `redis` from the GHCR mirror to avoid Docker Hub rate limits (#541).
- Replaced remaining user-facing `Dotrix` / `Nova` / `Kai` copy with `Kunl` / `Agent` in `apps/admin` and `apps/web` (#542).
- Upgraded the Kai CLI and ACP to 0.0.19-kai.1. Legacy libfx Chat stays on 0.0.18-kai.2 to preserve native steering, restart recovery, and provider error handling.
- Open pending approvals from the notification bell without leaving Project Chat. A dismissible approval card also appears throughout the workspace. Inbox keeps the full history.
- Stream durable tool activity in Nova’s Project Chat for document reads, document changes, and issue creation.
- Give Project Chat a compact composer, a dedicated area for pending decisions and queued prompts, and a transcript that follows only while you are at the latest message.
- Give project Chat the Code transcript layout and a per-turn FX model picker. Old project conversation links now open at the canonical Chat URL.
- Make one Nova conversation the home for each project viewer. Move new work out of standalone Chat and Code and keep older links readable.
- Surface specialist tasks and results in expandable Project Chat cards with visible status and evidence.
- Added an operator switch to pause new Nova-to-Kai handoffs without disabling direct Code or existing runs.
- Removed the retired DeepAgents/LangGraph executor, LangChain tool adapters, and their Python dependencies. Historical conversations remain readable; Nova runs on FX.
- Routed older queued conversation and coding jobs through the durable run coordinator before execution. New worker jobs carry a dispatch reference.
- Moved AgentScript and selected engine scenarios to the Kai runtime (`fx`), removed the legacy AgentScript adapter and the unused LangGraph SQLite checkpoint dependency, and added an opt-in Gemini streaming and tool-call smoke test.
- Cut over production chat, specialist, briefing, automation, workspace conversation, and Playwright E2E (`e2e:rules` via local OpenAI-compatible SSE server) execution exclusively onto Kai runtime (`fx`), added Google Gemini (`google_genai` OpenAI-compatible endpoint, live Gemini check separate) to `fx_pilot._FX_ENDPOINTS` plus mocked SSE/tool tests, replaced LangChain embeddings in `modules/knowledge/search/embeddings.py` with direct `httpx` clients (`OpenAIHttpEmbedder` and `GeminiHttpEmbedder`), retired historical `deepagents` thread continuation (`422` asking to start a new conversation while preserving read-only history), and removed the legacy standalone `--local` / `jobs_worker.py` CLI DeepAgents paths (Retirement PR B3a).
- Migrated all remaining backend agent run paths (scheduled specialist child runs, briefings, automations, direct specialist and work-mode-less project chats, `pm.triage` / `reviewer.issue` / `docs.repository` pipelines with `stage`/`submit_result`/`checkpoint`, coding-outcome review children, and cross-project workspace chat) onto the Kai runtime (`fx`) when using a supported personal model key, while preserving fallback DeepAgents compatibility for `google_genai` and scripted test harnesses (Retirement PR B2).
- Retired the DeepAgents interactive Chat runtime selector (`apps/web`, `dotrix chat --runtime`), deleted `DeepAgentsRuntime` (`packages/engine/src/dotrix_engine/runtimes/deepagents.py`), removed `settings.chat_default_runtime`, and rejected explicit `chat_runtime="deepagents"` admission on new interactive project conversations while keeping historical `deepagents` threads readable and retaining internal non-interactive graph paths until PR B2 (Retirement PR B1).
- Retired legacy local coding engines (`claude-code`, `codex`, `opencode`, and `antigravity` / `agy`) and Docker Sandboxes (`sbx`) from `apps/cli` (`dotrix_cli`), `packages/engine` (`coding_helpers.py`), and `apps/desktop/src/runner.ts`, deleting `agy_local.py`, `claude_local.py`, `codex_local.py`, and their Anthropic relay/CLI options so local Kai coding runs solely through `fx` (`fx_local` / `fx_native`) (Retirement PR A2).
- Retired the legacy coding engine adapters (`claude-code`, `codex`, `opencode`, and `antigravity` / `agy`) in favor of running Kai coding exclusively on Kai runtime (`fx`) across `packages/execution`, `apps/backend`, `infra/coding/Dockerfile`, and Web Settings (`AgentsSettings`), removing the legacy adapter modules, personal default coding engine selector, and non-`fx` CLI installs from the coding image while rejecting retired engines at admission and preserving historical `coding_runs`/`coding_sessions`/`issues`/`audit_events` database compatibility (Retirement PR A1).

### Removed
- Removed deprecated NVIDIA models (`mistralai/mistral-large-4-1t-a52b`, `google/gemma-4-31b-it`, `poolside/laguna-xs-2.1`) from the fallback model list in `settings.py` (#549).

### Security
- Recheck the coding requester's project access and permissions before Kai executes or publishes, including recovery.

### Fixed
- Avoid leaking private `fx` reply text into audit logs on incomplete turns (keep only `stop_reason` and HTTP status code when present), removed invalid `openai:gpt-6.3-astra-fast` model ID, and preserved `dotrix-run:` ACP run correlation IDs for resumed runs (review follow-up for #548, #549, #551).
- Included a clipped refusal/reply snippet alongside `stop_reason` in incomplete `fx` pilot reply errors and added a live NVIDIA model availability check to `live.yml` (#476).
- Included `stop_reason` and empty-reply detail in incomplete `fx` pilot reply errors (#545).
- Installed the `fx` runtime host in `live.yml` via `scripts/ci_kai_artifact.py sdk`, matching `ci.yml` (#544).
- Defaulted projects to Overview, redirected legacy `/p/{key}/chat` and `/conversation` URLs to workspace Chat, and fixed the duplicate sibling key in `Chat.tsx` that kept `Connect repository` open on Cancel (#538).
- Preserve saved repository changes when an operation fails, and restore them when a stopped cloud workspace reconnects.
- Chat interface & composer polish for Agent: attributed assistant replies and Workspace Chat empty-state copy to `Agent`, switched reply token details from hover to click-only popover, aligned New chat composer width/placeholder with active threads, stacked active Plan/Swarm chips on narrow composers, strengthened composer focus styling, matched toolbar icon sizing, removed the double search ring in Browse conversations, and fixed mobile Work panel top alignment and tab overflow fade.
- Shell, Home, and Project Overview polish: hid the multi-agent floating launcher under One-Agent ACP, deduplicated the sidebar Projects link and desktop header avatar, cleared neutral empty-week and deadline states on Home, hydrated Project Overview conversations via `useThreads()`, removed duplicated project names and raw `/dotrix/` path prefixes from Recent activity, cleaned up collapsed Workspace Memory borders, and surfaced the connected repo name in the Project header.
- Settings Agent & copy cleanup: replaced the retired multi-agent Settings roster with focused Approvals, Rules (linking to Skills), and Automations sections under `Agent`, defaulted owners/admins to `Workspace`, removed unnecessary helper descriptions and web-mocked desktop Browser rows, fixed repository picker/audit log/worker label formatting, and updated task terminology across Settings and engine tool labels.
- Inbox, Tasks, Projects, and Skills polish for Agent: scoped generated `/dotrix/` knowledge path normalization and collapsed stray spacing in notifications, attributed agent notifications to `Agent`, hid desktop split-view Back arrows, removed duplicate empty-state task CTAs and placeholder descriptions, fixed Skills category counts under origin filters, rendered read-only Skill markdown cleanly, and updated project setup copy to `Agent`.
- Polish Knowledge default folder collapse, Coverage baseline visibility, and Project Chat and right dock ergonomics for Agent.
- Recover interrupted private coding drafts without GitHub and report completed drafts back to their originating Nova conversation.
- FX keeps approval notices actionable and hands provider rate limits back to Dotrix so a person can continue the run after the limit clears.
- Preserve actual Nova replies when the provider returns no final text. Report usage by agent and tool without counting replayed tool calls twice.
- Nova and specialists start with a 250,000-token budget per run. Change it or clear it for no limit in Settings → Agents. Existing overrides are preserved.
- Enforce Nova and specialist token budgets before each FX model request. Keep reported usage across approval, delegation and worker recovery, and stop budgeted runs when earlier usage is unconfirmed.
- Keep Nova's FX specialist mentions in the model request without altering the saved chat message.
- Nova prefers an available local runner, requires approval before delegated cloud work starts, and serializes Kai handoffs with cancellation using the Nova turn's lease.
- Release idle `coding_sessions`' sandboxes (`state="idle"`, clearing `sandbox_handle` and `sandbox_slept_at` while keeping the session open for follow-ups) when GitHub `pull_request` webhooks record `merged` or `closed`, and guard `issue_events` insertion for standalone repo-first PRs without an `issue_id` in `modules/integrations/connectors/webhook.py`.
- Dev release: called build jobs get `contents: write`, and `.github/workflows/desktop.yml` builds again for production `release.yml` calls (`inputs.release_tag != ''`), fixing the `Dev release` startup failure.

### Changed
- Completed Unified Project Conversation PR 4 rollout & caller consolidation: routed all remaining dispatch/wake-up callers (`delegation.py`, `coding_outcomes.py`, `runner.py`, `coding/service.py`) through `RunCoordinator`, added `DOTRIX_UNIFIED_CONVERSATION_DEFAULT` (`settings.unified_conversation_enabled`, exposed on `/v1/features` and defaulted on in `staging` for newly created projects with non-destructive rollback), and added `RunCoordinator` daily dispatch/lease/reconcile counters to `OperationsSnapshot`.
- Added Unified Project Conversation PR 3 (`modules/execution/lifecycle.py`, `modules/execution/coordinator.py`, `RunCoordinator`, `GET /v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/runs`, and quiet thread escalation badge in `ProjectConversation`) unifying conversation and coding run lifecycle contracts, dispatch/lease reconciliation, cancellation cleanup, and event envelopes while preserving separate sandbox-free chat execution and coding adapters.
- Grouped the remaining backend modules into canonical domain packages (`modules/workspace/{workspaces,projects}`, `modules/planning/{issues,activity}`, `modules/knowledge/{documents,repo_knowledge,graph,search,code}`, `modules/intelligence/{agents,agent_definitions,rules,research,model_keys}`, `modules/governance/audit`, `modules/execution/coding`, plus reserved `modules/commercial/`) with `sys.modules`-aliasing compatibility shims, updating `db/models.py`, `api/v1.py`, and `scripts/check_boundaries.py` (Architecture V2 Plan 02 PR 2D).
- Migrated internal backend and test imports to canonical `dotrix_backend.modules.<domain>.<module>` paths, deleted the 25 temporary compatibility shim packages, and updated `scripts/check_boundaries.py` to enforce domain subpackage boundaries directly (Architecture V2 Plan 02 PR 2E).
- Decoupled 15 cross-domain backend imports (`OWN_ENDPOINTS` in `core/model_providers.py`, domain event/notifier/issue-export registration hooks in `core/events.py` + `api/wiring.py`, `CODING_AGENTS`/`CodingStarterDep` for `planning/issues` <-> `execution/coding`) and shrank `BACKEND_DOMAIN_ALLOWLIST` from 46 to 31 entries (Architecture V2 Plan 02 PR 2F).
- Decoupled all 16 cross-domain imports in `modules/workspace/` (`workspaces/storage.py`, `projects/service.py`, `projects/readiness.py`) via `available_models` in `core/model_providers.py`, knowledge scaffolding/baseline state hooks in `core/events.py` + `api/wiring.py`, and Core `Base.metadata.tables` queries, shrinking `BACKEND_DOMAIN_ALLOWLIST` from 31 to 15 entries (Architecture V2 Plan 02 PR 2G).
- Decoupled the remaining 6 separable cross-domain backend imports (`Role`/`WorkspaceKind` in `core/types.py`, `ci_completed` and `load_agent_activity` hooks in `core/events.py` + `api/wiring.py`, and Core `Base.metadata.tables` queries in `connectors/webhook.py`, `knowledge/graph/service.py`, and `knowledge/search/service.py`), shrinking `BACKEND_DOMAIN_ALLOWLIST` from 16 to 10 structural entries (Architecture V2 Plan 02 PR 2H).
- Grouped low-coupling backend modules into domain packages (`modules/identity/{auth,api_tokens,invites,web}`, `modules/operations/{admin,notifications,observe}`, `modules/integrations/connectors`, `modules/automation/automations`) with `sys.modules`-aliasing compatibility shims, updating `db/models.py`, `api/v1.py`, and `scripts/check_boundaries.py` (Architecture V2 Plan 02 PR 2C).
- Extracted git patch checkpoint capture/encoding/verification (`dotrix_execution.checkpoints`) and capability/skill instruction builders (`dotrix_execution.capabilities`) from `modules/coding/{runner,capabilities}.py` (Architecture V2 Plan 01 PR 1D).
- Moved shared conversation components (`AgentTrace`, `SessionTabs`) into `apps/web/src/shared/conversation/`, `SessionDetails` into `apps/web/src/features/coding/`, and Nova Chat components (`ChoiceCard`, `PublishChatOutcome`, `RunApprovals`) into `apps/web/src/features/chat/` (Architecture V2 Plan 03 PR 3C part 2).
- Extracted Code-only workspace UI components (`SidePanel`, `BrowserPane`, `TurnViews`, `TurnPlan`, `BackgroundTasks`, `CodingCommands` and their unit tests) into `apps/web/src/features/coding/` behind the feature barrel (Architecture V2 Plan 03 PR 3C).
- Modularized `apps/web/src/dotrix.css` (6,251 LOC) into 8 ordered CSS modules under `apps/web/src/styles/` (`base`, `shell`, `chat-layout`, `coding`, `conversation`, `onboarding`, `composer-and-responsive`, `readiness-and-overlays`) imported from `dotrix.css` in exact cascade order (Architecture V2 Plan 03 PR 3E).
- Moved the remaining `apps/web/src/components/` files into `shared/conversation/` and `features/coding/`, and split domain modals (`TaskModal`, `ShareModal`, `LiveShareModal`, `FilePreviewModal`, `ProjectModal`, `InviteModal`) out of `overlays/Modals.tsx` into `features/{tasks,knowledge,workspace}/` (Architecture V2 Plan 03 PR 3F).
- Split `apps/web/src/overlays/Drawer.tsx` sections into `features/tasks/` (`uploads.ts`, `TaskComments`, `TaskDescriptionEditor`, `TaskSubtasks`) and `features/coding/` (`TaskCodingSection`), and modularized `apps/web/src/data/live.ts` into domain modules under `apps/web/src/data/live/` (`core`, `workspace`, `tasks`, `projects`, `knowledge`, `coding`) behind the `data/live.ts` barrel (Architecture V2 Plan 03 PR 3G).
- Extracted shared conversation primitives (`Message`, `Pending`, `Pick`, `ApprovalPick`, `SessionHeader`) into `apps/web/src/shared/conversation/` and Code session views (`NewSession`, `Session`, `LineCounts`, `SessionRow`, `WhereItCodes`, `ComposerModel`, `STATUS`) out of `apps/web/src/screens/Chat.tsx` into `apps/web/src/features/coding/` (Architecture V2 Plan 03 PR 3H).
- Split `apps/web/src/overlays/PopLayer.tsx` (into `shared/menu.tsx`, `overlays/popovers/{primitives,TaskMenus}.tsx`, and `features/coding/components/SessionMenu.tsx`) and `apps/web/src/screens/Onboarding.tsx` (into `features/onboarding/{types,index}.ts` and `features/onboarding/components/{OnboardingChrome,AccountSteps,ProjectSetupSteps}.tsx`) (Architecture V2 Plan 03 PR 3I).
- Extracted domain components out of `apps/web/src/components/` into `features/settings/components/` (`CodingWorkersSettings`, `EditEnvironment`, `SharedSecrets`), `features/skills/` (`SkillGitHubInstall`), and `features/tasks/` (`TaskList`) (Architecture V2 Plan 03 PR 3D).
- Extracted the remaining Workspace, Agents/Rules/Models/Automations, and Integrations/Audit settings panels from `apps/web/src/screens/Settings.tsx` into `apps/web/src/features/settings/sections/` (Architecture V2 Plan 03 PR 3B part 2).
- Extracted sandbox providers (`openshell`, `docker_cloud`, `local`, `warm`, and `cloudflare` skeleton) and `build_sandbox` into `dotrix_execution.providers` with full compatibility shims in `apps/backend/src/dotrix_backend/modules/coding/{sandbox,warm,docker_cloud}.py` (Architecture V2 Plan 01 PR 1C).
- Consolidated application Dockerfiles and Nginx configs from `deploy/` into `infra/docker/app/` and Dokploy compose/env/migration/runbook files into `infra/deployment/dokploy/`, keeping a pointer in `deploy/README.md` and updating compose contexts, tests, and docs (Architecture V2 Plan 04 PR 4C).
- Moved the Cloudflare gateway Worker, Wrangler template, asset build and configure scripts from `deploy/cloudflare/` to `infra/cloudflare/gateway/`, updating the runbook, routing test, knip entries and ignore files (Architecture V2 Plan 04 PR 4B).
- Extracted settings layout primitives and section panels (`RemoteControlSettings`, `BrowserSettings`, `AccountSettings`) from `apps/web/src/screens/Settings.tsx` into `apps/web/src/features/settings/` behind the feature barrel (Architecture V2 Plan 03 PR 3B).
- Extracted headless coding engine adapters (`ClaudeCode`, `Codex`, `OpenCode`, `Fx`, `Antigravity`), MCP helpers, and step/usage parsers from `apps/backend/src/dotrix_backend/modules/coding/tools.py` into `dotrix_execution.engines` with full compatibility re-exports (Architecture V2 Plan 01 PR 1B).
- Extracted `AuthorType` into `dotrix_backend.core.types` (keeping re-exports on `knowledge.models` and `audit.models`), updated `audit`, `connectors`, `invites`, and `workspaces` imports, and removed 7 cross-domain allowlist entries in `scripts/check_boundaries.py` (Architecture V2 Plan 02 PR 2B).
- Added distinct transactional email templates (`welcome`, `verify`, `security`, `invite`, `approval`, `digest`, `activity`) with per-category visual accents, badges, preheaders, metadata cards, itemized lists, and tailored footers in `apps/backend/src/dotrix_backend/core/email_templates.py` and `modules/notifications/emails.py`.
- Upgraded Juno (`reviewer` agent in `packages/engine/src/dotrix_engine/builtins.py`, `skills.py`, `pipelines.py`) to global engineering review standards: added read-only `web.search` for verifying external contracts/advisories, explicit P0–P3 ranked `path:line` findings, API/migration contract parity checks, and UI copy/form hygiene checks (flagging unnecessary helper descriptions, repeated labels, and leaked internal engine names).
- Organized all 20 OpenShell provider profile YAML files into `infra/coding/policies/` and updated references in `infra/coding/README.md`, `infra/coding/Dockerfile`, and `docs/live-checks.md` (Architecture V2 Plan 04 PR 4A).
- Renamed Settings → **GitHub** to **Integrations** (`/settings/integrations`, preserving `/settings/github` as an alias) with GitHub as the first connector section so future external connectors share one Settings area.

### Added
- Added Unified Project Conversation PR 2 (`spawn_coding`): typed Nova-to-Kai delegation (`spawn_coding` tool in Build mode for both DeepAgents and fx), server-validated `issue` and `/dotrix/` `document` `context_refs`, `coding_runs.idempotency_key` deduplication (migration `c0d146a04616`), no child-to-child spawning, preserved approval rules (`manual`/`accept_edits` wait in Inbox/conversation; only `auto` starts immediately), `escalation` metadata (`approval.required`, `ready_for_review`, `recovery_required`, `check.failed`, `question.asked`), `origin_run_id` privacy scoping, and parent-cancellation discard of pending `RunDispatch` rows.
- Added Unified Project Conversation PR 1: per-project `unified_conversation` opt-in flag (`projects.unified_conversation`, migration `c0d146a04615`, editable in Project settings), optional `thread_id` attachment on `CodingRunCreate` / `StandaloneCodingCreate` (`coding/issues/{key}/runs` and `coding/sessions`), the project `Conversation` tab (`ProjectConversation`) reusing `ConversationView`, inline `InlineCodingLauncher`, and `EmbeddedCodingRunCard` with inline `Changes`, `Terminal`, and `Files` inspection plus URL query persistence (`?coding=...&cpanel=...`) and deep links to Code.
- Enforced backend domain DAG boundaries across all 27 `dotrix_backend.modules` packages (with a locked baseline allowlist and unit tests in `scripts/tests/test_check_boundaries.py`) in `scripts/check_boundaries.py` (Architecture V2 Plan 02 PR 2A).
- Added `packages/execution` (`dotrix_execution`) workspace package with provider-agnostic sandbox, runtime, workspace-slice, and usage contracts, extracted untrusted data fences (`dotrix_execution.fences`), and enforced package dependency boundaries in `scripts/check_boundaries.py` (Architecture V2 Plan 01 PR 1A).
- Added `.github/workflows/dev-release.yml` and `docs/dev-releases.md` to build and publish isolated development prereleases (`dev-YYYYMMDD-<sha7>` with `--prerelease --latest=false`, staging Desktop/CLI artifacts, and `:dev` coding image tags) from `stage` without affecting production releases.
- Added an interactive shell bar to Code's Terminal pane (`apps/web/src/components/TurnViews.tsx`), defaulting to the active local worktree on Desktop (`LocalActions.exec` via `dotrix:local-actions:exec`) or to a safe read-only cloud workspace shell (`POST /v1/workspaces/{workspace_id}/projects/{project_id}/coding/runs/{coding_run_id}/terminal`, supporting `git status`, `git diff`, `git log`, `ls`, `cat`, `pwd`) with quick-action chips and command history.
- Added mid-session conversation compaction and model switching (`POST /v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/compact`, `Compact` header action, `/compact [focus]` command, and live model picker in active Chat threads; plus `/compact` and `/model <id>` in `dotrix chat`) to carry context cleanly into a continuation thread without breaking checkpoint isolation.
- Added live task plan streaming and UI checklist for Kai during coding turns: fx ACP (`plan`), Claude Code (`TodoWrite`), Codex (`todo_list`), OpenCode (`todowrite`), and Antigravity (`update_steps`) normalize live checklists into `plan` events across both cloud and local runners, rendered as a collapsible live `Plan` card (`TurnPlan.tsx`) inside each turn in Code.
- Added enabled skill selection to Code's `/` command menu (`/<skill-id>` alongside `/explore`, `/test`, `/triage`, `/review`, `/issue` in `CodingCommands.tsx` and `Chat.tsx`), and added `/file`, `/folder`, and `/skills` interactive slash commands to `dotrix chat` so CLI users can use `/` for all context and skill controls.
- Added explicit session loading and initialization status indicators (`Loading session…` / `Initializing local session…` / `Initializing cloud session…`) in Chat and Code while waiting for the API or runner to start (`apps/web/src/core/sessionStatus.ts`, `apps/web/src/screens/Chat.tsx`).
- Added agent read receipts (`Read by Nova` / `Read by Kai`, `Queued for …`, or `Waiting for approval`) alongside the relative timestamp (`ago(...)`) and `Copy prompt` button under user prompts in both Chat and Code (`apps/web/src/core/promptMeta.ts`, `apps/web/src/screens/Chat.tsx`).
- Added `dotrix skills` CLI subcommands (`list`, `install <owner/repo | github-url>`, and `import [path]`) in `apps/cli/src/dotrix_cli/skills_cmd.py` to list workspace skills, preview/install skills from GitHub, and sync local or `npx`-installed `.agents/skills/` and `.claude/skills/` directories into a workspace.
- Added **Install from GitHub** to the Skills Directory (`POST /v1/workspaces/{workspace_id}/skills/fetch-github`, SSRF-safe allowlist restricted to `github.com` and `raw.githubusercontent.com` with no redirects or server-side code execution): workspace admins can paste `owner/repo` or a GitHub `SKILL.md` URL, preview the Markdown and SHA-256 digest, and install it as an audited workspace skill.
- Added selectable starter codebase boilerplates (`packages/engine/src/dotrix_engine/boilerplates.py`, `GET /v1/workspaces/{workspace_id}/github/templates`, `RepoCreate.template`, atomic Git Data API initial-commit seeding in `GitHubAppClient.seed_files`, and starter template selector in `RepositoryCreate.tsx`) with passing baseline tests, CI workflows, and repo-level `AGENTS.md` verification contracts (`blank`, `web-ts`, `python-api`, `fullstack`, `python-cli`).
- Expanded the Skills Directory curated catalog from 5 to 19 reviewed bundles covering all 11 categories (Frontend, Backend, Architecture, Security, Testing & QA, Browser & Automation, DevOps, Research & Data, Product & UX, Documentation, and General), and added a guided workspace skill composer plus one-click **Customize** cloning/overriding in `Skills.tsx`.
- Wired real browser `online`/`offline` detection into the web shell offline banner, exposed live SSE `connection` state (`live`, `reconnecting`, `offline`) from Chat and Code streams with instant reconnect when back online, and displayed a compact `Reconnecting…` / `Offline` status pill during active Chat and Code turns.
- Added `dotrix remote` (`apps/cli/src/dotrix_cli/remote.py`, `cli.py`) and **Settings → Personal → Remote control** (`GET/PUT /v1/me/remote-control`, short-lived single-use `POST /v1/me/remote-control/pair` + `/api/auth/remote-pair` + `/remote-pair` page, Alembic migration `c0d146a04614`, and expiring SVG QR code with countdown/regenerate in `apps/web/src/ui/QrCode.tsx`) so users can enable remote control, scan an expiring QR code to connect a phone/browser to Kai's local Code sessions, and disconnect computers.
- Made Code show Kai's reply word by word while a turn works, cloud and local, on fx and Claude Code. fx's driver passes each piece on as it arrives (`delta`) and Claude Code runs with `--include-partial-messages`; whoever codes the turn keeps the message so far outside the database (`coding/live.py`: Redis when the worker codes, the process otherwise; a person's runner sends it on its heartbeat as `live`), and the session's stream sends it as `live` events about every 0.15 s, until the whole message is recorded and replaces it. Before, a message appeared only once it was whole. Codex and OpenCode turns still show each message whole. Checked on the real fx `0.0.18-kai.2` and Claude Code 2.1.323 on a paid Anthropic model: the pieces add up to the recorded message.
- Made fx speak Anthropic's own Messages API for Claude models (`--protocol anthropic-messages` to `fx-acp.mjs`), so Kai on fx takes an effort level there too (`output_config.effort`; Anthropic's OpenAI-compatible endpoint ignores it), and so do its workers. A session keeps the API it started on: sessions from before stay on the OpenAI-compatible one, since fx won't resume a session on another. fx sends Anthropic's key in `x-api-key` on either API (fx's `headers` from the key's variable, `--key-header`), and both sandboxes now write the key into that header for fx on Anthropic, as they do for Claude Code. Checked with the real fx `0.0.18-kai.2` against a recording Anthropic API (the key in `x-api-key` and no `Authorization`, a level per turn, a resumed turn, a kept engine); a paid Anthropic turn is still to run.
- Added an effort level to Kai's coding turns. Each model's levels come from its provider's models API with your own key where the provider publishes them (Anthropic, xAI, OpenRouter, DeepSeek), read when the key is saved and about daily, else from the provider's documentation (OpenAI, Google, Groq); NVIDIA, Mistral and any model without levels get none (`core/model_effort.py`, `GET /v1/me/models` and the coding availability's `efforts`). Code's message box has an Effort picker beside Model with only the model's levels and Default (none sent); a follow-up keeps the session's last level unless changed (`effort` on a turn, `default` sends none). Claude Code gets `--effort`, Codex `model_reasoning_effort`, OpenCode its per-model options and fx its `reasoning_efforts` with the level set on the session, each checked on the pinned binary against a recording model API. fx reaches Anthropic through its OpenAI-compatible endpoint, which ignores effort, so Anthropic models on fx offer none; turns on your own computer take none yet.
- Added tuning for Kai's workers and a fourth one, `triage` (reproduces a failure and finds where it starts; runs commands, changes nothing). Owners and admins give each worker a model and an effort level for the workspace, and a project overrides them field by field (Settings → Environments, "Kai's workers"; `GET`/`PUT .../coding/workers`, audited `coding_workers.updated`). A session pins what applies at its first turn and keeps it: a worker's model only on the session's provider, and only what its engine takes (fx and Claude Code: model and level; OpenCode: the model; Codex: neither). Checked on fx `0.0.18-kai.2`, Claude Code 2.1.323 and OpenCode 2.3.0 against a recording model API: the worker's requests carry its own model and level.
- Added `/` commands to Code's message box: `/explore`, `/test`, `/triage` and `/review` start the turn with that worker (Kai hands it the request and reports what it found; `helper` on a turn, a Plan turn takes only those that read), and `/issue` links an issue (`@` still does).
- Added the admin console's Resources page (`GET /v1/admin/observe/processes`): every API replica and worker reports its memory (with child processes), CPU, threads, open files, uptime and how long it took to start, every 30 seconds through Redis (`core/process_stats.py`), with the last hour as charts. Without Redis, only the API process that answered is shown.
- Made Settings → Environments (was "Environments & network") use one name for each thing: "Network access" everywhere, including errors and the workspace's "Limit network access for all projects"; "Settings for" with "Workspace (all projects)" or a project; "Workspace secrets" (shared secrets in the API); "Setup only"; "Verification script"; "Prefix". The project summary lists its secrets, and the coding image's help says custom images need OpenShell (it said Docker).
- Added workspace secrets and setup only secrets. Owners and admins keep a workspace secret once (Settings → Environments, "Workspace (all projects)"; `.../coding/shared-secrets/{name}` in the API), and a project uses it only by referencing it by name in its Secrets ("A workspace secret"); each turn gets its current value, so rotating it once reaches every project. Any project secret can be "Setup only": it reaches a fresh sandbox only while the setup script runs and is removed (Docker secret deleted, OpenShell provider detached) before Kai starts, or the turn stops; Kai's brief never names it. Tested against fakes of both sandboxes, not yet a real gateway or account.
- Added host secrets to each project's environment (Secrets in the "Edit environment" form; `GET .../coding/secrets`, `PUT`/`DELETE .../coding/secrets/{name}`, owners and admins): a value for one exact host in the project's network policy, which the sandbox's proxy writes into that host's requests (in `Authorization` after `Bearer ` unless set otherwise), while Kai's commands only ever see a placeholder in the variable named after the secret. On Docker Cloud each is a custom secret injected into its host's requests; on OpenShell a provider from a profile made for the turn. Values are encrypted, never returned, logged or put in the brief, and changes are audited without them. A session pins its secrets' names and hosts and each turn reads the current values; one whose host changed or left the network policy is left out, and the turn says so. The local sandbox and local turns never receive them. Tested against fakes of both sandboxes, not yet a real gateway or account.

- Added environment variables to each project's environment, and one "Edit environment" form for it (a bottom sheet on phones): name, network access, setup script (typed or chosen from a file) and variables in `.env` format, with the verification command, image and time limit under More settings. Variables are non-secret: they're shown in the brief and set for the setup script, Kai's commands and verification on cloud turns; names the sandbox or the coding tools use, and names that look like secrets (`NPM_TOKEN`, `STRIPE_KEY`), are refused. `PUT .../coding/environment` takes the environment's `variables` and, optionally, the project's `network` policy, saved together.
- Added Kai's local coding on Windows through WSL 2. A Windows runner runs the Linux fx `0.0.18-kai.2` in the same Bubblewrap sandbox as on Linux, inside the default WSL distribution (or `DOTRIX_WSL_DISTRO`), with the worktree on the Windows drive and model and browser credentials kept on Windows. When WSL, a WSL 2 distribution, Bubblewrap, Python, Git or the Kai fx is missing, the runner says what to install, the desktop shows it as the folder's status, and fx isn't offered until it's there. The status names only Kai; which engine release WSL has goes to the worker's log. A turn's profile comes back without any file that Windows would store over a file the host owns (by case, a trailing dot or space, a stream name or an 8.3 short name), and a worktree path may contain spaces.
- Added a network allowlist for commands in the native sandbox. `DOTRIX_CODING_NETWORK_ALLOW` names HTTPS hosts (`example.com`, `*.example.com` or `example.com:8443`) that commands may reach through an HTTPS proxy the host opens only to listed hosts at public addresses. Without it, commands still have no network.
- Added running several sessions' local turns at once on one computer, as Claude Code runs its sessions: a runner codes one turn per 4 GB of the computer's memory side by side by default, 1 to 4 (`dotrix runner --parallel N`; 1 codes them one after another), each session in a worktree of its own. In the desktop app each session's turn drives its own Browser pane tab and starts its own app, and a folder's status lists every turn in progress.
- Added helpers (subagents) for Kai on every coding engine. Kai can hand a well-scoped part of a turn to one of its workers (`explorer`, `tester`, `reviewer`, defined once in `dotrix_engine/coding_helpers.py`) or to a helper of its own with instructions it writes, at most three at a time and at most one of them running commands, since they share the turn's worktree. On a person's computer a runner's turns share six helpers between them (a turn gets what's left, keeping one for each turn that may still start beside it), since every helper's model calls go on the same key. fx (`max_subagents`) and Codex (`agents.max_threads`) enforce the count; on Claude Code and OpenCode Kai's rules say it. Each helper runs under the turn's own sandbox and tool limits, and Codes lists it with Kai's background tasks while it works and when it ends, a local turn's too: a runner may report `background-<state>` events (`ref` `worker:<id>`), and a claim's `helper_events` says the platform takes them. On Claude Code they are `--agents` subagents, on OpenCode `agents` with permissions of their own, on Codex its `spawn_agent` helpers capped by `agents.max_threads`, and on fx its agent profiles or a new named subagent. On a local turn that may only edit files, helpers only read, and OpenCode may start no subagent but Kai's. Local fx turns don't have helpers yet: a helper's tool calls never reach the runner's approval check there. Checked on Claude Code 2.1.323, Codex 0.169.0 and OpenCode 2.3.0 against a scripted model.
- Added optional public web search and page reading for Kai on native worktrees and supported hosted builds.
- Added standalone CLI builds for Linux x64, Linux arm64, and macOS arm64 that bundle what native local Code needs and the OS lacks: the Kai runtime's fx (`0.0.18-kai.2`, fetched by its pinned per-platform SHA-256) and, on Linux, a static Bubblewrap built from its pinned release. A release's own fx and bwrap win over ones on PATH (`dotrix_cli/bundled.py`). macOS Seatbelt and Windows AppContainer come with the OS; Kai has no Windows fx yet, so the Windows build bundles none.
- Required explicit Terms of Service acceptance at signup and recorded its version and timestamp on new accounts. Documented admin and marketing metrics in the Terms and Privacy Policy.
- Added marketing-site cookie consent and Admin Overview metrics for opted-in website traffic and GitHub Desktop and CLI downloads.
- Added a read-only local admin demo with sample data for Overview, Runs, Failures, Coding, Models, and Audit log.
- Added a Cloudflare staging deployment for the web app and API, with a Railway job worker and certificate-verified Redis connections.
- Added Cloudflare Email Sending for transactional messages and enabled it in the Cloudflare staging deployment.
- Added protected Cloudflare admin and marketing preview origins and rollout metrics for the API, worker, Nova, and email queue.

- Added Antigravity (`agy`) as a coding engine behind Kai (`CodingAgent.ANTIGRAVITY`, `apps/cli/src/dotrix_cli/agy_local.py`, `infra/coding/dotrix-antigravity.yaml`, Alembic migration `c0d146a04613`, and `Antigravity · Google` option in Settings), supporting headless `stream-json` parsing, inline `--settings` isolation, local `--sandbox` execution, and desktop Browser MCP wiring.

- Added native macOS Seatbelt (`sandbox-exec`) and Windows AppContainer + Job Object (`apps/cli/src/dotrix_cli/win_sandbox.py`) process boundaries to `fx_native.py` and `fx_bridge.py` (with inherited pipe relay support and a `cli-windows` CI job), plus per-worker `max_duration_seconds` limits forwarded through `workers.py` and `infra/coding/fx-acp.mjs`.
- Added Phase 6 operator rollback switches (`DOTRIX_CHAT_DEFAULT_RUNTIME=deepagents` and `DOTRIX_CODING_AGENT=legacy`), the [Kai runtime rollback runbook](docs/runbooks/kai-runtime-rollback.md), and D7 durable/cross-version recovery tests for saved write replay, `correlationId` survival, and rollback thread preservation.
- Added the category-based Skills Registry (`packages/engine/src/dotrix_engine/skill_bundles.py`, `skills.py`), `GET /v1/workspaces/{workspace_id}/skills/registry` endpoint, curated pinned skill bundles (Google Modern Web Guidance, Browser Exploratory Verification, and Anthropic Knowledge Work compatible pilots), and dedicated `/w/{workspace}/skills` UI page with category tabs, search, trust/origin filters, provenance, and workspace enablement controls.
- Added the typed sandboxed `agent-browser` MCP adapter ([agent-browser-mcp.mjs](infra/coding/agent-browser-mcp.mjs)) with SSRF/metadata/private-network/path guards, `coding_browser_engine` backend wiring (`playwright` default or `agent-browser`), and the Playwright vs `agent-browser` seven-scenario benchmark harness ([benchmark-browser.mjs](infra/coding/benchmark-browser.mjs)).
- Chat's fx runtime (`FxRuntime`, `fx_host/worker.mjs`, `fx_pilot.py`) now validates and propagates `correlationId` (`run_id`) onto SDK turns, streamed events, and turn results.
- Managed local fx coding turns now persist `.fx` session state beside their managed worktree, resume the same conversation on follow-up turns (`--resume`), and verify `profile_digest` before starting the runtime.
- Added `DOTRIX_SPECIALIST_CONCURRENCY` (default `4`, max `6`) and `SpecialistTask.allow_partial_dependencies` so Nova can fan out up to four independent read-only specialists in parallel and opt downstream tasks into proceeding when an upstream dependency returns `status="partial"`.

### Changed
- Kai's fx sessions run in fx's "ask" mode with every tool allowed except `subagent`, which the driver checks first: a message naming one of Kai's workers without its profile is refused, and the turn says so. Before, fx ran it as a general helper under that name with all of Kai's tools (edits and the shell included). Full-access skips fx's permission rules, so it couldn't be checked. Checked with the real fx `0.0.18-kai.2`: such a worker is refused, a worker with its profile and a helper of Kai's own run, and commands run as before.
- Document conversion no longer installs or loads markitdown's file-type model (magika: onnxruntime, sympy, numpy) or pandas. Its PDF, Word, PowerPoint, HTML and CSV converters are kept in `dotrix_engine/_vendor/markitdown` (MIT) and give the same Markdown; `.xlsx` is read with openpyxl (`12`, not `12.0`; an empty cell stays empty, not `NaN`); JSON and XML pass through as text (XML kept only its text before). Nothing is imported until a document is converted: the API starts with 87 MB less memory (269 MB) and 0.5 to 1.3 s sooner, an idle worker uses 81 MB less (241 MB), and the Python packages are 208 MB smaller (the backend image 1.17 GB, from 1.58 GB).
- `@dotrix/ui`'s chart (`components/chart.tsx`) follows shadcn/ui's current new-york-v4 registry: the chart's container gets an initial size before it measures itself (no zero-size first render), and tooltip values and names use Recharts 3's types.
- The backend image is 1.58 GB, down from 2.37 GB: uv's download cache is a build cache mount instead of 533 MB in a layer, and the Docker CLI the worker no longer uses is gone. `deploy/README.md` records the measured image, start time, memory and throughput.

- OpenShell sandboxes now take the hosts in a coding session's network policy: each becomes an endpoint in the sandbox's policy, TLS relayed as is, for any program in the sandbox (`*.domain` as OpenShell's `**.domain`). OpenShell already kept the model key out (a placeholder in the sandbox), so a listed host can't receive it; before, a turn with hosts was refused. Approved custom environment images now run on OpenShell (they required the Docker sandbox). Not yet run on a real gateway. `coding_runs.environment_image_id` is widened to 512 characters (migration `c0d146a04609`), since OpenShell records the image's full digest reference.
- One network policy for Kai's sandboxes, in one format for the cloud and local runners (`dotrix_engine/network_policy.py`): exact hosts, `*.domain` and either with `:port`, plus the package-registry presets. In Settings → Environments the workspace may set a limit, the most any project may allow, and each project chooses the hosts its turns need within it. A coding session pins its project's choice when its first turn is admitted and keeps it for every follow-up, cloud or local; a lower workspace limit still applies to the next turn. Local runners get the session's list with each turn. The migration moves a workspace's earlier shared hosts into each of its projects' choices, so every project reaches what it did before, and leaves the workspace without a limit. `PUT .../coding/network` for the workspace now takes `limited`, and the read adds `limited`, `limit` and `outside_limit`.
- Changed a cloud Claude Code turn to run without `--bare`, which offers only Bash, Edit and Read whatever `--tools` names, so it can start subagents and use Glob, Grep and Write. `--setting-sources ""`, `--disable-slash-commands`, `--strict-mcp-config` and `CLAUDE_CODE_DISABLE_AUTO_MEMORY`, `CLAUDE_CODE_DISABLE_CLAUDE_MDS` and `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` keep out every settings file, hook, skill, agent, CLAUDE.md, AGENTS.md and MCP server of the repository's or of its home folder's, and its own side calls to the model. A local file-only Claude Code turn leaves `--safe-mode`, which drops `--agents`, for the same flags.
- Moved Chat and Code conversation history into top tabs with a searchable dropdown.
- Upgraded Kai to the Kai runtime's `0.0.18-kai.2` (fx 0.0.18): Chat on `@kunemi-group/kai@0.0.18-kai.2`, which resumes runs saved by `0.0.18-kai.1`, every `0.0.17-kai.*` artifact, and fx 0.0.16, and the coding image on `@kunemi-group/kai-cli-linux-<cpu>@0.0.18-kai.2`. Local native Code requires the exact release, which the Kai runtime now reports as `fx --version` (`0.0.18-kai.2`), and names the release it needs when it refuses another; one constant in `fx_bridge.py` holds it, and a test keeps it equal to the image and Chat pins. A prompt the content filter blocks now ends as refused rather than as an ACP error.
- Grouped admin navigation by operations, agent usage, governance, and administration.
- Applied the shared coss transcript design to Chat and Code and reused its empty states in the admin console.
- Upgraded Nova's orchestration instructions (`PM_INSTRUCTIONS`, `pm.request` stages, and `fx_pilot` delegation guidance) to curb over-delegation, enforce self-contained briefs and parallel batching, surface specialist conflicts with evidence, and include upstream `status` in dependency payloads.
- Chat's fx host now pins `@kunemi-group/kai@0.0.17-kai.3` (matching the coding image's `0.0.17-kai.3`), with cross-version journal resumption from `0.0.17-kai.2`, `0.0.17-kai.1` and `0.0.16` (`LIBFX_ARTIFACTS`), and new runs bound as `libfx-0.0.17-kai.3-chat-3`.
- The Kai runtime (`fx`) is now the default for new project Chat conversations (on compatible providers with a personal key; `deepagents` remains available and serves non-interactive, cross-project and non-fx providers) and for new Code sessions on every model `fx` can run (`engine_for`, `choose_agent`). Existing conversations and coding sessions retain their recorded runtime and engine.
- Code Plan turns on fx now pass `--plan` to `fx-acp.mjs`, restricting workers to read-only profiles (`explorer`, `reviewer`), configuring read-only `fx` permissions (`modeId: "ask"`, denying `edit`, `bash`, `shell`), and cancelling any permission prompts alongside the Landlock read-only boundary.
- Code turns now render Kai's streamed `text` events live while a turn is running (up to 4,000 characters on `fx` turns) and replace them with the final summary when the turn completes.

### Fixed
- Kai can message a worker it started with its profile on later turns of the session. The driver kept those workers' names only for the turn, so a later message to one (which fx takes only without a profile) was refused, and the worker couldn't be reached again. The names are now kept with the session (`fx-acp.mjs`, `startedWorkers` in the session's record) and forgotten when Kai closes the worker, whose name then needs its profile again. Checked with the real fx `0.0.18-kai.2` across a kept host, a fresh host restoring the session, and a close.

- Fixed Chat on the fx engine failing to start on Windows. libfx has no native addon there, and its WebAssembly build needs JavaScript Promise Integration, which Node 24 turns on only with `--experimental-wasm-jspi`; the Chat host now passes that flag on Windows.

- Corrected the architecture notes, which still named fx `0.0.17` as the version native local Code requires. It is the Kai runtime's fx `0.0.18-kai.2`.

- Fixed follow-up turns of native local Code starting a new conversation. fx refuses to resume a session whose connection's `base_url` changed, and the sandbox bridge took a new port every turn. The session record now keeps the bridge's port (`bridgePort`), and a resumed turn asks for it again (`DOTRIX_BRIDGE_PORT`). On macOS and Windows, a port taken in the meantime still starts a new conversation.

- Revamped the shared Chat and Code composers, moved approval mode selection out of the `+` options menu into its own toolbar select, made mode indicators non-interactive badges, replaced the `NewChat` context card and remaining web/admin native `<select>` elements with `SelectField`, narrowed scrollbars to `6px`, and exposed `Settings → Browser` in desktop mode.

- The Code pane button opens a chooser inside the right panel and supports separate Browser and Terminal tabs.

- Sample Code sessions preview the desktop Browser tab and address bar without navigating.

- Chat and Code share the compact composer layout, with an expanded prompt while typing and model selection in the sample Chat.

- Sample Code sessions show a follow-up composer for drafting. Starting a run still requires signing in and opening a live session.

- Code’s right panel docks beside the session at desktop widths. The session list has a fixed width and the right panel resizes from its left edge, and hovering over the pane toggle no longer produces a horizontal scrollbar.

- Workspace selection updates the sample immediately. Code shows the repository and execution environment up front, with a Cloud model picker, a prompt that expands while editing, and a setup link for projects without a repository.

- On phones, the bottom navigation no longer covers Code’s Stop button or review actions. File previews expose line numbers to assistive technology.

- Restored Chat’s project and mode picker, keyboard navigation in Inbox and Juno’s review, and accessible labels for Settings switches and notifications. Opening a file or changes brings its Code tab forward.

- Code no longer lists **Terminal** as available for a local turn whose computer may have no sandbox. A local turn runs commands only inside Docker Sandboxes, or Linux namespaces for fx and Claude Code, which the platform can't see before the runner starts it, so Terminal now says so. Codex keeps it, in its own workspace sandbox. Found testing on a Mac, where fx is refused.
- A turn that failed, stopped or was interrupted before using any tools no longer says "Worked on it": it says "Failed before any steps" (or stopped, or interrupted).
- Fixed native local Code in the standalone CLI on macOS and Windows: their launchers ran the sandbox bridge with `sys.executable`, which in a frozen build is the `dotrix` program rather than Python, so the bridge never started. The CLI now runs it as its own `dotrix _bridge` command (`dotrix_cli/frozen_entry.py`), and the release builds check that it starts.

### Removed
- Old Excel files (`.xls`, Excel 97–2003) can't be uploaded any more; the refusal says to save them as `.xlsx`.

- Removed the Docker sandbox (`DOTRIX_CODING_SANDBOX=docker`): the container and egress proxy per run on the worker's own Docker, its gVisor requirement and settings (`DOTRIX_CODING_DOCKER_RUNTIME`, `DOTRIX_CODING_MEMORY`, `DOTRIX_CODING_EGRESS_DNS`), the Docker socket proxy in both compose files, and `infra/coding/egress-proxy.mjs`. Kai's cloud turns run in Docker Cloud in staging and production and in OpenShell in development. `docker` is no longer an accepted value; the old variables are ignored. The Dokploy compose file now defaults to `docker-cloud`, and the local Docker stack (`pnpm docker:up`) to `off`, since its worker has no OpenShell gateway. The live coding tests run in the sandbox `DOTRIX_LIVE_CODING_SANDBOX` names (the Live models workflow: Docker Cloud).

## [0.4.0] - 2026-11-21

### Added

- Cloud Build turns can restore unpublished edits from an encrypted checkpoint when their sandbox is lost and the source commit still matches.
- Start a Code session from a connected repository and prompt, with an optional issue and a choice of starting branch. The coding area is now called Code.
- New managed local coding sessions stay with the original runner and reuse their worktree across follow-ups.

### Fixed

- Kai on fx kept building an old plan. fx takes Kai's contract as the session's system profile and keeps it for the session's life, but four per-turn parts of the brief were added after the contract, so they went into that profile and a resumed session never read them again: a newly selected saved plan (its tasks and acceptance criteria), the cloud environment, the pinned skill catalog and Nova's added handoff instructions. They now go above the contract into the turn's own prompt (`brief.with_task`), as Code's step-by-step plan tasks already did. Reported in review on adeyemiadekunle/dotrix#298. The 0.3.0 tags were cut before this fix merged, so it ships here.
- Cloud coding stops when a queued turn's connected repository changes. Follow-up turns keep the base branch of the pull request they continue.

## [0.3.0] - 2026-11-21

### Added

- A manual **Live models** workflow (`.github/workflows/live.yml`, Actions → Live models → Run workflow): Nova on DeepAgents and fx, and Kai on every engine in the Docker sandbox from issue to PR, on the provider picked (NVIDIA, Anthropic, OpenAI or all). Keys are secrets of the `live-models` environment (`DOTRIX_LIVE_NVIDIA_API_KEY`, `DOTRIX_LIVE_ANTHROPIC_API_KEY`, `DOTRIX_LIVE_OPENAI_API_KEY`); only the picked provider's key reaches the tests. Never runs on a push or PR.

### Fixed

- fx chat behind an outbound proxy: Nova on fx went straight to the provider and was refused where DeepAgents went through the proxy, because libfx calls the provider with Node's own `fetch`, which ignores `HTTPS_PROXY` unless asked. The chat host now starts with `NODE_USE_ENV_PROXY=1`. Found running Nova's live tests on NVIDIA behind a proxy; with the switch all 7 passed on DeepAgents and fx.
- Kai's background commands: a command Kai started with `&` isn't one fx keeps, so Codes didn't list it and nobody could stop it (seen on a live NVIDIA turn). Kai's rules now say to leave a command running the shell tool's own way, never with `&`, `nohup` or `disown`. New sessions get the rule; open ones keep the profile they started with. Checked again live on NVIDIA (Nemotron 3 Ultra): Kai left the command to fx (`shell-3`), the host reported it finished between turns, and the next turn listed it and read its output by id.
- Cloud coding under gVisor (`DOTRIX_CODING_DOCKER_RUNTIME=runsc`, required when deployed) could never reach the model. A gVisor container on the sandbox's internal network can't reach Docker's own resolver (127.0.0.11). So the agent couldn't find its egress proxy by name, and the proxy couldn't look up the model API's host. Three changes:
  - The agent now gets the proxy's address (`--add-host egress:<ip>`).
  - The proxy resolves the allowed hosts through named resolvers (`DOTRIX_CODING_EGRESS_DNS`, default `1.1.1.1,8.8.8.8`, only under a runtime).
  - The sandbox waits for the proxy to listen before the agent starts.

  Found by rebuilding the coding image with fx 0.0.17-kai.3 and running Dotrix's Docker sandbox tests under gVisor (release 20261102.0). All 14 now pass under both runtimes. An fx turn through `DockerSandbox` under gVisor reached `api.openai.com` through the host's relay and the egress proxy.
- Kai on fx: when fx refuses to start in its host (its settings, say), the turn says why at once. Before, it waited 30 seconds and then reported that the engine didn't answer.
- Codes: background task events (`background-running`, `background-stopped`) didn't fit `coding_events.kind`, which held 16 characters, so recording them would have failed. The column now holds 32 (migration `c3a91f02d7e4`).
- Kai's fx engine: a coding session whose saved conversation the engine can't read (written by a version that can't be read back, or damaged) used to end its next turn with the engine's own error. Now the turn starts a new conversation with the session's current profile, and Codes says so ("Started a new conversation (the earlier one couldn't be restored)"). A saved profile that doesn't match Dotrix's record still refuses the turn. Checked across versions with the real binaries: a session saved by `0.0.17-kai.1`, packed and unpacked as the runner does, resumes on the next Kai runtime build with its earlier turn.
- Releases: a first 0.2.0 publication that failed between its releases is finished by a rerun, rather than skipped. `release.py plan` treated any `v0.2.0` tag as the coordinated release from before separate component tags, so after `platform-v0.2.0` and `v0.2.0` it planned no `cli-v0.2.0`. It now checks the tag's commit: only a `v0.2.0` whose `release.py` predates the separate tags covers the platform and CLI.
- Dokploy: `DOTRIX_ALERT_INTERVAL_MINUTES`, `DOTRIX_WORKSPACE_STORAGE_MB`, `DOTRIX_AGENT_SCRIPTS` and `DOTRIX_GITHUB_APP_PRIVATE_KEY_PATH` were listed in `deploy/dokploy.env.example` but never passed to the containers, so setting them did nothing; the compose file now passes them through (blank keeps the production default). The example is regrouped with every required value marked REQUIRED, and a test keeps it in step with the compose file.

### Security

- Kai's fx engine runs only the Kai runtime's fx. Upstream fx 0.0.17 reports the same version but has no `project_config`, so a repository's `.fx.json`, skills, `.mcp.json` and `AGENTS.md` would reach the model through it. The cloud driver (`fx-acp.mjs`) and the local namespace bridge (`fx_bridge.py`) now check that `fx config get project_config` answers `false` before a turn starts, and refuse it otherwise ("The coding engine isn't the version Kai was checked with" in Codes; locally, "Native execution requires the Kai runtime's fx")
- Kai's fx engine no longer takes configuration from the repository it codes on: the cloud driver and local profile set fx's `project_config` off (and `FX_PROJECT_CONFIG=0`), so a repository's `.fx.json`, `.fx/agents` profiles, skills, `.mcp.json` servers and `AGENTS.md` never reach the model. It takes effect with the Kai runtime build that has the setting; the published fx 0.0.17 binary ignores it.

### Changed

- The coding image pins the Kai runtime's fx at `@kunemi-group/kai-cli-linux-<cpu>@0.0.17-kai.3`, which names the commands Kai leaves running over ACP and lists them with `fx/shells`. It also stops fx crashing when such a command prints after its turn. Nova's chat host stays on 0.0.17-kai.2.
- The coding image installs Kai's fx from the Kai runtime: `@kunemi-group/kai-cli-linux-<cpu>@0.0.17-kai.1` from GitHub Packages, in place of fx 0.0.17 from releases.fx.sh, pinned by version and by its binary's SHA-256 (`KAI_CLI_VERSION`, `KAI_CLI_SHA256_X64`, `KAI_CLI_SHA256_ARM64`). Its build needs `KAI_PACKAGES_TOKEN` as the build secret `kai_packages_token` (`coding-image.yml`, both compose files, `infra/coding/README.md`). People who code locally with fx install the same command.
- Nova's fx chat host runs on the Kai runtime: libfx is pinned to `@kunemi-group/kai@0.0.17-kai.1` from GitHub Packages, installed under the name `libfx` with an npm alias, so new fx conversations are bound as `libfx-0.0.17-kai.1-chat-3`. Runs bound on libfx 0.0.16 move to it when they work again and resume their journals (the cross-version and restart tests, with 0.0.16 writing and the published package reading). The host refuses a Kai version unless it comes from `@kunemi-group/kai`, and an fx release unless it comes from `libfx`. Installing it needs a GitHub token with `read:packages`: `KAI_PACKAGES_TOKEN` in CI and as the backend image's build secret (`deploy/backend.Dockerfile`, both compose files, `deploy/README.md`). Upgrade every worker together: a 0.0.16 worker can't read the new journals.
- Applications retain one repository with enforced package boundaries, CI for affected apps, separate desktop/CLI release schedules, and app-specific development configuration.
- The fx chat host admits libfx artifacts from one table (`LIBFX_ARTIFACTS`) instead of a hardcoded 0.0.16 check: it runs only the version its package pins, and a run bound to an earlier artifact resumes only where the new one was shown to read its journal. The pin stays at libfx 0.0.16; an opt-in cross-version test compares two host installs on the same journal.
- Moving the fx chat host to the Kai runtime build is now a pin change only: the truncated-answer test accepts either refusal of a cut-off retry (0.0.16 fails it; the Kai runtime reports `max_output_tokens`), and the fx restart tests can write with one libfx artifact and resume on another (`DOTRIX_FX_RESTART_WRITER`, `DOTRIX_FX_RESTART_READER`). With 0.0.16 writing and the Kai runtime reading, approvals decided after a restart, a change cut off mid-way, steering before a crash and a delegation handoff all resume correctly.

### Added

- Codes takes messages while Kai works, as Claude Code does: in a session, what you type while a turn waits or works either steers it or waits for the next turn ("Send as" beside the message box). A steer joins the working turn at its next step. It reaches only a cloud fx turn (`accepts_steering`): the worker drops it in the turn's inbox in the sandbox, `fx-acp.mjs` passes it to fx as a steering prompt, and you see it sent, accepted, then delivered (or cancelled, if the turn is stopped first). A queued message, or a steer the turn didn't take before it ended, becomes the session's next turn once nothing in it waits or works. Messages asking for the same work and approval mode become one turn, in order, made through the same follow-up path as a message sent then; one asking for other settings waits for a turn of its own. Delivery runs after a cloud turn's job, on the worker's 15-second sweep, and every 15 seconds in local mode. A turn that failed, was stopped or whose changes were rejected cancels them, with the reason. Messages are private to whoever started the session; one Kai doesn't have yet can be taken back. API: `GET/POST .../coding/sessions/{id}/inputs`, `DELETE .../inputs/{input_id}` (`coding_inputs`). Checked with the real kai.2 `fx` against a scripted model (a steer reaches the model's next request; stopped first, it's cancelled), integration tests, and a browser test of the message box.
- Codes builds a saved plan one task at a time ("Build step by step" beside "Build this plan", `step_by_step` on a follow-up). The first task in dependency order is the turn. Each other task is queued as a turn of its own ("Task 2 of 3: …"), shown and cancellable like any queued message, and starts once the one before it finished. A failed or stopped task cancels the rest. Each turn gets the whole plan as context and is told to do only its task (`plan_task` builds one task alone). Plan tasks are never combined with other queued messages.
- Fix: a turn built from a saved Codes plan got the plan, and a step-by-step task its instructions, after Kai's contract. On fx that part is the session's pinned system profile, which a resumed session keeps, so from the second task on fx never saw its task. Both now go in the turn's own part of the brief.
- Codes lists Kai's background tasks under its turn, the way Claude Code does: each command it left running and each of its workers, at its latest state (running, done, failed, stopped, ended). On fx, commands come from the Kai runtime's `_meta.fx.shell`, and workers from its subagent messages and reports.
- Kai's background commands keep running between turns on fx. fx now runs in a host process in the sandbox (`infra/coding/fx-host.mjs`), which outlives the turn, and each turn's driver attaches to it. The next turn in the same sandbox continues the open session, lists the commands still kept, and tells Kai which finished, so Kai can read their output. Between turns the worker reads the host's report (`fx/shells`, from the Kai runtime's 0.0.17-kai.3) and records each change on the session's latest turn. Codes shows when a command finishes, with the end of its output, and keeps the session fresh while one runs. No turn starts on its own. A sandbox with a command still running stays up past `DOTRIX_CODING_IDLE_MINUTES`, for up to `DOTRIX_CODING_BACKGROUND_MINUTES` (6 hours by default) after its turn ended, so a long local CI run can finish; after that, the commands end with the sandbox and Codes says so, as it does when a sandbox goes for any other reason (evicted for the workspace's limit, its session closed, the worker stopping). Another model, provider, MCP servers or workers start a new fx, as does a fresh sandbox. A driver stopped or killed mid-turn has its prompt cancelled by the host.
- Kai stops and asks when something essential is unclear. Its rules tell it not to guess, and to end its final message with its questions in a fenced `questions` block. Codes shows them in a "Kai has questions" card (`CodingRunRead.questions`), and the message box asks for the answer, which is the next turn. Anything queued, including a plan's next task, waits until then. New fx sessions get the rule; existing ones keep the profile they started with.
- Steering works on local fx turns too, the ones on your own computer through `dotrix runner` or the desktop app, as well as cloud ones. The runner's heartbeat carries the messages (`RunnerHeartbeatRead.steers`) and their states (`RunnerHeartbeat.steering`, also on the result). A runner from before this never opens an inbox, so its steers go to the next turn. Claude Code, Codex and OpenCode turns still take queued messages only.
- Fix: Cancel on a queued or steering message, in Chat and Codes, lost a click made straight from typing: the message box lost focus on the press, the composer shrank and the button moved before the release.
- Chat's fx host runs libfx 0.0.17-kai.2 (`@kunemi-group/kai`, from the same release). Runs bound to kai.1 or to fx 0.0.16 keep their journals and resume on it (`LIBFX_ARTIFACTS`). This is checked through the real host and Postgres, with kai.1 and 0.0.16 each writing the journal kai.2 reads, and kai.1 still reading kai.2's, so rolling back stays safe. New runs are bound as `libfx-0.0.17-kai.2-chat-3`. Upgrade every worker together.
- The coding image pins the Kai runtime's fx 0.0.17-kai.2 (`@kunemi-group/kai-cli-linux-<cpu>`, by version and its binary's SHA-256). Kai is now told about its workers over ACP, and their step and token limits are enforced. On 0.0.17-kai.1 the workers could be started by name, but Kai wasn't told they existed and their limits were ignored.
- Fix: a saved coding session that keeps workers but no longer has its profile is refused on resume. Before this fix, the driver trusted the stored digest for such a record without checking the workers, so a saved state with widened workers could resume.
- Kai's workers have limits: each turn of `explorer` and `reviewer` stops after 30 steps or 300,000 tokens, and `tester` after 50 or 500,000 (the Kai runtime's profile `max_steps` and `max_tokens`, counting every request's input and output). A worker past one stops and Kai hears why, so a looping helper can't keep spending a person's key. These are starting values. The driver refuses a limit that isn't a positive whole number.
- Kai's profile from Dotrix (D2): every brief now ends with Kai's contract under `# How Kai works`: its role with the workspace's, project's and person's layered guidance, the platform's rules and the definition of done. Kai's fx engine gets that contract as the session's system profile (ACP `systemPrompt`) and the rest of the brief as the task. A follow-up resumes fx's saved session, which keeps the profile it started with, like its engine and model. `coding_sessions.profile_digest` records the profile's SHA-256 as the engine reported it, and saved state whose profile differs never runs a turn ("This coding session's saved state doesn't match the profile it was started with"). The other engines read the whole brief as before; sessions started before this keep their brief whole. Checked with the Kai runtime's fx against a local model API: the contract reaches the model as the system prompt, and after a resume in a new process the session keeps it while a changed contract doesn't reach the model.
- Codes shows what Kai's own workers (fx subagents) do: their commands, with output, and edits appear as steps named for the worker ("Ran pytest -q (tester)"), from fx's hook events. A turn's workers are limited to two at once (fx's `max_subagents`, in the Kai runtime build). The step for handing work to a worker now says who and what ("Asked tester to run the tests").
- Project cloud environment profiles with administrator-reviewed setup and read-only verification scripts, approval snapshots, cancellation/time limits and local-session isolation. Docker profiles can select operator-approved image digests and retain resolved content IDs across retries and follow-ups.
- A private SearXNG service in the development and Dokploy Docker stacks, providing shared web search for models without built-in search.

- Kai can use your local Codex installation and drive the desktop Browser pane, with scoped permissions and your own model sign-in.

- Settings → Preferences has a personal Code Mode switch for Nova. It applies to new chat turns when the server enables Code Mode; turns already running keep their tools.
- Nova can do several reads in one step with a short script (code mode): it searches, reads documents, the board, the graph and the code together and keeps only what it needs, in a sandbox that can only read. Changes still go through the usual approvals. Experimental: on in development, off on deployed servers unless `DOTRIX_AGENT_SCRIPTS` is set.
- The desktop app has a Browser pane beside a coding session (Codes → "…" → Browser): tabs for your running app or any web page, in a profile apart from dotrix and your everyday browser. Cookies are cleared when you quit unless you choose to keep them, and you can clear browsing data at any time.
- In the desktop app, Kai can use the Browser pane on a turn coding on your computer with Claude Code: it opens your running app in a tab of its own that you watch, reads the page, clicks, types, takes screenshots and reads the console to check its change. Kai's tab opens only pages on your computer (localhost), and you can turn this off in the pane's menu (Let Kai use the browser).
- In the desktop app, Kai can start your app in its own copy of the repository and open it in the Browser pane, so it checks its own change: save the command that starts it for each folder in Settings → Browser. The command runs without a sandbox, gets none of your keys or tokens, and stops when the turn ends.
- Kai uses the desktop app's Browser pane on local turns with OpenCode too, not only Claude Code.
- Kai on fx and on Codex has a browser in the cloud sandbox, as on Claude Code: it opens the app it serves, reads the page, clicks, and keeps screenshots for you. If the browser doesn't start, the turn goes on and says so.
- Settings → Browser (in the desktop app) turns the Browser pane on or off for this computer, and holds Kai's use of it, keeping cookies, and clearing browsing data.
- dotrix chat: /plans lists the conversation's saved plans, and /build [version] builds the one you pick.
- dotrix code --plan-only and dotrix codes follow --plan-only ask Kai for a plan first; --plan TURN builds from that plan.
- dotrix codes show prints a Plan turn's plan and a turn's parallel tasks; --details adds its skills and unavailable capabilities.
- A notification tells you when a coding turn you asked Kai for opens or updates its pull request, finishes without changes, or fails, with the session to open (Settings → Notifications → Kai's turns).

### Changed

- Added an opt-in Code Mode benchmark with large filtering workloads, repeated comparisons, script adoption, answer checks and context-volume measurements before enabling it for deployed conversations.

- Load the workspace and its heavy Chat, Codes, Settings, Inbox and Project screens on demand, reducing the initial web JavaScript by 45% gzipped. Add a reproducible browser benchmark for route loading and transferred scripts.

- Inline code across the workspace and admin uses Astryx Code while retaining file-path actions; fenced code uses Astryx CodeBlock. Added code, clipboard, file/diff, theme and mobile-pane regression checks.

- Adopted Astryx 0.7.15 across the workspace, Chat/Codes, forms and overlays, authentication, admin and public site, with the paper/ink website theme, self-hosted Figtree, preserved saved preferences and matching email colors.
- Added accessible composer suggestions, searchable selectors, setup progress, document outlines, coding file navigation, screenshot lightboxes and keyboard-resizable panes; documented every published Astryx component and deferred capability.

- Consolidated product, release-readiness and agent design documentation into two current guides, replacing obsolete proposals and updating navigation.
- Kai's coding engines are updated: Claude Code 2.1.323, Codex 0.169.0, OpenCode 2.3.0, and the browser's Playwright MCP 0.0.85.

### Fixed

- Coding follow-ups keep their admitted cloud environment and resolved image even when earlier turns only planned, made no changes, or used another location.

- Kai can drive the cloud browser with OpenCode too: navigate, inspect, click and take screenshots through the sandbox's browser tools. Browser actions and failures appear in the coding session.
- A conversation on an NVIDIA model now counts its tokens (they read 0 in a run's usage).
- Conversation actions respond on the first click when leaving a focused composer; opening steps, building a plan, cancelling a queued message and sharing outcomes keep the dock stable.

- Chat and Codes use a compact idle composer that expands while typing, keep mode and settings choices inside plus, and hide/restore the session list with a panel icon.
- Chat and Codes show their model control inside the bottom-right composer footer before Send/Stop, including an explicit state when no model is available.

- Workspace selection is available on mobile with left-aligned branding and a trailing chevron; the chat composer's plain plus button opens its menu downward and keeps unsent drafts.

- Astryx and Tailwind now share semantic tokens across the web app, admin, and public site. Restored control spacing and colors, repaired mobile Knowledge and toolbars, simplified Settings navigation and composers, and kept sample Codes and model settings consistent with the app.

- A screenshot Kai names in the cloud sandbox's browser is kept with the turn's screenshots instead of being saved into the repository and committed.
- In the desktop app, Kai's browser tab opens in the Browser pane of its own coding session; with another session open, a notice offers to open Kai's.
- Preserve the Astryx palette in Firefox ESR without CSS scope support through generated root-theme compatibility CSS.

- Member-permission toggles use Astryx Switch without the legacy CSS overlay, keeping pointer and keyboard changes available.

- When the platform refuses an agent's tool call (Plan mode allowing only read-only specialist tasks, wrong arguments, a permission it doesn't have), the agent is told why and carries on, instead of seeing "Tool failed." on fx or ending the whole run on DeepAgents.
- Stopping a coding turn now also ends what Kai started during it, such as a test run or dev server, instead of leaving those processes running in the sandbox.
- Inbox coding notifications open the session that produced them when a task has several coding sessions.
- dotrix runner (and the desktop app's local coding) keeps waiting through a brief network or server outage instead of exiting.
- Kai's session now says when a tool call wasn't allowed ("Not allowed to run …") instead of the call disappearing, without showing the coding engine's own refusal text; its own checklist updates are no longer listed as steps.
- Agents see your project.md and current-state.md as written, up to 1,500 characters, instead of a single line cut at 200.
- An agent's change to a project document no longer overwrites an edit someone made after it read the page, including one made while the change waited for approval: it's told to read the page again.

### Security

- Native Claude Code 2.1.296 can run shell commands in a Linux worktree namespace with a personal API key. The host relay protects model/browser credentials, Git uses isolated metadata, Stop terminates background work, and provider authentication failure blocks completion. Subscription/OAuth and unsupported hosts retain file-only execution. Local-runner status messages now describe native command support correctly.

- Native fx 0.0.17 can run shell commands on Linux only inside a verified Bubblewrap worktree/network boundary, using a host-owned model/browser relay. Direct networking and credential write-back are blocked; unsupported hosts and OAuth profiles are refused. Failed model recovery cannot publish partial changes. Cloud coding source pins 0.0.17 and keeps the provider relay address stable across resumed sessions.

- A local OpenCode turn without a Docker sandbox no longer runs commands or reaches the network on your computer, and ignores the repository's own opencode.json: it only reads and edits files, as local Claude Code turns already did.
- Local coding (dotrix runner and the desktop app) no longer runs a repository's own Claude Code hooks, permission rules, plugins or MCP servers. Without Docker Sandboxes, Claude Code there gets only its file tools (no shell commands) and none of the repository's CLAUDE.md or skills.
- A cloud coding turn whose changes or summary contain your model key, as written or base64-encoded, is refused before anything is committed or pushed.

- Kai on Codex no longer takes a repository's AGENTS.md as instructions, and no longer applies a repository's own Codex settings (.codex/config.toml).

### Removed

- Tavily search/extraction integration, credentials and deployment configuration. Historical usage fields remain readable.

- Lessons: a rejection or dismissal with a reason no longer proposes a lesson, and Knowledge has no Lessons tab. Lessons you accepted earlier still apply as part of each agent's rules.

## [0.2.0] - 2026-11-12

### Added

- A Getting started guide for the beta on dotrix.cc, linked from the app's Help & resources: connecting your key and GitHub, approvals, stopping a run, and reporting a problem.
- `deploy/migrate.sh` shows a deployment's database migrations, backs the database up, applies what's waiting and checks the result; the deploy guide has a checklist for the first deploy, every release and this one.
- Operators can be emailed when dotrix needs attention (a service down, no worker, stuck or failing runs) and again when it clears; the admin console's Overview lists what is open.
- The admin console keeps a record of admin sign-ins and changes to admin accounts, shown to owners.
- The admin console's audit log can be filtered by workspace, by who acted and by date.
- The admin console has a Models page (runs, failures, limit stops, tokens and estimated cost per model and provider), and its cost figures include chat.
- The admin console supports several admins: an owner invites others by email, each sets their own password, owners and viewers have different rights, and an owner can disable or remove an admin.
- Operators can list admin console accounts, create one and reset one's password from the server's command line (python -m dotrix_backend.admin_cli).
- The admin console's health now covers Redis, workers, file storage, email, the GitHub App, waiting emails and automation events, and coding capacity.
- Each workspace has a storage limit for uploaded documents and task attachments (1 GB by default; the operator can change it per workspace). Settings shows how much is used, and an upload that doesn't fit is refused with the reason.
- NVIDIA as a model provider: connect your build.nvidia.com key (`nvapi-…`) in Account → Your models to use NVIDIA's hosted models, which are free to try with rate limits, for chat and for Kai (on OpenCode or fx). Six are offered, each checked live for fast, working tool calls: Nemotron 3 Ultra, Nemotron 3.5 Lightning, Nemotron 3.5 Bolt, Mistral Large 4, Gemma 4 31B and Laguna XS 2.1.
- A private solo beta readiness page (`docs/product.md`): the supported configuration, the checks to run where, and the known limitations to tell participants.
- Personal workspaces can launch on their own: with `DOTRIX_ORGANISATIONS` off (the default on staging and production), organisation workspaces can't be created, joined, opened or moved into, and the app hides every way to reach one. A personal workspace also no longer shows Members, Permissions or invites. Existing organisations keep their data and return when the setting is turned on.
- Optional first-workspace choice after signup, defaulting to Personal, with durable organisation setup and a labelled onboarding stepper.
- Project readiness across setup, Overview and empty task views, with private model evidence and next actions that explain missing prerequisites and permissions.
- Preview and import selected GitHub Issues into project tasks with explicit state/label/assignee mappings, shared visibility confirmation and source links. Retries skip imported work and preserve human edits; later GitHub changes are not automatically synchronized.
- Published chat outcomes can link shared documents and tasks, and explicitly supersede a reviewed decision. Changed document versions require renewed review; replacement links preserve the original text and history, and Knowledge shows shared relationships.
- Explicit publication of edited private-chat outcomes as new requirements, decisions, research documents or unassigned tasks. Preview content and project visibility before confirming; retries are duplicate-safe, existing knowledge is preserved, and private conversations remain private.
- Shared tasks show published PR, commit, current-check and GitHub review evidence while coding conversations stay private. PR merge state remains separate from task completion. Pending review-posting claims are never shown as published review links.
- Existing repositories have a guided baseline review: inspect coverage and citations, add shared goals or corrections, and confirm an exact evidence revision before opening a planning draft. Changed evidence makes the review out of date; retries retain drafts and avoid duplicate review records.
- New-project setup checks GitHub for a committed default branch and offers an editable first-implementation plan. Kai refuses new sessions on empty or inaccessible repositories and keeps the validated base branch while awaiting approval.
- Shared project setup can create an organisation repository after owner/name/visibility confirmation, recover uncertain responses through repository selection, and guide personal accounts through creation on GitHub. Repository creation rechecks installation ownership and suspension.
- Project setup offers Explore an idea, Start a new codebase and Connect an existing repository, with saved starting choices, goal-first planning and editable Nova discussion starters. Existing projects can connect a repository from Overview.
- New-account setup saves a first project, offers GitHub repository access and personal model setup, and resumes after GitHub installation.
- Self-hosting: the admin console is part of the production deploy (`admin`, on its own domain such as admin.dotrix.cc),
  and `pnpm docker:up` also runs the public site (http://localhost:3200) beside the web app and the admin console.
- Local coding in a Docker sandbox: with Docker Sandboxes (`sbx`) installed, each turn on your computer runs in a microVM
  of its own with only its worktree, so Kai can run tests and commands there; its key comes from your own
  `sbx secret set`. Without `sbx`, local turns still only edit files. `dotrix runner --isolation auto|sbx|none`.
- Kai's turns can run in Docker Cloud sandboxes (`DOTRIX_CODING_SANDBOX=docker-cloud`): a microVM per session, reaching
  only the model API, with the model key kept out of the sandbox as a Docker secret. The coding image is published to a
  registry for each release.
- A session's Docker Cloud sandbox sleeps between turns (stopped, its files and installed dependencies kept) and wakes for
  the next one. It's deleted after 7 days asleep, or straight away when the session is closed or deleted or someone
  deletes it ("Delete sandbox" in the session's menu: whoever started it, or owners and admins); at most 5 sleep per
  workspace.
- Settings → Network: owners and admins choose package registries and other hosts Kai's sandboxes may reach,
  for every project or one; every change is audited, and a turn says which hosts its sandbox blocked.
- A Windows installer for the desktop app and a standalone Windows CLI, built and attached to each release (unsigned for
  now).
- dotrix.cc, the public site (`apps/site`): what dotrix does, with screenshots, and links to sign in to the web app at
  app.dotrix.cc and to download the desktop app and the CLI. Deployed beside the app as the `site` service.
- The admin console (`apps/admin`, formerly Ops) watches the whole platform: health (database, run queue, workers,
  stuck runs, recovery, runners and sandboxes), runs and failures per day, failures grouped by error, coding by engine
  (outcomes, PRs, time to finish, cost), workspaces by use, and the audit log, in tables with pages (rows per page,
  page numbers) and shadcn charts. Redesigned on dotrix's own design, sign-in included, which loads before the rest.
- `dotrix chat` matches the app: pick the work mode (`--mode`, `/mode`: Discuss, Plan, Build, Review), the approval mode
  (`--approvals`, `/approvals`) and, for a new conversation, the runtime (`--runtime fx`); see Nova's thinking as it
  comes; stop a reply with Ctrl+C; `/continue` after a model's limit (now, or `/continue later` once it resets); in Build,
  the session Kai starts is named.
- `dotrix codes` in the terminal: list Kai's sessions, show one (each turn's request, steps, summary, files, the pull
  request and its checks, `--diff`), follow up, approve or reject a turn, accept or discard its changes, stop, revert,
  recover, and wait for a turn. `dotrix code KEY` takes `--approvals`, `--model` and `--wait`.
- The desktop app updates itself: it downloads a new version in the background, says when it's ready (Restart, or it
  installs when you quit), and shows What's new after an update and from the sidebar.
- Codes: a new session's "where it codes" menu lists this computer's folder for the project, the cloud sandbox, and, in
  the desktop app, Add a folder; each session in the list shows whether it codes in the cloud or on a computer.

### Changed

- Skills can declare pinned reference resources and required tools; Codes shows skill versions, available capabilities and missing dependencies.
- Cloud coding turns and background workers receive skill descriptions and read pinned skill files on demand instead of receiving every procedure in their prompts. Local runners retain inline skills.
- Codes shows expandable background tasks for every turn, including saved activity, command output, verification results and live status.
- Codes supports private Plan turns and an explicit Build action; read-only planning refuses hosts that cannot enforce its filesystem boundary.
- Coding can execute independent plan tasks in separate sandboxes behind `DOTRIX_CODING_PARALLEL`, with scope checks, saved task results, combined verification and one existing approval/publication flow.
- Agent runs pin versioned skill catalogs; specialists inherit their parent catalog and Kai's workers receive its saved instructions.
- Saved plans can include repository revisions, task ownership, implementation instructions, checks and stop conditions, shown in the plan card. Incomplete or cyclic execution specifications are rejected.
- Agents have shared procedures for writing and reviewing executable plans, including dependencies, ownership, evidence and verification.
- Approve and Reject work in place in the agents panel and the corner notices for everything that waits on you: Kai's turns waiting to start or with checked changes to push, and all of an agent's waiting changes, not only a single board change. A plan to steer still opens, since it needs your choice.
- Saving a setting (your models and keys, the workspace's permissions and approval limits, an agent, a repository) refreshes only what it affects. Before, it reloaded the whole workspace.
- Every change you make to tasks, comments, projects, members, notifications, documents, files and automations shows everywhere at once and refreshes only what it affects. If it can't be saved, it's undone with the reason, without reloading the rest of the workspace.
- People, projects, notifications, activity, files, documents and automations show a change the moment it arrives, everywhere in the app, instead of a moment later on some screens.
- Menus, list rows and drag and drop read a task from the same data as the board, with no copy in between, so a change shows everywhere in the same moment.
- The task panel reads a task from the same data as the board and the lists, so an edit made in one shows in the others at once.
- Editing, moving, commenting on or adding a task refreshes only what tasks appear in (task lists, activity, notifications, search) instead of reloading the whole workspace, so the app does less after every change.
- A new task shows on the board and in the project's list the moment you add it, before the server has answered; if it can't be saved, it's taken away again with the reason.
- Codes follows Kai as it works: an open session's steps, command output, status and changes arrive over a live stream instead of a check every few seconds, so a turn no longer looks slower than it is. If the stream can't be kept open, Codes goes back to checking.
- Help & resources has "Report a problem", which opens a new issue on dotrix's GitHub repository.
- In a personal workspace a project shows no members, Add member, Share or Lead (in its header, Overview, the Projects list and its settings): there's only you.
- Help & resources shows "Reset demo data" and "Simulate offline" only in the sample workspace, not in your own.
- In a personal workspace every task is yours: My Tasks becomes Tasks and lists unassigned tasks too, and Home shows your open tasks due this week instead of who they're assigned to, with no Team column.
- Chat lays out a conversation as Codes does: your message in a bubble on the right, the agent's reply under its face and name, both edges in line with the message box.
- Codes' Files reads as Claude Code's file view: a file's content highlighted in light and dark with line numbers, its path as a breadcrumb with its icon, whether the turn changed it and Copy path; the tree shows file-type icons and colours changed files. Diffs stay in Changes, now highlighted too.
- Chat and Codes show an agent's work the way shadcn/ui's AI Elements do: Nova's thinking as a Reasoning line that's open while it thinks, a reply's steps as a Chain of Thought, each specialist as a Subagent line with its brief, findings, risks and evidence, and Kai's tool calls as lines whose commands open onto their output (a failed one in red, the current one shimmering). Model menus group models by provider, and Files opens folders as a file tree.
- A reply's sources show as inline citations ("[S1]" names the site; hover for the page) and a "Used N sources" list; each reply shows its tokens, broken down on hover. Plans show their tasks, criteria and questions as steps; messages queued or steering a turn show as a queue with Cancel; a change waiting for approval asks as one row with Reject and Approve. In Codes, a command's output is read for its test results (counts and the failing tests) and stack traces (your own frames linked to Files, library frames folded), in the turn and in Terminal, and each pushed turn ends with a checkpoint naming its commit, with Revert there.
- Chat and Codes list conversations and sessions in one list, each naming its project; the work mode is picked from the composer's + menu; a new coding session picks its approvals; the project list in a new chat stays in the window and scrolls.
- New project uses the same resumable setup as signup, with confirmed saves, optional description/access and recovery after a lost team or project save response. Invitees join their workspace/project first; email links preserve local return destinations.
- Document the accepted solo/team project journeys and ordered delivery checklist: idea exploration, new codebases, existing GitHub projects, shared outcomes, backlog import and readiness.
- The READMEs are up to date: the fixed team and personal model keys, Codes and Juno's reviews, the desktop app,
  `dotrix codes` and local turns in Docker Sandboxes, the admin console and site, and how to deploy.
- New chats and Codes sessions look like Claude Code's: a card in the middle to choose the project (or where Kai codes:
  this computer's folder or the cloud), and a rounded message box at the bottom with + on the left and send on the
  right; the mode, approvals and model sit under it as plain text. Model names are short ("Opus 5.5", "GPT-5.5"), and
  the "Coding is off" chip, the keyboard hints and the explainers are gone. Enter starts a session.
- Self-hosting: file storage is RustFS (`rustfs/rustfs:1.0.3`, S3-compatible) in place of MinIO, whose images left Docker
  Hub. The service is `storage` with a fresh `storagedata` volume; `MINIO_ROOT_USER` and `MINIO_ROOT_PASSWORD` keep
  their names. Copy any existing MinIO files across before switching (e.g. with an S3 client's sync).
- Codes looks and works like Claude Code's session view: a details column (where Kai works, the repository and
  branch, usage, the files it changed, the pull request and its checks); several panes open at once, stacked
  (Changes, Files, Terminal, Review), each expandable, from the session bar or its "…" menu; each turn's steps folded
  into one line; and a rounded message box with the model and approval mode under it. Changes marks files as viewed.
- Icons are Phosphor everywhere, and page titles use Geist Serif.

### Fixed

- Join the planning and delivery migration histories so database upgrades and test setup work after their stage merge.
- Building a saved plan pins its version and includes its tasks and acceptance criteria in Kai's approval brief.
- Kai receives custom skills intended for every agent as well as coding-specific skills.
- Plan mode restricts agents to read-only project work and saved plans, rejects mutating specialist delegation, and detects cyclic plan dependencies.
- A restart while notification emails are going out no longer sends the same emails again.
- A long reply on the fx runtime no longer fails with "the runtime journal has reached its size limit": steps a checkpoint has replaced are cleared.
- Juno's review of a pull request is posted on a later attempt when an earlier one failed or was interrupted; before, it could be skipped for good.
- A coding session's sandbox is shut down when it can't be checked for reuse, and the turn starts in a fresh one.
- A push or a failed CI run reported by GitHub while the job queue is briefly unavailable is still followed up (the checkout synced, Juno asked to look); before, it could be skipped.
- A workspace or project with more than 5,000 tasks now shows all of them.
- The README's CLI install instructions now describe installs that work (the release download, or a checkout).
- Kai's changes to files that aren't UTF-8 text (older encodings such as Latin-1) are now pushed exactly as written, from cloud and local turns; before, cloud turns replaced those characters and local turns refused them.
- A turn coded on your computer now delivers every step to the session, including the last ones, and a turn that changed a file that isn't UTF-8 text now fails with a clear reason instead of sending damaged changes.
- A new reply in Chat no longer opens showing the previous reply's text, and a reply in a conversation across projects keeps streaming after a dropped connection.
- A task list grouped by assignee now shows tasks assigned to an agent (such as one Kai is coding) and to people who have left; grouped by due date it keeps finished tasks whose date has passed; estimates sort as numbers; and lists show comment counts in every workspace.
- Clicking into a task's description and out again no longer saves it when nothing changed, and the description editor keeps links, headings, italics and nested lists.
- Clicking into a task's description and out again no longer saves it when nothing changed, and the description editor keeps links, headings, italics and nested lists. A description with a table or code block opens read-only instead of being flattened.
- Making several changes in quick succession (dragging cards, ticking subtasks) no longer makes one of them jump back for a moment, and a change that can't be saved no longer undoes the others on screen.
- After you approve an agent's change in Chat or a coding turn in Codes, the board, the lists and the open task show the new status and assignee at once.
- Dependency versions are now read correctly from requirements files with hashes (pip-compile), so known vulnerabilities in them are found; and a dependency file with an unexpected format is listed as unread and no longer breaks a project's dependencies view.
- A brief loss of connection (waking a laptop, a server restart) no longer replaces the workspace with an error screen or sends you to sign in again.
- Renaming, moving, starring, commenting on or deleting a task in the moment after you add it is no longer lost.
- Asking Kai to start on the same task twice at the same moment (a double click, two tabs) now gives one coding turn, not two.
- A follow-up you queued while an agent was answering now survives a worker restart and stops when you press Stop, like any other message.
- A reply cut off by a worker restart and retried no longer repeats a change that had already gone through: the retried step asks for approval first, as a recovered run does.
- A coding turn that was queued more than once (accepting its changes, a recovery retry) is no longer marked as needing recovery while it is still working.
- Approve on a coding session waiting in the agents panel or a corner notice no longer looks approved without starting it: it approves the turn on the server.
- A project conversation on an xAI, DeepSeek, Mistral, Groq or OpenRouter model no longer fails before it starts. Those providers have no built-in web search, and the run refused to start without one.
- Changing the status, priority or assignee of several selected tasks at once in List is saved. Before, it showed the change but didn't keep it after a reload.
- A card dragged to a new place in its board column, or a row dragged in a project's list, keeps that place. The board showed a project's tasks by due date, so a card went back to where it was.
- A project's board and list no longer say "No tasks here" for a moment while its tasks are still loading.
- A notice about a run that stopped no longer has a red stripe down its left edge; its face and Continue button say what it is.
- On tablets the agents panel and corner notices stay cards at the bottom right instead of stretching across the window; phones keep the full-width banners.
- The web app opens a workspace even when the API is older than it and has no `/v1/features` yet; it then offers no organisations.
- A reply that fails (a provider out of credits, a refused request) says so in Chat: "Nova didn't finish" with the provider's message as plain text, instead of showing that message as if the agent had written it.
- Your computer's runner no longer removes an old worktree you've edited: a file changed in it in the last few days now counts, not only the folder itself.
- A command in a Docker Cloud sandbox that prints without newlines can no longer fill the worker's memory: a line is cut at 4 MB and the rest dropped up to its newline, as in the Docker sandbox.
- A message sent the moment Nova's reply appears is sent, instead of being refused as a follow-up to a turn that had just finished.
- Baseline confirmations include the shared human-context revision. An intervening correction rejects stale confirmations, and confirming without new notes preserves the context instead of erasing it from Nova’s summary.
- Repository discovery writes only wiki pages; selected-page refreshes retain their allowed paths across approvals and recovery, preserving human requirements, decisions and unselected pages.
- Coding outcomes return to Nova on the original chat runtime, so an fx conversation stays on fx after Kai and Juno finish.
- Sample coding-session menus keep management actions read-only and never invoke live mutation hooks, including when a signed-in person opens the demo.
- Seeded Chat/Codes and Rules/GitHub Settings share live presentation; restore Geist Sans/Mono headings and keep workspace navigation available before model setup.
- A local turn's worktree is removed once it has been untouched for 3 days, so they no longer pile up on your
  computer; an open file from a local turn stops refreshing once the turn is done.

### Removed

- Personal-to-organisation workspace conversion; create separate organisations and move selected projects explicitly.
- The fx chat runtime comparison (`experiments/fx-chat`) is gone: fx has been a normal choice for a conversation since
  2026-10-30, not an experiment. Developers only; nothing changes for people using dotrix.

### Security

- Admin console sign-in needs a code from an authenticator app, with recovery codes for a lost device.
- The admin console's failure report shows a kind of failure (for example "HTTP 429" or "timed out") in place of the raw error text, which could repeat part of what someone asked.
- Updated a routing dependency for two moderate advisories.
- If an account's email was never verified, signing in to it with GitHub or an emailed link (or resetting its password) now removes the password set before that and signs out every browser, app and API token, so nobody who registered the address earlier keeps access. Verified accounts are unchanged.
- The app and the admin console can no longer be shown inside another website's frame, and they send stricter content-type and referrer headers.
- Creating the admin console's first account now needs the deployment's setup token (DOTRIX_ADMIN_BOOTSTRAP_TOKEN); without it, admin sign-up stays closed on a deployed server.
- Text that reaches Kai's brief or Juno's look at a failed build (issue text, imported GitHub issues, documents, CI logs) can no longer break out of the part of the prompt marked as data.
- CI's build steps are pinned to exact versions and run with the least access they need.
- Staging and production Docker coding require gVisor and a finite worker run limit. Both coding and egress containers verify their configured runtime before repository upload, with no fallback; swap is disabled and egress CPU is capped.
- A computer coding a turn locally can only report a full commit ID as the turn's starting point; anything else is refused.
- The desktop app opens only web and email links in your browser, and its window stays on dotrix (and GitHub's sign-in pages).
- The admin console no longer sees what people wrote: runs are named by workspace, project and issue instead of a
  conversation's title or first message, and audit events come without their details.

## [0.1.0] - 2026-10-31

The first versioned release: everything built before versioning began, through #199.

### Accounts and workspaces

- Sign-in by email and password, magic links, and GitHub. Email verification, password reset, sessions (browsers and the
  desktop app), personal API tokens, profile and photo, notification settings, rate limits, and email through Sendly.
- Personal and organisation workspaces: roles and a permission matrix with member grants, invites by email and link,
  teams, restricted projects, moving projects, turning a personal workspace into an organisation, and an audit log.
- Personal model keys (BYOK): every run uses only the requester's own encrypted key, never a workspace's or the
  server's. Each person has a default model, a model per agent, and their own instructions for each agent.

### Projects and the board

- Issues with keys, types, checklists, repeats, stars, attachments, dependencies, claim, archive, delete, and moves
  between projects. Comments with edits, reactions and @mentions, plus watchers.
- Knowledge files with version history, document uploads converted to Markdown, a project activity feed, and
  notifications in the app and by email (as they happen, or as a daily digest).
- The project graph (nodes and links from issues and documents; impact, paths, stale documents), and hybrid search
  (pgvector and full text).

### Agents and Chat

- A fixed team: Nova leads Chat with Lyra, Orion, Vega, Juno and Echo. Nova delegates to durable specialist tasks with
  their own checkpoints, the requester's permissions and keys, and serialized project-changing work.
- Work modes (Discuss, Plan, Build, Review) and approval modes (Manual, Accept edits, Auto). Every change is approved
  and audited, standing rules can let an agent act without asking, and the workspace caps the mode.
- Two chat runtimes: DeepAgents (the default) and fx, chosen per conversation. Both have the same approvals, and every
  fx turn is journaled and recoverable.
- Durable runs: leases and fencing, recovery from the last checkpoint, persisted run events that a stream can resume
  from, and Continue after a model limit.
- Steering and queued follow-ups for an active turn, pipelines with checkpoints and structured results, context packs,
  rules, skills, lessons from rejections, web research with checked claims, and automations on schedules and events.
- Nova decides before reading anything whether a message needs the project, shows its thinking, and describes what it's
  doing in plain words.
- Engineering skills scoped to each agent (threat modelling, security review, API and schema design, backend and
  frontend review, acceptance criteria, library evaluation, runbooks), and a definition of done for Kai and Juno.

### Coding with Kai

- Kai codes issues in sessions, on Claude Code, Codex, OpenCode or fx underneath; a session picks its model, the engine
  follows it, and the engine is never shown.
- Cloud turns run in a Docker sandbox whose only way out is an egress proxy to the model API (OpenShell is also
  supported). Local turns run on a person's own computer through `dotrix runner` or the desktop app.
- One commit per turn on the session's branch, pushed without force; the first pushed turn opens the PR. Manual mode
  waits on an approver before starting and again before pushing; changes to files CI runs always wait for a person.
  A pushed turn can be reverted.
- Leases, fencing, and recovery from what GitHub shows when a worker stops mid-turn.
- Codes, a page of its own below Chat, with a side panel per turn: Changes (diffs with Juno's findings on their lines),
  Files, Terminal and Review.
- Juno on GitHub: its review posted on Kai's PR (a comment, never an approval), its look at a failed CI posted there
  with "Ask Kai to fix", and any finding opened as a GitHub issue when a person asks.

### Repository knowledge

- An inventory of every tracked path at each sync, with coverage of the 12 knowledge domains. "Explain the repository"
  has Echo write a cited wiki, pages go stale when their sources change (with a notification), and the pages reach every
  run's context and Kai's brief.
- Dependencies read from manifests and lockfiles (npm, pnpm, yarn, Python, Cargo, Go), and known vulnerabilities in
  them from OSV.dev (`dependency_advisories`).

### Apps and deployment

- The web app (Vite, React, TanStack Router) on seeded data at `/w/dotrix`, and on a real workspace through the API.
- The `dotrix` CLI (device login, linked checkouts, chat, the board, `dotrix runner`) and its MCP server for Claude
  Code and Codex.
- The desktop app (Electron), which bundles the CLI's runner for local coding.
- The ops admin app with workspace observability.
- Production on one VPS with Dokploy (`deploy/README.md`), including the hosts the API and worker need to reach.

### Releases

- Versioned releases: this changelog, one version for every package (`scripts/release.py`), a `stage` branch every PR
  goes into, and a GitHub release tagged `vX.Y.Z` when `stage` merges into `main`.

[Unreleased]: https://github.com/adeyemiadekunle/dotrix/compare/platform-v0.4.0...stage
[0.4.0]: https://github.com/adeyemiadekunle/dotrix/releases/tag/platform-v0.4.0
[0.3.0]: https://github.com/adeyemiadekunle/dotrix/releases/tag/platform-v0.3.0
[0.2.0]: https://github.com/adeyemiadekunle/dotrix/releases/tag/v0.2.0
[0.1.0]: https://github.com/adeyemiadekunle/dotrix/releases/tag/v0.1.0
