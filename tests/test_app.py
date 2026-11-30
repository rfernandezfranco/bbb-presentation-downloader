import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from bbb_presentation_downloader.app import create_app_server
from tests.support import MEETING, recording_server


class AppTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.library = Path(self.temp.name) / "downloads"
        self.player = Path(self.temp.name) / "player"
        self.player.mkdir()
        (self.player / "index.html").write_text('<html>Player</html>')
        (self.player / "player.json").write_text(json.dumps({"standalone": True, "revision": "fixture"}))
        self.server = create_app_server(self.library)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:%d" % self.server.server_port
        self.addCleanup(self.close)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.server.state.close()
        self.thread.join()

    def get(self, route):
        with urlopen(self.url + route) as response:
            return json.load(response)

    def post(self, route, data, origin=None, token=None):
        headers = {"Content-Type": "application/json", "Origin": origin or self.url,
                   "X-BBB-Token": self.server.state.token if token is None else token}
        with urlopen(Request(self.url + route, data=json.dumps(data).encode(), headers=headers)) as response:
            return json.load(response)

    def wait_job(self):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            status = self.get("/api/status")
            if status["state"] != "running":
                return status
            time.sleep(0.05)
        self.fail("Job did not finish")

    def download_fixture(self):
        with recording_server() as (origin, _), patch("bbb_presentation_downloader.player.ensure_player", return_value=self.player):
            self.post("/api/download", {"url": origin + "/presentation/" + MEETING})
            status = self.wait_job()
        self.assertEqual(status["state"], "done", status)
        return status["id"]

    def test_serves_interface_and_creates_storage_automatically(self):
        with urlopen(self.url + "/") as response:
            html = response.read().decode()
            self.assertIn('id="download-form"', html)
            self.assertIn("Content-Security-Policy", response.headers)
            self.assertNotIn(".agent-work", html)
        self.assertTrue(self.library.is_dir())
        self.assertEqual(self.get("/api/library")["recordings"], [])

    def test_serves_local_translations_and_exposes_stable_message_keys(self):
        with urlopen(self.url + "/i18n.js") as response:
            self.assertEqual(response.headers["Content-Type"], "text/javascript; charset=utf-8")
            self.assertIn(b"BBBI18n", response.read())
        status = self.get("/api/status")
        self.assertEqual(status["message_key"], "ready")
        self.assertEqual(status["message"], "Ready to save a recording.")
        with self.assertRaises(HTTPError) as caught:
            self.post("/api/download", {"url": "https://example.test/not-a-recording"})
        error = json.load(caught.exception)
        self.assertEqual(error["error_key"], "invalidLink")
        self.assertIsInstance(error["error"], str)

    def test_end_to_end_download_library_isolated_playback_and_zip(self):
        identifier = self.download_fixture()
        items = self.get("/api/library")["recordings"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], identifier)
        self.assertEqual(items[0]["title"], "Example")
        playback = self.post("/api/play", {"id": identifier})
        self.assertNotEqual(playback["url"].rstrip("/"), self.url)
        with urlopen(playback["url"]) as response:
            self.assertIn(b"Player", response.read())
        with self.assertRaises(HTTPError):
            urlopen(playback["url"] + "api/session")
        self.post("/api/export", {"id": identifier})
        status = self.wait_job()
        self.assertEqual(status["state"], "done", status)
        self.assertTrue(Path(status["path"]).is_file())

    def test_rejects_cross_origin_and_missing_token_writes(self):
        for options in ({"origin": "https://foreign.example.org"}, {"token": "wrong"}):
            with self.assertRaises(HTTPError) as caught:
                self.post("/api/download", {"url": "https://bbb.example.org/presentation/" + MEETING}, **options)
            self.assertEqual(caught.exception.code, 403)
        self.assertEqual(self.get("/api/status")["state"], "idle")

    def test_rejects_foreign_hosts_arbitrary_paths_and_unknown_fields(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(Request(self.url + "/api/session", headers={"Host": "foreign.example.org"}))
        self.assertEqual(caught.exception.code, 403)
        for route in ("/../LICENSE", "/%2e%2e/LICENSE", "/app.py"):
            with self.assertRaises(HTTPError):
                urlopen(self.url + route)
        for data in ({"id": "../../outside"}, {"id": "0" * 16, "path": "/outside"}):
            with self.assertRaises(HTTPError):
                self.post("/api/play", data)
        with self.assertRaises(HTTPError):
            self.post("/api/download", {"url": "https://bbb.example.org/presentation/" + MEETING, "output": "/outside"})

    def test_incomplete_download_is_visible_and_not_playable(self):
        from tests.support import FILES
        files = dict(FILES)
        del files["presentation/demo/slide-1.png"]
        with recording_server(files) as (origin, _), patch("bbb_presentation_downloader.player.ensure_player", return_value=self.player):
            self.post("/api/download", {"url": origin + "/presentation/" + MEETING})
            status = self.wait_job()
        self.assertEqual(status["state"], "incomplete")
        self.assertEqual(status["message_key"], "downloadIncomplete")
        self.assertTrue(status["issues"])
        identifier = status["id"]
        with self.assertRaises(HTTPError) as caught:
            self.post("/api/play", {"id": identifier})
        self.assertEqual(json.load(caught.exception)["error_key"], "recordingNotReady")


if __name__ == "__main__":
    unittest.main()
