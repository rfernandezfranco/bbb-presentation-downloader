"""Install the included official player without networking or build tools."""

import hashlib
import io
from importlib import resources
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import uuid
import zipfile

from .errors import ArchiveError
from .locking import file_lock
from .paths import default_cache
from .recording import safe_relative
from .transfer import confined, file_hash


def _bundle():
    try:
        metadata = json.loads(resources.read_binary("bbb_presentation_downloader.resources", "player-bundle.json"))
        payload = resources.read_binary("bbb_presentation_downloader.resources", "player.zip")
        if (metadata.get("schema_version") != 1 or not metadata.get("revision")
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


def _matches(root, files):
    if not root.is_dir() or root.is_symlink():
        return False
    actual = set()
    for path in root.rglob("*"):
        if path.is_symlink():
            return False
        if path.is_file():
            name = path.relative_to(root).as_posix()
            if name not in files or path.stat().st_size != len(files[name]):
                return False
            if file_hash(path) != hashlib.sha256(files[name]).hexdigest():
                return False
            actual.add(name)
    return actual == set(files)


def ensure_player(cache_dir=None):
    metadata, files = _bundle()
    cache = Path(cache_dir) if cache_dir is not None else default_cache()
    if cache.is_symlink():
        raise ArchiveError("The player cache must not be a symbolic link.")
    cache.mkdir(parents=True, exist_ok=True)
    target = confined(cache, metadata["sha256"])
    lock = confined(cache, metadata["sha256"] + ".lock")
    with file_lock(lock):
        if _matches(target, files):
            return target
        with TemporaryDirectory(prefix="preparing-", dir=str(cache)) as temporary:
            prepared = Path(temporary) / "player"
            prepared.mkdir()
            for name, body in files.items():
                path = confined(prepared, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
            if target.exists():
                # Preserve unexpected content rather than silently discarding it.
                target.rename(cache / (metadata["sha256"] + ".preserved-" + uuid.uuid4().hex))
            prepared.rename(target)
        return target
