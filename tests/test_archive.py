import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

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

    def data_fetch(self, origin, **kwargs):
        return download(origin + "/playback/presentation/2.3/" + MEETING,
                        self.output, approved_origin=origin, data_only=True, **kwargs)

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

    def test_first_snapshot_crash_temporary_recovers_without_state(self):
        for resume in (False, True):
            with self.subTest(resume=resume):
                if self.output.exists():
                    shutil.rmtree(self.output)
                self.output.mkdir()
                temp = self.output / (".download-state.json." + "c" * 16 + ".tmp")
                temp.write_bytes(b"partial")
                with recording_server() as (origin, _):
                    self.fetch(origin, resume=resume)
                self.assertFalse(temp.exists())
                self.assertEqual(verify(self.output), [])

    def test_verify_ignores_only_regular_single_link_crash_temporaries(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
        temp = self.output / ("manifest.json." + "d" * 16 + ".tmp")
        temp.write_bytes(b"partial")
        self.assertEqual(verify(self.output), [])
        target = self.root / "outside"
        target.write_bytes(b"outside")
        temp.unlink()
        temp.symlink_to(target)
        self.assertTrue(verify(self.output))
        self.assertEqual(target.read_bytes(), b"outside")

    def test_resume_cleans_transfer_transients_and_preserves_receipts(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
            transfer = self.output / ".transfer"
            key = "a" * 64
            temp = transfer / (key + ".json." + "b" * 16 + ".tmp")
            generated = transfer / (key + ".generated")
            unpaired = transfer / (key + ".part")
            receipt = transfer / ("c" * 64 + ".json")
            paired = transfer / ("c" * 64 + ".part")
            unknown = transfer / "notes.txt"
            for path in (temp, generated, unpaired, receipt, paired, unknown):
                path.write_bytes(b"x")
            self.fetch(origin, resume=True)
        self.assertFalse(temp.exists())
        self.assertFalse(generated.exists())
        self.assertFalse(unpaired.exists())
        self.assertTrue(receipt.exists())
        self.assertTrue(paired.exists())
        self.assertTrue(unknown.exists())
        self.assertEqual(verify(self.output), [])

    def test_resume_cleans_crash_left_root_temporaries(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
            first = self.output / (".download-state.json." + "a" * 16 + ".tmp")
            second = self.output / ("manifest.json." + "b" * 16 + ".tmp")
            first.write_bytes(b"partial")
            second.write_bytes(b"partial")
            self.fetch(origin, resume=True)
        self.assertFalse(first.exists())
        self.assertFalse(second.exists())
        self.assertEqual(verify(self.output), [])

    def test_verify_and_pack_obey_an_exclusive_archive_lock(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
        target = self.root / "export.zip"
        script = (
            'from pathlib import Path\nimport sys\n'
            'from bbb_presentation_downloader.locking import file_lock\n'
            'with file_lock(Path(sys.argv[1])):\n'
            ' print("locked", flush=True)\n'
            ' sys.stdin.read()\n'
        )
        process = subprocess.Popen([sys.executable, "-c", script, str(self.output / ".download.lock")],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(process.stdout.readline().strip(), "locked")
            with self.assertRaises(ArchiveError):
                verify(self.output)
            with self.assertRaises(ArchiveError):
                pack(self.output, target)
        finally:
            process.terminate()
            process.communicate(timeout=10)
        self.assertFalse(target.exists())
        self.assertEqual(verify(self.output), [])
        pack(self.output, target)
        self.assertTrue(target.is_file())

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

    def test_media_disguised_as_html_or_empty_is_removed(self):
        for name, body in (("video/webcams.webm", b"<html><script>alert(1)</script></html>"),
                           ("video/webcams.webm", b""),
                           ("deskshare/deskshare.mp4", b"<svg xmlns=\"http://www.w3.org/2000/svg\"/>"),
                           ("deskshare/deskshare.mp4", b"<html><body>ftyp</body></html>")):
            with self.subTest(name=name, body=body):
                if self.output.exists():
                    shutil.rmtree(self.output)
                files = dict(FILES, **{name: body})
                with recording_server(files) as (origin, _):
                    result = self.fetch(origin)
                self.assertEqual(result["status"], "incomplete")
                self.assertFalse((self.output / "recording" / name).exists())

    def test_valid_mp4_signature_is_accepted(self):
        files = dict(FILES, **{"deskshare/deskshare.mp4": b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00\x00\x00\x00\x08"})
        with recording_server(files) as (origin, _):
            result = self.fetch(origin)
        self.assertEqual(result["status"], "complete", result["issues"])
        self.assertTrue((self.output / "recording/deskshare/deskshare.mp4").is_file())

    def test_mp4_with_leading_free_box_is_accepted(self):
        free = b"\x00\x00\x00\x54free" + b"\x00" * 76
        files = dict(FILES, **{"deskshare/deskshare.mp4": free + b"\x00\x00\x00\x10ftypmp42\x00\x00\x00\x00"})
        with recording_server(files) as (origin, _):
            result = self.fetch(origin)
        self.assertEqual(result["status"], "complete", result["issues"])
        self.assertTrue((self.output / "recording/deskshare/deskshare.mp4").is_file())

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

    def test_data_only_download_has_no_player_and_packs_v2(self):
        with recording_server() as (origin, _), patch(
                "bbb_presentation_downloader.player.ensure_player",
                side_effect=AssertionError("data-only must not install a player")):
            result = self.data_fetch(origin)
        self.assertEqual(result["schema_version"], 2)
        self.assertEqual(result["data_contract"], "bbb-playback-data-v1")
        self.assertNotIn("player", result)
        for name in ("play.py", "Play.bat", "Play.command", "Play.sh", "runtime", "LICENSE"):
            self.assertFalse((self.output / name).exists(), name)
        self.assertEqual(verify(self.output), [])
        target = self.root / "data-only.zip"
        pack(self.output, target)
        with zipfile.ZipFile(target) as archive:
            names = set(archive.namelist())
        self.assertEqual(names, {"manifest.json"} | {entry["path"] for entry in result["files"]})
        self.assertFalse(any(name.startswith(("runtime/", "recording/static/")) for name in names))

    def test_generated_v1_runtime_includes_import_module(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
        result = subprocess.run([sys.executable, "-B", str(self.output / "play.py"), "--help"],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("ModuleNotFoundError", result.stderr)

    def test_data_only_inventories_allowed_orphans_on_resume(self):
        with recording_server() as (origin, _):
            self.data_fetch(origin)
            orphan = self.output / "recording/presentation/orphan.png"
            orphan.write_bytes(b"orphan")
            state_path = self.output / ".download-state.json"
            state = json.loads(state_path.read_text())
            state["owned_files"].append("recording/presentation/orphan.png")
            state_path.write_text(json.dumps(state))
            second = self.data_fetch(origin, resume=True)
        self.assertEqual(second["status"], "complete")
        self.assertTrue(any(entry["path"] == "recording/presentation/orphan.png" for entry in second["files"]))
        self.assertEqual(verify(self.output), [])

    def test_data_only_removes_nested_index_and_marks_incomplete(self):
        files = dict(FILES)
        files["notes.html"] = b'<html><body><img src="presentation/index.html"></body></html>'
        files["presentation/index.html"] = b'<html>bad</html>'
        with recording_server(files) as (origin, _):
            result = self.data_fetch(origin)
        self.assertEqual(result["status"], "incomplete")
        self.assertFalse((self.output / "recording/presentation/index.html").exists())
        self.assertEqual(verify(self.output), [])
        self.assertTrue(any("presentation/index.html" in issue for issue in result["issues"]))

    def test_data_only_rejects_player_dir(self):
        with recording_server() as (origin, _), self.assertRaises(ArchiveError):
            self.data_fetch(origin, player_dir=self.player)

    def test_data_only_rejects_resources_outside_contract(self):
        files = dict(FILES)
        files["notes.html"] = b'<html><body><img src="static/private.png"></body></html>'
        files["static/private.png"] = b"private"
        with recording_server(files) as (origin, _):
            result = self.data_fetch(origin)
        self.assertEqual(result["status"], "incomplete")
        self.assertFalse((self.output / "recording/static/private.png").exists())
        self.assertEqual(verify(self.output), [])
        self.assertTrue(any("static/private.png" in issue for issue in result["issues"]))

    def test_data_only_resume_rejects_format_changes(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
            with self.assertRaises(ArchiveError):
                self.data_fetch(origin, resume=True)
            self.assertEqual(json.loads((self.output / "manifest.json").read_text())["schema_version"], 1)
        other = self.root / "data"
        with recording_server() as (origin, _):
            download(origin + "/playback/presentation/2.3/" + MEETING, other,
                     approved_origin=origin, data_only=True)
            with self.assertRaises(ArchiveError):
                download(origin + "/playback/presentation/2.3/" + MEETING, other,
                         player_dir=self.player, approved_origin=origin, resume=True)

    def test_pack_detects_member_changed_after_verification(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
        target = self.root / "changed.zip"
        media = self.output / "recording/video/webcams.webm"
        original_bytes = media.read_bytes()
        original_verify = verify

        def mutate(root, budget=None, manifest=None):
            result = original_verify(root, budget, manifest)
            media.write_bytes(b"X" * len(original_bytes))
            return result

        with patch("bbb_presentation_downloader.archive.verify", side_effect=mutate), \
                self.assertRaises(ArchiveError):
            pack(self.output, target)
        self.assertFalse(target.exists())
        self.assertEqual(list(self.root.glob("changed.zip.*.tmp")), [])

    def test_pack_final_verification_failure_leaves_no_archive(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
        target = self.root / "failed.zip"
        with patch("bbb_presentation_downloader.archive._verify_archive",
                   side_effect=ArchiveError("synthetic verification failure")), \
                self.assertRaises(ArchiveError):
            pack(self.output, target)
        self.assertFalse(target.exists())
        self.assertEqual(list(self.root.glob("failed.zip.*.tmp")), [])

    def test_pack_writes_the_validated_manifest_snapshot(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
        manifest = self.output / "manifest.json"
        original_bytes = manifest.read_bytes()
        target = self.root / "snapshot.zip"
        original_verify = verify

        def replace_manifest(root, budget=None, manifest_data=None):
            result = original_verify(root, budget, manifest_data)
            manifest.write_bytes(b'{"schema_version": 99}')
            return result

        with patch("bbb_presentation_downloader.archive.verify", side_effect=replace_manifest):
            pack(self.output, target)
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(archive.read("manifest.json"), original_bytes)

    @unittest.skipUnless(os.name == "posix", "POSIX special-file semantics")
    def test_manifest_fifo_is_rejected_without_blocking(self):
        source = self.root / "fifo-source"
        source.mkdir()
        os.mkfifo(source / "manifest.json")
        script = ("from bbb_presentation_downloader.archive import load_manifest\n"
                  "import sys\nload_manifest(sys.argv[1])\n")
        result = subprocess.run([sys.executable, "-B", "-c", script, str(source)],
                                capture_output=True, text=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)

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
