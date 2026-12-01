"""Create, inventory, verify and distribute presentation archives."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from importlib import resources
import json
from pathlib import Path
import re
import shutil
import zipfile

from .errors import ArchiveError
from .locking import file_lock
from .manifest import MAX_MANIFEST_BYTES, unique_object, validate_manifest
from .network import NetworkPolicy
from .storage import mkdir_private, open_private, write_private
from .recording import DOCUMENTS, MEDIA, RecordingSource, dependencies, parse_document
from .transfer import Transfer, confined, file_hash, write_json


RUNTIME_MODULES = ('__init__.py', '__main__.py', 'app.py', 'archive.py', 'cli.py',
                   'errors.py', 'http_service.py', 'locking.py', 'manifest.py', 'network.py',
                   'paths.py', 'player.py', 'recording.py', 'runtime.py', 'server.py',
                   'storage.py', 'transfer.py')


def _entry(root, path, kind):
    return {"path": path.relative_to(root).as_posix(), "size": path.stat().st_size,
            "sha256": file_hash(path), "kind": kind}


def _player_files(player_dir):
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
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        confined(root, relative)
        if not path.is_file():
            continue
        if relative.split("/")[0] in set(DOCUMENTS) | {"video", "audio", "deskshare", "presentation", "captions"}:
            raise ArchiveError("Un archivo del reproductor colisiona con recursos de la grabación.")
        files.append((relative, path))
    return info, files


def download(url, output=None, player_dir=None, resume=False, progress=None, approved_origin=None, network_policy=None):
    source = RecordingSource.parse(url)
    network_policy = network_policy or NetworkPolicy.prepare(source.base_url, approved_origin)
    network_policy.check_url(source.base_url)
    if output is None:
        from .paths import recording_folder
        output = recording_folder(url)
        resume = resume or (output / ".download-state.json").is_file()
    if player_dir is None:
        from .player import ensure_player
        player_dir = ensure_player()
    player, player_files = _player_files(player_dir)
    output = Path(output).absolute()
    if output.is_symlink():
        raise ArchiveError("El directorio de salida no puede ser un enlace simbólico.")
    identity = hashlib.sha256(source.base_url.encode()).hexdigest()
    state_path = output / ".download-state.json"
    state = {"identity": identity, "owned_files": []}
    if output.exists() and any(output.iterdir()):
        try:
            if not resume or not state_path.is_file() or state_path.is_symlink():
                raise ValueError()
            state = json.loads(state_path.read_text(encoding="utf-8"))
            if (not isinstance(state, dict) or state.get("identity") != identity
                    or not isinstance(state.get("owned_files"), list)):
                raise ValueError()
        except (ValueError, AttributeError, UnicodeError):
            raise ArchiveError("La salida ya contiene archivos; --resume requiere una descarga propia del mismo origen.") from None
        allowed = {".download-state.json", "manifest.json", ".download.lock"}
        for name in state["owned_files"]:
            confined(output, name)
            allowed.add(name)
        # Recover completed transfers if interrupted before the main thread
        # recorded their ownership. Only a matching completed receipt suffices.
        transfer_dir = confined(output, ".transfer")
        if transfer_dir.exists():
            for receipt in transfer_dir.glob("*.json"):
                if receipt.is_symlink():
                    raise ArchiveError("Recibo de transferencia inseguro.")
                try:
                    data = json.loads(receipt.read_text(encoding="utf-8"))
                    name = data["name"]
                    if hashlib.sha256(name.encode()).hexdigest() != receipt.stem:
                        continue
                    target = confined(output, "recording/" + name)
                    if (target.is_file() and target.stat().st_size == data.get("size")
                            and file_hash(target) == data.get("sha256")):
                        allowed.add("recording/" + name)
                except (KeyError, ValueError, TypeError, AttributeError):
                    continue
        for path in output.rglob("*"):
            name = path.relative_to(output).as_posix()
            if path.is_symlink() or (path.is_file() and name not in allowed and not name.startswith(".transfer/")):
                raise ArchiveError("La salida contiene archivos ajenos o enlaces simbólicos; no se reanuda para preservarlos.")
    mkdir_private(output)
    with file_lock(confined(output, ".download.lock")):
        write_json(state_path, state)
        return _download(source, output, player, player_files, state, progress, network_policy)


def _download(source, output, player, player_files, state, progress, network_policy):
    def own(names):
        updated = sorted(set(state["owned_files"]) | set(names))
        if updated != state["owned_files"]:
            state["owned_files"] = updated
            write_json(confined(output, ".download-state.json"), state)

    recording = confined(output, "recording")
    work = confined(output, ".transfer")
    mkdir_private(recording)
    mkdir_private(work)
    transfer = Transfer(source, recording, work, network_policy=network_policy)
    found, absent, issues = {}, set(), set()
    scheduled = set()

    def fetch(name):
        if progress:
            progress(name)
        try:
            path = transfer.get(name)
            return name, path, None
        except ArchiveError as error:
            return name, None, str(error)

    pending = set(DOCUMENTS) | set(MEDIA)
    with ThreadPoolExecutor(max_workers=4) as executor:
        while pending:
            jobs = sorted(pending - scheduled)
            pending = set()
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
                        local, external = dependencies(name, path.read_bytes())
                        pending.update(local)
                        issues.update(external)
                    elif name.endswith((".mp4", ".webm")):
                        with path.open("rb") as stream:
                            signature = stream.read(64)
                        if not (signature.startswith(b"\x1aE\xdf\xa3") or b"ftyp" in signature):
                            raise ArchiveError("La respuesta no tiene una cabecera de medio reconocida.")
                    found[name] = path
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

    # Invalid downloaded files remain available for diagnosis, and are inventoried
    # without being mistaken for successfully parsed recording resources.
    acquired = set(state["owned_files"])
    files = [_entry(output, confined(recording, name), "recording")
             for name in sorted(scheduled) if "recording/" + name in acquired and confined(recording, name).is_file()]
    for relative, original in player_files:
        target = confined(recording, relative)
        if target.is_file() and relative in scheduled:
            raise ArchiveError("Colisión entre reproductor y grabación.")
        mkdir_private(target.parent)
        with original.open('rb') as source_stream, open_private(target, 'wb') as destination_stream:
            shutil.copyfileobj(source_stream, destination_stream)
        own(["recording/" + relative])
        # A resumed download may already contain the previous player copy.
        files = [entry for entry in files if entry["path"] != target.relative_to(output).as_posix()]
        files.append(_entry(output, target, "player"))

    runtime = confined(output, "runtime/bbb_presentation_downloader")
    mkdir_private(runtime)
    for name in RUNTIME_MODULES:
        target = confined(output, "runtime/bbb_presentation_downloader/" + name)
        write_private(target, resources.read_binary("bbb_presentation_downloader", name))
        own(["runtime/bbb_presentation_downloader/" + name])
        files.append(_entry(output, target, "runtime"))
    launcher = confined(output, "play.py")
    write_private(launcher,
        '"""Play this archive using security-supported CPython 3.11+ ."""\n'
        'import sys\nfrom pathlib import Path\nsys.dont_write_bytecode = True\n'
        'root = Path(__file__).resolve().parent\n'
        'sys.path.insert(0, str(root / "runtime"))\n'
        'from bbb_presentation_downloader.cli import main\n'
        'raise SystemExit(main(["play", str(root)] + sys.argv[1:]))\n')
    files.append(_entry(output, launcher, "runtime"))
    own(["play.py"])
    for name in ("Play.bat", "Play.command", "Play.sh"):
        target = confined(output, name)
        write_private(target, resources.read_binary("bbb_presentation_downloader.resources", name))
        if name.endswith((".command", ".sh")):
            target.chmod(0o700)
        own([name])
        files.append(_entry(output, target, "runtime"))
    try:
        license_body = resources.read_binary("bbb_presentation_downloader.resources", "LICENSE")
    except (FileNotFoundError, ModuleNotFoundError):
        license_file = Path(__file__).parent.parent / "LICENSE"
        license_body = license_file.read_bytes() if license_file.is_file() else None
    if license_body is not None:
        target = confined(output, "LICENSE")
        write_private(target, license_body)
        own(["LICENSE"])
        files.append(_entry(output, target, "license"))
    manifest = {
        "schema_version": 1, "recording_id": source.recording_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "server_version": version, "compatibility": "unverified",
        "status": "complete" if not issues else "incomplete",
        "offline_audit": "unverified", "player": player,
        "capabilities": sorted(capabilities), "absent": sorted(absent),
        "issues": sorted(issues), "files": sorted(files, key=lambda entry: entry["path"]),
    }
    write_json(confined(output, "manifest.json"), manifest)
    return manifest


def load_manifest(root):
    path = confined(root, "manifest.json")
    try:
        with path.open('rb') as stream:
            body = stream.read(MAX_MANIFEST_BYTES + 1)
        if len(body) > MAX_MANIFEST_BYTES:
            raise ValueError()
        manifest = json.loads(body, object_pairs_hook=unique_object)
        return validate_manifest(manifest)
    except (OSError, ValueError, TypeError, AttributeError, UnicodeError, RecursionError):
        raise ArchiveError("Manifiesto ausente, inválido o con versión no soportada.") from None


def verify(root):
    root = Path(root)
    errors = []
    try:
        manifest = load_manifest(root)
        listed = set()
        for entry in manifest["files"]:
            try:
                name = entry["path"]
                path = confined(root, name)
                if (name in listed or not isinstance(entry["size"], int) or entry["size"] < 0
                        or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"])):
                    raise ArchiveError("Entrada de inventario inválida.")
                listed.add(name)
                if not path.is_file() or path.stat().st_size != entry["size"] or file_hash(path) != entry["sha256"]:
                    errors.append(name + ": contenido ausente o modificado")
            except (ArchiveError, OSError, KeyError, TypeError):
                errors.append("Entrada de inventario insegura o inválida.")
        for path in root.rglob("*"):
            name = path.relative_to(root).as_posix()
            if (name in (".download-state.json", ".download.lock", ".transfer") or name.startswith(".transfer/")) and not path.is_symlink():
                continue
            if path.is_symlink():
                errors.append("Enlace simbólico no permitido.")
            elif path.is_file() and name != "manifest.json" and name not in listed:
                errors.append(name + ": archivo fuera del inventario")
    except ArchiveError as error:
        errors.append(str(error))
    return errors


def pack(root, target):
    root, target = Path(root).resolve(), Path(target).absolute()
    errors = verify(root)
    if errors:
        raise ArchiveError("El respaldo no supera la verificación de integridad.")
    manifest = load_manifest(root)
    if manifest.get("status") != "complete":
        raise ArchiveError("El respaldo está incompleto; revisar manifest.json antes de distribuirlo.")
    try:
        target.resolve().relative_to(root)
    except ValueError:
        pass
    else:
        raise ArchiveError("El ZIP debe guardarse fuera del respaldo.")
    try:
        with open_private(target, "xb") as stream:
            try:
                with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                    for name in ["manifest.json"] + [entry["path"] for entry in manifest["files"]]:
                        path = confined(root, name)
                        # Media is already compressed; avoid expensive recompression.
                        compression = zipfile.ZIP_STORED if name.endswith((".mp4", ".webm")) else zipfile.ZIP_DEFLATED
                        archive.write(path, name, compress_type=compression)
            except BaseException:
                stream.close()
                target.unlink()
                raise
    except FileExistsError:
        raise ArchiveError("El archivo de salida ya existe.") from None
