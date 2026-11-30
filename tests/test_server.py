from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from bbb_presentation_downloader.server import create_server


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


if __name__ == "__main__":
    unittest.main()
