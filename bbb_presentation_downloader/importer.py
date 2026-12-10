"""Experimental data-only import for shared ZIPs and extracted folders."""

import hashlib
import json
import os
import re
from pathlib import Path
import secrets
import stat
import unicodedata
import zipfile
import zlib

from .archive import EXPORTER_VERSION
from .errors import ArchiveError
from .limits import Budget, CHUNK, STANDARD
from .locking import file_lock_beneath
from .manifest import DATA_CONTRACT, MAX_ENTRIES, MAX_MANIFEST_BYTES, SUPPORTED_DATA_CONTRACTS, unique_object, validate_manifest
from .paths import default_library
from .recording import DOCUMENTS, MAX_DOCUMENT_BYTES, parse_document, recording_data_name, safe_relative
from .storage import StorageRoot, file_identity, mkdir_private, open_beneath, open_regular


def _identity(name):
    return unicodedata.normalize("NFC", name).casefold()


def _selected(manifest):
    if manifest.get("status") != "complete":
        raise ArchiveError("The recording package is incomplete.")
    if (manifest.get("schema_version") == 2
            and manifest.get("data_contract") not in SUPPORTED_DATA_CONTRACTS):
        raise ArchiveError("This recording uses an unsupported playback data contract.")
    entries = [
        entry for entry in manifest["files"]
        if entry["path"].startswith("recording/")
        and recording_data_name(entry["path"][len("recording/"):])
    ]
    if not entries:
        raise ArchiveError("The recording package contains no supported data.")
    return entries


def _normalized(manifest, entries):
    normalized = {
        "schema_version": 2,
        "recording_id": manifest["recording_id"],
        "created_at": manifest["created_at"],
        "server_version": manifest.get("server_version"),
        "compatibility": "unverified",
        "status": "complete",
        "offline_audit": "unverified",
        "exporter_version": EXPORTER_VERSION,
        "data_contract": DATA_CONTRACT,
        "capabilities": manifest.get("capabilities", []),
        "absent": manifest.get("absent", []),
        "issues": manifest.get("issues", []),
        "files": sorted(entries, key=lambda entry: entry["path"]),
    }
    try:
        validate_manifest(normalized)
    except ValueError:
        raise ArchiveError("The imported recording manifest is invalid.") from None
    return normalized


def _copy(root, relative, storage, destination, entry, budget):
    try:
        stream, info = open_beneath(root, relative)
    except (ArchiveError, OSError):
        raise ArchiveError("The recording contains an unsafe data file.") from None
    if info.st_size != entry["size"]:
        stream.close()
        raise ArchiveError("The recording data size does not match its manifest.")
    try:
        storage.mkdir_parent(destination)
    except BaseException:
        stream.close()
        raise
    digest = hashlib.sha256()
    written = 0
    try:
        with stream, storage.open_private(destination, "xb") as target:
            for block in iter(lambda: stream.read(CHUNK), b""):
                budget.write(target, block, storage.path / destination)
                digest.update(block)
                written += len(block)
            target.flush()
            os.fsync(target.fileno())
            after = os.fstat(stream.fileno())
    except BaseException:
        try:
            storage.unlink(destination)
        except (ArchiveError, OSError):
            pass
        raise
    if (written != entry["size"] or digest.hexdigest() != entry["sha256"]
            or file_identity(info) != file_identity(after)):
        try:
            storage.unlink(destination)
        except (ArchiveError, OSError):
            pass
        raise ArchiveError("The recording data does not match its manifest.")


def _validate_documents(storage, staging, entries, budget):
    for entry in entries:
        relative = entry["path"][len("recording/"):]
        if relative not in DOCUMENTS:
            continue
        if entry["size"] > MAX_DOCUMENT_BYTES:
            raise ArchiveError("The recording package contains an oversized document.")
        budget.check()
        with storage.open(staging + "/" + entry["path"]) as stream:
            body = stream.read(MAX_DOCUMENT_BYTES + 1)
        if len(body) > MAX_DOCUMENT_BYTES:
            raise ArchiveError("The recording package contains an oversized document.")
        parse_document(relative, body)


def _folder(source, storage, staging, budget):
    for path in source.rglob("*"):
        budget.check()
        if path.is_symlink():
            raise ArchiveError("The recording folder contains a symbolic link.")
    manifest = _load(source)
    entries = _selected(manifest)
    budget.discover([entry["path"][len("recording/"):] for entry in entries], 0)
    for entry in entries:
        budget.check()
        _copy(source, entry["path"], storage, staging + "/" + entry["path"], entry, budget)
    _validate_documents(storage, staging, entries, budget)
    normalized = _normalized(manifest, entries)
    storage.write_json(staging + "/manifest.json", normalized, budget,
                       max_bytes=MAX_MANIFEST_BYTES)
    return normalized


def _load(root):
    try:
        stream, info = open_beneath(root, "manifest.json")
        with stream:
            body = stream.read(MAX_MANIFEST_BYTES + 1)
            after = os.fstat(stream.fileno())
        if len(body) > MAX_MANIFEST_BYTES or file_identity(info) != file_identity(after):
            raise ValueError()
        return validate_manifest(json.loads(body, object_pairs_hook=unique_object))
    except (ArchiveError, OSError, ValueError, TypeError, AttributeError, UnicodeError, RecursionError):
        raise ArchiveError("The recording manifest is missing or invalid.") from None


def _zip(stream, size, storage, staging, budget):
    try:
        if size > budget.limits.max_bytes:
            raise ArchiveError("The recording ZIP exceeds the input budget.")
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            if not infos or len(infos) > MAX_ENTRIES:
                raise ArchiveError("The recording archive has too many entries.")
            seen, directories, info_by_name = set(), set(), {}
            manifest_info = None
            total = 0
            for info in infos:
                budget.check()
                raw = info.filename[:-1] if info.is_dir() else info.filename
                if not raw:
                    continue
                safe_relative(raw)
                identity = _identity(raw)
                parents = {identity[:index] for index, char in enumerate(identity) if char == "/"}
                if identity in seen or identity in directories or parents & seen:
                    raise ArchiveError("The recording archive contains unsafe or duplicate paths.")
                seen.add(identity)
                if info.is_dir():
                    directories.update(parents | {identity})
                    continue
                mode = info.external_attr >> 16
                file_type = stat.S_IFMT(mode)
                if stat.S_ISLNK(mode) or file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
                    raise ArchiveError("The recording archive contains a symbolic link or special file.")
                if info.flag_bits & 1:
                    raise ArchiveError("Encrypted recording archives are not supported.")
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise ArchiveError("The recording archive uses an unsupported compression method.")
                if info.file_size < 0 or info.compress_size < 0:
                    raise ArchiveError("The recording archive has invalid sizes.")
                if info.compress_size and info.file_size > info.compress_size * 1000:
                    raise ArchiveError("The recording archive has an unsafe compression ratio.")
                total += info.file_size
                if total > budget.limits.max_bytes:
                    raise ArchiveError("The recording archive exceeds the extraction budget.")
                if raw == "manifest.json":
                    if manifest_info is not None or info.is_dir():
                        raise ArchiveError("The recording archive must contain one manifest.")
                    manifest_info = info
                info_by_name[raw] = info
            if manifest_info is None or manifest_info.file_size > MAX_MANIFEST_BYTES:
                raise ArchiveError("The recording archive has no valid manifest.")
            with archive.open(manifest_info) as stream:
                body = stream.read(MAX_MANIFEST_BYTES + 1)
            if len(body) > MAX_MANIFEST_BYTES:
                raise ArchiveError("The recording manifest is too large.")
            try:
                manifest = validate_manifest(json.loads(body, object_pairs_hook=unique_object))
            except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError):
                raise ArchiveError("The recording manifest is invalid.") from None
            entries = _selected(manifest)
            budget.discover([entry["path"][len("recording/"):] for entry in entries], 0)
            selected = {entry["path"] for entry in entries}
            for name in info_by_name:
                if name.startswith("recording/"):
                    relative = name[len("recording/"):]
                    if recording_data_name(relative) and name not in selected:
                        raise ArchiveError("The recording archive contains data outside its manifest.")
            budget.expect(total)
            for entry in entries:
                budget.check()
                info = info_by_name.get(entry["path"])
                if info is None or info.is_dir():
                    raise ArchiveError("A declared recording file is missing from the archive.")
                if info.file_size != entry["size"]:
                    raise ArchiveError("A declared recording file has an invalid size.")
                destination = staging + "/" + entry["path"]
                storage.mkdir_parent(destination)
                digest = hashlib.sha256()
                written = 0
                try:
                    with archive.open(info) as stream, storage.open_private(destination, "xb") as target:
                        for block in iter(lambda: stream.read(CHUNK), b""):
                            budget.write(target, block, storage.path / destination)
                            digest.update(block)
                            written += len(block)
                        target.flush()
                        os.fsync(target.fileno())
                except BaseException:
                    try:
                        storage.unlink(destination)
                    except (ArchiveError, OSError):
                        pass
                    raise
                if written != entry["size"] or digest.hexdigest() != entry["sha256"]:
                    try:
                        storage.unlink(destination)
                    except (ArchiveError, OSError):
                        pass
                    raise ArchiveError("The recording data does not match its manifest.")
            _validate_documents(storage, staging, entries, budget)
            normalized = _normalized(manifest, entries)
            storage.write_json(staging + "/manifest.json", normalized, budget,
                               max_bytes=MAX_MANIFEST_BYTES)
            return normalized
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, UnicodeError, NotImplementedError, RuntimeError):
        raise ArchiveError("The recording ZIP is missing, damaged or unreadable.") from None


def _cleanup_import_staging(storage, control=None):
    removed = False
    for name, info in storage.listdir(None, control):
        if not re.fullmatch(r"\.import-[0-9a-f]{16}", name):
            continue
        if control:
            control.check()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise ArchiveError("An import staging entry is not a directory.")
        storage.remove_tree(name)
        removed = True
    if removed:
        storage.fsync_directory(None)


def _publish(storage, staging, library, budget):
    for _ in range(10):
        budget.check()
        identifier = secrets.token_hex(8)
        try:
            storage.rename_directory(staging, "Recording-" + identifier)
        except FileExistsError:
            continue
        return identifier
    raise ArchiveError("Could not allocate a recording identifier.")


def _import_recording(source, library, budget):
    budget.space(library)
    with StorageRoot(library) as storage:
        with file_lock_beneath(storage, ".import.lock"):
            _cleanup_import_staging(storage, budget)
            staging = storage.temp_directory(".import-")
            try:
                if source.is_dir():
                    _folder(source, storage, staging, budget)
                elif source.is_file():
                    stream, info = open_regular(source)
                    with stream:
                        _zip(stream, info.st_size, storage, staging, budget)
                else:
                    raise ArchiveError("The recording source must be a ZIP file or an extracted folder.")
                budget.check()
                return _publish(storage, staging, library, budget)
            finally:
                try:
                    storage.remove_tree(staging)
                except (ArchiveError, OSError):
                    pass


def import_recording(source, library=None, limits=STANDARD, budget=None):
    source = Path(source)
    library = Path(library) if library is not None else default_library()
    mkdir_private(library)
    if source.is_symlink():
        raise ArchiveError("The recording source must not be a symbolic link.")
    if not source.exists():
        raise ArchiveError("The recording source does not exist.")
    if budget is not None:
        return _import_recording(source, library, budget)
    with Budget(limits) as owned:
        return _import_recording(source, library, owned)
