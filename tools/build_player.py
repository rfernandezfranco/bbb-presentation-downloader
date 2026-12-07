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
import platform


HERE = Path(__file__).resolve().parent


def run(command, cwd=None, **kwargs):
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
    reserved = {"CON", "PRN", "AUX", "NUL"} | {"COM" + str(i) for i in range(1, 10)} | {"LPT" + str(i) for i in range(1, 10)}
    if (not parts or ".." in parts or name.startswith("/")
            or "\\" in name or ":" in name or any(part in ("", ".") for part in parts)
            or any(ord(char) < 32 or char in '<>"|?*' for char in name)
            or any(part.endswith((" ", ".")) or part.split(".")[0].upper() in reserved
                   for part in parts)):
        raise ValueError("Unsafe build output path")
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def npm_command():
    explicit = os.environ.get("PLAYER_NPM")
    if explicit:
        return explicit
    name = "npm.cmd" if os.name == "nt" else "npm"
    return shutil.which(name) or name


def build_environment(work):
    environment = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(work / ".home"),
        "TMPDIR": str(work / ".tmp"),
        "CI": "false",
        "TZ": "UTC",
        "LC_ALL": "C",
        "NODE_OPTIONS": "",
        "NPM_CONFIG_USERCONFIG": str(work / ".npmrc"),
        "NPM_CONFIG_CACHE": str(work / ".npm-cache"),
    }
    if os.name == "nt":
        for key in ("SystemRoot", "WINDIR", "COMSPEC", "PATHEXT", "NUMBER_OF_PROCESSORS",
                    "PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432", "OS"):
            if key in os.environ:
                environment[key] = os.environ[key]
        environment.update({
            "USERPROFILE": str(work / ".home"),
            "APPDATA": str(work / ".home/AppData/Roaming"),
            "LOCALAPPDATA": str(work / ".home/AppData/Local"),
            "TEMP": str(work / ".tmp"),
            "TMP": str(work / ".tmp"),
        })
    return environment


def canonical_source_entries(root, names, modes):
    entries = []
    seen = set()
    for name in sorted(names, key=lambda value: value.encode("utf-8")):
        if name in seen:
            raise ValueError("Duplicate source entry: " + name)
        seen.add(name)
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Unsafe source entry: " + name)
        mode = 0o755 if modes.get(name) == "100755" else 0o644
        entries.append((name, path.read_bytes(), mode))
    return entries


def write_source_archive(target, entries):
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as raw:
        with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as archive:
            for name, data, mode in sorted(entries, key=lambda item: item[0].encode("utf-8")):
                info = tarfile.TarInfo("bbb-playback/" + name)
                info.size = len(data)
                info.mtime = 0
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                info.mode = mode
                info.type = tarfile.REGTYPE
                archive.addfile(info, io.BytesIO(data))


def load_overrides():
    root = HERE / "player-overrides"
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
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


def check_toolchain(lock, allow_python_patch=False):
    expected = lock["player"].get("toolchain", {})
    actual = {
        "node": run(["node", "--version"], capture_output=True, text=True).stdout.strip(),
        "npm": run([npm_command(), "--version"], capture_output=True, text=True).stdout.strip(),
        "python": platform.python_version(),
    }
    for key, value in expected.items():
        actual_value = actual.get(key)
        if key == "python" and allow_python_patch:
            matches = (isinstance(actual_value, str) and isinstance(value, str)
                       and ".".join(actual_value.split(".")[:2]) == ".".join(value.split(".")[:2]))
        else:
            matches = actual_value == value
        if not matches:
            raise ValueError("Unsupported player build toolchain %s: expected %s, got %s"
                             % (key, value, actual_value))
    return actual


def build(source, work, output, allow_python_patch=False):
    lock = json.loads((HERE / "player-lock.json").read_text())
    source, work, output = source.resolve(), work.absolute(), output.absolute()
    revision = run(["git", "rev-parse", "HEAD"], source, capture_output=True, text=True).stdout.strip()
    if revision != lock["player"]["revision"]:
        raise ValueError("The source checkout must be at the revision in tools/player-lock.json")
    if run(["git", "status", "--porcelain", "--untracked-files=no"], source, capture_output=True, text=True).stdout:
        raise ValueError("The player source has tracked modifications; refusing to use it")
    check_toolchain(lock, allow_python_patch)
    if work.exists() or output.exists():
        raise ValueError("Build work and output directories must not exist")
    work.mkdir(parents=True)
    # Export tracked blobs from the pinned commit, not the mutable worktree.
    listing = run(["git", "ls-tree", "-r", "-z", "HEAD"], source, capture_output=True).stdout
    paths, modes = [], {}
    for line in listing.split(b"\0"):
        if not line:
            continue
        metadata, name = line.split(b"\t", 1)
        mode, kind, oid = metadata.split(b" ")
        if kind != b"blob" or mode not in (b"100644", b"100755"):
            raise ValueError("Unsupported source entry")
        relative = name.decode("utf-8")
        paths.append(relative)
        modes[relative] = mode.decode("ascii")
        body = run(["git", "cat-file", "blob", oid.decode("ascii")], source,
                   capture_output=True).stdout
        write(work, relative, body)
    if len(paths) != len({name.casefold() for name in paths}):
        raise ValueError("Player source contains case-colliding paths")

    if hashlib.sha256((work / "package-lock.json").read_bytes()).hexdigest() != lock["player"].get("upstream_package_lock_sha256"):
        raise ValueError("Unexpected upstream dependency lockfile")
    upstream_package = (work / "package.json").read_bytes()
    if hashlib.sha256(upstream_package).hexdigest() != lock["player"].get("upstream_package_json_sha256"):
        raise ValueError("Upstream package metadata does not match player-lock.json")
    tracked_package = (HERE / "player-package.json").read_bytes()
    if hashlib.sha256(tracked_package).hexdigest() != lock["player"].get("package_json_sha256"):
        raise ValueError("Tracked player package metadata does not match player-lock.json")
    write(work, "package.json", tracked_package)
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
    original = index.read_bytes()
    anchor = b"import './index.scss';"
    if original.count(anchor) != 1:
        raise ValueError("Upstream entry point changed")
    index.write_bytes(original.replace(anchor, anchor + b"\nimport './offline';"))
    html = work / "public/index.html"
    html.write_bytes(html.read_bytes().replace(
        b"</head>", b'<link rel="stylesheet" href="%PUBLIC_URL%/offline-assets/v1-fonts.css" />\n  </head>'))
    build_env_file = (
        "PUBLIC_URL=.\n"
        "REACT_APP_BBB_PLAYBACK_BUILD=" + revision + "\n"
        "REACT_APP_NO_ROUTER=1\n"
        "GENERATE_SOURCEMAP=false\n"
    ).encode("utf-8")
    write(work, ".env.production", build_env_file)

    npm_env = build_environment(work)
    for path in (work / ".home", work / ".tmp", work / ".npm-cache",
                 work / ".home/AppData/Roaming", work / ".home/AppData/Local"):
        path.mkdir(parents=True, exist_ok=True)
    (work / ".npmrc").write_bytes(b"")
    npm = npm_command()
    run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"], work, env=npm_env)
    run([npm, "run", "build"], work, env=npm_env)

    source_names = [p for p in paths if p] + ["src/offline.js"]
    entries = canonical_source_entries(
        work, source_names,
        {name: modes.get(name, "100644") for name in source_names})
    for path in sorted(assets.rglob("*"), key=lambda item: item.as_posix().encode("utf-8")):
        if path.is_file():
            entries.append(("public/offline-assets/" + path.relative_to(assets).as_posix(),
                             path.read_bytes(), 0o644))
    if len(entries) != len({name.casefold() for name, _data, _mode in entries}):
        raise ValueError("Player source contains case-colliding entries")
    embedded_lock = json.loads((HERE / "player-lock.json").read_bytes())
    embedded_lock["player"].pop("source_archive_sha256", None)
    entries.extend([
        ("player-overrides.json", (HERE / "player-overrides/manifest.json").read_bytes(), 0o644),
        ("build_player.py", (HERE / "build_player.py").read_bytes(), 0o644),
        ("bundle_player.py", (HERE / "bundle_player.py").read_bytes(), 0o644),
        ("player-lock.json", (json.dumps(embedded_lock, indent=2) + "\n").encode(), 0o644),
        ("player-package.json", (HERE / "player-package.json").read_bytes(), 0o644),
        ("upstream-package.json", upstream_package, 0o644),
        (".env.production", build_env_file, 0o644),
        ("bbb-playback-LICENSE", (work / "LICENSE").read_bytes(), 0o644),
    ])
    sources = work / "build/sources"
    sources.mkdir()
    write_source_archive(sources / "bbb-playback.tar", entries)
    shutil.copyfile(HERE / "build_player.py", sources / "build_player.py")
    (sources / "player-lock.json").write_bytes(
        (json.dumps(embedded_lock, indent=2) + "\n").encode("utf-8"))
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
    player = {"name": "bbb-playback", "version": json.loads((work / "package.json").read_bytes())["version"],
              "revision": revision, "standalone": True,
              "adaptation": manifest.get("adaptation"),
              "overrides_sha256": overrides_sha256,
              "toolchain": check_toolchain(lock, allow_python_patch),
              "asset_packages": [{"name": a["name"], "version": a["version"], "integrity": a["integrity"]} for a in lock["assets"]]}
    (work / "build/player.json").write_bytes((json.dumps(player, indent=2) + "\n").encode("utf-8"))
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(work / "build", output)
    print("Standalone player built at " + str(output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--allow-python-patch", action="store_true")
    args = parser.parse_args()
    try:
        build(args.source, args.work_dir, args.output, args.allow_python_patch)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, "Build failed: " + str(error) + "\n")
