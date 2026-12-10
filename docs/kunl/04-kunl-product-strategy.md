# Kunl — Product strategy

**Date:** 9 December 2026  
**Status:** Proposed strategy for review  
**Repository:** [Dotrix](https://github.com/adeyemiadekunle/dotrix)  
**Companions:** 01 Project management inventory; 02 Code and Projects build plan; 03 Critical review and competitive analysis.

## 1. Executive strategy

Kunl should become a connected agentic software development platform with two entry points: Kunl Code for independent coding sessions and Kunl Projects for structured engineering coordination. The strategic bet is that developers can start with minimal setup and progressively adopt coordination tools without losing useful engineering evidence or exposing private work.

**Positioning hypothesis:** Start coding now. Add a project when coordination matters.

This is an evolution of Dotrix, not a greenfield product. Retain one account, workspace model, backend, database, authorization system and execution infrastructure. The immediate investment is project-free writable coding, not another agent engine.

## 2. Vision, mission and principles

- **Vision:** A connected workspace where developers and teams can direct AI agents from initial implementation through reviewed delivery.
- **Mission:** Reduce the friction between coding, reviewing and coordinating software work while keeping people in control of consequential actions.
- **Session first:** A project or issue is optional for coding.
- **Progressive complexity:** Introduce planning and collaboration only when useful.
- **Interoperability:** Support compatible agents and providers without promising universal parity.
- **Evidence over activity:** Prioritize reviewable changes and verified checks over prompts sent or tokens consumed.
- **Privacy by design:** Shared infrastructure does not imply shared access.
- **Human control:** Preserve mandatory approval, merge and issue-closure gates.

## 3. Customer segmentation and jobs to be done

| Segment | Job to be done | Adoption trigger | Priority |
|---|---|---|---|
| Independent developer | Fix, build or explore code without maintaining a task board | Existing repository and compatible model credentials | First |
| Small engineering team | Delegate changes and hand off reviewable evidence | Repeated coordination between developers | Second |
| Existing Dotrix user | Keep project workflows while gaining a faster coding entry point | Existing project and repository | Regression-critical |
| Engineering manager | Establish consistent agent policies and visibility | Multiple developers using agents | Later |

The initial ideal customer is a developer already comfortable with Git and AI coding tools. Small teams are the expansion segment, not a requirement for initial adoption. Enterprise procurement, SSO and organization-wide governance are not launch commitments. These segments are hypotheses, not validated customer research.

## 4. Product portfolio

| Product | Core promise | Initial scope | Explicit boundary |
|---|---|---|---|
| Kunl Code | Start and review agent coding work without project setup | Sessions, authorized repo selection, existing runtime, diffs, checks, approvals, Stop and history | Not a full IDE replacement |
| Kunl Projects | Coordinate software delivery with shared context | Existing issues, boards, knowledge, graph, activity and project coding | No duplicate task system |
| Kunl Platform | Shared services and governed execution | Accounts, workspace, model credentials, runtime, repository access, audit, usage | Internal platform layer, not a third signup product |

Signup offers Start coding and Set up a project as landing preferences. Both remain accessible. Existing invitations and deep links retain their destinations. A mode switch never changes permissions or interrupts a run.

## 5. Competitive strategy

The companion competitive review identifies T3 Code and OpenCode as session-first benchmarks, Linear as an issue-to-code benchmark, and JetBrains Air as a particularly relevant integrated competitor. Air already documents individual, team and governance workflows; therefore neither agent choice nor solo-to-team continuity is unique by itself.

| Competitive axis | Required response | Potential differentiation to test |
|---|---|---|
| Fast agent startup | Minimize mandatory setup | Faster first reviewable change than the existing project-first path |
| Model and harness choice | Reuse supported adapters | Consistent experience across verified combinations |
| Coordination | Keep native projects optional | Less manual transfer of evidence into project work |
| Governance | Enforce permissions and approval at trusted boundaries | Reviewable policy and evidence continuity across surfaces |
| Context | Reuse knowledge and graph where authorized | Better traceability from requirement to change to check |

Do not claim superior coding accuracy, lower cost, or unique governance without comparative evidence. The likely durable advantage, if validated, is the combination of workflow integration, trusted evidence and low-friction adoption, not access to a particular model.

## 6. Core customer journeys

### A. Code-first

1. Sign in and select Start coding.
2. Select an already-authorized repository and supported execution environment.
3. Configure a compatible model and agent if required.
4. Submit a bounded coding request; inspect progress and approve gated actions.
5. Review the diff and checks, continue or stop, and resume later.
6. Publish a branch or PR only through authorized existing controls.

Local folder and scratch journeys become advertised options only after validation. Explicit Local selection must never silently fall back to Cloud.

### B. Project-first

Open an existing project or create one, define or select an issue, provide authorized knowledge context, launch coding, review evidence and complete human-controlled merge and closure. Preserve current project-first links and permissions.

### C. Code-to-project expansion

Choose Track in project, select an authorized same-workspace destination, preview a summary and permitted branch/commit/PR/check references, then confirm publication. The source session remains private. No transcript, raw log or secret is shared by default. Future project-scoped work requires a fresh authorization and policy check.

## 7. MVP and prioritization

| Priority | Deliverable | Success gate |
|---|---|---|
| P0 | Trace canonical session/run and ownership contracts | Migration and compatibility plan; regression tests |
| P0 | Project-free session against authorized GitHub repo | Create, resume, review, approve and stop without hidden project |
| P0 | Code navigation and onboarding | New user reaches supported coding path without project setup |
| P0 | Environment and privacy validation | No silent fallback or cross-scope leakage |
| P1 | Explicit evidence handoff | Authorized, previewed, idempotent publication |
| P1 | Small cohort pilot | Completion, time to diff, handoff and cost evidence |
| P2 | Additional adapters and advanced governance | Demonstrated demand and verified capability gaps |

Defer a separate ADE application/database, full custom editor, broad agent marketplace, mid-run harness switching, cross-workspace handoff, two-way external issue synchronization and expanded autonomous swarms.

## 8. Business model and packaging hypotheses

Retain personal BYOK as the documented baseline. Kunl should charge for platform value and managed infrastructure rather than assuming it can resell model inference or reuse consumer subscriptions. Verify provider terms and supported authentication per harness.

| Proposed tier | Intended user | Packaging hypothesis |
|---|---|---|
| Free / Personal | Evaluation and light individual use | Core local workflow where supported; bounded hosted resources |
| Pro / Solo | Frequent independent developer | Higher platform limits and optional metered cloud execution |
| Team | Small engineering teams | Shared projects, coordination, permissions and team resource controls |
| Enterprise (later) | Larger organizations | Contracted governance, administration and support after validation |

Both Code and Projects should be available as experiences rather than separate subscriptions; limits may differ by tier. Do not finalize prices or advertise unlimited compute before measuring cost. Basic security and privacy controls must apply across tiers.

### Unit economics

Track cloud runtime duration, allocated CPU/memory, storage retention, network egress, database and queue overhead, support and payment costs. Model inference paid directly by users is not Kunl revenue or inference expense, except where a future explicitly contracted arrangement changes this.

Contribution per account = platform revenue + compute revenue − attributable infrastructure − payment fees − variable support costs.

Set concurrency, idle timeout, spending and retention limits before offering hosted execution. Measure cost per successful reviewable change, not only cost per run. Pricing is an unresolved decision; no current provider prices or margin forecasts are asserted here.

## 9. Go-to-market strategy

**Stage 1 — Private alpha:** recruit developers with an existing GitHub repo and compatible credentials. Observe setup, first diff, review and recovery. Keep the supported environment matrix narrow.

**Stage 2 — Controlled beta:** publish an accurate capability matrix, a short Code-first demonstration, and a separate project handoff demonstration. Invite small teams and existing Dotrix users only where team flags and authorization paths have been validated.

**Stage 3 — Public launch:** expand only after reliability, privacy, cost and support gates pass. Use technical documentation, repository examples, developer communities and product-led onboarding. Avoid claims that every agent or environment is supported.

**Stage 4 — Team expansion:** test whether users voluntarily adopt Projects after starting in Code. Improve evidence handoff and project knowledge before investing in enterprise sales.

## 10. Measurement and validation

Proposed north-star metric: **weekly active workspaces with at least one user-reviewed, reviewable coding outcome**. Count each workspace once per week; exclude automated test accounts and failed or unreviewed runs. Pair with quality and privacy guardrails to avoid rewarding low-value changes.

| Metric | Definition |
|---|---|
| Activation | Eligible new users who reach a reviewable diff within their first session / eligible new users |
| Time to first diff | Median elapsed time from first coding start to reviewable diff; report setup time separately |
| Completion | Started eligible tasks reaching a reviewable outcome / started eligible tasks |
| Retention | Activated workspaces returning to a meaningful coding or project action in week 4 / activated cohort |
| Handoff success | Attempted handoffs yielding evidence a reviewer can act on / attempted handoffs |
| Project adoption | Code-first active workspaces voluntarily using Projects / eligible Code-first active workspaces |
| Reliability | Recovery, cancellation and publication outcomes, with failure categories |
| Cost | Attributable infrastructure cost / successful reviewable outcomes |
| Safety | Confirmed unauthorized access, publication or privacy regressions; target zero |

Pilot: five solo developers and five small-team developers, comparable bounded bug fixes, current project-first baseline versus Code-first. Counterbalance order where feasible to reduce learning effects. Record abandonment, assistance, time to diff and reviewer usability. Directional targets inherited from the companion plan: at least 8/10 complete the supported Code path unaided, at least 4/5 team participants produce a usable handoff, zero scope/privacy regressions. Small samples do not establish market-wide superiority.

Instrument identifiers, statuses, timing and resource usage with minimal personal data. Do not collect private prompts, diffs or credentials in product analytics by default. Define retention and deletion before beta.

## 11. Roadmap and decision gates

| Horizon (sequence, not dates) | Objective | Go/no-go evidence |
|---|---|---|
| Foundation | Extend existing contracts | Ownership model, rollback, regression coverage |
| MVP | Prove one standalone path | Durable lifecycle, diff/checks, approval and Stop |
| Beta | Validate environments and handoff | Real provider/GitHub evidence; pilot targets; privacy gates |
| Growth | Improve adoption and economics | Repeat usage, support burden and measured cost |
| Expansion | Broaden agents and governance | Specific demand, capability parity and sustainable economics |

If standalone completion is poor, fix onboarding and runtime reliability before adding integrations. If handoff adoption is low, interview users and test evidence export or integration needs before expanding project features. If cost is unsustainable, narrow cloud limits and validate pricing before scaling.

## 12. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Generic agent launcher | Focus on validated review and coordination outcomes |
| Scope creep | Enforce MVP non-goals and phase gates |
| Legacy regressions | Compatibility routes, staged migration and rollback |
| Cross-scope data leakage | Server-side authorization, private evidence and adversarial access tests |
| Adapter inconsistency | Per-harness capability matrix; fail closed for unsupported mandatory controls |
| Cloud cost overruns | Metering, quotas, idle limits and cost telemetry |
| Provider dependency | Verify authentication, terms and supported alternatives |
| Brand transition | Preserve links, stored data, package compatibility and existing user access; validate naming separately |
| Unproven market demand | Interviews, observed pilots and measurable adoption |

## 13. Decisions and next documents

Proposed decisions for approval: one platform; Code-first entry point; optional Projects; personal BYOK; existing runtime reuse; explicit private-to-shared evidence publication; narrow initial pilot.

Open decisions: canonical session contract, exact API/database changes, local OS and cloud support matrix, pricing and quotas, retention policy, brand migration sequence, team availability, launch geography and support commitments. Resolve through engineering evidence and customer research rather than treating this strategy as an implementation specification.

Next: `05-kunl-code-prd.md`, then `06-kunl-projects-prd.md` and platform architecture. Each PRD should map requirements to existing implementation, acceptance tests and explicit non-goals.

## 14. Sources and limitations

- Companion documents 01–03, dated 9 December 2026, including the repository-informed review in 03.
- [Dotrix staging README](https://github.com/adeyemiadekunle/dotrix/blob/staging/README.md), [coding client](https://github.com/adeyemiadekunle/dotrix/blob/staging/apps/web/lib/coding.ts), and [workspace conversation client](https://github.com/adeyemiadekunle/dotrix/blob/staging/apps/web/lib/conversations.ts): repository anchors inherited from the previous review, not a new source audit.
- [JetBrains Air overview](https://www.jetbrains.com/help/air/about-air.html) and [Air Teams](https://www.jetbrains.com/help/air/what-is-air-teams.html): checked for competitive context on 9 December 2026.
- Other benchmark references are inherited from document 03: [T3 Code](https://t3.codes/docs), [OpenCode](https://opencode.ai/docs/), [Linear](https://linear.app/docs/linear-cloud-coding-agent).

This is a proposed strategy, not a validated market study or a live deployment audit. Segmentation, packaging, metrics, launch sequence and positioning are recommendations made for review. No new repository inspection, customer interviews, financial modeling, hands-on competitor benchmarking or code changes were performed for this document. No GitHub files were modified.