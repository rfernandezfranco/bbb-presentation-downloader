#!/usr/bin/env python3
"""Read-only verification of an independently rebuilt player bundle."""

import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys
import tarfile
import zipfile


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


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
                raise ValueError("application pin is not a mapping")
    if pin is None:
        raise ValueError("application pin is missing")
    return pin


def check_bundle(build, bundle, lock, expected):
    source = Path(build) / "sources/bbb-playback.tar"
    if not source.is_file():
        raise ValueError("missing source archive")
    if sha256(source) != lock["player"]["source_archive_sha256"]:
        raise ValueError("source archive does not match player-lock.json")
    payload = Path(bundle) / "player.zip"
    metadata_path = Path(bundle) / "player-bundle.json"
    if not payload.is_file() or not metadata_path.is_file():
        raise ValueError("missing player bundle")
    metadata = load_json(metadata_path)
    if sha256(payload) != metadata.get("sha256") or payload.stat().st_size != metadata.get("size"):
        raise ValueError("player bundle checksum/size mismatch")
    if sha256(payload) != expected["sha256"] or payload.stat().st_size != expected["size"]:
        raise ValueError("player bundle does not match the application pin")
    if metadata != expected:
        raise ValueError("player metadata does not match the application pin")
    with zipfile.ZipFile(payload) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("player ZIP contains duplicate names")
        if archive.read("sources/bbb-playback.tar") != source.read_bytes():
            raise ValueError("player ZIP contains a different source archive")
        player = json.loads(archive.read("player.json"))
    for key in ("revision", "version", "adaptation", "overrides_sha256"):
        if player.get(key) != lock["player"][key]:
            raise ValueError("player " + key + " does not match the lock")
    if player.get("toolchain") != lock["player"]["toolchain"]:
        raise ValueError("player toolchain does not match the lock")
    return {"source": sha256(source), "bundle": sha256(payload),
            "metadata": sha256(metadata_path)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--other-build", type=Path)
    parser.add_argument("--other-bundle", type=Path)
    parser.add_argument("--lock", type=Path, default=Path("tools/player-lock.json"))
    parser.add_argument("--metadata", type=Path,
                        default=Path("bbb_presentation_downloader/resources/player-bundle.json"))
    parser.add_argument("--pin", type=Path, default=Path("bbb_presentation_downloader/player.py"))
    args = parser.parse_args(argv)
    try:
        lock = load_json(args.lock)
        expected = load_json(args.metadata)
        pin = load_pin(args.pin)
        pin_keys = {"revision", "version", "adaptation", "overrides_sha256", "size", "sha256"}
        if set(pin) != pin_keys:
            raise ValueError("application pin does not contain the reviewed fields")
        if any(expected.get(key) != value for key, value in pin.items()):
            raise ValueError("player metadata does not match the application pin")
        result = {"a": check_bundle(args.build, args.bundle, lock, expected)}
        if bool(args.other_build) != bool(args.other_bundle):
            raise ValueError("--other-build and --other-bundle must be provided together")
        if args.other_build and args.other_bundle:
            result["b"] = check_bundle(args.other_build, args.other_bundle, lock, expected)
            if result["a"] != result["b"]:
                raise ValueError("independent player rebuilds differ")
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError, SyntaxError, zipfile.BadZipFile, tarfile.TarError) as error:
        print("Player rebuild verification failed: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
