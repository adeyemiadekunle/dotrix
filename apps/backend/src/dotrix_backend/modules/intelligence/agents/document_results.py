"""Native result shapes and in-memory operations for project knowledge tools."""
from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatchcase
from functools import cache
from typing import TypedDict


class FileData(TypedDict):
    content: str
    encoding: str
    created_at: str
    modified_at: str


class FileInfo(TypedDict, total=False):
    path: str
    is_dir: bool
    size: int
    modified_at: str


class GrepMatch(TypedDict):
    path: str
    line: int
    text: str


@dataclass
class ReadResult:
    error: str | None = None
    file_data: FileData | None = None
    total_lines: int | None = None
    start_line: int | None = None
    end_line: int | None = None
    next_offset: int | None = None
    no_lines_requested: bool = False


@dataclass
class WriteResult:
    error: str | None = None
    path: str | None = None


@dataclass
class EditResult:
    error: str | None = None
    path: str | None = None
    occurrences: int | None = None


@dataclass
class LsResult:
    error: str | None = None
    entries: list[FileInfo] | None = None


@dataclass
class GlobResult:
    error: str | None = None
    matches: list[FileInfo] | None = None
    truncated: bool = False
    truncation_reason: str | None = None


@dataclass
class GrepResult:
    error: str | None = None
    matches: list[GrepMatch] | None = None
    truncated: bool = False


def slice_read_response(file: FileData, offset: int, limit: int) -> ReadResult:
    content = file["content"]
    if not content.strip():
        return ReadResult(file_data=file)
    if limit <= 0:
        return ReadResult(file_data={**file, "content": ""}, no_lines_requested=True)
    offset = max(0, offset)
    lines = content.splitlines(keepends=True)
    total = len(lines)
    if offset >= total:
        return ReadResult(error=f"Line offset {offset} exceeds file length ({total} lines)")
    end = min(offset + limit, total)
    window = "".join(lines[offset:end]).replace("\r\n", "\n").replace("\r", "\n")
    return ReadResult(file_data={**file, "content": window}, total_lines=total,
                      start_line=offset + 1, end_line=end, next_offset=end if end < total else None)


def perform_string_replacement(content: str, old: str, new: str, replace_all: bool) -> tuple[str, int] | str:
    if not old:
        return "Error: old_string must not be empty"
    count = content.count(old)
    if count == 0:
        return f"Error: String not found in file: '{old}'"
    if count > 1 and not replace_all:
        return f"Error: String matches {count} places; add context or use replace_all"
    return content.replace(old, new), count


def _root(path: str | None) -> str:
    parts = (path or "").strip("/").split("/")
    if ".." in parts or "\\" in (path or ""):
        raise ValueError("Use a project-relative document path")
    relative = "/".join(part for part in parts if part not in ("", "."))
    return f"/{relative}/" if relative else "/"


def _matcher(pattern: str):
    if not pattern or len(pattern) > 1024 or "\\" in pattern or ".." in pattern.split("/"):
        raise ValueError("Use a project-relative glob pattern")
    if "/" not in pattern:
        return lambda path: fnmatchcase(path.rsplit("/", 1)[-1], pattern)

    glob_parts = pattern.removeprefix("/").split("/")

    def matches(path: str) -> bool:
        path_parts = path.split("/")

        @cache
        def walk(i: int, j: int) -> bool:
            if i == len(glob_parts):
                return j == len(path_parts)
            if glob_parts[i] == "**":
                return walk(i + 1, j) or (j < len(path_parts) and walk(i, j + 1))
            return (j < len(path_parts) and fnmatchcase(path_parts[j], glob_parts[i])
                    and walk(i + 1, j + 1))

        return walk(0, 0)

    return matches


def document_glob(files: dict[str, FileData], pattern: str, path: str | None) -> GlobResult:
    try:
        prefix, matches = _root(path), _matcher(pattern)
    except ValueError as exc:
        return GlobResult(error=str(exc))
    ordered = sorted(files, key=lambda p: (files[p]["modified_at"], p), reverse=True)
    return GlobResult(matches=[
        {"path": p, "is_dir": False, "size": len(files[p]["content"].encode("utf-8"))}
        for p in ordered if p.startswith(prefix) and matches(p[len(prefix):])
    ])


def document_grep(files: dict[str, FileData], pattern: str, path: str | None, glob: str | None,
                  max_count: int | None = None) -> GrepResult:
    try:
        prefix, matches = _root(path), _matcher(glob) if glob else (lambda _: True)
    except ValueError as exc:
        return GrepResult(error=str(exc))
    exact = prefix.rstrip("/")
    single_file = bool(path and not path.endswith("/") and exact in files)
    results: list[GrepMatch] = []
    for key, file in files.items():
        if single_file:
            if key != exact or not matches(key.rsplit("/", 1)[-1]):
                continue
        elif not key.startswith(prefix) or not matches(key[len(prefix):]):
            continue
        for row, line in enumerate(file["content"].splitlines(), 1):
            if pattern in line:
                if max_count is not None and len(results) >= max_count:
                    return GrepResult(matches=results, truncated=True)
                results.append({"path": key, "line": row, "text": line})
    return GrepResult(matches=results)
