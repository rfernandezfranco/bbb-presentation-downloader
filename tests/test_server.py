import io
import os
import socket
import struct
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from bbb_presentation_downloader.server import (
    _write_access_file, create_server, play, playback_public_assets,
)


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
        (self.root / "private.txt").write_text("private")
        (self.root / "styles").mkdir()
        (self.root / "styles/player.css").write_text("body{}")
        (self.root / "static/js").mkdir(parents=True)
        (self.root / "static/js/player.js").write_text("/* player */")
        (self.root / "index.html").write_text(
            '<!doctype html><html><head><meta charset="utf-8"/>'
            '<link rel="stylesheet" href="./styles/player.css"/>'
            '<script defer src="./static/js/player.js"></script></head>'
            '<body><div id="player">Player</div></body></html>'
        )
        self.public = {"index.html", "styles/player.css", "static/js/player.js"}
        self.inventory = {"clip.webm", "index.html", "styles/player.css", "static/js/player.js"}
        self.server = create_server(self.root, self.inventory, public_assets=self.public)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)
        self.data = self.url + "/" + self.server.capability + "/"
        self.addCleanup(self.close)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_bootstrap_page_is_public_and_does_not_disclose_capability(self):
        with urlopen(self.url + "/") as response:
            body = response.read().decode()
            self.assertIn('/__bbb_bootstrap.js', body)
            self.assertNotIn(self.server.capability, body)
            self.assertIn('href="/styles/player.css"', body)
            self.assertNotIn('href="./styles/player.css"', body)
            self.assertLess(body.index('/__bbb_bootstrap.js'), body.index('/styles/player.css'))
            self.assertIn("base-uri 'self'", response.headers["Content-Security-Policy"])
            self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        with urlopen(self.url + "/__bbb_bootstrap.js") as response:
            body = response.read().decode()
            self.assertIn("sessionStorage", body)
            self.assertNotIn(self.server.capability, body)

    def test_data_requires_the_exact_capability(self):
        for path in ("/clip.webm", "/private.txt", "/metadata.xml", "/index.html"):
            with self.subTest(path=path), self.assertRaises(HTTPError) as caught:
                urlopen(self.url + path)
            self.assertEqual(caught.exception.code, 404)
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.url + "/" + "A" * 43 + "/clip.webm")
        self.assertEqual(caught.exception.code, 404)
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.data + "index.html")
        self.assertEqual(caught.exception.code, 404)
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.data + "private.txt")
        self.assertEqual(caught.exception.code, 404)
        with urlopen(self.data + "clip.webm") as response:
            self.assertEqual(response.read(), b"0123456789")

    def test_non_ascii_capability_paths_return_404(self):
        for path in ("/%C3%A9/x", "/%FF/x"):
            with self.assertRaises(HTTPError) as caught:
                urlopen(self.url + path)
            self.assertEqual(caught.exception.code, 404)

    def test_public_assets_work_without_capability_and_under_it(self):
        for url in (self.url + "/styles/player.css", self.data + "styles/player.css"):
            with urlopen(url) as response:
                self.assertEqual(response.read(), b"body{}")
        for url in (self.url + "/static/js/player.js", self.data + "static/js/player.js"):
            with urlopen(url) as response:
                self.assertEqual(response.read(), b"/* player */")

    def test_playback_public_assets_are_limited_to_player_kind(self):
        manifest = {"files": [
            {"path": "recording/index.html", "kind": "player"},
            {"path": "recording/static/js/main.js", "kind": "player"},
            {"path": "recording/offline-assets/private.txt", "kind": "recording"},
            {"path": "runtime/bbb_presentation_downloader/app.py", "kind": "runtime"},
        ]}
        self.assertEqual(playback_public_assets(manifest), frozenset({"index.html", "static/js/main.js"}))

    def test_play_uses_only_player_kind_assets(self):
        manifest = {"status": "complete", "files": [
            {"path": "recording/index.html", "kind": "player"},
            {"path": "recording/static/js/main.js", "kind": "player"},
            {"path": "recording/offline-assets/private.txt", "kind": "recording"},
        ]}

        class FakeServer:
            server_port = 12345
            capability = "A" * 43

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def serve_forever(self):
                raise KeyboardInterrupt()

        with patch("bbb_presentation_downloader.archive.verify", return_value=[]), \
                patch("bbb_presentation_downloader.archive.load_manifest", return_value=manifest), \
                patch("bbb_presentation_downloader.server.create_server", return_value=FakeServer()) as create, \
                redirect_stdout(io.StringIO()):
            play(self.root, browser=False)
        self.assertEqual(create.call_args.kwargs["public_assets"],
                         frozenset({"index.html", "static/js/main.js"}))

    def test_each_server_gets_a_distinct_capability(self):
        other = create_server(self.root, self.inventory, public_assets=self.public)
        self.addCleanup(other.server_close)
        self.assertEqual(len(self.server.capability), 43)
        self.assertEqual(len(other.capability), 43)
        self.assertNotEqual(self.server.capability, other.capability)

    def test_head_has_length_and_media_mime_without_body(self):
        with urlopen(Request(self.data + "clip.webm", method="HEAD")) as response:
            self.assertEqual(response.headers["Content-Length"], "10")
            self.assertEqual(response.headers["Content-Type"], "video/webm")
            self.assertEqual(response.read(), b"")

    def test_ranges_support_seeking_and_suffix(self):
        for value, expected, content_range in (("bytes=2-5", b"2345", "bytes 2-5/10"),
                                                ("bytes=7-", b"789", "bytes 7-9/10"),
                                                ("bytes=-2", b"89", "bytes 8-9/10")):
            with urlopen(Request(self.data + "clip.webm", headers={"Range": value})) as response:
                self.assertEqual(response.status, 206)
                self.assertEqual(response.headers["Content-Range"], content_range)
                self.assertEqual(response.read(), expected)

    def test_invalid_ranges_return_416(self):
        for value in ("bytes=10-", "bytes=5-2", "bytes=0-1,3-4", "bytes=-0"):
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(self.data + "clip.webm", headers={"Range": value}))
            self.assertEqual(caught.exception.code, 416)

    def test_unlisted_traversal_and_symlink_resources_are_not_served(self):
        (self.root / "escape").symlink_to(self.root / "private.txt")
        for path in ("/private.txt", "/../private.txt", "/%2e%2e/private.txt", "/escape",
                     self.data + "private.txt", self.data + "%2e%2e/private.txt", self.data + "escape"):
            with self.subTest(path=path), self.assertRaises(HTTPError):
                urlopen(self.url + path if path.startswith("/") else path)
        with urlopen(self.url + "/") as response:
            self.assertIn("Content-Security-Policy", response.headers)
            self.assertIn("connect-src 'self'", response.headers["Content-Security-Policy"])

    def test_rejects_foreign_host_header(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(Request(self.url + "/", headers={"Host": "foreign.example.org"}))
        self.assertEqual(caught.exception.code, 403)

    def test_errors_do_not_echo_the_capability_or_path(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.url + "/" + "B" * 43 + "/missing")
        self.assertEqual(caught.exception.code, 404)
        body = caught.exception.read()
        self.assertNotIn(b"B" * 43, body)
        self.assertNotIn(self.server.capability.encode(), body)

    def test_access_file_is_private_and_contains_the_fragment_url(self):
        with TemporaryDirectory() as temporary:
            path = _write_access_file(temporary, "http://127.0.0.1:1234/#access=" + "A" * 43)
            self.assertIn("#access=" + "A" * 43, path.read_text())
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_broken_pipe_during_media_stream_keeps_server_available(self):
        large = self.root / "large.webm"
        large.write_bytes(b"x" * (16 * 1024 * 1024))
        server = create_server(self.root, {"index.html", "large.webm"}, public_assets={"index.html"})
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        stderr = io.StringIO()
        try:
            with redirect_stderr(stderr):
                client = socket.create_connection(("127.0.0.1", server.server_port))
                client.settimeout(2)
                client.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
                client.sendall(b"GET /" + server.capability.encode() + b"/large.webm HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n\r\n" % server.server_port)
                self.assertTrue(client.recv(1024))
                client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                client.close()
                self.assertTrue(wait_until(lambda: server.active_connections == 0, timeout=5))
                with urlopen("http://127.0.0.1:%d/" % server.server_port, timeout=2) as response:
                    self.assertIn(b"Player", response.read())
                time.sleep(0.1)
            output = stderr.getvalue()
            self.assertNotIn("Traceback", output)
            self.assertNotIn(str(self.root), output)
            self.assertNotIn(server.capability, output)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
