"""Process locks released by the operating system, including after a crash."""

from contextlib import contextmanager
import errno
import os
import stat

from .errors import ArchiveError


@contextmanager
def file_lock(path):
    if path.is_symlink():
        raise ArchiveError("A lock file must not be a symbolic link.")
    flags = (os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_CLOEXEC', 0)
             | getattr(os, 'O_NONBLOCK', 0))
    descriptor = os.open(str(path), flags, 0o600)
    info = os.fstat(descriptor)
    if not stat.S_ISREG(info.st_mode):
        os.close(descriptor)
        raise ArchiveError("A lock file must be a regular file.")
    with os.fdopen(descriptor, "a+b") as stream:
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
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno in (errno.EACCES, errno.EAGAIN):
                raise ArchiveError("Another copy of the application is using these files. Please try again shortly.") from None
            raise
        current = path.stat()
        if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
            raise ArchiveError("The lock file changed while it was being acquired.")
        yield
