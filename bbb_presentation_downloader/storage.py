"""Private creation of application-owned data; existing permissions are retained."""

import os
from pathlib import Path

from .errors import ArchiveError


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


def open_private(path, mode):
    flags = {'wb': os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
             'ab': os.O_WRONLY | os.O_CREAT | os.O_APPEND,
             'xb': os.O_WRONLY | os.O_CREAT | os.O_EXCL}[mode]
    if Path(path).is_symlink():
        raise ArchiveError('Data files must not be symbolic links.')
    flags |= getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
    descriptor = os.open(str(path), flags, 0o600)
    return os.fdopen(descriptor, mode)


def write_private(path, body, control=None):
    with open_private(path, 'wb') as stream:
        data = body.encode('utf-8') if isinstance(body, str) else body
        if control:
            control.write(stream, data, path, count=False)
        else:
            stream.write(data)
