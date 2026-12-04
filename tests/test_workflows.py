import re
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github/workflows/ci.yml"


class WorkflowPolicyTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text()

    def test_actions_are_pinned_and_permissions_are_read_only(self):
        uses = re.findall(r"uses:\s*([^\s#]+)", self.text)
        self.assertTrue(uses)
        self.assertTrue(all(re.search(r"@[0-9a-f]{40}$", item) for item in uses), uses)
        self.assertIn("permissions:\n  contents: read", self.text)
        self.assertNotIn("pull_request_target", self.text)
        self.assertNotIn("write-all", self.text)
        self.assertNotIn("secrets: inherit", self.text)

    def test_security_policy_has_private_reporting(self):
        policy = (ROOT / "SECURITY.md").read_text()
        self.assertIn("/security/advisories/new", policy)
        self.assertIn("Do not open a public issue", policy)

    def test_release_build_is_clean_and_reproducible(self):
        self.assertIn("--require-clean", self.text)
        self.assertIn("diff -r", self.text)
        self.assertIn("npm audit", self.text)
        self.assertIn("--audit-file", self.text)
        self.assertIn("--fail-on high", self.text)
        self.assertIn("--exceptions tools/sca-exceptions.json", self.text)
        self.assertIn("--omit=dev", self.text)
