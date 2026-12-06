# Dotrix Swarm — Architecture & Delivery Plan

Swarm turns a Project Chat conversation into a coordinated multi-worker engineering session built on the unified `fx acp` runtime and the Architecture V2 module boundaries (`intelligence/`, `governance/`, `execution/`).

## How a swarm runs (6 core rules)

1. **Coordinator turn (`/swarm <goal>`):** Sending `/swarm ...` in Project Chat promotes that conversation's primary assistant turn into `@coordinator`, backed by a persistent `SwarmSession` scoped strictly to `(workspace_id, project_id, thread_id, owner_user_id)`.
2. **Disjoint ownership per worker:** `@coordinator` splits work into named workers (`@parser`, `@api-tests`, `@docs`, `@verifier`, etc.). Each `author` worker must be assigned non-overlapping `owned_paths`, enforced by the Dotrix host (`SwarmRefused` on overlap).
3. **One public board & structured briefs:** Every brief (`@worker` + owns / excludes / done-when) and every follow-up message is appended in sequence order to `swarm_messages`. There are no private worker-to-worker DMs.
4. **Prompt-guided `@verifier` loop:** A `verifier` worker receives `repo_diff`, `repo_exec`, and `repo_review` (zero write tools: no `repo_patch`, `scratch_patch`, or project writes). It inspects diffs, runs tests, and routes failures back to `@<author>` on the board.
5. **Event-driven sleep/wake (`waiting · 0 tokens`):** After finishing a turn, each worker persists its encrypted ACP `session_bundle` in `swarm_members.encrypted_session`, closes its `fx acp` subprocess, and enters `waiting` state (0 idle tokens). It wakes only when mentioned (`@worker` or `@all`). A host-owned stall detector checks inactive gaps at 0 tokens.
6. **Coordinator never writes code:** During a swarm turn, Dotrix strips `repo_patch`, `repo_exec`, `scratch_patch`, project write tools, and unmanaged `run_subagent` from the coordinator. It only delegates (`swarm_add`, `swarm_post`), monitors (`swarm_status`, `swarm_wait`), stops workers (`swarm_kill`), judges convergence (`swarm_finish`), and reports back to the person.

## Security, Privacy & Budget Invariants

- **Strict thread ownership isolation:** `GET .../swarm`, `POST .../swarm/stop`, and `POST .../swarm/members/{name}/kill` check workspace/project access AND `owner_user_id == access.member.user_id`.
- **Re-authorization on every wakeup:** Each worker wakeup re-checks `SwarmSession.status == "active"`, cancellation, requester workspace/project membership, run lease (`admit_runtime_run`), and personal BYOK token budget before spawning `fx acp`.
- **Bounded caps:** Hard caps on `max_active_workers` (1–5), `MAX_SWARM_MEMBERS` (10), `max_wakeups` (preventing infinite `@author <-> @verifier` ping-pong loops), and shared `TokenUsage` budgets.
- **No self-wakeups:** `@mentions` never re-wake the sender or `killed` members. Inline code spans (e.g. `` `@decorator` ``) are ignored when parsing mentions.

## Delivery Roadmap

| Slice | Scope | Status |
| --- | --- | --- |
| **Slice 1** | Backend `intelligence/swarm/` domain, `swarm_sessions` / `swarm_members` / `swarm_messages` migration, sleep/wake `FxAcpRuntime` coordinator & worker loop, `/swarm` coordinator tools, REST API, OpenAPI client, unit tests | In review (#443) |
| **Slice 2** | Web UI: **Swarm** tab inside `ScratchWorkPanel` (roster with `waiting · 0 tokens` / `working` pills, Kill/Stop buttons, live public board timeline) and `/swarm` composer command | In review (#444) |
| **Slice 3** | Per-worker `SliceWorkspaceSpec` isolated git worktrees/sandboxes + `swarm_merge` atomic merge-back + optional automation playbook mode (`mode: "swarm"`) | Implemented |
