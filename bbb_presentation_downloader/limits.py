"""Shared operation budgets, private disk reserve, and cooperative cancellation."""

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import shutil
import socket
from threading import RLock, Timer, get_ident
import time
import unicodedata

from .errors import LimitExceeded, OperationCancelled

MiB = 1024 ** 2
GiB = 1024 ** 3
CHUNK = 64 * 1024


@dataclass(frozen=True)
class Limits:
    max_bytes: int = 32 * GiB
    max_resources: int = 10000
    max_depth: int = 16
    max_references: int = 5000
    max_seconds: float = 24 * 3600
    max_media_bytes: int = 16 * GiB
    max_asset_bytes: int = 64 * MiB
    min_free_bytes: int = 512 * MiB

    def __post_init__(self):
        caps = {'max_bytes': 128 * GiB, 'max_resources': 50000, 'max_depth': 32,
                'max_references': 20000, 'max_media_bytes': 64 * GiB,
                'max_asset_bytes': 256 * MiB}
        if any(type(getattr(self, key)) is not int or not 0 < getattr(self, key) <= cap for key, cap in caps.items()):
            raise ValueError('Invalid operation limits')
        if type(self.max_seconds) not in (int, float) or not 0 < self.max_seconds <= 48 * 3600:
            raise ValueError('Invalid operation deadline')
        if self.min_free_bytes != 512 * MiB:
            raise ValueError('The private disk reserve cannot be disabled')


STANDARD = Limits()
EXTENDED = Limits(128 * GiB, 50000, 32, 20000, 48 * 3600, 64 * GiB, 256 * MiB)


class Budget:
    def __init__(self, limits=STANDARD):
        self.limits = limits
        self.lock = RLock()
        self.deadline = time.monotonic() + limits.max_seconds
        self.bytes_used = 0
        self.names = {}
        self.name_bytes = 0
        self.directories = set()
        self.stopped = None
        self.sockets = {}
        self.timer = Timer(limits.max_seconds, lambda: self.abort(LimitExceeded('time')))
        self.timer.daemon = True
        self.timer.start()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self.timer.cancel()
        with self.lock:
            sockets = [sock for _, sock in self.sockets.values()]
            self.sockets.clear()
        for sock in sockets:
            sock.close()

    def check(self):
        with self.lock:
            if self.stopped is not None:
                raise self.stopped
            if time.monotonic() >= self.deadline:
                self.abort(LimitExceeded('time'))
                raise self.stopped

    def abort(self, error):
        with self.lock:
            if self.stopped is None:
                self.stopped = error
            sockets = [sock for _, sock in self.sockets.values()]
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def cancel(self):
        self.abort(OperationCancelled())

    def fail(self, reason):
        self.abort(LimitExceeded(reason))
        self.check()

    def watch_socket(self, sock):
        with self.lock:
            self.check()
            # urllib closes its socket object after handing the response to a
            # file object. A duplicate descriptor keeps shutdown available even
            # then, and also works for TLS without duplicating SSL state.
            monitor = sock.dup()
            self.sockets[sock] = (get_ident(), monitor)

    def forget_socket(self, sock):
        with self.lock:
            item = self.sockets.pop(sock, None)
        if item:
            item[1].close()

    @contextmanager
    def network_scope(self):
        try:
            self.check()
            yield
        finally:
            with self.lock:
                keys = [key for key, (owner, _) in self.sockets.items() if owner == get_ident()]
                for key in keys:
                    self.sockets.pop(key)[1].close()

    def discover(self, names, depth):
        from .recording import safe_relative
        result = []
        with self.lock:
            for name in names:
                self.check()
                safe_relative(name)
                identity = unicodedata.normalize('NFC', name).casefold()
                if identity in self.names:
                    if self.names[identity] != name:
                        self.fail('paths')
                    continue
                parents = {identity[:index] for index, char in enumerate(identity) if char == '/'}
                if (identity in self.directories or parents & self.names.keys()
                        or len(name.encode('utf-8')) > 1024 or len(name.split('/')) > 32
                        or any(unicodedata.category(char).startswith('C') for char in name)):
                    self.fail('paths')
                if depth > self.limits.max_depth:
                    self.fail('depth')
                if len(self.names) >= self.limits.max_resources:
                    self.fail('resources')
                self.name_bytes += len(name.encode('utf-8'))
                if self.name_bytes > 8 * MiB:
                    self.fail('paths')
                self.names[identity] = name
                self.directories.update(parents)
                result.append(name)
        return result

    def space(self, path, size=0):
        path = Path(path)
        while not path.exists():
            path = path.parent
        if shutil.disk_usage(path).free - size < self.limits.min_free_bytes:
            self.fail('space')

    def seed(self, root):
        root = Path(root)
        if root.is_symlink():
            self.fail('paths')
        if not root.exists():
            return
        count = 0
        for path in root.rglob('*'):
            self.check()
            count += 1
            if count > self.limits.max_resources * 3 + 20000:
                self.fail('resources')
            if path.is_symlink():
                self.fail('paths')
            if path.is_file():
                with self.lock:
                    self.bytes_used += path.stat().st_size
                    if self.bytes_used > self.limits.max_bytes:
                        self.fail('bytes')

    def expect(self, size):
        with self.lock:
            self.check()
            if size > self.limits.max_bytes - self.bytes_used:
                self.fail('bytes')

    def write(self, stream, block, path, count=True):
        with self.lock:
            self.check()
            if count:
                self.expect(len(block))
            self.space(path, len(block))
            stream.write(block)
            stream.flush()
            if count:
                self.bytes_used += len(block)
