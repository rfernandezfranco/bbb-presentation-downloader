import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.request import Request, urlopen

from bbb_presentation_downloader.app import create_app_server
from bbb_presentation_downloader.locking import file_lock_beneath
from bbb_presentation_downloader.server import _write_access_file, create_server
from bbb_presentation_downloader.storage import StorageRoot


OUTSIDER = "bbb-iso-outsider"


def _can_switch():
    if not sys.platform.startswith("linux") or not shutil.which("sudo"):
        return False
    return subprocess.run(
        ["sudo", "-n", "-u", OUTSIDER, "--", sys.executable, "-c", "pass"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
    ).returncode == 0


PROBE = r'''
import json
import os
import sys
import urllib.error
import urllib.request

port, access_path, library, lock_path, control_path = sys.argv[1:6]
base = "http://127.0.0.1:" + port

def get(path, value=None):
    headers = {} if value is None else {"X-BBB-Token": value}
    try:
        with urllib.request.urlopen(urllib.request.Request(base + path, headers=headers)) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code

def read(path):
    try:
        with open(path, "rb") as stream:
            stream.read(1)
        return True
    except (OSError, PermissionError):
        return False

def listing(path):
    try:
        os.listdir(path)
        return True
    except (OSError, PermissionError):
        return False

def post(path):
    try:
        request = urllib.request.Request(
            base + path, data=b"{}",
            headers={"Content-Type": "application/json", "Origin": base})
        with urllib.request.urlopen(request) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code

result = {
    "session_no_token": get("/api/session"),
    "session_wrong_token": get("/api/session", "wrong"),
    "status_no_token": get("/api/status"),
    "library_no_token": get("/api/library"),
    "quit_no_token": post("/api/quit"),
    "access_read": read(access_path),
    "library_list": listing(library),
    "lock_open": read(lock_path),
    "control_read": read(control_path),
    "proc_environ": read("/proc/" + sys.argv[6] + "/environ"),
    "proc_fd": listing("/proc/" + sys.argv[6] + "/fd"),
}
print(json.dumps(result))
'''


@unittest.skipUnless(_can_switch(), "requires a passwordless local outsider account")
class NativeIsolationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.root.chmod(0o711)
        self.library = self.root / "library"
        self.server = create_app_server(self.library)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._close)
        self.base = "http://127.0.0.1:%d" % self.server.server_port
        self.token = self.server.state.token

    def _close(self):
        self.server.shutdown()
        self.server.server_close()
        self.server.state.close()
        self.thread.join()

    def probe(self, access_path, lock_path):
        control = self.root / "control"
        control.write_bytes(b"readable")
        control.chmod(0o644)
        result = subprocess.run(
            ["sudo", "-n", "-u", OUTSIDER, "--", sys.executable, "-B", "-c", PROBE,
             str(self.server.server_port), str(access_path), str(self.library),
             str(lock_path), str(control), str(os.getpid())],
            capture_output=True, text=True, timeout=20, check=True,
        )
        return json.loads(result.stdout)

    def test_outsider_cannot_read_tokens_or_use_api_and_playback(self):
        access_dir = self.root / "access"
        access_dir.mkdir(mode=0o700)
        access = _write_access_file(access_dir, self.base + "/#access=" + self.token)
        lock_path = self.library / "owner.lock"
        with StorageRoot(self.library) as storage:
            with file_lock_beneath(storage, "owner.lock"):
                result = self.probe(access, lock_path)
        self.assertEqual(result["session_no_token"], 403)
        self.assertEqual(result["session_wrong_token"], 403)
        self.assertEqual(result["status_no_token"], 403)
        self.assertEqual(result["library_no_token"], 403)
        self.assertEqual(result["quit_no_token"], 403)
        self.assertFalse(result["access_read"])
        self.assertFalse(result["library_list"])
        self.assertFalse(result["lock_open"])
        self.assertTrue(result["control_read"])
        self.assertFalse(result["proc_environ"])
        self.assertFalse(result["proc_fd"])
        self.assertEqual(self.library.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.library.stat().st_uid, os.geteuid())
        self.assertEqual(lock_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(lock_path.stat().st_uid, os.geteuid())
        with urlopen(Request(self.base + "/api/session", headers={"X-BBB-Token": self.token}), timeout=5) as response:
            self.assertEqual(response.status, 200)
        self.assertEqual(access.stat().st_mode & 0o777, 0o600)
        self.assertEqual(access_dir.stat().st_mode & 0o777, 0o700)

    def test_outsider_cannot_use_playback_capability(self):
        (self.root / "clip.webm").write_bytes(b"private")
        (self.root / "index.html").write_text("<html><body>player</body></html>")
        public = {"index.html"}
        server = create_server(self.root, {"clip.webm", "index.html"}, self.root, public)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        base = "http://127.0.0.1:%d" % server.server_port
        script = (
            "import json,sys,urllib.error,urllib.request\n"
            "base=sys.argv[1]\n"
            "def get(path):\n"
            " try:\n"
            "  with urllib.request.urlopen(base+path) as response: return response.status\n"
            " except urllib.error.HTTPError as error: return error.code\n"
            "print(json.dumps({'bootstrap':get('/'),'guessed':get('/' + 'A'*43 + '/clip.webm')}))\n"
        )
        result = subprocess.run(
            ["sudo", "-n", "-u", OUTSIDER, "--", sys.executable, "-B", "-c", script, base],
            capture_output=True, text=True, timeout=20, check=True,
        )
        self.assertEqual(json.loads(result.stdout), {"bootstrap": 200, "guessed": 404})
        with urlopen(base + "/" + server.capability + "/clip.webm", timeout=5) as response:
            self.assertEqual(response.read(), b"private")


if __name__ == "__main__":
    unittest.main()
