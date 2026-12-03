#!/usr/bin/env python3
"""Create the reproducible player bundle shipped with the application."""

import argparse
import hashlib
import json
from pathlib import Path
import stat
import zipfile


def bundle(source, output):
    lock = json.loads((Path(__file__).parent / "player-lock.json").read_text())
    player = json.loads((source / "player.json").read_text())
    if (player.get("standalone") is not True or player.get("revision") != lock["player"]["revision"]
            or player.get("version") != lock["player"].get("version")
            or player.get("adaptation") != lock["player"].get("adaptation")
            or player.get("overrides_sha256") != lock["player"].get("overrides_sha256")
            or not (source / "index.html").is_file()
            or not (source / "sources/bbb-playback-LICENSE").is_file()
            or not (source / "sources/bbb-playback.tar.gz").is_file()):
        raise ValueError("Use the complete pinned standalone build, including source and licenses")
    paths = sorted(source.rglob("*"))
    if any(path.is_symlink() for path in paths):
        raise ValueError("Player sources must not contain symbolic links")
    output.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output / "player.zip", "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in paths:
            if path.is_file():
                info = zipfile.ZipInfo(path.relative_to(source).as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    payload = (output / "player.zip").read_bytes()
    if not player.get("adaptation") or not player.get("overrides_sha256"):
        raise ValueError("Player metadata is missing adaptation provenance")
    metadata = {"schema_version": 1, "revision": player["revision"], "version": player["version"],
                "adaptation": player["adaptation"], "overrides_sha256": player["overrides_sha256"],
                "sha256": hashlib.sha256(payload).hexdigest(), "size": len(payload)}
    (output / "player-bundle.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print("Bundled player: %d bytes" % len(payload))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent.parent / "bbb_presentation_downloader/resources")
    args = parser.parse_args()
    bundle(args.source, args.output)
