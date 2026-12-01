import socket
import ssl
import unittest
from unittest.mock import Mock, patch
from urllib.request import HTTPSHandler, ProxyHandler, Request

from bbb_presentation_downloader.errors import ArchiveError
from bbb_presentation_downloader.network import NetworkConsentRequired, NetworkPolicy, origin_url


def answer(ip, port=443):
    family = socket.AF_INET6 if ':' in ip else socket.AF_INET
    return (family, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', (ip, port, 0, 0) if family == socket.AF_INET6 else (ip, port))


class NetworkTests(unittest.TestCase):
    def prepare(self, url='https://bbb.example.org/presentation/test/', ips=('93.184.215.14',), approved=None):
        with patch('bbb_presentation_downloader.network.socket.getaddrinfo', return_value=[answer(ip) for ip in ips]):
            return NetworkPolicy.prepare(url, approved)

    def test_public_https_and_canonical_origin(self):
        policy = self.prepare()
        self.assertEqual(policy.origin, 'https://bbb.example.org')
        self.assertEqual(origin_url('https://BBB.Example.org:443/presentation/test/'), policy.origin)
        policy.check_url('https://BBB.Example.org:443/elsewhere?resource=1')

    def test_private_and_cleartext_require_exact_per_download_approval(self):
        for url, ips in [('http://bbb.example.org/presentation/test/', ('93.184.215.14',)),
                         ('https://bbb.example.org/presentation/test/', ('10.0.0.8',)),
                         ('http://127.0.0.1:8080/presentation/test/', ('127.0.0.1',)),
                         ('https://bbb.example.org/presentation/test/', ('fd12::1',))]:
            with self.subTest(url=url, ips=ips):
                with self.assertRaises(NetworkConsentRequired) as caught:
                    self.prepare(url, ips)
                self.assertEqual(caught.exception.params['origin'], origin_url(url))
                self.prepare(url, ips, origin_url(url))
                with self.assertRaises(ArchiveError):
                    self.prepare(url, ips, 'https://different.example.org')

    def test_metadata_link_local_special_and_transition_destinations_are_never_approvable(self):
        for ip in ('169.254.169.254', '169.254.170.2', '0.0.0.0', '224.0.0.1', '240.0.0.1',
                   '100.100.100.200', '192.0.0.1', '198.18.0.1', '192.0.2.1', '::', 'fe80::1',
                   'ff02::1', '2001:db8::1', '64:ff9b::a9fe:a9fe', '2002:7f00:1::',
                   '::ffff:169.254.169.254', 'fd00:ec2::254', '192.88.99.1',
                   '2001:20::1', '2001:30::1', '3fff::1', '5f00::1'):
            with self.subTest(ip=ip), self.assertRaises(ArchiveError):
                self.prepare(ips=(ip,), approved='https://bbb.example.org')

    def test_all_dns_answers_must_be_authorized_and_cross_origin_redirects_are_rejected(self):
        with self.assertRaises(NetworkConsentRequired):
            self.prepare(ips=('93.184.215.14', '127.0.0.1'))
        policy = self.prepare()
        for url in ('http://bbb.example.org/x', 'https://other.example.org/x',
                    'https://bbb.example.org:444/x', 'https://user@bbb.example.org/x',
                    'file:///etc/passwd', 'https://bbb.example.org%00/x'):
            with self.subTest(url=url), self.assertRaises(ArchiveError):
                policy.check_url(url)

    def test_connection_uses_validated_numeric_address_without_second_dns_lookup(self):
        policy = self.prepare()
        sock = Mock()
        sock.getpeername.return_value = ('93.184.215.14', 443)
        with (patch('bbb_presentation_downloader.network.socket.getaddrinfo', side_effect=AssertionError('DNS rebind')),
              patch('bbb_presentation_downloader.network.socket.socket', return_value=sock)):
            self.assertIs(policy.connect(5), sock)
        sock.connect.assert_called_once_with(('93.184.215.14', 443))
        sock.settimeout.assert_called_once_with(5)

    def test_unexpected_connected_peer_is_closed(self):
        policy = self.prepare()
        sock = Mock()
        sock.getpeername.return_value = ('127.0.0.1', 443)
        with patch('bbb_presentation_downloader.network.socket.socket', return_value=sock), self.assertRaises(ArchiveError):
            policy.connect(5)
        sock.close.assert_called_once()

    def test_http_only_confirmation_cannot_silently_authorize_new_private_dns(self):
        with patch('bbb_presentation_downloader.network.socket.getaddrinfo', return_value=[answer('127.0.0.1', 80)]):
            with self.assertRaises(NetworkConsentRequired) as caught:
                NetworkPolicy.prepare('http://bbb.example.org/x', 'http://bbb.example.org', 'networkHttp')
        self.assertEqual(caught.exception.params['reason'], 'networkBoth')

    def test_https_keeps_certificate_validation_and_original_sni(self):
        policy = self.prepare()
        handler = next(item for item in policy.opener().handlers if isinstance(item, HTTPSHandler))
        raw, tls = Mock(), Mock()
        observed = []
        def open_connection(factory, req, **kwargs):
            connection = factory('bbb.example.org', timeout=5, **kwargs)
            self.assertTrue(connection._context.check_hostname)
            self.assertEqual(connection._context.verify_mode, ssl.CERT_REQUIRED)
            connection.connect()
            observed.append(connection.sock)
        with (patch.object(handler, 'do_open', side_effect=open_connection),
              patch.object(NetworkPolicy, 'connect', return_value=raw),
              patch.object(ssl.SSLContext, 'wrap_socket', return_value=tls) as wrap):
            handler.https_open(Request('https://bbb.example.org/metadata.xml'))
        wrap.assert_called_once_with(raw, server_hostname='bbb.example.org')
        self.assertEqual(observed, [tls])

    def test_environment_proxies_are_not_installed(self):
        with patch.dict('os.environ', {'http_proxy': 'http://127.0.0.1:1', 'https_proxy': 'http://127.0.0.1:1',
                                      'HTTP_PROXY': 'http://127.0.0.1:1', 'HTTPS_PROXY': 'http://127.0.0.1:1'}):
            opener = self.prepare().opener()
        self.assertFalse(any(isinstance(handler, ProxyHandler) and handler.proxies for handler in opener.handlers))

    def test_opener_rejects_other_protocols_before_any_handler_or_connection(self):
        opener = self.prepare().opener()
        with patch('socket.getaddrinfo', side_effect=AssertionError('Unexpected DNS')):
            for url in ('file:///bbb-policy-test-nonexistent', 'ftp://example.invalid/test', 'data:text/plain,example'):
                with self.subTest(url=url), self.assertRaises(ArchiveError):
                    opener.open(url)
