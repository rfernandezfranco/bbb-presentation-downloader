"""Loopback-only, inventory-limited static HTTP server with media seeking."""

import hmac
import html
import mimetypes
import os
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit
import webbrowser

from .errors import ArchiveError
from .http_service import LocalHTTPServer, LocalRequestHandler
from .storage import write_private
from .transfer import confined


BOOTSTRAP_PATH = "/__bbb_bootstrap.js"
PLAYBACK_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; "
    "connect-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'self'; "
    "form-action 'none'; frame-ancestors 'none'"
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
    path = Path(directory) / "Open playback.html"
    escaped = html.escape(url, quote=True)
    write_private(path, '<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
                       '<meta http-equiv="refresh" content="0;url=' + escaped + '">'
                       '<title>Open playback</title><a href="' + escaped + '">Open playback</a>')
    return path


class _Handler(LocalRequestHandler):
    def do_GET(self):
        self._serve(False)

    def do_HEAD(self):
        self._serve(True)

    def _serve(self, head):
        if self.headers.get("Host") not in self.server.allowed_hosts:
            self._error(403, head)
            return
        path = unquote(urlsplit(self.path).path)
        if "\x00" in path or "\\" in path:
            self._error(404, head)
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
            if not inventory_name or inventory_name == "index.html":
                self._error(404, head)
                return
            self._serve_inventory(inventory_name, head)
            return
        if request_name and request_name in self.server.public_assets:
            self._serve_inventory(request_name, head)
            return
        self._error(404, head)

    def _serve_inventory(self, name, head):
        if name not in self.server.inventory:
            self._error(404, head)
            return
        try:
            path = confined(self.server.root, name)
            if not path.is_file():
                raise ArchiveError("Not a file")
            stream = path.open("rb")
        except (ArchiveError, OSError):
            self._error(404, head)
            return
        with stream:
            size = os.fstat(stream.fileno()).st_size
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
            mime = {".webm": "video/webm", ".mp4": "video/mp4", ".svg": "image/svg+xml",
                    ".vtt": "text/vtt", ".js": "text/javascript", ".css": "text/css",
                    ".json": "application/json", ".woff2": "font/woff2"}.get(path.suffix.lower())
            mime = mime or mimetypes.guess_type(name)[0] or "application/octet-stream"
            self.send_response(206 if range_value else 200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            if range_value:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", PLAYBACK_CSP)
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

    def _send(self, body, content_type, head, code=200, extra_headers=()):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", PLAYBACK_CSP)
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


def playback_public_assets(manifest):
    return frozenset(
        entry["path"][len("recording/"):]
        for entry in manifest["files"]
        if entry["path"].startswith("recording/") and entry["kind"] == "player"
    )


def create_server(root, inventory, port=0, public_assets=None):
    server = LocalHTTPServer(("127.0.0.1", port), _Handler)
    server.daemon_threads = True
    server.root = Path(root).resolve()
    server.inventory = frozenset(inventory)
    server.public_assets = frozenset(public_assets or ()) - {"index.html"}
    server.capability = secrets.token_urlsafe(32)
    index = server.root / "index.html"
    try:
        body = index.read_bytes() if index.is_file() and not index.is_symlink() else b""
    except OSError:
        body = b""
    server.bootstrap_html = _prepare_index(body, server.public_assets)
    server.allowed_hosts = {"127.0.0.1:%d" % server.server_port, "localhost:%d" % server.server_port}
    return server


def play(root, port=0, browser=True):
    from .archive import load_manifest, verify

    root = Path(root)
    errors = verify(root)
    if errors:
        raise ArchiveError("El respaldo no supera la verificación de integridad.")
    manifest = load_manifest(root)
    if manifest.get("status") != "complete":
        raise ArchiveError("El respaldo está incompleto; consultar manifest.json.")
    inventory = {entry["path"][len("recording/"):] for entry in manifest["files"] if entry["path"].startswith("recording/")}
    with create_server(root / "recording", inventory, port,
                       public_assets=playback_public_assets(manifest)) as server, \
            TemporaryDirectory(prefix="bbb-playback-") as temporary:
        base = "http://127.0.0.1:%d/" % server.server_port
        access_file = _write_access_file(temporary, base + "#access=" + server.capability)
        print("Local playback: " + base, flush=True)
        print("Local access file: " + str(access_file), flush=True)
        if browser:
            webbrowser.open(access_file.as_uri())
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
