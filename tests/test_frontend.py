from pathlib import Path
import shutil
import subprocess
import unittest


class FrontendTests(unittest.TestCase):
    def test_browser_interface_contracts(self):
        node = shutil.which("node")
        self.assertIsNotNone(node, "Frontend development tests require Node.js 22 or later.")
        root = Path(__file__).resolve().parent.parent
        result = subprocess.run([node, "--test", "tests/frontend.test.cjs", "tests/i18n.test.cjs"], cwd=str(root),
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
