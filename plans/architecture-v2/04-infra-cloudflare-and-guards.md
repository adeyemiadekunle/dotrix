# Plan 04: Infrastructure, Cloudflare Consolidation & CI Guards

## Goal

Make infrastructure a first-class, cleanly organized surface under `infra/` (unifying the current split between `infra/coding/` and `deploy/`, including `deploy/cloudflare/`), organize the 19 OpenShell policy templates, and keep CI path-filtering (`scripts/affected.py`) and release workflows accurate.

## Verified baseline (`staging` @ `3e2c8a22`)

Infrastructure files are currently split across two top-level directories:
- `infra/`:
  - `infra/docker-compose.yml`, `infra/docker-compose.app.yml` (local dev stack)
  - `infra/coding/` (30 files: `Dockerfile`, `fx-acp.mjs`, `fx-host.mjs`, `agent-browser-mcp.mjs`, `research-mcp.mjs`, tests, and **19 flat `dotrix-*.yaml` OpenShell policy files**)
- `deploy/`:
  - `deploy/docker-compose.dokploy.yml`, `deploy/dokploy.env.example`, `deploy/*.Dockerfile`, `deploy/*.nginx.conf`, `deploy/migrate.sh`
  - `deploy/cloudflare/` (`worker.mjs`, `wrangler.template.json`, `build-assets.mjs`, `configure.mjs`, `staging-secrets.example.json`, `README.md`)

## Target `infra/` layout

```text
infra/
├── local/
│   ├── docker-compose.yml
│   └── docker-compose.app.yml
├── docker/
│   ├── app/                     # backend.Dockerfile, web.Dockerfile, admin.Dockerfile, site.Dockerfile, nginx configs
│   └── coding/                  # Coding sandbox image + drivers
│       ├── Dockerfile
│       ├── fx-acp.mjs
│       ├── fx-host.mjs
│       ├── agent-browser-mcp.mjs
│       ├── research-mcp.mjs
│       └── policies/            # 19 OpenShell dotrix-*.yaml policies grouped cleanly
├── cloudflare/
│   ├── gateway/                 # Existing deploy/cloudflare/worker.mjs + wrangler.template.json + build-assets.mjs
│   ├── sandbox/                 # Cloudflare Sandbox worker/container config (pairs with packages/execution/providers/cloudflare)
│   ├── browser/                 # Cloudflare Browser Rendering relay config (future)
│   └── staging-secrets.example.json
├── deployment/
│   ├── dokploy/                 # docker-compose.dokploy.yml, dokploy.env.example, migrate.sh
│   ├── staging/                 # Staging environment overlays / checklist
│   └── production/              # Production environment overlays / checklist
└── observability/               # Dashboards, alert rules, process-stats scrape configs (future)
```

## Incremental PR sequence

1. **PR 4A — Organize `infra/coding/policies/`:**
   - Move the 19 `infra/coding/dotrix-*.yaml` OpenShell policy files into `infra/coding/policies/` and update references in `infra/coding/Dockerfile` and backend OpenShell policy loader.
   - Verify `CI/python` OpenShell tests and `coding-image.yml` dry-run build.
2. **PR 4B — Consolidate `deploy/cloudflare/` → `infra/cloudflare/gateway/`:**
   - Move Cloudflare Worker, Wrangler template, and asset build scripts under `infra/cloudflare/gateway/`.
   - Update `scripts/tests/cloudflare-routing.test.mjs`, `scripts/affected.py`, and `docs/`.
   - Leave a short `deploy/cloudflare/README.md` pointer (or remove `deploy/cloudflare/` after updating any Dokploy/Cloudflare deployment hooks).
3. **PR 4C — Consolidate `deploy/` Dockerfiles & Dokploy → `infra/docker/app/` & `infra/deployment/dokploy/`:**
   - Update `.github/workflows/coding-image.yml`, `.github/workflows/dev-release.yml`, `scripts/affected.py`, and `deploy/README.md` (keep root/Dokploy compose paths documented so live deployments don't break unexpectedly).
4. **PR 4D — Expand contract & boundary test matrix in `CI/guards`:**
   - Run `scripts/check_boundaries.py` (including `packages/execution` and backend domain DAG), `scripts/check-boundaries.mjs` (including `apps/web/src/features/`), and `scripts/tests/cloudflare-routing.test.mjs` together in `CI/guards`.

## Verification

- `node --test scripts/tests/cloudflare-routing.test.mjs scripts/tests/boundaries.test.mjs` passes.
- `uv run pytest scripts/tests/test_affected.py scripts/tests/test_release.py` passes.
- `Dev release` (`component=coding-image`, `publish_coding_image=false`) builds the coding image cleanly from the updated `infra/docker/coding` context.
