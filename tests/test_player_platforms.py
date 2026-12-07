import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
import zipfile

from tools import verify_player_platforms


ROOT = Path(__file__).resolve().parent.parent
REFERENCE = ROOT / "bbb_presentation_downloader/resources/player.zip"
METADATA = ROOT / "bbb_presentation_downloader/resources/player-bundle.json"


class PlayerPlatformTests(unittest.TestCase):
    def candidate(self, root, mutate=None, metadata_mutate=None):
        build = root / "build"
        bundle = root / "bundle"
        (build / "sources").mkdir(parents=True)
        bundle.mkdir()
        with zipfile.ZipFile(REFERENCE) as archive:
            source = archive.read("sources/bbb-playback.tar")
        (build / "sources/bbb-playback.tar").write_bytes(source)
        if mutate is None:
            shutil.copyfile(REFERENCE, bundle / "player.zip")
        else:
            with zipfile.ZipFile(REFERENCE) as archive:
                entries = {info.filename: archive.read(info.filename)
                           for info in archive.infolist()}
            mutate(entries)
            with zipfile.ZipFile(bundle / "player.zip", "w", compression=zipfile.ZIP_STORED) as archive:
                for name in sorted(entries):
                    archive.writestr(name, entries[name])
        metadata = json.loads(METADATA.read_text())
        if metadata_mutate is not None:
            metadata_mutate(metadata)
        payload = (bundle / "player.zip").read_bytes()
        metadata["sha256"] = hashlib.sha256(payload).hexdigest()
        metadata["size"] = len(payload)
        (bundle / "player-bundle.json").write_text(json.dumps(metadata, indent=2) + "\n")
        return build, bundle

    def args(self, build, bundle, output=None, platform="linux", cpu="x64"):
        result = [
            "--build", str(build), "--bundle", str(bundle),
            "--reference-bundle", str(REFERENCE),
            "--reference-metadata", str(METADATA),
            "--lock", str(ROOT / "tools/player-lock.json"),
            "--package-lock", str(ROOT / "tools/player-package-lock.json"),
            "--pin", str(ROOT / "bbb_presentation_downloader/player.py"),
            "--platform", platform, "--cpu", cpu,
        ]
        if output is not None:
            result.extend(["--output", str(output)])
        return result

    def test_matching_bundle_and_platform_license_difference(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            build, bundle = self.candidate(root)
            self.assertEqual(verify_player_platforms.main(self.args(build, bundle)), 0)

            def add_license(entries):
                entries["licenses/dependencies/fsevents/LICENSE"] = b"platform license\n"

            build, bundle = self.candidate(root / "difference", add_license)
            output = root / "report.json"
            self.assertEqual(verify_player_platforms.main(
                self.args(build, bundle, output, platform="macos", cpu="arm64")), 0)
            report = json.loads(output.read_text())
            self.assertEqual(report["license_differences"], [{
                "path": "licenses/dependencies/fsevents/LICENSE",
                "status": "added"}])

            def add_unknown_license(entries):
                entries["licenses/dependencies/unknown/LICENSE"] = b"unknown\n"

            build, bundle = self.candidate(root / "unknown", add_unknown_license)
            self.assertEqual(verify_player_platforms.main(
                self.args(build, bundle, platform="macos", cpu="arm64")), 1)

    def test_python_patch_difference_is_accepted(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)

            def patch_player(entries):
                player = json.loads(entries["player.json"])
                player["toolchain"]["python"] = "3.11.9"
                entries["player.json"] = json.dumps(player).encode()

            def patch_metadata(metadata):
                metadata["toolchain"]["python"] = "3.11.9"

            build, bundle = self.candidate(root, patch_player, patch_metadata)
            self.assertEqual(verify_player_platforms.main(
                self.args(build, bundle, platform="macos", cpu="x64")), 0)

    def test_runtime_difference_is_rejected(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)

            def change_runtime(entries):
                entries["index.html"] = b"changed\n"

            build, bundle = self.candidate(root, change_runtime)
            self.assertEqual(verify_player_platforms.main(self.args(build, bundle)), 1)
