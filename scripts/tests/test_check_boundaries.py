import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]


def _load_boundaries():
    spec = importlib.util.spec_from_file_location("check_boundaries", SCRIPTS / "check_boundaries.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


boundaries = _load_boundaries()


class CheckBoundariesTests(unittest.TestCase):
    def test_real_repository_passes(self) -> None:
        self.assertEqual(boundaries.main(), 0)

    def test_detects_forbidden_package_dependency(self) -> None:
        found = boundaries.violations("import dotrix_backend.core.settings\n", {"dotrix_backend"})
        self.assertEqual(found, [(1, "dotrix_backend.core.settings")])

    def test_rejects_unmapped_backend_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dotrix_backend"
            (root / "modules" / "brand_new").mkdir(parents=True)
            errors = boundaries.backend_domain_violations(
                root,
                domains={"issues": "planning"},
                allowed={"planning": {"planning"}},
                allowlist=set(),
            )
            self.assertEqual(len(errors), 1)
            self.assertIn("unmapped module", errors[0])

    def test_rejects_disallowed_cross_domain_and_core_imports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dotrix_backend"
            (root / "core").mkdir(parents=True)
            (root / "modules" / "issues").mkdir(parents=True)
            (root / "modules" / "coding").mkdir(parents=True)
            (root / "core" / "bad.py").write_text("from dotrix_backend.modules.issues import service\n")
            (root / "modules" / "issues" / "service.py").write_text("from dotrix_backend.modules.coding import runner\n")
            errors = boundaries.backend_domain_violations(
                root,
                domains={"issues": "planning", "coding": "execution"},
                allowed={"planning": {"planning"}, "execution": {"execution"}},
                allowlist=set(),
            )
            self.assertEqual(len(errors), 2)
            self.assertIn("core cannot import modules.issues", errors[0])
            self.assertIn("disallowed planning -> execution import", errors[1])

    def test_allowlist_permits_known_edge_and_rejects_stale_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dotrix_backend"
            (root / "modules" / "issues").mkdir(parents=True)
            (root / "modules" / "coding").mkdir(parents=True)
            (root / "modules" / "issues" / "service.py").write_text("from dotrix_backend.modules.coding import runner\n")
            domains = {"issues": "planning", "coding": "execution"}
            allowed = {"planning": {"planning"}, "execution": {"execution"}}

            ok = boundaries.backend_domain_violations(
                root,
                domains=domains,
                allowed=allowed,
                allowlist={("modules/issues/service.py", "coding")},
            )
            self.assertEqual(ok, [])

            stale = boundaries.backend_domain_violations(
                root,
                domains=domains,
                allowed=allowed,
                allowlist={("modules/issues/service.py", "coding"), ("modules/old/x.py", "coding")},
            )
            self.assertEqual(len(stale), 1)
            self.assertIn("stale BACKEND_DOMAIN_ALLOWLIST", stale[0])

    def test_detects_parent_package_and_relative_parent_imports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dotrix_backend"
            (root / "core").mkdir(parents=True)
            (root / "modules" / "issues").mkdir(parents=True)
            (root / "modules" / "coding").mkdir(parents=True)
            (root / "core" / "bad_parent.py").write_text("from dotrix_backend.modules import issues\n")
            (root / "modules" / "issues" / "service.py").write_text("from .. import coding\n")
            (root / "modules" / "issues" / "abs_parent.py").write_text("from dotrix_backend.modules import coding\n")
            errors = boundaries.backend_domain_violations(
                root,
                domains={"issues": "planning", "coding": "execution"},
                allowed={"planning": {"planning"}, "execution": {"execution"}},
                allowlist=set(),
            )
            self.assertEqual(len(errors), 3)
            self.assertTrue(any("core cannot import modules.issues" in e for e in errors))
            self.assertEqual(sum("disallowed planning -> execution import (modules.coding)" in e for e in errors), 2)


if __name__ == "__main__":
    unittest.main()
