# Dotrix: one agent, tools instead of specialists

Target decision for staging baseline `f6b64510`. This replaces the old Nova-to-Kai handoff and permanent specialist roster with one agent and optional, on-demand subagents. It does not invalidate its privacy, permission, durability, or lazy sandbox requirements.

## Rollout Status

- **Phase 1 (`kai-runtime` `0.0.19-kai.1`)**: Done (commit `8485a20e` on `feat/kai-runtime-0.0.19-kai.1`). ACP and coding CLI target 0.0.19-kai.1; existing embedded libfx Chat remains on 0.0.18-kai.2 until migration parity.
- **Slice 1 (opt-in `fx acp` + repo-less scratch)**: Open in PR #434 on `feat/one-agent-acp-slice-1`. Removed patch download (`scratch_export` / `draft.patch`), enabled project skills + bounded on-demand ACP sub-agents (`max_subagents=2`, MCP-only boundary), and clean Antigravity-style chat thread without inline cards (Changes/Files panel stays on demand).
- **Slice 2 (ACP full tool parity, pinned skills, live steering & budget)**: Done (PR #435 on `feat/one-agent-acp-slice-2`). Wired connected-repo read tools, opt-in web search/reader, project write tools (`fx_tools.py` with canonical `activity_id` + typed `ToolReceipt`s), pinned skill snapshots, live `_meta.fx.steer` steering, and token budget enforcement on `fx acp`.
- **Slice 3 (real repo Cloud & Local parity, private review/terminal/diff panel, spend & cancel)**: Done in PR #437 (`feat/one-agent-acp-slice-3`). Added pure `repo_workspace` guardrails & command transport (`dotrix_engine.repo_workspace` + `dotrix_execution.repo_workspace`), `ThreadRepoWorkspace` + `WorkspaceCommand` migration, `CloudRepoExecutor` (zero model keys, reconnect diff replay) & `LocalRepoExecutor` + `dotrix runner` isolated `.acp` worktree command transport (fail-closed, zero silent Cloud fallback), spend accounting & cost calculation, 4-tab `ScratchWorkPanel` (Changes, Files, Terminal, Self-review), and enabled `ChatEnvironmentPicker` in `oneAgent` chat.
- **Slice 4 (switchover, specialist/role retirement, and bounded on-demand ACP subagents)**: Implemented on `feat/one-agent-acp-slice-4`. Enabled unified `fx acp` as the default for new interactive Project Chat sessions outside `env="test"` (while preserving existing legacy/ACP sessions across rollback switches and recorded outcomes), retired fresh standalone specialist selection/delegation batches and paused retired role profile editing (keeping existing profiles readable and UI controls read-only), added `AcpSubagent` DB persistence + migration `d3e4f5a6b703`, server-enforced `AcpSubagentCoordinator` (behind `one_agent_subagents_enabled`) with hard 5-active cap across simultaneous starts & reconnect (`awaiting_approval` occupies a slot), 6th-request queueing & live/budget rejection, 3-layer no-nesting guard, read-only default + disjoint vs overlapping write serialization + write-path scope enforcement, shared `TokenUsage` budget, and application-level Stop confirmation.

## What users get

Project Chat is the only place to start. The same assistant answers questions, works on projects, and edits code. It keeps streaming in the original thread. Tool activity is a collapsed, optional line, not a second chat or a stack of run cards. The composer stays visible. Approvals appear inline only when a decision is needed; the bell and Inbox remain alternate entry points to that same decision. Changes, tests, terminal output and patch export are available on demand in the existing work panel, presented as a sheet on phones. Keep a direct link to those details.

## Runtime decision: ACP

Use Kai Runtime's `fx acp` as the single agent host for new Project Chat sessions. Dotrix is the ACP client: it streams the session's replies and activity into Chat and supplies server-authorized Dotrix tools over MCP. The same primary FX session answers questions and drives coding; don’t route coding through a second agent or a second default model. Ordinary chat allocates no coding sandbox and has no shell or native workspace access. Coding tools open an isolated workspace only when needed, then send file, patch and check requests to the selected Local or Cloud executor. No silent Cloud fallback.

On staging at `f6b64510`, the embedded `libfx` chat host and the ACP coding host are separate. The existing `infra/coding/fx-acp.mjs` driver sets `max_subagents: 3`, handles child reports, and uses FX hooks for child activity. Use it as a reference, not unchanged: it relies on the coding sandbox for protection. The unified host must deny tools by default, enforce Dotrix authorization and approvals independently of FX, and block arbitrary repository-supplied profiles or servers from extending access. Keep embedded `libfx` as a rollback or compatibility path until ACP passes parity and old sessions drain; then retire it as a separate Project Chat model loop. This is a design target, not a deployed change.

## On-demand subagents: five at once

- The primary agent handles work itself by default. It may start an ACP subagent for independent work that benefits from delegation, such as a second review, a separate research question, or a non-overlapping coding task. Each helper gets a specific brief and reports to the same chat; no permanent personas, new user-facing chats, or per-helper cards.
- **Maximum of five active subagents at once per primary project-chat session**, excluding the primary agent. Enforce the cap in Dotrix admission and set FX's own ceiling to five. Count helpers waiting for approval until they finish or are fully cancelled. Queue a sixth request only while its parent is still live and has budget; otherwise reject it with a clear reason. No nested delegation in the initial rollout.
- Children may not expand the parent's scope. Start read-only, give writing helpers disjoint workspaces or serialize edits, and use one shared spending limit. Stop cancels the active helpers and queued requests, invalidates their approvals, and waits for the runner to confirm cancellation. Verify this at the application level; do not assume that an ACP cancel alone guarantees the entire tree stopped. Show a compact activity summary when useful, and surface only decisions needing the user's attention.

See [FX ACP documentation](https://fx.sh/docs/using-fx/acp) and the [staging ACP adapter](https://github.com/adeyemiadekunle/dotrix/blob/f6b64510b6e4658e62e63004d82b7c5c8f6fce8b/infra/coding/fx-acp.mjs).

## Replace roles with capabilities

| Retire as default model persona | Preserve as tools or reusable instructions |
| --- | --- |
| Lyra / Product | Read/create tasks, attach acceptance criteria, save a plan; explicit authorization for shared writes. |
| Orion / Architecture | Read project architecture and draft an ADR; publish only by explicit action, preserving existing owner/admin restrictions. |
| Vega / Research | Search and fetch with source attribution and read-only defaults. |
| Juno / Review | Inspect diffs, run checks, and summarize findings; never certify the assistant as an independent reviewer. |
| Echo / Documentation | Draft and edit docs with separate approval for publishing to shared Knowledge. |
| Kai / Coding | Open a scoped workspace, read/search/apply patches, run approved checks, inspect diffs, and export a private patch. Repository publishing is a separate authorized action. |

Retain the useful written guidance as templates or tool instructions. Do not auto-apply or silently discard private/custom agent profiles; inventory any active automation and in-progress runs first. Keep existing threads, draft artifacts, approval records, and deep links readable. Pause shipping profile editing for roles being retired.

## Slices

1. Add a server-side opt-in for a single repo-less scratch flow. A normal question uses ACP and allocates no sandbox; a request to write a file uses the same conversation run, invoking narrow draft tools on a lazily prepared isolated workspace. Start with list/read/patch/diff/export, no shell, no GitHub writes, and no role/card UI in the new flow. Existing paths remain the rollback while rollout is opt-in.
2. Use one activity/approval ID across the timeline, bell and Inbox. Persist typed tool receipts (artifact references, checked/unrun status, exit codes and publication result); do not infer success from a model's prose. Respect the selected model, budgets, run ownership and environment across retries, approvals and reconnect. Stop cancels in-flight execution and invalidates unresolved approvals. Recheck membership before dispatch and external writes. Test idempotency with refresh and worker restart.
3. Add a real repository path and separately prove parity on installed Local runners and Cloud. Verify private review, diff, terminal, sandbox rules, spend accounting, reconnect and cancellation. Do not require an ADR or Knowledge update to code. A sandbox command transports tool results, not a second agent conversation.
4. Once parity is measured, switch new sessions over and retire agent selection, fresh standalone specialist admission, and the old split into separate libfx Chat and ACP coding loops. Keep ACP as the unified runtime. Drain old sessions and compatibility readers before deleting adapters or data. Keep rollback for new admissions separate from outcomes already recorded. Enable FX's on-demand helpers behind the rollout flag after the single-session path passes; do not add a separate Swarm product or runtime. Browser-side WASM can be evaluated for scratch work later, not as a requirement or replacement for production isolation.

## Acceptance test

From the same Project Chat, ask an ordinary question, then ask to create one Markdown file. Assert the same primary ACP session serves both turns without spawning a helper for either, and that the ordinary question allocates zero coding sandboxes. The file request shows one succinct result and a verified one-file diff in the work panel, without a new chat or a persistent card. Reload during a test approval; resolve it from one surface and verify the others clear. Repeat on a phone at 390 px, then on Local and Cloud; test stopped/offline runs and deny an out-of-scope or unauthorized write.

For delegation, hold five eligible helpers active and attempt a sixth; assert only five run concurrently, including after reconnect or a simultaneous start. Verify no helper can start its own child or exceed the parent's permissions or budget. Cancel the parent with one helper running and one waiting for approval; verify all helper work stops or is revoked, queued work never starts, and the user still has one readable chat.
