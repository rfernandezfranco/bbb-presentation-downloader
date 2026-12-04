import hashlib
import io
import json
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
from urllib.parse import quote
from urllib.request import Request, urlopen

from bbb_presentation_downloader.errors import ArchiveError
from bbb_presentation_downloader.storage import file_identity
from bbb_presentation_downloader.server import (
    PLAYBACK_CSP, _write_access_file, create_server, play, playback_public_assets, serve,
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
        (self.root / "notes.html").write_text("<html><body>Notes</body></html>")
        (self.root / "notes.shtml").write_text("<html><body>Server notes</body></html>")
        (self.root / "notas-中文.html").write_text("<html><body>Notas</body></html>")
        (self.root / "evil.js").write_text("window.evil = true;")
        (self.root / "evil.css").write_text("body{background:red}")
        (self.root / "evil.mjs").write_text("window.evil = true;")
        (self.root / "evil.cjs").write_text("window.evil = true;")
        (self.root / "evil.wasm").write_bytes(b"\x00asm")
        (self.root / "shapes.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>Shape</text></svg>')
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
        self.inventory = {"clip.webm", "index.html", "styles/player.css", "static/js/player.js",
                          "notes.html", "notes.shtml", "notas-中文.html", "evil.js", "evil.css",
                          "evil.mjs", "evil.cjs", "evil.wasm", "shapes.svg"}
        self.server = create_server(self.root, self.inventory, self.root, self.public)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)
        self.data = self.url + "/" + self.server.capability + "/"
        self.addCleanup(self.close)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def start_server(self, **kwargs):
        server = create_server(self.root, self.inventory, self.root, self.public, **kwargs)
        thread = Thread(target=serve, args=(server,), daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        return server, thread

    def activity(self, server, event, lease, origin="default"):
        base = "http://127.0.0.1:%d" % server.server_port
        headers = {"Content-Type": "application/json"}
        if origin == "default":
            headers["Origin"] = base
        elif origin is not None:
            headers["Origin"] = origin
        body = json.dumps({"event": event, "lease": lease}).encode()
        return urlopen(Request(base + "/" + server.capability + "/__activity",
                               data=body, headers=headers), timeout=2)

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
        manifest = {"schema_version": 1, "status": "complete", "files": [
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
                patch("bbb_presentation_downloader.server.serve", side_effect=lambda server: server.serve_forever()), \
                redirect_stdout(io.StringIO()):
            play(self.root, browser=False)
        self.assertEqual(create.call_args.kwargs["player_inventory"],
                         frozenset({"index.html", "static/js/main.js"}))

    def test_security_headers_and_fetch_metadata(self):
        for path in ("/", "/__bbb_bootstrap.js", self.data + "clip.webm"):
            with self.subTest(path=path), urlopen(self.url + path if path.startswith("/") else path) as response:
                self.assertEqual(response.headers["Cross-Origin-Resource-Policy"], "same-origin")
                self.assertEqual(response.headers["Cross-Origin-Opener-Policy"], "same-origin")
                self.assertEqual(response.headers["X-Frame-Options"], "DENY")
                self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.data + "missing")
        self.assertEqual(caught.exception.headers["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertEqual(caught.exception.headers["Content-Security-Policy"], PLAYBACK_CSP)
        with urlopen(Request(self.url + "/", headers={"Sec-Fetch-Site": "cross-site"})) as response:
            self.assertEqual(response.status, 200)
        for path in (self.data + "clip.webm", self.url + "/styles/player.css",
                     self.url + "/__bbb_bootstrap.js", self.url + "/missing"):
            with self.subTest(path=path), self.assertRaises(HTTPError) as caught:
                urlopen(Request(path if path.startswith("http") else self.url + path,
                                headers={"Sec-Fetch-Site": "cross-site"}))
            self.assertEqual(caught.exception.code, 403)

    def test_recording_html_is_inert_and_executables_are_not_served(self):
        for name in ("notes.html", "notes.shtml", "notas-" + quote("中文") + ".html"):
            with self.subTest(name=name), urlopen(self.data + name) as response:
                self.assertTrue(response.headers["Content-Type"].startswith("text/plain"))
                self.assertIn("attachment", response.headers["Content-Disposition"])
                self.assertIn("script-src 'none'", response.headers["Content-Security-Policy"])
                self.assertIn(b"otes" if name == "notes.html" else b"ot", response.read())
        with urlopen(self.data + "notas-" + quote("中文") + ".html") as response:
            self.assertIn("filename*=UTF-8''", response.headers["Content-Disposition"])
        with urlopen(self.data + "evil.css") as response:
            self.assertTrue(response.headers["Content-Type"].startswith("text/plain"))
            self.assertIn("attachment", response.headers["Content-Disposition"])
            self.assertIn(b"background:red", response.read())
        for name in ("evil.js", "evil.mjs", "evil.cjs", "evil.wasm"):
            with self.subTest(name=name), self.assertRaises(HTTPError) as caught:
                urlopen(self.data + name)
            self.assertEqual(caught.exception.code, 404)
        with urlopen(self.url + "/static/js/player.js") as response:
            self.assertEqual(response.headers["Content-Type"], "text/javascript")
        with urlopen(self.data + "shapes.svg") as response:
            self.assertEqual(response.headers["Content-Type"], "image/svg+xml")
            self.assertIn("script-src 'none'", response.headers["Content-Security-Policy"])

    def test_idle_playback_closes_without_activity(self):
        server, thread = self.start_server(idle_timeout=0.3, release_grace=0.1)
        self.assertTrue(wait_until(lambda: server.closed, timeout=3))
        self.assertTrue(wait_until(lambda: not thread.is_alive(), timeout=3))

    def test_activity_heartbeat_keeps_playback_alive_and_release_closes(self):
        server, _ = self.start_server(idle_timeout=1.0, release_grace=0.2)
        time.sleep(0.6)
        with self.activity(server, "heartbeat", "lease-a") as response:
            self.assertEqual(response.status, 204)
            self.assertNotIn("Content-Length", response.headers)
        time.sleep(0.6)
        self.assertFalse(server.closed)
        with self.activity(server, "release", "lease-a") as response:
            self.assertEqual(response.status, 204)
        self.assertTrue(wait_until(lambda: server.closed, timeout=3))

    def test_release_grace_is_cancelled_by_a_heartbeat(self):
        server, _ = self.start_server(idle_timeout=2, release_grace=0.3)
        with self.activity(server, "heartbeat", "lease-a"):
            pass
        with self.activity(server, "release", "lease-a"):
            pass
        time.sleep(0.1)
        with self.activity(server, "heartbeat", "lease-a"):
            pass
        time.sleep(0.5)
        self.assertFalse(server.closed)
        with self.activity(server, "release", "lease-a"):
            pass
        self.assertTrue(wait_until(lambda: server.closed, timeout=3))

    def test_release_only_closes_after_last_lease(self):
        server, _ = self.start_server(idle_timeout=2, release_grace=0.2)
        with self.activity(server, "heartbeat", "lease-a"), self.activity(server, "heartbeat", "lease-b"):
            pass
        with self.activity(server, "release", "lease-a"):
            pass
        time.sleep(0.5)
        self.assertFalse(server.closed)
        with self.activity(server, "release", "lease-b"):
            pass
        self.assertTrue(wait_until(lambda: server.closed, timeout=3))

    def test_activity_rejects_wrong_capability_origin_and_body(self):
        server, _ = self.start_server(idle_timeout=5)
        base = "http://127.0.0.1:%d" % server.server_port
        with self.assertRaises(HTTPError) as caught:
            urlopen(Request(base + "/" + "B" * 43 + "/__activity",
                            data=b'{"event":"heartbeat","lease":"x"}',
                            headers={"Content-Type": "application/json"}))
        self.assertEqual(caught.exception.code, 404)
        with self.assertRaises(HTTPError) as caught:
            urlopen(base + "/" + server.capability + "/__activity")
        self.assertEqual(caught.exception.code, 404)
        with self.assertRaises(HTTPError) as caught:
            self.activity(server, "heartbeat", "lease-a", origin="https://foreign.example.org")
        self.assertEqual(caught.exception.code, 403)
        with self.assertRaises(HTTPError) as caught:
            urlopen(Request(base + "/" + server.capability + "/__activity",
                            data=b'{"event":"heartbeat","lease":"x"}',
                            headers={"Content-Type": "application/json", "Origin": base,
                                     "Sec-Fetch-Site": "cross-site"}))
        self.assertEqual(caught.exception.code, 403)
        with self.assertRaises(HTTPError) as caught:
            urlopen(Request(base + "/" + server.capability + "/__activity", data=b'{"event":"bad"}',
                            headers={"Content-Type": "application/json", "Origin": base}))
        self.assertEqual(caught.exception.code, 400)
        with self.assertRaises(HTTPError) as caught:
            urlopen(Request(base + "/" + server.capability + "/__activity", data=b'{"event":"heartbeat","lease":"x","extra":1}',
                            headers={"Content-Type": "application/json", "Origin": base}))
        self.assertEqual(caught.exception.code, 400)

    def test_player_and_data_use_separate_roots(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            data, player = root / "data", root / "player"
            data.mkdir(); player.mkdir()
            (data / "clip.webm").write_bytes(b"data")
            (data / "index.html").write_text("data index")
            (player / "index.html").write_text("<html>player</html>")
            (player / "app.js").write_text("player js")
            server = create_server(data, {"clip.webm", "index.html"}, player, {"index.html", "app.js"})
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = "http://127.0.0.1:%d" % server.server_port
                with urlopen(base + "/") as response:
                    self.assertIn(b"player", response.read())
                with urlopen(base + "/app.js") as response:
                    self.assertEqual(response.read(), b"player js")
                with self.assertRaises(HTTPError) as caught:
                    urlopen(base + "/clip.webm")
                self.assertEqual(caught.exception.code, 404)
                with urlopen(base + "/" + server.capability + "/clip.webm") as response:
                    self.assertEqual(response.read(), b"data")
                with self.assertRaises(HTTPError) as caught:
                    urlopen(base + "/" + server.capability + "/index.html")
                self.assertEqual(caught.exception.code, 404)
            finally:
                server.shutdown(); server.server_close(); thread.join()

    def test_play_rejects_schema_two(self):
        manifest = {"schema_version": 2, "status": "complete", "files": []}
        with patch("bbb_presentation_downloader.archive.verify", return_value=[]),                 patch("bbb_presentation_downloader.archive.load_manifest", return_value=manifest),                 redirect_stdout(io.StringIO()), self.assertRaises(ArchiveError):
            play(self.root, browser=False)

    def test_each_server_gets_a_distinct_capability(self):
        other = create_server(self.root, self.inventory, self.root, self.public)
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

    def test_verified_data_replacement_is_not_served(self):
        digest = hashlib.sha256(b"0123456789").hexdigest()
        server, _ = self.start_server(data_hashes={"clip.webm": (10, digest)})
        data = "http://127.0.0.1:%d/%s/" % (server.server_port, server.capability)
        with urlopen(data + "clip.webm") as response:
            self.assertEqual(response.read(), b"0123456789")
        replacement = self.root / "replacement.webm"
        replacement.write_bytes(b"abcdefghij")
        os.replace(replacement, self.root / "clip.webm")
        with self.assertRaises(HTTPError) as caught:
            urlopen(data + "clip.webm")
        self.assertEqual(caught.exception.code, 404)

    def test_snapshot_identity_rejects_a_real_replacement(self):
        path = self.root / "clip.webm"
        snapshot = {"clip.webm": file_identity(os.stat(path))}
        server, _ = self.start_server(data_snapshot=snapshot)
        data = "http://127.0.0.1:%d/%s/" % (server.server_port, server.capability)
        with urlopen(data + "clip.webm") as response:
            self.assertEqual(response.read(), b"0123456789")
        replacement = self.root / "replacement.webm"
        replacement.write_bytes(b"abcdefghij")
        os.replace(replacement, path)
        with self.assertRaises(HTTPError) as caught:
            urlopen(data + "clip.webm")
        self.assertEqual(caught.exception.code, 404)

    def test_inventory_entries_without_expected_hashes_are_not_served(self):
        digest = hashlib.sha256(b"0123456789").hexdigest()
        server, _ = self.start_server(data_hashes={"clip.webm": (10, digest)})
        data = "http://127.0.0.1:%d/%s/" % (server.server_port, server.capability)
        with self.assertRaises(HTTPError) as caught:
            urlopen(data + "notes.html")
        self.assertEqual(caught.exception.code, 404)

    def test_bootstrap_index_is_bound_to_the_expected_hash(self):
        good = (self.root / "index.html").read_bytes()
        expected = (len(good), hashlib.sha256(good).hexdigest())
        (self.root / "index.html").write_text("<html>evil bootstrap</html>")
        server = create_server(self.root, {"clip.webm"}, self.root, {"index.html"},
                               player_hashes={"index.html": expected})
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        with urlopen("http://127.0.0.1:%d/" % server.server_port) as response:
            self.assertNotIn(b"evil bootstrap", response.read())

    def test_verified_player_asset_replacement_is_not_served(self):
        digest = hashlib.sha256(b"body{}").hexdigest()
        server, _ = self.start_server(player_hashes={"styles/player.css": (6, digest)})
        url = "http://127.0.0.1:%d/styles/player.css" % server.server_port
        with urlopen(url) as response:
            self.assertEqual(response.read(), b"body{}")
        (self.root / "styles/player.css").write_text("changed")
        with self.assertRaises(HTTPError) as caught:
            urlopen(url)
        self.assertEqual(caught.exception.code, 404)

    def test_non_regular_and_symlink_data_is_rejected(self):
        digest = hashlib.sha256(b"0123456789").hexdigest()
        server, _ = self.start_server(data_hashes={"clip.webm": (10, digest)})
        data = "http://127.0.0.1:%d/%s/" % (server.server_port, server.capability)
        (self.root / "clip.webm").unlink()
        (self.root / "clip.webm").symlink_to(self.root / "private.txt")
        with self.assertRaises(HTTPError) as caught:
            urlopen(data + "clip.webm", timeout=2)
        self.assertEqual(caught.exception.code, 404)
        if os.name == "posix":
            (self.root / "clip.webm").unlink()
            os.mkfifo(self.root / "clip.webm")
            started = time.monotonic()
            with self.assertRaises(HTTPError) as caught:
                urlopen(data + "clip.webm", timeout=2)
            self.assertEqual(caught.exception.code, 404)
            self.assertLess(time.monotonic() - started, 2)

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
        server = create_server(self.root, {"index.html", "large.webm"}, self.root, {"index.html"})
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
