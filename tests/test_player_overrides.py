import hashlib
import io
import json
import tarfile
from pathlib import Path
import unittest
import zipfile

from bbb_presentation_downloader.player import BUNDLE_PIN
from tools.build_player import load_overrides


ROOT = Path(__file__).resolve().parent.parent


class PlayerOverrideTests(unittest.TestCase):
    def test_override_manifest_hashes_and_base_revision(self):
        manifest, files, digest = load_overrides()
        self.assertEqual(manifest["base_revision"], "a55b2d29451d3eca53796f9574dab70c69f81465")
        self.assertEqual(manifest["adaptation"], "sh06b2-content-policy-v1")
        self.assertNotEqual(manifest["adaptation"], "sh06b-sanitized-notes-chat-v1")
        self.assertIn("src/utils/sanitize.js", files)
        self.assertEqual(set(files), {item["path"] for item in manifest["files"]})
        self.assertEqual(len(digest), 64)
        for name, (body, _base) in files.items():
            self.assertEqual(hashlib.sha256(body).hexdigest(), manifest["files"][
                next(index for index, item in enumerate(manifest["files"]) if item["path"] == name)]["sha256"])

    def test_pin_lock_bundle_and_source_agree(self):
        lock = json.loads((ROOT / "tools/player-lock.json").read_text())
        metadata = json.loads((ROOT / "bbb_presentation_downloader/resources/player-bundle.json").read_text())
        for key in ("revision", "version", "adaptation", "overrides_sha256"):
            self.assertEqual(BUNDLE_PIN[key], metadata[key])
            self.assertEqual(lock["player"][key], metadata[key])
        self.assertEqual(BUNDLE_PIN["sha256"], metadata["sha256"])
        self.assertEqual(BUNDLE_PIN["size"], metadata["size"])
        with zipfile.ZipFile(ROOT / "bbb_presentation_downloader/resources/player.zip") as archive:
            self.assertIn("sources/bbb-playback.tar.gz", archive.namelist())

    def test_source_archive_contains_sanitizer_override(self):
        with zipfile.ZipFile(ROOT / "bbb_presentation_downloader/resources/player.zip") as archive:
            source = archive.read("sources/bbb-playback.tar.gz")
        with tarfile.open(fileobj=io.BytesIO(source), mode="r:gz") as tar:
            names = set(tar.getnames())
            embedded = tar.extractfile("bbb-playback/player-overrides.json").read()
            contents = {name: tar.extractfile(name).read() for name in names if name.endswith('.js')}
        manifest = json.loads((ROOT / "tools/player-overrides/manifest.json").read_text())
        self.assertEqual(embedded, (ROOT / "tools/player-overrides/manifest.json").read_bytes())
        for item in manifest["files"]:
            name = "bbb-playback/" + item["path"]
            self.assertIn(name, names)
            self.assertEqual(hashlib.sha256(contents[name]).hexdigest(), item["sha256"])
        self.assertIn("bbb-playback/src/utils/sanitize.js", names)
        self.assertIn("bbb-playback/src/components/notes/index.js", names)
