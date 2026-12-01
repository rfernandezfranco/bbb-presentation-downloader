from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
from socketserver import BaseRequestHandler, ThreadingTCPServer
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Event, Lock, Thread
import time
import unittest
from unittest.mock import patch

from bbb_presentation_downloader.errors import LimitExceeded, OperationCancelled
from bbb_presentation_downloader.limits import Budget, STANDARD
from bbb_presentation_downloader.network import NetworkPolicy
from bbb_presentation_downloader.recording import RecordingSource
from bbb_presentation_downloader.transfer import Transfer


class NetworkBudgetTests(unittest.TestCase):
    def test_stranded_dns_is_bounded_and_deadlines_return_without_waiting_for_os_resolver(self):
        finish, lock = Event(), Lock()
        active = 0
        maximum = 0
        def blocked(*args, **kwargs):
            nonlocal active, maximum
            with lock:
                active += 1
                maximum = max(maximum, active)
            finish.wait(3)
            with lock:
                active -= 1
            raise socket.gaierror('fixture')
        def prepare(_):
            with Budget(replace(STANDARD, max_seconds=0.15)) as budget:
                with self.assertRaises(LimitExceeded):
                    NetworkPolicy.prepare('https://bbb.test', control=budget)
        started = time.monotonic()
        try:
            with patch('bbb_presentation_downloader.network.DNS_SLOTS', BoundedSemaphore(4)), patch('socket.getaddrinfo', blocked):
                with ThreadPoolExecutor(max_workers=8) as workers:
                    list(workers.map(prepare, range(8)))
            self.assertLess(time.monotonic() - started, 1.5)
            self.assertLessEqual(maximum, 4)
        finally:
            finish.set()

    def stalled_transfer(self, mode, deadline=False):
        entered, finish = Event(), Event()
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if mode == 'body':
                    self.send_response(200)
                    self.send_header('ETag', '"fixture"')
                    self.end_headers()
                    self.wfile.write(b'123')
                    self.wfile.flush()
                entered.set()
                finish.wait(3)
            def log_message(self, *args):
                pass
        class TLSStall(BaseRequestHandler):
            def handle(self):
                self.request.recv(4096)
                entered.set()
                finish.wait(3)
        server = (ThreadingTCPServer(('127.0.0.1', 0), TLSStall) if mode == 'tls'
                  else ThreadingHTTPServer(('127.0.0.1', 0), Handler))
        server.daemon_threads = True
        server_thread = Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        scheme = 'https' if mode == 'tls' else 'http'
        origin = scheme + '://127.0.0.1:%d' % server.server_address[1]
        result = []
        try:
            with TemporaryDirectory() as temp, Budget(replace(STANDARD, max_seconds=0.3) if deadline else STANDARD) as budget:
                root = Path(temp)
                dest, work = root / 'recording', root / 'work'
                dest.mkdir()
                work.mkdir()
                policy = NetworkPolicy.prepare(origin, origin, control=budget)
                transfer = Transfer(RecordingSource(origin + '/', 'test'), dest, work, network_policy=policy, budget=budget)
                def run():
                    try:
                        transfer.get('clip.webm')
                    except BaseException as error:
                        result.append(error)
                worker = Thread(target=run, daemon=True)
                # A socket handle is not a CRT file descriptor on Windows.
                # Exercise the real portable socket duplication path instead.
                no_file_dup = patch('os.dup', side_effect=AssertionError('Use portable socket.dup'))
                no_file_dup.start()
                self.addCleanup(no_file_dup.stop)
                worker.start()
                self.assertTrue(entered.wait(2))
                if mode == 'body':
                    end = time.monotonic() + 0.15
                    while time.monotonic() < end and not any(p.stat().st_size for p in work.glob('*.part')):
                        time.sleep(0.005)
                started = time.monotonic()
                if not deadline:
                    budget.cancel()
                worker.join(timeout=1.5)
                self.assertFalse(worker.is_alive(), 'Cancellation must interrupt the blocked network operation')
                self.assertLess(time.monotonic() - started, 1.5)
                self.assertEqual(len(result), 1, result)
                self.assertIsInstance(result[0], LimitExceeded if deadline else OperationCancelled)
                if mode == 'body':
                    self.assertEqual(next(work.glob('*.part')).read_bytes(), b'123')
                    self.assertTrue(list(work.glob('*.json')))
        finally:
            finish.set()
            server.shutdown()
            server.server_close()
            server_thread.join()

    def test_cancel_interrupts_header_body_and_tls_handshake_without_losing_partial_data(self):
        for mode in ('headers', 'body', 'tls'):
            with self.subTest(mode=mode):
                self.stalled_transfer(mode)

    def test_absolute_deadline_interrupts_trickling_body(self):
        self.stalled_transfer('body', deadline=True)
