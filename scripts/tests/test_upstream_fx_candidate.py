"""Offline tests for the candidate artifact resolver."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import platform
import subprocess
import tarfile
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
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
        self.assertEqual((dest / "LICENSE").stat().st_mode & 0o777, 0o644)

    def test_host_detection(self):
        for system, machine, expected in (
            ("darwin", "arm64", "darwin-arm64"),
            ("darwin", "x86_64", "darwin-x64"),
            ("linux", "aarch64", "linux-arm64"),
            ("linux", "AMD64", "linux-x64"),
            ("win32", "AMD64", None),
            ("linux", "riscv64", None),
            ("freebsd", "amd64", None),
        ):
            with (
                self.subTest(system=system, machine=machine),
                patch.object(resolver.sys, "platform", system),
                patch.object(platform, "machine", return_value=machine),
            ):
                if expected is None:
                    with self.assertRaisesRegex(ValueError, "No upstream candidate"):
                        resolver.host_platform()
                else:
                    self.assertEqual(resolver.host_platform(), expected)

    def test_redirect_rejects_other_origins_before_request(self):
        handler = resolver.ReleaseRedirectHandler()
        request = resolver.urllib.request.Request("https://github.com/release")
        trusted = "https://release-assets.githubusercontent.com/example"
        self.assertEqual(handler.redirect_request(request, None, 302, "", {}, trusted).full_url, trusted)
        for target in (
            "http://release-assets.githubusercontent.com/example",
            "https://unrelated.example/file",
            "https://github.com@unrelated.example/file",
        ):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "download origin"):
                handler.redirect_request(request, None, 302, "", {}, target)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires a POSIX cache")
    def test_cache_rejects_symlink_and_fifo(self):
        cached = self.root / "cached"
        archive = self.root / "archive"
        cached.symlink_to(self.archive([("fx", b"fixture")]))
        with self.assertRaises(OSError):
            resolver.copy_cached(cached, archive)
        cached.unlink()
        os.mkfifo(cached)
        with self.assertRaisesRegex(ValueError, "Invalid cached"):
            resolver.copy_cached(cached, archive)
        self.assertFalse(archive.exists())

    def test_download_rejects_truncated_body(self):
        with patch.object(resolver.urllib.request, "build_opener") as build:
            response = build.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.headers = {"Content-Length": "10"}
            response.read1.side_effect = [b"partial", b""]
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                resolver.download("https://github.com/release", self.root / "partial")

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

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW"), "requires a POSIX cache")
    def test_cache_is_reverified_and_version_checked(self):
        archive = self.archive([(name, b"fixture") for name in sorted(resolver.FILES)])
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"version": "1.2.3", "artifacts": {"linux-x64": {
            "archive": "fx-linux-x86_64.tar.gz",
            "executable_sha256": hashlib.sha256(b"fixture").hexdigest(),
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
            patch.object(resolver.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "1.2.3\n", "")) as run,
        ):
            result = resolver.resolve(cache, self.root / "out")
            self.assertTrue(result.is_file())
            download.assert_not_called()
            self.assertEqual(run.call_args.kwargs["env"]["FX_AUTO_UPGRADE"], "0")
            run.return_value.stdout = "wrong"
            with self.assertRaisesRegex(ValueError, "version mismatch"):
                resolver.resolve(cache, self.root / "wrong")
            self.assertFalse((self.root / "wrong").exists())
            changed_pin = json.loads(manifest.read_text(encoding="utf-8"))
            changed_pin["artifacts"]["linux-x64"]["executable_sha256"] = "0" * 64
            manifest.write_text(json.dumps(changed_pin), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "executable digest mismatch"):
                resolver.resolve(cache, self.root / "wrong-executable")
            self.assertFalse((self.root / "wrong-executable").exists())
            cached.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                resolver.resolve(cache, self.root / "corrupt")
            self.assertFalse((self.root / "corrupt").exists())

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW"), "requires a POSIX cache")
    def test_concurrent_resolves_publish_complete_cache_and_one_install(self):
        archive = self.archive([(name, b"fixture") for name in sorted(resolver.FILES)])
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"version": "1.2.3", "artifacts": {"linux-x64": {
            "archive": "fx-linux-x86_64.tar.gz",
            "executable_sha256": hashlib.sha256(b"fixture").hexdigest(),
            "sha256": digest,
        }}}), encoding="utf-8")
        output = self.root / "out"
        cache = self.root / "cache"
        def interrupted_download(url, dest):
            dest.write_bytes(b"partial")
            raise TimeoutError("interrupted")

        with (
            patch.object(resolver, "MANIFEST", manifest),
            patch.object(resolver, "host_platform", return_value="linux-x64"),
            patch.object(resolver, "download", side_effect=interrupted_download),
            self.assertRaisesRegex(TimeoutError, "interrupted"),
        ):
            resolver.resolve(cache, output)
        self.assertFalse(output.exists())
        self.assertEqual(list(cache.iterdir()), [])

        with (
            patch.object(resolver, "MANIFEST", manifest),
            patch.object(resolver, "host_platform", return_value="linux-x64"),
            patch.object(resolver, "download", side_effect=lambda url, dest: dest.write_bytes(archive.read_bytes())),
            patch.object(resolver.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "1.2.3\n", "")),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            futures = [pool.submit(resolver.resolve, cache, output) for _ in range(2)]
            errors = [future.exception(timeout=10) for future in futures]
        self.assertEqual(errors.count(None), 1)
        self.assertIsInstance(next(error for error in errors if error), OSError)
        self.assertEqual({p.name for p in output.iterdir()}, resolver.FILES)
        self.assertEqual((cache / f"{digest}.tar.gz").read_bytes(), archive.read_bytes())
