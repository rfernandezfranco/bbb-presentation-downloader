from contextlib import redirect_stdout
import io
import json
import os
import re
from html import unescape
from pathlib import Path
from queue import Queue
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

from bbb_presentation_downloader.archive import verify
from tests.support import MEETING, recording_server
from tools.package_app import package


class DistributionTests(unittest.TestCase):
    def test_packaged_app_runs_outside_repo_without_build_tools_and_exports_a_portable_archive(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            with redirect_stdout(io.StringIO()):
                package(root / "distribution")
            application = root / "distribution/BBB-Presentation-Downloader.pyz"
            env = os.environ.copy()
            env.update(PATH="", BBB_PLAYER_CACHE=str(root / "cache"))
            process = subprocess.Popen([sys.executable, "-B", str(application), "--no-browser", "--library-dir", str(root / "saved")],
                                       cwd=str(root), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                lines = Queue()
                Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True).start()
                line = lines.get(timeout=15)
                self.assertIn("http://127.0.0.1:", line)
                origin = line.strip().split(" ")[-1].rstrip("/")
                access_line = process.stdout.readline().strip()
                self.assertTrue(access_line.startswith('Local access file: '))
                access_file = Path(access_line[len('Local access file: '):])
                access_url = unescape(re.search(r'href="([^"]+)"', access_file.read_text()).group(1))
                token = urlsplit(access_url).fragment.removeprefix('access=')
                with urlopen(Request(origin + "/api/session", headers={'X-BBB-Token': token})) as response:
                    self.assertNotIn('token', json.load(response))

                def post(route, value):
                    request = Request(origin + route, data=json.dumps(value).encode(), headers={
                        "Origin": origin, "Content-Type": "application/json", "X-BBB-Token": token})
                    with urlopen(request, timeout=30) as response:
                        return json.load(response)

                def wait_job():
                    end = time.monotonic() + 40
                    while time.monotonic() < end:
                        with urlopen(Request(origin + "/api/status", headers={'X-BBB-Token': token})) as response:
                            status = json.load(response)
                        if status["state"] != "running":
                            return status
                        time.sleep(0.1)
                    self.fail("Packaged download did not finish")

                with recording_server() as (source, _):
                    post("/api/download", {"url": source + "/presentation/" + MEETING, 'approved_origin': source, 'approved_reason': 'networkBoth'})
                    status = wait_job()
                self.assertEqual(status["state"], "done", status)
                folder = root / "saved" / ("Recording-" + status["id"])
                self.assertEqual(verify(folder), [])
                self.assertTrue((folder / "runtime/bbb_presentation_downloader/locking.py").is_file())
                self.assertTrue((folder / "Play.command").is_file())
                playback = post("/api/play", {"id": status["id"]})
                with urlopen(playback["url"]) as response:
                    self.assertEqual(response.status, 200)
                post("/api/export", {"id": status["id"]})
                exported = wait_job()
                self.assertEqual(exported["state"], "done", exported)
                self.assertTrue(Path(exported["path"]).is_file())
                post("/api/quit", {})
                self.assertEqual(process.wait(timeout=10), 0)
            finally:
                if process.poll() is None:
                    process.terminate()
                process.communicate(timeout=15)


if __name__ == "__main__":
    unittest.main()
