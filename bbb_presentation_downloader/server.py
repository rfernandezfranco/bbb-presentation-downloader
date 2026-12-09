"""Loopback-only, inventory-limited static HTTP server with media seeking."""

import hashlib
import hmac
import html
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import time
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from urllib.parse import quote, unquote, urlsplit
import webbrowser

from .errors import ArchiveError
from .http_service import LocalHTTPServer, LocalRequestHandler
from .storage import StorageRoot, file_identity, open_beneath
from .transfer import confined


ACTIVITY_PATH = "__activity"
PLAYBACK_IDLE_TIMEOUT = 120
PLAYBACK_RELEASE_GRACE = 5
INERT_SUFFIXES = {".html", ".htm", ".xhtml", ".shtml", ".xht", ".css"}
INERT_MIME = {"text/html", "application/xhtml+xml", "text/css"}
EXECUTABLE_SUFFIXES = {".js", ".mjs", ".cjs", ".wasm", ".py", ".pyc", ".exe", ".bat",
                      ".cmd", ".com", ".sh", ".ps1", ".dll", ".so", ".dylib", ".msi",
                      ".scr", ".vbs", ".jar", ".class"}
MAX_LEASES = 32
BOOTSTRAP_PATH = "/__bbb_bootstrap.js"
PLAYBACK_CSP = (
    "default-src 'self'; script-src 'self'; script-src-attr 'none'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "media-src 'self' blob:; font-src 'self' data:; connect-src 'self'; "
    "frame-src 'none'; object-src 'none'; base-uri 'self'; form-action 'none'; "
    "frame-ancestors 'none'"
)
DATA_CSP = (
    "default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; "
    "img-src 'self' data:; media-src 'self'; font-src 'self'; object-src 'none'; "
    "frame-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
BOOTSTRAP_JS = """(() => {
  const key = 'bbb-playback-access';
  const match = /^#access=([A-Za-z0-9_-]{43})$/.exec(location.hash);
  const hasHash = location.hash.length > 0;
  let stored = null;
  try { stored = sessionStorage.getItem(key); } catch (_) {}
  const token = match ? match[1] : (hasHash ? null : stored);
  if (hasHash) history.replaceState(null, '', location.pathname + location.search);
  if (!/^[A-Za-z0-9_-]{43}$/.test(token || '')) {
    const messages = {
      en: 'Open this playback from the application.',
      es: 'Abrí esta reproducción desde la aplicación.',
      pt: 'Abra esta reprodução a partir do aplicativo.',
    };
    const language = (navigator.language || 'en').toLowerCase().split(/[-_]/)[0];
    document.documentElement.textContent = messages[language] || messages.en;
    window.stop();
    throw new Error('missing playback capability');
  }
  try { sessionStorage.setItem(key, token); } catch (_) {}
  const base = document.createElement('base');
  base.href = '/' + token + '/';
  document.head.prepend(base);
  const lease = (globalThis.crypto && globalThis.crypto.randomUUID && globalThis.crypto.randomUUID())
    || (Math.random().toString(36).slice(2) + Date.now().toString(36));
  const endpoint = '/' + token + '/__activity';
  const send = event => {
    const payload = JSON.stringify({event, lease});
    const body = new Blob([payload], {type: 'application/json'});
    if (navigator.sendBeacon) {
      try {
        if (navigator.sendBeacon(endpoint, body)) return;
      } catch (_) {}
    }
    fetch(endpoint, {
      method: 'POST', credentials: 'omit', keepalive: true,
      headers: {'Content-Type': 'application/json'}, body: payload,
    }).catch(() => {});
  };
  let heartbeat = null;
  const start = () => {
    if (heartbeat) clearInterval(heartbeat);
    send('heartbeat');
    heartbeat = setInterval(() => send('heartbeat'), 20000);
  };
  addEventListener('pageshow', start);
  addEventListener('pagehide', () => {
    if (heartbeat) clearInterval(heartbeat);
    heartbeat = null;
    send('release');
  });
  addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') start();
  });
  start();
})();""".encode("utf-8")


def _prepare_index(body, public_assets):
    fallback = (b'<!doctype html><meta charset="utf-8"><title>Playback</title>'
                b'<p>Playback is unavailable.</p>')
    if not body:
        return fallback
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return fallback

    def replace(match):
        attribute, name = match.group(1), match.group(2)
        return attribute + '="/' + name + '"' if name in public_assets else match.group(0)

    text = re.sub(r'(href|src)="\./([^"]+)"', replace, text)
    script = '<script src="' + BOOTSTRAP_PATH + '"></script>'
    charset = re.search(r'<meta[^>]+charset[^>]*>', text, re.IGNORECASE)
    head = re.search(r'<head[^>]*>', text, re.IGNORECASE)
    position = charset.end() if charset else (head.end() if head else 0)
    return (text[:position] + script + text[position:]).encode("utf-8")


def _write_access_file(directory, url):
    name = "Open playback.html"
    path = Path(directory) / name
    escaped = html.escape(url, quote=True)
    body = ('<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            '<meta http-equiv="refresh" content="0;url=' + escaped + '">'
            '<title>Open playback</title><a href="' + escaped + '">Open playback</a>')
    with StorageRoot(directory) as storage:
        with storage.open_private(name, "xb") as stream:
            stream.write(body.encode("utf-8"))
    return path


class _Handler(LocalRequestHandler):
    def do_GET(self):
        self._serve(False)

    def do_HEAD(self):
        self._serve(True)

    def do_POST(self):
        if self.headers.get("Host") not in self.server.allowed_hosts:
            self._error(403, False)
            return
        path = unquote(urlsplit(self.path).path)
        request_name = path[1:]
        capability, separator, action = request_name.partition("/")
        if (not separator or action != ACTIVITY_PATH or not capability.isascii()
                or not hmac.compare_digest(capability, self.server.capability)):
            self._error(404, False)
            return
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            self._error(403, False)
            return
        origin = self.headers.get("Origin")
        if origin is not None and origin != "http://" + self.headers.get("Host", ""):
            self._error(403, False)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if (not 0 < size <= 512 or self.headers.get("Transfer-Encoding") is not None
                    or len(self.headers.get_all("Content-Length", [])) != 1
                    or self.headers.get("Content-Type", "").split(";")[0] != "application/json"):
                raise ValueError()
            data = json.loads(self.read_body(size))
            if not isinstance(data, dict) or set(data) - {"event", "lease"}:
                raise ValueError()
            event, lease = data.get("event"), data.get("lease")
            if (event not in ("heartbeat", "release") or not isinstance(lease, str)
                    or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", lease)):
                raise ValueError()
            now = time.monotonic()
            with self.server.activity_lock:
                self.server.last_activity = now
                if event == "heartbeat":
                    if lease not in self.server.leases and len(self.server.leases) >= MAX_LEASES:
                        raise ValueError()
                    self.server.leases[lease] = now
                    self.server.release_at = None
                else:
                    self.server.leases.pop(lease, None)
                    if not self.server.leases:
                        self.server.release_at = now + self.server.release_grace
            self._send(b"", "text/plain; charset=utf-8", False, code=204)
        except (ValueError, OSError):
            self._error(400, False)

    def _serve(self, head):
        if self.headers.get("Host") not in self.server.allowed_hosts:
            self._error(403, head)
            return
        path = unquote(urlsplit(self.path).path)
        if "\x00" in path or "\\" in path:
            self._error(404, head)
            return
        if self.headers.get("Sec-Fetch-Site") == "cross-site" and path != "/":
            self._error(403, head)
            return
        if path == "/":
            self._send(self.server.bootstrap_html, "text/html; charset=utf-8", head)
            return
        if path == BOOTSTRAP_PATH:
            self._send(BOOTSTRAP_JS, "text/javascript; charset=utf-8", head)
            return
        request_name = path[1:]
        capability, separator, inventory_name = request_name.partition("/")
        if separator and capability.isascii() and hmac.compare_digest(capability, self.server.capability):
            if not inventory_name or inventory_name in ("index.html", ACTIVITY_PATH):
                self._error(404, head)
                return
            if inventory_name in self.server.player_inventory or inventory_name in self.server.data_inventory:
                self._serve_inventory(inventory_name, head)
                return
            self._error(404, head)
            return
        if request_name and request_name in self.server.public_assets:
            self._serve_inventory(request_name, head)
            return
        self._error(404, head)

    def _serve_inventory(self, name, head):
        public = name in self.server.player_inventory
        if not public and name not in self.server.data_inventory:
            self._error(404, head)
            return
        root = self.server.player_root if public else self.server.data_root
        suffix = Path(name).suffix.lower()
        if not public and suffix in EXECUTABLE_SUFFIXES:
            self._error(404, head)
            return
        try:
            stream, info = open_beneath(root, name)
        except (ArchiveError, OSError):
            self._error(404, head)
            return
        with stream:
            if not public and not self._current_verified(
                    self.server.data_snapshots, self.server.data_hashes, name, stream, info):
                self._error(404, head)
                return
            if public and not self._current_verified(
                    self.server.player_snapshots, self.server.player_hashes, name, stream, info):
                self._error(404, head)
                return
            size = info.st_size
            start, end = 0, size - 1
            range_value = self.headers.get("Range")
            if range_value:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_value)
                try:
                    if not match or (not match[1] and not match[2]):
                        raise ValueError()
                    if match[1]:
                        start = int(match[1])
                        end = min(int(match[2]), end) if match[2] else end
                    else:
                        count = int(match[2])
                        if count == 0:
                            raise ValueError()
                        start = max(0, size - count)
                    if start >= size or start > end:
                        raise ValueError()
                except ValueError:
                    self._range_error(size, head)
                    return
            guessed = mimetypes.guess_type(name)[0]
            inert = not public and (suffix in INERT_SUFFIXES or guessed in INERT_MIME)
            if inert:
                mime = "text/plain; charset=utf-8"
            else:
                mime = {".webm": "video/webm", ".mp4": "video/mp4", ".svg": "image/svg+xml",
                        ".vtt": "text/vtt", ".js": "text/javascript", ".css": "text/css",
                        ".json": "application/json", ".woff2": "font/woff2"}.get(suffix)
                mime = mime or guessed or "application/octet-stream"
            self.send_response(206 if range_value else 200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            if range_value:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            if inert:
                filename = re.sub(r'[\x00-\x1f\x7f"]', "_", name.rsplit("/", 1)[-1])
                ascii_name = filename.encode("ascii", "replace").decode("ascii")
                self.send_header("Content-Disposition",
                                 'attachment; filename="' + ascii_name + '"; filename*=UTF-8\'\'' + quote(filename, safe=""))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", PLAYBACK_CSP if public else DATA_CSP)
            self.end_headers()
            if head:
                return
            stream.seek(start)
            remaining = end - start + 1
            try:
                while remaining > 0:
                    block = stream.read(min(1024 * 1024, remaining))
                    if not block:
                        break
                    self.wfile.write(block)
                    remaining -= len(block)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _current_verified(self, snapshots, hashes, name, stream, info):
        if not snapshots and not hashes:
            return True
        snapshot = snapshots.get(name)
        if snapshot is not None:
            return file_identity(info) == snapshot
        expected = hashes.get(name)
        if expected is None:
            return False
        size, digest = expected
        if info.st_size != size:
            return False
        hasher = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(block)
        after = os.fstat(stream.fileno())
        if file_identity(info) != file_identity(after) or hasher.hexdigest() != digest:
            return False
        stream.seek(0)
        snapshots[name] = file_identity(after)
        return True

    def _send(self, body, content_type, head, code=200, extra_headers=(), csp=PLAYBACK_CSP):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        if code != 204:
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", csp)
        for name, value in extra_headers:
            self.send_header(name, value)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _error(self, code, head):
        body = b"Not found" if code == 404 else b"Forbidden"
        self._send(body, "text/plain; charset=utf-8", head, code=code)

    def _range_error(self, size, head):
        self._send(b"", "text/plain; charset=utf-8", head, code=416,
                   extra_headers=(("Content-Range", "bytes */%d" % size),))

    def log_message(self, *args):
        # URLs can include private chat links or browser query parameters.
        pass


def _reap(server):
    interval = max(0.05, min(1.0, server.idle_timeout / 4))
    while True:
        time.sleep(interval)
        now = time.monotonic()
        with server.activity_lock:
            for lease, seen in list(server.leases.items()):
                if now - seen > server.idle_timeout:
                    del server.leases[lease]
            if server.release_at is not None and now >= server.release_at:
                server.closed = True
            elif not server.leases and now - server.last_activity > server.idle_timeout:
                server.closed = True
            if server.closed:
                break
    server.shutdown()
    server.server_close()
    callback = getattr(server, "on_close", None)
    if callback is not None and not getattr(server, "on_close_called", False):
        server.on_close_called = True
        try:
            callback()
        except Exception:
            pass


def playback_public_assets(manifest):
    return frozenset(
        entry["path"][len("recording/"):]
        for entry in manifest["files"]
        if entry["path"].startswith("recording/") and entry["kind"] == "player"
    )


def create_server(data_root, data_inventory, player_root=None, player_inventory=None, port=0,
                  idle_timeout=PLAYBACK_IDLE_TIMEOUT, release_grace=PLAYBACK_RELEASE_GRACE,
                  data_snapshot=None, data_hashes=None, player_hashes=None, on_close=None):
    data_root = Path(data_root).resolve()
    player_root = Path(player_root).resolve() if player_root is not None else data_root
    player_inventory = frozenset(player_inventory or ())
    server = LocalHTTPServer(("127.0.0.1", port), _Handler)
    server.daemon_threads = True
    server.data_root = data_root
    server.data_inventory = frozenset(data_inventory)
    server.data_snapshots = dict(data_snapshot or {})
    server.data_hashes = dict(data_hashes or {})
    server.player_snapshots = {}
    server.player_hashes = dict(player_hashes or {})
    server.player_root = player_root
    server.player_inventory = player_inventory
    server.public_assets = player_inventory - {"index.html"}
    server.capability = secrets.token_urlsafe(32)
    server.idle_timeout = idle_timeout
    server.release_grace = release_grace
    server.last_activity = time.monotonic()
    server.leases = {}
    server.release_at = None
    server.activity_lock = Lock()
    server.closed = False
    server.on_close = on_close
    server.on_close_called = False
    expected_index = server.player_hashes.get("index.html")
    if server.player_hashes and expected_index is None:
        body = b""
    else:
        try:
            index, _ = open_beneath(server.player_root, "index.html")
            with index:
                body = index.read(expected_index[0] + 1) if expected_index is not None else index.read()
            if expected_index is not None and (
                    (len(body), hashlib.sha256(body).hexdigest()) != expected_index):
                body = b""
        except (ArchiveError, OSError):
            body = b""
    server.bootstrap_html = _prepare_index(body, server.public_assets)
    server.allowed_hosts = {"127.0.0.1:%d" % server.server_port, "localhost:%d" % server.server_port}
    return server


def serve(server):
    Thread(target=_reap, args=(server,), daemon=True).start()
    server.serve_forever()


def play(root, port=0, browser=True):
    from .archive import archive_read_lock, load_manifest, verify

    root = Path(root)
    with archive_read_lock(root):
        from .archive import load_manifest, verify

        root = Path(root)
        manifest = load_manifest(root)
        errors = verify(root, manifest=manifest)
        if errors:
            raise ArchiveError("El respaldo no supera la verificación de integridad.")
        if manifest.get("schema_version") != 1:
            raise ArchiveError("This archive requires the installed application to open schema-2 recordings.")
        if manifest.get("status") != "complete":
            raise ArchiveError("El respaldo está incompleto; consultar manifest.json.")
        from .archive import playback_hashes
        data_hashes = playback_hashes(manifest)
        inventory = set(data_hashes)
        public = playback_public_assets(manifest)
        public_hashes = {
            entry["path"][len("recording/"):]: (entry["size"], entry["sha256"])
            for entry in manifest["files"]
            if (entry["path"].startswith("recording/")
                and entry["path"][len("recording/"):] in public
                and "size" in entry and "sha256" in entry)
        }
        with create_server(root / "recording", inventory, player_root=root / "recording",
                           player_inventory=public, port=port, data_hashes=data_hashes,
                           player_hashes=public_hashes) as server, \
                TemporaryDirectory(prefix="bbb-playback-") as temporary:
            base = "http://127.0.0.1:%d/" % server.server_port
            access_file = _write_access_file(temporary, base + "#access=" + server.capability)
            print("Local playback: " + base, flush=True)
            print("Local access file: " + str(access_file), flush=True)
            if browser:
                webbrowser.open(access_file.as_uri())
            try:
                serve(server)
            except KeyboardInterrupt:
                pass
