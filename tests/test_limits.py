from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from bbb_presentation_downloader.errors import LimitExceeded, OperationCancelled
from bbb_presentation_downloader.limits import Budget, STANDARD, EXTENDED


class LimitTests(unittest.TestCase):
    def test_shared_byte_budget_never_overshoots_under_four_workers(self):
        with TemporaryDirectory() as temp, Budget(replace(STANDARD, max_bytes=10)) as budget:
            def write():
                try:
                    budget.write(io.BytesIO(), b'123', Path(temp))
                    return 3
                except LimitExceeded:
                    return 0
            with ThreadPoolExecutor(max_workers=4) as workers:
                total = sum(workers.map(lambda _: write(), range(8)))
            self.assertLessEqual(total, 10)
            self.assertEqual(budget.bytes_used, total)

    def test_file_depth_reference_and_alias_limits(self):
        with Budget(replace(STANDARD, max_resources=2, max_depth=1)) as budget:
            self.assertEqual(budget.discover(['one'], 0), ['one'])
            self.assertEqual(budget.discover(['one'], 9), [])
            budget.discover(['two'], 1)
            with self.assertRaises(LimitExceeded):
                budget.discover(['three'], 1)
        with Budget(replace(STANDARD, max_depth=1)) as budget:
            with self.assertRaises(LimitExceeded):
                budget.discover(['deep'], 2)
        with Budget() as budget:
            budget.discover(['folder/A.png'], 0)
            with self.assertRaises(LimitExceeded):
                budget.discover(['folder/a.png'], 0)

    def test_disk_reserve_and_deadline_and_cancel(self):
        with TemporaryDirectory() as temp, Budget() as budget:
            with patch('bbb_presentation_downloader.limits.shutil.disk_usage', return_value=SimpleNamespace(free=STANDARD.min_free_bytes + 2)):
                with self.assertRaises(LimitExceeded) as caught:
                    budget.write(io.BytesIO(), b'123', Path(temp))
                self.assertEqual(caught.exception.reason, 'space')
        with Budget(replace(STANDARD, max_seconds=0.02)) as budget:
            time.sleep(0.04)
            with self.assertRaises(LimitExceeded):
                budget.check()
        with Budget() as budget:
            budget.cancel()
            with self.assertRaises(OperationCancelled):
                budget.check()

    def test_resume_seed_counts_existing_data_and_extension_has_hard_caps(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'existing').write_bytes(b'12345')
            with Budget(replace(STANDARD, max_bytes=6)) as budget:
                budget.seed(root)
                self.assertEqual(budget.bytes_used, 5)
                with self.assertRaises(LimitExceeded):
                    budget.write(io.BytesIO(), b'12', root)
        self.assertGreater(EXTENDED.max_bytes, STANDARD.max_bytes)
        self.assertEqual(EXTENDED.min_free_bytes, STANDARD.min_free_bytes)
        with self.assertRaises(ValueError):
            replace(EXTENDED, max_bytes=EXTENDED.max_bytes + 1)
