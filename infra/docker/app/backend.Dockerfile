# syntax=docker/dockerfile:1
# The API, the worker, and migrations: one image, three commands (infra/deployment/dokploy/docker-compose.dokploy.yml).
#
#   docker build -f infra/docker/app/backend.Dockerfile -t dotrix-backend .
#
# The worker codes in Docker Cloud sandboxes over Docker's HTTP API, so the image carries git (for checkouts) but no
# Docker CLI. uv's download cache is a build cache mount, never a layer: it was half a gigabyte of the image.
#
# Chat's fx host installs the Kai runtime (@kunemi-group/kai) from GitHub Packages, which needs a token with
# read:packages, passed as a build secret so it stays out of the image's layers:
#
#   docker build -f infra/docker/app/backend.Dockerfile --secret id=kai_packages_token,env=KAI_PACKAGES_TOKEN -t dotrix-backend .
FROM node:22-bookworm-slim AS fx-host
WORKDIR /fx
COPY packages/engine/src/dotrix_engine/runtimes/fx_host/package.json packages/engine/src/dotrix_engine/runtimes/fx_host/package-lock.json packages/engine/src/dotrix_engine/runtimes/fx_host/.npmrc ./
RUN --mount=type=secret,id=kai_packages_token,required=true \
  NODE_AUTH_TOKEN="$(cat /run/secrets/kai_packages_token)" npm ci --omit=dev

FROM node:22-bookworm-slim AS fx-cli
ARG KAI_CLI_VERSION=0.0.19-kai.1
ARG KAI_CLI_SHA256_X64=e10d004ac4e4653dadd04265571ac8bf46d0ef7b50cb6c6bd53fd283a8c88672
ARG KAI_CLI_SHA256_ARM64=e57cccacbfef2e195bb17ab7e58d31ef7c9fd05f2512a6adb913581e94c684a6
RUN --mount=type=secret,id=kai_packages_token,required=true set -eu; \
  case "$(uname -m)" in x86_64) cpu=x64; sum="$KAI_CLI_SHA256_X64" ;; aarch64|arm64) cpu=arm64; sum="$KAI_CLI_SHA256_ARM64" ;; *) echo "fx: unsupported $(uname -m)"; exit 1 ;; esac; \
  work=$(mktemp -d) && cd "$work"; \
  printf '@kunemi-group:registry=https://npm.pkg.github.com\n//npm.pkg.github.com/:_authToken=${NODE_AUTH_TOKEN}\n' > .npmrc; \
  NODE_AUTH_TOKEN="$(cat /run/secrets/kai_packages_token)" npm pack "@kunemi-group/kai-cli-linux-${cpu}@${KAI_CLI_VERSION}" --userconfig .npmrc --ignore-scripts --silent > archive; \
  tar -xzf "$(cat archive)"; \
  echo "${sum}  package/bin/fx" | sha256sum -c -; \
  install -m 0755 package/bin/fx /usr/local/bin/fx; \
  mkdir -p /usr/local/share/doc/kai-cli && cp package/LICENSE package/THIRD_PARTY_NOTICES.md /usr/local/share/doc/kai-cli/; \
  cd / && rm -rf "$work"

FROM python:3.13-slim-bookworm AS fx-upstream-candidate
COPY apps/cli/scripts/resolve_upstream_fx.py packages/engine/src/dotrix_engine/runtimes/upstream-fx.json /fx/
RUN python /fx/resolve_upstream_fx.py --cache /tmp/fx-cache --out /opt/kunl/fx-upstream

FROM python:3.13-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /uvx /bin/
COPY --from=fx-host /usr/local/bin/node /usr/local/bin/node
COPY --from=fx-cli /usr/local/bin/fx /usr/local/bin/fx
COPY --from=fx-cli /usr/local/share/doc/kai-cli /usr/local/share/doc/kai-cli
COPY --from=fx-upstream-candidate /opt/kunl/fx-upstream /opt/kunl/fx-upstream
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
  && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1
WORKDIR /app

# The workspace's manifests first, so dependencies are cached until the lockfile changes.
COPY pyproject.toml uv.lock ./
COPY packages/engine/pyproject.toml packages/engine/
COPY packages/execution/pyproject.toml packages/execution/
COPY apps/cli/pyproject.toml apps/cli/
COPY apps/backend/pyproject.toml apps/backend/
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-workspace --package dotrix-backend

COPY packages/engine packages/engine
COPY --from=fx-host /fx/node_modules packages/engine/src/dotrix_engine/runtimes/fx_host/node_modules
COPY packages/execution packages/execution
COPY apps/backend apps/backend
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --package dotrix-backend

ENV PATH=/app/.venv/bin:$PATH
RUN useradd --uid 10001 --create-home dotrix \
  && mkdir -p /data/code && chown dotrix:dotrix /data/code && chmod 700 /data/code
USER dotrix
EXPOSE 8000
CMD ["python", "-m", "dotrix_backend.serve", "--host", "0.0.0.0", "--port", "8000"]
