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
            ["packages/engine/tests", "packages/execution/tests", "apps/cli/tests", "apps/backend/tests/unit"],
        )

    def test_non_backend_targets_leave_integration_shards_empty(self) -> None:
        for group in ("integration-1", "integration-2", "integration-3"):
            self.assertEqual(select_shard(group, ["apps/cli/tests", "packages/engine/tests"]), [])
