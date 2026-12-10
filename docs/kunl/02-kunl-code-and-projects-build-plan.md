# Kunl: Code and Projects build plan

**Status:** Proposed, 9 December 2026. Companion: [Project management inventory](01-kunl-project-management-inventory.md). No implementation or repository change is part of this document.

## Product decision

One account, one workspace-scoped backend and one coding experience with two entry points:

- **Code:** open a local folder, connect a repository, or start a private scratch session. Chat, review changes and run supported checks without creating a project or issue.
- **Projects:** use the existing board, issues, knowledge and activity. Start coding with project context when it helps, or link selected results from a private Code session after the fact.

At signup, offer **Start coding** and **Set up a project** as starting points, not permanent account types. Both remain in navigation. Invites go to their intended workspace/project rather than through the new choice. Existing users keep working links and data.

**Positioning to test:** Start coding now. Add a project only when the work needs coordination. [T3 Code](https://github.com/pingdotgg/t3code/blob/main/docs/user/README.md) is a benchmark for quick agent control, [OpenCode](https://opencode.ai/docs/) for a standalone coding experience, [JetBrains Air](https://www.jetbrains.com/help/air/about-air.html) for solo-to-team continuity, and [Linear](https://linear.app/docs/linear-cloud-coding-agent) for issue-to-PR workflows. Neither multi-agent support nor an issue board is the differentiator by itself.

## What to build, in order

| Priority | Work | Acceptance |
|---|---|---|
| P0 | **Map existing contracts.** Trace session, thread, run, repository binding and approval data through backend models, worker, runner, query caches and publish paths. Choose the existing session/run contract to extend before migrating anything. | One documented ownership model. Known project-ID dependencies are classified as scope checks, optional context or legacy routing. Existing project flows are covered by regression tests. |
| P0 | **Add project-free session lifecycle.** Create/list/open/resume/stop a private workspace-owned Code session. Reuse Kai Runtime/ACP and current run, diff, approval and stream mechanisms rather than adding a second execution loop. Keep project association optional and issue association optional. | New user reaches a reviewable diff without a hidden project, task or issue. Refresh/reconnect retains IDs, timeline and evidence. Existing project chat and issue-launched coding still work. |
| P0 | **Decouple code source and setup.** Reuse Local or Cloud selection and existing trusted repository access. Define a workspace-authorized repo binding for Code where current links are project-scoped. For the first vertical slice, prove one already-authorized GitHub repo in a supported environment; then validate local and scratch variants before advertising them. | Explicit local never falls back to cloud silently. No-repo scratch starts only on demand and cannot push or open a PR. Remote publish rechecks access and branch under existing rules. |
| P0 | **Create Code navigation and first-run UI.** Reuse the existing composer, history and work panel. Show environment and repo, current work, diff, checks, approvals and Stop. Leave out board/readiness UI. | A new user can sign up, skip project setup, select a repo or supported environment and start. Switching views does not restart runs or change privileges. |
| P1 | **Add “Track in project.”** Preview safe evidence and let a permitted user link an existing issue or explicitly create a task. Keep the source session private; publish a user-approved summary and permitted branch/commit/PR/check references. | Same workspace only for v1; verify destination and repo access; reject unauthorized or mismatched attachments; retry returns the same result. No private transcript, log or secret exposure. |
| P1 | **Validate live beta and adoption.** Test the exact deployment, GitHub App and supported providers; observe a small cohort before adding features. | Record commit, environment and evidence for each advertised path. Separate simulated, real-provider and real-GitHub results. |

## Shared data, not shared visibility

- Use the existing backend and database. Treat workspace ID and requester as required ownership boundaries; an optional project link provides context, never authority. Do not use a shared runner session ID as an authorization token.
- Keep one canonical run identity, lifecycle, accounting, approvals and evidence. Existing project routes can remain compatibility routes while a workspace-level create path is added; choose exact table and API changes after contract tracing. Do not replace history or mint a shadow project for standalone users.
- Keep private run records separate from published project evidence. First release: an explicit link or publication record, not moving a transcript or instantly granting session visibility. Historical runs keep original permissions and audit records. Require a fresh permissions and policy check before any future project-scoped turn.
- Extend tests for cross-user/workspace access, revoked repo permissions, duplicate creation/publication, Stop during approvals, worker reconnect, and regression through the existing board-to-code flow. Maintain isolation, review and human merge/closure rules. Reuse existing budget and notification surfaces rather than bypassing them.

## First pilot and scope limits

Test with five solo developers and five small-team developers using the same small bug fix: get to a reviewable diff, then hand it off to someone else. Compare the project-free start with the current project-first path. Record median time to diff, completion/abandonment, whether the reviewer can act without a second explanation, and how often users choose a Kunl project versus GitHub/Linear. Suggested pilot targets, not forecasts: at least 8 of 10 finish the supported Code path without help; at least 4 of 5 team participants hand off reviewable evidence; zero scope or privacy regressions. Treat the cohort as directional.

**Defer:** separate ADE app/database; custom editor; broad agent marketplace; interchangeable mid-run model/harness switching; cross-workspace handoff; two-way external issue sync; new task system; expansion of Swarm. Add provider adapters only when user demand or a concrete capability gap justifies them.

**First engineering slice:** create and resume one project-free session against an already-authorized repo, make one bounded change, show its diff and checks, and prove Stop and approval behavior. Do this before changing signup or adding more agent integrations.

**Source anchors:** [Current README](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/README.md) · [Project-scoped coding client](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/coding.ts#L110-L205) · [Workspace read-only chat client](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/conversations.ts#L1-L47) · [Permission and approval design](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/docs/architecture.md#invariants-and-approvals).