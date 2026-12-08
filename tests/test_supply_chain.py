import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from contextlib import redirect_stdout
import unittest
from unittest.mock import patch
import zipfile

from tools import package_app


class SupplyChainTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "release"
        with redirect_stdout(io.StringIO()):
            package_app.package(self.output)

    def test_release_is_byte_reproducible(self):
        second = self.root / "release-second"
        previous = os.umask(0o077)
        try:
            with redirect_stdout(io.StringIO()):
                package_app.package(second)
        finally:
            os.umask(previous)
        for path in sorted(self.output.iterdir()):
            with self.subTest(name=path.name):
                self.assertEqual(path.read_bytes(), (second / path.name).read_bytes())
                self.assertEqual(path.stat().st_mode & 0o777,
                                 (second / path.name).stat().st_mode & 0o777)

    def test_archive_metadata_is_fixed_and_ordered(self):
        application = self.output / (package_app.APP_NAME + ".pyz")
        self.assertTrue(application.read_bytes().startswith(b"#!/usr/bin/env python3\n"))
        with zipfile.ZipFile(application) as archive:
            infos = archive.infolist()
            names = [info.filename for info in infos]
            self.assertEqual(names, sorted(names, key=lambda name: name.encode("utf-8")))
            self.assertEqual(len(names), len(set(names)))
            self.assertIn("__main__.py", names)
            for info in infos:
                self.assertEqual(info.date_time, package_app.ZIP_DATE)
                self.assertEqual(info.compress_type, zipfile.ZIP_STORED)
                self.assertEqual(info.create_system, 3)
                self.assertEqual(info.flag_bits, 0)
        with zipfile.ZipFile(self.output / (package_app.APP_NAME + ".zip")) as archive:
            names = archive.namelist()
            self.assertEqual(len(names), 6)
            self.assertEqual(archive.read("BBB Presentation Downloader/BBB-Presentation-Downloader.pyz"),
                             application.read_bytes())
            self.assertEqual(archive.getinfo("BBB Presentation Downloader/READ ME.txt").date_time,
                             package_app.ZIP_DATE)
            self.assertEqual(archive.getinfo("BBB Presentation Downloader/Start.sh").external_attr >> 16,
                             0o100755)

    def test_checksums_sbom_and_unsigned_provenance_bind_the_artifacts(self):
        sums = (self.output / "SHA256SUMS").read_text().splitlines()
        names = {line.split("  ", 1)[1] for line in sums}
        self.assertEqual(names, {package_app.APP_NAME + ".pyz",
                                 package_app.APP_NAME + ".zip",
                                 package_app.APP_NAME + ".spdx.json",
                                 package_app.APP_NAME + ".provenance.json"})
        for line in sums:
            digest, name = line.split("  ", 1)
            self.assertEqual(hashlib.sha256((self.output / name).read_bytes()).hexdigest(), digest)
        provenance = json.loads((self.output / (package_app.APP_NAME + ".provenance.json")).read_text())
        self.assertEqual(provenance["claims"]["signature"], "none")
        self.assertEqual(provenance["claims"]["trust_anchor"], "none")
        self.assertEqual(provenance["claims"]["sca"], "not-run")
        self.assertEqual(provenance["claims"]["independent_rebuild"], "validated-github-actions")
        self.assertIn("commit", provenance["source"])
        self.assertEqual(provenance["player"]["bundle_sha256"],
                         json.loads((package_app.ROOT / "bbb_presentation_downloader/resources/player-bundle.json").read_text())["sha256"])
        sbom = json.loads((self.output / (package_app.APP_NAME + ".spdx.json")).read_text())
        self.assertEqual(sbom["spdxVersion"], "SPDX-2.3")
        self.assertRegex(sbom["documentNamespace"], r"^urn:uuid:")
        self.assertTrue(any(item["name"] == "bbb-playback" for item in sbom["packages"]))
        self.assertTrue(any(item["name"] == "cpython" for item in sbom["packages"]))
        self.assertEqual(len(sbom["files"]), 31)

    def test_verifier_rejects_tampered_artifact_and_existing_output_is_preserved(self):
        package_app._verify_release(self.output)
        tampered = self.root / "tampered"
        shutil.copytree(self.output, tampered)
        application = tampered / (package_app.APP_NAME + ".pyz")
        application.write_bytes(application.read_bytes() + b"x")
        with self.assertRaises(ValueError):
            package_app._verify_release(tampered)
        sentinel = self.root / "sentinel"
        sentinel.mkdir()
        (sentinel / "keep").write_text("keep")
        with self.assertRaises(ValueError):
            package_app.package(sentinel)
        self.assertEqual((sentinel / "keep").read_text(), "keep")

    def test_failed_build_leaves_no_partial_release_or_temporary(self):
        output = self.root / "failed"
        with patch("tools.package_app._verify_release", side_effect=ValueError("synthetic")):
            with self.assertRaises(ValueError):
                package_app.package(output)
        self.assertFalse(output.exists())
        self.assertEqual(list(self.root.glob("failed.build-*")), [])

    def test_verifier_rejects_nested_extra_files_and_symlinks(self):
        nested = self.root / "nested"
        shutil.copytree(self.output, nested)
        (nested / "private").mkdir()
        (nested / "private" / "secret.txt").write_text("secret")
        with self.assertRaises(ValueError):
            package_app._verify_release(nested)
        symlinked = self.root / "symlinked"
        shutil.copytree(self.output, symlinked)
        (symlinked / "extra").symlink_to(symlinked / "SHA256SUMS")
        with self.assertRaises(ValueError):
            package_app._verify_release(symlinked)

    def test_player_source_tamper_is_rejected(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            resources = root / "bbb_presentation_downloader/resources"
            resources.mkdir(parents=True)
            shutil.copyfile(package_app.ROOT / "bbb_presentation_downloader/resources/player.zip",
                            resources / "player.zip")
            (root / "tools").mkdir()
            for name in ("player-lock.json", "player-package.json", "player-package-lock.json", "sca-exceptions.json"):
                shutil.copyfile(package_app.ROOT / "tools" / name, root / "tools" / name)
            lock = json.loads((root / "tools/player-lock.json").read_text())
            with patch.object(package_app, "ROOT", root):
                package_app._verify_player_source(lock)
                (root / "tools/player-package.json").write_text("{}\n")
                with self.assertRaises(ValueError):
                    package_app._verify_player_source(lock)

    def test_require_clean_rejects_assume_unchanged_worktree_changes(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            shutil.copytree(package_app.ROOT / "bbb_presentation_downloader", root / "bbb_presentation_downloader")
            (root / "tools").mkdir()
            for name in ("player-lock.json", "player-package.json", "player-package-lock.json", "sca-exceptions.json"):
                shutil.copyfile(package_app.ROOT / "tools" / name, root / "tools" / name)
            shutil.copytree(package_app.ROOT / "tools/player-overrides", root / "tools/player-overrides")
            for name in ("Start.bat", "Start.command", "Start.sh", "LICENSE", ".gitignore"):
                shutil.copyfile(package_app.ROOT / name, root / name)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "fixture"], cwd=root, check=True)
            with patch.object(package_app, "ROOT", root), redirect_stdout(io.StringIO()):
                package_app.package(root / "dist", require_clean=True)
            self.assertTrue((root / "dist" / (package_app.APP_NAME + ".pyz")).is_file())
            shutil.rmtree(root / "dist")
            subprocess.run(["git", "update-index", "--assume-unchanged",
                            "bbb_presentation_downloader/app.py"], cwd=root, check=True)
            (root / "bbb_presentation_downloader/app.py").write_text("# changed\n")
            with patch.object(package_app, "ROOT", root), \
                    self.assertRaisesRegex(ValueError, "differs from HEAD"):
                package_app.package(root / "release", require_clean=True)
            self.assertFalse((root / "release").exists())

    def test_inventory_is_content_hashed_and_hardlinks_are_rejected(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "bbb_presentation_downloader"
            shutil.copytree(package_app.ROOT / "bbb_presentation_downloader", source)
            for name in ("Start.bat", "Start.command", "Start.sh", "LICENSE"):
                shutil.copyfile(package_app.ROOT / name, root / name)
            with patch.object(package_app, "ROOT", root):
                self.assertTrue(package_app.application_inventory())
                target = source / "app.py"
                hardlink = source / "resources" / "linked.py"
                os.link(target, hardlink)
                with self.assertRaises(ValueError):
                    package_app.application_inventory()
