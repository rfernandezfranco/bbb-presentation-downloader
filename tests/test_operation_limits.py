from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from bbb_presentation_downloader.archive import (_verify_archive, download, load_manifest_snapshot, pack, verify)
from bbb_presentation_downloader.errors import LimitExceeded, OperationCancelled
from bbb_presentation_downloader.limits import Budget, STANDARD
from bbb_presentation_downloader.recording import dependencies
from tests.support import FILES, MEETING, recording_server


class OperationLimitTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.player = self.root / 'player'
        self.player.mkdir()
        (self.player / 'index.html').write_text('<html>Player</html>')
        (self.player / 'player.json').write_text(json.dumps({'standalone': True, 'revision': 'fixture'}))
        self.output = self.root / 'archive'

    def fetch(self, origin, **kwargs):
        return download(origin + '/presentation/' + MEETING, self.output,
                        player_dir=self.player, approved_origin=origin, **kwargs)

    def test_reference_cap_counts_duplicates_and_all_document_formats(self):
        for name, body in (
            ('shapes.svg', b'<svg>' + b'<image href="a.png"/>' * 4 + b'</svg>'),
            ('notes.html', b'<img src="a.png">' * 4),
            ('asset.css', b'a{background:url(a.png)}' * 4),
            ('polls.json', b'[' + b'{"url":"a.png"},' * 3 + b'{"url":"a.png"}]'),
        ):
            with self.subTest(name=name), self.assertRaises(LimitExceeded) as caught:
                dependencies(name, body, max_references=3)
            self.assertEqual(caught.exception.reason, 'references')

    def test_graph_depth_and_404_resource_counts_stop_the_whole_download(self):
        files = dict(FILES, **{'notes.html': b'<link href="a.css">', 'a.css': b'@import url(b.css)', 'b.css': b'body{}'})
        with recording_server(files) as (origin, seen):
            with self.assertRaises(LimitExceeded) as caught:
                self.fetch(origin, limits=replace(STANDARD, max_depth=1))
        self.assertEqual(caught.exception.reason, 'depth')
        self.assertFalse(any(path.endswith('/b.css') for path, _ in seen))
        self.assertFalse((self.output / 'manifest.json').exists())
        with recording_server() as (origin, seen):
            with self.assertRaises(LimitExceeded):
                download(origin + '/presentation/' + MEETING, self.root / 'few', player_dir=self.player,
                         approved_origin=origin, limits=replace(STANDARD, max_resources=3))
        self.assertEqual(seen, [])

    def test_budget_stop_preserves_receipts_and_same_origin_resume(self):
        with recording_server() as (origin, _):
            with self.assertRaises(LimitExceeded):
                self.fetch(origin, limits=replace(STANDARD, max_bytes=30))
            self.assertTrue((self.output / '.download-state.json').is_file())
            self.assertEqual(self.fetch(origin, resume=True)['status'], 'complete')
        self.assertEqual(verify(self.output), [])

    def test_cancel_during_generated_assets_recovers_from_journal_without_adopting_unknown_files(self):
        with recording_server() as (origin, _), Budget() as budget:
            from bbb_presentation_downloader import archive
            original = archive._rooted_entry
            def stop(storage, relative, kind, control=None):
                entry = original(storage, relative, kind, control)
                if kind == 'player':
                    budget.cancel()
                return entry
            with patch.object(archive, '_rooted_entry', side_effect=stop), self.assertRaises(OperationCancelled):
                self.fetch(origin, budget=budget)
            # Simulate a crash before the final full ownership snapshot.
            state_path = self.output / '.download-state.json'
            state = json.loads(state_path.read_text())
            state['owned_files'] = [name for name in state['owned_files'] if not name.endswith('index.html')]
            state_path.write_text(json.dumps(state))
            self.assertEqual(self.fetch(origin, resume=True)['status'], 'complete')
        self.assertEqual(verify(self.output), [])

    def test_export_budget_cancellation_cleanup_and_stored_members(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
        target = self.root / 'export.zip'
        with self.assertRaises(LimitExceeded):
            pack(self.output, target, limits=replace(STANDARD, max_bytes=10))
        self.assertFalse(target.exists())
        with Budget() as budget:
            original = budget.write
            def cancel_write(stream, block, path, count=True):
                original(stream, block, path, count)
                budget.cancel()
            with patch.object(budget, 'write', side_effect=cancel_write), self.assertRaises(OperationCancelled):
                pack(self.output, target, budget=budget)
        self.assertFalse(target.exists())
        pack(self.output, target)
        with zipfile.ZipFile(target) as archive:
            self.assertTrue(all(info.compress_type == zipfile.ZIP_STORED for info in archive.infolist()))
            self.assertFalse(any('.download-' in name or '.transfer' in name for name in archive.namelist()))
            self.assertEqual(archive.read('recording/shapes.svg'), FILES['shapes.svg'])

    def test_modified_unowned_generated_file_is_not_adopted_from_journal(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
            state_path = self.output / '.download-state.json'
            state = json.loads(state_path.read_text())
            state['owned_files'].remove('recording/index.html')
            state_path.write_text(json.dumps(state))
            path = self.output / 'recording/index.html'
            path.write_text('Unrelated user content')
            from bbb_presentation_downloader.errors import ArchiveError
            with self.assertRaises(ArchiveError):
                self.fetch(origin, resume=True)
            self.assertEqual(path.read_text(), 'Unrelated user content')

    def test_stop_before_first_generated_write_does_not_block_resume(self):
        for reason in ('cancel', 'space'):
            with self.subTest(reason=reason), recording_server() as (origin, _), Budget() as budget:
                output = self.root / reason
                original = budget.write
                def stop_write(stream, block, path, count=True):
                    # Reproduce interruption after opening the first generated
                    # asset but before any bytes or ownership have been recorded.
                    if not count and block == b'<html>Player</html>':
                        if reason == 'cancel':
                            budget.cancel()
                        else:
                            budget.fail('space')
                    return original(stream, block, path, count)
                with patch.object(budget, 'write', side_effect=stop_write):
                    with self.assertRaises(OperationCancelled if reason == 'cancel' else LimitExceeded):
                        download(origin + '/presentation/' + MEETING, output, player_dir=self.player,
                                 approved_origin=origin, budget=budget)
                self.assertEqual(download(origin + '/presentation/' + MEETING, output, player_dir=self.player,
                                          approved_origin=origin, resume=True)['status'], 'complete')
                self.assertEqual(verify(output), [])

    def test_stop_during_initial_metadata_snapshot_cleans_temporary_and_allows_retry(self):
        with recording_server() as (origin, _), Budget() as budget:
            original = budget.write
            def stop(stream, block, path, count=True):
                if path.name.startswith('.download-state.json.') and path.name.endswith('.tmp'):
                    budget.cancel()
                return original(stream, block, path, count)
            with patch.object(budget, 'write', side_effect=stop), self.assertRaises(OperationCancelled):
                self.fetch(origin, budget=budget)
            self.assertEqual(list(self.output.glob('.download-state.json.*.tmp')), [])
            self.assertEqual(self.fetch(origin, resume=True)['status'], 'complete')

    def test_stop_during_manifest_write_removes_only_its_temporary_file(self):
        with recording_server() as (origin, _), Budget() as budget:
            original = budget.write
            def stop(stream, block, path, count=True):
                if path.name.startswith('manifest.json.') and path.name.endswith('.tmp'):
                    budget.cancel()
                return original(stream, block, path, count)
            with patch.object(budget, 'write', side_effect=stop), self.assertRaises(OperationCancelled):
                self.fetch(origin, budget=budget)
            self.assertEqual(list(self.output.glob('manifest.json.*.tmp')), [])
            self.assertEqual(self.fetch(origin, resume=True)['status'], 'complete')

    def test_export_cancellation_during_final_archive_verification_propagates(self):
        with recording_server() as (origin, _):
            self.fetch(origin)
        target = self.root / "final-check.zip"
        pack(self.output, target)
        manifest, manifest_body = load_manifest_snapshot(self.output)
        with Budget() as budget:
            budget.cancel()
            with self.assertRaises(OperationCancelled):
                _verify_archive(target, manifest, manifest_body, budget)

    def test_export_counts_non_recording_entries_before_hashing_untrusted_archive(self):
        manifest = {'files': [{'path': 'recording/asset-%d.png' % n, 'kind': 'player', 'size': 0}
                              for n in range(21000)]}
        self.output.mkdir()
        with patch('bbb_presentation_downloader.archive.load_manifest_snapshot', return_value=(manifest, b'')):
            with patch('bbb_presentation_downloader.archive.verify') as check:
                with self.assertRaises(LimitExceeded):
                    pack(self.output, self.root / 'many.zip', limits=replace(STANDARD, max_resources=1))
                check.assert_not_called()
