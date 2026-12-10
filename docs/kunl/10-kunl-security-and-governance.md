# 10 — Kunl Security and Governance

**Status:** Proposed security specification | **Date:** 2026-12-09

**Baseline:** Dotrix `staging`, commit `452a3108eabc2308874d4938cc3673d46720da97`. Companion to documents 05–09. Requirements below are proposed unless explicitly identified as source evidence. This is not a penetration test, compliance certification or deployment attestation.

## 1. Security objectives

Protect private code, conversations, credentials and project knowledge while enabling bounded agentic development. Use one policy boundary across Code and Projects. Deny by default, enforce least privilege, preserve human accountability, fail closed on uncertain authority and separate execution from publication. Model output is never an authorization decision.

## 2. Repository baseline and gaps

| Evidence inspected | Existing behavior | Required extension |
|---|---|---|
| `execution/coding/authorization.py` | `authorized_project` checks requester, workspace membership, INSTRUCT_CODING_AGENT and project visibility | Explicit standalone scope; never bypass checks merely because project is null |
| `execution/coding/guard.py` | Refuses protected paths and traversal, checks CI-sensitive changes for human acceptance, checks known model-key representations; defines 500-file and 8 MB patch limits | Verify all publication routes invoke guards and enforce both limits; validate broader secret handling |
| `governance/audit/models.py` | Application append-only AuditEvent, nullable project FK with SET NULL, actor/requester/approver fields and JSON details | Standalone correlation, redaction, retention, integrity and restricted audit access |
| `plans/one-agent-acp.md` | Documents merged unified ACP slices, canonical approval receipts, bounded helpers, local/cloud transport and rollback | Verify actual deployed enforcement and project-free parity |

The secret detector is not comprehensive DLP; the audit model does not prove database-level immutability. Older architecture documents conflict with the newer ACP rollout; verify implementation and deployed configuration before claiming support.

## 3. Threat model and trust boundaries

Assets: user identity, provider keys, GitHub installation authority, private code and transcripts, shared project records, execution artifacts, audit records, budgets and runner identity. Actors: requester, workspace member, authorized approver, operator, external repository contributor, model/runtime and compromised dependency. Treat repository files, tool output, web content, model responses and external events as untrusted input.

| Risk | Preventive control | Detection / response |
|---|---|---|
| Cross-tenant or private-session exposure | Workspace and requester checks on every resource and stream | Denial telemetry; isolate affected access |
| Indirect prompt injection | Host-controlled tools, typed inputs, scoped retrieval, no authority from text | Record policy denials; require review for sensitive effects |
| Unauthorized publication | Host-only GitHub credentials, fresh rights and exact approved diff | Reconcile external receipt; revoke grant if needed |
| Credential exposure | Encrypted storage, restricted relays, redacted outputs | Rotate affected credentials and investigate |
| Sandbox boundary failure | Verified isolation and restricted filesystem/network | Quarantine runner; suspend environment |
| Stale approval or replay | Bind approval to exact action and revision; idempotency and fencing | Reject stale or duplicate effects |
| Unbounded delegation or spend | Shared budget and admission limits | Stop tree; reconcile usage |
| Incorrect agent success claims | Typed receipts and observed checks | Mark uncertain outcomes; human review |
| Dependency or update compromise | Pinned builds, dependency review and signed release process | Suspend affected versions; rollback |

## 4. Identity, tenancy and authorization

SEC-01: Authenticate every API, stream, artifact download and runner operation. A session ID, runner ID or project ID is not a credential.

SEC-02: Require current membership and explicit requester ownership for private Code sessions. For Projects additionally enforce project visibility, role and action-specific permission. Workspace admins do not automatically inherit private transcripts. Approver access is limited to the decision evidence they need.

SEC-03: Standalone runs require a valid workspace, requester, authorized source binding and execution grant. Project-free is a distinct validated scope, not a missing authorization check. Repository identity alone does not confer access. Project-linked runs retain existing restrictions. Cross-workspace handoff is out of scope.

SEC-04: Recheck rights before admission, resume, tool effects, runner claims, approval decisions, artifact access and external publication. On revocation, stop new effects and reconcile already completed ones. Use the same service-level authorization for web, desktop, CLI and workers.

## 5. Agent policy and human oversight

SEC-05: Effective authority is the intersection of requester rights, workspace cap, project restrictions (when present), runtime capability, source binding and action-specific policy. Manual is default. Accept edits and Auto cannot override hard restrictions. Workspace pause forces Manual; explicit deny remains deny.

| Action | Proposed minimum policy |
|---|---|
| Read authorized source | Scope check; no write grant |
| Edit isolated files | Explicit task scope and applicable approval mode |
| Run checks | Admitted environment and command policy |
| Change CI-sensitive files | Human acceptance before publication in every mode |
| Protected path changes | Refuse under existing coding guard |
| Push or open PR | Host-controlled, authorized publication and applicable approval |
| Merge PR / close issue / change agent policy | Explicit authorized human decision |
| Publish private result to project | Preview selected evidence and explicit human confirmation |

SEC-06: Approval record binds requester, approver, workspace, scope, run, action, target, content revision/digest, policy version, expiry and decision. Revalidate on execution. Changed target or content invalidates approval. Canonical activity/approval IDs must agree across Inbox, timeline and notifications. Stop invalidates unresolved approvals. Preserve historical decisions without treating them as current grants.

## 6. Prompt injection and context governance

SEC-07: Separate trusted host policy from user instructions and untrusted retrieved content. Tool catalog and credentials are host-owned. Repository instructions may guide work but cannot grant tools, widen network access, change approval modes or authorize publication. Validate typed arguments and output references outside the model. Minimize context and recheck access on retrieval; do not load unrelated project knowledge into standalone Code. Treat generated code as untrusted until checked. Use synthetic benign instruction-conflict fixtures to verify policy enforcement. An optional model-based monitor can flag uncertainty but must not replace deterministic authorization or human gates.

## 7. Execution isolation and delegation

SEC-08: Local and Cloud are explicit choices; no silent fallback. Worktrees isolate changes, not processes. Require verified filesystem/process/network boundaries, restricted environment, bounded resources and cleanup. Unsupported hosts fail closed or offer an explicitly supported file-only mode. Cloud sandbox must not hold GitHub publication tokens. Local runner enrollment, claim and revocation must bind to requester and workspace; validate folder consent and avoid exposing unrelated files. Scratch cannot publish to GitHub without an explicit authorized repository binding.

SEC-09: Children inherit a subset of parent authority, context and budget. Unified ACP plan documents five active helpers; enforce separately from dedicated coding adapter limits. No nested delegation initially. Read-only default, disjoint or serialized writes, coordinated cancellation and confirmed cleanup. Do not assume a runtime cancel message proves termination.

## 8. Credentials and supply chain

SEC-10: Retain personal BYOK, encrypted at rest, no colleague or platform key fallback. Use narrowly scoped host relays where supported; redact logs, diffs, summaries and diagnostic payloads. Verify provider-specific credential exposure and rotation behavior. Do not claim all credentials are absent from every environment until tested. Separate GitHub installation credentials from model keys. Revalidate installation and repository access before external writes.

Pin runtime and dependency versions; review updates and provenance, maintain software inventory and vulnerability triage. Restrict operator access and deployment secrets; separate staging and production credentials. Validate release signing and local installer integrity before broad distribution.

## 9. Privacy and data governance

SEC-11: Private sessions, inputs, events, diffs, usage and diagnostics remain requester-scoped. Publish only selected approved evidence into Projects, with destination access checks, provenance and revision references. Do not copy entire conversations or private links into shared tasks. Apply the same restrictions to search, notifications, exports and object storage URLs.

Maintain a data inventory covering identity, code, conversations, model keys, logs, artifacts, provider transfers and backups. Define purpose, retention, deletion/export workflows and access roles for each category. Document provider/subprocessor data handling and local versus cloud data flows. Assess UK GDPR applicability, lawful basis, transparency, international transfers, processor agreements and whether a DPIA is needed with qualified review. Do not claim GDPR or AI Act compliance from architecture alone. Retention durations and jurisdiction-specific obligations remain open decisions.

## 10. Audit, observability and evidence

SEC-12: Record workspace, optional project, requester, actor, run/activity/approval correlation, policy version, action, target reference, decision, timestamp and verified outcome. Redact secrets and private content; restrict audit access. Existing application append-only records are a foundation; assess database grants, integrity controls and retention exceptions. Distinguish model claims, local checks, independently observed CI and human acceptance. Never label automated review as independent human certification. Use privacy-safe operator metrics for denials, cancellation, recovery, budget exhaustion and isolation failures.

## 11. Incident response and operational governance

Assign security owner, engineering owner and privacy contact before beta. Maintain reporting channel, severity classification, escalation and incident record. For suspected exposure: suspend affected capability, revoke relevant access, preserve minimal evidence, determine scope, remediate and verify before restoration. Assess notification obligations with qualified advice. Exercise recovery and rollback in staging. Maintain feature flags for standalone admission, adapters, helpers and environments; rollback stops new admissions without erasing existing evidence.

## 12. AI governance and release decisions

Maintain versioned capability register per engine/model/environment, known limitations, risk register, change approvals and evaluation evidence. Engineering owns deterministic controls; security owner reviews boundary changes; product owns user-facing disclosures; privacy owner reviews data processing. Human approval is meaningful only when the reviewer sees the relevant effect and can reject it. Evaluate safety using benign synthetic tasks, permission conflicts and controlled test repositories. Record model and runtime versions, test configuration, failures and residual risk. No autonomous expansion of scope based on model confidence.

## 13. Acceptance gates and implementation sequence

| Gate | Required evidence |
|---|---|
| G01 | Cross-workspace and cross-user reads/writes/streams denied |
| G02 | Standalone admission works without a hidden project; unauthorized source denied |
| G03 | Revoked membership or repository grant prevents subsequent effects |
| G04 | Stale, duplicate and mismatched approvals cannot authorize publication |
| G05 | Protected paths rejected and CI-sensitive changes require human acceptance |
| G06 | Benign prompt-injection fixtures cannot expand tool authority |
| G07 | Local offline/unsupported environment never silently switches to Cloud |
| G08 | Isolation and cleanup verified on each advertised environment |
| G09 | Stop cancels parent, children, queued work and unresolved approvals |
| G10 | Worker restart and uncertain external write reconcile without duplicate effects |
| G11 | Credential handling and redaction verified with synthetic canaries |
| G12 | Explicit handoff shares only selected evidence; private search and links remain private |
| G13 | Budget and concurrency limits hold under concurrent requests |
| G14 | Audit correlation, incident drill and existing project workflow regression pass |

P0: trace authorization and publication call sites; implement standalone scope and ownership; validate repository binding, approval and audit contracts; run isolation and regression gates. P1: explicit handoff, privacy lifecycle, incident drills and real-environment verification. P2: advanced policy administration, optional safety monitoring and independent assurance after core controls pass. No release with unresolved critical boundary failures. Record test results rather than assuming gates pass.

## 14. Open decisions, limitations and references

Open: exact approval schema and expiry, retention periods, runner enrollment protocol, distributed limits, audit integrity mechanism, provider-specific isolation matrix, incident ownership and applicable regulatory classification. These require implementation and organizational review. No live security testing, exhaustive source audit or repository modification was performed.

Pinned repository sources (reviewed 2026-12-09):

- [Staging commit](https://github.com/adeyemiadekunle/dotrix/commit/452a3108eabc2308874d4938cc3673d46720da97)
- [Coding authorization](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/src/dotrix_backend/modules/execution/coding/authorization.py)
- [Coding guard](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/src/dotrix_backend/modules/execution/coding/guard.py)
- [Audit model](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/src/dotrix_backend/modules/governance/audit/models.py)
- [Unified ACP plan](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/plans/one-agent-acp.md)