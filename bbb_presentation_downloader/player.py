"""Install the included official player without networking or build tools."""

import hashlib
import io
from importlib import resources
import json
import os
import re
from pathlib import Path
import stat
import uuid
import zipfile

from .errors import ArchiveError
from .locking import file_lock_beneath
from .paths import default_cache
from .recording import safe_relative
from .storage import StorageRoot, file_identity, mkdir_private, open_beneath
from .transfer import confined


# Reviewed application pin, independent of replaceable bundle metadata. This is
# an integrity anchor inside the app, not an external release signature.
BUNDLE_PIN = {'revision': 'a55b2d29451d3eca53796f9574dab70c69f81465',
              'version': '5.5.0', 'adaptation': 'sh06b2-content-policy-v1',
              'overrides_sha256': '29411962e6e24d18a3bbba96b705576347e9efe8edd05e659adc449b9b537726', 'size': 12557965,
              'sha256': '72aefadec88ff3dd0fe07b9ae2cd0a09bc45a2eefe4cb4af989f554a2e886153'}


def _bundle():
    try:
        metadata = json.loads(resources.read_binary("bbb_presentation_downloader.resources", "player-bundle.json"))
        payload = resources.read_binary("bbb_presentation_downloader.resources", "player.zip")
        if (metadata.get("schema_version") != 1 or any(metadata.get(key) != value for key, value in BUNDLE_PIN.items())
                or len(payload) != BUNDLE_PIN['size']
                or hashlib.sha256(payload).hexdigest() != metadata.get("sha256")):
            raise ValueError()
        files = {}
        folded = set()
        total = 0
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            if len(archive.infolist()) > 10000:
                raise ValueError()
            for entry in archive.infolist():
                # The generated bundle contains regular files only.
                if entry.is_dir() or stat.S_ISLNK(entry.external_attr >> 16):
                    raise ValueError()
                name = entry.filename
                safe_relative(name)
                if name.casefold() in folded or entry.file_size > 64 * 1024 * 1024:
                    raise ValueError()
                folded.add(name.casefold())
                total += entry.file_size
                if total > 256 * 1024 * 1024:
                    raise ValueError()
                files[name] = archive.read(entry)
        info = json.loads(files["player.json"])
        if info.get("standalone") is not True or info.get("revision") != metadata["revision"] or "index.html" not in files:
            raise ValueError()
        return metadata, files
    except (OSError, ValueError, KeyError, TypeError, AttributeError, zipfile.BadZipFile):
        raise ArchiveError("The included player is missing or damaged. Download a fresh copy of the application.") from None


def player_inventory(root):
    root = Path(root)
    files = set()
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ArchiveError("The player cache must not contain symbolic links.")
        if path.is_file():
            files.add(path.relative_to(root).as_posix())
    return frozenset(files)


def player_hashes(root):
    root = Path(root)
    _, expected_files = _bundle()
    expected = {name: (len(body), hashlib.sha256(body).hexdigest())
                for name, body in expected_files.items()}
    if set(player_inventory(root)) != set(expected):
        raise ArchiveError("The player cache does not match the pinned bundle.")
    result = {}
    for name in sorted(expected):
        stream, info = open_beneath(root, name)
        if info.st_size != expected[name][0]:
            stream.close()
            raise ArchiveError("The player cache does not match the pinned bundle.")
        digest = hashlib.sha256()
        with stream:
            body = stream.read(expected[name][0] + 1)
            digest.update(body)
            after = os.fstat(stream.fileno())
        if (len(body) != expected[name][0]
                or file_identity(info) != file_identity(after)):
            raise ArchiveError("The player cache changed while it was being verified.")
        result[name] = (info.st_size, digest.hexdigest())
        if result[name] != expected[name]:
            raise ArchiveError("The player cache does not match the pinned bundle.")
    return result

def _matches(storage, relative, files, budget=None):
    try:
        root_info = storage.stat(relative)
    except (FileNotFoundError, NotADirectoryError):
        return False
    if stat.S_ISLNK(root_info.st_mode) or not stat.S_ISDIR(root_info.st_mode):
        return False
    expected = {name: (len(body), hashlib.sha256(body).hexdigest())
                for name, body in files.items()}
    actual = set()
    try:
        for name, info in storage.walk(relative, budget):
            if stat.S_ISLNK(info.st_mode):
                return False
            if not stat.S_ISREG(info.st_mode):
                continue
            short = name[len(relative) + 1:]
            if short not in expected or info.st_size != expected[short][0]:
                return False
            if storage.digest(name, budget) != expected[short]:
                return False
            actual.add(short)
    except (FileNotFoundError, NotADirectoryError):
        return False
    return actual == set(expected)


def _cleanup_preparing(storage, target_name, control=None):
    prefix = "preparing-" + target_name + "-"
    removed = False
    for name, info in storage.listdir(None, control):
        if not name.startswith(prefix) or not re.fullmatch(r"[0-9a-f]{16}", name[len(prefix):]):
            continue
        if control:
            control.check()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise ArchiveError("Player preparation staging is not a directory.")
        storage.remove_tree(name)
        removed = True
    if removed:
        storage.fsync_directory(None)


def ensure_player(cache_dir=None, budget=None):
    metadata, files = _bundle()
    if budget:
        budget.check()
    cache = Path(cache_dir) if cache_dir is not None else default_cache()
    if budget:
        budget.space(cache, sum(map(len, files.values())))
    if cache.is_symlink():
        raise ArchiveError("The player cache must not be a symbolic link.")
    mkdir_private(cache)
    target = confined(cache, metadata["sha256"])
    target_name = metadata["sha256"]
    with StorageRoot(cache) as storage:
        with file_lock_beneath(storage, target_name + ".lock"):
            _cleanup_preparing(storage, target_name, budget)
            if _matches(storage, target_name, files, budget):
                return target
            temporary = storage.temp_directory("preparing-" + target_name + "-")
            try:
                for name, body in files.items():
                    if budget:
                        budget.check()
                    path = temporary + "/player/" + name
                    storage.mkdir_parent(path)
                    with storage.open_private(path, "xb") as stream:
                        if budget:
                            budget.write(stream, body, storage.path / path, count=False)
                        else:
                            stream.write(body)
                        stream.flush()
                        os.fsync(stream.fileno())
                try:
                    target_info = storage.stat(target_name)
                except FileNotFoundError:
                    target_info = None
                if target_info is not None:
                    preserved = target_name + ".preserved-" + uuid.uuid4().hex
                    if stat.S_ISLNK(target_info.st_mode):
                        raise ArchiveError("The player cache target is not a directory.")
                    if stat.S_ISDIR(target_info.st_mode):
                        storage.rename_directory(target_name, preserved)
                    else:
                        storage.replace(target_name, preserved)
                storage.rename_directory(temporary + "/player", target_name)
            finally:
                try:
                    storage.remove_tree(temporary)
                except (ArchiveError, OSError):
                    pass
        return target
