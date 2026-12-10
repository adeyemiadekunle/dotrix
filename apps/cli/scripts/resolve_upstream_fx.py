"""Resolve a pinned upstream fx candidate for compatibility testing only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

MANIFEST = Path(__file__).with_name("upstream-fx-candidate.json")
FILES = {"fx", "LICENSE", "THIRD_PARTY_NOTICES.md"}
MAX_ARCHIVE = 128 * 1024 * 1024
MAX_EXTRACTED = 256 * 1024 * 1024


def host_platform() -> str:
    cpu = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(
        platform.machine().lower()
    )
    if sys.platform not in {"linux", "darwin"} or cpu is None:
        raise ValueError("No upstream candidate for this platform")
    return f"{sys.platform}-{cpu}"


def verify(archive: Path, expected: str) -> None:
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError("Upstream fx archive digest mismatch")


def extract(archive: Path, dest: Path) -> None:
    seen: set[str] = set()
    total = 0
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if member.name not in FILES or member.name in seen or not member.isfile():
                raise ValueError("Unexpected upstream fx archive entry")
            total += member.size
            if total > MAX_EXTRACTED:
                raise ValueError("Upstream fx archive exceeds extraction limit")
            source = tar.extractfile(member)
            if source is None:
                raise ValueError("Missing archive data")
            with source, (dest / member.name).open("xb") as output:
                shutil.copyfileobj(source, output)
            seen.add(member.name)
    if seen != FILES:
        raise ValueError("Missing upstream fx executable or license notices")
    (dest / "fx").chmod(0o755)


def download(url: str, dest: Path) -> None:
    with urllib.request.urlopen(url, timeout=60) as response, dest.open("xb") as output:
        if not response.geturl().startswith("https://"):
            raise ValueError("Insecure release download")
        total = 0
        while chunk := response.read(1024 * 1024):
            total += len(chunk)
            if total > MAX_ARCHIVE:
                raise ValueError("Upstream fx archive exceeds download limit")
            output.write(chunk)


def resolve(cache: Path, out: Path) -> Path:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    version = manifest["version"]
    pin = manifest["artifacts"][host_platform()]
    expected = pin["sha256"]
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise ValueError("Invalid pinned digest")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Invalid pinned version")
    if not pin["url"].startswith(f"https://github.com/vercel-labs/fx/releases/download/v{version}/"):
        raise ValueError("Unexpected upstream release URL")
    cache.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() or out.is_symlink():
        raise FileExistsError("Candidate output must not already exist")
    cached = cache / f"{expected}.tar.gz"
    with tempfile.TemporaryDirectory(dir=cache) as scratch:
        archive = Path(scratch) / "release.tar.gz"
        if cached.exists():
            with cached.open("rb") as source, archive.open("xb") as output:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    if output.tell() + len(chunk) > MAX_ARCHIVE:
                        raise ValueError("Cached upstream fx archive exceeds download limit")
                    output.write(chunk)
        else:
            download(pin["url"], archive)
        if archive.stat().st_size > MAX_ARCHIVE:
            raise ValueError("Upstream fx archive exceeds download limit")
        verify(archive, expected)
        if not cached.exists():
            # Publish a separate cache copy; keep the verified private archive.
            cache_copy = Path(scratch) / "cache.tar.gz"
            shutil.copyfile(archive, cache_copy)
            os.replace(cache_copy, cached)
        with tempfile.TemporaryDirectory(dir=out.parent) as workspace:
            candidate = Path(workspace) / "candidate"
            candidate.mkdir()
            extract(archive, candidate)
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
