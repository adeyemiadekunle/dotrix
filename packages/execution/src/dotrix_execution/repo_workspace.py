"""Sandbox command-only transport and re-exported repository workspace guardrails."""
from __future__ import annotations

import asyncio
import json
from typing import Any

from dotrix_engine.repo_workspace import (
    CI_CONFIG_DIRS,
    CI_CONFIG_FILES,
    CI_SENSITIVE_PATTERNS,
    MAX_COMMAND_OUTPUT_BYTES,
    MAX_PATH_LEN,
    MAX_REPO_DIFF_BYTES,
    MAX_REPO_FILE_BYTES,
    MAX_REPO_LIST_FILES,
    CommandExecResult,
    RepoDiffFile,
    RepoPathError,
    RepoWorkspaceCommand,
    RepoWorkspaceResult,
    contains_secret_leak,
    execute_repo_command_in_dir,
    is_ci_sensitive_path,
    run_bounded_command,
    validate_repo_path,
)

from .providers.base import SandboxSession


class CommandOnlyTool:
    """Minimal CodingTool adapter carrying zero model keys or LLM network allowlist hosts."""

    name = "command-only"
    api_host = ""
    key_env = ""
    provider_type = "none"

    def sandbox_env(self, _model_key: str = "") -> dict[str, str]:
        return {}


# Self-contained helper run via `python3 -c` inside an isolated sandbox workdir (no dotrix_engine import required).
_SANDBOX_HELPER_SCRIPT = r"""
import difflib, hashlib, json, os, posixpath, subprocess, sys
from pathlib import Path, PurePosixPath

MAX_FILE = 512 * 1024
MAX_DIFF = 4 * 1024 * 1024
MAX_LIST = 1000
MAX_PATH = 240
CI_DIRS = {'.github', '.circleci', '.buildkite', '.gitlab', '.woodpecker', '.azure-pipelines', '.semaphore', '.tekton', '.harness', '.gitea', '.forgejo'}
CI_FILES = {'.gitlab-ci.yml', '.travis.yml', 'azure-pipelines.yml', 'bitbucket-pipelines.yml', 'jenkinsfile', '.drone.yml', '.woodpecker.yml', 'appveyor.yml', '.appveyor.yml', 'cloudbuild.yaml', 'buildspec.yml', '.cirrus.yml', 'codemagic.yaml', 'bitrise.yml', 'wercker.yml'}

def validate_path(raw):
    if not isinstance(raw, str) or not raw or raw != raw.strip() or '\\' in raw or any(ord(c) < 32 or ord(c) == 127 for c in raw) or raw.startswith('/') or len(raw) > MAX_PATH:
        raise ValueError('Invalid repository path')
    parts = raw.split('/')
    if any(not p or p in ('.', '..') for p in parts):
        raise ValueError('Path traversal or empty segment is not allowed')
    norm = posixpath.normpath(raw).lstrip('/')
    if not norm or norm == '.' or len(norm) > MAX_PATH:
        raise ValueError('Invalid repository path')
    lower = [p.lower() for p in PurePosixPath(norm).parts]
    if '.dotrix' in lower or '.git' in lower or lower[0] in CI_DIRS or norm.lower() in CI_FILES:
        raise ValueError(f'Forbidden repository path: {norm}')
    return norm

def resolve_contained(root, rel):
    rr = root.resolve()
    cand = root / rel
    probe = cand
    while True:
        if probe.is_symlink() and not probe.resolve().is_relative_to(rr):
            raise ValueError(f'{rel}: symlink resolves outside repository root')
        if probe == root or probe.parent == probe:
            break
        probe = probe.parent
    if not cand.resolve(strict=False).is_relative_to(rr):
        raise ValueError(f'{rel}: resolves outside repository root')
    return cand

def git_cmd(root, *args):
    return subprocess.run(
        ['git', '-c', 'credential.helper=', '-c', 'core.hooksPath=/dev/null', '-c', 'core.autocrlf=false', '-c', 'core.quotePath=false', *args],
        cwd=root,
        env={'PATH': os.environ.get('PATH', '/usr/local/bin:/usr/bin:/bin'), 'HOME': '/tmp', 'LANG': 'C.UTF-8', 'GIT_TERMINAL_PROMPT': '0', 'GIT_CONFIG_SYSTEM': '/dev/null', 'GIT_CONFIG_GLOBAL': '/dev/null'},
        capture_output=True, check=False,
    )

def untracked_diff(path, text):
    lines = text.splitlines()
    header = [f'diff --git a/{path} b/{path}', 'new file mode 100644']
    body = list(difflib.unified_diff([], lines, fromfile='/dev/null', tofile=f'b/{path}', lineterm='')) or ['--- /dev/null', f'+++ b/{path}']
    if text and not text.endswith('\n'):
        body.append('\\ No newline at end of file')
    adds = sum(1 for ln in body[2:] if ln.startswith('+') and not ln.startswith('+++'))
    return '\n'.join([*header, *body]) + '\n', {'path': path, 'status': 'added', 'additions': adds, 'deletions': 0}

def collect_diff(root, path_filter=None):
    has_head = git_cmd(root, 'rev-parse', '--verify', 'HEAD').returncode == 0
    chunks, files = [], []
    if has_head:
        dargs = ['diff', '--no-renames', 'HEAD', '--'] + ([path_filter] if path_filter else [])
        td = git_cmd(root, *dargs).stdout.decode('utf-8', errors='replace')
        if td:
            chunks.append(td if td.endswith('\n') else td + '\n')
        smap = {}
        for ln in git_cmd(root, 'diff', '--no-renames', '--name-status', 'HEAD', '--').stdout.decode('utf-8', errors='replace').splitlines():
            if '\t' not in ln: continue
            code, p = ln.split('\t', 1)
            if path_filter and p != path_filter: continue
            smap[p] = 'added' if code.startswith('A') else ('deleted' if code.startswith('D') else 'modified')
        seen = set()
        for ln in git_cmd(root, 'diff', '--no-renames', '--numstat', 'HEAD', '--').stdout.decode('utf-8', errors='replace').splitlines():
            parts = ln.split('\t')
            if len(parts) < 3: continue
            a_s, d_s, p = parts[0], parts[1], parts[2]
            if path_filter and p != path_filter: continue
            seen.add(p)
            files.append({'path': p, 'status': smap.get(p, 'modified'), 'additions': int(a_s) if a_s.isdigit() else 0, 'deletions': int(d_s) if d_s.isdigit() else 0})
        for p, st in smap.items():
            if p not in seen:
                files.append({'path': p, 'status': st, 'additions': 0, 'deletions': 0})
    uargs = ['ls-files', '--others', '--exclude-standard', '-z', '--'] + ([path_filter] if path_filter else [])
    upaths = [x.decode('utf-8', errors='replace') for x in git_cmd(root, *uargs).stdout.split(b'\x00') if x]
    for p in sorted(upaths):
        fp = root / p
        if fp.is_symlink() or not fp.is_file(): continue
        c, info = untracked_diff(p, fp.read_bytes().decode('utf-8', errors='replace'))
        chunks.append(c)
        files.append(info)
    files.sort(key=lambda x: x['path'])
    dt = ''.join(chunks)
    if len(dt.encode('utf-8')) > MAX_DIFF:
        raise ValueError('Repository diff exceeds limit')
    return dt, files

def changed_any(root):
    out = []
    tokens = git_cmd(root, 'status', '--porcelain=v1', '-z', '-uall').stdout.split(b'\x00')
    i = 0
    while i < len(tokens):
        e = tokens[i]; i += 1
        if not e or len(e) < 4: continue
        code = e[:2].decode('ascii', errors='replace')
        out.append(e[3:].decode('utf-8', errors='replace'))
        if code[0] in ('R', 'C') and i < len(tokens): i += 1
    return out

def main():
    cmd = json.loads(sys.stdin.read())
    root = Path.cwd()
    op = cmd['op']
    payload = cmd.get('payload') or {}
    try:
        if op == 'list':
            pref = payload.get('prefix') or ''
            np = validate_path(pref.rstrip('/')) if pref else ''
            rr = root.resolve(); out = []; trunc = False
            for fld, dirs, names in os.walk(rr):
                dirs[:] = sorted(d for d in dirs if d not in ('.git', '.dotrix'))
                rd = Path(fld).resolve().relative_to(rr)
                for n in sorted(names):
                    rel = (rd / n).as_posix() if str(rd) != '.' else n
                    if np and rel != np and not rel.startswith(np + '/'): continue
                    out.append(rel)
                    if len(out) >= MAX_LIST:
                        trunc = True; break
                if trunc: break
            res = {'ok': True, 'data': {'files': out, 'truncated': trunc}}
        elif op == 'read':
            norm = validate_path(str(payload.get('path') or ''))
            tgt = resolve_contained(root, norm)
            if not tgt.is_file(): raise FileNotFoundError(f'File not found: {norm}')
            raw = tgt.read_bytes()
            if len(raw) > MAX_FILE: raise ValueError(f'File exceeds limit: {norm}')
            txt = raw.decode('utf-8')
            sl, el = payload.get('start_line'), payload.get('end_line')
            if sl is not None or el is not None:
                lns = txt.splitlines(keepends=True)
                s = max(1, int(sl or 1)); e = len(lns) if el is None else min(len(lns), int(el))
                txt = '' if (s > e and lns) else ''.join(lns[s - 1:e])
            res = {'ok': True, 'data': {'path': norm, 'content': txt, 'sha256': hashlib.sha256(raw).hexdigest(), 'size_bytes': len(raw)}}
        elif op == 'patch':
            norm = validate_path(str(payload.get('path') or ''))
            tgt = resolve_contained(root, norm)
            delete = bool(payload.get('delete', False))
            c, ot, nt = payload.get('content'), payload.get('old_text'), payload.get('new_text')
            if delete:
                if not tgt.is_file(): raise FileNotFoundError(f'File not found: {norm}')
                tgt.unlink(); meta = {'path': norm, 'deleted': True}
            else:
                if c is not None:
                    ut = str(c)
                else:
                    if not tgt.is_file(): raise FileNotFoundError(f'File not found: {norm}')
                    ex = tgt.read_text(encoding='utf-8')
                    cnt = ex.count(str(ot))
                    if cnt != 1: raise ValueError(f'Target text matched {cnt} times in {norm}')
                    ut = ex.replace(str(ot), str(nt), 1)
                ro = ut.encode('utf-8')
                if len(ro) > MAX_FILE: raise ValueError(f'Patched file exceeds limit: {norm}')
                tgt.parent.mkdir(parents=True, exist_ok=True)
                tgt.write_bytes(ro)
                meta = {'path': norm, 'sha256': hashlib.sha256(ro).hexdigest(), 'size_bytes': len(ro)}
            dt, fs = collect_diff(root)
            res = {'ok': True, 'diff': dt, 'files': fs, 'data': meta}
        elif op == 'apply_diff':
            patch = str(payload.get('diff') or '')
            if patch.strip():
                ap = subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', 'apply', '--whitespace=nowarn', '-'], input=patch.encode('utf-8'), cwd=root, capture_output=True, check=False)
                if ap.returncode != 0:
                    raise ValueError(ap.stderr.decode('utf-8', errors='replace') or 'git apply failed')
            dt, fs = collect_diff(root)
            res = {'ok': True, 'diff': dt, 'files': fs}
        elif op == 'diff':
            pf = validate_path(str(payload['path'])) if payload.get('path') else None
            dt, fs = collect_diff(root, pf)
            res = {'ok': True, 'diff': dt, 'files': fs}
        elif op == 'diff_and_check':
            for p in changed_any(root):
                validate_path(p)
            dt, fs = collect_diff(root)
            res = {'ok': True, 'diff': dt, 'files': fs}
        else:
            res = {'ok': False, 'error': f'Unsupported op: {op}'}
    except Exception as exc:
        res = {'ok': False, 'error': str(exc)}
    sys.stdout.write(json.dumps(res))

main()
"""


async def _run_helper(
    session: SandboxSession,
    op: str,
    payload: dict[str, Any],
    *,
    timeout_seconds: int = 30,
) -> RepoWorkspaceResult:
    stdin = json.dumps({"op": op, "payload": payload}).encode("utf-8")
    exec_res = await session.exec(
        ["python3", "-c", _SANDBOX_HELPER_SCRIPT],
        stdin=stdin,
        timeout=float(timeout_seconds),
    )
    if exec_res.timed_out:
        return RepoWorkspaceResult(ok=False, timed_out=True, error="Workspace operation timed out")
    if exec_res.cancelled:
        return RepoWorkspaceResult(ok=False, cancelled=True, error="Workspace operation cancelled")
    raw_out = (exec_res.stdout or "").strip()
    if not raw_out:
        return RepoWorkspaceResult(
            ok=False,
            exit_code=exec_res.code,
            stderr=exec_res.stderr,
            error=exec_res.stderr.strip() or f"Sandbox helper exited with {exec_res.code}",
        )
    try:
        parsed = json.loads(raw_out)
    except json.JSONDecodeError as exc:
        return RepoWorkspaceResult(ok=False, error=f"Invalid sandbox response: {exc}")
    result = RepoWorkspaceResult.from_dict(parsed)
    for item in result.files:
        try:
            validate_repo_path(item.path)
        except RepoPathError as exc:
            return RepoWorkspaceResult(ok=False, error=f"Sandbox rule violation: {exc}")
    return result


async def apply_diff_in_sandbox(
    session: SandboxSession,
    diff_text: str,
    *,
    timeout_seconds: int = 30,
) -> RepoWorkspaceResult:
    """Re-apply a saved unified diff when reconnecting/re-opening a cloud sandbox."""
    if not diff_text.strip():
        return await _run_helper(session, "diff", {}, timeout_seconds=timeout_seconds)
    return await _run_helper(session, "apply_diff", {"diff": diff_text}, timeout_seconds=timeout_seconds)


async def execute_repo_command_in_sandbox(
    session: SandboxSession,
    command: RepoWorkspaceCommand,
    *,
    timeout_seconds: int = 120,
    cancel: asyncio.Event | None = None,
) -> RepoWorkspaceResult:
    """Transport one bounded `RepoWorkspaceCommand` into `session` without starting another agent."""
    try:
        if command.op == "read":
            validate_repo_path(str(command.payload.get("path") or ""))
        elif command.op == "patch":
            validate_repo_path(str(command.payload.get("path") or ""))
        elif command.op == "diff" and command.payload.get("path"):
            validate_repo_path(str(command.payload["path"]))
    except RepoPathError as exc:
        return RepoWorkspaceResult(ok=False, error=str(exc))

    if command.op in ("list", "read", "patch", "diff"):
        return await _run_helper(
            session,
            command.op,
            command.payload,
            timeout_seconds=max(10, min(120, timeout_seconds)),
        )

    if command.op == "exec":
        cmd_str = str(command.payload.get("command") or "").strip()
        if not cmd_str:
            return RepoWorkspaceResult(ok=False, error="Command must be nonempty")
        clamped_timeout = max(1, min(300, int(command.payload.get("timeout_seconds") or timeout_seconds)))
        exec_res = await session.exec(
            ["sh", "-c", cmd_str],
            timeout=float(clamped_timeout),
            cancel=cancel,
        )
        stdout = exec_res.stdout[:MAX_COMMAND_OUTPUT_BYTES]
        stderr = exec_res.stderr[:MAX_COMMAND_OUTPUT_BYTES]
        if exec_res.cancelled:
            return RepoWorkspaceResult(
                ok=False,
                exit_code=exec_res.code,
                stdout=stdout,
                stderr=stderr,
                cancelled=True,
                error="Command cancelled",
            )
        if not exec_res.exit_confirmed:
            return RepoWorkspaceResult(
                ok=False, exit_code=exec_res.code, stdout=stdout, stderr=stderr, timed_out=exec_res.timed_out,
                error="The sandbox did not confirm that the command stopped",
            )
        diff_res = await _run_helper(session, "diff_and_check", {}, timeout_seconds=30)
        if not diff_res.ok:
            return RepoWorkspaceResult(
                ok=False,
                exit_code=exec_res.code,
                stdout=stdout,
                stderr=stderr,
                timed_out=exec_res.timed_out,
                error=diff_res.error or "Could not collect a workspace snapshot",
            )
        ok = exec_res.code == 0 and not exec_res.timed_out
        return RepoWorkspaceResult(
            ok=ok,
            exit_code=exec_res.code,
            stdout=stdout,
            stderr=stderr,
            diff=diff_res.diff,
            files=diff_res.files,
            snapshot_collected=True,
            timed_out=exec_res.timed_out,
            error="Command timed out" if exec_res.timed_out else None if ok else f"Command exited with status {exec_res.code}",
        )

    return RepoWorkspaceResult(ok=False, error=f"Unsupported op: {command.op}")


__all__ = [
    "CI_CONFIG_DIRS",
    "CI_CONFIG_FILES",
    "CI_SENSITIVE_PATTERNS",
    "MAX_COMMAND_OUTPUT_BYTES",
    "MAX_PATH_LEN",
    "MAX_REPO_DIFF_BYTES",
    "MAX_REPO_FILE_BYTES",
    "MAX_REPO_LIST_FILES",
    "CommandExecResult",
    "CommandOnlyTool",
    "RepoDiffFile",
    "RepoPathError",
    "RepoWorkspaceCommand",
    "RepoWorkspaceResult",
    "apply_diff_in_sandbox",
    "contains_secret_leak",
    "execute_repo_command_in_dir",
    "execute_repo_command_in_sandbox",
    "is_ci_sensitive_path",
    "run_bounded_command",
    "validate_repo_path",
]
