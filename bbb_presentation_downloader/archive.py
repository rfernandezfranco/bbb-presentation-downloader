"""Create, inventory, verify and distribute presentation archives."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from collections import deque
from datetime import datetime, timezone
import hashlib
from importlib import resources
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import zipfile
import zlib

from .errors import ArchiveError, OperationStopped
from .limits import Budget, STANDARD, CHUNK, MiB
from .locking import file_lock_beneath
from .manifest import DATA_CONTRACT, MAX_MANIFEST_BYTES, unique_object, validate_manifest
from .network import NetworkPolicy
from .storage import (StorageRoot, file_identity, mkdir_private,
                      open_beneath, open_regular)
from .recording import (DOCUMENTS, MAX_DOCUMENT_BYTES, MEDIA, RecordingSource, dependencies,
                        parse_document, recording_data_name)
from .transfer import Transfer, confined, file_hash


EXPORTER_VERSION = 'bbb-presentation-downloader-1'
ARCHIVE_LOCK = '.download.lock'
_ROOT_TEMP = re.compile(r'(?:\.download-state\.json|manifest\.json)\.[0-9a-f]{16}\.tmp$')
_TRANSFER_TEMP = re.compile(r'[0-9a-f]{64}\.json\.[0-9a-f]{16}\.tmp$')
_TRANSFER_GENERATED = re.compile(r'[0-9a-f]{64}\.generated$')
_TRANSFER_PART = re.compile(r'([0-9a-f]{64})\.part$')
_TRANSFER_RECEIPT = re.compile(r'[0-9a-f]{64}\.json$')

RUNTIME_MODULES = ('__init__.py', '__main__.py', 'app.py', 'archive.py', 'cli.py',
                   'errors.py', 'http_service.py', 'importer.py', 'limits.py', 'locking.py', 'manifest.py', 'network.py',
                   'paths.py', 'player.py', 'recording.py', 'runtime.py', 'server.py',
                   'storage.py', 'transfer.py')


def _entry(root, path, kind, control=None):
    return {"path": path.relative_to(root).as_posix(), "size": path.stat().st_size,
            "sha256": file_hash(path, control), "kind": kind}


def _rooted_entry(storage, relative, kind, control=None):
    size, digest = storage.digest(relative, control)
    return {"path": relative, "size": size, "sha256": digest, "kind": kind}


def _player_files(player_dir, budget=None):
    root = Path(player_dir).resolve()
    if not (root / "index.html").is_file() or not (root / "player.json").is_file():
        raise ArchiveError("El reproductor requiere index.html y player.json; consultar tools/build_player.py.")
    try:
        info = json.loads((root / "player.json").read_text(encoding="utf-8"))
        if info.get("standalone") is not True or not info.get("revision"):
            raise ValueError()
    except (ValueError, AttributeError):
        raise ArchiveError("Metadatos del reproductor no válidos.") from None
    files = []
    for path in root.rglob("*"):
        if budget:
            budget.check()
        relative = path.relative_to(root).as_posix()
        confined(root, relative)
        if not path.is_file():
            continue
        if relative.split("/")[0] in set(DOCUMENTS) | {"video", "audio", "deskshare", "presentation", "captions"}:
            raise ArchiveError("Un archivo del reproductor colisiona con recursos de la grabación.")
        files.append((relative, path))
        if len(files) > 10000 or path.stat().st_size > 64 * MiB:
            raise ArchiveError('Custom player exceeds its file limits.')
    if sum(path.stat().st_size for _, path in files) > 256 * MiB:
        raise ArchiveError('Custom player exceeds its total size limit.')
    return info, files


def _cleanup_transfer_work(storage, control=None):
    try:
        entries = storage.listdir(".transfer", control)
    except FileNotFoundError:
        return
    receipts = {name for name, _ in entries if _TRANSFER_RECEIPT.fullmatch(name)}
    removed = False
    for name, info in entries:
        part = _TRANSFER_PART.fullmatch(name)
        if not (_TRANSFER_TEMP.fullmatch(name) or _TRANSFER_GENERATED.fullmatch(name)
                or (part and part.group(1) + ".json" not in receipts)):
            continue
        if control:
            control.check()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ArchiveError("A transfer crash temporary is not a regular single-link file.")
        storage.unlink(".transfer/" + name)
        removed = True
    if removed:
        storage.fsync_directory(".transfer")


def _cleanup_root_temps(storage, control=None):
    for name, info in storage.listdir(None, control):
        if not _ROOT_TEMP.fullmatch(name):
            continue
        if control:
            control.check()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ArchiveError("A crash temporary is not a regular single-link file.")
        storage.unlink(name)
    storage.fsync_directory(None)


def download(url, output=None, player_dir=None, resume=False, progress=None, approved_origin=None, network_policy=None,
             limits=STANDARD, budget=None, data_only=False):
    if budget is None:
        with Budget(limits) as operation:
            return download(url, output, player_dir, resume, progress, approved_origin, network_policy,
                            limits, operation, data_only)
    budget.check()
    if data_only and player_dir is not None:
        raise ArchiveError("--data-only cannot be combined with --player-dir.")
    source = RecordingSource.parse(url)
    network_policy = network_policy or NetworkPolicy.prepare(source.base_url, approved_origin, control=budget)
    network_policy.check_url(source.base_url)
    if output is None:
        from .paths import recording_folder
        output = recording_folder(url)
        resume = resume or (output / ".download-state.json").is_file()
    if data_only:
        player, player_files = None, ()
    else:
        if player_dir is None:
            from .player import ensure_player
            player_dir = ensure_player(budget=budget)
        player, player_files = _player_files(player_dir, budget)
    output = Path(output).absolute()
    budget.space(output)
    budget.seed(output)
    if output.is_symlink():
        raise ArchiveError("El directorio de salida no puede ser un enlace simbólico.")
    identity = hashlib.sha256(source.base_url.encode()).hexdigest()
    state_path = output / ".download-state.json"
    state = {"identity": identity, "format": 2 if data_only else 1, "owned_files": []}
    # A stop before the first state snapshot can leave only the OS lock marker;
    # it carries no recording data and is safe to reuse under the same lock.
    if output.exists() and any(path.name != '.download.lock' and not _ROOT_TEMP.fullmatch(path.name) for path in output.iterdir()):
        try:
            if not resume or not state_path.is_file() or state_path.is_symlink():
                raise ValueError()
            with state_path.open('rb') as stream:
                body = stream.read(MAX_MANIFEST_BYTES + 1)
            if len(body) > MAX_MANIFEST_BYTES:
                raise ValueError()
            state = json.loads(body)
            if isinstance(state, dict) and state.get("format", 1) != (2 if data_only else 1):
                raise ArchiveError("La salida usa otro formato; usá una carpeta --output nueva.")
            if (not isinstance(state, dict) or state.get("identity") != identity
                    or state.get("format", 1) != (2 if data_only else 1)
                    or not isinstance(state.get("owned_files"), list)
                    or len(state['owned_files']) > budget.limits.max_resources + 10000):
                raise ValueError()
        except (ValueError, AttributeError, UnicodeError, RecursionError):
            raise ArchiveError("La salida ya contiene archivos; --resume requiere una descarga propia del mismo origen.") from None
        allowed = {".download-state.json", "manifest.json", ".download.lock", '.download-ownership.jsonl'}
        for name in state["owned_files"]:
            confined(output, name)
            allowed.add(name)
        journal = confined(output, '.download-ownership.jsonl')
        if journal.exists():
            if journal.stat().st_size > 64 * MiB:
                raise ArchiveError('Ownership journal exceeds its size limit.')
            with journal.open('rb') as stream:
                for count, line in enumerate(stream):
                    budget.check()
                    if count > budget.limits.max_resources + 10000 or len(line) > 8192:
                        raise ArchiveError('Ownership journal exceeds its entry limit.')
                    if not line.endswith(b'\n'):
                        break  # A crash can leave a final incomplete append.
                    try:
                        entry = json.loads(line)
                        path = confined(output, entry['path'])
                        if path.is_file() and path.stat().st_size == entry['size'] and file_hash(path, budget) == entry['sha256']:
                            allowed.add(entry['path'])
                    except (ValueError, KeyError, TypeError, RecursionError):
                        raise ArchiveError('Invalid ownership journal.') from None
        # Recover completed transfers if interrupted before the main thread
        # recorded their ownership. Only a matching completed receipt suffices.
        transfer_dir = confined(output, ".transfer")
        if transfer_dir.exists():
            for receipt in transfer_dir.glob("*.json"):
                budget.check()
                if receipt.is_symlink():
                    raise ArchiveError("Recibo de transferencia inseguro.")
                try:
                    with receipt.open('rb') as stream:
                        data = json.loads(stream.read(128 * 1024 + 1))
                    name = data["name"]
                    if hashlib.sha256(name.encode()).hexdigest() != receipt.stem:
                        continue
                    target = confined(output, "recording/" + name)
                    if (target.is_file() and target.stat().st_size == data.get("size")
                            and file_hash(target, budget) == data.get("sha256")):
                        allowed.add("recording/" + name)
                except (KeyError, ValueError, TypeError, AttributeError):
                    continue
        for path in output.rglob("*"):
            budget.check()
            name = path.relative_to(output).as_posix()
            if path.is_symlink():
                raise ArchiveError("La salida contiene archivos ajenos o enlaces simbólicos; no se reanuda para preservarlos.")
            if _ROOT_TEMP.fullmatch(name):
                continue
            if path.is_file() and name not in allowed and not name.startswith(".transfer/"):
                raise ArchiveError("La salida contiene archivos ajenos o enlaces simbólicos; no se reanuda para preservarlos.")
        state['owned_files'] = sorted(allowed - {'.download-state.json', 'manifest.json', '.download.lock', '.download-ownership.jsonl'})
    mkdir_private(output)
    storage = StorageRoot(output)
    try:
        with file_lock_beneath(storage, ".download.lock"):
            try:
                _cleanup_root_temps(storage, budget)
                _cleanup_transfer_work(storage, budget)
                if state_path.is_symlink():
                    raise ArchiveError("La salida contiene un estado de descarga inseguro.")
                if state_path.is_file():
                    try:
                        with state_path.open('rb') as stream:
                            locked_state = json.loads(stream.read(MAX_MANIFEST_BYTES + 1))
                        if (not isinstance(locked_state, dict)
                                or locked_state.get("format", 1) != (2 if data_only else 1)):
                            raise ValueError()
                    except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
                        raise ArchiveError("La salida cambió de formato o su estado no es válido; usá una carpeta --output nueva.") from None
                old_manifest = confined(output, 'manifest.json')
                if old_manifest.is_file():
                    existing = load_manifest(output)
                    if existing.get("schema_version") != (2 if data_only else 1):
                        raise ArchiveError("La salida cambió de formato; usá una carpeta --output nueva.")
                storage.write_json(".download-state.json", state, budget,
                                   max_bytes=MAX_MANIFEST_BYTES)
                with storage.open_private(".download-ownership.jsonl", "wb"):
                    pass  # The state snapshot now includes all recovered journal entries.
                if old_manifest.is_file():
                    manifest = load_manifest(output)
                    manifest['status'] = 'incomplete'
                    storage.write_json("manifest.json", manifest, budget,
                                       max_bytes=MAX_MANIFEST_BYTES)
                try:
                    return _download(source, output, player, player_files, state, progress, network_policy, budget, storage, data_only)
                finally:
                    state['owned_files'] = sorted(state['owned_files'])
                    # Receipts and the append-only journal remain the crash-recovery
                    # authority if a final snapshot cannot be safely written.
                    if shutil.disk_usage(output).free >= budget.limits.min_free_bytes + MAX_MANIFEST_BYTES:
                        try:
                            storage.write_json(".download-state.json", state,
                                               max_bytes=MAX_MANIFEST_BYTES)
                        except (ArchiveError, OSError):
                            pass
            finally:
                storage.close()
    finally:
        storage.close()

def _download(source, output, player, player_files, state, progress, network_policy, budget, storage, data_only=False):
    state['owned_files'] = set(state['owned_files'])
    scheduled = set()
    def own(names, staged=None):
        for name in names:
            budget.check()
            if name in state['owned_files']:
                if staged:
                    storage.replace(staged, name)
                continue
            # Downloaded files have hash-checked transfer receipts. Generated
            # files use an append-only hash receipt instead of rewriting the
            # complete ownership list for each small player asset.
            if not (name.startswith('recording/') and name[len('recording/'):] in scheduled):
                entry = _rooted_entry(storage, staged or name, 'owned', budget)
                entry['path'] = name
                body = (json.dumps(entry) + '\n').encode('utf-8')
                journal_name = '.download-ownership.jsonl'
                journal = confined(output, journal_name)
                if storage.stat(journal_name).st_size + len(body) > 64 * MiB:
                    budget.fail('resources')
                with storage.open_private(journal_name, 'ab') as stream:
                    budget.write(stream, body, journal, count=False)
                    stream.flush()
                    os.fsync(stream.fileno())
            if staged:
                budget.check()
                storage.replace(staged, name)
            state['owned_files'].add(name)

    def publish(name, body=None, source=None, executable=False):
        stage = ".transfer/" + hashlib.sha256(name.encode()).hexdigest() + ".generated"
        storage.mkdir_parent(name)
        if source is None:
            storage.write_private(stage, body, budget)
        else:
            with source.open('rb') as source_stream, storage.open_private(stage, 'wb') as destination_stream:
                for block in iter(lambda: source_stream.read(CHUNK), b''):
                    budget.write(destination_stream, block, storage.path / stage, count=False)
        if executable:
            storage.chmod(stage, 0o700)
        storage.fsync_file(stage)
        # Journal the complete staged hash before publishing a new final path.
        # A stop at any earlier point leaves only recoverable work files.
        own([name], staged=stage)
        return name

    recording = confined(output, "recording")
    work = confined(output, ".transfer")
    storage.mkdir("recording")
    storage.mkdir(".transfer")
    transfer = Transfer(source, recording, work, network_policy=network_policy, budget=budget)
    found, absent, issues = {}, set(), set()

    def fetch(name):
        if progress:
            progress(name)
        try:
            path = transfer.get(name)
            return name, path, None
        except OperationStopped as error:
            budget.abort(error)
            raise
        except ArchiveError as error:
            return name, None, str(error)

    initial = budget.discover(sorted(set(DOCUMENTS) | set(MEDIA)), 0)
    pending = deque((name, 0) for name in initial)
    with ThreadPoolExecutor(max_workers=4) as executor:
        while pending:
            budget.check()
            batch = [pending.popleft() for _ in range(min(4, len(pending)))]
            jobs = [name for name, _ in batch]
            depths = dict(batch)
            scheduled.update(jobs)
            for name, path, error in executor.map(fetch, jobs):
                if error:
                    issues.add(name + ": " + error)
                    continue
                if path is None:
                    absent.add(name)
                    continue
                own(["recording/" + name])
                try:
                    if name.endswith((".xml", ".svg", ".json", ".html", ".css", ".vtt")):
                        budget.check()
                        local, external = dependencies(name, path.read_bytes(), max_references=budget.limits.max_references, control=budget)
                        depth = depths[name] + 1
                        pending.extend((ref, depth) for ref in budget.discover(sorted(local), depth))
                        issues.update(external)
                    elif name.lower().endswith((".mp4", ".webm")):
                        with storage.open("recording/" + name) as stream:
                            prefix = stream.read(MiB)
                        if name.lower().endswith(".webm"):
                            valid_media = prefix.startswith(b"\x1aE\xdf\xa3") and len(prefix) >= 4
                        else:
                            valid_media = False
                            offset = 0
                            while offset + 8 <= len(prefix):
                                size = int.from_bytes(prefix[offset:offset + 4], "big")
                                kind = prefix[offset + 4:offset + 8]
                                if kind == b"ftyp":
                                    valid_media = True
                                    break
                                if size < 8:
                                    break
                                offset += size
                        if not valid_media:
                            try:
                                storage.unlink("recording/" + name)
                                parent = name.rsplit("/", 1)[0] if "/" in name else ""
                                if parent:
                                    storage.fsync_directory("recording/" + parent)
                            except (ArchiveError, OSError):
                                raise ArchiveError("No se pudo eliminar un medio no válido.") from None
                            state["owned_files"].discard("recording/" + name)
                            raise ArchiveError("La respuesta no tiene una cabecera de medio reconocida.")
                    found[name] = path
                except OperationStopped as error:
                    budget.abort(error)
                    raise
                except ArchiveError as error:
                    issues.add(name + ": " + str(error))

    for name in ("metadata.xml", "shapes.svg"):
        if name not in found:
            issues.add(name + ": recurso obligatorio ausente o inválido")
    for name in scheduled - set(DOCUMENTS) - set(MEDIA):
        if name not in found:
            issues.add(name + ": dependencia ausente o inválida")
    if not any(name in found for name in MEDIA[:3]):
        issues.add("No hay un medio principal reproducible.")
    if "deskshare.xml" in found:
        root = parse_document("deskshare.xml", found["deskshare.xml"].read_bytes())
        if any(e.tag.rsplit("}", 1)[-1] == "event" for e in root.iter()):
            primary_formats = {n.rsplit(".", 1)[-1] for n in MEDIA[:3] if n in found}
            if not any("deskshare/deskshare." + ext in found for ext in primary_formats):
                issues.add("Pantalla compartida sin un medio compatible con el medio principal.")

    capabilities = set()
    mapping = {"shapes.svg": "slides", "cursor.xml": "cursor", "panzooms.xml": "zoom",
               "slides_new.xml": "chat", "notes.html": "notes", "captions.json": "captions",
               "polls.json": "polls", "tldraw.json": "tldraw", "layout.xml": "layout",
               "deskshare.xml": "screenshare", "external_videos.json": "external_videos"}
    capabilities.update(value for name, value in mapping.items() if name in found)
    version = None
    if "tldraw.json" in found:
        data = parse_document("tldraw.json", found["tldraw.json"].read_bytes())
        value = data.get("bbb_version")
        if isinstance(value, str) and re.fullmatch(r"\d+\.\d+(?:\.\d+)?(?:-[a-zA-Z0-9.]+)?", value):
            version = value

    # Invalid downloaded files are removed during validation; the manifest records
    # the issue without inventorying rejected bytes.
    if data_only:
        files = []
        affected = set()
        for relative, info in storage.walk("recording", budget):
            if not relative.startswith("recording/"):
                continue
            relative = relative[len("recording/"):]
            name = "recording/" + relative
            if stat.S_ISDIR(info.st_mode):
                continue
            if (stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode)
                    or not recording_data_name(relative)):
                try:
                    storage.unlink(name)
                except (ArchiveError, OSError):
                    raise ArchiveError("No se pudo eliminar un recurso fuera del contrato data-only.") from None
                state["owned_files"].discard(name)
                affected.add(name.rsplit("/", 1)[0])
                issues.add(relative + (": enlace simbólico fuera del contrato data-only"
                                       if stat.S_ISLNK(info.st_mode)
                                       else ": recurso fuera del contrato data-only"))
                continue
            files.append(_rooted_entry(storage, name, "recording", budget))
        allowed_root = {
            ".download-state.json": stat.S_ISREG,
            ".download.lock": stat.S_ISREG,
            ".download-ownership.jsonl": stat.S_ISREG,
            ".transfer": stat.S_ISDIR,
            "manifest.json": stat.S_ISREG,
            "recording": stat.S_ISDIR,
        }
        for name, info in storage.listdir(None, budget):
            expected = allowed_root.get(name)
            if expected is None or stat.S_ISLNK(info.st_mode) or not expected(info.st_mode):
                raise ArchiveError("La salida data-only contiene una entrada raíz inesperada.")
        for parent in sorted(affected):
            storage.fsync_directory(parent)
        if not files:
            raise ArchiveError("No data-only recording resources were saved.")
        manifest = {
            "schema_version": 2, "recording_id": source.recording_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "server_version": version, "compatibility": "unverified",
            "status": "complete" if not issues else "incomplete",
            "offline_audit": "unverified", "exporter_version": EXPORTER_VERSION,
            "data_contract": DATA_CONTRACT, "capabilities": sorted(capabilities),
            "absent": sorted(absent), "issues": sorted(issues),
            "files": sorted(files, key=lambda entry: entry["path"]),
        }
        try:
            validate_manifest(manifest)
        except ValueError:
            raise ArchiveError("The data-only manifest is invalid.") from None
        storage.write_json("manifest.json", manifest, budget, max_bytes=MAX_MANIFEST_BYTES)
        return manifest
    acquired = set(state["owned_files"])
    files = [_entry(output, confined(recording, name), "recording", budget)
             for name in sorted(scheduled) if "recording/" + name in acquired and confined(recording, name).is_file()]
    for relative, original in player_files:
        budget.check()
        target_name = 'recording/' + relative
        if storage.is_file(target_name) and relative in scheduled:
            raise ArchiveError("Colisión entre reproductor y grabación.")
        target_name = publish(target_name, source=original)
        # A resumed download may already contain the previous player copy.
        files = [entry for entry in files if entry["path"] != target_name]
        files.append(_rooted_entry(storage, target_name, "player", budget))

    for name in RUNTIME_MODULES:
        budget.check()
        target_name = publish("runtime/bbb_presentation_downloader/" + name, resources.read_binary("bbb_presentation_downloader", name))
        files.append(_rooted_entry(storage, target_name, "runtime", budget))
    launcher = publish("play.py",
        '"""Play this archive using security-supported CPython 3.11+ ."""\n'
        'import sys\nfrom pathlib import Path\nsys.dont_write_bytecode = True\n'
        'root = Path(__file__).resolve().parent\n'
        'sys.path.insert(0, str(root / "runtime"))\n'
        'from bbb_presentation_downloader.cli import main\n'
        'raise SystemExit(main(["play", str(root)] + sys.argv[1:]))\n')
    files.append(_rooted_entry(storage, launcher, "runtime"))
    for name in ("Play.bat", "Play.command", "Play.sh"):
        target_name = publish(name, resources.read_binary("bbb_presentation_downloader.resources", name),
                              executable=name.endswith((".command", ".sh")))
        files.append(_rooted_entry(storage, target_name, "runtime"))
    try:
        license_body = resources.read_binary("bbb_presentation_downloader.resources", "LICENSE")
    except (FileNotFoundError, ModuleNotFoundError):
        license_file = Path(__file__).parent.parent / "LICENSE"
        license_body = license_file.read_bytes() if license_file.is_file() else None
    if license_body is not None:
        target_name = publish("LICENSE", license_body)
        files.append(_rooted_entry(storage, target_name, "license"))
    manifest = {
        "schema_version": 1, "recording_id": source.recording_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "server_version": version, "compatibility": "unverified",
        "status": "complete" if not issues else "incomplete",
        "offline_audit": "unverified", "player": player,
        "capabilities": sorted(capabilities), "absent": sorted(absent),
        "issues": sorted(issues), "files": sorted(files, key=lambda entry: entry["path"]),
    }
    budget.check()
    storage.write_json("manifest.json", manifest, budget, max_bytes=MAX_MANIFEST_BYTES)
    return manifest


def load_manifest_snapshot(root):
    try:
        stream, info = open_beneath(root, "manifest.json")
        with stream:
            body = stream.read(MAX_MANIFEST_BYTES + 1)
            after = os.fstat(stream.fileno())
        if len(body) > MAX_MANIFEST_BYTES or file_identity(info) != file_identity(after):
            raise ValueError()
        manifest = validate_manifest(json.loads(body, object_pairs_hook=unique_object))
        return manifest, body
    except (ArchiveError, OSError, ValueError, TypeError, AttributeError, UnicodeError, RecursionError):
        raise ArchiveError("Manifiesto ausente, inválido o con versión no soportada.") from None


def load_manifest(root):
    return load_manifest_snapshot(root)[0]


def playback_data(manifest):
    return frozenset(
        entry["path"][len("recording/"):]
        for entry in manifest["files"]
        if entry["path"].startswith("recording/")
        and recording_data_name(entry["path"][len("recording/"):])
    )


def playback_hashes(manifest):
    return {
        entry["path"][len("recording/"):]: (entry["size"], entry["sha256"])
        for entry in manifest["files"]
        if entry["path"].startswith("recording/")
        and recording_data_name(entry["path"][len("recording/"):])
    }


def _hash_beneath(root, name, control=None):
    stream, info = open_beneath(root, name)
    with stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(CHUNK), b""):
            if control:
                control.check()
            digest.update(block)
        after = os.fstat(stream.fileno())
    if file_identity(info) != file_identity(after):
        raise ArchiveError("El archivo cambió mientras se verificaba.")
    return info, digest.hexdigest()


def verify_playback_data(root, manifest, snapshots=None):
    errors = []
    for entry in manifest["files"]:
        if not entry["path"].startswith("recording/"):
            continue
        name = entry["path"][len("recording/"):]
        if not recording_data_name(name):
            continue
        try:
            info, digest = _hash_beneath(root, entry["path"])
            if info.st_size != entry["size"] or digest != entry["sha256"]:
                errors.append(name + ": contenido ausente o modificado")
                continue
            if name in DOCUMENTS:
                if entry["size"] > MAX_DOCUMENT_BYTES:
                    errors.append(name + ": documento demasiado grande")
                    continue
                stream, current = open_beneath(root, entry["path"])
                with stream:
                    body = stream.read(MAX_DOCUMENT_BYTES + 1)
                    after = os.fstat(stream.fileno())
                if (len(body) > MAX_DOCUMENT_BYTES
                        or file_identity(info) != file_identity(current)
                        or file_identity(current) != file_identity(after)):
                    errors.append(name + ": documento modificado")
                    continue
                parse_document(name, body)
                info = after
            if snapshots is not None:
                snapshots[name] = file_identity(info)
        except (ArchiveError, OSError):
            errors.append(name + ": contenido ausente o modificado")
    return errors


@contextmanager
def archive_read_lock(root):
    if os.name == "nt":
        # Windows shared byte-range locks are not implemented in this slice.
        yield
        return
    storage = StorageRoot(Path(root).resolve())
    try:
        try:
            storage.stat(ARCHIVE_LOCK)
        except FileNotFoundError:
            try:
                storage.stat(".download-state.json")
            except FileNotFoundError:
                yield
                return
            raise ArchiveError("The recording is missing its archive lock file.")
        with file_lock_beneath(storage, ARCHIVE_LOCK, shared=True, create=False):
            yield
    finally:
        storage.close()


def verify(root, budget=None, manifest=None):
    with archive_read_lock(root):
        return _verify_locked(root, budget, manifest)


def _verify_locked(root, budget=None, manifest=None):
    root = Path(root)
    errors = []
    try:
        if manifest is None:
            manifest = load_manifest(root)
        listed = set()
        for entry in manifest["files"]:
            if budget:
                budget.check()
            try:
                name = entry["path"]
                if (name in listed or not isinstance(entry["size"], int) or entry["size"] < 0
                        or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"])):
                    raise ArchiveError("Entrada de inventario inválida.")
                listed.add(name)
                info, digest = _hash_beneath(root, name, budget)
                if info.st_size != entry["size"] or digest != entry["sha256"]:
                    errors.append(name + ": contenido ausente o modificado")
            except OperationStopped:
                raise
            except (ArchiveError, OSError, KeyError, TypeError):
                errors.append("Entrada de inventario insegura o inválida.")
        for path in root.rglob("*"):
            if budget:
                budget.check()
            name = path.relative_to(root).as_posix()
            if _ROOT_TEMP.fullmatch(name):
                if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
                    errors.append(name + ": archivo temporal inseguro.")
                continue
            if (name in (".download-state.json", ".download.lock", '.download-ownership.jsonl', ".transfer") or name.startswith(".transfer/")) and not path.is_symlink():
                continue
            if path.is_symlink():
                errors.append("Enlace simbólico no permitido.")
            elif path.is_file() and name != "manifest.json" and name not in listed:
                errors.append(name + ": archivo fuera del inventario")
    except OperationStopped:
        raise
    except ArchiveError as error:
        errors.append(str(error))
    return errors


def _verify_archive(path, manifest, manifest_body, budget=None, stream=None):
    expected = {"manifest.json"} | {entry["path"] for entry in manifest["files"]}
    owned = stream is None
    try:
        if stream is None:
            stream, _ = open_regular(path)
        with (stream if owned else nullcontext(stream)) as handle, zipfile.ZipFile(handle) as archive:
            infos = archive.infolist()
            names = [info.filename for info in infos]
            if len(names) != len(expected) or set(names) != expected or len(set(names)) != len(names):
                raise ValueError()
            if archive.read("manifest.json") != manifest_body:
                raise ValueError()
            by_name = {info.filename: info for info in infos}
            for entry in manifest["files"]:
                if budget:
                    budget.check()
                info = by_name[entry["path"]]
                if (info.is_dir() or info.flag_bits & 1
                        or info.compress_type != zipfile.ZIP_STORED
                        or info.file_size != entry["size"]):
                    raise ValueError()
                digest = hashlib.sha256()
                with archive.open(info) as member:
                    for block in iter(lambda: member.read(CHUNK), b""):
                        if budget:
                            budget.check()
                        digest.update(block)
                if digest.hexdigest() != entry["sha256"]:
                    raise ValueError()
    except OperationStopped:
        raise
    except (ArchiveError, OSError, ValueError, KeyError, zipfile.BadZipFile,
            zlib.error, EOFError, RuntimeError):
        raise ArchiveError("El ZIP exportado no supera la verificación de integridad.") from None

def pack(root, target, limits=STANDARD, budget=None):
    if budget is None:
        with Budget(limits) as operation:
            return pack(root, target, limits, operation)
    budget.check()
    root, target = Path(root).resolve(), Path(target).absolute()
    with archive_read_lock(root):
        return _pack_locked(root, target, budget)


def _pack_locked(root, target, budget):
    manifest, manifest_body = load_manifest_snapshot(root)
    # Check the declared footprint before hashing untrusted archives. Actual
    # bytes are counted again while streaming the ZIP.
    if len(manifest['files']) > budget.limits.max_resources + 10000 + len(RUNTIME_MODULES) + 5:
        # Include every entry regardless of an untrusted schema-1 kind label;
        # allow bounded room for the player, runtime, and platform launchers.
        budget.fail('resources')
    budget.discover([entry['path'][len('recording/'):] for entry in manifest['files']
                     if entry['kind'] == 'recording'], 0)
    budget.expect(sum(entry['size'] for entry in manifest['files']))
    members = ['manifest.json'] + [entry['path'] for entry in manifest['files']]
    # ZIP64 headers, UTF-8 names in local and central records, descriptors and
    # end records. Use actual names: legacy manifests may have longer paths
    # than new recording downloads permit.
    zip_overhead = 4096 + sum(256 + 2 * len(name.encode('utf-8')) for name in members)
    errors = verify(root, budget, manifest)
    if errors:
        raise ArchiveError("El respaldo no supera la verificación de integridad.")
    if manifest.get("status") != "complete":
        raise ArchiveError("El respaldo está incompleto; revisar manifest.json antes de distribuirlo.")
    try:
        target.resolve().relative_to(root)
    except ValueError:
        pass
    else:
        raise ArchiveError("El ZIP debe guardarse fuera del respaldo.")
    with StorageRoot(target.parent) as destination:
        temporary_name = target.name + "." + secrets.token_hex(8) + ".tmp"
        temporary = target.parent / temporary_name
        created = False
        try:
            with destination.open_private(temporary_name, "xb") as stream:
                created = True
                budget.space(temporary, zip_overhead)
                with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as archive:
                    with archive.open("manifest.json", "w", force_zip64=True) as member:
                        budget.write(member, manifest_body, temporary)
                    for entry in manifest["files"]:
                        budget.check()
                        name = entry["path"]
                        source, info = open_beneath(root, name)
                        with source, archive.open(name, "w", force_zip64=True) as member:
                            if info.st_size != entry["size"]:
                                raise ArchiveError("El contenido cambió antes de exportarlo.")
                            digest = hashlib.sha256()
                            written = 0
                            for block in iter(lambda: source.read(CHUNK), b""):
                                budget.space(temporary, len(block) + zip_overhead)
                                budget.write(member, block, temporary)
                                digest.update(block)
                                written += len(block)
                            after = os.fstat(source.fileno())
                        if (written != entry["size"] or digest.hexdigest() != entry["sha256"]
                                or file_identity(info) != file_identity(after)):
                            raise ArchiveError("El contenido cambió durante la exportación.")
                budget.check()
                stream.flush()
                os.fsync(stream.fileno())
            with destination.open(temporary_name) as verification:
                _verify_archive(temporary, manifest, manifest_body, budget, stream=verification)
            try:
                destination.link(temporary_name, target.name)
            except FileExistsError:
                raise ArchiveError("El archivo de salida ya existe.") from None
            except OSError:
                raise ArchiveError("No se pudo publicar el ZIP de forma segura.") from None
            destination.unlink(temporary_name)
            destination.fsync()
        finally:
            if created:
                try:
                    destination.unlink(temporary_name)
                except ArchiveError:
                    pass
