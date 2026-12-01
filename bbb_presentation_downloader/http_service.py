"""Bounded loopback HTTP workers and deadlines before authentication."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket
from threading import BoundedSemaphore, Lock, Timer


class LocalHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 16

    def __init__(self, address, handler, request_timeout=10, max_connections=32):
        self.request_timeout = request_timeout
        self._slots = BoundedSemaphore(max_connections)
        self._counter_lock = Lock()
        self.active_connections = 0
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        with self._counter_lock:
            self.active_connections += 1
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._release_slot()
            raise

    def _release_slot(self):
        with self._counter_lock:
            self.active_connections -= 1
        self._slots.release()

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._release_slot()


class LocalRequestHandler(BaseHTTPRequestHandler):
    def _deadline(self):
        def expire():
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        timer = Timer(self.server.request_timeout, expire)
        timer.daemon = True
        timer.start()
        return timer

    def handle_one_request(self):
        self.connection.settimeout(self.server.request_timeout)
        self._header_timer = self._deadline()
        try:
            super().handle_one_request()
        except (ConnectionError, OSError):
            self.close_connection = True
        finally:
            self._header_timer.cancel()

    def parse_request(self):
        try:
            return super().parse_request()
        finally:
            # Media responses may stream for much longer than the request deadline.
            self._header_timer.cancel()

    def read_body(self, size):
        timer = self._deadline()
        try:
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError('Incomplete request body')
            return body
        finally:
            timer.cancel()
