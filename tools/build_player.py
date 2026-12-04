#!/usr/bin/env python3
"""Build the pinned official player with local assets. No global installation."""

import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
from urllib.request import urlopen


HERE = Path(__file__).resolve().parent


def run(command, cwd, **kwargs):
    return subprocess.run(command, cwd=cwd, check=True, **kwargs)


def assets_package(info):
    with urlopen(info["url"], timeout=60) as response:
        payload = response.read(16 * 1024 * 1024 + 1)
    algorithm, expected = info["integrity"].split("-", 1)
    if (len(payload) > 16 * 1024 * 1024 or algorithm != "sha512"
            or base64.b64encode(hashlib.sha512(payload).digest()).decode() != expected):
        raise ValueError("Asset package integrity mismatch: " + info["name"])
    files = {}
    total = 0
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        for member in archive:
            parts = PurePosixPath(member.name).parts
            if not parts or parts[0] != "package" or ".." in parts or member.issym() or member.islnk():
                raise ValueError("Unsafe asset archive")
            if member.isfile():
                total += member.size
                if total > 64 * 1024 * 1024:
                    raise ValueError("Asset archive exceeds extraction limit")
                stream = archive.extractfile(member)
                files["/".join(parts[1:])] = stream.read()
    return files


def write(root, name, data):
    parts = PurePosixPath(name).parts
    if not parts or ".." in parts or name.startswith("/"):
        raise ValueError("Unsafe build output path")
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def load_overrides():
    root = HERE / "player-overrides"
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        raise ValueError("Invalid player override manifest")
    files = {}
    declared = set()
    for item in manifest["files"]:
        name = item.get("path")
        if (not isinstance(name, str) or not name.startswith("src/")
                or "\\" in name or ":" in name or ".." in PurePosixPath(name).parts
                or name.startswith("/")):
            raise ValueError("Unsafe player override path")
        if name in declared:
            raise ValueError("Duplicate player override path: " + name)
        declared.add(name)
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Unsafe player override path: " + name)
        body = path.read_bytes()
        if hashlib.sha256(body).hexdigest() != item.get("sha256"):
            raise ValueError("Player override hash mismatch: " + name)
        files[name] = (body, item.get("base_sha256"))
    actual = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}
    if actual != declared | {"manifest.json"}:
        raise ValueError("Player override directory contains undeclared files")
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return manifest, files, hashlib.sha256(canonical).hexdigest()


def build(source, work, output):
    lock = json.loads((HERE / "player-lock.json").read_text())
    source, work, output = source.resolve(), work.absolute(), output.absolute()
    revision = run(["git", "rev-parse", "HEAD"], source, capture_output=True, text=True).stdout.strip()
    if revision != lock["player"]["revision"]:
        raise ValueError("The source checkout must be at the revision in tools/player-lock.json")
    if run(["git", "status", "--porcelain", "--untracked-files=no"], source, capture_output=True, text=True).stdout:
        raise ValueError("The player source has tracked modifications; refusing to use it")
    if hashlib.sha256((source / "package-lock.json").read_bytes()).hexdigest() != lock["player"].get("upstream_package_lock_sha256"):
        raise ValueError("Unexpected upstream dependency lockfile")
    if work.exists() or output.exists():
        raise ValueError("Build work and output directories must not exist")
    work.mkdir(parents=True)
    # Export only tracked source files, never upstream node_modules or private files.
    paths = run(["git", "ls-files", "-z"], source, capture_output=True).stdout.decode().split("\0")
    for name in filter(None, paths):
        original = source / name
        if original.is_symlink() or not original.is_file():
            raise ValueError("Unsupported source entry")
        write(work, name, original.read_bytes())

    tracked_lock = (HERE / "player-package-lock.json").read_bytes()
    if hashlib.sha256(tracked_lock).hexdigest() != lock["player"].get("package_lock_sha256"):
        raise ValueError("Tracked player package lock does not match player-lock.json")
    write(work, "package-lock.json", tracked_lock)

    manifest, overrides, overrides_sha256 = load_overrides()
    if manifest.get("base_revision") != revision:
        raise ValueError("Player override manifest is for a different revision")
    if (manifest.get("adaptation") != lock["player"].get("adaptation")
            or overrides_sha256 != lock["player"].get("overrides_sha256")):
        raise ValueError("Player override provenance does not match tools/player-lock.json")
    for name, (body, base_sha256) in overrides.items():
        target = work / name
        if base_sha256 is not None:
            if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != base_sha256:
                raise ValueError("Player override base mismatch: " + name)
        elif target.exists():
            raise ValueError("Player override would replace an existing file: " + name)
        write(work, name, body)
        if name not in paths:
            paths.append(name)

    assets = work / "public/offline-assets"
    urls = {"fonts": {}, "icons": {}, "translations": {}, "embedIcons": {}}
    font_css = []
    for info in lock["assets"]:
        files = assets_package(info)
        name = info["name"].split("/")[-1]
        license_files = {key: value for key, value in files.items() if "license" in key.lower() or "ofl" in key.lower()}
        if not license_files:
            raise ValueError("Asset package is missing its license")
        for filename, data in license_files.items():
            write(assets, "licenses/" + name + "/" + filename, data)
        if name == "assets":
            for filename, data in files.items():
                if filename.startswith(("fonts/", "icons/", "translations/", "embed-icons/")):
                    write(assets, "bbb/" + filename, data)
                    if filename.startswith("icons/icon/") and filename.endswith(".svg"):
                        urls["icons"][Path(filename).stem] = "./offline-assets/bbb/" + filename
                    elif filename.startswith("translations/") and filename.endswith(".json"):
                        urls["translations"][Path(filename).stem] = "./offline-assets/bbb/" + filename
                    elif filename.startswith("embed-icons/") and filename.endswith(".png"):
                        urls["embedIcons"][Path(filename).stem] = "./offline-assets/bbb/" + filename
            fonts = {"draw": "Shantell_Sans-Normal-SemiBold.woff2", "serif": "IBMPlexSerif-Medium.woff2",
                     "sansSerif": "IBMPlexSans-Medium.woff2", "monospace": "IBMPlexMono-Medium.woff2"}
            for key, filename in fonts.items():
                if "fonts/" + filename not in files:
                    raise ValueError("Required TLdraw font is missing")
                urls["fonts"][key] = "./offline-assets/bbb/fonts/" + filename
        else:
            for css in ("index.css", "500.css"):
                if css not in files:
                    continue
                text = files[css].decode()
                for filename in re.findall(r"url\(['\"]?\./([^'\"\)]+)", text):
                    write(assets, "v1/" + name + "/" + filename, files[filename])
                write(assets, "v1/" + name + "/" + css, files[css])
                font_css.append('@import url("./v1/' + name + '/' + css + '");')
    write(assets, "v1-fonts.css", ("\n".join(font_css) + "\n").encode())
    offline_js = (
        "// Local adaptation of bbb-playback; generated by tools/build_player.py.\n"
        "import { setDefaultEditorAssetUrls, setDefaultUiAssetUrls } from '@bigbluebutton/tldraw';\n"
        "const assets = " + json.dumps(urls) + ";\n"
        "setDefaultEditorAssetUrls({fonts: assets.fonts});\nsetDefaultUiAssetUrls(assets);\n"
    )
    write(work, "src/offline.js", offline_js.encode())
    index = work / "src/index.js"
    original = index.read_text()
    anchor = "import './index.scss';"
    if original.count(anchor) != 1:
        raise ValueError("Upstream entry point changed")
    index.write_text(original.replace(anchor, anchor + "\nimport './offline';"))
    html = work / "public/index.html"
    html.write_text(html.read_text().replace("</head>", '<link rel="stylesheet" href="%PUBLIC_URL%/offline-assets/v1-fonts.css" />\n  </head>'))

    run(["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"], work)
    # CRA embeds every REACT_APP_* variable; never inherit unrelated app values.
    env = {key: value for key, value in os.environ.items() if not key.startswith("REACT_APP_")}
    env.update(PUBLIC_URL=".", REACT_APP_NO_ROUTER="1", GENERATE_SOURCEMAP="false",
               REACT_APP_BBB_PLAYBACK_BUILD=revision)
    run(["npm", "run", "build"], work, env=env)

    # Include exact modified application source and dependency lockfile.
    sources = work / "build/sources"
    sources.mkdir()
    with tarfile.open(sources / "bbb-playback.tar.gz", "w:gz") as archive:
        for name in [p for p in paths if p] + ["src/offline.js"]:
            archive.add(work / name, arcname="bbb-playback/" + name, recursive=False)
        archive.add(assets, arcname="bbb-playback/public/offline-assets")
        archive.add(HERE / "player-overrides/manifest.json",
                    arcname="bbb-playback/player-overrides.json", recursive=False)
    shutil.copyfile(HERE / "build_player.py", sources / "build_player.py")
    shutil.copyfile(HERE / "player-lock.json", sources / "player-lock.json")
    shutil.copyfile(HERE / "player-overrides/manifest.json", sources / "player-overrides.json")
    shutil.copyfile(work / "LICENSE", sources / "bbb-playback-LICENSE")
    # Retain dependency license notices, including nested dependencies.
    modules = work / "node_modules"
    for directory, subdirs, names in os.walk(modules):
        subdirs[:] = [n for n in subdirs if n != ".cache"]
        for name in names:
            if re.fullmatch(r"(?:license|licence|copying|notice)(?:[.\-_].*)?", name, re.I):
                path = Path(directory) / name
                if path.is_file() and not path.is_symlink() and path.stat().st_size < 1024 * 1024:
                    write(work / "build/licenses/dependencies", path.relative_to(modules).as_posix(), path.read_bytes())
    player = {"name": "bbb-playback", "version": json.loads((work / "package.json").read_text())["version"],
              "revision": revision, "standalone": True,
              "adaptation": manifest.get("adaptation"),
              "overrides_sha256": overrides_sha256,
              "asset_packages": [{"name": a["name"], "version": a["version"], "integrity": a["integrity"]} for a in lock["assets"]]}
    (work / "build/player.json").write_text(json.dumps(player, indent=2) + "\n")
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(work / "build", output)
    print("Standalone player built at " + str(output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        build(args.source, args.work_dir, args.output)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, "Build failed: " + str(error) + "\n")
