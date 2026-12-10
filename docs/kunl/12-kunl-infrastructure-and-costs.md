# 12 — Kunl Infrastructure and Costs

**Status:** Proposed | **Date:** 9 December 2026 | **Baseline:** Dotrix `staging`, `452a3108eabc2308874d4938cc3673d46720da97` | **Currency:** USD, excluding tax.

## 1. Decision

Keep one shared control plane for Code and Projects, with separate metered execution capacity. Retain personal BYOK: inference is paid to the model provider by the user, not bundled into Kunl's subscription. Local execution avoids provider sandbox charges but still consumes control-plane resources. Do not promise unlimited cloud compute. Use Docker Cloud public sandbox prices as a planning baseline, not a negotiated platform quote.

## 2. Verified repository baseline

The staging README describes Cloudflare gateway + Railway staging, a single VPS with Dokploy for production, PostgreSQL, Redis, RustFS and SearXNG in local compose, Docker Cloud for staging/production coding and OpenShell for development. Ordinary chat does not allocate a coding sandbox. Local runner/desktop execution uses separate worktrees and supported isolation. The unconfined local development backend is not a production option. Migrations precede API and worker startup. This is documented configuration, not a verified deployment inventory or invoice.

## 3. Target deployment

```mermaid
flowchart TD
 U[Web / Desktop / CLI] --> E[Cloudflare edge and gateway]
 E --> A[FastAPI control plane]
 A --> P[(PostgreSQL)]
 A --> R[(Redis)]
 A --> O[(Object storage)]
 R --> W[Durable workers]
 W --> D[Docker Cloud sandboxes]
 W --> L[Authorized local runners]
 W --> M[BYOK model relay]
 W --> G[Host GitHub publication]
```

Keep Railway staging and Dokploy production initially; measure before consolidating. Cloudflare serves static assets, DNS/TLS, gateway and suitable rate limits. Keep long-running Python workers and database on supported compute; do not assume Workers can replace them unchanged. R2 is a candidate for artifacts after S3 compatibility, access and deletion tests. Keep Redis transient; PostgreSQL owns durable state and recovery. Keep search optional and independently capacity-limited.

## 4. Docker Cloud unit costs

Public pricing checked 9 December 2026: compute billed by second; paused instances are not charged, and listed volumes/egress/public images are free. Confirm commercial multi-tenant API rights, quotas, actual billing granularity, pause semantics, regional availability and contract terms before launch.

| Size | vCPU | Memory | Hour | 15 min | 10 hours |
|---|---:|---:|---:|---:|---:|
| Micro | 1 | 2 GB | $0.07 | $0.0175 | $0.70 |
| Small | 2 | 4 GB | $0.14 | $0.035 | $1.40 |
| Medium | 4 | 8 GB | $0.28 | $0.07 | $2.80 |
| Large | 8 | 16 GB | $0.56 | $0.14 | $5.60 |
| XL | 16 | 32 GB | $1.12 | $0.28 | $11.20 |

Start with Small as a planning assumption, benchmark representative builds before selecting default. Measure startup, idle, approval waits, retry and cleanup time. Parallel instances each consume billable seconds. Do not assume pause preserves all process state; verify recovery and isolation.

## 5. Cloudflare cost model

Workers Paid planning baseline $5/month; validate request and CPU allowances against current account. R2 Standard public allowances: 10 GB-month, 1 million Class A and 10 million Class B operations monthly. Beyond allowances: $0.015/GB-month, $4.50/million A, $0.36/million B. Direct R2 egress is free; other connected services may charge. Example 100 GB-month, 2M A and 20M B: $1.35 + $4.50 + $3.60 = $9.45 R2, plus Workers and other services. No assumption that all gateway traffic is free. Test SSE disconnect/reconnect, request size, timeouts and origin protection.

## 6. Fixed and variable budget

Illustrative monthly pilot budget, not vendor quotes: edge $5; API/worker/VPS and staging $45; database/Redis/backups $25; email/search/monitoring $15; artifacts $10. Total $100. These are allocation envelopes, not additional charges if services are already included in VPS pricing. Railway actual usage and VPS invoice must replace estimates. Excludes labour, taxes, payment processing, support, incident response and model inference. Track those separately before pricing.

## 7. Monthly scenarios

Assume 30% of active users use cloud, 10 billable Small hours each per month, $0.14/hour. Fixed/control-plane envelopes scale illustratively, not as capacity forecasts.

| Monthly active users | Cloud users | Sandbox hours | Sandbox cost | Platform envelope | Total | Cost/active user |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 30 | 300 | $42 | $100 | $142 | $1.42 |
| 1,000 | 300 | 3,000 | $420 | $300 | $720 | $0.72 |
| 10,000 | 3,000 | 30,000 | $4,200 | $1,500 | $5,700 | $0.57 |

Sensitivity at 1,000 active users: 10% cloud adoption × 5 hours = $70; base = $420; 60% × 30 hours = $2,520. Add $300 platform envelope to each. A Medium-only workload doubles sandbox cost. Do not infer concurrency from monthly hours: measure peak simultaneous sessions, queue latency and provider limits.

## 8. Subscription economics

Earlier proposed Free/$19 Pro/$29 Team seat prices are hypotheses. For illustration, 10 Small hours cost $1.40; 40 cost $5.60; 100 cost $14. At $19 revenue, 100 hours leave $5 before all other costs. Set compute allowance independently of model tokens and enforce it at admission. A candidate pilot allowance is 1/10/20 Small-equivalent hours for Free/Pro/Team seat respectively, subject to abuse and conversion tests. At 70% target contribution margin, total variable cost ceiling is 30% of net revenue; subtract payment fees, allocated service cost and support before determining compute allowance. No final pricing decision. Paid overage requires explicit opt-in and disclosed rate; never surprise-charge. Free accounts should have bounded cloud trials and local-first access. Do not count promotional vendor credits as recurring margin.

## 9. Metering and budget enforcement

Record workspace, requester, run, attempt, provider instance ID, size, start/stop/paused timestamps, billable seconds, rate version, currency and reconciliation status. Reserve estimated cost atomically before dispatch, enforce workspace/user concurrency and spending limits, renew reservation for longer runs, stop safely on exhausted budget. Idempotent settlement by provider instance and interval; reconcile against invoices. Separate inference token reporting from sandbox charges. Local runs record platform usage but zero Docker Cloud compute. Show estimated versus settled usage, remaining allowance, and clear rejection reasons. Do not charge a customer twice for retries; define failed-run billing and refunds before paid rollout.

## 10. Reliability and security

Use bounded queue admission, durable leases/fencing, outbox and idempotent external effects. Scale workers by queue age, active slots and memory, not CPU alone. Stop must terminate or quarantine orphan instances; reconcile uncertain state with provider. Default-deny network and scoped credentials; never put GitHub publication tokens in sandboxes. Do not reuse environments across unrelated users without verified sanitization. Keep private artifacts access-controlled and expiring; avoid content in telemetry. Encrypt backups, test restores, separate staging and production secrets, and verify deletion across object storage and database. Set provisional RPO 24h/RTO 4h for pilot, subject to restore drills; improve before contractual SLA.

## 11. Delivery phases

1. Inventory actual deployments, invoices, sandbox SKU, provider limits and current flags; add per-run metering.
2. Pilot standalone authorized repository flow with Small sandbox and local runner, explicit limits and no silent fallback.
3. Reconcile bills, benchmark build sizes, validate cancellation and pause/recovery; test R2 migration with rollback.
4. Establish paid quotas only after cost and reliability evidence; scale control plane independently from sandbox workers.
5. Evaluate Cloudflare Containers or other execution providers only against isolation, compatibility, latency and total cost; no automatic substitution for Docker Cloud.

## 12. Release gates

- Actual provider agreement permits intended multi-tenant use.
- Staging and production configuration inventory verified; secrets separated.
- Real cloud and local execution tested with supported engines.
- Billing reconciles with provider records, including retries and pause.
- Atomic quota and concurrency enforcement under simultaneous admission.
- Stop, timeout and orphan cleanup verified; no silent cloud fallback.
- No cross-tenant artifact or credential exposure.
- SSE reconnect and durable recovery tested across deployment restart.
- Backup restore and migration rollback rehearsed.
- Representative load and cost benchmarks recorded; pricing approved against measured margins.

## 13. Open decisions and limitations

Actual Railway/VPS invoices, Docker platform commercial terms, current sandbox sizes, peak load, retention and payment costs are unknown. All budget envelopes, quotas and margin targets are proposed assumptions. No infrastructure was deployed, no benchmark executed and no repository changes made. Revisit prices before launch. Existing architecture documents may lag current source; use pinned staging source and deployment configuration as implementation authority.

## 14. Sources

- [Dotrix staging README, pinned commit](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/README.md)
- [Dokploy deployment documentation](https://github.com/adeyemiadekunle/dotrix/tree/452a3108eabc2308874d4938cc3673d46720da97/infra/deployment/dokploy)
- [Cloudflare gateway directory](https://github.com/adeyemiadekunle/dotrix/tree/452a3108eabc2308874d4938cc3673d46720da97/infra/cloudflare/gateway)
- [Docker public pricing](https://www.docker.com/pricing/)
- [Docker Cloud billing announcement](https://www.docker.com/blog/introducing-cloud-sandboxes-start-on-your-laptop-finish-in-the-cloud/)
- [Cloudflare Workers and R2 pricing](https://developers.cloudflare.com/workers/platform/pricing/)

Vendor pricing pages consulted 9 December 2026; linked deployment directories are implementation references, not independently audited in this review.