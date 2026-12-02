from contextlib import contextmanager
from dataclasses import replace
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from bbb_presentation_downloader.errors import ArchiveError
from bbb_presentation_downloader.errors import LimitExceeded
from bbb_presentation_downloader.limits import Budget, STANDARD
from bbb_presentation_downloader.recording import RecordingSource
from bbb_presentation_downloader.transfer import Transfer, write_json
from bbb_presentation_downloader.network import origin_url


@contextmanager
def response_server(status, headers, body):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(dict(self.headers))
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield RecordingSource("http://127.0.0.1:%d/" % server.server_port, "test"), requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class TransferTests(unittest.TestCase):
    def test_write_json_syncs_and_cleans_its_temporary(self):
        path = Path(self.temp.name) / "metadata.json"
        with patch("bbb_presentation_downloader.transfer.os.fsync") as sync:
            write_json(path, {"ok": True})
        self.assertTrue(sync.called)
        self.assertEqual(json.loads(path.read_text()), {"ok": True})
        self.assertEqual(list(path.parent.glob("metadata.json.*.tmp")), [])

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.dest = root / "recording"
        self.dest.mkdir()
        self.work = root / "work"
        self.work.mkdir()
        key = hashlib.sha256(b"clip.webm").hexdigest()
        self.part = self.work / (key + ".part")
        self.state = self.work / (key + ".json")
        self.part.write_bytes(b"0123")
        self.state.write_text(json.dumps({"etag": '"v1"', "total": 10}))

    def get(self, source):
        return Transfer(source, self.dest, self.work, retries=1, approved_origin=origin_url(source.base_url)).get("clip.webm")

    def test_truncated_range_without_content_length_is_rejected(self):
        with response_server(206, {"Content-Range": "bytes 4-9/10"}, b"45") as (source, _):
            with self.assertRaises(ArchiveError):
                self.get(source)
        self.assertFalse((self.dest / "clip.webm").exists())

    def test_valid_range_without_content_length_finishes_the_original(self):
        with response_server(206, {"Content-Range": "bytes 4-9/10"}, b"456789") as (source, requests):
            result = self.get(source)
        self.assertEqual(result.read_bytes(), b"0123456789")
        self.assertEqual(requests[0]["If-Range"], '"v1"')

    def test_changed_etag_on_partial_response_is_rejected(self):
        with response_server(206, {"Content-Range": "bytes 4-9/10", "ETag": '"v2"'}, b"456789") as (source, _):
            with self.assertRaises(ArchiveError):
                self.get(source)

    def test_server_ignoring_range_replaces_partial_file(self):
        with response_server(200, {"Content-Length": "10", "ETag": '"v2"'}, b"abcdefghij") as (source, _):
            result = self.get(source)
        self.assertEqual(result.read_bytes(), b"abcdefghij")

    def test_malformed_state_types_restart_safely(self):
        for state in ([], {"etag": 123}, {"etag": '"v1"', "total": "10"}):
            self.state.write_text(json.dumps(state))
            with response_server(200, {"Content-Length": "10"}, b"abcdefghij") as (source, requests):
                result = self.get(source)
            self.assertEqual(result.read_bytes(), b"abcdefghij")
            self.assertNotIn("Range", requests[0])

    def test_verified_cache_still_obeys_this_operations_file_size_limit(self):
        with response_server(200, {'Content-Length': '10'}, b'abcdefghij') as (source, requests):
            self.get(source)
            requests.clear()
            with Budget(replace(STANDARD, max_media_bytes=9)) as budget, self.assertRaises(LimitExceeded):
                Transfer(source, self.dest, self.work, approved_origin=origin_url(source.base_url), budget=budget).get('clip.webm')
            self.assertEqual(requests, [])

    def test_unknown_length_partial_restarts_without_sending_an_unverifiable_range(self):
        self.state.write_text(json.dumps({'etag': '"v1"', 'total': None}))
        with response_server(200, {'Content-Length': '10', 'ETag': '"v1"'}, b'abcdefghij') as (source, requests):
            self.assertEqual(self.get(source).read_bytes(), b'abcdefghij')
        self.assertNotIn('Range', requests[0])


if __name__ == "__main__":
    unittest.main()
