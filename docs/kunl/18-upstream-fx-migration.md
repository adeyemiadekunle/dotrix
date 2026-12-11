# Forkless fx migration

Status: active migration; cutover pending compatibility evidence. See [document 19](19-kunl-delivery-priorities.md) for current decisions and progress.

Target: official fx v0.0.20, with Kai retired as both public agent identity and maintained fork after compatibility acceptance; Kunl owns the agent experience. Keep existing runtime pins and rollback artifacts until acceptance. Do not auto-upgrade.

## Evidence

- [Upstream release](https://github.com/vercel-labs/fx/releases/tag/v0.0.20) publishes Linux and macOS x64/arm64 archives and SHA-256 files.
- [Kai delta](https://github.com/adeyemiadekunle/kai-runtime/compare/0ad55778...main) includes project configuration isolation, subagent budgets, ACP metadata, SDK correlation and TLS changes beyond packaging.
- Projects ACP routes delegation through the Kunl backend, which admits and queues helpers, enforces concurrency and budget limits, and manages cancellation. On the pinned Kai release, local Code admits one read-only explorer or reviewer per turn in the existing local sandbox. Local helpers have no shell, write, MCP, or nested delegation tools and use the pinned worker limits. The cloud Code ACP driver reserves helper slots at permission time and releases them on delegation outcomes. Worker profiles and per-worker budgets need upstream compatibility tests for both Code paths.
- Projects ACP starts and resumes in a private empty directory. Kunl's authorized tools reach the checkout through the workspace executor. For local validation, `DOTRIX_ONE_AGENT_FX_BIN` can point to the absolute path of a verified upstream v0.0.20 binary. This path pins the provider and model explicitly and disables additional directories. Session bundles record the upstream release and reject cross-release resumes pending journal compatibility tests. Legacy launches still require the fork's `project_config=false` guard. Code runners with a checkout in their working directory need a separate isolation test.
- Hosted Project Chat passed a real v0.0.20 regression on macOS ARM64 and Linux ARM64 in local Docker. The test starts Kunl from a checkout containing repository instructions and an MCP declaration, verifies neither enters the model requests, and exercises the authorized MCP tool before and after resume. Cloud Code and the Desktop local runner still launch from their worktrees and require their own isolation evidence.
- The backend image packages official fx at `/opt/kunl/fx-upstream/fx` with its upstream notices. Set `DOTRIX_ONE_AGENT_FX_UPSTREAM_FOR_NEW=true` in a staging deployment to admit new hosted ACP sessions on the official release. Existing hosted sessions keep the runtime family recorded in their saved bundle. Set the flag back to `false` to roll back new admissions while keeping both binaries available for resumes.

- The Cloud Code image stages the same candidate at `/opt/kunl/fx-upstream/fx`. Build only the candidate with `docker build --target fx-upstream-candidate -f infra/coding/Dockerfile .`. For a disposable local Desktop bundle, use `python apps/cli/scripts/bundle_tools.py --upstream-candidate-only --out <directory>`; the executable and notices land in `bin/fx-upstream/`. Both candidate builds use the same resolver and manifest. The live Code entry points currently require the existing runtime's repository isolation setting.

## Implementation gates

1. Inventory all CLI, backend, desktop, cloud image and legacy libfx consumers. Extract the three profiles into host-owned configuration, preserving their exact semantics and provenance.
2. Establish repository configuration isolation for settings, hooks, MCP, profiles, skills and instructions. Test untrusted repository fixtures and fail closed when equivalent isolation is unavailable.
3. Verify subagent admission, concurrency, token and time budgets, cancellation and recovery. Disable unsupported delegation rather than silently weakening limits.
4. Validate ACP provider/model initialization, event metadata, session journals, native tool denial, MCP authorization and TLS with host-controlled CA roots. Test legacy libfx separately; do not retire it while consumers remain.
5. Add a candidate upstream artifact resolver with pinned archive digests, safe extraction, version checks and license notices. No floating latest, no automatic fallback, no runtime switch until gates pass. Windows retains its existing supported path.
6. Test local and cloud execution, CLI/desktop packaging and rollback on staging. PRs #487, #489, and #492 are merged into staging. Verify staging and deployed behavior separately.
7. Cut over new sessions only after acceptance; preserve old sessions and runtime artifacts until drain and rollback rehearsal. Archive Kai Runtime only after successful migration. R2 migration is suspended.

## Acceptance

Record exact release digest, platform, test results and reviewer evidence for every gate. Missing security equivalence blocks production admission. No production configuration, existing pins or release workflows change in this initial preparation.

## Legacy CI during the migration

Set the Kunl repository Actions secret `KAI_ARTIFACTS_TOKEN` to a token with read access to Actions artifacts in `adeyemiadekunle/kai-runtime`. Python, browser E2E, and PR CLI jobs use checksum-pinned artifacts from the original Kai publish runs. SDK installation verifies the existing npm lockfile offline. The CLI bundler still verifies the pinned binary hash and version. Release builds continue to use their existing package source. The temporary CI source depends on GitHub retaining those build artifacts until the legacy suites are migrated.
