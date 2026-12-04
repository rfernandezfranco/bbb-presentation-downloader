import hashlib
import io
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import tarfile
import unittest
import zipfile

from tools import bundle_player, verify_player_rebuild
from tools.build_player import write_source_archive


class PlayerBuildTests(unittest.TestCase):
    def test_source_archive_is_byte_deterministic_and_canonical(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            entries = [("z.js", b"z", 0o644), ("run.sh", b"run", 0o755)]
            first = root / "a.tar"
            second = root / "b.tar"
            write_source_archive(first, entries)
            write_source_archive(second, entries)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertFalse(first.read_bytes().startswith(b"\x1f\x8b"))
            with tarfile.open(first, "r") as archive:
                members = archive.getmembers()
            self.assertEqual([item.name for item in members],
                             ["bbb-playback/run.sh", "bbb-playback/z.js"])
            self.assertEqual([item.mode for item in members], [0o755, 0o644])
            self.assertTrue(all(item.mtime == 0 and item.uid == 0 and item.gid == 0
                                and item.uname == "" and item.gname == "" for item in members))

    def test_shipped_source_archive_lock_is_not_self_referential(self):
        root = Path(__file__).resolve().parent.parent
        with zipfile.ZipFile(root / "bbb_presentation_downloader/resources/player.zip") as archive:
            self.assertFalse(any(name.endswith(".tar.gz") for name in archive.namelist()))
            self.assertTrue(all(info.compress_type == zipfile.ZIP_STORED
                                for info in archive.infolist()))
            source = archive.read("sources/bbb-playback.tar")
            self.assertFalse(source.startswith(b"\x1f\x8b"))
            outer_lock = json.loads(archive.read("sources/player-lock.json"))
        with tarfile.open(fileobj=io.BytesIO(source), mode="r") as tar:
            lock = json.loads(tar.extractfile("bbb-playback/player-lock.json").read())
        self.assertNotIn("source_archive_sha256", lock["player"])
        self.assertNotIn("source_archive_sha256", outer_lock["player"])
        current = json.loads((root / "tools/player-lock.json").read_text())
        current["player"].pop("source_archive_sha256", None)
        self.assertEqual(lock, current)
        self.assertEqual(outer_lock, current)

    def test_verifier_accepts_pinned_bundle_and_rejects_source_tamper(self):
        root = Path(__file__).resolve().parent.parent
        with TemporaryDirectory() as temporary:
            work = Path(temporary)
            build = work / "build"
            bundle = work / "bundle"
            (build / "sources").mkdir(parents=True)
            bundle.mkdir()
            with zipfile.ZipFile(root / "bbb_presentation_downloader/resources/player.zip") as archive:
                source = archive.read("sources/bbb-playback.tar")
            (build / "sources/bbb-playback.tar").write_bytes(source)
            shutil.copyfile(root / "bbb_presentation_downloader/resources/player.zip", bundle / "player.zip")
            shutil.copyfile(root / "bbb_presentation_downloader/resources/player-bundle.json",
                            bundle / "player-bundle.json")
            args = ["--build", str(build), "--bundle", str(bundle),
                    "--lock", str(root / "tools/player-lock.json"),
                    "--metadata", str(root / "bbb_presentation_downloader/resources/player-bundle.json")]
            self.assertEqual(verify_player_rebuild.main(args), 0)
            self.assertEqual(verify_player_rebuild.main(
                args + ["--other-build", str(build)]), 1)
            other = work / "other"
            shutil.copytree(build, other / "build")
            shutil.copytree(bundle, other / "bundle")
            (other / "build/sources/bbb-playback.tar").write_bytes(source + b"x")
            self.assertEqual(verify_player_rebuild.main(
                args + ["--other-build", str(other / "build"),
                        "--other-bundle", str(other / "bundle")]), 1)
            pin = work / "player.py"
            pin_text = (root / "bbb_presentation_downloader/player.py").read_text()
            pin.write_text(pin_text.replace(
                "52c48a852e71a5e57f634406460f5ae8c4d3654a419a09e85f2d7b9f08c08ddc", "0" * 64))
            self.assertEqual(verify_player_rebuild.main(args + ["--pin", str(pin)]), 1)
            pin.write_text(pin_text.replace("'version': '5.5.0', ", ""))
            self.assertEqual(verify_player_rebuild.main(args + ["--pin", str(pin)]), 1)
            pin.write_text(pin_text.replace("'sha256': '52c48a852e71a5e57f634406460f5ae8c4d3654a419a09e85f2d7b9f08c08ddc'",
                                            "'sha256': '52c48a852e71a5e57f634406460f5ae8c4d3654a419a09e85f2d7b9f08c08ddc', 'extra': 1"))
            self.assertEqual(verify_player_rebuild.main(args + ["--pin", str(pin)]), 1)
            (build / "sources/bbb-playback.tar").write_bytes(source + b"x")
            self.assertEqual(verify_player_rebuild.main(args), 1)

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
            (source / "sources/bbb-playback.tar").write_bytes(b"source")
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
