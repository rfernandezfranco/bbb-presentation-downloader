import hashlib
import json
import os
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.request import urlopen
import zipfile

from bbb_presentation_downloader.archive import download, load_manifest, pack, playback_data, verify
from bbb_presentation_downloader.errors import ArchiveError, OperationCancelled
from bbb_presentation_downloader.limits import Budget, Limits
from bbb_presentation_downloader.importer import import_recording
from bbb_presentation_downloader.app import AppError, AppState
from tests.support import MEETING, recording_server


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.library = self.root / "library"
        self.player = self.root / "player"
        self.player.mkdir()
        (self.player / "index.html").write_text('<html>Player</html>')
        (self.player / "player.json").write_text(json.dumps({"standalone": True, "revision": "fixture"}))

    def fixture(self, data_only=False, suffix=""):
        name = ("source-v2" if data_only else "source-v1") + suffix
        source = self.root / name
        with recording_server() as (origin, _):
            download(origin + "/playback/presentation/2.3/" + MEETING, source,
                     player_dir=None if data_only else self.player,
                     approved_origin=origin, data_only=data_only)
        target = self.root / (name + ".zip")
        pack(source, target)
        return source, target

    def assert_imported_data_only(self, identifier):
        folder = self.library / ("Recording-" + identifier)
        manifest = load_manifest(folder)
        self.assertEqual(manifest["schema_version"], 2)
        self.assertEqual(manifest["compatibility"], "unverified")
        self.assertEqual(manifest["offline_audit"], "unverified")
        self.assertNotIn("player", manifest)
        self.assertEqual(verify(folder), [])
        self.assertTrue(playback_data(manifest))
        for name in ("play.py", "Play.bat", "Play.command", "Play.sh", "runtime", "LICENSE"):
            self.assertFalse((folder / name).exists(), name)
        self.assertFalse((folder / "recording/index.html").exists())
        return folder, manifest

    def test_import_cleans_stale_staging_before_publishing(self):
        source, _ = self.fixture(data_only=True)
        stale = self.library / (".import-" + "a" * 16)
        stale.mkdir(parents=True)
        (stale / "junk").write_bytes(b"x")
        legacy = self.library / ".import-legacy"
        legacy.mkdir()
        identifier = import_recording(source, self.library)
        self.assertFalse(stale.exists())
        self.assertTrue(legacy.exists())
        self.assertIn(identifier, [path.name[len("Recording-"):]
                                   for path in self.library.glob("Recording-*")])

    def test_imports_v1_zip_as_data_only_without_executing_embedded_code(self):
        _, source = self.fixture()
        identifier = import_recording(source, self.library)
        self.assert_imported_data_only(identifier)
        with patch("bbb_presentation_downloader.app.ensure_player", return_value=self.player), \
                patch("bbb_presentation_downloader.app.player_hashes", return_value={}):
            state = AppState(self.library)
            try:
                playback = state.playback(identifier)
                with urlopen(playback) as response:
                    self.assertIn(b"Player", response.read())
            finally:
                state.close()

    def test_imports_v2_and_v1_zip_and_extracted_folder(self):
        source, archive = self.fixture(data_only=True)
        identifier = import_recording(archive, self.library)
        self.assert_imported_data_only(identifier)
        identifier = import_recording(source, self.library)
        self.assert_imported_data_only(identifier)
        v1_source, _ = self.fixture()
        identifier = import_recording(v1_source, self.library)
        self.assert_imported_data_only(identifier)
        self.assertEqual(len(list(self.library.glob("Recording-*"))), 3)

    def test_rejects_declared_hash_mismatch_and_deep_paths(self):
        source, _ = self.fixture(data_only=True)
        data = source / "recording/presentation/demo/slide-1.png"
        data.write_bytes(b"modified")
        with self.assertRaises(ArchiveError):
            import_recording(source, self.library)
        self.assertEqual(list(self.library.glob("Recording-*")), [])
        source, _ = self.fixture(data_only=True, suffix="-deep")
        name = "presentation/" + "/".join(["a"] * 33) + "/extra.png"
        path = source / "recording" / name
        path.parent.mkdir(parents=True)
        body = b"deep"
        path.write_bytes(body)
        manifest_path = source / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["files"].append({"path": "recording/" + name, "size": len(body),
                                  "sha256": hashlib.sha256(body).hexdigest(), "kind": "recording"})
        manifest_path.write_text(json.dumps(manifest))
        with self.assertRaises(ArchiveError):
            import_recording(source, self.library)
        self.assertEqual(list(self.library.glob("Recording-*")), [])

    def test_import_revalidates_declared_documents(self):
        source, _ = self.fixture(data_only=True)
        body = b'[{"locale":"es","x":' + b'[' * 34 + b'0' + b']' * 34 + b'}]'
        (source / "recording/captions.json").write_bytes(body)
        manifest_path = source / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["files"] = [entry for entry in manifest["files"] if entry["path"] != "recording/captions.json"]
        manifest["files"].append({"path": "recording/captions.json", "size": len(body),
                                  "sha256": hashlib.sha256(body).hexdigest(), "kind": "recording"})
        manifest_path.write_text(json.dumps(manifest))
        with self.assertRaises(ArchiveError):
            import_recording(source, self.library)
        self.assertEqual(list(self.library.glob("Recording-*")), [])

    def test_playback_rejects_tampered_declared_document(self):
        source, _ = self.fixture(data_only=True)
        body = b'[{"locale":"es"}]'
        (source / "recording/captions.json").write_bytes(body)
        manifest_path = source / "manifest.json"
        source_manifest = json.loads(manifest_path.read_text())
        source_manifest["files"] = [entry for entry in source_manifest["files"] if entry["path"] != "recording/captions.json"]
        source_manifest["files"].append({"path": "recording/captions.json", "size": len(body),
                                         "sha256": hashlib.sha256(body).hexdigest(), "kind": "recording"})
        manifest_path.write_text(json.dumps(source_manifest))
        identifier = import_recording(source, self.library)
        folder, manifest = self.assert_imported_data_only(identifier)
        body = b'[{"locale":"es","x":' + b'[' * 34 + b'0' + b']' * 34 + b'}]'
        path = folder / "recording/captions.json"
        path.write_bytes(body)
        entry = next(item for item in manifest["files"] if item["path"] == "recording/captions.json")
        entry["size"] = len(body)
        entry["sha256"] = hashlib.sha256(body).hexdigest()
        (folder / "manifest.json").write_text(json.dumps(manifest))
        state = AppState(self.library)
        try:
            with self.assertRaises(AppError):
                state.playback(identifier)
        finally:
            state.close()

    def test_zip_import_revalidates_declared_documents(self):
        source, _ = self.fixture(data_only=True)
        body = b'[{"locale":"es","x":' + b'[' * 34 + b'0' + b']' * 34 + b'}]'
        (source / "recording/captions.json").write_bytes(body)
        manifest_path = source / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["files"] = [entry for entry in manifest["files"] if entry["path"] != "recording/captions.json"]
        manifest["files"].append({"path": "recording/captions.json", "size": len(body),
                                  "sha256": hashlib.sha256(body).hexdigest(), "kind": "recording"})
        manifest_path.write_text(json.dumps(manifest))
        archive = self.root / "revalidate.zip"
        pack(source, archive)
        with self.assertRaises(ArchiveError):
            import_recording(archive, self.library)
        self.assertEqual(list(self.library.glob("Recording-*")), [])
        self.assertEqual(list(self.library.glob(".import-*")), [])

    def test_zip_rejects_nfc_nfd_and_case_alias_entries(self):
        for index, (first, second) in enumerate(
                (("recording/presentation/caf\u00e9.png", "recording/presentation/cafe\u0301.png"),
                 ("recording/Presentation/SAME.PNG", "recording/presentation/same.png"))):
            _, archive = self.fixture(data_only=True, suffix="-alias" + str(index))
            with zipfile.ZipFile(archive, "a") as zipped:
                zipped.writestr(first, b"alias")
                zipped.writestr(second, b"alias")
            with self.assertRaisesRegex(ArchiveError, "duplicate paths"):
                import_recording(archive, self.library)
            self.assertEqual(list(self.library.glob("Recording-*")), [])
            self.assertEqual(list(self.library.glob(".import-*")), [])

    def test_maps_zip_metadata_errors(self):
        _, source = self.fixture(data_only=True)
        for error in (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid"), NotImplementedError()):
            with self.subTest(error=type(error).__name__),                     patch("bbb_presentation_downloader.importer.zipfile.ZipFile", side_effect=error),                     self.assertRaises(ArchiveError):
                import_recording(source, self.library)
            self.assertEqual(list(self.library.glob("Recording-*")), [])

    def test_budget_resource_limit_is_enforced(self):
        _, source = self.fixture(data_only=True)
        with self.assertRaises(ArchiveError):
            import_recording(source, self.library, limits=Limits(max_resources=1))
        self.assertEqual(list(self.library.glob("Recording-*")), [])

    def test_external_budget_is_caller_owned_and_cancellation_prevents_publication(self):
        source, _ = self.fixture(data_only=True)
        budget = Budget(Limits())
        try:
            identifier = import_recording(source, self.library, budget=budget)
            budget.check()
            self.assertIn(identifier, [path.name[len("Recording-"):]
                                       for path in self.library.glob("Recording-*")])
        finally:
            budget.close()
        budget = Budget(Limits())
        budget.cancel()
        with self.assertRaises(OperationCancelled):
            import_recording(source, self.library, budget=budget)
        budget.close()
        self.assertEqual(len(list(self.library.glob("Recording-*"))), 1)
        self.assertEqual(list(self.library.glob(".import-*")), [])

    def test_publish_does_not_replace_an_existing_recording(self):
        source, _ = self.fixture(data_only=True)
        target = self.library / ("Recording-" + "a" * 16)
        target.mkdir(parents=True)
        with patch("bbb_presentation_downloader.importer.secrets.token_hex", return_value="a" * 16):
            with self.assertRaises(ArchiveError):
                import_recording(source, self.library)
        self.assertEqual(list(target.iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "POSIX special-file semantics")
    def test_rejects_folder_special_data(self):
        source, _ = self.fixture(data_only=True)
        data = source / "recording/presentation/demo/slide-1.png"
        data.unlink()
        os.mkfifo(data)
        with self.assertRaises(ArchiveError):
            import_recording(source, self.library)
        self.assertEqual(list(self.library.glob("Recording-*")), [])

    @unittest.skipUnless(os.name == "posix", "POSIX special-file semantics")
    def test_rejects_folder_special_manifest(self):
        source, _ = self.fixture()
        (source / "manifest.json").unlink()
        os.mkfifo(source / "manifest.json")
        with self.assertRaises(ArchiveError):
            import_recording(source, self.library)
        self.assertEqual(list(self.library.glob("Recording-*")), [])

    def test_rejects_traversal_symlink_duplicate_and_extra_data(self):
        _, source = self.fixture()
        cases = []
        with zipfile.ZipFile(source) as original:
            for kind in ("traversal", "symlink", "duplicate", "extra", "method"):
                target = self.root / (kind + ".zip")
                with zipfile.ZipFile(target, "w") as bad:
                    for info in original.infolist():
                        bad.writestr(info.filename, original.read(info))
                    if kind == "traversal":
                        bad.writestr("../escape.txt", b"escape")
                    elif kind == "symlink":
                        info = zipfile.ZipInfo("recording/presentation/link.png")
                        info.external_attr = (stat.S_IFLNK | 0o777) << 16
                        bad.writestr(info, b"target")
                    elif kind == "duplicate":
                        bad.writestr("recording/metadata.xml", b"<recording/>")
                    elif kind == "extra":
                        bad.writestr("recording/presentation/extra.png", b"extra")
                    elif kind == "method":
                        info = zipfile.ZipInfo("recording/presentation/method.png")
                        info.compress_type = zipfile.ZIP_BZIP2
                        bad.writestr(info, b"method")
                cases.append(target)
        for target in cases:
            with self.subTest(kind=target.stem), self.assertRaises(ArchiveError):
                import_recording(target, self.library)
            self.assertEqual(list(self.library.glob("Recording-*")), [])
            self.assertEqual(list(self.library.glob(".import-*")), [])

    def test_rejects_unsupported_contract_and_incomplete_package(self):
        _, source = self.fixture(data_only=True)
        for kind in ("contract", "incomplete"):
            target = self.root / (kind + ".zip")
            with zipfile.ZipFile(source) as original, zipfile.ZipFile(target, "w") as bad:
                for info in original.infolist():
                    if info.filename == "manifest.json":
                        data = json.loads(original.read(info))
                        if kind == "contract":
                            data["data_contract"] = "unsupported"
                        else:
                            data["status"] = "incomplete"
                        bad.writestr(info, json.dumps(data).encode())
                    else:
                        bad.writestr(info, original.read(info))
            with self.subTest(kind=kind), self.assertRaises(ArchiveError):
                import_recording(target, self.library)
            self.assertEqual(list(self.library.glob("Recording-*")), [])

    def test_rejects_folder_symlinks(self):
        source, _ = self.fixture()
        link = source / "recording/presentation/link.png"
        link.symlink_to(source / "recording/presentation/demo/slide-1.png")
        with self.assertRaises(ArchiveError):
            import_recording(source, self.library)
        self.assertEqual(list(self.library.glob("Recording-*")), [])


if __name__ == "__main__":
    unittest.main()
