"""Pure lazy scratch workspace: path-safe file storage, unified diffs, and patch export."""
from __future__ import annotations

import difflib
import hashlib
from dataclasses import dataclass
from typing import Any, Literal

MAX_SCRATCH_FILES = 200
MAX_FILE_BYTES = 512 * 1024
MAX_WORKSPACE_BYTES = 4 * 1024 * 1024
MAX_PATH_LEN = 240
_FORBIDDEN_SEGMENTS = frozenset({".", "..", ".git", ".fx"})


class ScratchPathError(ValueError):
    """Raised when a scratch path escapes or violates workspace rules."""


def validate_scratch_path(raw: str) -> str:
    """Validate and normalize a relative POSIX scratch path."""
    if not isinstance(raw, str):
        raise ScratchPathError("Path must be a string")
    if not raw or raw != raw.strip():
        raise ScratchPathError("Path must be nonempty without surrounding whitespace")
    if "\\" in raw:
        raise ScratchPathError("Backslashes are not allowed in scratch paths")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise ScratchPathError("Control characters are not allowed in scratch paths")
    if raw.startswith("/"):
        raise ScratchPathError("Absolute paths are not allowed in scratch workspaces")
    if len(raw) > MAX_PATH_LEN:
        raise ScratchPathError(f"Path exceeds {MAX_PATH_LEN} characters")
    parts = raw.split("/")
    if any(not part or part in _FORBIDDEN_SEGMENTS for part in parts):
        raise ScratchPathError("Invalid or forbidden segment in scratch path")
    normalized = "/".join(parts)
    if len(normalized) > MAX_PATH_LEN:
        raise ScratchPathError(f"Path exceeds {MAX_PATH_LEN} characters")
    return normalized


def _validate_prefix(raw: str) -> str:
    if not raw:
        return ""
    trimmed = raw.rstrip("/")
    if not trimmed:
        raise ScratchPathError("Root prefix '/' is not allowed")
    return validate_scratch_path(trimmed)


def _sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _byte_len(content: str) -> int:
    return len(content.encode("utf-8"))


@dataclass(frozen=True)
class ScratchFile:
    """One UTF-8 text file in a scratch workspace."""

    path: str
    content: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class ScratchDiffFile:
    """Summary of one file changed between two scratch states."""

    path: str
    status: Literal["added", "modified", "deleted"]
    additions: int
    deletions: int


@dataclass(frozen=True)
class ScratchDiffResult:
    """Git-style unified diff and per-file change summary."""

    diff: str
    files: tuple[ScratchDiffFile, ...]


@dataclass(frozen=True)
class ScratchPatchOp:
    """One atomic create, edit, or delete operation against a scratch path."""

    path: str
    content: str | None = None
    old_text: str | None = None
    new_text: str | None = None
    delete: bool = False

    def __post_init__(self) -> None:
        modes = int(self.content is not None) + int(self.old_text is not None or self.new_text is not None) + int(self.delete)
        if modes != 1:
            raise ValueError("Provide exactly one of content, old_text/new_text, or delete=True")
        if (self.old_text is None) != (self.new_text is None):
            raise ValueError("Provide both old_text and new_text together")


def _file_diff(path: str, old_content: str | None, new_content: str | None) -> tuple[str, ScratchDiffFile] | None:
    if old_content == new_content:
        return None
    if old_content is None:
        assert new_content is not None
        status: Literal["added", "modified", "deleted"] = "added"
        old_lines: list[str] = []
        new_lines = new_content.splitlines()
        header = [f"diff --git a/{path} b/{path}", "new file mode 100644"]
        fromfile, tofile = "/dev/null", f"b/{path}"
    elif new_content is None:
        status = "deleted"
        old_lines = old_content.splitlines()
        new_lines = []
        header = [f"diff --git a/{path} b/{path}", "deleted file mode 100644"]
        fromfile, tofile = f"a/{path}", "/dev/null"
    else:
        status = "modified"
        old_lines = old_content.splitlines()
        new_lines = new_content.splitlines()
        header = [f"diff --git a/{path} b/{path}"]
        fromfile, tofile = f"a/{path}", f"b/{path}"

    body = list(difflib.unified_diff(old_lines, new_lines, fromfile=fromfile, tofile=tofile, lineterm=""))
    if not body:
        # Handle transitions involving trailing-newline-only or empty files cleanly.
        body = [f"--- {fromfile}", f"+++ {tofile}"]
    additions = sum(1 for line in body[2:] if line.startswith("+") and not line.startswith("+++"))
    deletions = sum(1 for line in body[2:] if line.startswith("-") and not line.startswith("---"))
    patch_text = "\n".join([*header, *body]) + "\n"
    return patch_text, ScratchDiffFile(path=path, status=status, additions=additions, deletions=deletions)


class ScratchWorkspace:
    """Immutable in-memory view of a thread's private repo-less scratch files."""

    def __init__(self, files: dict[str, ScratchFile] | None = None) -> None:
        self._files: dict[str, ScratchFile] = dict(files or {})

    @classmethod
    def from_json(cls, files_json: dict[str, dict[str, Any]] | None) -> ScratchWorkspace:
        if not files_json:
            return cls()
        parsed: dict[str, ScratchFile] = {}
        for raw_path, entry in files_json.items():
            path = validate_scratch_path(raw_path)
            content = str(entry.get("content", ""))
            size_bytes = _byte_len(content)
            digest = str(entry.get("sha256") or _sha256(content))
            parsed[path] = ScratchFile(path=path, content=content, sha256=digest, size_bytes=size_bytes)
        return cls(parsed)

    def to_json(self) -> dict[str, dict[str, Any]]:
        return {
            path: {"content": f.content, "sha256": f.sha256, "size_bytes": f.size_bytes}
            for path, f in sorted(self._files.items())
        }

    def list_files(self, prefix: str = "") -> list[str]:
        norm = _validate_prefix(prefix)
        paths = sorted(self._files.keys())
        if not norm:
            return paths
        return [p for p in paths if p == norm or p.startswith(f"{norm}/")]

    def read_file(
        self, path: str, *, start_line: int | None = None, end_line: int | None = None
    ) -> ScratchFile:
        norm = validate_scratch_path(path)
        entry = self._files.get(norm)
        if entry is None:
            raise FileNotFoundError(f"Scratch file not found: {norm}")
        if start_line is None and end_line is None:
            return entry
        lines = entry.content.splitlines(keepends=True)
        start = max(1, start_line or 1)
        end = len(lines) if end_line is None else min(len(lines), end_line)
        if start > end and lines:
            sliced = ""
        else:
            sliced = "".join(lines[start - 1 : end])
        return ScratchFile(path=entry.path, content=sliced, sha256=entry.sha256, size_bytes=entry.size_bytes)

    def preview_patch(self, op: ScratchPatchOp) -> tuple[ScratchWorkspace, ScratchDiffResult]:
        norm = validate_scratch_path(op.path)
        next_files = dict(self._files)
        existing = next_files.get(norm)
        if op.delete:
            if existing is None:
                raise FileNotFoundError(f"Scratch file not found: {norm}")
            del next_files[norm]
        else:
            if op.content is not None:
                new_content = op.content
            else:
                if existing is None:
                    raise FileNotFoundError(f"Scratch file not found: {norm}")
                assert op.old_text is not None and op.new_text is not None
                count = existing.content.count(op.old_text)
                if count == 0:
                    raise ValueError(f"Target text not found in {norm}")
                if count > 1:
                    raise ValueError(f"Target text matched {count} times in {norm}; provide more context")
                new_content = existing.content.replace(op.old_text, op.new_text, 1)
            size_bytes = _byte_len(new_content)
            if size_bytes > MAX_FILE_BYTES:
                raise ValueError(f"Scratch file {norm} exceeds {MAX_FILE_BYTES} bytes")
            next_files[norm] = ScratchFile(
                path=norm,
                content=new_content,
                sha256=_sha256(new_content),
                size_bytes=size_bytes,
            )
            if len(next_files) > MAX_SCRATCH_FILES:
                raise ValueError(f"Scratch workspace exceeds {MAX_SCRATCH_FILES} files")
            if sum(f.size_bytes for f in next_files.values()) > MAX_WORKSPACE_BYTES:
                raise ValueError(f"Scratch workspace exceeds {MAX_WORKSPACE_BYTES} bytes")
        updated = ScratchWorkspace(next_files)
        return updated, updated.diff(base=self, path=norm)

    def diff(self, base: ScratchWorkspace | None = None, path: str | None = None) -> ScratchDiffResult:
        prior = base._files if base is not None else {}
        if path is not None:
            keys = [validate_scratch_path(path)]
        else:
            keys = sorted(set(prior.keys()) | set(self._files.keys()))
        chunks: list[str] = []
        summaries: list[ScratchDiffFile] = []
        for key in keys:
            old_text = prior[key].content if key in prior else None
            new_text = self._files[key].content if key in self._files else None
            result = _file_diff(key, old_text, new_text)
            if result is not None:
                patch_text, summary = result
                chunks.append(patch_text)
                summaries.append(summary)
        return ScratchDiffResult(diff="".join(chunks), files=tuple(summaries))

    def export_patch(self, base: ScratchWorkspace | None = None) -> bytes:
        text = self.diff(base=base).diff
        return text.encode("utf-8") if text else b""
