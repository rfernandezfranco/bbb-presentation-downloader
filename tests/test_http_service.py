import socket
from threading import Thread
import time
import unittest
from urllib.request import urlopen

from bbb_presentation_downloader.http_service import LocalHTTPServer, LocalRequestHandler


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
                for _ in range(10):
                    try:
                        slow.sendall(b'x')
                    except OSError:
                        break
                    time.sleep(0.05)
                self.assertEqual(slow.recv(1024), b'')
                self.assertLess(time.monotonic() - started, 1)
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
