"""Kai Runtime `fx acp` host for unified Project Chat with server-authorized HTTP MCP tools."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import io
import json
import os
import secrets
import shutil
import signal
import tarfile
import tempfile
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from .contracts import (
    AgentRuntimeConfig,
    EventHandler,
    RuntimeCapabilities,
    RuntimeEvent,
    RuntimeHandoff,
    RuntimeTool,
    RuntimeToolContext,
    RuntimeToolError,
    TurnResult,
    validate_correlation_id,
)

_TOOL_ERROR_CHARS = 1_000
_MAX_BUNDLE_BYTES = 8 * 1024 * 1024
_FORBIDDEN_NATIVE_TOOLS = (
    "bash",
    "shell",
    "edit",
    "write",
    "read",
    "glob",
    "grep",
    "web_search",
    "fetch",
)


def _said(message: str) -> str:
    flat = " ".join(message.split()) or "Tool failed."
    return flat if len(flat) <= _TOOL_ERROR_CHARS else flat[: _TOOL_ERROR_CHARS - 1] + "…"


def acp_profile_digest(instructions: str) -> str:
    """SHA-256 digest pinning the system instructions for an ACP session."""
    return hashlib.sha256(instructions.encode("utf-8")).hexdigest()


_EPHEMERAL_CACHE = {"type": "ephemeral"}


def _count_cache_breakpoints(payload: dict[str, Any]) -> int:
    count = 0
    system = payload.get("system")
    if isinstance(system, list):
        count += sum(1 for item in system if isinstance(item, dict) and "cache_control" in item)
    tools = payload.get("tools")
    if isinstance(tools, list):
        count += sum(1 for item in tools if isinstance(item, dict) and "cache_control" in item)
    messages = payload.get("messages")
    if isinstance(messages, list):
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if isinstance(content, list):
                count += sum(1 for block in content if isinstance(block, dict) and "cache_control" in block)
    return count


def inject_anthropic_cache_control(payload: dict[str, Any]) -> dict[str, Any]:
    """Attach up to 3 Anthropic ephemeral prompt-cache breakpoints (system, tools, prior history)."""
    remaining = 4 - _count_cache_breakpoints(payload)
    if remaining <= 0:
        return payload

    out = dict(payload)

    # 1. Cache the static system prompt.
    system = out.get("system")
    if remaining > 0:
        if isinstance(system, str) and system.strip():
            out["system"] = [{"type": "text", "text": system, "cache_control": dict(_EPHEMERAL_CACHE)}]
            remaining -= 1
        elif isinstance(system, list) and system and isinstance(system[-1], dict) and "cache_control" not in system[-1]:
            out["system"] = [*system[:-1], {**system[-1], "cache_control": dict(_EPHEMERAL_CACHE)}]
            remaining -= 1

    # 2. Cache the MCP tool definitions (often 10k-15k tokens).
    tools = out.get("tools")
    if remaining > 0 and isinstance(tools, list) and tools and isinstance(tools[-1], dict) and "cache_control" not in tools[-1]:
        out["tools"] = [*tools[:-1], {**tools[-1], "cache_control": dict(_EPHEMERAL_CACHE)}]
        remaining -= 1

    # 3. Cache prior multi-turn conversation history up to the penultimate message.
    messages = out.get("messages")
    if remaining > 0 and isinstance(messages, list) and len(messages) >= 2:
        prev = messages[-2]
        if isinstance(prev, dict):
            content = prev.get("content")
            updated_prev: dict[str, Any] | None = None
            if isinstance(content, str) and content.strip():
                updated_prev = {
                    **prev,
                    "content": [{"type": "text", "text": content, "cache_control": dict(_EPHEMERAL_CACHE)}],
                }
            elif isinstance(content, list) and content:
                for idx in range(len(content) - 1, -1, -1):
                    block = content[idx]
                    if (
                        isinstance(block, dict)
                        and block.get("type") in ("text", "tool_use", "tool_result")
                        and "cache_control" not in block
                    ):
                        new_content = list(content)
                        new_content[idx] = {**block, "cache_control": dict(_EPHEMERAL_CACHE)}
                        updated_prev = {**prev, "content": new_content}
                        break
            if updated_prev is not None:
                out["messages"] = [*messages[:-2], updated_prev, messages[-1]]
                remaining -= 1

    return out


@dataclass
class _ProxyRoute:
    upstream: str
    api_key: str
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


class _AnthropicCacheProxy:
    """Process-wide loopback proxy on a stable port that injects Anthropic prompt-cache breakpoints."""

    _shared: _AnthropicCacheProxy | None = None
    _lock: asyncio.Lock | None = None

    def __init__(self) -> None:
        self._routes: dict[str, _ProxyRoute] = {}
        self._server: asyncio.AbstractServer | None = None
        self._client: httpx.AsyncClient | None = None
        self._port = 0

    @classmethod
    async def shared(cls) -> _AnthropicCacheProxy:
        if cls._lock is None:
            cls._lock = asyncio.Lock()
        async with cls._lock:
            if cls._shared is None or cls._shared._server is None:
                proxy = cls()
                await proxy.start()
                cls._shared = proxy
            return cls._shared

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._port}/v1"

    def register(self, *, upstream_base_url: str, api_key: str) -> str:
        token = secrets.token_urlsafe(24)
        self._routes[token] = _ProxyRoute(upstream=upstream_base_url.rstrip("/"), api_key=api_key)
        return token

    def unregister(self, token: str) -> None:
        self._routes.pop(token, None)

    def reset_turn_usage(self, token: str) -> None:
        route = self._routes.get(token)
        if route is not None:
            route.cache_read_tokens = 0
            route.cache_write_tokens = 0

    def turn_usage(self, token: str) -> tuple[int, int]:
        route = self._routes.get(token)
        if route is None:
            return (0, 0)
        return (route.cache_read_tokens, route.cache_write_tokens)

    async def start(self) -> None:
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=15.0, read=None, write=60.0, pool=15.0),
            follow_redirects=False,
        )
        preferred = int(os.environ.get("DOTRIX_ANTHROPIC_CACHE_PROXY_PORT", "18491"))
        try:
            self._server = await asyncio.start_server(self._handle, host="127.0.0.1", port=preferred)
        except OSError:
            self._server = await asyncio.start_server(self._handle, host="127.0.0.1", port=0)
        sock = self._server.sockets[0]
        self._port = int(sock.getsockname()[1])

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @staticmethod
    def _extract_cache_usage(data: dict[str, Any]) -> tuple[int, int]:
        usage = data.get("usage")
        if not isinstance(usage, dict) and isinstance(data.get("message"), dict):
            usage = data["message"].get("usage")
        if not isinstance(usage, dict):
            return (0, 0)
        read_tok = usage.get("cache_read_input_tokens")
        write_tok = usage.get("cache_creation_input_tokens")
        return (
            read_tok if isinstance(read_tok, int) and read_tok > 0 else 0,
            write_tok if isinstance(write_tok, int) and write_tok > 0 else 0,
        )

    def _match_route(self, presented: str) -> _ProxyRoute | None:
        if not presented:
            return None
        for token, route in list(self._routes.items()):
            if hmac.compare_digest(presented, token):
                return route
        return None

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=15.0)
        except Exception:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()
            return
        try:
            head_text = raw_head.decode("iso-8859-1")
            lines = head_text.split("\r\n")
            parts = lines[0].split(" ", 2)
            if len(parts) < 2:
                await self._write_simple(writer, 400, b'{"error":{"message":"Bad request"}}')
                return
            method, target = parts[0].upper(), parts[1]
            headers: dict[str, str] = {}
            for line in lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            route = self._match_route(headers.get("x-api-key", ""))
            if route is None:
                await self._write_simple(writer, 401, b'{"error":{"message":"Unauthorized"}}')
                return

            body = b""
            if headers.get("transfer-encoding", "").lower() == "chunked":
                chunks: list[bytes] = []
                while True:
                    size_line = await reader.readline()
                    size = int(size_line.strip().split(b";", 1)[0], 16)
                    if size == 0:
                        await reader.readuntil(b"\r\n")
                        break
                    chunks.append(await reader.readexactly(size))
                    await reader.readexactly(2)
                body = b"".join(chunks)
            else:
                content_length = int(headers.get("content-length") or "0")
                if content_length > 0:
                    body = await reader.readexactly(content_length)

            # Rewrite /v1/... relative to upstream_base_url (which already ends in /v1).
            tail = target[3:] if target.startswith("/v1/") else ("" if target == "/v1" else target)
            upstream_url = f"{route.upstream}{tail}"

            if method == "POST" and tail.split("?", 1)[0].rstrip("/") == "/messages" and body:
                try:
                    parsed = json.loads(body.decode("utf-8"))
                    if isinstance(parsed, dict):
                        body = json.dumps(inject_anthropic_cache_control(parsed)).encode("utf-8")
                except Exception:
                    pass

            fwd_headers = {
                "x-api-key": route.api_key,
                "content-type": headers.get("content-type", "application/json"),
            }
            for passthrough in ("anthropic-version", "anthropic-beta", "accept", "user-agent"):
                if passthrough in headers:
                    fwd_headers[passthrough] = headers[passthrough]

            assert self._client is not None
            async with self._client.stream(method, upstream_url, headers=fwd_headers, content=body) as resp:
                resp_ct = resp.headers.get("content-type", "application/json")
                is_sse = "text/event-stream" in resp_ct.lower()
                status_head = (
                    f"HTTP/1.1 {resp.status_code} {resp.reason_phrase or 'OK'}\r\n"
                    f"Content-Type: {resp_ct}\r\n"
                    f"Transfer-Encoding: chunked\r\n"
                    f"Connection: close\r\n\r\n"
                ).encode("iso-8859-1")
                writer.write(status_head)
                await writer.drain()

                sse_buf = ""
                full_chunks: list[bytes] = []
                req_cache_read = 0
                req_cache_write = 0
                async for chunk in resp.aiter_bytes():
                    if not chunk:
                        continue
                    if is_sse:
                        sse_buf += chunk.decode("utf-8", errors="ignore")
                        while "\n" in sse_buf:
                            line, sse_buf = sse_buf.split("\n", 1)
                            stripped = line.strip()
                            if stripped.startswith("data:"):
                                raw_json = stripped[5:].strip()
                                if raw_json and raw_json != "[DONE]":
                                    with contextlib.suppress(Exception):
                                        evt = json.loads(raw_json)
                                        if isinstance(evt, dict):
                                            r_tok, w_tok = self._extract_cache_usage(evt)
                                            req_cache_read = max(req_cache_read, r_tok)
                                            req_cache_write = max(req_cache_write, w_tok)
                    elif len(full_chunks) < 64:
                        full_chunks.append(chunk)
                    writer.write(f"{len(chunk):x}\r\n".encode("ascii") + chunk + b"\r\n")
                    await writer.drain()

                if not is_sse and full_chunks:
                    with contextlib.suppress(Exception):
                        parsed_resp = json.loads(b"".join(full_chunks).decode("utf-8"))
                        if isinstance(parsed_resp, dict):
                            r_tok, w_tok = self._extract_cache_usage(parsed_resp)
                            req_cache_read = max(req_cache_read, r_tok)
                            req_cache_write = max(req_cache_write, w_tok)

                route.cache_read_tokens += req_cache_read
                route.cache_write_tokens += req_cache_write

                writer.write(b"0\r\n\r\n")
                await writer.drain()
        except Exception:
            with contextlib.suppress(Exception):
                await self._write_simple(writer, 502, b'{"error":{"message":"Upstream proxy error"}}')
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    @staticmethod
    async def _write_simple(writer: asyncio.StreamWriter, status: int, body: bytes) -> None:
        head = (
            f"HTTP/1.1 {status}\r\n"
            f"Content-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("iso-8859-1")
        writer.write(head + body)
        await writer.drain()


_UPSTREAM_MANIFEST = json.loads(Path(__file__).with_name("upstream-fx.json").read_text(encoding="utf-8"))
_UPSTREAM_RELEASE = _UPSTREAM_MANIFEST["version"]
_UPSTREAM_EXECUTABLES = frozenset(
    pin["executable_sha256"] for pin in _UPSTREAM_MANIFEST["artifacts"].values()
)


def _is_pinned_upstream(binary: str) -> bool:
    # Only an explicit operator path can opt this host into the upstream candidate.
    path = Path(binary)
    if not path.is_absolute() or not path.is_file():
        return False
    with path.open("rb") as executable:
        return hashlib.file_digest(executable, "sha256").hexdigest() in _UPSTREAM_EXECUTABLES


def select_hosted_fx_binary(
    *, existing_bundle: bytes | None, current_bin: str, upstream_bin: str, upstream_for_new: bool,
) -> str:
    """Use the saved executable family even when admission defaults change."""
    use_upstream = upstream_for_new
    if existing_bundle is not None:
        if len(existing_bundle) > _MAX_BUNDLE_BYTES:
            raise RuntimeError("ACP session bundle exceeds maximum size")
        try:
            with tarfile.open(fileobj=io.BytesIO(existing_bundle), mode="r:gz") as archive:
                entry = next((member for member in archive if member.name == "dotrix/session.json"), None)
                if entry is None or not entry.isfile() or not 0 < entry.size <= 16384:
                    raise ValueError("Invalid ACP session metadata")
                source = archive.extractfile(entry)
                if source is None:
                    raise ValueError("Missing ACP session metadata")
                with source:
                    metadata = json.load(source)
                release = metadata.get("upstreamRelease")
                if release is not None and release != _UPSTREAM_RELEASE:
                    raise ValueError("Unsupported ACP session release")
                use_upstream = release == _UPSTREAM_RELEASE
        except (AttributeError, ValueError, tarfile.TarError, OSError) as exc:
            raise RuntimeError("Could not identify the saved ACP runtime") from exc
    if not use_upstream:
        return current_bin
    # A previous explicit upstream path remains usable when rolling back admission.
    binary = current_bin if _is_pinned_upstream(current_bin) else upstream_bin
    if not _is_pinned_upstream(binary):
        raise RuntimeError("The pinned official fx executable is unavailable")
    return binary


GOOGLE_PROTOCOL = "google"
_PROTOCOLS = ("openai-chat-completions", "anthropic-messages", GOOGLE_PROTOCOL)


def acp_protocol_for(selected_model: str) -> tuple[str, str | None]:
    """The fx protocol and key header for a `provider:model` selection."""
    provider = selected_model.partition(":")[0]
    if provider == "anthropic":
        return "anthropic-messages", "x-api-key"
    if provider == "google_genai":
        # Official fx speaks Gemini natively with an API key; legacy binaries fall back in `create`.
        return GOOGLE_PROTOCOL, None
    return "openai-chat-completions", None


def build_acp_settings(
    *,
    base_url: str,
    key_env: str,
    model: str,
    protocol: str = "openai-chat-completions",
    key_header: str | None = None,
    efforts: dict[str, Any] | None = None,
    context_window: int = 128_000,
) -> dict[str, Any]:
    """Fail-closed `fx` settings.json: repository config disabled, native tools denied, single provider pinned."""
    if protocol not in _PROTOCOLS:
        raise ValueError(f"Unsupported fx ACP protocol: {protocol}")
    if key_header is not None and key_header != "x-api-key":
        raise ValueError(f"Unsupported fx ACP key header: {key_header}")

    permission: dict[str, str] = {"*": "deny"}
    for tool_name in _FORBIDDEN_NATIVE_TOOLS:
        permission[tool_name] = "deny"
    permission["subagent"] = "deny"
    permission.update(
        {
            "read_tool_result": "allow",
            "capability_search": "allow",
            "toolbox": "allow",
            "mcp_dotrix_*": "allow",
        }
    )

    common: dict[str, Any] = {
        "project_config": False,
        "auto_upgrade": False,
        "cache_warming": False,
        "session_titles": False,
        "sound": False,
        "context": False,
        "permission_mode": "ask",
        "permission": permission,
    }
    if protocol == GOOGLE_PROTOCOL:
        # Built-in Gemini provider: the key comes from GEMINI_API_KEY, never the keychain.
        return {"provider": "google", **common, "models": {"google": model}}

    model_meta: dict[str, Any] = {
        "context_window": context_window,
        "supports_tool_use": True,
    }
    if efforts:
        model_meta["reasoning_efforts"] = efforts

    provider: dict[str, Any] = {
        "protocol": protocol,
        "base_url": base_url,
        "model_metadata": {model: model_meta},
    }
    if key_header == "x-api-key":
        provider["auth"] = {"type": "none"}
        provider["headers"] = {"x-api-key": {"env": key_env}}
    else:
        provider["auth"] = {"type": "bearer", "env": key_env}

    return {
        "provider": "dotrix",
        **common,
        "providers": {"dotrix": provider},
        "models": {"dotrix": model},
    }


def _safe_extract_session_bundle(bundle: bytes, fx_home: Path) -> dict[str, Any]:
    """Safely extract only `dotrix/session.json` and `sessions/...` from a session tarball."""
    if len(bundle) > _MAX_BUNDLE_BYTES:
        raise RuntimeError("ACP session bundle exceeds maximum size")
    try:
        with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as archive:
            for member in archive.getmembers():
                rel = Path(member.name)
                if rel.is_absolute() or ".." in rel.parts:
                    raise RuntimeError("Unsafe path in ACP session bundle")
                if not member.isfile() and not member.isdir():
                    raise RuntimeError("Unsupported entry type in ACP session bundle")
                if member.issym() or member.islnk():
                    raise RuntimeError("Links are not allowed in ACP session bundle")
                top = rel.parts[0] if rel.parts else ""
                if top not in ("dotrix", "sessions"):
                    raise RuntimeError("Unexpected top-level path in ACP session bundle")
                dest = (fx_home / rel).resolve()
                if not dest.is_relative_to(fx_home.resolve()):
                    raise RuntimeError("Escaping path in ACP session bundle")
                if member.isdir():
                    dest.mkdir(parents=True, exist_ok=True, mode=0o700)
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    extracted = archive.extractfile(member)
                    if extracted is None:
                        continue
                    with extracted:
                        dest.write_bytes(extracted.read())
                    dest.chmod(0o600)
    except tarfile.TarError as exc:
        raise RuntimeError("Corrupt ACP session bundle") from exc

    session_file = fx_home / "dotrix" / "session.json"
    if not session_file.is_file():
        return {}
    try:
        data = json.loads(session_file.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError as exc:
        raise RuntimeError("Corrupt ACP session metadata") from exc


def _pack_session_bundle(fx_home: Path) -> bytes:
    """Archive only `dotrix/session.json` and `sessions/**` (never `settings.json` or keys)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        for rel_root in (Path("dotrix") / "session.json", Path("sessions")):
            target = fx_home / rel_root
            if not target.exists():
                continue
            if target.is_file():
                archive.add(target, arcname=rel_root.as_posix(), recursive=False)
            elif target.is_dir():
                for item in sorted(target.rglob("*")):
                    if item.is_symlink():
                        continue
                    arcname = item.relative_to(fx_home).as_posix()
                    archive.add(item, arcname=arcname, recursive=False)
    return buf.getvalue()


class _RpcError(RuntimeError):
    def __init__(self, code: int | None, message: str) -> None:
        super().__init__(message)
        self.code = code


class _DotrixMcpServer:
    """In-process authenticated loopback HTTP/1.1 MCP JSON-RPC server."""

    def __init__(
        self,
        tools: tuple[RuntimeTool, ...],
        *,
        session_id_fn: Callable[[], str],
        on_handoff: Callable[[str], Awaitable[None]],
    ) -> None:
        self._tools = {tool.name: tool for tool in tools}
        self._tool_list = tools
        self._session_id_fn = session_id_fn
        self._on_handoff = on_handoff
        self.token = secrets.token_urlsafe(32)
        self.accepting_calls = False
        self.handoff_execution_id: str | None = None
        self.executed_tools: list[str] = []
        self._server: asyncio.AbstractServer | None = None
        self.port: int | None = None

    @property
    def url(self) -> str:
        if self.port is None:
            raise RuntimeError("MCP server is not started")
        return f"http://127.0.0.1:{self.port}/mcp"

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._handle_client, "127.0.0.1", 0)
        sockets = self._server.sockets
        if not sockets:
            raise RuntimeError("Failed to bind MCP loopback socket")
        self.port = int(sockets[0].getsockname()[1])

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def _write_response(
        self,
        writer: asyncio.StreamWriter,
        status: int,
        reason: str,
        body: bytes = b"",
        content_type: str = "application/json",
    ) -> None:
        headers = [
            f"HTTP/1.1 {status} {reason}",
            f"Content-Length: {len(body)}",
            "Connection: close",
        ]
        if body:
            headers.append(f"Content-Type: {content_type}")
        raw = ("\r\n".join(headers) + "\r\n\r\n").encode("ascii") + body
        writer.write(raw)
        await writer.drain()

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request_line = await asyncio.wait_for(reader.readline(), timeout=10)
            if not request_line:
                return
            parts = request_line.decode("latin-1").strip().split(" ")
            if len(parts) < 2:
                await self._write_response(writer, 400, "Bad Request")
                return
            method, target = parts[0].upper(), parts[1]
            headers: dict[str, str] = {}
            while True:
                line = await asyncio.wait_for(reader.readline(), timeout=10)
                if line in (b"\r\n", b"\n", b""):
                    break
                if b":" in line:
                    k, v = line.decode("latin-1").split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            expected_auth = f"Bearer {self.token}"
            provided_auth = headers.get("authorization", "")
            if not hmac.compare_digest(provided_auth, expected_auth):
                await self._write_response(
                    writer,
                    401,
                    "Unauthorized",
                    json.dumps({"error": "unauthorized"}).encode("utf-8"),
                )
                return
            if target.split("?", 1)[0] != "/mcp":
                await self._write_response(writer, 404, "Not Found")
                return
            if method != "POST":
                await self._write_response(writer, 405, "Method Not Allowed")
                return

            length = int(headers.get("content-length", "0"))
            if length < 0 or length > 4 * 1024 * 1024:
                await self._write_response(writer, 413, "Payload Too Large")
                return
            body = await asyncio.wait_for(reader.readexactly(length), timeout=10) if length else b""
            try:
                payload = json.loads(body.decode("utf-8"))
            except Exception:
                await self._write_response(writer, 400, "Bad Request")
                return

            if "id" not in payload:
                # Notification (e.g. notifications/initialized)
                await self._write_response(writer, 202, "Accepted")
                return

            rpc_id = payload.get("id")
            rpc_method = payload.get("method")
            params = payload.get("params") or {}
            response = await self._dispatch(rpc_id, rpc_method, params)
            await self._write_response(writer, 200, "OK", json.dumps(response).encode("utf-8"))
        except Exception:
            with contextlib.suppress(Exception):
                await self._write_response(writer, 500, "Internal Server Error")
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _dispatch(self, rpc_id: Any, method: Any, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "dotrix", "version": "1"},
                },
            }
        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "tools": [
                        {
                            "name": t.name,
                            "description": t.description,
                            "inputSchema": t.input_schema,
                        }
                        for t in self._tool_list
                    ]
                },
            }
        if method == "tools/call":
            if not self.accepting_calls:
                return {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "result": {
                        "content": [{"type": "text", "text": "The agent turn is not active."}],
                        "isError": True,
                    },
                }
            tool_name = str(params.get("name") or "")
            arguments = params.get("arguments")
            if not isinstance(arguments, dict):
                arguments = {}
            tool = self._tools.get(tool_name)
            if tool is None:
                return {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Unknown tool: {tool_name}"}],
                        "isError": True,
                    },
                }
            meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
            execution_id = str(meta.get("executionId") or meta.get("toolCallId") or f"mcp:{uuid.uuid4().hex}")
            context = RuntimeToolContext(session_id=self._session_id_fn(), execution_id=execution_id)
            try:
                self.executed_tools.append(tool.name)
                if tool.execute_scoped is not None:
                    result = await tool.execute_scoped(arguments, context)
                else:
                    assert tool.execute is not None
                    result = await tool.execute(arguments)
                if isinstance(result, RuntimeHandoff):
                    self.handoff_execution_id = execution_id
                    await self._on_handoff(execution_id)
                    return {
                        "jsonrpc": "2.0",
                        "id": rpc_id,
                        "result": {
                            "content": [{"type": "text", "text": "Waiting for approval."}],
                            "isError": False,
                        },
                    }
                text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
                return {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "result": {"content": [{"type": "text", "text": text}], "isError": False},
                }
            except RuntimeToolError as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "result": {"content": [{"type": "text", "text": _said(str(exc))}], "isError": True},
                }
            except Exception:
                return {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "result": {"content": [{"type": "text", "text": "Tool failed."}], "isError": True},
                }
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }


@dataclass(frozen=True)
class AcpTurnOutput:
    """Result of one `FxAcpRuntime` turn plus updated encrypted-ready session state."""

    turn: TurnResult
    acp_session_id: str
    session_bundle: bytes
    profile_digest: str
    resumed: bool


class FxAcpRuntime:
    """Single-agent `fx acp` host with authenticated server-side HTTP MCP tools."""

    capabilities = RuntimeCapabilities(
        persistent_sessions=True,
        crash_recovery=True,
        approvals=True,
        streaming=True,
        cancellation=True,
        resume=True,
        steering=True,
    )

    def __init__(
        self,
        *,
        config: AgentRuntimeConfig,
        root_dir: tempfile.TemporaryDirectory[str],
        fx_home: Path,
        work_dir: Path,
        proc: asyncio.subprocess.Process,
        mcp: _DotrixMcpServer,
        cache_proxy: _AnthropicCacheProxy | None = None,
        cache_proxy_token: str | None = None,
        acp_session_id: str,
        profile_digest: str,
        resumed: bool,
        upstream: bool,
    ) -> None:
        self._config = config
        self._root_dir = root_dir
        self._fx_home = fx_home
        self._work_dir = work_dir
        self._proc = proc
        self._mcp = mcp
        self._cache_proxy = cache_proxy
        self._cache_proxy_token = cache_proxy_token
        self._acp_session_id = acp_session_id
        self._profile_digest = profile_digest
        self._resumed = resumed
        self._upstream = upstream
        self._pending: dict[int, asyncio.Future[Any]] = {}
        self._counter = 0
        self._calls: dict[str, dict[str, Any]] = {}
        self._closed = False
        self._prompt_active = False
        self._cancelled = False
        self._on_event: EventHandler | None = None
        self._correlation_id: str | None = None
        self._text: list[str] = []
        self._needs_paragraph_break = False
        self._thought_tail = ""
        self._needs_thought_break = False
        self._tools: list[str] = []
        self._steer_usage: list[dict[str, Any]] = []
        self._reader_task = asyncio.create_task(self._read_loop())

    @property
    def acp_session_id(self) -> str:
        return self._acp_session_id

    @property
    def profile_digest(self) -> str:
        return self._profile_digest

    @property
    def resumed(self) -> bool:
        return self._resumed

    @classmethod
    async def create(
        cls,
        config: AgentRuntimeConfig,
        *,
        model: str,
        base_url: str,
        api_key: str,
        fx_bin: str = "fx",
        protocol: str = "openai-chat-completions",
        key_header: str | None = None,
        effort: str | None = None,
        efforts: dict[str, Any] | None = None,
        context_window: int = 128_000,
        session_bundle: bytes | None = None,
        bound_session_id: str | None = None,
    ) -> FxAcpRuntime:
        upstream = await asyncio.to_thread(_is_pinned_upstream, fx_bin)
        root_dir = tempfile.TemporaryDirectory(prefix="dotrix-fx-acp-")
        root_path = Path(root_dir.name)
        root_path.chmod(0o700)
        fx_home = root_path / "fx_home"
        # ACP sees a private, empty directory on every launch and resume. Projects access
        # repositories through host tools, so no checkout is mounted into this directory.
        work_dir = root_path / "work"
        fx_home.mkdir(mode=0o700)
        work_dir.mkdir(mode=0o700)

        if protocol == GOOGLE_PROTOCOL and not upstream:
            # Legacy binaries reach Gemini only through its OpenAI-compatible endpoint.
            protocol = "openai-chat-completions"
        profile_digest = acp_profile_digest(config.instructions)
        previous_session: str | None = None
        cache_proxy: _AnthropicCacheProxy | None = None
        cache_proxy_token: str | None = None
        try:
            if session_bundle:
                kept = _safe_extract_session_bundle(session_bundle, fx_home)
                if kept.get("upstreamRelease") != (_UPSTREAM_RELEASE if upstream else None):
                    raise RuntimeError("ACP session was saved by a different fx release")
                candidate = kept.get("fxSession")
                if isinstance(candidate, str) and candidate:
                    if kept.get("profileDigest") != profile_digest:
                        raise RuntimeError("ACP session profile digest mismatch")
                    previous_session = candidate

            effective_base_url = base_url
            effective_api_key = api_key
            if protocol == "anthropic-messages" and base_url.startswith("https://"):
                cache_proxy = await _AnthropicCacheProxy.shared()
                cache_proxy_token = cache_proxy.register(upstream_base_url=base_url, api_key=api_key)
                effective_base_url = cache_proxy.base_url
                effective_api_key = cache_proxy_token

            key_env = "GEMINI_API_KEY" if protocol == GOOGLE_PROTOCOL else "DOTRIX_FX_ACP_API_KEY"
            settings_data = build_acp_settings(
                base_url=effective_base_url,
                key_env=key_env,
                model=model,
                protocol=protocol,
                key_header=key_header,
                efforts=efforts,
                context_window=context_window,
            )
            if upstream:
                settings_data.pop("project_config")
            settings_path = fx_home / "settings.json"
            settings_path.write_text(json.dumps(settings_data), encoding="utf-8")
            settings_path.chmod(0o600)

            env = {
                "PATH": os.environ.get("PATH", ""),
                "HOME": str(root_path),
                "FX_HOME": str(fx_home),
                "FX_AUTO_UPGRADE": "0",
                "FX_PROJECT_CONFIG": "0",
                "FX_SOUND": "0",
                "FX_DISABLE_KEYCHAIN": "1",
                "FX_NO_OPEN_BROWSER": "1",
                "NO_COLOR": "1",
                key_env: effective_api_key,
            }
            for passthrough in ("SSL_CERT_FILE", "SSL_CERT_DIR", "TMPDIR"):
                if passthrough in os.environ:
                    env[passthrough] = os.environ[passthrough]

            resolved_bin = shutil.which(fx_bin) or fx_bin
            launch_args = ["acp"]
            if upstream:
                # The upstream process never opens the checkout. The workspace executor
                # exposes only Kunl-authorized tools from this private directory.
                env.pop("FX_PROJECT_CONFIG")
                provider_name = "google" if protocol == GOOGLE_PROTOCOL else "dotrix"
                launch_args = ["--no-additional-dirs", "acp", "--provider", provider_name, "--model", model, "--ask"]
            else:
                probe = await asyncio.create_subprocess_exec(
                    resolved_bin,
                    "config",
                    "get",
                    "project_config",
                    cwd=str(work_dir),
                    env=env,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                try:
                    stdout, stderr = await asyncio.wait_for(probe.communicate(), timeout=15)
                except TimeoutError as exc:
                    probe.kill()
                    raise RuntimeError("Timed out probing fx ACP binary") from exc
                if probe.returncode != 0 or stdout.decode("utf-8", errors="replace").strip() != "false":
                    raise RuntimeError(
                        "Refused fx binary without project_config=false"
                        + (f": {stderr.decode('utf-8', errors='replace').strip()}" if stderr else "")
                    )

            runtime_ref: list[FxAcpRuntime] = []

            async def handle_handoff(_exec_id: str) -> None:
                if runtime_ref:
                    await runtime_ref[0].cancel()

            mcp = _DotrixMcpServer(
                config.tools,
                session_id_fn=lambda: bound_session_id or (runtime_ref[0].acp_session_id if runtime_ref else ""),
                on_handoff=handle_handoff,
            )
            await mcp.start()
            proc = await asyncio.create_subprocess_exec(
                resolved_bin,
                *launch_args,
                cwd=str(work_dir),
                env=env,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except Exception:
            if cache_proxy is not None and cache_proxy_token is not None:
                cache_proxy.unregister(cache_proxy_token)
            root_dir.cleanup()
            raise

        instance = cls(
            config=config,
            root_dir=root_dir,
            fx_home=fx_home,
            work_dir=work_dir,
            proc=proc,
            mcp=mcp,
            cache_proxy=cache_proxy,
            cache_proxy_token=cache_proxy_token,
            acp_session_id=previous_session or "",
            profile_digest=profile_digest,
            resumed=False,
            upstream=upstream,
        )
        runtime_ref.append(instance)
        try:
            await instance._open_session(previous_session=previous_session, effort=effort)
        except Exception:
            await instance.close()
            raise
        return instance

    def _send(self, payload: dict[str, Any]) -> None:
        if self._proc.stdin is None or self._proc.stdin.is_closing():
            raise RuntimeError("fx ACP stdin is closed")
        self._proc.stdin.write((json.dumps({"jsonrpc": "2.0", **payload}) + "\n").encode("utf-8"))

    async def _request(self, method: str, params: dict[str, Any], *, timeout: float | None = 30.0) -> Any:
        self._counter += 1
        req_id = self._counter
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[req_id] = future
        self._send({"id": req_id, "method": method, "params": params})
        try:
            if timeout is None:
                return await future
            return await asyncio.wait_for(future, timeout=timeout)
        finally:
            self._pending.pop(req_id, None)

    async def _open_session(self, *, previous_session: str | None, effort: str | None) -> None:
        await self._request(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False},
                "clientInfo": {"name": "dotrix", "version": "1"},
            },
        )
        mcp_servers = [
            {
                "type": "http",
                "name": "dotrix",
                "url": self._mcp.url,
                "headers": [{"name": "Authorization", "value": f"Bearer {self.mcp_token}"}],
            }
        ]
        resumed = False
        if previous_session is not None:
            try:
                try:
                    await self._request(
                        "session/resume",
                        {"sessionId": previous_session, "cwd": str(self._work_dir), "mcpServers": mcp_servers},
                    )
                except _RpcError as exc:
                    if exc.code != -32601:
                        raise
                    await self._request(
                        "session/load",
                        {"sessionId": previous_session, "cwd": str(self._work_dir), "mcpServers": mcp_servers},
                    )
                self._acp_session_id = previous_session
                resumed = True
            except _RpcError as exc:
                raise RuntimeError(f"Could not resume ACP session {previous_session}: {exc}") from exc

        if not resumed:
            created = await self._request(
                "session/new",
                {
                    "cwd": str(self._work_dir),
                    "mcpServers": mcp_servers,
                    "systemPrompt": [{"type": "text", "text": self._config.instructions}],
                },
            )
            session_id = created.get("sessionId") if isinstance(created, dict) else None
            if not isinstance(session_id, str) or not session_id:
                raise RuntimeError("fx ACP session/new returned no sessionId")
            self._acp_session_id = session_id

        self._resumed = resumed
        await self._request("session/set_mode", {"sessionId": self._acp_session_id, "modeId": "ask"})
        if effort and effort != "auto":
            # Official fx names this option `effort`; the legacy fork used `reasoning_effort`.
            with contextlib.suppress(_RpcError):
                await self._request(
                    "session/set_config_option",
                    {
                        "sessionId": self._acp_session_id,
                        "configId": "effort" if self._upstream else "reasoning_effort",
                        "value": effort,
                    },
                )
        dotrix_dir = self._fx_home / "dotrix"
        dotrix_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        session_file = dotrix_dir / "session.json"
        session_file.write_text(
            json.dumps({
                "fxSession": self._acp_session_id,
                "profileDigest": self._profile_digest,
                **({"upstreamRelease": _UPSTREAM_RELEASE} if self._upstream else {}),
            }),
            encoding="utf-8",
        )
        session_file.chmod(0o600)

    @property
    def mcp_token(self) -> str:
        return self._mcp.token

    async def _emit(self, event: RuntimeEvent) -> None:
        if self._on_event is not None:
            await self._on_event(event)

    async def _read_loop(self) -> None:
        assert self._proc.stdout is not None
        try:
            while raw_line := await self._proc.stdout.readline():
                try:
                    msg = json.loads(raw_line.decode("utf-8"))
                except Exception:
                    continue
                if "method" not in msg and msg.get("id") in self._pending:
                    fut = self._pending.pop(msg["id"])
                    if fut.done():
                        continue
                    if msg.get("error"):
                        err = msg["error"]
                        fut.set_exception(_RpcError(err.get("code"), str(err.get("message", "ACP error"))))
                    else:
                        fut.set_result(msg.get("result"))
                elif msg.get("method") == "session/update":
                    update = (msg.get("params") or {}).get("update") or {}
                    await self._handle_update(update)
                elif msg.get("method") == "session/request_permission" and "id" in msg:
                    self._handle_permission_request(msg["id"], msg.get("params") or {})
                elif "id" in msg and "method" in msg:
                    self._send({"id": msg["id"], "error": {"code": -32601, "message": "Not supported"}})
        except Exception as exc:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(exc)
        finally:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(RuntimeError("fx ACP process exited"))

    async def _handle_update(self, update: dict[str, Any]) -> None:
        kind = update.get("sessionUpdate")
        if kind == "agent_message_chunk":
            content = update.get("content") or {}
            if content.get("type") == "text" and content.get("text"):
                delta = str(content["text"])
                if self._needs_paragraph_break:
                    self._needs_paragraph_break = False
                    if self._text and not self._text[-1].endswith("\n") and not delta.startswith("\n"):
                        delta = "\n\n" + delta
                if self._thought_tail:
                    self._needs_thought_break = True
                self._text.append(delta)
                await self._emit(
                    RuntimeEvent(
                        type="text_delta",
                        session_id=self._acp_session_id,
                        text=delta,
                        correlation_id=self._correlation_id,
                    )
                )
        elif kind == "agent_thought_chunk":
            content = update.get("content") or {}
            if content.get("type") == "text" and content.get("text"):
                delta = str(content["text"])
                if self._needs_thought_break:
                    self._needs_thought_break = False
                    if self._thought_tail and not self._thought_tail.endswith("\n") and not delta.startswith("\n"):
                        delta = "\n\n" + delta
                self._thought_tail = delta[-1:]
                await self._emit(
                    RuntimeEvent(
                        type="reasoning_delta",
                        session_id=self._acp_session_id,
                        text=delta,
                        correlation_id=self._correlation_id,
                    )
                )
        elif kind in ("tool_call", "tool_call_update"):
            call_id = str(update.get("toolCallId") or "")
            if call_id and call_id not in self._calls and (kind == "tool_call" or update.get("name")):
                if self._text:
                    self._needs_paragraph_break = True
                if self._thought_tail:
                    self._needs_thought_break = True
                self._calls[call_id] = update
                tool_name = str(update.get("name") or "")
                self._tools.append(tool_name)
                await self._emit(
                    RuntimeEvent(
                        type="tool_start",
                        session_id=self._acp_session_id,
                        tool=tool_name,
                        correlation_id=self._correlation_id,
                    )
                )
            if update.get("status") in ("completed", "failed", "cancelled"):
                tool_name = str((self._calls.get(call_id) or {}).get("name") or update.get("name") or "")
                if update.get("status") in ("completed", "failed"):
                    await self._emit(
                        RuntimeEvent(
                            type="tool_end",
                            session_id=self._acp_session_id,
                            tool=tool_name,
                            correlation_id=self._correlation_id,
                        )
                    )

    def _reply_permission(
        self,
        rpc_id: Any,
        *,
        allowed: bool,
        allow_opt: dict[str, Any] | None,
        reject_opt: dict[str, Any] | None,
    ) -> None:
        if allowed and allow_opt is not None:
            outcome: dict[str, Any] = {"outcome": "selected", "optionId": allow_opt["optionId"]}
        elif reject_opt is not None:
            outcome = {"outcome": "selected", "optionId": reject_opt["optionId"]}
        else:
            outcome = {"outcome": "cancelled"}
        self._send({"id": rpc_id, "result": {"outcome": outcome}})

    def _handle_permission_request(self, rpc_id: Any, params: dict[str, Any]) -> None:
        tool_call = params.get("toolCall") or {}
        call_id = str(tool_call.get("toolCallId") or "")
        name = str(tool_call.get("name") or (self._calls.get(call_id) or {}).get("name") or "")
        options = params.get("options") or []
        allow_opt = next((o for o in options if o.get("kind") == "allow_once"), None)
        reject_opt = next((o for o in options if o.get("kind") == "reject_once"), None)
        # Fail-closed: ONLY server-authorized Dotrix MCP tools (`mcp_dotrix_*`) may proceed.
        self._reply_permission(
            rpc_id,
            allowed=self._mcp.accepting_calls and name.startswith("mcp_dotrix_"),
            allow_opt=allow_opt,
            reject_opt=reject_opt,
        )

    def export_session_bundle(self) -> bytes:
        return _pack_session_bundle(self._fx_home)

    async def prompt(
        self,
        message: str,
        *,
        on_event: EventHandler | None = None,
        correlation_id: str | None = None,
    ) -> AcpTurnOutput:
        if correlation_id is not None:
            validate_correlation_id(correlation_id)
        if not message.strip():
            raise ValueError("Prompt message must be nonempty")
        if self._closed or self._prompt_active:
            raise RuntimeError("Could not start an ACP turn on this session")
        self._prompt_active = True
        self._on_event = on_event
        self._correlation_id = correlation_id
        self._text.clear()
        self._needs_paragraph_break = False
        self._thought_tail = ""
        self._needs_thought_break = False
        self._tools.clear()
        self._steer_usage.clear()
        if self._cache_proxy is not None and self._cache_proxy_token is not None:
            self._cache_proxy.reset_turn_usage(self._cache_proxy_token)
        self._mcp.handoff_execution_id = None
        self._cancelled = False
        self._mcp.accepting_calls = True
        try:
            result = await self._request(
                "session/prompt",
                {"sessionId": self._acp_session_id, "prompt": [{"type": "text", "text": message}]},
                timeout=None,
            )
        except asyncio.CancelledError:
            await self.cancel()
            raise
        finally:
            self._mcp.accepting_calls = False
            self._prompt_active = False
            self._on_event = None

        raw_stop = str(result.get("stopReason") or "unknown") if isinstance(result, dict) else "unknown"
        handoff = self._mcp.handoff_execution_id
        stop_reason = "handoff" if handoff is not None else ("cancelled" if self._cancelled else raw_stop)
        usage: dict[str, Any] | None = (
            dict(result.get("usage"))
            if isinstance(result, dict) and isinstance(result.get("usage"), dict)
            else None
        )
        if self._steer_usage:
            merged = dict(usage or {})
            for extra in self._steer_usage:
                for key, val in extra.items():
                    if isinstance(val, (int, float)):
                        merged[key] = merged.get(key, 0) + val
            usage = merged
        if self._cache_proxy is not None and self._cache_proxy_token is not None:
            cache_read, cache_write = self._cache_proxy.turn_usage(self._cache_proxy_token)
            if cache_read > 0 or cache_write > 0:
                merged = dict(usage or {})
                if cache_read > int(merged.get("cachedReadTokens") or merged.get("cacheReadTokens") or 0):
                    merged["cachedReadTokens"] = cache_read
                if cache_write > int(merged.get("cachedWriteTokens") or merged.get("cacheWriteTokens") or 0):
                    merged["cachedWriteTokens"] = cache_write
                usage = merged
        turn = TurnResult(
            text="".join(self._text),
            stop_reason=stop_reason,
            usage=usage,
            tools=tuple(self._tools),
            handoff=handoff,
            correlation_id=correlation_id,
        )
        return AcpTurnOutput(
            turn=turn,
            acp_session_id=self._acp_session_id,
            session_bundle=self.export_session_bundle(),
            profile_digest=self._profile_digest,
            resumed=self._resumed,
        )

    async def steer(self, text: str) -> dict[str, Any]:
        """Deliver a steering prompt to the currently running ACP session (`_meta.fx.steer`)."""
        cleaned = text.strip()
        if not cleaned:
            raise ValueError("Steering text must be nonempty")
        if self._closed or self._cancelled or not self._acp_session_id:
            raise RuntimeError("fx ACP session is not active")
        result = await self._request(
            "session/prompt",
            {
                "sessionId": self._acp_session_id,
                "prompt": [{"type": "text", "text": cleaned}],
                "_meta": {"fx": {"steer": True}},
            },
            timeout=None,
        )
        if isinstance(result, dict):
            extra_usage = result.get("usage")
            steering_how = (result.get("_meta") or {}).get("fx", {}).get("steering")
            if isinstance(extra_usage, dict) and not steering_how:
                self._steer_usage.append(extra_usage)
            return result
        return {}

    async def cancel(self) -> None:
        self._mcp.accepting_calls = False
        if self._cancelled:
            return
        self._cancelled = True
        if self._acp_session_id and self._proc.returncode is None:
            with contextlib.suppress(Exception):
                self._send({"method": "session/cancel", "params": {"sessionId": self._acp_session_id}})

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        with contextlib.suppress(Exception):
            await self.cancel()
        if self._proc.stdin is not None and not self._proc.stdin.is_closing():
            with contextlib.suppress(Exception):
                self._proc.stdin.close()
        if self._proc.returncode is None:
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=2.0)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    self._proc.send_signal(signal.SIGTERM)
                try:
                    await asyncio.wait_for(self._proc.wait(), timeout=2.0)
                except TimeoutError:
                    with contextlib.suppress(ProcessLookupError):
                        self._proc.kill()
        self._reader_task.cancel()
        with contextlib.suppress(BaseException):
            await self._reader_task
        await self._mcp.close()
        if self._cache_proxy is not None and self._cache_proxy_token is not None:
            self._cache_proxy.unregister(self._cache_proxy_token)
        self._root_dir.cleanup()
