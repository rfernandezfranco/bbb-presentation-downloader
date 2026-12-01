"""Per-download origin authorization and DNS-pinned HTTP(S) connections."""

from dataclasses import dataclass
import http.client
import ipaddress
import re
import socket
import ssl
from queue import Queue, Empty
from threading import BoundedSemaphore, Thread
import time
from urllib.parse import urlsplit
from urllib.request import BaseHandler, HTTPHandler, HTTPSHandler, HTTPRedirectHandler, ProxyHandler, build_opener

from .errors import ArchiveError


# Conservative project exclusions based on the IANA special-purpose registries.
# Explicit ranges avoid changes in classification across supported Python patch
# versions. Some globally reachable special-purpose services are excluded too.
BLOCKED_V4 = tuple(map(ipaddress.ip_network, (
    '0.0.0.0/8', '100.64.0.0/10', '169.254.0.0/16', '192.0.0.0/24',
    '192.0.2.0/24', '192.31.196.0/24', '192.52.193.0/24', '192.88.99.0/24',
    '192.175.48.0/24', '198.18.0.0/15', '198.51.100.0/24', '203.0.113.0/24', '240.0.0.0/4')))
BLOCKED_V6 = tuple(map(ipaddress.ip_network, (
    '64:ff9b::/96', '64:ff9b:1::/48', '100::/64', '100:0:0:1::/64',
    '2001::/23', '2001:db8::/32', '2002::/16', '2620:4f:8000::/48', '3fff::/20', '5f00::/16')))
DNS_SLOTS = BoundedSemaphore(4)


def _resolve(host, port, control=None):
    deadline = time.monotonic() + 30
    slots = DNS_SLOTS
    while not slots.acquire(timeout=0.05):
        if control:
            control.check()
        if time.monotonic() >= deadline:
            raise ArchiveError('DNS resolver capacity is temporarily unavailable.')
    result = Queue(maxsize=1)
    resolver = socket.getaddrinfo
    def run():
        try:
            result.put(resolver(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP))
        except BaseException as error:
            result.put(error)
        finally:
            slots.release()
    Thread(target=run, daemon=True).start()
    while True:
        if control:
            control.check()
        if time.monotonic() >= deadline:
            raise ArchiveError('Recording-server DNS resolution timed out.')
        try:
            value = result.get(timeout=0.05)
            if isinstance(value, BaseException):
                raise value
            return value
        except Empty:
            pass


class NetworkPolicyError(ArchiveError):
    key = 'networkPolicyRejected'


class NetworkConsentRequired(NetworkPolicyError):
    key = 'networkConsentRequired'

    def __init__(self, origin, reason):
        self.params = {'origin': origin, 'reason': reason}
        super().__init__('Network authorization required for %s (%s). '
                         'For CLI use, repeat with --approve-origin %s.' % (origin, reason, origin))


def _origin(url):
    try:
        if not isinstance(url, str) or len(url) > 8192 or any(ord(char) <= 32 or ord(char) == 127 for char in url):
            raise ValueError()
        parsed = urlsplit(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise ValueError()
        host = parsed.hostname.encode('idna').decode('ascii').lower().removesuffix('.')
        if '%' in host or '\\' in host:
            raise ValueError()
        try:
            host = str(ipaddress.ip_address(host))
        except ValueError:
            if len(host) > 253 or not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in host.split('.')):
                raise ValueError()
        port = parsed.port if parsed.port is not None else (443 if parsed.scheme == 'https' else 80)
        if not 1 <= port <= 65535:
            raise ValueError()
        return parsed.scheme, host, port
    except (ValueError, UnicodeError, TypeError):
        raise NetworkPolicyError('Invalid network origin.') from None


def origin_url(url):
    scheme, host, port = _origin(url)
    authority = '[' + host + ']' if ':' in host else host
    if port != (443 if scheme == 'https' else 80):
        authority += ':' + str(port)
    return scheme + '://' + authority


def _address_class(text):
    address = ipaddress.ip_address(text)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    exclusions = BLOCKED_V4 if address.version == 4 else BLOCKED_V6
    if any(address in net for net in exclusions):
        return 'blocked'
    if address == ipaddress.ip_address('fd00:ec2::254') or address.is_link_local or address.is_multicast or address.is_unspecified:
        return 'blocked'
    internal = ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16') if address.version == 4 else ('fc00::/7',)
    if address.is_loopback or any(address in ipaddress.ip_network(net) for net in internal):
        return 'internal'
    return 'public' if address.is_global and not address.is_reserved else 'blocked'


@dataclass(frozen=True)
class NetworkPolicy:
    origin: str
    scheme: str
    host: str
    port: int
    addresses: tuple

    @classmethod
    def prepare(cls, url, approved_origin=None, approved_reason=None, control=None):
        scheme, host, port = _origin(url)
        origin = origin_url(url)
        if approved_origin is not None and approved_origin != origin:
            raise NetworkPolicyError('Network authorization must name the exact initial origin.')
        if approved_reason is not None and approved_reason not in ('networkHttp', 'networkPrivate', 'networkBoth'):
            raise ArchiveError('Invalid network authorization reason.')
        try:
            answers = _resolve(host, port, control)
        except OSError:
            raise ArchiveError('Could not resolve the recording server.') from None
        if not answers or len(answers) > 16:
            raise ArchiveError('Unexpected recording-server address list.')
        addresses = []
        kinds = set()
        for family, socktype, proto, _, endpoint in answers:
            if family not in (socket.AF_INET, socket.AF_INET6) or socktype != socket.SOCK_STREAM or proto != socket.IPPROTO_TCP:
                raise ArchiveError('Unsupported recording-server address.')
            ip = ipaddress.ip_address(endpoint[0])
            kind = _address_class(str(ip))
            if kind == 'blocked':
                raise NetworkPolicyError('This network destination is not allowed, including with origin approval.')
            kinds.add(kind)
            # Reconstruct endpoints from parsed numeric IPs, never from resolver
            # strings or scoped IPv6 addresses that could trigger a second lookup.
            if '%' in str(ip):
                raise ArchiveError('Scoped network addresses are not allowed.')
            target = (str(ip), port, 0, 0) if family == socket.AF_INET6 else (str(ip), port)
            if (family, target) not in addresses:
                addresses.append((family, target))
        reason = 'networkBoth' if scheme == 'http' and 'internal' in kinds else 'networkHttp' if scheme == 'http' else 'networkPrivate'
        if (scheme == 'http' or 'internal' in kinds) and (approved_origin is None
                or (approved_reason is not None and reason != approved_reason)):
            raise NetworkConsentRequired(origin, reason)
        return cls(origin, scheme, host, port, tuple(addresses))

    def check_url(self, url):
        if origin_url(url) != self.origin:
            raise NetworkPolicyError('Cross-origin recording redirects are not allowed.')

    def connect(self, timeout, control=None):
        if timeout is socket._GLOBAL_DEFAULT_TIMEOUT or timeout is None:
            timeout = 30
        last_error = None
        for family, endpoint in self.addresses:
            sock = socket.socket(family, socket.SOCK_STREAM, socket.IPPROTO_TCP)
            try:
                if control:
                    control.watch_socket(sock)
                sock.settimeout(timeout)
                sock.connect(endpoint)
                if ipaddress.ip_address(sock.getpeername()[0]) != ipaddress.ip_address(endpoint[0]):
                    raise ArchiveError('The connection peer does not match the authorized address.')
                return sock
            except OSError as error:
                last_error = error
                sock.close()
                if control:
                    control.forget_socket(sock)
                    control.check()
            except BaseException:
                sock.close()
                if control:
                    control.forget_socket(sock)
                raise
        raise last_error or OSError('No authorized address available')

    def opener(self, control=None):
        policy = self

        class Guard(BaseHandler):
            def default_open(self, req):
                # Covers every protocol before urllib can select a built-in
                # file/FTP/data handler, including callers outside Transfer.
                policy.check_url(req.full_url)

        class Redirects(HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                policy.check_url(newurl)
                return super().redirect_request(req, fp, code, msg, headers, newurl)

        class HTTPConnection(http.client.HTTPConnection):
            def connect(self):
                if self._tunnel_host:
                    raise ArchiveError('Proxy tunnels are not supported.')
                self.sock = policy.connect(self.timeout, control)

        class HTTPSConnection(http.client.HTTPSConnection):
            def connect(self):
                if self._tunnel_host:
                    raise ArchiveError('Proxy tunnels are not supported.')
                raw = policy.connect(self.timeout, control)
                try:
                    if control:
                        self.sock = self._context.wrap_socket(raw, server_hostname=policy.host, do_handshake_on_connect=False)
                        # Keep the duplicate of the original TCP socket as the
                        # shutdown monitor. SSLSocket.dup is unsupported; OS file
                        # descriptor duplication is not portable to Winsock.
                        self.sock.do_handshake()
                        control.check()
                    else:
                        self.sock = self._context.wrap_socket(raw, server_hostname=policy.host)
                except BaseException:
                    raw.close()
                    if self.sock:
                        self.sock.close()
                    if control:
                        control.check()
                    raise

        class HTTP(HTTPHandler):
            def http_open(self, req):
                policy.check_url(req.full_url)
                return self.do_open(HTTPConnection, req)

        class HTTPS(HTTPSHandler):
            def https_open(self, req):
                policy.check_url(req.full_url)
                return self.do_open(HTTPSConnection, req, context=self._context)

        # Explicit empty proxy configuration suppresses environment/platform
        # proxies. TLS verification and hostname checking remain mandatory.
        context = ssl.create_default_context()
        context.set_alpn_protocols(['http/1.1'])
        return build_opener(ProxyHandler({}), Guard(), Redirects(), HTTP(), HTTPS(context=context))
