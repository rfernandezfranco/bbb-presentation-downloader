import io
import socket
import struct
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from bbb_presentation_downloader.server import create_server


def wait_until(predicate, timeout=2):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "clip.webm").write_bytes(b"0123456789")
        (self.root / "index.html").write_text("<html>Example</html>")
        (self.root / "private.txt").write_text("private")
        self.server = create_server(self.root, {"clip.webm", "index.html"})
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)
        self.addCleanup(self.close)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_head_has_length_and_media_mime_without_body(self):
        with urlopen(Request(self.url + "/clip.webm", method="HEAD")) as response:
            self.assertEqual(response.headers["Content-Length"], "10")
            self.assertEqual(response.headers["Content-Type"], "video/webm")
            self.assertEqual(response.read(), b"")

    def test_ranges_support_seeking_and_suffix(self):
        for value, expected, content_range in (("bytes=2-5", b"2345", "bytes 2-5/10"),
                                                ("bytes=7-", b"789", "bytes 7-9/10"),
                                                ("bytes=-2", b"89", "bytes 8-9/10")):
            with urlopen(Request(self.url + "/clip.webm", headers={"Range": value})) as response:
                self.assertEqual(response.status, 206)
                self.assertEqual(response.headers["Content-Range"], content_range)
                self.assertEqual(response.read(), expected)

    def test_invalid_ranges_return_416(self):
        for value in ("bytes=10-", "bytes=5-2", "bytes=0-1,3-4", "bytes=-0"):
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(self.url + "/clip.webm", headers={"Range": value}))
            self.assertEqual(caught.exception.code, 416)

    def test_unlisted_traversal_and_symlink_resources_are_not_served(self):
        (self.root / "escape").symlink_to(self.root / "private.txt")
        for path in ("/private.txt", "/../private.txt", "/%2e%2e/private.txt", "/escape", "/"):
            if path == "/":
                with urlopen(self.url + path) as response:
                    self.assertIn("Content-Security-Policy", response.headers)
                    self.assertIn("connect-src 'self'", response.headers["Content-Security-Policy"])
                continue
            with self.assertRaises(HTTPError):
                urlopen(self.url + path)

    def test_rejects_foreign_host_header(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(Request(self.url + "/index.html", headers={"Host": "foreign.example.org"}))
        self.assertEqual(caught.exception.code, 403)

    def test_broken_pipe_during_media_stream_keeps_server_available(self):
        large = self.root / "large.webm"
        large.write_bytes(b"x" * (16 * 1024 * 1024))
        server = create_server(self.root, {"index.html", "large.webm"})
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        stderr = io.StringIO()
        try:
            with redirect_stderr(stderr):
                client = socket.create_connection(("127.0.0.1", server.server_port))
                client.settimeout(2)
                client.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
                client.sendall(b"GET /large.webm HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n\r\n" % server.server_port)
                self.assertTrue(client.recv(1024))
                client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                client.close()
                self.assertTrue(wait_until(lambda: server.active_connections == 0, timeout=5))
                with urlopen("http://127.0.0.1:%d/index.html" % server.server_port, timeout=2) as response:
                    self.assertEqual(response.read(), b"<html>Example</html>")
                time.sleep(0.1)
            output = stderr.getvalue()
            self.assertNotIn("Traceback", output)
            self.assertNotIn(str(self.root), output)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
