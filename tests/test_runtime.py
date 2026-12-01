from datetime import date
import unittest

from bbb_presentation_downloader.runtime import runtime_supported


class RuntimeTests(unittest.TestCase):
    def test_rejects_end_of_life_and_untested_branches(self):
        today = date(2026, 12, 1)
        for version in ((3, 8), (3, 9), (3, 10), (3, 16), (4, 0)):
            self.assertFalse(runtime_supported(version, today))
        for minor in range(11, 16):
            self.assertTrue(runtime_supported((3, minor), today))

    def test_branch_expires_at_its_conservative_support_cutoff(self):
        self.assertTrue(runtime_supported((3, 11), date(2027, 9, 30)))
        self.assertFalse(runtime_supported((3, 11), date(2027, 10, 1)))
