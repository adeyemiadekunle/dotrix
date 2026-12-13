"""OpenShell sandbox provider and network policy builder."""
from __future__ import annotations

import asyncio
import copy
import dataclasses
import json
import logging
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any

from dotrix_execution.engines import CodingTool

from .base import (
    CLI_TIMEOUT,
    EXEC_TIMED_OUT,
    REPO_DIR,
    ExecResult,
    HostSecret,
    LineHandler,
    SandboxError,
    SandboxSession,
    interruptible,
    run_process,
)
from .local import remove_tree

logger = logging.getLogger(__name__)

def openshell_endpoint(entry: str) -> dict:
    """One network policy entry (`host`, `*.domain`, either with `:port`; network_policy.py) as an OpenShell endpoint:
    TLS relayed as it is (`tls: skip`), so the sandbox's own client checks the certificate and nothing is inspected.
    `*.domain` means every host under the domain here, so it becomes OpenShell's `**.domain` (`*.` is one label)."""
    from dotrix_engine.network_policy import parse_entry

    parsed = parse_entry(entry)
    return {"host": f"**.{parsed.host}" if parsed.subdomains else parsed.host, "port": parsed.port, "tls": "skip"}


def sandbox_policy(allow: list[str] | tuple = (), secret_hosts: list[str] | tuple = ()) -> dict:
    """The run's OpenShell policy: the workdir (with the repo) writable, the system read-only, /tmp for scratch, and
    a network closed but for the hosts in the session's network policy (`allow`), for any program in the sandbox.
    The model provider attached to the sandbox adds its endpoints (api.anthropic.com for Claude Code, api.openai.com
    for Codex), for the tool's binaries only; the sandbox holds only a placeholder for the key, so no listed host can
    receive it. Nothing reaches GitHub: the worker pushes."""
    network: dict = {}
    # A host with a secret (`secret_hosts`) isn't relayed: its provider adds it with OpenShell's inspecting proxy,
    # which puts the secret in its requests (an endpoint can't be both).
    relayed = [entry for entry in allow if entry not in set(secret_hosts)]
    if relayed:
        network["project_hosts"] = {
            "endpoints": [openshell_endpoint(entry) for entry in relayed],
            "binaries": [{"path": "/**"}],
        }
    return {
        "version": 1,
        "filesystem_policy": {
            "include_workdir": True,
            "read_only": ["/usr", "/lib", "/lib64", "/bin", "/sbin", "/etc", "/opt", "/dev/urandom"],
            "read_write": ["/tmp", "/dev/null"],
        },
        "landlock": {"compatibility": "hard_requirement"},
        "process": {"run_as_user": "sandbox", "run_as_group": "sandbox"},
        "network_policies": network,
    }



class OpenShellSession:
    def __init__(self, sandbox: OpenShellSandbox, name: str, provider: str, scratch: Path) -> None:
        self.sandbox, self.name, self.provider, self.scratch = sandbox, name, provider, scratch
        self.secret_providers: list[str] = []  # one per host secret, each from a profile of its own
        self.profiles: list[str] = []
        self.provider_of: dict[str, str] = {}  # a host secret's variable -> its provider

    async def drop_secrets(self, names: list[str]) -> None:
        """Remove host secrets (setup-only ones, before Kai runs): each provider detached from the sandbox, then
        deleted with its profile. Raises SandboxError when one can't be detached."""
        for name in names:
            provider = self.provider_of.pop(name, None)
            if provider is None:
                continue
            await self.sandbox.cli("sandbox", "provider", "detach", self.name, provider)
            for args in (["provider", "delete", provider], ["provider", "profile", "delete", provider]):
                try:
                    await self.sandbox.cli(*args)
                except SandboxError as exc:
                    logger.warning("openshell %s %s: %s", args[0], args[1], exc)
            self.secret_providers = [p for p in self.secret_providers if p != provider]
            self.profiles = [p for p in self.profiles if p != provider]

    async def exec(
        self, argv: list[str], *, stdin: bytes | None = None, on_line: LineHandler | None = None,
        timeout: float, cancel: asyncio.Event | None = None,
    ) -> ExecResult:
        return await interruptible(self._exec, argv, stdin=stdin, on_line=on_line, timeout=timeout, cancel=cancel)

    async def _exec(
        self, argv: list[str], *, stdin: bytes | None = None, on_line: LineHandler | None = None,
        timeout: float, cancel: asyncio.Event | None = None,
    ) -> ExecResult:
        cli = [
            self.sandbox.bin, "sandbox", "exec", "-n", self.name, "--workdir", REPO_DIR, "--no-tty",
            "--no-login-shell", "--timeout", str(int(timeout)), "--", *argv,
        ]
        result = await run_process(cli, env=self.sandbox.cli_env(), stdin=stdin, on_line=on_line,
                                   timeout=timeout + 30, cancel=cancel)
        if result.code == EXEC_TIMED_OUT:  # OpenShell's own `--timeout` ended it
            return dataclasses.replace(result, timed_out=True)
        return result

    async def close(self) -> None:
        steps = [["sandbox", "delete", self.name],
                 *( [["provider", "delete", self.provider]] if self.provider else [] ),
                 *[["provider", "delete", p] for p in self.secret_providers],
                 *[["provider", "profile", "delete", p] for p in self.profiles]]
        for args in steps:
            try:
                await self.sandbox.cli(*args)
            except SandboxError as exc:
                logger.warning("openshell %s %s: %s", args[0], args[1], exc)
        remove_tree(self.scratch)


class OpenShellSandbox:
    kind = "openshell"
    drops_secrets = True  # setup-only host secrets can be detached before Kai runs (OpenShellSession.drop_secrets)

    def __init__(self, settings: Any) -> None:
        self.bin = settings.openshell_bin
        self.image = settings.coding_image

    async def pin_image(self, reference: str) -> OpenShellSandbox:
        """This sandbox, creating from `reference`: an operator-approved image pinned by digest (environments.py) is
        already immutable, so it's used as it is. The platform image (a tag) is used as configured."""

        pinned = copy.copy(self)
        pinned.image = reference
        return pinned

    def cli_env(self, **extra: str) -> dict[str, str]:
        """The CLI finds its gateway in the worker's config; nothing else of ours reaches it."""
        keep = ("PATH", "HOME", "XDG_CONFIG_HOME", "OPENSHELL_GATEWAY", "OPENSHELL_CONFIG_DIR", "LANG", "TZ")
        return {**{k: v for k, v in os.environ.items() if k in keep or k.startswith("OPENSHELL_")}, **extra}

    async def cli(self, *args: str, env: dict[str, str] | None = None) -> str:
        result = await run_process([self.bin, *args], env=env or self.cli_env(), timeout=CLI_TIMEOUT)
        if result.timed_out:
            raise SandboxError(f"openshell {args[0]} {args[1]} took too long")
        if result.code != 0:
            lines = result.stderr.strip().splitlines()
            raise SandboxError(f"openshell {args[0]} {args[1]} failed: {lines[-1][:300] if lines else result.code}")
        return result.stdout

    async def open(
        self, run_id: uuid.UUID, source: Path, tool: CodingTool, model_key: str, *, allow: list[str] | tuple = (),
        secrets: list[HostSecret] | tuple = (),
    ) -> SandboxSession:
        # OpenShell names are at most 19 characters; a UUIDv7's last 16 hex digits are its random part.
        name = f"pm-{run_id.hex[-16:]}"
        has_llm_provider = bool(model_key and getattr(tool, "key_env", ""))
        provider = name if has_llm_provider else ""
        scratch = Path(tempfile.mkdtemp(prefix="dotrix-openshell-"))
        session = OpenShellSession(self, name, provider, scratch)
        try:
            attach: list[str] = []
            if has_llm_provider:
                # The key goes to the CLI by environment (`--credential NAME` reads it), never argv.
                await self.cli("provider", "create", "--name", provider, "--type", tool.provider_type,
                               "--credential", tool.key_env, env=self.cli_env(**{tool.key_env: model_key}))
                attach = ["--provider", provider]
            for index, secret in enumerate(secrets, 1):
                attach += ["--provider", await self._secret_provider(session, run_id, index, secret)]
            policy = scratch / "policy.yaml"
            policy.write_text(json.dumps(sandbox_policy(allow, [s.entry for s in secrets]), indent=2))  # JSON is YAML
            await self.cli("sandbox", "create", "--name", name, "--from", self.image, "--policy", str(policy),
                           *attach, "--label", f"dotrix-run={run_id}", "--detach",
                           "--", "sleep", "infinity")
            await self.cli("sandbox", "upload", name, str(source), str(Path(REPO_DIR).parent), "--no-git-ignore")
        except BaseException:
            await session.close()
            raise
        return session


    async def _secret_provider(self, session: OpenShellSession, run_id: uuid.UUID, index: int,
                               secret: HostSecret) -> str:
        """A provider holding one host secret, from a profile made for this turn (`secret_profile`); both are deleted
        with the sandbox. The value goes to the CLI by environment, never argv or a file."""
        name = f"ps-{run_id.hex[-13:]}-{index}"  # at most 19 characters, as OpenShell needs
        path = session.scratch / f"{name}.yaml"
        path.write_text(json.dumps(secret_profile(name, secret), indent=2))
        await self.cli("provider", "profile", "import", "-f", str(path))
        session.profiles.append(name)
        await self.cli("provider", "create", "--name", name, "--type", name, "--credential", secret.name,
                       env=self.cli_env(**{secret.name: secret.value}))
        session.secret_providers.append(name)
        session.provider_of[secret.name] = name
        return name


def secret_profile(profile_id: str, secret: HostSecret) -> dict:
    """An OpenShell provider profile for one host secret: its variable, the header OpenShell's proxy writes it into,
    and its one host, inspected (`protocol: rest`) so the proxy can put it there, for any program in the sandbox.
    The program sends the placeholder with the prefix itself (`Authorization: Bearer $NPM_TOKEN`)."""
    bearer = secret.header.lower() == "authorization" and secret.prefix == "Bearer "
    credential: dict = {"name": "value", "description": f"Host secret {secret.name}", "env_vars": [secret.name],
                        "required": True, "auth_style": "bearer" if bearer else "header"}
    if not bearer:
        credential["header_name"] = secret.header
    return {
        "id": profile_id, "display_name": f"dotrix secret {secret.name}", "description": "A dotrix host secret",
        "category": "agent", "inference_capable": False, "credentials": [credential],
        "discovery": {"credentials": ["value"]},
        "endpoints": [{"host": secret.host, "port": secret.port, "protocol": "rest", "access": "read-write",
                       "enforcement": "enforce"}],
        "binaries": ["/**"],
    }

