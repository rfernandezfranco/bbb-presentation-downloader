"""Process locks released by the operating system, including after a crash."""

from contextlib import contextmanager
import errno
import os
import stat

from .errors import ArchiveError


def _lock_stream(stream, shared):
    try:
        if os.name == "nt":
            import msvcrt
            if stream.tell() == 0:
                stream.write(b"\0")
                stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
            fcntl.flock(stream.fileno(), mode | fcntl.LOCK_NB)
    except OSError as error:
        if error.errno in (errno.EACCES, errno.EAGAIN):
            raise ArchiveError("Another copy of the application is using these files. Please try again shortly.") from None
        raise


@contextmanager
def file_lock(path, shared=False):
    if path.is_symlink():
        raise ArchiveError("A lock file must not be a symbolic link.")
    flags = (os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_CLOEXEC', 0)
             | getattr(os, 'O_NONBLOCK', 0))
    try:
        descriptor = os.open(str(path), flags, 0o600)
    except OSError:
        raise ArchiveError("A lock file is unavailable or unsafe.") from None
    info = os.fstat(descriptor)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        os.close(descriptor)
        raise ArchiveError("A lock file must be a regular single-link file.")
    with os.fdopen(descriptor, "a+b") as stream:
        _lock_stream(stream, shared)
        current = path.stat()
        if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
            raise ArchiveError("The lock file changed while it was being acquired.")
        yield


@contextmanager
def file_lock_beneath(root, relative, shared=False, create=True):
    """Acquire a lock file through a held StorageRoot without following links."""
    try:
        stream = root.open_private(relative, "ab") if create else root.open(relative)
    except OSError:
        raise ArchiveError("A lock file is unavailable or unsafe.") from None
    with stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ArchiveError("A lock file must be a regular single-link file.")
        _lock_stream(stream, shared)
        try:
            current = root.stat(relative)
        except FileNotFoundError:
            raise ArchiveError("The lock file disappeared while it was being acquired.") from None
        if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
            raise ArchiveError("The lock file changed while it was being acquired.")
        yield
