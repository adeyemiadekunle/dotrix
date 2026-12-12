# syntax=docker/dockerfile:1
# The image coding runs use in OpenShell (DOTRIX_CODING_IMAGE): Kai runtime (fx), git, ripgrep,
# Playwright MCP browser, and common toolchains so Kai can run a project's tests.
#
#   docker build --secret id=kai_packages_token,env=KAI_PACKAGES_TOKEN -t dotrix-coding:latest -f infra/coding/Dockerfile .
#
# No credentials are baked in: the model key is attached per run as an OpenShell provider, and
# the agent never gets a GitHub token (the worker clones and pushes outside the sandbox).
# The full Debian image already has git, curl, Python 3, and a C toolchain.
FROM python:3.13-slim-bookworm AS fx-upstream-candidate
COPY apps/cli/scripts/resolve_upstream_fx.py packages/engine/src/dotrix_engine/runtimes/upstream-fx.json /fx/
RUN python /fx/resolve_upstream_fx.py --cache /tmp/fx-cache --out /opt/kunl/fx-upstream

FROM node:22-bookworm
COPY --from=fx-upstream-candidate /opt/kunl/fx-upstream /opt/kunl/fx-upstream

RUN apt-get update && apt-get install -y --no-install-recommends ripgrep && rm -rf /var/lib/apt/lists/* && rg --version

# fx (DOTRIX_CODING_FX=true): Kai on an OpenAI-compatible provider, driven over ACP by fx-acp.mjs. It is the
# Kai runtime's fx command (adeyemiadekunle/kai-runtime, fx 0.0.19 from 0.0.19-kai.1, with `project_config` and
# `max_subagents`, worker profiles listed over ACP with `max_steps` and `max_tokens`, kept commands named over ACP
# and listed by `fx/shells`, OpenShell SSL_CERT_FILE support, crash-safe turn resume, and reporting its whole release
# as fx --version), published to GitHub Packages as @kunemi-group/kai-cli-linux-<cpu>,
# and pinned by version and by its binary's SHA-256 (the package's fx.sha256). The install needs a GitHub token
# with read:packages as the build secret kai_packages_token; it never reaches the image or the sandbox:
#
#   docker build --secret id=kai_packages_token,env=KAI_PACKAGES_TOKEN -t dotrix-coding:latest -f infra/coding/Dockerfile .
#
# Its profiles are dotrix-fx-*.yaml. Needs npm.pkg.github.com reachable where the image is built, never in the sandbox.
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
  cd / && rm -rf "$work"; \
  fx --version
COPY infra/coding/fx-acp.mjs infra/coding/fx-host.mjs infra/coding/mcp-check.mjs \
     infra/coding/agent-browser-mcp.mjs infra/coding/research-mcp.mjs /opt/dotrix/

# A browser for the agent (the platform passes it as an MCP server, `playwright-mcp`): Playwright's
# Chromium, headless, in a shared folder the unprivileged user can run. It opens the app the agent
# serves on localhost inside the sandbox; the sandbox's network rules still apply to everything else.
ARG PLAYWRIGHT_MCP_VERSION=0.0.85
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
RUN npm install -g @playwright/mcp@${PLAYWRIGHT_MCP_VERSION} \
  && cd "$(npm root -g)/@playwright/mcp" && npx --no-install playwright install --with-deps chromium \
  && chmod -R a+rX /opt/ms-playwright && playwright-mcp --version

# OpenShell drops the agent to this user (policy: run_as_user/run_as_group "sandbox").
RUN groupadd --gid 1500 sandbox && useradd --uid 1500 --gid sandbox --home-dir /sandbox --create-home sandbox
WORKDIR /sandbox
USER sandbox

# The sandbox supervisor replaces CMD; coding runs start `sleep infinity` and exec the agent.
CMD ["sleep", "infinity"]
