import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bbb_presentation_downloader.errors import ArchiveError
from bbb_presentation_downloader.player import _bundle
from tests import test_player
from tools.package_app import ROOT, application_inventory, package


class PackagingSecurityTests(unittest.TestCase):
    def test_consistent_replacement_of_bundle_and_metadata_is_rejected(self):
        payload, metadata = test_player.PlayerTests().bundle()
        metadata['size'] = len(payload)
        metadata['version'] = '5.5.0'
        def resource(package_name, name):
            return payload if name == 'player.zip' else json.dumps(metadata).encode()
        with patch('bbb_presentation_downloader.player.resources.read_binary', side_effect=resource):
            with self.assertRaises(ArchiveError):
                _bundle()

    def test_unexpected_source_or_resource_cannot_enter_distribution(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copytree(ROOT / 'bbb_presentation_downloader', root / 'bbb_presentation_downloader')
            for name in ('Start.bat', 'Start.command', 'Start.sh', 'LICENSE'):
                shutil.copyfile(ROOT / name, root / name)
            with patch('tools.package_app.ROOT', root):
                self.assertTrue(application_inventory())
                for extra in ('unexpected.py', 'resources/private.txt'):
                    path = root / 'bbb_presentation_downloader' / extra
                    path.write_text('private = 1')
                    with self.subTest(extra=extra), self.assertRaises(ValueError):
                        package(root / 'dist')
                    path.unlink()
            self.assertFalse((root / 'dist').exists())
