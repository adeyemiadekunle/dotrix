# Forkless fx migration

Status: deferred workstream; cutover blocked pending compatibility evidence. See [document 19](19-kunl-delivery-priorities.md) for current decisions and progress.

Target: official fx v0.0.20, with Kai retired as both public agent identity and maintained fork after compatibility acceptance; Kunl owns the agent experience. Keep existing runtime pins and rollback artifacts until acceptance. Do not auto-upgrade.

## Evidence

- [Upstream release](https://github.com/vercel-labs/fx/releases/tag/v0.0.20) publishes Linux and macOS x64/arm64 archives and SHA-256 files.
- [Kai delta](https://github.com/adeyemiadekunle/kai-runtime/compare/0ad55778...main) includes project configuration isolation, subagent budgets, ACP metadata, SDK correlation and TLS changes beyond packaging.
- Current `packages/engine/src/dotrix_engine/runtimes/fx_acp.py` relies on project_config=false and max_subagents. The tagged upstream source lacks the inspected Kai project configuration module and budget fields. Do not assume unknown settings enforce policy.

## Implementation gates

1. Inventory all CLI, backend, desktop, cloud image and legacy libfx consumers. Extract the three profiles into host-owned configuration, preserving their exact semantics and provenance.
2. Establish repository configuration isolation for settings, hooks, MCP, profiles, skills and instructions. Test untrusted repository fixtures and fail closed when equivalent isolation is unavailable.
3. Verify subagent admission, concurrency, token and time budgets, cancellation and recovery. Disable unsupported delegation rather than silently weakening limits.
4. Validate ACP provider/model initialization, event metadata, session journals, native tool denial, MCP authorization and TLS with host-controlled CA roots. Test legacy libfx separately; do not retire it while consumers remain.
5. Add a candidate upstream artifact resolver with pinned archive digests, safe extraction, version checks and license notices. No floating latest, no automatic fallback, no runtime switch until gates pass. Windows retains its existing supported path.
6. Test local and cloud execution, CLI/desktop packaging and rollback on staging. After the validated runtime baseline merges, rebase #489 and then #487, resolving overlapping changes and retesting.
7. Cut over new sessions only after acceptance; preserve old sessions and runtime artifacts until drain and rollback rehearsal. Archive Kai Runtime only after successful migration. R2 migration is suspended.

## Acceptance

Record exact release digest, platform, test results and reviewer evidence for every gate. Missing security equivalence blocks production admission. No production configuration, existing pins or release workflows change in this initial preparation.

## Legacy CI during the migration

Set the Kunl repository Actions secret `KAI_ARTIFACTS_TOKEN` to a token with read access to Actions artifacts in `adeyemiadekunle/kai-runtime`. Python, browser E2E, and PR CLI jobs use checksum-pinned artifacts from the original Kai publish runs. SDK installation verifies the existing npm lockfile offline. The CLI bundler still verifies the pinned binary hash and version. Release builds continue to use their existing package source. The temporary CI source depends on GitHub retaining those build artifacts until the legacy suites are migrated.
