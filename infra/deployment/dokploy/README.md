# Deploying dotrix with Dokploy

One VPS running [Dokploy](https://dokploy.com): the web app, the public site, the admin console,
the API, the background worker, Postgres (with pgvector), Redis, and RustFS (S3-compatible
storage). Coding turns run remotely in **Docker Cloud** sandboxes (worker-local Docker sandboxes were removed on 2026-11-28). Nobody who uses dotrix installs anything; each person connects their own model key in Account → Your models.

For the separate managed staging deployment, see the [Cloudflare pilot runbook](../../cloudflare/gateway/README.md).

```
VPS
└── Docker
    ├── Dokploy, Traefik (TLS, your domain)
    ├── dotrix: site (nginx, dotrix.cc), web (nginx, app.dotrix.cc),
    │   admin (nginx, admin.dotrix.cc, /v1/admin only) → api, worker, migrate (once),
    │   postgres, redis, storage (RustFS)
    └── (coding sandboxes run on Docker Cloud, not on the VPS)
```

## Your checklist

What only you (whoever runs dotrix) can do; the code can't.

**Before the first production deploy**

- [ ] A domain with HTTPS for the web app, the admin console and the public site ([Set up](#set-up), step 3).
- [ ] Every value marked REQUIRED in Dokploy's Environment tab, from `infra/deployment/dokploy/dokploy.env.example`, including
      `KAI_PACKAGES_TOKEN` (a classic token with `read:packages` only: the images install the Kai runtime from
      GitHub Packages with it). Keep a copy of
      `DOTRIX_ENCRYPTION_KEY` somewhere safe: people's model keys, saved coding sessions and admins'
      two-factor secrets can't be read without it.
- [ ] `DOTRIX_ADMIN_URL` (so admin invites are emailed) and `DOTRIX_ALERT_EMAILS` (who hears when something
      needs attention; empty, the active admin owners).
- [ ] The GitHub App: callback and webhook URLs on your `DOTRIX_APP_URL`; permissions Contents, Pull requests
      and Issues (write), Actions and Checks (read); the Push, Pull request and Check suite events (GitHub
      sends installation events on its own). Details in [infra/coding/README.md](../../coding/README.md).
- [ ] Email: a Sendly key and a From address on a verified domain (`DOTRIX_SENDLY_API_KEY`, `DOTRIX_EMAIL_FROM`).
- [ ] On GitHub, in the repository's settings: protect `staging` and `main` (a pull request and the CI checks,
      including `release-flow`, before merging), and set Actions → General → Workflow permissions to
      read-only.

**After the first deploy**

- [ ] Check the database: `infra/deployment/dokploy/migrate.sh check` ([Database migrations](#database-migrations)).
- [ ] Create the first admin console owner ([Admin console accounts](#admin-console-accounts)), sign in, and
      set up two-factor sign-in. Then remove `DOTRIX_ADMIN_BOOTSTRAP_TOKEN`.
- [ ] Open the console's Overview: every dependency should read OK.

**Every release**

- [ ] Back up the database before deploying: `infra/deployment/dokploy/migrate.sh backup`.
- [ ] Deploy. The `migrate` service applies new migrations before the API and worker start; then run
      `infra/deployment/dokploy/migrate.sh check`. The release notes (`CHANGELOG.md`) say which settings are new.

**Once, for this release (the storage limit, admin roles, two-factor sign-in, alerts)**

- [ ] Before deploying, run the [storage usage query](#storage-limit-per-workspace): no workspace should already
      be over the 1 GB default. Raise `DOTRIX_WORKSPACE_STORAGE_MB`, or set a workspace's own limit in the
      console afterwards, if one is.
- [ ] After deploying, tell your admins they'll be asked to set up an authenticator app at their next sign-in.
- [ ] In the desktop app, try GitHub sign-in with an organisation that requires SAML single sign-on. The app's
      window allows GitHub's sign-in and two-factor pages; an organisation's SSO pages may still need adding.

## Sizing

The defaults in `dokploy.env.example` fit 6 vCPUs and 12 GB of memory:

| What | Memory |
| --- | --- |
| Dokploy and Traefik | about 0.5 GB |
| Postgres, Redis, RustFS | about 1.5 GB |
| API and worker | about 1.5 GB |

A third run waits ("Waiting for a free sandbox") until one finishes. This sizing uses one cloud
worker: the two-run limit is per worker process. Idle cached sandboxes are separate: production
keeps up to one per workspace for 15 minutes. They have no coding turn executing but their Docker
containers remain running and can retain memory or background processes. Follow-ups reuse them;
an expired sandbox starts fresh and restores its saved transcript.
Every person brings their own model key. Platform token-budget settings and coding token-cap
enforcement are removed; a person can still choose a limit for their project or agent.

### Measured footprint (2026-11-28)

Measured on a 4-vCPU development VM with Postgres and Redis on the same machine, so treat these as
proportions rather than production numbers. The admin console's **Resources** page shows each deployed
API replica's and worker's own figures live: memory, CPU, threads, start time and the last hour.

| What | Measured |
| --- | --- |
| Backend image (`infra/docker/app/backend.Dockerfile`) | 1.17 GB. It was 2.37 GB with uv's download cache (533 MB) baked into a layer and the unused Docker CLI (40 MB), then 1.58 GB until document conversion dropped magika and pandas. |
| Of which | Python packages 416 MB (334 MB of packages, the rest bytecode compiled at build time; 715 MB before), Node for the fx chat host 125 MB, Debian and Python 137 MB, git and its libraries 92 MB, the `uv` binary 64 MB, the fx host's packages 20 MB |
| Document conversion | About 100 MB of the Python packages (pdfminer, pdfplumber, pypdfium2, pillow, lxml, python-pptx, openpyxl, mammoth). markitdown's converters are kept in `dotrix_engine/_vendor/markitdown` without its file-type model (magika on onnxruntime, sympy and numpy) and its pandas Excel reader: 208 MB fewer packages than before, and nothing of it loads until a document is converted |
| API start to ready | 6.4 to 7.3 s (median of three, `python -m dotrix_backend.serve` to `/health/ready`), 0.5 to 1.3 s less than with markitdown loaded at start (6.9 to 8.5 s in the same runs); 8.3 to 10.3 s for `docker run` of the image before that change |
| API memory | 269 MB resident at ready; 356 MB with markitdown (370 MB after the load below, 300 MiB as Docker counted it) |
| Worker memory | 241 MB resident after starting; 322 MB with markitdown (272 MiB as Docker counted it) |
| Idle CPU | API 0.2 %, worker 0.7 % of one core (its sweeps run every 15 seconds) |
| One API process under load | 20 concurrent clients for 20 s each: `/health` 648 requests/s (p95 95 ms); `/health/ready`, one database query, 308/s; `GET /v1/workspaces` signed in, 241/s (p50 79 ms, p95 115 ms) at 95 % of one core |

One API process is one uvicorn process on one core: it was CPU-bound at about 240 signed-in
requests a second here. Add API replicas before adding cores to one. Memory, not CPU, sets how many
fit: about 0.4 GB each for the API and the worker before any run.

## Set up

1. **Dokploy:** create a project, then a **Docker Compose** service from this repository, with the
   compose path `infra/deployment/dokploy/docker-compose.dokploy.yml`.
2. **Environment:** paste `infra/deployment/dokploy/dokploy.env.example` into the service's Environment tab and fill
   it in. `KAI_PACKAGES_TOKEN` is a GitHub token with `read:packages` for the kunemi-group
   organisation: the backend image's build installs Chat's fx host, the Kai runtime
   (`@kunemi-group/kai`), from GitHub Packages with it, as a build secret kept out of the image. The GitHub App's callback and webhook URLs use your `DOTRIX_APP_URL`.
   Unified `fx acp` Project Chat is enabled by default outside `env="test"`; set `DOTRIX_ONE_AGENT_ACP=false` to roll back new chat admissions to embedded `libfx`, and control on-demand ACP helpers with `DOTRIX_ONE_AGENT_SUBAGENTS_ENABLED` (default `false`). See [`docs/runbooks/kai-runtime-rollback.md`](../../../docs/runbooks/kai-runtime-rollback.md) and `GET /v1/admin/observe/legacy-drain`.
3. **Domains:** add the app's domain (`app.dotrix.cc`, the same as `DOTRIX_APP_URL`) to the `web`
   service, the public site's (`dotrix.cc`, and `www.dotrix.cc` if you like) to the `site`
   service, and the admin console's (`admin.dotrix.cc`) to the `admin` service, each on port 80
   with HTTPS. The admin console forwards only `/v1/admin` to the API; its accounts are its own
   ([Admin console accounts](#admin-console-accounts)). Nothing else needs a
   domain: the API is reached through `web`, on the same origin. The site has no API; its Sign in, Get started and Open dotrix links go
   to `DOTRIX_APP_URL`, and its downloads to the repository's latest release.
4. **Deploy.** The first deploy builds the images on the VPS (the backend, the web app, the public
   site, the admin console, and the coding image the worker starts), runs the migrations (the
   `migrate` service, once, before the API and worker start), then starts everything. Check the
   result with `infra/deployment/dokploy/migrate.sh check` ([Database migrations](#database-migrations)).
5. **Desktop downloads and updates:** set the repository variable `DOTRIX_APP_URL` to the same
   address before cutting a release. Each release then carries the Windows installer and CLI, built
   for that address, and installed apps update themselves from it.

## Database migrations

Every deploy applies them on its own: the `migrate` service runs `alembic upgrade head` once, before the
API and worker start, and they don't start if it fails. `infra/deployment/dokploy/migrate.sh` is for everything around that,
run on the VPS (as a user in the docker group, from a checkout of this repository or with the script
copied there):

```bash
infra/deployment/dokploy/migrate.sh status    # where the database is, and what's waiting to be applied
infra/deployment/dokploy/migrate.sh backup    # a pg_dump into ./backups (BACKUP_DIR), with the command that restores it
infra/deployment/dokploy/migrate.sh upgrade   # apply what's waiting (refuses when the code has two migration heads)
infra/deployment/dokploy/migrate.sh check     # exit 0 only when the database is at the code's head
infra/deployment/dokploy/migrate.sh           # all of it: status, backup, upgrade once you confirm (YES=1 skips asking), check
IMAGE=dotrix-backend:0.2.0 infra/deployment/dokploy/migrate.sh check   # against a given release's migrations
```

It finds the running `api` and `postgres` containers by their compose labels, so it needs neither the
compose file nor Dokploy's env file. Migrations run inside the API container, which has the code and the
database URL. If more than one dotrix runs on the machine, name the one you mean with
`COMPOSE_PROJECT=<name>` (Dokploy's project name for the service), or pass `API_CONTAINER` and
`PG_CONTAINER`.

When a deploy fails at `migrate`, the API and worker keep running the previous version, and the previous
version's code knows only the previous migrations. So name the release you're deploying: with
`IMAGE=dotrix-backend:<version>` (the backend image the deploy built; `docker images dotrix-backend` lists
them), the script runs the migrations from that image in a one-off container on Postgres's network, with the
running API's database URL (or `DOTRIX_DATABASE_URL` when no API is running). Read the migrate container's log
in Dokploy, fix the cause, then `IMAGE=dotrix-backend:<version> infra/deployment/dokploy/migrate.sh` and deploy again. `check`
with the same `IMAGE` confirms the database is at that release's head. A backup restores with the
`pg_restore` command `backup` prints. Restore only into the version that made it, since a newer version's
code expects its own migrations.

Keep backups off the VPS too: copy the `.dump` files somewhere else, or back up the `pgdata` volume with
your host's snapshots.

## Admin console accounts

The admin console (`admin.dotrix.cc`) has accounts of its own, separate from dotrix's. An account is an
**owner** (everything, including managing admins and changing a workspace's storage limit) or a
**viewer** (reads the console).

- **The first owner:** sign up in the console with `DOTRIX_ADMIN_BOOTSTRAP_TOKEN` (the form asks for it;
  without the variable, sign-up stays closed). Or create one from the server:
  `docker compose exec api python -m dotrix_backend.admin_cli create --email … --name …`. Either way,
  remove the bootstrap token afterwards.
- **More admins:** an owner invites them from the console's Admins page. The invite is emailed when
  `DOTRIX_ADMIN_URL` is the console's address; otherwise the console shows the link to pass on. Owners
  also change roles, disable or remove an admin, and revoke invites. The last active owner can't be removed.
- **Two-factor sign-in:** with `DOTRIX_ENCRYPTION_KEY` set, every admin sets up an authenticator app at
  their next sign-in and gets ten single-use recovery codes. Without the key, the console uses a password
  alone.
- **Locked out:** an owner resets another admin's two-factor from the Admins page. From the server:
  `admin_cli reset-two-factor --email …` (a lost device) or `admin_cli reset-password --email …` (a
  forgotten password; it also signs that admin out everywhere). `admin_cli list` shows every admin. The
  password is prompted for, or read from `DOTRIX_ADMIN_PASSWORD`, never typed on the command line.
- **What admins did:** the console's Admin activity page (owners only) lists sign-ins, failed sign-ins, and
  every change to an admin account or a storage limit, for 400 days.

## Alerts

The worker checks the deployment's health every five minutes (`DOTRIX_ALERT_INTERVAL_MINUTES`) and emails the
operators when something needs attention and again when it clears. Set `DOTRIX_ALERT_EMAILS` to a comma-separated
list; empty, the admin console's active owners are emailed. A condition is emailed once it holds on two checks in
a row, and only once until it clears. The conditions, which the Overview also lists:

- Redis, file storage, or another dependency is down.
- No worker has checked in recently.
- A run's lease lapsed more than 10 minutes ago and the sweep hasn't recovered it.
- The run queue's oldest dispatch has waited more than 10 minutes.
- Coding turns are waiting to be recovered.
- At least 10 runs finished in 24 hours and more than half failed.
- Notification emails have been unsent for over an hour.

The emails give counts only, never a workspace's name or what people wrote.

## Storage limit per workspace

`DOTRIX_WORKSPACE_STORAGE_MB` (default `1024`, i.e. 1 GB; `0` is unlimited) caps what one workspace
stores in uploads: document originals and task attachments. Knowledge text, coding screenshots,
saved sessions and profile photos aren't counted. An upload that would pass the limit is refused
(nothing is deleted; reading, downloading and deleting still work). The admin console's Workspaces
page shows each workspace's use and sets its own limit. Before the first deploy with the default,
check that no existing workspace is already over it:

```sql
select workspace_id, sum(size) as bytes from (
  select workspace_id, size from documents union all select workspace_id, size from issue_attachments
) u group by workspace_id order by bytes desc limit 10;
```

## What survives a restart

Runs execute in the `worker`, never in the API, so redeploying either loses nothing that
matters:
- **Chat runs** hold a lease the worker renews (`DOTRIX_AGENT_LEASE_SECONDS`, 90 by default).
  When a worker stops, the next one picks the run up from its last checkpoint within about a
  minute and a half. A resumed run asks for approval before any change, so nothing goes through
  twice. After three tries the run shows Continue to whoever asked.
- **Coding runs** hold a lease too (`DOTRIX_CODING_LEASE_SECONDS`). One whose worker stopped is
  settled from what GitHub shows: its PR is adopted when the push landed, the turn runs again
  when nothing was published, and anything unclear waits for Recover in Codes.
- **What a run did** is kept in Postgres as it happens, so a reload, a redeploy of the API, or
  Redis restarting doesn't lose a reply mid-way.

Redis is still needed (the queue, live streams, rate limits); its data can be lost without
losing runs.

## Coding sandboxes on Docker Cloud

With `DOTRIX_CODING_SANDBOX=docker-cloud`, Kai's turns run in Docker Cloud sandboxes (the Docker
Agentic Platform) instead of on this VPS. Each turn gets a microVM of its own; the API, worker,
Postgres and Redis stay here. Docker enforces the network policy (only the model API of the turn's
engine and the hosts in the session's network policy are reachable). The worker still clones and pushes, so no
GitHub token ever reaches a sandbox.

1. **Subscribe** to the Docker Agentic Platform with the Docker account the sandboxes bill to.
2. **A personal access token** for that account with **Allow Cloud Sandboxes access** (`sandbox:use`).
   Put the Docker ID in `DOTRIX_DOCKER_CLOUD_ID` and the token in `DOTRIX_DOCKER_CLOUD_PAT` (Dokploy's
   Environment tab, as a secret).
3. **Publish the coding image** to a registry Docker can pull from. In GitHub: the repository variable
   `CODING_IMAGE` (e.g. `docker.io/acme/dotrix-coding`) and the secrets `DOCKERHUB_USERNAME` and
   `DOCKERHUB_TOKEN` in the `coding-image` environment. Run `.github/workflows/coding-image.yml`
   manually and select publication explicitly. Set `DOTRIX_CODING_IMAGE` to the resulting immutable
   build tag, e.g. `docker.io/acme/dotrix-coding:sha-<12-character-commit>`.
4. **Size:** `DOTRIX_CODING_CPUS` picks the sandbox size (Docker pairs 2 GiB of memory with each CPU:
   1, 2, 4, 8 or 16 CPUs).

The VPS then needs no room for sandboxes: 2 vCPUs and 4 GB run the rest. An account runs 10
sandboxes at once by default; `DOTRIX_CODING_MAX_RUNS` (per worker) stays below that. Docker labels
the API experimental.

**The key stays out of the sandbox.** Each person's model key is stored as a Docker secret for the
session; the sandbox holds a placeholder and Docker writes the real key only into requests to the
model API (`DOTRIX_DOCKER_CLOUD_KEY_INJECTION`, on by default).

**Sessions sleep between turns.** After a turn (and the warm idle time) a session's sandbox is
stopped, keeping its files and installed dependencies, and the next turn wakes it. A sleeping
sandbox is deleted after `DOTRIX_CODING_SLEEP_DAYS` (7); straight away when its session is closed or
deleted, or when someone deletes it ("Delete sandbox" in the session's menu); and the workspace's
oldest when more than `DOTRIX_CODING_SLEEP_MAX` (5) are asleep. The worker sweeps every 10
minutes, and also deletes stopped dotrix sandboxes and secrets nothing refers to (a crash's). An
account stores 50 sandboxes by default, sleeping ones included. A sandbox whose worker crashed stops
itself after the turn time plus the idle time (and 10 minutes), so it stops billing.

**Network.** Owners and admins set each project's network policy (package registries or other
hosts) in Settings → Environments, optionally within a workspace limit. Those apply only
to Docker Cloud sandboxes, because there the key stays out; the other sandbox kinds refuse a turn
while any are set.

Not yet checked against a real account (the client is tested against a fake of the documented API,
`tests/unit/test_docker_cloud.py`): whether Docker pulls a private image without extra setup, and how
long a sandbox takes to start.

## No coding sandboxes on the VPS

Staging and production run Kai's turns on Docker Cloud only. The Docker sandbox that ran containers on the VPS
was removed (2026-11-28); development uses OpenShell (`infra/coding/README.md`). The worker needs no Docker access,
so the compose file has no socket proxy. Every run uses only the requester's own key, from Account → Your models;
there are no workspace or server keys.

## Outbound access

The API and the worker sit on Docker's default network, so they reach the internet without any
setup. If you put a firewall or an egress proxy in front of the VPS, allow HTTPS (443) to:

| Host | What for |
| --- | --- |
| `api.anthropic.com`, `api.openai.com`, `generativelanguage.googleapis.com`, `api.x.ai`, `api.deepseek.com`, `api.mistral.ai`, `api.groq.com`, `openrouter.ai`, `integrate.api.nvidia.com` | People's model keys: chat, specialists, coding (only the providers people connect) |
| `github.com`, `api.github.com` | Sign-in, the GitHub App, checkouts, pushes and PRs |
| `connect.docker.com`, `hub.docker.com`, and each sandbox's endpoint host | Docker Cloud sandboxes (`docker-cloud`): the Sandboxes API, signing in, and a sandbox's files and commands |
| `api.osv.dev` | `dependency_advisories`: known vulnerabilities in a repository's dependencies. Without it the tool says OSV can't be reached; nothing else breaks |
| `api.sendlyai.com` | Email |
| `your private SearXNG service`, and the pages research reads | Web research (optional) |

If the API and worker reach the internet only through a proxy (`HTTPS_PROXY`, `NO_PROXY`), embedded `libfx` Project Chat follows it: Dotrix starts that Node chat host with `NODE_USE_ENV_PROXY=1`, since Node's own `fetch` ignores those variables otherwise (requires Node 22.21 or newer in the backend image). Note that the default one-agent `fx acp` runtime spawns the `fx` binary directly with a restricted environment (`packages/engine/src/dotrix_engine/runtimes/fx_acp.py`) that does not pass `HTTPS_PROXY`, `NO_PROXY`, or `NODE_USE_ENV_PROXY`; operators whose VPS requires an HTTP egress proxy for model providers should set `DOTRIX_ONE_AGENT_ACP=false` to use embedded `libfx` until proxy passthrough is supported for `fx acp`.

Building the coding image (the `coding-image` workflow, not this VPS) needs Docker Hub, `registry.npmjs.org`,
`npm.pkg.github.com` (Kai's fx command, with `KAI_PACKAGES_TOKEN`), Debian's package mirrors and Playwright's browser download.

To check OSV from the worker:

```bash
docker compose exec worker python -c "import httpx; print(httpx.post('https://api.osv.dev/v1/querybatch', json={'queries': []}, timeout=10).status_code)"
```

`200` means the tool can check dependencies.

## Isolation requirements and host verification

- **Docker Cloud is the isolation.** Each turn runs in a microVM of Docker's, under Docker's network policy;
  the model key stays outside it. Keep coding `off` until the account, token and image are ready.
- **Finite capacity:** `DOTRIX_CODING_MAX_RUNS` must be positive when deployed coding is enabled.
  This limits active turns per worker process, not across workers or per workspace. Sleeping
  sandboxes count toward the account's limit; `DOTRIX_CODING_SLEEP_MAX` caps them per workspace.
  Distributed workspace limits are still pending.
- **Snapshots:** take one before upgrading; back up the `pgdata` and `storagedata` volumes.

Before enabling coding, run an explicitly authorised turn through the deployed worker on a disposable
repository and record its checks, PR, and the hosts Docker's policy log shows it blocked. Configuration and unit
tests (`tests/unit/test_docker_cloud.py`, against a fake of the documented API) do not verify Docker's real service.



### Included web search

The Compose stack includes SearXNG with JSON enabled and a pinned image. Set
`SEARXNG_SECRET` in Dokploy before redeploying (`openssl rand -hex 32`). Both API
and worker use `http://searxng:8080` and wait for its health check. Keep this service
private: assign no public domain or host port. SearXNG needs outbound HTTPS to its
upstream search engines. No search-provider API key is required. See
[coding environments and search](../../../docs/cloud-environments.md) for native setup,
validation and TLS-proxy guidance.
