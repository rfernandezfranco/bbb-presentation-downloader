import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools import supply_chain


ROOT = Path(__file__).resolve().parent.parent


class SupplyChainEvidenceTests(unittest.TestCase):
    def test_dependency_sbom_covers_lock_and_uses_unique_ids(self):
        lock = json.loads((ROOT / "tools/player-package-lock.json").read_text())
        packages = supply_chain.player_packages(lock)
        self.assertEqual(len(packages), len(lock["packages"]) - 0)
        sbom = supply_chain.player_sbom(packages, "a" * 64)
        ids = [item["SPDXID"] for item in sbom["packages"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(any(item["name"] == "bbb-playback" for item in sbom["packages"]))
        purls = [item["externalRefs"][0]["referenceLocator"] for item in sbom["packages"]
                 if item["SPDXID"] != "SPDXRef-Package-npm-root"]
        self.assertTrue(all(purl.startswith("pkg:npm/") for purl in purls))
        self.assertTrue(any("pkg:npm/%40babel/code-frame@" in purl for purl in purls))
        self.assertEqual(sbom, supply_chain.player_sbom(packages, "a" * 64))

    def test_reviewed_player_lock_tracks_remediated_build_chain(self):
        lock = json.loads((ROOT / "tools/player-package-lock.json").read_text())
        versions = {item["name"]: item["version"]
                    for item in supply_chain.player_packages(lock)}
        self.assertEqual(versions["node-forge"], "1.4.4")
        self.assertEqual(versions["webpack-dev-middleware"], "7.4.6")
        self.assertEqual(versions["websocket-driver"], "0.8.3")
        self.assertEqual(versions["webpack-dev-server"], "4.15.2")
        exceptions = json.loads((ROOT / "tools/sca-exceptions.json").read_text())
        self.assertEqual({item["package"] for item in exceptions["exceptions"]},
                         {"@pmmmwh/react-refresh-webpack-plugin", "react-scripts",
                          "webpack-dev-server"})
        self.assertTrue(all(item["owner"] and item["expires"]
                            for item in exceptions["exceptions"]))

    def test_evidence_prefixes_are_unique(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for prefix in ("runtime", "build"):
                result = supply_chain.main([
                    "--output-dir", str(root / prefix), "--prefix", prefix,
                ])
                self.assertEqual(result, 0)
            runtime = {path.name for path in (root / "runtime").iterdir()}
            build = {path.name for path in (root / "build").iterdir()}
            self.assertFalse(runtime & build)
            self.assertIn("runtime-player-dependencies.spdx.json", runtime)
            self.assertIn("build-player-dependencies.spdx.json", build)

    def test_exact_exceptions_suppress_only_matching_findings(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            audit = root / "audit.json"
            audit.write_text(json.dumps({"vulnerabilities": {
                "bad": {"severity": "high", "range": "1", "via": [{
                    "source": 1, "title": "fixture", "url": "https://example.invalid/a", "severity": "high"}]},
            }}))
            report = supply_chain.parse_audit(audit)
            exceptions = [{"package": "bad", "range": "1",
                           "advisories": {"https://example.invalid/a"},
                           "owner": "owner", "expires": __import__("datetime").date(2099, 1, 1),
                           "reason": "fixture"}]
            outcome = supply_chain.fail_threshold(report, "high", exceptions,
                                                  __import__("datetime").date(2026, 1, 1))
            self.assertEqual(outcome["findings"], [])
            with self.assertRaises(ValueError):
                supply_chain.fail_threshold(report, "high", exceptions,
                                            __import__("datetime").date(2100, 1, 1))

    def test_audit_threshold_and_missing_data_fail_closed(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            audit = root / "audit.json"
            audit.write_text(json.dumps({"vulnerabilities": {
                "safe": {"severity": "low", "range": "1", "via": []},
                "bad": {"severity": "high", "range": "1", "via": [{
                    "source": 1, "title": "fixture", "url": "https://example.invalid", "severity": "high"}]},
            }}))
            report = supply_chain.parse_audit(audit)
            self.assertEqual(report["counts"]["high"], 1)
            with self.assertRaises(ValueError):
                supply_chain.fail_threshold(report, "high")
            supply_chain.fail_threshold(report, "critical")
            bad = root / "bad.json"
            bad.write_text("{}")
            with self.assertRaises(ValueError):
                supply_chain.parse_audit(bad)
            unknown = root / "unknown.json"
            unknown.write_text(json.dumps({"vulnerabilities": {
                "bad": {"severity": "unknown", "range": "1", "via": []},
            }}))
            with self.assertRaises(ValueError):
                supply_chain.parse_audit(unknown)
