import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bbb_presentation_downloader.archive import download, verify, pack
from bbb_presentation_downloader.errors import ArchiveError
from bbb_presentation_downloader.locking import file_lock
from tests.support import FILES, MEETING, recording_server


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.player = self.root / "player"
        self.player.mkdir()
        (self.player / "index.html").write_text('<html><body>synthetic player</body></html>')
        (self.player / "player.json").write_text(json.dumps({"name": "test-player", "revision": "synthetic", "standalone": True}))
        self.output = self.root / "archive"

    def fetch(self, origin, **kwargs):
        return download(origin + "/playback/presentation/2.3/" + MEETING,
                        self.output, player_dir=self.player, approved_origin=origin, **kwargs)

    def test_downloads_dependencies_preserves_bytes_and_verifies(self):
        with recording_server() as (origin, requests):
            result = self.fetch(origin)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["compatibility"], "unverified")
        for name, body in FILES.items():
            self.assertEqual((self.output / "recording" / name).read_bytes(), body)
        self.assertEqual(verify(self.output), [])
        self.assertTrue((self.output / "play.py").is_file())
        for name in ("Play.bat", "Play.command", "Play.sh"):
            self.assertTrue((self.output / name).is_file())
        self.assertNotIn(origin, (self.output / "manifest.json").read_text())

    def test_missing_referenced_resource_cannot_be_a_complete_archive(self):
        files = dict(FILES)
        del files["presentation/demo/slide-1.png"]
        with recording_server(files) as (origin, _):
            result = self.fetch(origin)
        self.assertEqual(result["status"], "incomplete")
        self.assertTrue(result["issues"])

    def test_default_download_manages_the_player_destination_and_resumption(self):
        with recording_server() as (origin, requests), patch("bbb_presentation_downloader.player.ensure_player", return_value=self.player), patch("bbb_presentation_downloader.paths.default_library", return_value=self.root / "automatic"):
            url = origin + "/presentation/" + MEETING
            self.assertEqual(download(url, approved_origin=origin)["status"], "complete")
            requests.clear()
            self.assertEqual(download(url, approved_origin=origin)["status"], "complete")
        self.assertFalse(any(path.endswith("webcams.webm") for path, _ in requests))
        self.assertEqual(len(list((self.root / "automatic").glob("Recording-*"))), 1)

    def test_optional_404_is_absent_but_403_is_a_failure(self):
        files = dict(FILES, **{"notes.html": (403,)})
        with recording_server(files) as (origin, _):
            result = self.fetch(origin)
        self.assertEqual(result["status"], "incomplete")
        self.assertIn("polls.json", result["absent"])
        self.assertTrue(any("notes.html" in issue for issue in result["issues"]))

    def test_tldraw_and_layout_are_preserved_and_version_is_evidence(self):
        files = dict(FILES, **{"tldraw.json": b'{"bbb_version":"4.0.0"}', "layout.xml": b'<recording><event timestamp="0" show_screenshare="false" /></recording>'})
        with recording_server(files) as (origin, _):
            result = self.fetch(origin)
        self.assertEqual(result["server_version"], "4.0.0")
        self.assertIn("tldraw", result["capabilities"])
        self.assertIn("layout", result["capabilities"])

    def test_active_screenshare_requires_matching_media(self):
        files = dict(FILES, **{"deskshare.xml": b'<recording><event start_timestamp="1" stop_timestamp="5" /></recording>'})
        with recording_server(files) as (origin, _):
            result = self.fetch(origin)
        self.assertEqual(result["status"], "incomplete")

    def test_external_videos_do_not_leak_tokens_or_claim_autonomy(self):
        files = dict(FILES, **{"external_videos.json": b'[{"external_video_url":"https://video.example.org/watch?token=secret"}]'})
        with recording_server(files) as (origin, _):
            result = self.fetch(origin)
        self.assertEqual(result["status"], "incomplete")
        self.assertNotIn("secret", (self.output / "manifest.json").read_text())

    def test_verify_detects_tampering_extra_files_and_symlinks(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
        media = self.output / "recording/video/webcams.webm"
        media.write_bytes(b"corrupt")
        self.assertTrue(verify(self.output))
        media.unlink()
        media.symlink_to(self.root / "outside")
        self.assertTrue(verify(self.output))

    def test_refuses_existing_unrelated_output_and_player_collisions(self):
        self.output.mkdir()
        marker = self.output / "user.txt"
        marker.write_text("keep")
        with recording_server() as (origin, _), self.assertRaises(ArchiveError):
            self.fetch(origin)
        self.assertEqual(marker.read_text(), "keep")
        (self.player / "metadata.xml").write_text("not recording data")
        with recording_server() as (origin, _), self.assertRaises(ArchiveError):
            download(origin + "/presentation/" + MEETING, self.root / "other", player_dir=self.player, approved_origin=origin)

    def test_manifest_path_traversal_is_rejected(self):
        self.output.mkdir()
        (self.output / "manifest.json").write_text(json.dumps({"schema_version": 1, "files": [{"path": "../outside", "size": 0, "sha256": "0" * 64}]}))
        self.assertTrue(verify(self.output))

    def test_resume_refuses_to_adopt_unrelated_files(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
            extra = self.output / "recording/user-owned.txt"
            extra.write_text("private")
            with self.assertRaises(ArchiveError):
                self.fetch(origin, resume=True)
        self.assertEqual(extra.read_text(), "private")
        self.assertNotIn("user-owned.txt", (self.output / "manifest.json").read_text())

    def test_resume_refuses_files_added_at_previously_absent_resource_paths(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
            extra = self.output / "recording/notes.html"
            extra.write_text("private notes")
            with self.assertRaises(ArchiveError):
                self.fetch(origin, resume=True)
        self.assertEqual(extra.read_text(), "private notes")
        self.assertFalse(any(entry["path"] == "recording/notes.html" for entry in json.loads((self.output / "manifest.json").read_text())["files"]))

    def test_resume_reuses_verified_files_and_obeys_destination_lock(self):
        with recording_server() as (origin, requests):
            self.fetch(origin)
            requests.clear()
            result = self.fetch(origin, resume=True)
            self.assertEqual(result["status"], "complete")
            self.assertFalse(any(path.endswith("webcams.webm") for path, _ in requests))
            self.assertEqual(verify(self.output), [])
            with file_lock(self.output / ".download.lock"):
                with self.assertRaises(ArchiveError):
                    self.fetch(origin, resume=True)
            # A leftover lock file does not prevent a retry after the owner exits.
            self.assertEqual(self.fetch(origin, resume=True)["status"], "complete")

    def test_resume_recovers_completed_transfer_before_ownership_was_recorded(self):
        with recording_server() as (origin, requests):
            self.fetch(origin)
            state_path = self.output / ".download-state.json"
            state = json.loads(state_path.read_text())
            state["owned_files"].remove("recording/video/webcams.webm")
            state_path.write_text(json.dumps(state))
            requests.clear()
            result = self.fetch(origin, resume=True)
        self.assertEqual(result["status"], "complete")
        self.assertFalse(any(path.endswith("webcams.webm") for path, _ in requests))
        self.assertEqual(verify(self.output), [])

    def test_recovery_receipt_does_not_adopt_modified_unknown_content(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
            state_path = self.output / ".download-state.json"
            state = json.loads(state_path.read_text())
            state["owned_files"].remove("recording/video/webcams.webm")
            state_path.write_text(json.dumps(state))
            media = self.output / "recording/video/webcams.webm"
            media.write_bytes(b"different unowned data")
            with self.assertRaises(ArchiveError):
                self.fetch(origin, resume=True)
        self.assertEqual(media.read_bytes(), b"different unowned data")

    def test_pack_contains_only_verified_files_and_does_not_overwrite(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
        target = self.root / "backup.zip"
        pack(self.output, target)
        self.assertTrue(target.is_file())
        with self.assertRaises(ArchiveError):
            pack(self.output, target)
        (self.output / "recording/extra.txt").write_text("not in inventory")
        self.assertTrue(verify(self.output))

    @unittest.skipUnless(os.name == 'posix', 'POSIX permission semantics')
    def test_download_and_export_create_only_private_new_data(self):
        previous = os.umask(0)
        try:
            with recording_server() as (origin, _):
                self.fetch(origin)
            target = self.root / 'private.zip'
            pack(self.output, target)
        finally:
            os.umask(previous)
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        for path in [self.output, *self.output.rglob('*')]:
            with self.subTest(path=path.relative_to(self.root)):
                self.assertEqual(path.stat().st_mode & 0o077, 0)


if __name__ == "__main__":
    unittest.main()
