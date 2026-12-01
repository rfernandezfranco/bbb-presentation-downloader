"""Synthetic HTTP recording server. Contains no real meeting data."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


MEETING = "a" * 40 + "-1600000000000"
WEBM = b"\x1aE\xdf\xa3" + b"synthetic media, not a playable video"
FILES = {
    "metadata.xml": b'<recording><meeting id="synthetic" name="Example"/><meta><meetingName>Example</meetingName></meta><start_time>0</start_time><end_time>10000</end_time></recording>',
    "shapes.svg": b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"><image id="image1" class="slide" in="0" width="640" height="480" xlink:href="presentation/demo/slide-1.png" /></svg>',
    "presentation/demo/slide-1.png": b"\x89PNG\r\n\x1a\nsynthetic",
    "presentation/demo/thumbnails/thumb-1.png": b"\x89PNG\r\n\x1a\nsynthetic",
    "video/webcams.webm": WEBM,
    "panzooms.xml": b'<recording><event timestamp="0"><viewBox>0 0 640 480</viewBox></event></recording>',
    "cursor.xml": b'<recording><event timestamp="0"><cursor>0.5 0.5</cursor></event></recording>',
    "slides_new.xml": b'<popcorn><chattimeline in="1" name="Example" message="Hello" /></popcorn>',
}


@contextmanager
def recording_server(files=None):
    files = dict(FILES if files is None else files)
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def handle(self):
            try:
                super().handle()
            except (BrokenPipeError, ConnectionResetError):
                pass  # Intentional client cancellation closes active responses.

        def do_GET(self):
            requests.append((self.path, dict(self.headers)))
            prefix = "/presentation/" + MEETING + "/"
            name = self.path[len(prefix):] if self.path.startswith(prefix) else ""
            if name not in files:
                self.send_error(404)
                return
            payload = files[name]
            if isinstance(payload, tuple):
                self.send_error(payload[0])
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("ETag", '"fixture-v1"')
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = "http://127.0.0.1:" + str(server.server_port)
    try:
        yield origin, requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
