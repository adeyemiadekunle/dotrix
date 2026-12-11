"""Resolve a pinned upstream fx candidate for compatibility testing only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

MANIFEST = Path(__file__).with_name("upstream-fx.json")
if not MANIFEST.is_file():
    MANIFEST = Path(__file__).resolve().parents[3] / "packages/engine/src/dotrix_engine/runtimes/upstream-fx.json"
FILES = {"fx", "LICENSE", "THIRD_PARTY_NOTICES.md"}
MAX_ARCHIVE = 128 * 1024 * 1024
MAX_EXTRACTED = 256 * 1024 * 1024
DOWNLOAD_TIMEOUT = 60
RELEASE_HOSTS = {"github.com", "release-assets.githubusercontent.com"}


def check_release_url(url: str) -> None:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in RELEASE_HOSTS:
        raise ValueError("Unexpected upstream release download origin")


class ReleaseRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        check_release_url(newurl)
        return super().redirect_request(request, fp, code, msg, headers, newurl)


def host_platform() -> str:
    cpu = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(
        platform.machine().lower()
    )
    if sys.platform not in {"linux", "darwin"} or cpu is None:
        raise ValueError("No upstream candidate for this platform")
    return f"{sys.platform}-{cpu}"


def verify(archive: Path, expected: str, *, label: str = "archive") -> None:
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"Upstream fx {label} digest mismatch")


def extract(archive: Path, dest: Path) -> None:
    seen: set[str] = set()
    total = 0
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if member.name not in FILES or member.name in seen or member.type not in {
                tarfile.REGTYPE, tarfile.AREGTYPE,
            } or member.sparse is not None or member.size < 0:
                raise ValueError("Unexpected upstream fx archive entry")
            total += member.size
            if total > MAX_EXTRACTED:
                raise ValueError("Upstream fx archive exceeds extraction limit")
            source = tar.extractfile(member)
            if source is None:
                raise ValueError("Missing archive data")
            target = dest / member.name
            with source, target.open("xb") as output:
                shutil.copyfileobj(source, output)
            target.chmod(0o755 if member.name == "fx" else 0o644)
            seen.add(member.name)
    if seen != FILES:
        raise ValueError("Missing upstream fx executable or license notices")


def download(url: str, dest: Path) -> None:
    check_release_url(url)
    opener = urllib.request.build_opener(ReleaseRedirectHandler())
    deadline = time.monotonic() + DOWNLOAD_TIMEOUT
    with opener.open(url, timeout=DOWNLOAD_TIMEOUT) as response, dest.open("xb") as output:
        if response.status != 200:
            raise ValueError("Unexpected upstream release HTTP status")
        length = response.headers.get("Content-Length")
        if length is not None and not (0 <= int(length) <= MAX_ARCHIVE):
            raise ValueError("Upstream fx archive exceeds download limit")
        total = 0
        while True:
            # read1 returns available bytes without waiting to fill the requested size.
            chunk = response.read1(1024 * 1024)
            if time.monotonic() > deadline:
                raise TimeoutError("Upstream fx download timed out")
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_ARCHIVE:
                raise ValueError("Upstream fx archive exceeds download limit")
            output.write(chunk)
        if length is not None and total != int(length):
            raise ValueError("Incomplete upstream fx archive download")


def copy_cached(cached: Path, archive: Path) -> bool:
    try:
        fd = os.open(cached, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return False
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_ARCHIVE:
            raise ValueError("Invalid cached upstream fx archive file")
        with archive.open("xb") as output:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                if output.tell() + len(chunk) > MAX_ARCHIVE:
                    raise ValueError("Cached upstream fx archive exceeds download limit")
                output.write(chunk)
    return True


def resolve(cache: Path, out: Path) -> Path:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    version = manifest["version"]
    pin = manifest["artifacts"][host_platform()]
    expected = pin["sha256"]
    expected_executable = pin["executable_sha256"]
    if any(not re.fullmatch(r"[a-f0-9]{64}", digest) for digest in (expected, expected_executable)):
        raise ValueError("Invalid pinned digest")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Invalid pinned version")
    archive_name = pin["archive"]
    if not re.fullmatch(r"fx-[a-z0-9_-]+\.tar\.gz", archive_name):
        raise ValueError("Invalid upstream release archive name")
    url = f"https://github.com/vercel-labs/fx/releases/download/v{version}/{archive_name}"
    cache.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() or out.is_symlink():
        raise FileExistsError("Candidate output must not already exist")
    cached = cache / f"{expected}.tar.gz"
    with tempfile.TemporaryDirectory(dir=cache) as scratch:
        archive = Path(scratch) / "release.tar.gz"
        downloaded = not copy_cached(cached, archive)
        if downloaded:
            download(url, archive)
        if archive.stat().st_size > MAX_ARCHIVE:
            raise ValueError("Upstream fx archive exceeds download limit")
        verify(archive, expected)
        if downloaded:
            # Publish once without replacing another resolver's verified archive.
            cache_copy = Path(scratch) / "cache.tar.gz"
            shutil.copyfile(archive, cache_copy)
            cache_copy.chmod(0o600)
            try:
                os.link(cache_copy, cached)
            except FileExistsError:
                pass
        with tempfile.TemporaryDirectory(dir=out.parent) as workspace:
            candidate = Path(workspace) / "candidate"
            candidate.mkdir()
            extract(archive, candidate)
            verify(candidate / "fx", expected_executable, label="executable")
            home = Path(workspace) / "home"
            home.mkdir()
            result = subprocess.run(
                [str((candidate / "fx").resolve()), "--version"],
                cwd=home,
                env={"HOME": str(home.resolve()), "PATH": os.defpath, "FX_AUTO_UPGRADE": "0"},
                capture_output=True,
                text=True,
                timeout=30,
                check=True,
            )
            if result.stdout.strip() != version:
                raise ValueError("Upstream fx version mismatch")
            candidate.rename(out)
    return out / "fx"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(resolve(args.cache.resolve(), args.out.absolute()))


if __name__ == "__main__":
    main()
