#!/usr/bin/env python3
"""Generate player dependency evidence and normalize npm audit results."""

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
import uuid
from urllib.parse import quote


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOCK = ROOT / "tools/player-lock.json"
DEFAULT_PACKAGE_LOCK = ROOT / "tools/player-package-lock.json"
SEVERITIES = ("info", "low", "moderate", "high", "critical")


def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def player_packages(package_lock):
    packages = package_lock.get("packages")
    if not isinstance(packages, dict):
        raise ValueError("package lock has no packages map")
    result = []
    for install_path, data in sorted(packages.items()):
        if not isinstance(data, dict):
            raise ValueError("invalid package lock entry")
        name = data.get("name") or install_path.rsplit("node_modules/", 1)[-1]
        version = data.get("version")
        if not name or not version:
            continue
        result.append({
            "name": name,
            "version": str(version),
            "path": install_path,
            "dev": bool(data.get("dev", False)),
            "optional": bool(data.get("optional", False)),
            "license": data.get("license") if isinstance(data.get("license"), str) else None,
            "resolved": data.get("resolved") if isinstance(data.get("resolved"), str) else None,
            "integrity": data.get("integrity") if isinstance(data.get("integrity"), str) else None,
        })
    return result


def player_sbom(packages, lock_hash, source_hash=None):
    namespace = "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, "bbb-player-dependencies:" + lock_hash))
    root_data = next((item for item in packages if item["path"] == ""), None)
    root_name = root_data["name"] if root_data else "bbb-playback"
    root_version = root_data["version"] if root_data else "unknown"
    components = []
    relationships = []
    root_id = "SPDXRef-Package-npm-root"
    for index, package in enumerate(packages):
        identifier = "SPDXRef-Package-npm-" + hashlib.sha256(
            (package["path"] + ":" + package["name"] + "@" + package["version"]).encode()).hexdigest()[:24]
        component = {
            "SPDXID": identifier,
            "name": package["name"],
            "versionInfo": package["version"],
            "downloadLocation": package["resolved"] or "NOASSERTION",
            "filesAnalyzed": False,
            "licenseConcluded": "NOASSERTION",
            "licenseDeclared": package["license"] or "NOASSERTION",
            "copyrightText": "NOASSERTION",
            "externalRefs": [{
                "referenceCategory": "PACKAGE-MANAGER",
                "referenceType": "purl",
                "referenceLocator": "pkg:npm/%s@%s" % (
                    quote(package["name"], safe="/"), quote(package["version"], safe="")),
            }],
        }
        details = []
        if package["path"]:
            details.append("install path: " + package["path"])
        if package["dev"]:
            details.append("dev dependency")
        if package["optional"]:
            details.append("optional dependency")
        if package["integrity"]:
            details.append("npm integrity: " + package["integrity"])
        if details:
            component["comment"] = "; ".join(details)
        components.append(component)
        relationships.append({"spdxElementId": root_id, "relationshipType": "DEPENDS_ON",
                              "relatedSpdxElement": identifier})
    root = next((item for item in components if item["name"] == root_name
                 and item["versionInfo"] == root_version), None)
    if root is not None and root_data and root_data.get("license"):
        root["licenseDeclared"] = root_data["license"]
    return {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": "bbb-presentation-downloader-player-dependencies",
        "documentNamespace": namespace,
        "creationInfo": {"created": "1980-01-01T00:00:00Z",
                         "creators": ["Tool: bbb-presentation-downloader-supply-chain-1"]},
        "documentDescribes": [root_id],
        "comment": ("Dependency inventory from the reviewed player package lock. "
                    "Lock SHA-256: " + lock_hash
                    + (". Source archive SHA-256: " + source_hash if source_hash else "")
                    + ". Declared licenses are recorded; missing values remain NOASSERTION. "
                      "This is not a vulnerability or license conclusion."),
        "packages": ([{
            "SPDXID": root_id, "name": root_name + " dependencies", "versionInfo": root_version,
            "downloadLocation": "NOASSERTION", "filesAnalyzed": False,
            "licenseConcluded": "NOASSERTION", "licenseDeclared": "NOASSERTION",
            "copyrightText": "NOASSERTION",
        }] + components),
        "relationships": relationships,
    }


def parse_audit(path):
    data = _load_json(path)
    vulnerabilities = data.get("vulnerabilities")
    if not isinstance(vulnerabilities, dict):
        raise ValueError("audit report has no vulnerabilities map")
    findings = []
    for name, item in sorted(vulnerabilities.items()):
        if not isinstance(item, dict):
            raise ValueError("invalid audit entry")
        via = item.get("via", [])
        advisories = []
        for detail in via if isinstance(via, list) else []:
            if isinstance(detail, dict):
                advisories.append({
                    "id": detail.get("source"),
                    "title": detail.get("title"),
                    "url": detail.get("url"),
                    "severity": detail.get("severity"),
                })
        severity = item.get("severity")
        if severity not in SEVERITIES:
            raise ValueError("audit finding has an unknown severity")
        findings.append({
            "package": name,
            "severity": severity,
            "range": item.get("range"),
            "advisories": advisories,
            "via_packages": [detail for detail in (via if isinstance(via, list) else [])
                             if isinstance(detail, str)],
        })
    counts = {severity: sum(1 for item in findings if item["severity"] == severity)
              for severity in SEVERITIES}
    return {"schema_version": 1, "scanner": "npm audit JSON",
            "audit_sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
            "findings": findings, "counts": counts, "total": len(findings)}


def load_exceptions(path):
    data = _load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("exceptions"), list):
        raise ValueError("invalid SCA exceptions file")
    result = []
    seen = set()
    for item in data["exceptions"]:
        if not isinstance(item, dict):
            raise ValueError("invalid SCA exception")
        package = item.get("package")
        owner = item.get("owner")
        expires = item.get("expires")
        reason = item.get("reason")
        advisories = item.get("advisories", [])
        via = item.get("via", [])
        if (not isinstance(package, str) or not package or "*" in package
                or not isinstance(owner, str) or not owner
                or not isinstance(reason, str) or not reason
                or not isinstance(advisories, list)
                or not isinstance(via, list)
                or any(not isinstance(value, str) or not value for value in advisories + via)):
            raise ValueError("invalid SCA exception fields")
        try:
            expiry = dt.date.fromisoformat(expires)
        except (TypeError, ValueError):
            raise ValueError("invalid SCA exception expiry") from None
        key = (package, item.get("range"), tuple(sorted(advisories)))
        if key in seen:
            raise ValueError("duplicate SCA exception")
        seen.add(key)
        result.append({"package": package, "range": item.get("range"),
                       "advisories": set(advisories),
                       "via_packages": set(via),
                       "owner": owner, "expires": expiry, "reason": reason})
    return result


def apply_exceptions(report, exceptions, now=None):
    now = now or dt.date.today()
    for item in exceptions:
        if item["expires"] < now:
            raise ValueError("expired SCA exception: " + item["package"])
    remaining = []
    suppressed = []
    for finding in report["findings"]:
        advisory_ids = {detail.get("url") or str(detail.get("id"))
                        for detail in finding.get("advisories", [])}
        match = next((item for item in exceptions
                      if item["package"] == finding["package"]
                      and item["range"] == finding.get("range")
                      and item["advisories"] == advisory_ids
                      and (advisory_ids or item["via_packages"] == set(
                          finding.get("via_packages", [])))), None)
        if match is None:
            remaining.append(finding)
        else:
            suppressed.append({"package": finding["package"], "owner": match["owner"],
                               "expires": match["expires"].isoformat()})
    return remaining, suppressed


def fail_threshold(report, threshold, exceptions=None, now=None):
    if threshold == "none":
        return {"findings": report["findings"], "suppressed": []}
    rank = SEVERITIES.index(threshold)
    findings = report["findings"]
    suppressed = []
    if exceptions:
        findings, suppressed = apply_exceptions(report, exceptions, now)
    if any(SEVERITIES.index(item["severity"]) >= rank for item in findings
           if item["severity"] in SEVERITIES):
        raise ValueError("SCA findings meet or exceed the %s threshold" % threshold)
    return {"findings": findings, "suppressed": suppressed}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-lock", type=Path, default=DEFAULT_PACKAGE_LOCK)
    parser.add_argument("--audit-file", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--prefix", default="")
    parser.add_argument("--fail-on", choices=("none",) + SEVERITIES, default="none")
    parser.add_argument("--exceptions", type=Path)
    parser.add_argument("--now", type=dt.date.fromisoformat)
    args = parser.parse_args(argv)
    try:
        package_lock = _load_json(args.package_lock)
        lock_hash = _hash(args.package_lock.read_bytes())
        packages = player_packages(package_lock)
        source_hash = None
        if DEFAULT_LOCK.is_file():
            player_lock = _load_json(DEFAULT_LOCK)
            source_hash = player_lock.get("player", {}).get("source_archive_sha256")
        sbom = player_sbom(packages, lock_hash, source_hash)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        prefix = (args.prefix + "-") if args.prefix else ""
        (args.output_dir / (prefix + "player-dependencies.spdx.json")).write_text(
            json.dumps(sbom, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        result = {"packages": len(packages), "lock_sha256": lock_hash}
        if args.audit_file:
            report = parse_audit(args.audit_file)
            report["lock_sha256"] = lock_hash
            exceptions = load_exceptions(args.exceptions) if args.exceptions else []
            outcome = fail_threshold(report, args.fail_on, exceptions, args.now)
            report["suppressed"] = outcome["suppressed"] if outcome else []
            report["remaining"] = outcome["findings"] if outcome else report["findings"]
            (args.output_dir / (prefix + "sca-report.json")).write_text(
                json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            result["sca"] = report["counts"]
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
        print("Supply-chain evidence failed: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
