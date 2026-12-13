"""Tests for scripts/ci_python_shard.py."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from ci_python_shard import select_shard  # noqa: E402


class CiPythonShardTests(unittest.TestCase):
    def test_integration_shards_partition_every_file_without_overlap(self) -> None:
        all_files = sorted(p.name for p in (ROOT / "apps/backend/tests/integration").glob("test_*.py"))
        seen: list[str] = []
        for group in ("integration-1", "integration-2", "integration-3"):
            shard = select_shard(group, ["packages/engine/tests", "apps/backend/tests"])
            self.assertTrue(shard, f"expected non-empty shard for {group}")
            seen.extend(Path(p).name for p in shard)
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(sorted(seen), all_files)

    def test_unit_group_includes_non_backend_and_backend_unit(self) -> None:
        targets = ["packages/engine/tests", "packages/execution/tests", "apps/cli/tests", "apps/backend/tests"]
        self.assertEqual(
            select_shard("unit", targets),
            [
                "packages/engine/tests",
                "packages/execution/tests",
                "apps/cli/tests",
                "apps/backend/tests/unit",
                "apps/backend/tests/test_specialist_read_permissions.py",
            ],
        )

    def test_all_shards_cover_entire_backend_test_tree_without_overlap(self) -> None:
        expected = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "apps/backend/tests").rglob("test_*.py"))
        covered: list[str] = []
        for group in ("unit", "integration-1", "integration-2", "integration-3"):
            for entry in select_shard(group, ["apps/backend/tests"]):
                path = ROOT / entry
                if path.is_dir():
                    covered.extend(p.relative_to(ROOT).as_posix() for p in sorted(path.rglob("test_*.py")))
                else:
                    covered.append(entry)
        self.assertEqual(len(covered), len(set(covered)))
        self.assertEqual(sorted(covered), expected)

    def test_non_backend_targets_leave_integration_shards_empty(self) -> None:
        for group in ("integration-1", "integration-2", "integration-3"):
            self.assertEqual(select_shard(group, ["apps/cli/tests", "packages/engine/tests"]), [])
