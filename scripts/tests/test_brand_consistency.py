"""Keep display identity aligned without renaming runtime contracts."""

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class BrandConsistencyTests(unittest.TestCase):
    def test_display_constants(self):
        for path in (
            "packages/ui/src/lib/brand.ts",
            "apps/site/src/brand.ts",
            "apps/desktop/src/brand.ts",
        ):
            with self.subTest(path=path):
                source = (ROOT / path).read_text(encoding="utf-8")
                values = re.findall(r'^export const PRODUCT_NAME = "([^"]+)";$', source, re.MULTILINE)
                self.assertEqual(values, ["Kunl"])

        path = "packages/engine/src/dotrix_engine/brand.py"
        tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
        values = [
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "PRODUCT_NAME" for target in node.targets)
        ]
        self.assertEqual(values, ["Kunl"])
