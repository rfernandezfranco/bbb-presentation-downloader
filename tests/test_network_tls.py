from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import ssl
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import URLError

from bbb_presentation_downloader.network import NetworkPolicy
from tests.test_network import answer


@unittest.skipUnless(shutil.which('openssl'), 'Local TLS fixture generation requires openssl')
class NetworkTLSTests(unittest.TestCase):
    def test_real_tls_rejects_untrusted_or_wrong_hostname_and_accepts_trusted_original_name(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            cert, key = root / 'test-cert.pem', root / 'test-key.pem'
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                            '-subj', '/CN=bbb.test', '-addext', 'subjectAltName=DNS:bbb.test',
                            '-keyout', str(key), '-out', str(cert)], check=True, capture_output=True)
            requests, names = [], []
            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    requests.append(self.path)
                    self.send_response(200)
                    self.send_header('Content-Length', '2')
                    self.end_headers()
                    self.wfile.write(b'ok')
                def log_message(self, *args):
                    pass
            server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            context.set_servername_callback(lambda sock, name, ctx: names.append(name))
            server.socket = context.wrap_socket(server.socket, server_side=True)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                origin = 'https://bbb.test:%d' % server.server_port
                with patch('socket.getaddrinfo', return_value=[answer('127.0.0.1', server.server_port)]):
                    policy = NetworkPolicy.prepare(origin, origin)
                    wrong_origin = 'https://wrong.test:%d' % server.server_port
                    wrong = NetworkPolicy.prepare(wrong_origin, wrong_origin)
                with self.assertRaises(URLError) as caught:
                    policy.opener().open(origin + '/untrusted', timeout=3)
                self.assertIsInstance(caught.exception.reason, ssl.SSLCertVerificationError)
                self.assertEqual(requests, [])
                trusted = ssl.create_default_context(cafile=str(cert))
                with patch('bbb_presentation_downloader.network.ssl.create_default_context', return_value=trusted):
                    with self.assertRaises(URLError) as caught:
                        wrong.opener().open(wrong_origin + '/wrong-name', timeout=3)
                    self.assertIsInstance(caught.exception.reason, ssl.SSLCertVerificationError)
                    self.assertEqual(requests, [])
                    with policy.opener().open(origin + '/valid', timeout=3) as response:
                        self.assertEqual(response.read(), b'ok')
                self.assertEqual(requests, ['/valid'])
                self.assertIn('bbb.test', names)
                self.assertIn('wrong.test', names)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
