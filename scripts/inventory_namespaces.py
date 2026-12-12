"""Read-only inventory of Kunl namespace migration candidates."""

import re
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NPM = re.compile(r"@dotrix/[a-zA-Z0-9_-]+")
PYTHON = re.compile(r"\bdotrix(?:[-_](?:engine|execution|backend|cli|workspace))?\b")
TEXT_SUFFIXES = {
    ".json", ".yaml", ".yml", ".toml", ".lock", ".ts", ".tsx", ".js",
    ".mjs", ".cjs", ".py", ".css", ".md", ".sh", ".ps1", ".html",
}
SPECIAL_NAMES = {"Dockerfile", "Makefile", "Containerfile"}


def main() -> None:
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    npm_counts = Counter()
    python_counts = Counter()
    for name in sorted(filter(None, tracked)):
        path = ROOT / name
        if path.suffix not in TEXT_SUFFIXES and path.name not in SPECIAL_NAMES:
            continue
        if path.is_symlink() or not path.is_file():
            continue
        try:
            source = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        npm = Counter(NPM.findall(source))
        python = Counter(PYTHON.findall(source))
        npm_counts.update(npm)
        python_counts.update(python)
        if npm or python:
            print(f"{name}: npm={dict(npm)} legacy={dict(python)}")
    print(f"NPM totals: {dict(npm_counts)}")
    print(f"Legacy token totals (classification required): {dict(python_counts)}")


if __name__ == "__main__":
    main()
