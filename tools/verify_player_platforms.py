#!/usr/bin/env python3
"""Compare a platform rebuild with the reviewed player bundle."""

import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import stat
import sys
import zipfile


LICENSE_PREFIX = "licenses/dependencies/"
MAX_ENTRIES = 10000
MAX_TOTAL = 512 * 1024 * 1024
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
PLATFORM_OS = {"linux": "linux", "macos": "darwin", "windows": "win32"}


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def load_json(path):
    return json.loads(Path(path).read_bytes())


def load_pin(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    pin = None
    for node in tree.body:
        if (isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == "BUNDLE_PIN"
                        for target in node.targets)):
            if pin is not None:
                raise ValueError("multiple application pins")
            pin = ast.literal_eval(node.value)
    if not isinstance(pin, dict):
        raise ValueError("application pin is missing")
    return pin


def read_zip(path):
    result = {}
    total = 0
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise ValueError("player ZIP has too many entries")
        for info in infos:
            name = info.filename
            if (not name or name.startswith("/") or "\\" in name
                    or ":" in name or ".." in Path(name).parts or name.endswith("/")
                    or any(ord(char) < 32 or char in '<>"|?*' for char in name)):
                raise ValueError("unsafe player ZIP entry")
            parts = name.split("/")
            reserved = {"CON", "PRN", "AUX", "NUL"} | {"COM" + str(i) for i in range(1, 10)} | {"LPT" + str(i) for i in range(1, 10)}
            if any(part in ("", ".") or part.endswith((" ", "."))
                   or part.split(".")[0].upper() in reserved for part in parts):
                raise ValueError("unsafe player ZIP entry")
            if name in result or name.casefold() in {key.casefold() for key in result}:
                raise ValueError("duplicate player ZIP entry")
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError("player ZIP contains a symbolic link")
            if info.file_size > MAX_TOTAL:
                raise ValueError("player ZIP entry is too large")
            total += info.file_size
            if total > MAX_TOTAL:
                raise ValueError("player ZIP expands beyond the limit")
            result[name] = archive.read(name)
    return result


def check_reference(bundle, metadata_path, pin_path):
    metadata = load_json(metadata_path)
    pin = load_pin(pin_path)
    if any(metadata.get(key) != value for key, value in pin.items()):
        raise ValueError("reference metadata does not match the application pin")
    path = Path(bundle)
    if path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError("reference bundle is too large")
    payload = path.read_bytes()
    if sha256_bytes(payload) != pin.get("sha256") or len(payload) != pin.get("size"):
        raise ValueError("reference bundle does not match the application pin")
    return metadata, read_zip(bundle)


def toolchain_matches(candidate, reference):
    if not isinstance(candidate, dict) or not isinstance(reference, dict):
        return False
    if candidate.get("node") != reference.get("node") or candidate.get("npm") != reference.get("npm"):
        return False
    candidate_python = candidate.get("python")
    reference_python = reference.get("python")
    return (isinstance(candidate_python, str) and isinstance(reference_python, str)
            and ".".join(candidate_python.split(".")[:2]) == ".".join(reference_python.split(".")[:2]))


def check_candidate(build, bundle, lock, reference_metadata):
    source = Path(build) / "sources/bbb-playback.tar"
    if source.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError("source archive is too large")
    source_hash = sha256_bytes(source.read_bytes())
    if source_hash != lock["player"].get("source_archive_sha256"):
        raise ValueError("source archive does not match player-lock.json")
    payload = Path(bundle) / "player.zip"
    if payload.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError("player bundle is too large")
    metadata = load_json(Path(bundle) / "player-bundle.json")
    payload_hash = sha256_bytes(payload.read_bytes())
    if (metadata.get("sha256") != payload_hash
            or metadata.get("size") != payload.stat().st_size):
        raise ValueError("player bundle checksum/size mismatch")
    for key in ("schema_version", "revision", "version", "adaptation", "overrides_sha256"):
        if metadata.get(key) != reference_metadata.get(key):
            raise ValueError("player metadata does not match the reference: " + key)
    if not toolchain_matches(metadata.get("toolchain"), reference_metadata.get("toolchain")):
        raise ValueError("player toolchain does not match the reference")
    files = read_zip(payload)
    player = json.loads(files.get("player.json", b"{}"))
    for key in ("revision", "version", "adaptation", "overrides_sha256"):
        if player.get(key) != lock["player"].get(key):
            raise ValueError("player metadata does not match the lock: " + key)
    if not toolchain_matches(player.get("toolchain"), lock["player"].get("toolchain")):
        raise ValueError("player toolchain does not match the lock")
    if files.get("sources/bbb-playback.tar") != source.read_bytes():
        raise ValueError("player ZIP contains a different source archive")
    return source_hash, payload_hash, metadata, files


def platform_roots(package_lock):
    roots = {}
    for path, data in package_lock.get("packages", {}).items():
        if (path and isinstance(data, dict) and data.get("optional")
                and (data.get("os") or data.get("cpu"))):
            roots[path] = data
    return roots


def license_root(name, roots):
    for path in sorted(roots, key=len, reverse=True):
        relative = path[len("node_modules/"):] if path.startswith("node_modules/") else path
        if name.startswith(LICENSE_PREFIX + relative + "/"):
            return path
    return None


def platform_matches(data, platform, cpu):
    oses = data.get("os") or []
    cpus = data.get("cpu") or []
    return ((not oses or PLATFORM_OS.get(platform) in oses)
            and (not cpus or cpu in cpus))


def compare(reference, candidate, package_lock, platform, cpu):
    differences = []
    roots = platform_roots(package_lock)
    for name in sorted(set(reference) | set(candidate)):
        if name == "player.json":
            if name not in reference or name not in candidate:
                raise ValueError("player manifest is missing")
            reference_player = json.loads(reference[name])
            candidate_player = json.loads(candidate[name])
            for key in set(reference_player) | set(candidate_player):
                if key == "toolchain":
                    continue
                if reference_player.get(key) != candidate_player.get(key):
                    raise ValueError("player manifest differs from the reference: " + key)
            if not toolchain_matches(candidate_player.get("toolchain"),
                                     reference_player.get("toolchain")):
                raise ValueError("player manifest toolchain differs from the reference")
            continue
        if name.startswith(LICENSE_PREFIX):
            if not re.fullmatch(r"(?:license|licence|copying|notice)(?:[.\-_].*)?",
                                Path(name).name, re.I):
                raise ValueError("unexpected dependency license path: " + name)
            if name in reference and name in candidate:
                if reference[name] != candidate[name]:
                    raise ValueError("common dependency license differs: " + name)
                continue
            status = "added" if name in candidate else "removed"
            root = license_root(name, roots)
            if root is None:
                raise ValueError("license difference is not platform-attributable: " + name)
            matches = platform_matches(roots[root], platform, cpu)
            if (status == "added" and not matches) or (status == "removed" and matches):
                raise ValueError("license difference does not match the platform: " + name)
            differences.append({"path": name, "status": status})
        elif name not in reference or name not in candidate or reference[name] != candidate[name]:
            raise ValueError("player content differs from the reference: " + name)
    return differences


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--reference-bundle", type=Path, required=True)
    parser.add_argument("--reference-metadata", type=Path, required=True)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--package-lock", type=Path, required=True)
    parser.add_argument("--pin", type=Path, required=True)
    parser.add_argument("--platform", default="unknown")
    parser.add_argument("--cpu")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        lock = load_json(args.lock)
        package_lock = load_json(args.package_lock)
        reference_metadata, reference = check_reference(
            args.reference_bundle, args.reference_metadata, args.pin)
        source_hash, payload_hash, metadata, candidate = check_candidate(
            args.build, args.bundle, lock, reference_metadata)
        differences = compare(reference, candidate, package_lock, args.platform, args.cpu)
        report = {
            "platform": args.platform,
            "source_sha256": source_hash,
            "bundle_sha256": payload_hash,
            "bundle_size": metadata["size"],
            "reference_sha256": sha256_bytes(Path(args.reference_bundle).read_bytes()),
            "toolchain": metadata.get("toolchain"),
            "license_differences": differences,
        }
        encoded = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
        if args.output:
            args.output.write_bytes(encoded)
        else:
            sys.stdout.buffer.write(encoded)
        return 0
    except (OSError, ValueError, KeyError, TypeError, SyntaxError,
            RuntimeError, NotImplementedError, zipfile.BadZipFile) as error:
        print("Player platform verification failed: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
