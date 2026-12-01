from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import socket
import unittest
from unittest.mock import patch

from bbb_presentation_downloader.errors import ArchiveError
from bbb_presentation_downloader.network import NetworkPolicy


@contextmanager
def server(ipv6=False):
    seen, target = [], {}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            if self.path == '/redirect':
                self.send_response(302)
                self.send_header('Location', target['url'])
                self.send_header('Content-Length', '0')
                self.end_headers()
            else:
                self.send_response(200)
                self.send_header('Content-Length', '2')
                self.end_headers()
                self.wfile.write(b'ok')
        def log_message(self, *args):
            pass
    class Server(ThreadingHTTPServer):
        address_family = socket.AF_INET6 if ipv6 else socket.AF_INET
    try:
        http = Server(('::1' if ipv6 else '127.0.0.1', 0), Handler)
    except OSError:
        if ipv6:
            raise unittest.SkipTest('IPv6 loopback is unavailable on this host') from None
        raise
    thread = Thread(target=http.serve_forever, daemon=True)
    thread.start()
    try:
        host = '[::1]' if ipv6 else '127.0.0.1'
        yield 'http://%s:%d' % (host, http.server_port), seen, target
    finally:
        http.shutdown()
        http.server_close()
        thread.join()


class NetworkHTTPTests(unittest.TestCase):
    def test_approved_ipv6_loopback_uses_a_numeric_connection(self):
        with server(ipv6=True) as (origin, seen, _):
            policy = NetworkPolicy.prepare(origin, origin)
            with patch('socket.getaddrinfo', side_effect=AssertionError('No second resolution')):
                with policy.opener().open(origin + '/resource') as response:
                    self.assertEqual(response.read(), b'ok')
            self.assertEqual(seen, ['/resource'])

    def test_same_origin_redirect_works_and_cross_port_never_reaches_target(self):
        with server() as (origin, seen, target), server() as (foreign, foreign_seen, _):
            opener = NetworkPolicy.prepare(origin, origin).opener()
            target['url'] = '/final'
            with opener.open(origin + '/redirect') as response:
                self.assertEqual(response.read(), b'ok')
            self.assertEqual(seen, ['/redirect', '/final'])
            target['url'] = foreign + '/private'
            with self.assertRaises(ArchiveError):
                opener.open(origin + '/redirect')
            self.assertEqual(foreign_seen, [])

    def test_rebinding_after_preparation_never_resolves_again(self):
        with server() as (origin, seen, _):
            policy = NetworkPolicy.prepare(origin, origin)
            with patch('socket.getaddrinfo', side_effect=AssertionError('No second resolution')):
                with policy.opener().open(origin + '/resource') as response:
                    self.assertEqual(response.read(), b'ok')
            self.assertEqual(seen, ['/resource'])

    def test_proxy_environment_cannot_intercept_approved_local_download(self):
        with server() as (origin, seen, _), server() as (proxy, proxy_seen, _):
            with patch.dict('os.environ', {'http_proxy': proxy, 'HTTP_PROXY': proxy, 'no_proxy': '', 'NO_PROXY': ''}):
                with NetworkPolicy.prepare(origin, origin).opener().open(origin + '/resource') as response:
                    self.assertEqual(response.read(), b'ok')
            self.assertEqual(seen, ['/resource'])
            self.assertEqual(proxy_seen, [])
