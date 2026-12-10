"""Offline tests for the candidate artifact resolver."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / "apps/cli/scripts/resolve_upstream_fx.py"
spec = importlib.util.spec_from_file_location("resolve_upstream_fx", SCRIPT)
assert spec is not None and spec.loader is not None
resolver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(resolver)


class UpstreamFxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def archive(self, entries):
        path = self.root / "fixture.tar.gz"
        with tarfile.open(path, "w:gz") as tar:
            for name, data in entries:
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))
        return path

    def test_extract_and_verify(self):
        archive = self.archive([(name, b"fixture") for name in sorted(resolver.FILES)])
        resolver.verify(archive, hashlib.sha256(archive.read_bytes()).hexdigest())
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            resolver.verify(archive, "0" * 64)
        dest = self.root / "dest"
        dest.mkdir()
        resolver.extract(archive, dest)
        self.assertEqual({p.name for p in dest.iterdir()}, resolver.FILES)
        self.assertEqual((dest / "fx").stat().st_mode & 0o777, 0o755)

    def test_reject_traversal_duplicate_and_missing(self):
        for entries in [[("../escape", b"x")], [("fx", b"x"), ("fx", b"x")], [("fx", b"x")]]:
            with self.subTest(entries=entries), tempfile.TemporaryDirectory(dir=self.root) as dest:
                with self.assertRaises(ValueError):
                    resolver.extract(self.archive(entries), Path(dest))
        self.assertFalse((self.root / "escape").exists())

    def test_reject_links(self):
        archive = self.root / "link.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            entry = tarfile.TarInfo("fx")
            entry.type = tarfile.SYMTYPE
            entry.linkname = "/bin/sh"
            tar.addfile(entry)
        dest = self.root / "dest"
        dest.mkdir()
        with self.assertRaises(ValueError):
            resolver.extract(archive, dest)

    def test_cache_is_reverified_and_version_checked(self):
        archive = self.archive([(name, b"fixture") for name in sorted(resolver.FILES)])
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"version": "0.0.20", "artifacts": {"linux-x64": {
            "url": "https://github.com/vercel-labs/fx/releases/download/v0.0.20/fx-linux-x86_64.tar.gz",
            "sha256": digest,
        }}}), encoding="utf-8")
        cache = self.root / "cache"
        cache.mkdir()
        cached = cache / f"{digest}.tar.gz"
        cached.write_bytes(archive.read_bytes())
        with (
            patch.object(resolver, "MANIFEST", manifest),
            patch.object(resolver, "host_platform", return_value="linux-x64"),
            patch.object(resolver, "download") as download,
            patch.object(resolver.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "0.0.20\n", "")) as run,
        ):
            result = resolver.resolve(cache, self.root / "out")
            self.assertTrue(result.is_file())
            download.assert_not_called()
            self.assertEqual(run.call_args.kwargs["env"]["FX_AUTO_UPGRADE"], "0")
            run.return_value.stdout = "wrong"
            with self.assertRaisesRegex(ValueError, "version mismatch"):
                resolver.resolve(cache, self.root / "wrong")
            self.assertFalse((self.root / "wrong").exists())
            cached.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                resolver.resolve(cache, self.root / "corrupt")
            self.assertFalse((self.root / "corrupt").exists())
