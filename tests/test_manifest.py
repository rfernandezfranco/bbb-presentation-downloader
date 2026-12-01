import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bbb_presentation_downloader.archive import load_manifest, verify
from bbb_presentation_downloader.errors import ArchiveError


def manifest_fixture():
    return {'schema_version': 1, 'recording_id': 'example',
            'created_at': '2026-12-01T12:00:00+00:00', 'server_version': None,
            'compatibility': 'unverified', 'offline_audit': 'unverified',
            'status': 'complete', 'player': {'standalone': True, 'revision': 'synthetic'},
            'capabilities': [], 'absent': [], 'issues': [],
            'files': [{'path': 'recording/metadata.xml', 'size': 0,
                       'sha256': '0' * 64, 'kind': 'recording'}]}


class ManifestTests(unittest.TestCase):
    def test_rejects_malformed_metadata_before_library_sorting_or_file_access(self):
        mutations = [('created_at', []), ('created_at', 'not-a-date'), ('created_at', '2026-12-01'),
                     ('status', {}), ('status', 'ready'), ('schema_version', True),
                     ('player', []), ('player', {'standalone': False, 'revision': 'x'}),
                     ('issues', 'bad'), ('capabilities', [42]), ('server_version', {}),
                     ('files', [None]), ('files', [])]
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for key, value in mutations:
                data = manifest_fixture()
                data[key] = value
                (root / 'manifest.json').write_text(json.dumps(data))
                with self.subTest(key=key, value=value), self.assertRaises(ArchiveError):
                    load_manifest(root)
                self.assertTrue(verify(root))

    def test_rejects_inventory_aliases_and_private_or_misclassified_paths(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ('../outside', 'manifest.json', '.transfer/receipt.json',
                         'recording/METADATA.xml', 'recording/metadata.xml/child',
                         'recording/\u202eevil.xml'):
                data = manifest_fixture()
                entry = copy.deepcopy(data['files'][0])
                entry['path'] = name
                data['files'].append(entry)
                (root / 'manifest.json').write_text(json.dumps(data))
                with self.subTest(name=name), self.assertRaises(ArchiveError):
                    load_manifest(root)
            for field, value in [('size', True), ('size', -1), ('sha256', []), ('kind', 'runtime')]:
                data = manifest_fixture()
                data['files'][0][field] = value
                (root / 'manifest.json').write_text(json.dumps(data))
                with self.subTest(field=field), self.assertRaises(ArchiveError):
                    load_manifest(root)

    def test_schema_one_and_extended_player_metadata_remain_readable(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            data = manifest_fixture()
            data['player'].update(name='bbb-playback', asset_packages=[])
            (root / 'manifest.json').write_text(json.dumps(data))
            self.assertEqual(load_manifest(root), data)

    def test_duplicate_keys_and_cardinality_and_byte_limits_fail_closed(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            data = manifest_fixture()
            body = json.dumps(data)
            (root / 'manifest.json').write_text(body[:-1] + ', "status":"incomplete"}')
            with self.assertRaises(ArchiveError):
                load_manifest(root)
            (root / 'manifest.json').write_text(body)
            with patch('bbb_presentation_downloader.archive.MAX_MANIFEST_BYTES', len(body) - 1), self.assertRaises(ArchiveError):
                load_manifest(root)
            data['files'] *= 2
            (root / 'manifest.json').write_text(json.dumps(data))
            with patch('bbb_presentation_downloader.manifest.MAX_ENTRIES', 1), self.assertRaises(ArchiveError):
                load_manifest(root)
