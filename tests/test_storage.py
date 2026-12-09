import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bbb_presentation_downloader.errors import ArchiveError
from bbb_presentation_downloader.storage import StorageRoot, mkdir_private, open_beneath, open_private, open_regular


@unittest.skipUnless(os.name == 'posix', 'POSIX permission semantics')
class StorageTests(unittest.TestCase):
    def test_new_data_is_owner_only_even_with_permissive_umask(self):
        with TemporaryDirectory() as temp:
            previous = os.umask(0)
            try:
                directory = Path(temp) / 'new' / 'nested'
                mkdir_private(directory)
                with open_private(directory / 'clip', 'wb') as stream:
                    stream.write(b'private')
            finally:
                os.umask(previous)
            self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
            self.assertEqual(directory.parent.stat().st_mode & 0o777, 0o700)
            self.assertEqual((directory / 'clip').stat().st_mode & 0o777, 0o600)

    def test_regular_reader_rejects_fifo_and_symlink(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            fifo = root / "fifo"
            os.mkfifo(fifo)
            with self.assertRaises(ArchiveError):
                open_regular(fifo)
            target = root / "target"
            target.write_bytes(b"data")
            link = root / "link"
            link.symlink_to(target)
            with self.assertRaises(ArchiveError):
                open_regular(link)

    def test_descriptor_walk_rejects_a_symlinked_component(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "inside").mkdir()
            (root / "inside" / "file").write_bytes(b"data")
            (root / "link").symlink_to(root / "inside")
            with self.assertRaises(ArchiveError):
                open_beneath(root, "link/file")
            stream, info = open_beneath(root, "inside/file")
            with stream:
                self.assertEqual(stream.read(), b"data")
                self.assertEqual(info.st_size, 4)

    def test_existing_folder_permissions_are_preserved_and_symlinks_rejected(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            root.chmod(0o750)
            mkdir_private(root)
            self.assertEqual(root.stat().st_mode & 0o777, 0o750)
            target = root / 'target'
            target.write_bytes(b'keep')
            (root / 'link').symlink_to(target)
            with self.assertRaises((ArchiveError, OSError)):
                with open_private(root / 'link', 'wb'):
                    pass
            self.assertEqual(target.read_bytes(), b'keep')


    def test_storage_root_survives_root_swap_and_rejects_hardlink_writes(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "root"
            outside = Path(temp) / "outside"
            moved = Path(temp) / "moved"
            root.mkdir()
            outside.mkdir()
            with StorageRoot(root) as storage:
                root.rename(moved)
                root.symlink_to(outside)
                storage.write_private("safe.txt", b"safe")
                self.assertEqual((moved / "safe.txt").read_bytes(), b"safe")
                self.assertFalse((outside / "safe.txt").exists())
                target = Path(temp) / "target"
                target.write_bytes(b"keep")
                hardlink = moved / "hardlink"
                os.link(target, hardlink)
                with self.assertRaises(ArchiveError):
                    storage.open_private("hardlink", "wb")
                self.assertEqual(target.read_bytes(), b"keep")


    def test_storage_root_fallback_confines_mkdir_and_writes_nested_json(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "root"
            root.mkdir()
            with patch("bbb_presentation_downloader.storage._descriptor_writes_supported",
                       return_value=False), StorageRoot(root) as storage:
                with self.assertRaises(ArchiveError):
                    storage.mkdir("../escape")
                storage.mkdir("nested")
                storage.write_json("nested/value.json", {"ok": True})
                self.assertEqual((root / "nested/value.json").read_text(),
                                 '{\n  "ok": true\n}\n')
                self.assertEqual(list((root / "nested").glob("*.tmp")), [])


    def test_exclusive_create_removes_leaf_when_fdopen_fails(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "created"
            with patch("bbb_presentation_downloader.storage.os.fdopen", side_effect=OSError("boom")):
                with self.assertRaises(OSError):
                    open_private(path, "xb")
            self.assertFalse(path.exists())

    def test_exclusive_create_removes_leaf_when_fdopen_closes_then_fails(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "created"
            def close_then_fail(descriptor, mode):
                os.close(descriptor)
                raise OSError("boom")
            with patch("bbb_presentation_downloader.storage.os.fdopen", side_effect=close_then_fail):
                with self.assertRaises(OSError):
                    open_private(path, "xb")
            self.assertFalse(path.exists())

    def test_rooted_exclusive_create_removes_leaf_when_fdopen_fails(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            with StorageRoot(root) as storage:
                with patch("bbb_presentation_downloader.storage.os.fdopen", side_effect=OSError("boom")):
                    with self.assertRaises(OSError):
                        storage.open_private("created", "xb")
            self.assertFalse((root / "created").exists())

    def test_remove_tree_does_not_follow_symlinked_intermediate(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "root"
            outside = Path(temp) / "outside"
            root.mkdir(); outside.mkdir()
            (outside / "victim").write_bytes(b"keep")
            (root / "link").symlink_to(outside)
            with StorageRoot(root) as storage:
                with self.assertRaises(ArchiveError):
                    storage.remove_tree("link/victim")
                self.assertTrue((outside / "victim").is_file())


    def test_rooted_walk_reports_symlinks_without_following(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "root"
            outside = Path(temp) / "outside"
            root.mkdir(); outside.mkdir()
            (outside / "secret").write_bytes(b"outside")
            (root / "real").mkdir()
            (root / "real" / "file").write_bytes(b"inside")
            (root / "link").symlink_to(outside)
            with StorageRoot(root) as storage:
                entries = dict(storage.walk(None))
                self.assertIn("real/file", entries)
                self.assertIn("link", entries)
                self.assertNotIn("link/secret", entries)
                self.assertFalse(entries["link"].st_mode & 0o170000 == 0o040000)


    def test_read_primitives_reject_hardlinked_files(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "target"
            target.write_bytes(b"external")
            link = root / "link"
            os.link(target, link)
            with StorageRoot(root) as storage:
                for opener in (open_regular, lambda path: open_beneath(root, "link")[0],
                               lambda path: storage.open("link")):
                    with self.subTest(opener=opener), self.assertRaises(ArchiveError):
                        stream = opener(link)
                        stream.close()
            self.assertEqual(target.read_bytes(), b"external")
