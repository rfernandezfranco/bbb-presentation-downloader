from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from bbb_presentation_downloader.errors import ArchiveError
from bbb_presentation_downloader.locking import file_lock


class LockingTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
