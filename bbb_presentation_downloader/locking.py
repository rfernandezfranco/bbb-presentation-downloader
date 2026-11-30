"""Process locks released by the operating system, including after a crash."""

from contextlib import contextmanager
import errno
import os

from .errors import ArchiveError


@contextmanager
def file_lock(path):
    if path.is_symlink():
        raise ArchiveError("A lock file must not be a symbolic link.")
    descriptor = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)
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
        yield
