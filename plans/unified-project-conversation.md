# Dotrix: One project conversation, one run model

**Status:** PRs 1–4 merged into staging. Staging parity and deployed rollout evidence remain open.
**Suggested repository path:** `plans/unified-project-conversation.md`  
**Starting point:** Architecture V2 completed on `staging` at `580e8a81`.

## 1. Product decision

Give every project **one primary conversation**. Nova remains the chief of staff: it answers questions, draws on project context, delegates work, and combines the results. Kai remains the coding specialist. Code becomes a run inside the conversation rather than a separate place users have to start from.

A user should be able to ask Nova to fix a flaky test, see Kai's progress, inspect its terminal and diff, give any required approval, and read Nova's final summary without leaving the conversation. Advanced actions can still open a full-screen run detail view with a shareable link.

### Management by exception

Instead of managing multiple separate chats and polling tabs, the user works with **one project brief**, **autonomous child sessions underneath**, and **human attention reserved strictly for decisions and blockers**:

| Capability | Existing foundation on `staging` | Unified rollout path |
| --- | --- | --- |
| **Brief once** | Multiple threads per project + separate `/codes` sidebar | **PR 1:** Project `Conversation` tab with an inline Kai coding run card (diff, terminal, files, approvals) replacing separate Chat/Code juggling. |
| **Split into full child sessions** | `DelegationService` (`delegation.py`) DAG of specialist runs with `depends_on`; Kai isolated sessions with branch, diff, terminal, checkpoint | **PR 2 (`spawn`) → Post-PR 3 (Swarm):** Prove 1 child coding session first (`spawn`), then lift concurrency to N parallel child sessions (`SliceWorkspaceSpec`), each inspectable on demand. |
| **Report back on blockers** | `sync_coding_outcomes` (`coding_outcomes.py`) routes `CHANGES_READY`, `RECOVERY_REQUIRED`, `PR_OPENED`, `FAILED`, and Juno reviews; Kai supports `awaiting_approval` and questions | **PR 2–3:** Unify blockers into one typed escalation contract (`approval.required`, `question.asked`, `check.failed`, `recovery_required`, `ready_for_review`) inline on the project conversation and in Inbox. |
| **Step in only when needed** | Manual / Accept-edits / Auto modes, Inbox, and steering/queueing | **Quiet-by-default UX:** Fold routine progress into compact status badges on the project timeline; notify only on blockers or completed milestones. |

#### Three design guardrails

1. **One cheap checkpoint before fan-out ("Brief → Split → Go"):** When a brief is non-trivial, Nova proposes the thread split (`ConversationPlan`: scope, dependencies, acceptance criteria) for one-click launch before spinning up coding sandboxes, preventing wasted personal BYOK tokens on wrong assumptions.
2. **Prevent parallel coding sessions from colliding on the same files:** Read/research/spec/review threads run freely in parallel. Parallel coding threads must either own disjoint file areas, stack via `depends_on`, or serialize overlapping writers so one brief never produces conflicting PRs.
3. **Two depths of stepping in:**
   - **Inline (90% of interventions):** Answer a question or click Approve/Reject directly on the blocker/run card inside the project conversation (or Inbox); the child session resumes immediately.
   - **Full session (10% of interventions):** Open the child session view (`Open in Code`) to inspect full terminal output, repository tree, diffs, or steer Kai directly — then return to the project conversation.

- **UI `<aside>` model:** Keep timeline run cards quiet (status badge, concise changed-file summary, inline Approve/Reject/Stop/Recover decisions, and open triggers). Inspect full **Changes** (with Juno annotations), **Files**, **Terminal**, **Review**, and desktop **Browser** in the shared right-side `<aside>` (`CodingPanes`) docked beside the project conversation (reusing the same pane tabs and shortcuts as Code).
- **On-demand ephemeral worktree / sandbox lifecycle:** Plain chat and planning allocate zero sandboxes. Sandboxes/git worktrees are created lazily only when Kai edits or runs code, scaled up to worker/runner slot capacity (`RunSlots` / runner availability) for `spawn` and parallel Swarm workstreams, and automatically closed/discarded once work is merged, closed, or cancelled (leaving clean state behind).

**Important boundary:** unify orchestration, not runtimes. Simple answers and planning do not need a sandbox. Kai and other code-capable specialists use the existing coding adapters when a task needs a checkout, shell, or build. A coding-only engine should not become a dependency of ordinary chat. Retire the **separate chat orchestration path**, not the ability to call an LLM and stream a conversational response.

### Non-goals

- No FastAPI rewrite, Redis replacement, or sandbox-provider migration.
- No requirement to turn every prompt into a delegated run.
- No automatic sharing of historical private conversations with a project.
- No merging Git worktrees, old transcripts, or model context into one unbounded thread.
- No change to who may edit files, run tools, publish changes, or approve actions.

## 2. Target architecture

```text
Project conversation UI
    │ Send message / inspect run / approve / cancel
    ▼
FastAPI admission + authorization
    │ Persist message and run; dispatch by run ID
    ▼
Shared run coordinator → existing Redis queue → background worker
    ├─ Nova and non-coding specialists → conversational / analysis executor
    └─ Kai or code-capable specialist → coding executor → sandbox + engine adapters
    │
    └─ Typed run updates → Redis → existing FastAPI SSE feed → message and run cards

Postgres: conversation, run state, approvals, completed messages, artifact references.
Redis: dispatch and transient live updates; not the authoritative run record.
```

Think of “one engine” as **one run contract and policy layer**. Existing executors plug into it and keep their own tools and execution environment. Nova is the application-level coordinator; the run coordinator owns queueing, state transitions and recovery. Nova does not grant permissions.

## 3. Conversation and run model

Reuse existing conversation, agent-run and coding-session models where practical. The names below are logical contracts, not instructions to create parallel tables.

| Record | Minimum data and responsibility |
| --- | --- |
| Project conversation | Project, visibility scope, and ordered messages. Enforce one primary conversation per project for the chosen visibility model. |
| Message | Conversation, author, content, and links to relevant runs. Store final assistant text separately from transient streaming chunks. |
| Run | Conversation, triggering message, root and parent IDs, agent, executor kind, status, initiator, attempt, timestamps, and an idempotency key. |
| Result or artifact | Structured summary plus scoped references to a diff, checks, logs, or documents. Large output stays outside the message transcript. |
| Approval | Run, exact action and scope, policy version, decision and audit trail. Do not treat a user's general prompt as approval for a protected action. |

Decide visibility before rollout. If projects have shared membership, the primary conversation can contain explicitly project-visible work; existing private threads stay private and accessible from their existing entry point or a private archive. A run card must check the viewer's access to the run **and** to its logs, artifacts and approvals. Do not expose personal BYOK material; model calls continue to use the initiating user's authorised connection, including when that user is no longer online. If the connection is unavailable, fail or pause according to policy rather than substituting another user's key.

Suggested run states: `queued → running → waiting_for_approval → running → succeeded | failed | cancelled`. Allow cancellation from queued and waiting states. Reconcile interrupted work explicitly; never automatically rerun a step that might already have pushed or opened a PR.

## 4. Delegation through spawn

Keep `spawn` narrow. Nova proposes a brief, the API validates it, and the worker executes the authorised run. An illustrative request:

```yaml
agent: kai
objective: Fix the flaky checkout test without changing checkout behaviour
context_refs:
  - project issue
  - failing test log
result_schema: coding_result
```

Derive the project, initiating user, allowed repositories, executor, tool permissions, usage limits and parent run on the server. Validate all requested context references. Child permissions are the intersection of the initiator's access, project policy, parent run scope and the specialist's allowlist. A child cannot expand scope or grant itself approvals.

- Start with Nova spawning one child, and prohibit child-to-child spawning until delegation is proven. Later add explicit concurrency, depth, runtime and spending limits.
- Give each child a scoped brief, relevant references and a small output contract. Return a summary, status, evidence links and follow-up questions. Avoid copying full transcripts or terminal logs into Nova's context.
- Park Nova while it waits for a child or approval, then resume from saved state; do not consume a worker slot just to wait.
- Make spawn idempotent across retries. Persist the run before dispatch, and reconcile committed but undispatched runs; do not assume a Postgres write and Redis enqueue are atomic.
- If a child fails, surface that failure and let Nova propose a retry or next step. Cancelling the root should signal active descendants, revoke pending approvals and reconcile any side effects that may have completed.

## 5. Streaming and run UI

Keep the current worker → Redis → FastAPI SSE → UI flow. Start by adapting existing chat and coding events to one conversation-facing shape. An event needs a conversation and run ID, an attempt identifier, a type and a payload. Useful types include `run.state`, `message.delta`, `approval.required`, `artifact.ready` and `run.completed`.

- On refresh, load the conversation and authoritative run states, then reopen the existing live feed. Recover partial text from a snapshot; do not require exact event replay in the first release.
- Key live updates to the right message, run and attempt, so a reconnect or retry cannot duplicate text or attach a terminal event to the wrong card. Persist final text before signalling completion.
- Keep terminal output in the coding detail view; the timeline should show concise statuses and decisions. Do not send secrets or internal tool payloads to the browser.
- Optimise text handling separately: send the first chunk immediately, batch later text into small updates, and flush before a terminal event. Only move to cursor-based replay if snapshot recovery stops meeting product needs.

## 6. PR sequence and rollout gates

### PR 1: One visible workflow, two existing backends

- Add the project conversation entry point and embed a coding run card linked to existing coding session IDs. Reuse current terminal, diff, logs, approvals and cancel controls behind that card.
- Keep Code deep links working; redirect them only once they can open the equivalent run detail. Hide the separate entry button behind a per-project flag, rather than deleting it.
- **Gate:** a user can start or open a coding run from the conversation and refresh without losing it. Existing Code access, approvals and local/cloud coding modes still work.

### PR 2: Nova delegates to Kai

- Add a typed `spawn` operation and a parent/child link around existing runner IDs. Use the existing coding runner; do not move sandbox or engine code in this PR.
- Persist a resume link so Nova can summarise the result once Kai finishes. Add deduplication, cancellation and audit records before enabling delegation.
- **Gate:** one prompt runs Nova → Kai → Nova; reconnecting shows progress; duplicate dispatch does not execute Kai twice; no protected action runs without its existing approval.

### PR 3: Share the run lifecycle

- Put admission, scheduling, state transitions, approvals, metrics and event mapping behind a shared interface. Wrap the existing agent and coding executors and move work onto it one kind at a time.
- Keep one execution owner per run. Use a flag or stored routing decision for newly created runs; do not send the same job down both queue paths. Let in-flight runs drain on their original runner.
- **Gate:** a plain Nova chat never allocates a sandbox, and coding still works with the same configured adapters. Worker restart, cancellation and approval tests pass on both paths.

### PR 4: Retire legacy chat orchestration

- Move remaining callers to the shared lifecycle. Keep Nova's lightweight executor, historical messages, and necessary compatibility adapters for legacy clients and URLs.
- Worker jobs from before the transactional outbox are converted into durable dispatches while still queued. Jobs for already running or superseded work cannot start a new attempt through this compatibility path.
- Turn the unified flow on for staging projects, then opt-in production projects. Observe at least one normal release cycle before deleting a legacy path.
- **Gate:** no live users or supported clients depend on legacy-only endpoints, in-flight runs are drained, staging parity passes, and rollback to the prior route has been rehearsed.

**Rollback:** disable the unified UI or dispatch flag for new runs. Preserve additive schema and links, let existing runs finish on the backend that owns them, and keep the old handlers through the rollout window. Do not roll back by deleting run history.

## 7. Definition of done

- [x] A normal Nova question streams with no sandbox allocation.
- [x] Nova can delegate to Kai and report its result in the same project conversation.
- [x] The user can inspect terminal, diff, checks and pending approval from the run card.
- [x] Browser refresh, dropped connection and worker restart recover a consistent view.
- [x] Duplicate dispatch, stale approval, child failure and parent cancellation are tested.
- [x] An interrupted publication is reconciled without opening a duplicate PR or pushing twice.
- [x] Workspace isolation, personal BYOK, existing approval rules and historical private conversations are preserved.
- [ ] Measure p95 time to first text, queue-to-start latency, completion rate, reconnect success, and sandbox starts per prompt against the staging baseline. Check that chat latency and coding reliability do not regress before retiring the legacy path.

## 8. Staging reference points

- [API setup and Redis dispatch](https://github.com/adeyemiadekunle/dotrix/blob/0998c577855890e3096e79888d22ca1b4f8d63f0/apps/backend/src/dotrix_backend/main.py)
- [Background worker](https://github.com/adeyemiadekunle/dotrix/blob/0998c577855890e3096e79888d22ca1b4f8d63f0/apps/backend/src/dotrix_backend/worker.py)
- [Agent streaming implementation](https://github.com/adeyemiadekunle/dotrix/blob/0998c577855890e3096e79888d22ca1b4f8d63f0/apps/backend/src/dotrix_backend/modules/intelligence/agents/streams.py)
- [Coding runner](https://github.com/adeyemiadekunle/dotrix/blob/0998c577855890e3096e79888d22ca1b4f8d63f0/apps/backend/src/dotrix_backend/modules/execution/coding/runner.py)
- [Shared frontend conversation primitives, PR #383](https://github.com/adeyemiadekunle/dotrix/pull/383)
- [Coding engine adapters, PR #384](https://github.com/adeyemiadekunle/dotrix/pull/384)

**Start here:** add one Kai run card to the existing project conversation and prove that its approvals, terminal and diff survive a refresh. Keep both engines running until that first user journey works.
