import hashlib
import http.client
import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from shutil import copy2, copytree
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Thread, Event
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from bbb_presentation_downloader.app import AppState, _export_stem, create_app_server
from bbb_presentation_downloader.archive import pack
from bbb_presentation_downloader.errors import LimitExceeded
from bbb_presentation_downloader.limits import EXTENDED, Limits
from bbb_presentation_downloader.recording import safe_relative
from tests.support import FILES, MEETING, recording_server


class AppTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.library = Path(self.temp.name) / "downloads"
        self.player = Path(self.temp.name) / "player"
        self.player.mkdir()
        (self.player / "index.html").write_text('<html>Player</html>')
        (self.player / "player.json").write_text(json.dumps({"standalone": True, "revision": "fixture"}))
        self.player_patch = patch('bbb_presentation_downloader.app.ensure_player', return_value=self.player)
        self.player_patch.start()
        self.addCleanup(self.player_patch.stop)
        self.player_hashes_patch = patch('bbb_presentation_downloader.app.player_hashes', return_value={})
        self.player_hashes_patch.start()
        self.addCleanup(self.player_hashes_patch.stop)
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
        with urlopen(Request(self.url + route, headers={'X-BBB-Token': self.server.state.token})) as response:
            return json.load(response)

    def test_all_api_reads_require_launch_secret_and_never_return_it(self):
        for route in ('/api/session', '/api/status', '/api/library'):
            for method in ('GET', 'HEAD'):
                for headers in ({}, {'X-BBB-Token': 'wrong'}, {'X-BBB-Token': '\u00e9'}):
                    with self.subTest(route=route, method=method, headers=headers), self.assertRaises(HTTPError) as caught:
                        urlopen(Request(self.url + route, headers=headers, method=method))
                    self.assertEqual(caught.exception.code, 403)
        self.assertNotIn('token', self.get('/api/session'))
        self.assertNotIn(self.server.state.token, json.dumps(self.get('/api/status')))
        with self.assertRaises(HTTPError):
            urlopen(self.url + '/api/session?token=' + self.server.state.token)

    def test_network_approval_is_explicit_exact_and_not_remembered(self):
        with recording_server() as (origin, seen):
            data = {'url': origin + '/presentation/' + MEETING}
            for approval in (None, 'https://different.example.org'):
                request = data if approval is None else {**data, 'approved_origin': approval, 'approved_reason': 'networkBoth'}
                with self.assertRaises(HTTPError) as caught:
                    self.post('/api/download', request)
                error = json.load(caught.exception)
                self.assertEqual(caught.exception.code, 409)
                if approval is None:
                    self.assertEqual(error['error_key'], 'networkConsentRequired')
                    self.assertEqual(error['error_params'], {'origin': origin, 'reason': 'networkBoth'})
            self.assertEqual(seen, [])
            self.assertEqual(self.server.state.status()['state'], 'idle')
            with patch('bbb_presentation_downloader.player.ensure_player', return_value=self.player):
                self.post('/api/download', {**data, 'approved_origin': origin, 'approved_reason': 'networkBoth'})
                self.assertEqual(self.wait_job()['state'], 'done')
            seen.clear()
            with self.assertRaises(HTTPError):
                self.post('/api/download', data)
            self.assertEqual(seen, [])

    def test_busy_job_does_not_start_additional_dns_work(self):
        self.server.state.job['state'] = 'running'
        with patch('bbb_presentation_downloader.app.NetworkPolicy.prepare', side_effect=AssertionError('DNS must not start')) as prepare:
            with self.assertRaises(HTTPError) as caught:
                self.post('/api/download', {'url': 'https://bbb.example.org/presentation/' + MEETING})
            self.assertEqual(json.load(caught.exception)['error_key'], 'waitForOperation')
            prepare.assert_not_called()

    def test_cancel_requires_capability_and_matching_job_and_waits_for_worker_acknowledgment(self):
        entered, finish = Event(), Event()
        def blocked(*args, **kwargs):
            entered.set()
            finish.wait(3)
            kwargs['budget'].check()
        with recording_server() as (origin, _), patch('bbb_presentation_downloader.app.download', side_effect=blocked):
            job = self.post('/api/download', {'url': origin + '/presentation/' + MEETING,
                            'approved_origin': origin, 'approved_reason': 'networkBoth'})
            self.assertTrue(entered.wait(2))
            try:
                for token, job_id in (('bad', job['job_id']), (None, '0' * 32)):
                    with self.assertRaises(HTTPError):
                        self.post('/api/cancel', {'job_id': job_id}, token=token)
                result = self.post('/api/cancel', {'job_id': job['job_id']})
                self.assertEqual(result['state'], 'running')
                self.assertTrue(result['cancel_requested'])
            finally:
                finish.set()
            self.assertEqual(self.wait_job()['state'], 'cancelled')
            self.assertEqual(self.post('/api/cancel', {'job_id': job['job_id']})['state'], 'cancelled')

    def test_larger_limits_are_typed_explicit_and_apply_to_one_operation_only(self):
        with recording_server() as (origin, _):
            data = {'url': origin + '/presentation/' + MEETING, 'approved_origin': origin, 'approved_reason': 'networkBoth'}
            for value in ('true', 1, None):
                with self.assertRaises(HTTPError) as caught:
                    self.post('/api/download', {**data, 'extended_limits': value})
                self.assertEqual(caught.exception.code, 400)
            with patch('bbb_presentation_downloader.app.download', side_effect=LimitExceeded('bytes')) as fetch:
                self.post('/api/download', data)
                status = self.wait_job()
                self.assertTrue(status['can_extend'])
                self.assertEqual(status['message_key'], 'limitBytes')
                self.post('/api/download', {**data, 'extended_limits': True})
                status = self.wait_job()
                self.assertFalse(status['can_extend'])
                self.assertEqual(fetch.call_args.kwargs['budget'].limits, EXTENDED)
                self.post('/api/download', data)
                self.assertTrue(self.wait_job()['can_extend'])

    def import_zip(self, identifier, data_only=False):
        source = self.library / ("Recording-" + identifier)
        if data_only:
            identifier = self.data_only_fixture(identifier)
            source = self.library / ("Recording-" + identifier)
        target = Path(self.temp.name) / ("import-" + identifier + ".zip")
        pack(source, target)
        return target.read_bytes()

    def post_import(self, body, **headers):
        request_headers = {"Content-Type": "application/zip", "Origin": self.url,
                           "X-BBB-Token": self.server.state.token}
        request_headers.update(headers)
        try:
            with urlopen(Request(self.url + "/api/import", data=body, headers=request_headers)) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            return error.code, json.load(error)

    def post_folder(self, path, **headers):
        request_headers = {"Content-Type": "application/json", "Origin": self.url,
                           "X-BBB-Token": self.server.state.token}
        request_headers.update(headers)
        try:
            with urlopen(Request(self.url + "/api/import-folder", data=json.dumps({"path": path}).encode(),
                                 headers=request_headers)) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            return error.code, json.load(error)

    def test_gui_imports_extracted_folder_without_deleting_same_named_library_entry(self):
        identifier = self.download_fixture()
        source = self.library / ("Recording-" + identifier)
        extracted = Path(self.temp.name) / "extracted"
        copytree(source, extracted)
        guard = self.library / "extracted"
        guard.write_text("keep")
        code, result = self.post_folder(str(extracted))
        self.assertEqual(code, 202, result)
        status = self.wait_job()
        self.assertEqual(status["state"], "done", status)
        self.assertEqual(status["message_key"], "importComplete")
        self.assertTrue(guard.exists())
        self.assertEqual(guard.read_text(), "keep")
        self.assertTrue((self.library / ("Recording-" + status["id"])).is_dir())

    def test_gui_folder_import_rejects_relative_missing_inside_library_and_bad_framing(self):
        for path in ("relative/folder", str(self.library / "missing")):
            code, result = self.post_folder(path)
            self.assertEqual(code, 409, result)
            self.assertEqual(result["error_key"], "invalidFolderPath")
        inside = self.library / "inside"
        inside.mkdir()
        code, result = self.post_folder(str(inside))
        self.assertEqual(code, 409, result)
        code, result = self.post_folder(str(self.library), **{"Content-Type": "text/plain"})
        self.assertEqual(code, 400, result)
        code, result = self.post_folder(str(Path(self.temp.name) / ("a" * 300)))
        self.assertEqual(code, 409, result)
        if os.name == "posix":
            link = Path(self.temp.name) / "folder-link"
            link.symlink_to(inside, target_is_directory=True)
            code, result = self.post_folder(str(link))
            self.assertEqual(code, 409, result)

    def test_gui_imports_v1_and_v2_zips_as_data_only_recordings(self):
        v1 = self.import_zip(self.download_fixture())
        code, result = self.post_import(v1)
        self.assertEqual(code, 202, result)
        status = self.wait_job()
        self.assertEqual(status["state"], "done", status)
        self.assertEqual(status["message_key"], "importComplete")
        self.assertIn(status["id"], [item["id"] for item in self.get("/api/library")["recordings"]])
        self.assertFalse(list(self.library.glob(".import-upload-*")))
        self.assertFalse((self.library / ("Recording-" + status["id"]) / "play.py").exists())
        self.assertTrue(next(item for item in self.get("/api/library")["recordings"]
                             if item["id"] == status["id"])["data_only"])

        v2 = self.import_zip(self.download_fixture(), data_only=True)
        code, result = self.post_import(v2)
        self.assertEqual(code, 202, result)
        status = self.wait_job()
        self.assertEqual(status["state"], "done", status)
        self.assertFalse(list(self.library.glob(".import-upload-*")))

    def test_gui_import_rejects_auth_framing_and_size_before_reading(self):
        body = self.import_zip(self.download_fixture())
        for headers in ({"X-BBB-Token": "wrong"}, {"Origin": "https://foreign.example.org"},
                        {"Content-Type": "application/json"}, {"Transfer-Encoding": "chunked"},
                        {"Content-Encoding": "gzip"}):
            code, result = self.post_import(body, **headers)
            self.assertEqual(code, 403 if "X-BBB-Token" in headers or "Origin" in headers else 400, result)
        code, result = self.post_import(body, **{"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(code, 403, result)
        self.server.state.import_limits = Limits(max_bytes=10)
        code, result = self.post_import(b"x" * 11)
        self.assertEqual(code, 413, result)
        self.assertEqual(result["error_key"], "uploadTooLarge")
        self.assertFalse(list(self.library.glob(".import-upload-*")))

    def test_gui_import_cancel_interrupts_a_streaming_upload_and_cleans_temp(self):
        body = self.import_zip(self.download_fixture())
        before = len(list(self.library.glob("Recording-*")))
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        try:
            connection.putrequest("POST", "/api/import", skip_host=True)
            connection.putheader("Host", self.url.split("//", 1)[1])
            connection.putheader("Origin", self.url)
            connection.putheader("X-BBB-Token", self.server.state.token)
            connection.putheader("Content-Type", "application/zip")
            connection.putheader("Content-Length", str(len(body) + 1000))
            connection.endheaders()
            connection.send(body[:100])
            self.assertTrue(self.wait_until(
                lambda: any(self.library.glob(".import-upload-*")), timeout=2))
            temp = next(self.library.glob(".import-upload-*"))
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(temp.stat().st_mode), 0o600)
            status = self.get("/api/status")
            self.assertEqual(status["state"], "running")
            self.post("/api/cancel", {"job_id": status["job_id"]})
            self.assertEqual(self.wait_job()["state"], "cancelled")
        finally:
            connection.close()
        self.assertFalse(list(self.library.glob(".import-upload-*")))
        self.assertEqual(len(list(self.library.glob("Recording-*"))), before)

    def test_gui_import_upload_deadline_stops_a_trickling_client(self):
        self.server.state.import_upload_seconds = 0.2
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        try:
            connection.putrequest("POST", "/api/import", skip_host=True)
            connection.putheader("Host", self.url.split("//", 1)[1])
            connection.putheader("Origin", self.url)
            connection.putheader("X-BBB-Token", self.server.state.token)
            connection.putheader("Content-Type", "application/zip")
            connection.putheader("Content-Length", "100000")
            connection.endheaders()
            connection.send(b"P")
            self.assertTrue(self.wait_until(
                lambda: self.get("/api/status")["state"] != "running", timeout=2))
        finally:
            connection.close()
        self.assertFalse(list(self.library.glob(".import-upload-*")))

    def test_gui_import_failure_and_cancel_leave_no_partial_recording(self):
        body = self.import_zip(self.download_fixture())
        code, result = self.post_import(body[:-100])
        self.assertEqual(code, 202, result)
        self.assertEqual(self.wait_job()["state"], "error")
        self.assertFalse(list(self.library.glob(".import-upload-*")))

        self.server.state.import_limits = Limits(max_bytes=10_000_000)
        code, result = self.post_import(body)
        self.assertEqual(code, 202, result)
        self.post("/api/cancel", {"job_id": result["job_id"]})
        self.assertIn(self.wait_job()["state"], ("cancelled", "done"))

    def test_authenticated_cross_site_reads_and_malformed_framing_are_rejected(self):
        for route in ('/api/session', '/api/status', '/api/library'):
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(self.url + route, headers={'X-BBB-Token': self.server.state.token,
                                                         'Sec-Fetch-Site': 'cross-site'}))
            self.assertEqual(caught.exception.code, 403)
        with self.assertRaises(HTTPError) as caught:
            urlopen(Request(self.url + '/api/quit', data=b'{}', headers={
                'X-BBB-Token': self.server.state.token, 'Origin': self.url,
                'Content-Type': 'application/json', 'Transfer-Encoding': 'chunked'}))
        self.assertEqual(caught.exception.code, 400)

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

    def wait_until(self, predicate, timeout=2):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if predicate():
                return True
            time.sleep(0.01)
        return False

    def wait_for_verification_waiter(self, identifier):
        return self.wait_until(
            lambda: (getattr(self.server.state.verifications.get(identifier), 'waiters', 0) > 0))

    def download_fixture(self, files=None):
        with recording_server(files) as (origin, _), patch("bbb_presentation_downloader.player.ensure_player", return_value=self.player):
            self.post("/api/download", {"url": origin + "/presentation/" + MEETING, 'approved_origin': origin, 'approved_reason': 'networkBoth'})
            status = self.wait_job()
        self.assertEqual(status["state"], "done", status)
        return status["id"]

    def data_only_fixture(self, identifier, contract='bbb-playback-data-v1', suffix='1'):
        source = self.library / ('Recording-' + identifier)
        manifest = json.loads((source / 'manifest.json').read_text())
        target_id = 'e' * 15 + suffix
        target = self.library / ('Recording-' + target_id)
        entries = [entry for entry in manifest['files'] if entry['kind'] == 'recording']
        for entry in entries:
            relative = entry['path'][len('recording/'):]
            destination = target / entry['path']
            destination.parent.mkdir(parents=True, exist_ok=True)
            copy2(source / entry['path'], destination)
        manifest.update(schema_version=2, recording_id=target_id, exporter_version='test-1',
                        data_contract=contract, files=entries)
        manifest.pop('player', None)
        (target / 'manifest.json').write_text(json.dumps(manifest))
        return target_id

    def dated_fixture(self, title="Example"):
        from xml.sax.saxutils import escape
        files = dict(FILES)
        files["metadata.xml"] = (
            '<recording><meta><meetingName>' + escape(title) + '</meetingName></meta>'
            '<start_time>1668511841427</start_time><end_time>1668519873033</end_time>'
            '<playback><duration>6797617</duration></playback></recording>'
        ).encode()
        return files

    def test_library_exposes_conference_start_and_playback_duration_from_existing_metadata(self):
        self.download_fixture(self.dated_fixture())
        item = self.get("/api/library")["recordings"][0]
        self.assertEqual(item["started_at"], "2022-11-15T11:30:41.427+00:00")
        self.assertEqual(item["duration_ms"], 6797617)
        self.assertNotEqual(item["started_at"], item["created_at"])
        self.assertNotEqual(item["duration_ms"], 1668519873033 - 1668511841427)

    def test_missing_or_invalid_timing_does_not_hide_recordings_or_invent_values(self):
        identifier = self.download_fixture()
        metadata = self.library / ("Recording-" + identifier) / "recording/metadata.xml"
        for start, duration, expected_start, expected_duration in (
            ("", "", None, None), ("invalid", "NaN", None, None),
            ("-1", "-1", None, None), ("1e12", "1e5", None, None),
            ("9" * 4000, "9" * 4000, None, None),
            ("253402300800000", "invalid", None, None),
            ("0", "0", "1970-01-01T00:00:00.000+00:00", 0),
            ("1668511841427", "", "2022-11-15T11:30:41.427+00:00", None),
            ("", "1000", None, 1000),
        ):
            with self.subTest(start=start[:30], duration=duration[:30]):
                metadata.write_text('<recording><start_time>' + start + '</start_time>'
                                    '<end_time>1668519873033</end_time><playback><duration>'
                                    + duration + '</duration></playback></recording>')
                items = self.get("/api/library")["recordings"]
                self.assertEqual(len(items), 1)
                self.assertEqual(items[0]["started_at"], expected_start)
                self.assertEqual(items[0]["duration_ms"], expected_duration)

    def test_zip_names_include_safe_room_and_local_conference_time_without_overwriting(self):
        identifier = self.download_fixture(self.dated_fixture("Sala / A: Matemáticas"))
        stamp = datetime.fromtimestamp(1668511841.427, timezone.utc).astimezone().strftime("%Y-%m-%d_%H-%M-%S%z")
        for suffix in ("", " (2)"):
            self.post("/api/export", {"id": identifier})
            status = self.wait_job()
            self.assertEqual(status["state"], "done", status)
            target = Path(status["path"])
            self.assertEqual(target.parent, self.library)
            self.assertEqual(target.name, "Sala _ A_ Matemáticas - " + stamp + suffix + ".zip")
            self.assertTrue(target.is_file())

    def test_zip_without_conference_date_keeps_room_name_and_marks_date_unavailable(self):
        files = dict(FILES)
        files["metadata.xml"] = b'<recording><meta><meetingName>CON</meetingName></meta></recording>'
        identifier = self.download_fixture(files)
        self.post("/api/export", {"id": identifier})
        status = self.wait_job()
        self.assertEqual(status["state"], "done", status)
        self.assertEqual(Path(status["path"]).name, "CON - date-unavailable.zip")

    def test_zip_names_handle_reserved_names_encoded_paths_and_long_unicode_titles(self):
        for title in ("CON.txt", "LPT1.room", "../%2e%2e/%2F", "Ａ／Ｂ", "Sala\u202e.exe\x00", "📚" * 256, "... "):
            with self.subTest(title=title[:30]):
                name = _export_stem({"title": title, "started_at": None}) + ".zip"
                self.assertEqual(safe_relative(name), name)
                self.assertEqual(Path(name).name, name)
                self.assertLess(len(name.encode("utf-8")), 255)
                self.assertNotIn("\u202e", name)

    def test_startup_cleans_orphan_upload_temporaries(self):
        orphan = self.library / (".import-upload-" + "a" * 16 + ".zip")
        orphan.write_bytes(b"orphan")
        os.utime(orphan, (0, 0))
        recent = self.library / (".import-upload-" + "b" * 16 + ".zip")
        recent.write_bytes(b"recent")
        near = self.library / (".import-upload-" + "c" * 15 + ".zip")
        near.write_bytes(b"near")
        os.utime(near, (0, 0))
        state = AppState(self.library)
        state.close()
        self.assertFalse(orphan.exists())
        self.assertTrue(recent.exists())
        self.assertTrue(near.exists())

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
        self.assertNotEqual(playback["url"].split("#")[0].rstrip("/"), self.url)
        with urlopen(playback["url"]) as response:
            self.assertIn(b"Player", response.read())
        playback_base = playback["url"].split("#", 1)[0]
        with self.assertRaises(HTTPError):
            urlopen(playback_base + "api/session")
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

    def test_v1_embedded_player_is_ignored(self):
        identifier = self.download_fixture()
        folder = self.library / ('Recording-' + identifier)
        malicious = b'<html>MALICIOUS EMBEDDED PLAYER</html>'
        (folder / 'recording/index.html').write_bytes(malicious)
        manifest = json.loads((folder / 'manifest.json').read_text())
        for entry in manifest['files']:
            if entry['path'] == 'recording/index.html':
                entry['size'] = len(malicious)
                entry['sha256'] = hashlib.sha256(malicious).hexdigest()
        (folder / 'manifest.json').write_text(json.dumps(manifest))
        playback = self.post('/api/play', {'id': identifier})
        base, capability = playback['url'].split('#access=', 1)
        with urlopen(base) as response:
            body = response.read()
            self.assertIn(b'Player', body)
            self.assertNotIn(b'MALICIOUS', body)
        with self.assertRaises(HTTPError) as caught:
            urlopen(base + capability + '/index.html')
        self.assertEqual(caught.exception.code, 404)

    def test_v2_data_only_playback_and_unsupported_contract(self):
        identifier = self.download_fixture()
        identifier = self.data_only_fixture(identifier)
        (self.library / ('Recording-' + identifier) / 'recording/index.html').write_text(
            '<html>MALICIOUS EMBEDDED PLAYER</html>')
        playback = self.post('/api/play', {'id': identifier})
        base, capability = playback['url'].split('#access=', 1)
        with urlopen(base) as response:
            body = response.read()
            self.assertIn(b'Player', body)
            self.assertNotIn(b'MALICIOUS', body)
        with urlopen(base + capability + '/metadata.xml') as response:
            self.assertIn(b'<recording>', response.read())
        self.assertTrue(next(item for item in self.get('/api/library')['recordings'] if item['id'] == identifier)['data_only'])
        with self.assertRaises(HTTPError) as caught:
            self.post('/api/export', {'id': identifier})
        self.assertEqual(caught.exception.code, 409)
        self.assertEqual(json.load(caught.exception)['error_key'], 'dataOnlyExport')
        unsupported = self.data_only_fixture(self.download_fixture(), contract='unsupported', suffix='2')
        with self.assertRaises(HTTPError) as caught:
            self.post('/api/play', {'id': unsupported})
        self.assertEqual(caught.exception.code, 409)
        self.assertEqual(json.load(caught.exception)['error_key'], 'unsupportedContract')

    def test_modified_selected_data_is_rejected(self):
        identifier = self.download_fixture()
        (self.library / ('Recording-' + identifier) / 'recording/metadata.xml').write_text('modified')
        with self.assertRaises(HTTPError) as caught:
            self.post('/api/play', {'id': identifier})
        self.assertEqual(caught.exception.code, 409)
        self.assertEqual(json.load(caught.exception)['error_key'], 'recordingNotReady')

    def test_playback_capability_is_distinct_and_required(self):
        identifier = self.download_fixture()
        playback = self.post('/api/play', {'id': identifier})
        self.assertRegex(playback['url'], r'^http://127\.0\.0\.1:\d+/#access=[A-Za-z0-9_-]{43}$')
        base, capability = playback['url'].split('#access=', 1)
        self.assertNotEqual(capability, self.server.state.token)
        with self.assertRaises(HTTPError) as caught:
            urlopen(base + 'metadata.xml')
        self.assertEqual(caught.exception.code, 404)
        with urlopen(base + capability + '/metadata.xml') as response:
            self.assertIn(b'<recording>', response.read())
        with self.assertRaises(HTTPError) as caught:
            urlopen(base + 'api/session')
        self.assertEqual(caught.exception.code, 404)
        with urlopen(base) as response:
            body = response.read()
            self.assertIn(b'/__bbb_bootstrap.js', body)
            self.assertNotIn(capability.encode(), body)
        with urlopen(base + '__bbb_bootstrap.js') as response:
            body = response.read()
            self.assertIn(b'sessionStorage', body)
            self.assertNotIn(capability.encode(), body)

    def test_playback_serves_only_selected_recording_data(self):
        files = dict(FILES)
        files["notes.html"] = b'<html><body><img src="presentation/private.txt"><img src="offline-assets/private.txt"></body></html>'
        files["presentation/private.txt"] = b"private recording data"
        files["offline-assets/private.txt"] = b"private player-like data"
        identifier = self.download_fixture(files)
        playback = self.post('/api/play', {'id': identifier})
        base, capability = playback['url'].split('#access=', 1)
        for name in ('presentation/private.txt', 'offline-assets/private.txt'):
            with self.subTest(name=name), self.assertRaises(HTTPError) as caught:
                urlopen(base + name)
            self.assertEqual(caught.exception.code, 404)
        with urlopen(base + capability + '/presentation/private.txt') as response:
            self.assertEqual(response.read(), b"private recording data")
        with self.assertRaises(HTTPError) as caught:
            urlopen(base + capability + '/offline-assets/private.txt')
        self.assertEqual(caught.exception.code, 404)

    def test_playback_limit_is_bounded(self):
        identifier = self.download_fixture()
        second_identifier = 'd' * 16
        copytree(self.library / ('Recording-' + identifier), self.library / ('Recording-' + second_identifier))
        self.assertEqual(self.server.state.playback_limit, 4)
        self.server.state.playback_limit = 1
        first = self.post('/api/play', {'id': identifier})
        with self.assertRaises(HTTPError) as caught:
            self.post('/api/play', {'id': second_identifier})
        self.assertEqual(caught.exception.code, 503)
        self.assertEqual(caught.exception.headers['Retry-After'], '1')
        self.assertEqual(json.load(caught.exception)['error_key'], 'playbackLimit')
        self.assertEqual(self.post('/api/play', {'id': identifier}), first)

    def test_idle_playback_is_recreated(self):
        identifier = self.download_fixture()
        self.server.state.playback_idle_timeout = 0.3
        first = self.post('/api/play', {'id': identifier})
        server = self.server.state.playbacks[identifier][0]
        self.assertTrue(self.wait_until(lambda: server.closed, timeout=3))
        second = self.post('/api/play', {'id': identifier})
        self.assertNotEqual(first['url'], second['url'])

    def test_playback_capabilities_are_distinct_per_server(self):
        identifier = self.download_fixture()
        second_identifier = 'c' * 16
        copytree(self.library / ('Recording-' + identifier), self.library / ('Recording-' + second_identifier))
        first = self.post('/api/play', {'id': identifier})
        second = self.post('/api/play', {'id': second_identifier})
        first_cap = first['url'].split('#access=', 1)[1]
        second_cap = second['url'].split('#access=', 1)[1]
        self.assertNotEqual(first_cap, second_cap)
        self.assertNotEqual(first_cap, self.server.state.token)
        self.assertNotEqual(second_cap, self.server.state.token)
        self.assertEqual(self.post('/api/play', {'id': identifier}), first)

    def test_playback_passes_verified_player_hashes_to_the_server(self):
        identifier = self.download_fixture()
        index = (self.player / "index.html").read_bytes()
        hashes = {"index.html": (len(index), hashlib.sha256(index).hexdigest())}
        with patch('bbb_presentation_downloader.app.player_hashes', return_value=hashes):
            self.post('/api/play', {'id': identifier})
        server = self.server.state.playbacks[identifier][0]
        self.assertEqual(server.player_hashes, hashes)

    def test_playback_reuses_a_verified_server_without_rehashing(self):
        identifier = self.download_fixture()
        with patch('bbb_presentation_downloader.app.verify_playback_data', return_value=[]) as hashed:
            first = self.post('/api/play', {'id': identifier})
            second = self.post('/api/play', {'id': identifier})
        self.assertEqual(first['url'], second['url'])
        self.assertEqual(hashed.call_count, 1)

    def test_concurrent_playback_verification_is_single_flight(self):
        identifier = self.download_fixture()
        entered, release = Event(), Event()
        calls = []

        def blocked(folder, manifest, snapshots=None):
            calls.append(folder)
            entered.set()
            release.wait(5)
            return []

        with patch('bbb_presentation_downloader.app.verify_playback_data', side_effect=blocked):
            results, errors = [], []

            def play():
                try:
                    results.append(self.post('/api/play', {'id': identifier}))
                except BaseException as error:
                    errors.append(error)

            first = Thread(target=play, daemon=True)
            first.start()
            self.assertTrue(entered.wait(2))
            second = Thread(target=play, daemon=True)
            second.start()
            try:
                self.assertTrue(self.wait_until(lambda: self.server.active_connections >= 2))
                self.assertTrue(self.wait_for_verification_waiter(identifier))
                self.assertEqual(self.get('/api/status')['state'], 'done')
                self.assertEqual(len(calls), 1)
            finally:
                release.set()
            first.join(3)
            second.join(3)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]['url'], results[1]['url'])
        self.assertEqual(len(calls), 1)

    def test_playback_verification_slots_reject_excess_work(self):
        identifier = self.download_fixture()
        second_identifier = 'b' * 16
        copytree(self.library / ('Recording-' + identifier), self.library / ('Recording-' + second_identifier))
        entered, release = Event(), Event()
        calls = []

        def blocked(folder, manifest, snapshots=None):
            calls.append(folder)
            entered.set()
            release.wait(5)
            return []

        self.server.state.verification_slots = BoundedSemaphore(1)
        self.server.state.verification_acquire = 0.1
        with patch('bbb_presentation_downloader.app.verify_playback_data', side_effect=blocked):
            results, errors = [], []

            def play(recording_id):
                try:
                    results.append(self.post('/api/play', {'id': recording_id}))
                except HTTPError as error:
                    errors.append(error)

            first = Thread(target=play, args=(identifier,), daemon=True)
            first.start()
            self.assertTrue(entered.wait(2))
            second = Thread(target=play, args=(second_identifier,), daemon=True)
            second.start()
            second.join(2)
            try:
                self.assertEqual(len(calls), 1)
                self.assertEqual(len(errors), 1)
                self.assertEqual(errors[0].code, 503)
                self.assertEqual(errors[0].headers.get('Retry-After'), '1')
                self.assertEqual(json.load(errors[0])['error_key'], 'playbackBusy')
            finally:
                release.set()
            first.join(3)
            second.join(3)
        self.assertEqual(len(results), 1)

    def test_playback_waiter_timeout_returns_busy(self):
        identifier = self.download_fixture()
        entered, release = Event(), Event()
        calls = []

        def blocked(folder, manifest, snapshots=None):
            calls.append(folder)
            entered.set()
            release.wait(5)
            return []

        self.server.state.verification_wait = 0.1
        with patch('bbb_presentation_downloader.app.verify_playback_data', side_effect=blocked):
            errors = []

            def play():
                try:
                    self.post('/api/play', {'id': identifier})
                except HTTPError as error:
                    errors.append(error)

            first = Thread(target=play, daemon=True)
            first.start()
            self.assertTrue(entered.wait(2))
            second = Thread(target=play, daemon=True)
            second.start()
            second.join(2)
            try:
                self.assertFalse(second.is_alive())
                self.assertEqual(len(calls), 1)
                self.assertEqual(len(errors), 1)
                self.assertEqual(errors[0].code, 503)
                self.assertEqual(json.load(errors[0])['error_key'], 'playbackBusy')
            finally:
                release.set()
            first.join(3)

    def test_playback_verification_error_reaches_waiters(self):
        identifier = self.download_fixture()
        entered, release = Event(), Event()
        calls = []

        def failing(folder, manifest, snapshots=None):
            calls.append(folder)
            entered.set()
            release.wait(5)
            return ['modified']

        with patch('bbb_presentation_downloader.app.verify_playback_data', side_effect=failing):
            results, errors = [], []

            def play():
                try:
                    results.append(self.post('/api/play', {'id': identifier}))
                except HTTPError as error:
                    errors.append(error)

            first = Thread(target=play, daemon=True)
            first.start()
            self.assertTrue(entered.wait(2))
            second = Thread(target=play, daemon=True)
            second.start()
            self.assertTrue(self.wait_for_verification_waiter(identifier))
            release.set()
            first.join(3)
            second.join(3)
        self.assertEqual(len(calls), 1)
        self.assertEqual(results, [])
        self.assertEqual(len(errors), 2)
        for error in errors:
            self.assertEqual(error.code, 409)
            self.assertEqual(json.load(error)['error_key'], 'recordingNotReady')

    def test_incomplete_download_is_visible_and_not_playable(self):
        from tests.support import FILES
        files = dict(FILES)
        del files["presentation/demo/slide-1.png"]
        with recording_server(files) as (origin, _), patch("bbb_presentation_downloader.player.ensure_player", return_value=self.player):
            self.post("/api/download", {"url": origin + "/presentation/" + MEETING, 'approved_origin': origin, 'approved_reason': 'networkBoth'})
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
