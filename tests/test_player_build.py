import gzip
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import tarfile
import unittest
import zipfile

from tools import bundle_player
from tools.build_player import write_source_archive


class PlayerBuildTests(unittest.TestCase):
    def test_source_archive_is_byte_deterministic_and_canonical(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            entries = [("z.js", b"z", 0o644), ("run.sh", b"run", 0o755)]
            first = root / "a.tar.gz"
            second = root / "b.tar.gz"
            write_source_archive(first, entries)
            write_source_archive(second, entries)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertEqual(first.read_bytes()[:10][4:8], b"\x00\x00\x00\x00")
            with tarfile.open(first, "r:gz") as archive:
                members = archive.getmembers()
            self.assertEqual([item.name for item in members],
                             ["bbb-playback/run.sh", "bbb-playback/z.js"])
            self.assertEqual([item.mode for item in members], [0o755, 0o644])
            self.assertTrue(all(item.mtime == 0 and item.uid == 0 and item.gid == 0
                                and item.uname == "" and item.gname == "" for item in members))

    def test_shipped_source_archive_lock_is_not_self_referential(self):
        root = Path(__file__).resolve().parent.parent
        with zipfile.ZipFile(root / "bbb_presentation_downloader/resources/player.zip") as archive:
            source = archive.read("sources/bbb-playback.tar.gz")
            outer_lock = json.loads(archive.read("sources/player-lock.json"))
        with tarfile.open(fileobj=io.BytesIO(source), mode="r:gz") as tar:
            lock = json.loads(tar.extractfile("bbb-playback/player-lock.json").read())
        self.assertNotIn("source_archive_sha256", lock["player"])
        self.assertNotIn("source_archive_sha256", outer_lock["player"])
        current = json.loads((root / "tools/player-lock.json").read_text())
        current["player"].pop("source_archive_sha256", None)
        self.assertEqual(lock, current)
        self.assertEqual(outer_lock, current)

    def test_bundle_is_byte_deterministic_and_stored(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "player"
            source.mkdir()
            (source / "index.html").write_text("<html></html>")
            lock = json.loads((Path(__file__).resolve().parent.parent / "tools/player-lock.json").read_text())
            (source / "player.json").write_text(json.dumps({
                "standalone": True, "revision": lock["player"]["revision"],
                "version": lock["player"]["version"],
                "adaptation": lock["player"]["adaptation"],
                "overrides_sha256": lock["player"]["overrides_sha256"],
            }))
            (source / "sources").mkdir()
            (source / "sources/bbb-playback.tar.gz").write_bytes(b"source")
            (source / "sources/bbb-playback-LICENSE").write_bytes(b"license")
            first = root / "first"
            second = root / "second"
            bundle_player.bundle(source, first)
            bundle_player.bundle(source, second)
            self.assertEqual((first / "player.zip").read_bytes(), (second / "player.zip").read_bytes())
            self.assertEqual((first / "player-bundle.json").read_bytes(),
                             (second / "player-bundle.json").read_bytes())
            with zipfile.ZipFile(first / "player.zip") as archive:
                self.assertTrue(all(info.compress_type == zipfile.ZIP_STORED
                                    and info.date_time == (1980, 1, 1, 0, 0, 0)
                                    for info in archive.infolist()))
