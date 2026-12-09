import hashlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from bbb_presentation_downloader.errors import ArchiveError
from bbb_presentation_downloader.player import ensure_player, player_hashes, player_inventory


class PlayerTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def bundle(self, extra=None):
        content = {"index.html": b"<html>Offline player</html>",
                   "player.json": json.dumps({"standalone": True, "revision": "test-revision"}).encode(),
                   "static/player.js": b"/* local player */"}
        content.update(extra or {})
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            for name, body in content.items():
                archive.writestr(name, body)
        payload = stream.getvalue()
        metadata = {"schema_version": 1, "revision": "test-revision", "version": "fixture",
                    "size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
        return payload, metadata

    def install(self, payload, metadata):
        def resource(package, name):
            return payload if name == "player.zip" else json.dumps(metadata).encode()
        with patch("bbb_presentation_downloader.player.resources.read_binary", side_effect=resource), \
                patch('bbb_presentation_downloader.player.BUNDLE_PIN', {key: metadata[key] for key in ('revision', 'version', 'size', 'sha256')}):
            return ensure_player(self.root / "cache")

    def test_extracts_and_reuses_the_included_player_without_build_tools(self):
        payload, metadata = self.bundle()
        with patch("subprocess.run", side_effect=AssertionError("No build tools")), patch("urllib.request.urlopen", side_effect=AssertionError("No network")):
            player = self.install(payload, metadata)
            before = (player / "index.html").stat().st_mtime_ns
            self.assertEqual(self.install(payload, metadata), player)
        self.assertEqual((player / "index.html").read_bytes(), b"<html>Offline player</html>")
        self.assertEqual((player / "index.html").stat().st_mtime_ns, before)
        self.assertEqual(player_inventory(player), frozenset({"index.html", "player.json", "static/player.js"}))

    def test_hashes_match_the_pinned_bundle_and_reject_tampering(self):
        payload, metadata = self.bundle()
        def resource(package, name):
            return payload if name == "player.zip" else json.dumps(metadata).encode()
        with patch("bbb_presentation_downloader.player.resources.read_binary", side_effect=resource), \
                patch('bbb_presentation_downloader.player.BUNDLE_PIN', {key: metadata[key] for key in ('revision', 'version', 'size', 'sha256')}):
            player = ensure_player(self.root / "cache")
            hashes = player_hashes(player)
            self.assertEqual(set(hashes), {"index.html", "player.json", "static/player.js"})
            (player / "static/player.js").write_text("evil")
            with self.assertRaises(ArchiveError):
                player_hashes(player)

    def test_rejects_bundle_tampering_before_extracting(self):
        payload, metadata = self.bundle()
        with self.assertRaises(ArchiveError):
            self.install(payload + b"tampered", metadata)
        self.assertFalse((self.root / "cache").exists())

    def test_rejects_unsafe_archive_paths(self):
        for name in ("../outside", "/absolute", "folder/../../escape", "C:/escape", "CON"):
            payload, metadata = self.bundle({name: b"unsafe"})
            with self.subTest(name=name), self.assertRaises(ArchiveError):
                self.install(payload, metadata)
        self.assertFalse((self.root / "outside").exists())

    def test_repairs_modified_cache_without_discarding_extra_files(self):
        payload, metadata = self.bundle()
        player = self.install(payload, metadata)
        (player / "index.html").write_text("modified")
        (player / "personal.txt").write_text("preserve")
        repaired = self.install(payload, metadata)
        self.assertEqual((repaired / "index.html").read_bytes(), b"<html>Offline player</html>")
        self.assertFalse((repaired / "personal.txt").exists())
        preserved = list((self.root / "cache").glob("*.preserved-*/personal.txt"))
        self.assertEqual(len(preserved), 1)
        self.assertEqual(preserved[0].read_text(), "preserve")

    def test_rejects_symlink_cache_and_mismatched_player_revision(self):
        payload, metadata = self.bundle()
        cache = self.root / "cache"
        cache.mkdir()
        outside = self.root / "outside"
        outside.mkdir()
        (cache / metadata["sha256"]).symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ArchiveError):
            self.install(payload, metadata)
        self.assertEqual(list(outside.iterdir()), [])
        metadata["revision"] = "different"
        with self.assertRaises(ArchiveError):
            self.install(payload, metadata)


    def test_ensure_player_cleans_current_preparing_staging(self):
        import hashlib
        from bbb_presentation_downloader import player as player_module
        metadata = player_module._bundle()[0]
        cache = self.root / "cache"
        player_module.ensure_player(cache)
        stale = cache / ("preparing-" + metadata["sha256"] + "-" + "a" * 16)
        stale.mkdir()
        (stale / "junk").write_bytes(b"x")
        legacy = cache / ("preparing-" + "a" * 16)
        legacy.mkdir()
        player_module.ensure_player(cache)
        self.assertFalse(stale.exists())
        self.assertTrue(legacy.exists())
        self.assertTrue((cache / metadata["sha256"]).is_dir())


    @unittest.skipUnless(os.name == "posix", "requires POSIX symlinks")
    def test_player_matching_uses_held_cache_root(self):
        from bbb_presentation_downloader import player as player_module
        from bbb_presentation_downloader.storage import StorageRoot
        metadata, files = player_module._bundle()
        cache = self.root / "cache"
        player_module.ensure_player(cache)
        moved = self.root / "moved"
        outside = self.root / "outside"
        outside.mkdir()
        with StorageRoot(cache) as storage:
            os.rename(cache, moved)
            cache.symlink_to(outside, target_is_directory=True)
            self.assertTrue(player_module._matches(
                storage, metadata["sha256"], files))
            (moved / metadata["sha256"] / "index.html").write_bytes(b"tampered")
            self.assertFalse(player_module._matches(
                storage, metadata["sha256"], files))


if __name__ == "__main__":
    unittest.main()
