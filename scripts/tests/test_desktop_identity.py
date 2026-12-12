"""Protect released desktop identity until an upgrade migration is verified."""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class DesktopIdentityTests(unittest.TestCase):
    def test_legacy_installer_contract(self):
        package = json.loads((ROOT / "apps/desktop/package.json").read_text(encoding="utf-8"))
        build = package["build"]
        self.assertEqual(package["name"], "@dotrix/desktop")
        self.assertEqual(build["appId"], "app.dotrix.desktop")
        self.assertEqual(build["productName"], "dotrix")
        self.assertEqual(build["executableName"], "dotrix")
        self.assertEqual(build["nsis"]["shortcutName"], "dotrix")
        self.assertEqual(build["win"]["artifactName"], "dotrix-${version}-windows-x64-setup.${ext}")
        self.assertFalse(build["nsis"]["perMachine"])
        self.assertTrue(any(item["from"] == "resources/dotrix" and item["to"] == "dotrix" for item in build["extraResources"]))
        self.assertIn(
            {"provider": "github", "owner": "adeyemiadekunle", "repo": "dotrix", "releaseType": "release"},
            build["publish"],
        )
