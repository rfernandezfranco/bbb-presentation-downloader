from http.client import RemoteDisconnected
import io
import socket
from contextlib import redirect_stderr
from threading import Event, Thread
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from bbb_presentation_downloader.http_service import LocalHTTPServer, LocalRequestHandler


def wait_until(predicate, timeout=2):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


class Handler(LocalRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Length', '2')
        self.end_headers()
        self.wfile.write(b'ok')

    def log_message(self, *args):
        pass

    def do_POST(self):
        try:
            self.read_body(100)
        except ValueError:
            self.close_connection = True


class HTTPServiceTests(unittest.TestCase):
    def test_body_deadline_stops_a_client_that_keeps_sending_small_blocks(self):
        server = LocalHTTPServer(('127.0.0.1', 0), Handler, request_timeout=0.25, max_connections=1)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with socket.create_connection(server.server_address) as slow:
                slow.settimeout(1)
                slow.sendall(b'POST / HTTP/1.1\r\nHost: localhost\r\nContent-Length: 100\r\n\r\n')
                started = time.monotonic()
                # Each block is faster than the inactivity timeout; the absolute
                # body deadline must still close this connection.
                for _ in range(20):
                    try:
                        slow.sendall(b'x')
                    except OSError:
                        break
                    time.sleep(0.05)
                self.assertEqual(slow.recv(1024), b'')
                self.assertLess(time.monotonic() - started, 0.8)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_incomplete_headers_expire_and_capacity_is_recovered(self):
        server = LocalHTTPServer(('127.0.0.1', 0), Handler, request_timeout=0.25, max_connections=1)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with socket.create_connection(server.server_address) as slow:
                slow.settimeout(2)
                slow.sendall(b'GET / HTTP/1.1\r\nHost: localhost\r\n')
                self.assertEqual(slow.recv(1024), b'')
            end = time.monotonic() + 1
            while server.active_connections and time.monotonic() < end:
                time.sleep(0.01)
            self.assertEqual(server.active_connections, 0)
            with urlopen('http://127.0.0.1:%d/' % server.server_port, timeout=2) as response:
                self.assertEqual(response.read(), b'ok')
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_excess_connections_are_closed_without_creating_workers(self):
        server = LocalHTTPServer(('127.0.0.1', 0), Handler, request_timeout=2, max_connections=1)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with socket.create_connection(server.server_address) as slow:
                slow.sendall(b'GET / HTTP/1.1\r\n')
                end = time.monotonic() + 1
                while server.active_connections == 0 and time.monotonic() < end:
                    time.sleep(0.01)
                self.assertEqual(server.active_connections, 1)
                with socket.create_connection(server.server_address) as extra:
                    extra.settimeout(1)
                    self.assertEqual(extra.recv(1024), b'')
                self.assertEqual(server.active_connections, 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_slow_header_drip_hits_the_absolute_deadline(self):
        server = LocalHTTPServer(('127.0.0.1', 0), Handler, request_timeout=0.25, max_connections=1)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with socket.create_connection(server.server_address) as slow:
                slow.settimeout(2)
                slow.sendall(b'GET / HTTP/1.1\r\nHost: localhost\r\n')
                started = time.monotonic()
                for _ in range(20):
                    try:
                        slow.sendall(b'X')
                    except OSError:
                        break
                    time.sleep(0.05)
                self.assertEqual(slow.recv(1024), b'')
                self.assertLess(time.monotonic() - started, 0.8)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_idle_connection_expires_and_recovers_capacity(self):
        server = LocalHTTPServer(('127.0.0.1', 0), Handler, request_timeout=0.25, max_connections=1)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with socket.create_connection(server.server_address) as idle:
                idle.settimeout(2)
                started = time.monotonic()
                self.assertEqual(idle.recv(1024), b'')
                self.assertLess(time.monotonic() - started, 1)
            self.assertTrue(wait_until(lambda: server.active_connections == 0))
            with urlopen('http://127.0.0.1:%d/' % server.server_port, timeout=2) as response:
                self.assertEqual(response.read(), b'ok')
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_connection_flood_is_bounded_and_capacity_recovers(self):
        server = LocalHTTPServer(('127.0.0.1', 0), Handler, request_timeout=2, max_connections=2)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            slow = [socket.create_connection(server.server_address) for _ in range(2)]
            try:
                for connection in slow:
                    connection.sendall(b'GET / HTTP/1.1\r\n')
                self.assertTrue(wait_until(lambda: server.active_connections == 2))
                for _ in range(6):
                    with socket.create_connection(server.server_address) as extra:
                        extra.settimeout(1)
                        self.assertEqual(extra.recv(1024), b'')
                self.assertEqual(server.active_connections, 2)
            finally:
                for connection in slow:
                    connection.close()
            self.assertTrue(wait_until(lambda: server.active_connections == 0))
            with urlopen('http://127.0.0.1:%d/' % server.server_port, timeout=2) as response:
                self.assertEqual(response.read(), b'ok')
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_server_close_returns_with_a_blocked_handler(self):
        release = Event()

        class Blocked(LocalRequestHandler):
            def do_GET(self):
                release.wait(5)
                try:
                    self.send_response(200)
                    self.send_header('Content-Length', '2')
                    self.end_headers()
                    self.wfile.write(b'ok')
                except OSError:
                    pass

            def log_message(self, *args):
                pass

        server = LocalHTTPServer(('127.0.0.1', 0), Blocked, request_timeout=5, max_connections=1)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        client = socket.create_connection(server.server_address)
        try:
            client.sendall(b'GET / HTTP/1.1\r\nHost: localhost\r\n\r\n')
            self.assertTrue(wait_until(lambda: server.active_connections == 1))
            server.shutdown()
            closer = Thread(target=server.server_close, daemon=True)
            closer.start()
            closer.join(1)
            try:
                self.assertFalse(closer.is_alive(), 'server_close waited for a blocked handler')
            finally:
                release.set()
                closer.join(2)
                client.close()
            self.assertTrue(wait_until(lambda: server.active_connections == 0))
        finally:
            release.set()
            client.close()
            server.shutdown()
            server.server_close()
            thread.join()

    def test_unexpected_handler_errors_hide_tracebacks_and_paths(self):
        class Raising(LocalRequestHandler):
            def do_GET(self):
                raise RuntimeError('private /tmp/should-not-appear')

            def log_message(self, *args):
                pass

        server = LocalHTTPServer(('127.0.0.1', 0), Raising, request_timeout=1, max_connections=1)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        stderr = io.StringIO()
        try:
            with redirect_stderr(stderr):
                with socket.create_connection(server.server_address) as client:
                    client.settimeout(2)
                    client.sendall(b'GET / HTTP/1.1\r\nHost: localhost\r\n\r\n')
                    self.assertEqual(client.recv(1024), b'')
                self.assertTrue(wait_until(lambda: server.active_connections == 0))
                time.sleep(0.1)
            output = stderr.getvalue()
            self.assertNotIn('Traceback', output)
            self.assertNotIn('should-not-appear', output)
            self.assertIn('Local HTTP request failed.', output)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_responses_omit_server_version(self):
        class Status(LocalRequestHandler):
            def do_GET(self):
                if self.path == '/missing':
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header('Content-Length', '2')
                self.end_headers()
                self.wfile.write(b'ok')

            def log_message(self, *args):
                pass

        server = LocalHTTPServer(('127.0.0.1', 0), Status, request_timeout=1, max_connections=4)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen('http://127.0.0.1:%d/' % server.server_port, timeout=2) as response:
                self.assertIsNone(response.headers.get('Server'))
            with self.assertRaises(HTTPError) as caught:
                urlopen('http://127.0.0.1:%d/missing' % server.server_port, timeout=2)
            self.assertIsNone(caught.exception.headers.get('Server'))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_broken_pipe_does_not_disable_the_server(self):
        class Broken(LocalRequestHandler):
            def do_GET(self):
                if self.path == '/broken':
                    raise BrokenPipeError()
                self.send_response(200)
                self.send_header('Content-Length', '2')
                self.end_headers()
                self.wfile.write(b'ok')

            def log_message(self, *args):
                pass

        server = LocalHTTPServer(('127.0.0.1', 0), Broken, request_timeout=1, max_connections=4)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertRaises((URLError, RemoteDisconnected)):
                urlopen('http://127.0.0.1:%d/broken' % server.server_port, timeout=2)
            self.assertTrue(wait_until(lambda: server.active_connections == 0))
            with urlopen('http://127.0.0.1:%d/' % server.server_port, timeout=2) as response:
                self.assertEqual(response.read(), b'ok')
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
