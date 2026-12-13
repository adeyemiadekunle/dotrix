"""Deterministic Python CI test shard selector for `.github/workflows/ci.yml`."""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GROUPS = ("unit", "integration-1", "integration-2", "integration-3")
INTEGRATION_SHARDS = 3
BACKEND_TARGET = "apps/backend/tests"


def select_shard(group: str, targets: list[str], *, root: Path = ROOT) -> list[str]:
    """Return the test paths for `group` from the affected `targets`."""
    if group not in GROUPS:
        raise ValueError(f"Unknown Python CI group: {group}")
    selected: list[str] = []
    if group == "unit":
        for target in targets:
            if target == BACKEND_TARGET:
                backend_dir = root / BACKEND_TARGET
                unit_dir = backend_dir / "unit"
                if unit_dir.is_dir():
                    selected.append(f"{BACKEND_TARGET}/unit")
                if backend_dir.is_dir():
                    for path in sorted(backend_dir.rglob("test_*.py")):
                        rel = path.relative_to(backend_dir)
                        if rel.parts[0] not in {"unit", "integration"}:
                            selected.append(path.relative_to(root).as_posix())
            elif target:
                selected.append(target)
        return selected

    shard_index = int(group.removeprefix("integration-")) - 1
    if BACKEND_TARGET not in targets:
        return []
    integration_dir = root / BACKEND_TARGET / "integration"
    files = sorted(integration_dir.rglob("test_*.py"))
    return [path.relative_to(root).as_posix() for idx, path in enumerate(files) if idx % INTEGRATION_SHARDS == shard_index]


def main() -> int:
    parser = argparse.ArgumentParser(description="Select Python CI test paths for a matrix shard.")
    parser.add_argument("--group", required=True, choices=GROUPS)
    parser.add_argument("--targets", required=True)
    args = parser.parse_args()
    targets = [t for t in args.targets.split() if t]
    for path in select_shard(args.group, targets):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
