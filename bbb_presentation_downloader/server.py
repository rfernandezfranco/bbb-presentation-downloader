"""Loopback-only, inventory-limited static HTTP server with media seeking."""

import mimetypes
import os
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit
import webbrowser

from .errors import ArchiveError
from .http_service import LocalHTTPServer, LocalRequestHandler
from .transfer import confined


class _Handler(LocalRequestHandler):
    server_version = "BBBLocal"

    def do_GET(self):
        self._serve(False)

    def do_HEAD(self):
        self._serve(True)

    def _serve(self, head):
        if self.headers.get("Host") not in self.server.allowed_hosts:
            self.send_error(403)
            return
        name = unquote(urlsplit(self.path).path)[1:]
        if not name:
            name = "index.html"
        try:
            if name not in self.server.inventory:
                raise ArchiveError("Unlisted file")
            path = confined(self.server.root, name)
            if not path.is_file():
                raise ArchiveError("Not a file")
            stream = path.open("rb")
        except (ArchiveError, OSError):
            self.send_error(404)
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
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % size)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            mime = {".webm": "video/webm", ".mp4": "video/mp4", ".svg": "image/svg+xml",
                    ".vtt": "text/vtt", ".js": "text/javascript", ".json": "application/json",
                    ".woff2": "font/woff2"}.get(path.suffix.lower())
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
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; connect-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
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

    def log_message(self, *args):
        # URLs can include private chat links or browser query parameters.
        pass


def create_server(root, inventory, port=0):
    server = LocalHTTPServer(("127.0.0.1", port), _Handler)
    server.daemon_threads = True
    server.root = Path(root).resolve()
    server.inventory = frozenset(inventory)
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
    with create_server(root / "recording", inventory, port) as server:
        url = "http://127.0.0.1:%d/" % server.server_port
        print("Reproducción local: " + url, flush=True)
        if browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
