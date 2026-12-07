import re
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github/workflows/ci.yml"
RELEASE = ROOT / ".github/workflows/release.yml"
PLAYER = ROOT / ".github/workflows/player-rebuild.yml"
PLATFORMS = ROOT / ".github/workflows/player-platforms.yml"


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

    def test_player_rebuild_workflow_is_isolated_and_pinned(self):
        text = PLAYER.read_text()
        self.assertIn("strategy:", text)
        self.assertIn("variant: [a, b]", text)
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("workflow_call:", text)
        self.assertIn("needs: rebuild", text)
        compare = text.split("  compare:", 1)[1]
        self.assertIn("actions/setup-python@", compare)
        self.assertIn("python-version: '3.11.13'", compare)
        self.assertIn("python-version: '3.11.13'", text)
        self.assertIn("node-version: '22.23.2'", text)
        self.assertIn("verify_player_rebuild.py", text)
        self.assertIn("player/sources/bbb-playback.tar", text)
        self.assertIn("npm-10.9.8.tgz", text)
        self.assertIn("NPM_INTEGRITY", text)
        self.assertIn("sha512-fYwb6ODSmHkqrJQQaCxY3M2lPf/mpgC7ik0HSzzIwG5CGtabRp4bNqikatvCoT42b5INQSqudVH0R7yVmC9hVg==", text)
        self.assertIn("--other-build", text)
        self.assertIn('--build "$RUNNER_TEMP/a/player"', text)
        self.assertIn('--bundle "$RUNNER_TEMP/a/bundle"', text)
        self.assertIn('--other-build "$RUNNER_TEMP/b/player"', text)
        self.assertIn('--other-bundle "$RUNNER_TEMP/b/bundle"', text)
        self.assertIn("git status --porcelain", text)
        self.assertNotIn("actions/cache", text)
        self.assertNotIn("cache: npm", text)
        self.assertNotIn("pull_request_target", text)
        self.assertNotIn("contents: write", text)
        uses = re.findall(r"uses:\s*([^\s#]+)", text)
        self.assertTrue(uses)
        self.assertTrue(all(re.search(r"@[0-9a-f]{40}$", item) for item in uses), uses)

    def test_player_platforms_workflow_covers_linux_macos_and_windows(self):
        text = PLATFORMS.read_text()
        self.assertIn("platform: linux", text)
        self.assertIn("runner: ubuntu-24.04", text)
        self.assertIn("platform: macos", text)
        self.assertIn("runner: macos-15-intel", text)
        self.assertIn("platform: windows", text)
        self.assertIn("runner: windows-2022", text)
        self.assertIn("shell: bash", text)
        self.assertIn("verify_player_platforms.py", text)
        self.assertIn("--reference-bundle", text)
        self.assertIn("--reference-metadata", text)
        self.assertIn("--package-lock", text)
        self.assertIn("--cpu", text)
        self.assertIn("PLAYER_CPU", text)
        self.assertIn("PLAYER_NPM", text)
        self.assertIn("python: '3.11.9'", text)
        self.assertIn("allow_python_patch", text)
        self.assertIn("platform-evidence.json", text)
        self.assertIn("git status --porcelain", text)
        self.assertIn("paths:", text)
        self.assertNotIn("actions/cache", text)
        self.assertNotIn("cache: npm", text)
        self.assertNotIn("pull_request_target", text)
        self.assertNotIn("contents: write", text)
        uses = re.findall(r"uses:\s*([^\s#]+)", text)
        self.assertTrue(uses)
        self.assertTrue(all(re.search(r"@[0-9a-f]{40}$", item) for item in uses), uses)

    def test_release_verification_has_external_identity(self):
        doc = (ROOT / "docs/release-verification.md").read_text()
        self.assertIn("rfernandezfranco/bbb-presentation-downloader/.github/workflows/release.yml", doc)
        self.assertIn("--source-digest", doc)
        self.assertIn("release-dist/", doc)
        self.assertIn("release-evidence/", doc)
        self.assertIn("COMMIT_SHA", doc)
        self.assertIn("sha256sum -c SHA256SUMS", doc)
        self.assertNotIn("--signer-workflow .github/", doc)
        self.assertNotIn("workflow is fail-closed", doc)

    def test_release_build_is_clean_and_reproducible(self):
        self.assertIn("--require-clean", self.text)
        self.assertIn("diff -r", self.text)
        self.assertIn("npm audit", self.text)
        self.assertIn("--audit-file", self.text)
        self.assertIn("--fail-on high", self.text)
        self.assertIn("--exceptions tools/sca-exceptions.json", self.text)
        self.assertIn("--omit=dev", self.text)

    def test_release_workflow_separates_build_attest_and_publish(self):
        text = RELEASE.read_text()
        self.assertIn("tags: ['v*']", text)
        self.assertIn("id-token: write", text)
        self.assertIn("attestations: write", text)
        self.assertIn("contents: write", text)
        self.assertIn("actions/attest-build-provenance@", text)
        self.assertIn("actions/attest-build-provenance@e8998f949152b193b063cb0ec769d69d929409be", text)
        self.assertIn("--require-clean", text)
        self.assertIn("gh release create", text)
        self.assertIn("--repo \"$GITHUB_REPOSITORY\"", text)
        self.assertIn("GH_REPO", text)
        self.assertIn("--verify-tag", text)
        self.assertIn("--exceptions tools/sca-exceptions.json", text)
        self.assertIn("--prefix runtime", text)
        self.assertIn("--prefix build", text)
        self.assertIn("git rev-parse", text)
        self.assertIn("merge-base", text)
        self.assertIn("dist-check", text)
        self.assertIn("--verify dist", text)
        self.assertIn("environment: release", text)
        self.assertIn("git/ref/tags", text)
        self.assertIn("git/tags/", text)
        self.assertIn("git merge-base", text)
        self.assertNotIn("pull_request_target", text)
        self.assertNotIn("write-all", text)
        self.assertNotIn("secrets: inherit", text)
        self.assertNotIn("id-token: write", text.split("attest:")[0].split("build:")[-1])
        uses = re.findall(r"uses:\s*([^\s#]+)", text)
        self.assertTrue(all(re.search(r"@[0-9a-f]{40}$", item) for item in uses), uses)
