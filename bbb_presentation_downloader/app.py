"""Local browser interface with automatic storage and isolated playback."""

import argparse
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import hmac
import html
from importlib import resources
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
from threading import BoundedSemaphore, Event, RLock, Thread, Timer
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit
import unicodedata
import webbrowser

from .archive import (archive_read_lock, download, load_manifest, pack, playback_data, playback_hashes,
                      verify_playback_data)
from .errors import ArchiveError, LimitExceeded, OperationCancelled
from .importer import import_recording
from .limits import Budget, CHUNK, STANDARD, EXTENDED
from .http_service import LocalHTTPServer, LocalRequestHandler
from .manifest import SUPPORTED_DATA_CONTRACTS
from .network import NetworkPolicy
from .paths import default_library, recording_folder
from .player import ensure_player, player_hashes, player_inventory
from .recording import parse_document
from .server import PLAYBACK_IDLE_TIMEOUT, create_server, serve
from .storage import StorageRoot, file_identity, mkdir_private, open_beneath
from .transfer import confined


def _metadata_milliseconds(root, path):
    value = (root.findtext(path) or "").strip()
    if re.fullmatch(r"[0-9]{1,15}", value):
        number = int(value)
        if number <= 253402300799999:  # Last millisecond representable in year 9999.
            return number
    return None


def _recording_details(folder):
    stream, info = open_beneath(folder, "recording/metadata.xml")
    with stream:
        body = stream.read(16 * 1024 * 1024 + 1)
        after = os.fstat(stream.fileno())
    if len(body) > 16 * 1024 * 1024 or file_identity(info) != file_identity(after):
        raise ArchiveError("The recording metadata is unavailable or unsafe.")
    root = parse_document("metadata.xml", body)
    title = root.findtext("meta/meetingName")
    start = _metadata_milliseconds(root, "start_time")
    started_at = None
    if start is not None:
        started_at = (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=start)).isoformat(timespec="milliseconds")
    return {"title": (title or "Saved recording")[:256], "title_is_default": not bool(title),
            "started_at": started_at, "duration_ms": _metadata_milliseconds(root, "playback/duration")}


def _export_stem(details):
    title = unicodedata.normalize("NFKC", details["title"])
    title = "".join("_" if unicodedata.category(char).startswith("C") else char for char in title)
    title = " ".join(re.sub(r'[<>:"/\\|?*%]', "_", title).split()).strip(" .")
    title = title.encode("utf-8")[:120].decode("utf-8", errors="ignore").strip(" .") or "Saved recording"
    stamp = "date-unavailable"
    if details["started_at"] is not None:
        start = datetime.fromisoformat(details["started_at"])
        try:
            start = start.astimezone()
        except (OverflowError, ValueError, OSError):
            pass  # Retain UTC when the local zone cannot represent the boundary date.
        stamp = start.strftime("%Y-%m-%d_%H-%M-%S%z")
    stem = title + " - " + stamp
    if re.match(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])\.", stem, re.IGNORECASE):
        stem = "_" + stem
    return stem


class AppError(ArchiveError):
    """An API error with a stable key for client-side translations."""

    def __init__(self, message, key, params=None, status=409):
        super().__init__(message)
        self.key = key
        self.params = params or {}
        self.status = status


class _Verification:
    def __init__(self):
        self.event = Event()
        self.error = None
        self.waiters = 0


class AppState:
    def __init__(self, library):
        self.library = Path(library).absolute()
        if self.library.is_symlink():
            raise ArchiveError("The library folder must not be a symbolic link.")
        mkdir_private(self.library)
        with StorageRoot(self.library) as storage:
            removed = False
            for name, info in storage.listdir(None):
                if not re.fullmatch(r"\.import-upload-[0-9a-f]{16}\.zip", name):
                    continue
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ArchiveError("An upload temporary is not a regular single-link file.")
                if time.time() - info.st_mtime < 24 * 3600:
                    continue
                storage.unlink(name)
                removed = True
            if removed:
                storage.fsync_directory(None)
        self.token = secrets.token_urlsafe(32)
        self.lock = RLock()
        self.job = {"state": "idle", "message": "Ready to save a recording.", "message_key": "ready", "resources": 0}
        self.playbacks = {}
        self.playback_locks = {}
        self.playback_limit = 4
        self.playback_idle_timeout = PLAYBACK_IDLE_TIMEOUT
        self.verifications = {}
        self.verification_slots = BoundedSemaphore(2)
        self.verification_wait = 10
        self.verification_acquire = 5
        self.import_limits = STANDARD
        self.import_upload_seconds = 15 * 60
        self.import_temp = None
        self.control = None
        self.worker = None

    def archive(self, identifier):
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-f0-9]{16}", identifier):
            raise AppError("Choose a recording from your library.", "chooseRecording")
        return confined(self.library, "Recording-" + identifier)

    def status(self):
        with self.lock:
            return dict(self.job)

    def recordings(self):
        result = []
        for folder in sorted(self.library.glob("Recording-*")):
            if not re.fullmatch(r"Recording-[a-f0-9]{16}", folder.name) or folder.is_symlink() or not folder.is_dir():
                continue
            try:
                manifest = load_manifest(folder)
                result.append({"id": folder.name[len("Recording-"):], **_recording_details(folder),
                               "complete": manifest.get("status") == "complete",
                               "data_only": manifest.get("schema_version") == 2,
                               "created_at": manifest.get("created_at", "")})
            except (ArchiveError, OSError):
                continue
        return sorted(result, key=lambda item: item["created_at"], reverse=True)

    def start(self, action, value, approved_origin=None, approved_reason=None, extended_limits=False):
        with self.lock:
            if self.job['state'] == 'running':
                raise AppError('Please wait for the current operation to finish.', 'waitForOperation')
        budget = Budget(EXTENDED if extended_limits else STANDARD)
        try:
            network_policy = None
            if action == "download":
                try:
                    destination = recording_folder(value, self.library)
                except ArchiveError as error:
                    raise AppError(str(error), "invalidLink") from None
                identifier = destination.name[len("Recording-"):]
                from .recording import RecordingSource
                network_policy = NetworkPolicy.prepare(RecordingSource.parse(value).base_url, approved_origin, approved_reason, control=budget)
            else:
                destination = self.archive(value)
                identifier = value
                if action == "export":
                    manifest = load_manifest(destination)
                    if manifest.get("schema_version") == 2:
                        raise AppError("Data-only recordings cannot be exported from the application yet. Use the CLI pack command.", "dataOnlyExport")
            with self.lock:
                if self.job["state"] == "running":
                    raise AppError("Please wait for the current operation to finish.", "waitForOperation")
                self.job = {"state": "running", "operation": action, "id": identifier, "job_id": secrets.token_hex(16),
                            "cancel_requested": False, "can_extend": False,
                            "message": "Preparing your recording..." if action == "download" else "Creating your ZIP...",
                            "message_key": "preparing" if action == "download" else "preparingZip",
                            "resources": 0}
                self.control = budget
                self.worker = Thread(target=self._work, args=(action, value, destination, network_policy, budget), daemon=True)
                self.worker.start()
        except BaseException:
            budget.close()
            raise
        return self.status()

    def start_folder_import(self, source):
        try:
            source = Path(source)
            if not source.is_absolute() or source.is_symlink() or not source.is_dir():
                raise AppError("Choose an existing extracted recording folder.", "invalidFolderPath")
            resolved = source.resolve(strict=True)
            library = self.library.resolve(strict=True)
        except OSError:
            raise AppError("Choose an existing extracted recording folder.", "invalidFolderPath") from None
        if resolved == library or library in resolved.parents or resolved in library.parents:
            raise AppError("Choose a folder outside the recordings library.", "invalidFolderPath")
        with self.lock:
            if self.job['state'] == 'running':
                raise AppError('Please wait for the current operation to finish.', 'waitForOperation')
            budget = Budget(self.import_limits)
            self.job = {"state": "running", "operation": "import-folder", "job_id": secrets.token_hex(16),
                        "cancel_requested": False, "can_extend": False,
                        "message": "Importing the extracted folder...", "message_key": "importingPackage",
                        "resources": 0}
            self.control = budget
            self.worker = Thread(target=self._work, args=("import-folder", resolved, None, None, budget), daemon=True)
            self.worker.start()
        return self.status()

    def begin_import(self):
        with self.lock:
            if self.job['state'] == 'running':
                raise AppError('Please wait for the current operation to finish.', 'waitForOperation')
            budget = Budget(self.import_limits)
            self.job = {"state": "running", "operation": "import", "job_id": secrets.token_hex(16),
                        "cancel_requested": False, "can_extend": False,
                        "message": "Uploading the recording package...", "message_key": "uploadingPackage",
                        "resources": 0}
            self.control = budget
            return dict(self.job), budget

    def finish_import(self, job_id, temp_path, budget):
        with self.lock:
            if job_id != self.job.get("job_id") or self.job.get("state") != "running":
                budget.close()
                return None
            self.import_temp = Path(temp_path)
            self.job.update(message="Validating the recording package...", message_key="importingPackage")
            self.worker = Thread(target=self._work, args=("import", self.import_temp, None, None, budget), daemon=True)
            self.worker.start()
            return dict(self.job)

    def fail_import(self, job_id, key, message, state="error"):
        with self.lock:
            if job_id != self.job.get("job_id") or self.job.get("state") != "running":
                return
            self.job.update(state=state, message_key=key, message=message,
                            issues=[] if state == "cancelled" else [message])
            control = self.control
            self.control = None
        if control is not None:
            control.close()

    def cancel(self, job_id):
        with self.lock:
            if job_id != self.job.get('job_id'):
                raise AppError('This operation is no longer current. Refresh and try again.', 'staleOperation')
            if self.job['state'] == 'running':
                self.job.update(cancel_requested=True, message_key='cancelling', message='Cancelling the operation...')
                self.control.cancel()
            return dict(self.job)

    def _work(self, action, value, destination, network_policy, budget):
        def progress(name):
            with self.lock:
                self.job["resources"] += 1
                if not self.job['cancel_requested']:
                    self.job["message"] = "Downloading your recording..."
                    self.job["message_key"] = "downloading"

        try:
            if action in ("import", "import-folder"):
                try:
                    identifier = import_recording(value, self.library, limits=budget.limits, budget=budget)
                    with self.lock:
                        self.job.update(state="done", id=identifier, issues=[],
                                        message_key="importComplete", message="The recording package is ready.")
                finally:
                    if action == "import":
                        try:
                            with StorageRoot(self.library) as storage:
                                storage.unlink(Path(value).name)
                        except (ArchiveError, OSError):
                            pass
                        self.import_temp = None
            elif action == "download":
                result = download(value, destination, resume=(destination / ".download-state.json").is_file(), progress=progress,
                                  network_policy=network_policy, budget=budget)
                with self.lock:
                    budget.check()
                    complete = result["status"] == "complete"
                    self.job.update(state="done" if complete else "incomplete", issues=result["issues"],
                                    message_key="downloadComplete" if complete else "downloadIncomplete",
                                    message="Your recording is ready to play." if complete else "Some resources could not be saved. Paste the same link to try again.")
            else:
                stem = _export_stem(_recording_details(destination))
                target = self.library / (stem + ".zip")
                number = 2
                while target.exists() or target.is_symlink():
                    target = self.library / (stem + " (%d).zip" % number)
                    number += 1
                target = confined(self.library, target.name)
                pack(destination, target, budget=budget)
                with self.lock:
                    budget.check()
                    self.job.update(state="done", path=str(target), message="Your ZIP is ready in the recordings folder.", message_key="zipReady")
        except OperationCancelled as error:
            with self.lock:
                self.job.update(state='cancelled', message=str(error),
                                message_key='importCancelled' if action in ('import', 'import-folder') else 'operationCancelled')
        except LimitExceeded as error:
            keys = {'bytes': 'limitBytes', 'resources': 'limitResources', 'depth': 'limitDepth',
                    'references': 'limitReferences', 'time': 'limitTime', 'space': 'limitSpace',
                    'document': 'limitDocument', 'resourceSize': 'limitResourceSize',
                    'paths': 'limitPaths', 'metadata': 'limitMetadata'}
            with self.lock:
                self.job.update(state='error', message=str(error), message_key=keys.get(error.reason, 'operationFailed'),
                                can_extend=action not in ('import', 'import-folder') and budget.limits != EXTENDED and error.reason in
                                ('bytes', 'resources', 'depth', 'references', 'time', 'resourceSize'))
        except (ArchiveError, OSError) as error:
            message = str(error) if isinstance(error, ArchiveError) else "Could not save the recording. Check disk space and folder permissions."
            with self.lock:
                self.job.update(state="error", message=message, issues=[message],
                                message_key=("importFailed" if action in ('import', 'import-folder') else "saveFailed")
                                if isinstance(error, ArchiveError) else "storageFailed")
        except Exception:
            with self.lock:
                self.job.update(state="error", message="The operation could not finish. Your downloaded files have been preserved.", message_key="operationFailed")
        finally:
            budget.close()

    def _prune_playbacks(self):
        for key, (server, _thread) in list(self.playbacks.items()):
            if getattr(server, "closed", False):
                self.playbacks.pop(key, None)
                lock = self.playback_locks.pop(key, None)
                if lock is not None:
                    lock.close()

    def _release_playback_lock(self, identifier):
        with self.lock:
            lock = self.playback_locks.pop(identifier, None)
        if lock is not None:
            lock.close()

    def _existing_playback(self, identifier):
        server = self.playbacks.get(identifier, (None, None))[0]
        if server is None:
            return None
        if getattr(server, "closed", False):
            self.playbacks.pop(identifier, None)
            self._release_playback_lock(identifier)
            return None
        return "http://127.0.0.1:%d/#access=%s" % (server.server_port, server.capability)

    def _playback_url(self, identifier):
        server = self.playbacks[identifier][0]
        return "http://127.0.0.1:%d/#access=%s" % (server.server_port, server.capability)

    def playback(self, identifier):
        folder = self.archive(identifier)
        with self.lock:
            self._prune_playbacks()
            existing = self._existing_playback(identifier)
            if existing is not None:
                return existing
            flight = self.verifications.get(identifier)
            if flight is None and len(self.playbacks) >= self.playback_limit:
                raise AppError("Too many players are open. Close one and try again.", "playbackLimit", status=503)
            if flight is None:
                flight = _Verification()
                self.verifications[identifier] = flight
                owner = True
            else:
                owner = False

        if not owner:
            with self.lock:
                flight.waiters += 1
            try:
                if not flight.event.wait(self.verification_wait):
                    raise AppError("The player is busy. Try again in a moment.", "playbackBusy", status=503)
                with self.lock:
                    existing = self._existing_playback(identifier)
                if existing is not None:
                    return existing
                if flight.error is not None:
                    raise flight.error
                raise AppError("The player is busy. Try again in a moment.", "playbackBusy", status=503)
            finally:
                with self.lock:
                    flight.waiters -= 1

        playback_lock = None
        try:
            if not self.verification_slots.acquire(timeout=self.verification_acquire):
                raise AppError("The player is busy. Try again in a moment.", "playbackBusy", status=503)
            playback_lock = ExitStack()
            try:
                playback_lock.enter_context(archive_read_lock(folder))
                manifest = load_manifest(folder)
                if manifest.get("status") != "complete":
                    raise AppError("This recording is incomplete or has been modified. Download it again before playing.", "recordingNotReady")
                if (manifest.get("schema_version") == 2
                        and manifest.get("data_contract") not in SUPPORTED_DATA_CONTRACTS):
                    raise AppError("This recording uses an unsupported playback data contract.", "unsupportedContract")
                snapshots = {}
                if verify_playback_data(folder, manifest, snapshots):
                    raise AppError("This recording is incomplete or has been modified. Download it again before playing.", "recordingNotReady")
                data_inventory = playback_data(manifest)
                player_root = ensure_player()
                player_assets = player_inventory(player_root)
                player_checks = player_hashes(player_root)
            finally:
                self.verification_slots.release()
            with self.lock:
                self._prune_playbacks()
                existing = self._existing_playback(identifier)
                if existing is None:
                    if len(self.playbacks) >= self.playback_limit:
                        raise AppError("Too many players are open. Close one and try again.", "playbackLimit", status=503)
                    server = create_server(folder / "recording", data_inventory, player_root, player_assets,
                                           idle_timeout=self.playback_idle_timeout,
                                           data_snapshot=snapshots, data_hashes=playback_hashes(manifest),
                                           player_hashes=player_checks,
                                           on_close=lambda: self._release_playback_lock(identifier))
                    thread = Thread(target=serve, args=(server,), daemon=True)
                    thread.start()
                    self.playbacks[identifier] = (server, thread)
                    self.playback_locks[identifier] = playback_lock
                    playback_lock = None
                    existing = self._playback_url(identifier)
                return existing
        except BaseException as error:
            flight.error = error
            raise
        finally:
            with self.lock:
                flight.event.set()
                self.verifications.pop(identifier, None)
            if playback_lock is not None:
                playback_lock.close()

    def open_folder(self, identifier=None):
        folder = self.archive(identifier) if identifier is not None else self.library
        if not folder.is_dir():
            raise AppError("The recording folder is not available yet.", "folderUnavailable")
        if os.name == "nt":
            os.startfile(str(folder))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            executable = shutil.which("xdg-open")
            if not executable:
                raise AppError("Open the recordings folder using your file manager: " + str(folder), "openFolderManually", {"path": str(folder)})
            subprocess.Popen([executable, str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def close(self):
        with self.lock:
            if self.control:
                self.control.cancel()
            worker = self.worker
            playbacks = list(self.playbacks.values())
            self.playbacks.clear()
            locks = list(self.playback_locks.values())
            self.playback_locks.clear()
        if worker:
            worker.join(timeout=5)
        for server, thread in playbacks:
            with server.activity_lock:
                server.closed = True
            server.shutdown()
            server.server_close()
            thread.join()
        for lock in locks:
            lock.close()


class AppHandler(LocalRequestHandler):
    def valid_host(self):
        return len(self.headers.get_all('Host', [])) == 1 and self.headers.get("Host") in self.server.allowed_hosts

    def authenticated(self):
        tokens = self.headers.get_all('X-BBB-Token', [])
        return (len(tokens) == 1 and len(tokens[0]) == 43
                and hmac.compare_digest(tokens[0].encode('utf-8'), self.server.state.token.encode('ascii')))

    def reply(self, code, body, content_type="application/json; charset=utf-8", head=False):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if code == 503:
            self.send_header("Retry-After", "1")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET(head=True)

    def import_folder(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if (not 0 < size <= 4096 or self.headers.get('Transfer-Encoding') is not None
                    or len(self.headers.get_all('Content-Length', [])) != 1
                    or self.headers.get("Content-Type", "").split(";")[0] != "application/json"):
                raise ValueError()
            data = json.loads(self.read_body(size))
            if not isinstance(data, dict) or set(data) != {"path"} or not isinstance(data["path"], str):
                raise ValueError()
            path = data["path"]
            if not path or len(path) > 4096 or "\x00" in path:
                raise ValueError()
            self.reply(202, self.server.state.start_folder_import(path))
        except (ValueError, UnicodeError):
            self.reply(400, {"error": "Choose an extracted recording folder.", "error_key": "invalidFolderPath"})
        except ArchiveError as error:
            self.reply(getattr(error, "status", 409), {"error": str(error), "error_key": getattr(error, "key", "invalidFolderPath")})

    def import_package(self):
        state = self.server.state
        lengths = self.headers.get_all("Content-Length", [])
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if (len(lengths) != 1 or self.headers.get("Transfer-Encoding") is not None
                or self.headers.get("Content-Encoding", "identity").lower() != "identity"
                or content_type not in ("application/zip", "application/x-zip-compressed")):
            self.close_connection = True
            self.reply(400, {"error": "Choose a recording ZIP file.", "error_key": "invalidUpload"})
            return
        try:
            size = int(lengths[0])
        except (TypeError, ValueError):
            self.close_connection = True
            self.reply(400, {"error": "Choose a recording ZIP file.", "error_key": "invalidUpload"})
            return
        if size <= 0:
            self.close_connection = True
            self.reply(400, {"error": "Choose a recording ZIP file.", "error_key": "invalidUpload"})
            return
        if size > state.import_limits.max_bytes:
            self.close_connection = True
            limit = state.import_limits.max_bytes
            limit_text = ("%d GiB" % (limit // (1024 ** 3))) if limit % (1024 ** 3) == 0 else str(limit)
            self.reply(413, {"error": "The recording package is too large.", "error_key": "uploadTooLarge",
                             "error_params": {"limit": limit_text}})
            return
        try:
            job, budget = state.begin_import()
        except AppError as error:
            self.reply(error.status, {"error": str(error), "error_key": error.key, "error_params": error.params})
            return
        job_id = job["job_id"]
        temporary = None
        created = False
        handed = False
        upload_timer = Timer(state.import_upload_seconds,
                             lambda: budget.abort(LimitExceeded("time")))
        upload_timer.daemon = True
        upload_timer.start()
        try:
            name = ".import-upload-" + secrets.token_hex(8) + ".zip"
            temporary = state.library / name
            with StorageRoot(state.library) as storage:
                with storage.open_private(name, "xb") as target:
                    created = True
                    budget.space(temporary, size)
                    budget.watch_socket(self.connection)
                    remaining = size
                    deadline = time.monotonic() + state.import_upload_seconds
                    while remaining:
                        budget.check()
                        if time.monotonic() > deadline:
                            raise LimitExceeded("time")
                        block = self.rfile.read(min(CHUNK, remaining))
                        if not block:
                            raise ValueError("Incomplete upload")
                        budget.space(temporary, len(block))
                        target.write(block)
                        remaining -= len(block)
                    target.flush()
                    os.fsync(target.fileno())
            upload_timer.cancel()
            result = state.finish_import(job_id, temporary, budget)
            if result is None:
                try:
                    with StorageRoot(state.library) as storage:
                        storage.unlink(name)
                except (ArchiveError, OSError):
                    pass
                self.reply(200, state.status())
                return
            handed = True
            try:
                self.reply(202, result)
            except (BrokenPipeError, ConnectionError, OSError):
                pass
            return
        except OperationCancelled:
            state.fail_import(job_id, "importCancelled", "Import cancelled.", state="cancelled")
            try:
                self.reply(200, state.status())
            except (BrokenPipeError, ConnectionError, OSError):
                pass
        except LimitExceeded as error:
            key = "limitTime" if error.reason == "time" else "limitSpace"
            state.fail_import(job_id, key, "The recording package could not be accepted.")
            try:
                self.reply(409, state.status())
            except (BrokenPipeError, ConnectionError, OSError):
                pass
        except (ValueError, OSError, ArchiveError) as error:
            if state.status().get("cancel_requested"):
                state.fail_import(job_id, "importCancelled", "Import cancelled.", state="cancelled")
                code = 200
            else:
                message = str(error) if isinstance(error, ArchiveError) else "The recording package could not be uploaded."
                state.fail_import(job_id, "importFailed", message)
                code = 400 if isinstance(error, ValueError) else 409
            try:
                self.reply(code, state.status())
            except (BrokenPipeError, ConnectionError, OSError):
                pass
        finally:
            upload_timer.cancel()
            budget.forget_socket(self.connection)
            if not handed and created:
                try:
                    with StorageRoot(state.library) as storage:
                        storage.unlink(name)
                except (ArchiveError, OSError):
                    pass
            budget.close()

    def do_GET(self, head=False):
        if not self.valid_host():
            self.reply(403, {"error": "This application is available only on this computer."}, head=head)
            return
        route = urlsplit(self.path).path
        state = self.server.state
        if route.startswith('/api/') and (not self.authenticated()
                or self.headers.get('Sec-Fetch-Site') == 'cross-site'
                or (self.headers.get('Origin') is not None and self.headers['Origin'] != 'http://' + self.headers['Host'])):
            self.reply(403, {'error': 'Reopen the application using its local access file.', 'error_key': 'reopenApp'}, head=head)
            return
        if route in ("/", "/app.js", "/i18n.js", "/style.css"):
            name, kind = {"/": ("app.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                          "/i18n.js": ("i18n.js", "text/javascript"),
                          "/style.css": ("style.css", "text/css")}[route]
            self.reply(200, resources.read_binary("bbb_presentation_downloader.resources", name), kind + "; charset=utf-8", head=head)
        elif route == "/api/session":
            self.reply(200, {"folder": str(state.library)}, head=head)
        elif route == "/api/status":
            self.reply(200, state.status(), head=head)
        elif route == "/api/library":
            self.reply(200, {"recordings": state.recordings()}, head=head)
        else:
            self.reply(404, {"error": "Not found."}, head=head)

    def do_POST(self):
        origin = "http://" + self.headers.get("Host", "")
        if (not self.valid_host() or self.headers.get("Origin") != origin
                or len(self.headers.get_all('Origin', [])) != 1
                or self.headers.get('Sec-Fetch-Site') == 'cross-site' or not self.authenticated()):
            self.reply(403, {"error": "Please reopen the application and try again.", "error_key": "reopenApp"})
            return
        route = urlsplit(self.path).path
        if route == "/api/import":
            self.import_package()
            return
        if route == "/api/import-folder":
            self.import_folder()
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if (not 0 < size <= 8192 or self.headers.get('Transfer-Encoding') is not None
                    or len(self.headers.get_all('Content-Length', [])) != 1
                    or self.headers.get("Content-Type", "").split(";")[0] != "application/json"):
                raise ValueError()
            data = json.loads(self.read_body(size))
            if not isinstance(data, dict):
                raise ValueError()
            fields = {"/api/download": {"url", "approved_origin", "approved_reason", "extended_limits"},
                      "/api/play": {"id"}, "/api/export": {"id", "extended_limits"},
                      "/api/cancel": {"job_id"}, "/api/folder": {"id"}, "/api/quit": set()}
            if route not in fields or set(data) - fields[route]:
                raise ValueError()
            extended = data.get('extended_limits', False)
            if type(extended) is not bool:
                raise ValueError()
            state = self.server.state
            if route == "/api/download":
                url = data.get("url")
                if not isinstance(url, str) or len(url) > 4096:
                    raise ValueError()
                approved_origin = data.get('approved_origin')
                approved_reason = data.get('approved_reason')
                if approved_origin is not None and (not isinstance(approved_origin, str) or len(approved_origin) > 512):
                    raise ValueError()
                if ((approved_origin is None) != (approved_reason is None)
                        or (approved_reason is not None and approved_reason not in ('networkHttp', 'networkPrivate', 'networkBoth'))):
                    raise ValueError()
                self.reply(202, state.start("download", url.strip(), approved_origin, approved_reason, extended))
            elif route == "/api/export":
                self.reply(202, state.start("export", data.get("id"), extended_limits=extended))
            elif route == "/api/cancel":
                job_id = data.get('job_id')
                if not isinstance(job_id, str) or not re.fullmatch('[a-f0-9]{32}', job_id):
                    raise ValueError()
                self.reply(200, state.cancel(job_id))
            elif route == "/api/play":
                self.reply(200, {"url": state.playback(data.get("id"))})
            elif route == "/api/folder":
                state.open_folder(data.get("id"))
                self.reply(200, {"ok": True})
            else:
                if state.status()["state"] == "running":
                    raise AppError("Please wait for the current operation to finish before exiting.", "waitBeforeExit")
                self.reply(200, {"ok": True})
                Thread(target=self.server.shutdown, daemon=True).start()
        except (ValueError, UnicodeError):
            self.reply(400, {"error": "Please enter a recording link or choose a saved recording.", "error_key": "invalidInput"})
        except ArchiveError as error:
            self.reply(getattr(error, "status", 409), {"error": str(error), "error_key": getattr(error, "key", "requestFailed"),
                                                       "error_params": getattr(error, "params", {})})
        except OSError:
            self.reply(409, {"error": "The folder or recording is not available. Check folder permissions and try again.", "error_key": "folderAccess"})

    def log_message(self, *args):
        pass


def create_app_server(library=None, port=0):
    state = AppState(default_library() if library is None else library)
    server = LocalHTTPServer(("127.0.0.1", port), AppHandler)
    server.daemon_threads = True
    server.state = state
    server.allowed_hosts = {"127.0.0.1:%d" % server.server_port, "localhost:%d" % server.server_port}
    return server


def run_app(library=None, port=0, browser=True):
    with create_app_server(library, port) as server, TemporaryDirectory(prefix='bbb-app-') as temporary:
        url = "http://127.0.0.1:%d/" % server.server_port
        access_url = url + '#access=' + server.state.token
        launch_file = Path(temporary) / 'Open BBB.html'
        launch_body = ('<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
                       '<meta http-equiv="refresh" content="0;url=' + html.escape(access_url, quote=True) + '">'
                       '<title>Open BBB Presentation Downloader</title><a href="' + html.escape(access_url, quote=True)
                       + '">Open BBB Presentation Downloader</a>')
        with StorageRoot(temporary) as storage:
            with storage.open_private('Open BBB.html', 'xb') as stream:
                stream.write(launch_body.encode('utf-8'))
        print("BBB Presentation Downloader: " + url, flush=True)
        print('Local access file: ' + str(launch_file), flush=True)
        if browser:
            webbrowser.open(launch_file.as_uri())
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.state.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Open BBB Presentation Downloader in your browser.")
    parser.add_argument("--library-dir", type=Path)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("Port must be between 0 and 65535")
    try:
        run_app(args.library_dir, args.port, not args.no_browser)
    except (ArchiveError, OSError) as error:
        parser.exit(1, "Could not open the application: " + str(error) + "\n")
    return 0
