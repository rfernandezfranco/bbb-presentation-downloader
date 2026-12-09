import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import errno

from bbb_presentation_downloader.errors import ArchiveError
from bbb_presentation_downloader.locking import file_lock, file_lock_beneath
from bbb_presentation_downloader.storage import StorageRoot


class LockingTests(unittest.TestCase):
    def test_lock_rejects_a_symbolic_link(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "target"
            target.write_bytes(b"")
            link = root / "lock"
            link.symlink_to(target)
            with self.assertRaises(ArchiveError):
                with file_lock(link):
                    self.fail("A symlinked lock must not be acquired")

    def test_lock_is_released_after_the_owner_process_is_terminated(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "download.lock"
            script = (
                'from pathlib import Path\nimport sys\n'
                'from bbb_presentation_downloader.locking import file_lock\n'
                'with file_lock(Path(sys.argv[1])):\n'
                ' print("locked", flush=True)\n'
                ' sys.stdin.read()\n'
            )
            process = subprocess.Popen([sys.executable, "-c", script, str(path)], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                self.assertEqual(process.stdout.readline().strip(), "locked")
                with self.assertRaises(ArchiveError):
                    with file_lock(path):
                        self.fail("Two processes acquired the same lock")
            finally:
                process.terminate()
                process.communicate(timeout=10)
            with file_lock(path):
                self.assertTrue(path.exists())


    @unittest.skipUnless(os.name == 'posix', 'POSIX shared-lock semantics')
    def test_shared_lock_blocks_exclusive_lock_and_rooted_lock_is_anchored(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "root"
            root.mkdir()
            path = root / "playback.lock"
            with file_lock(path, shared=True):
                with file_lock(path, shared=True):
                    pass
                with self.assertRaises(ArchiveError):
                    with file_lock(path):
                        self.fail("Exclusive lock acquired while shared lock is held")
            with StorageRoot(root) as storage:
                with file_lock_beneath(storage, "import.lock"):
                    with self.assertRaises(ArchiveError):
                        with file_lock_beneath(storage, "import.lock"):
                            self.fail("Rooted exclusive lock acquired twice")


    def test_lock_denial_is_reported_as_a_storage_error(self):
        with TemporaryDirectory() as temporary:
            with patch("bbb_presentation_downloader.locking.os.open", side_effect=PermissionError(errno.EACCES, "denied")):
                with self.assertRaises(ArchiveError):
                    with file_lock(Path(temporary) / "denied.lock"):
                        pass

    def test_locks_reject_hardlinked_lock_files(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "root"
            root.mkdir()
            target = Path(temporary) / "target"
            target.write_bytes(b"keep")
            os.link(target, root / "path.lock")
            with self.assertRaises(ArchiveError):
                with file_lock(root / "path.lock"):
                    pass
            with StorageRoot(root) as storage:
                with self.assertRaises(ArchiveError):
                    with file_lock_beneath(storage, "path.lock"):
                        pass
            self.assertEqual(target.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
