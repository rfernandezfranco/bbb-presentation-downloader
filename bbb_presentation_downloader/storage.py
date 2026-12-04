"""Private creation of application-owned data; existing permissions are retained."""

import os
from pathlib import Path
import stat

from .errors import ArchiveError
from .recording import safe_relative


def mkdir_private(path):
    path = Path(path)
    if path.is_symlink():
        raise ArchiveError('Data folders must not be symbolic links.')
    if path.is_dir():
        return
    if not path.parent.is_dir():
        mkdir_private(path.parent)
    try:
        path.mkdir(mode=0o700)
    except FileExistsError:
        if path.is_symlink() or not path.is_dir():
            raise ArchiveError('Unsafe data folder.') from None


def _read_flags():
    return (os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_CLOEXEC', 0)
            | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))


def _directory_flags():
    return (os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_CLOEXEC', 0)
            | getattr(os, 'O_NOFOLLOW', 0))


def _open_directory(root, parts):
    descriptor = os.open(str(root), _directory_flags())
    try:
        for part in parts:
            following = os.open(part, _directory_flags(), dir_fd=descriptor)
            os.close(descriptor)
            descriptor = following
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def file_identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def open_regular(path):
    """Open a regular file for reading and return its descriptor and fstat."""
    path = Path(path)
    if path.is_symlink():
        raise ArchiveError('Data files must not be symbolic links.')
    descriptor = os.open(str(path), _read_flags())
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ArchiveError('Only regular files can be read.')
        return os.fdopen(descriptor, 'rb'), info
    except BaseException:
        os.close(descriptor)
        raise


def open_beneath(root, relative):
    """Open a regular file below root without following symlinked components."""
    safe_relative(relative)
    root = Path(root).resolve(strict=True)
    parts = relative.split('/')
    if os.name != 'nt' and hasattr(os, 'O_DIRECTORY') and hasattr(os, 'O_NOFOLLOW'):
        try:
            directory = _open_directory(root, parts[:-1])
        except OSError:
            raise ArchiveError('The requested data path is unavailable or unsafe.') from None
        try:
            try:
                descriptor = os.open(parts[-1], _read_flags(), dir_fd=directory)
            except OSError:
                raise ArchiveError('The requested data file is unavailable or unsafe.') from None
        finally:
            os.close(directory)
    else:
        current = root
        for part in parts:
            current = current / part
            if current.is_symlink():
                raise ArchiveError('Data folders must not contain symbolic links.')
        try:
            with current.open('rb') as probe:
                if not stat.S_ISREG(os.fstat(probe.fileno()).st_mode):
                    raise ArchiveError('Only regular files can be read.')
        except OSError:
            raise
        descriptor = os.open(str(current), _read_flags())
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ArchiveError('Only regular files can be read.')
        return os.fdopen(descriptor, 'rb'), info
    except BaseException:
        os.close(descriptor)
        raise


def fsync_directory(path):
    if os.name == 'nt':
        return
    try:
        descriptor = os.open(str(path), _directory_flags())
    except OSError:
        return
    try:
        try:
            os.fsync(descriptor)
        except OSError:
            pass
    finally:
        os.close(descriptor)


def fsync_file(path):
    stream, _ = open_regular(path)
    with stream:
        os.fsync(stream.fileno())


def open_private(path, mode):
    flags = {'wb': os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
             'ab': os.O_WRONLY | os.O_CREAT | os.O_APPEND,
             'xb': os.O_WRONLY | os.O_CREAT | os.O_EXCL}[mode]
    if Path(path).is_symlink():
        raise ArchiveError('Data files must not be symbolic links.')
    flags |= (getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
              | getattr(os, 'O_CLOEXEC', 0))
    descriptor = os.open(str(path), flags, 0o600)
    return os.fdopen(descriptor, mode)


def write_private(path, body, control=None):
    with open_private(path, 'wb') as stream:
        data = body.encode('utf-8') if isinstance(body, str) else body
        if control:
            control.write(stream, data, path, count=False)
        else:
            stream.write(data)
