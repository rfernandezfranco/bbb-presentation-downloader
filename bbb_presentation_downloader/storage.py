"""Private creation of application-owned data; existing permissions are retained."""

import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import stat

from .errors import ArchiveError, LimitExceeded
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
    return info.st_dev, info.st_ino, info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def open_regular(path):
    """Open a regular file for reading and return its descriptor and fstat."""
    path = Path(path)
    if path.is_symlink():
        raise ArchiveError('Data files must not be symbolic links.')
    descriptor = os.open(str(path), _read_flags())
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ArchiveError('Only regular single-link files can be read.')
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
                probe_info = os.fstat(probe.fileno())
                if not stat.S_ISREG(probe_info.st_mode) or probe_info.st_nlink != 1:
                    raise ArchiveError('Only regular single-link files can be read.')
        except OSError:
            raise
        descriptor = os.open(str(current), _read_flags())
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ArchiveError('Only regular single-link files can be read.')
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


def _remove_created_leaf(parent, leaf, info, path=None):
    try:
        current = (os.stat(leaf, dir_fd=parent, follow_symlinks=False)
                   if parent is not None else os.lstat(path))
        if (not stat.S_ISREG(current.st_mode)
                or (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino)
                or current.st_nlink != 1):
            return
        if parent is not None:
            os.unlink(leaf, dir_fd=parent)
        else:
            os.unlink(path)
    except OSError:
        pass


def open_private(path, mode):
    flags = {'wb': os.O_WRONLY | os.O_CREAT,
             'ab': os.O_WRONLY | os.O_CREAT | os.O_APPEND,
             'xb': os.O_WRONLY | os.O_CREAT | os.O_EXCL}[mode]
    if Path(path).is_symlink():
        raise ArchiveError('Data files must not be symbolic links.')
    flags |= (getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
              | getattr(os, 'O_CLOEXEC', 0) | getattr(os, 'O_NONBLOCK', 0))
    descriptor = None
    info = None
    try:
        descriptor = os.open(str(path), flags, 0o600)
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ArchiveError('Data files must be regular files with a single link.')
        if mode == 'wb':
            os.ftruncate(descriptor, 0)
        return os.fdopen(descriptor, mode)
    except BaseException:
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass
        if mode == 'xb' and info is not None:
            _remove_created_leaf(None, None, info, path)
        raise


def _descriptor_writes_supported():
    return (os.name != 'nt' and hasattr(os, 'O_DIRECTORY') and hasattr(os, 'O_NOFOLLOW')
            and os.open in os.supports_dir_fd and os.mkdir in os.supports_dir_fd
            and os.stat in os.supports_dir_fd and os.rename in os.supports_dir_fd
            and os.unlink in os.supports_dir_fd and os.link in os.supports_dir_fd
            and os.rmdir in os.supports_dir_fd
            and os.stat in os.supports_follow_symlinks
            and os.link in os.supports_follow_symlinks)


def _reparse(info):
    flag = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)
    return bool(flag and getattr(info, 'st_file_attributes', 0) & flag and not stat.S_ISLNK(info.st_mode))


class StorageRoot:
    """Anchored, no-follow write access to an existing application-owned root."""

    def __init__(self, path):
        self.path = Path(path)
        self.descriptor = None
        if _descriptor_writes_supported():
            try:
                self.descriptor = os.open(str(self.path), _directory_flags())
            except OSError:
                raise ArchiveError('Storage root is unavailable or unsafe.') from None
            try:
                if not stat.S_ISDIR(os.fstat(self.descriptor).st_mode):
                    raise ArchiveError('Storage root must be a directory.')
            except BaseException:
                os.close(self.descriptor)
                self.descriptor = None
                raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        if self.descriptor is not None:
            os.close(self.descriptor)
            self.descriptor = None

    def _parent(self, relative, create=False):
        safe_relative(relative)
        parts = relative.split('/')
        if self.descriptor is None:
            parent = self.path
            for part in parts[:-1]:
                parent = parent / part
                if create:
                    mkdir_private(parent)
                if parent.is_symlink():
                    raise ArchiveError('Unsafe storage path.')
                if not parent.exists():
                    raise FileNotFoundError(str(parent))
                if not parent.is_dir():
                    raise ArchiveError('Unsafe storage path.')
            return None, parts[-1], parent
        current = os.open('.', _directory_flags(), dir_fd=self.descriptor)
        try:
            for part in parts[:-1]:
                if create:
                    try:
                        os.mkdir(part, 0o700, dir_fd=current)
                    except FileExistsError:
                        pass
                following = os.open(part, _directory_flags(), dir_fd=current)
                os.close(current)
                current = following
        except FileNotFoundError:
            os.close(current)
            raise
        except OSError:
            os.close(current)
            raise ArchiveError('Unsafe storage path.') from None
        except BaseException:
            os.close(current)
            raise
        return current, parts[-1], None

    def mkdir(self, relative):
        safe_relative(relative)
        if self.descriptor is None:
            mkdir_private(self.path / relative)
            return
        parent, _, _ = self._parent(relative + '/placeholder', create=True)
        os.close(parent)

    def open(self, relative):
        parent, leaf, fallback_parent = self._parent(relative)
        if self.descriptor is None:
            return open_regular(fallback_parent / leaf)[0]
        try:
            descriptor = os.open(leaf, _read_flags(), dir_fd=parent)
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ArchiveError('Only regular single-link files can be read.')
            return os.fdopen(descriptor, 'rb')
        except BaseException:
            try:
                os.close(descriptor)
            except (OSError, UnboundLocalError):
                pass
            raise
        finally:
            os.close(parent)

    def open_private(self, relative, mode):
        parent, leaf, fallback_parent = self._parent(relative)
        if self.descriptor is None:
            return open_private(fallback_parent / leaf, mode)
        flags = {'wb': os.O_WRONLY | os.O_CREAT,
                 'ab': os.O_WRONLY | os.O_CREAT | os.O_APPEND,
                 'xb': os.O_WRONLY | os.O_CREAT | os.O_EXCL}[mode]
        flags |= (getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
                  | getattr(os, 'O_CLOEXEC', 0) | getattr(os, 'O_NONBLOCK', 0))
        descriptor = None
        info = None
        try:
            descriptor = os.open(leaf, flags, 0o600, dir_fd=parent)
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ArchiveError('Data files must be regular files with a single link.')
            if mode == 'wb':
                os.ftruncate(descriptor, 0)
            return os.fdopen(descriptor, mode)
        except BaseException:
            if descriptor is not None:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            if mode == 'xb' and info is not None:
                _remove_created_leaf(parent, leaf, info)
            raise
        finally:
            os.close(parent)

    def stat(self, relative):
        parent, leaf, fallback_parent = self._parent(relative)
        try:
            if self.descriptor is None:
                return os.stat(fallback_parent / leaf, follow_symlinks=False)
            try:
                return os.stat(leaf, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                raise
            except OSError:
                raise ArchiveError('Unsafe storage path.') from None
        finally:
            if parent is not None:
                os.close(parent)

    def is_file(self, relative):
        try:
            return stat.S_ISREG(self.stat(relative).st_mode)
        except FileNotFoundError:
            return False

    def digest(self, relative, control=None):
        stream = self.open(relative)
        digest = hashlib.sha256()
        with stream:
            before = os.fstat(stream.fileno())
            if before.st_nlink != 1:
                raise ArchiveError('Only regular single-link files can be read.')
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                if control:
                    control.check()
                digest.update(block)
            after = os.fstat(stream.fileno())
        if file_identity(before) != file_identity(after):
            raise ArchiveError('Data changed while it was being hashed.')
        return before.st_size, digest.hexdigest()

    def fsync_file(self, relative):
        stream = self.open(relative)
        with stream:
            os.fsync(stream.fileno())

    def chmod(self, relative, mode):
        parent, leaf, fallback_parent = self._parent(relative)
        if self.descriptor is None:
            path = fallback_parent / leaf
            if path.is_symlink() or not path.is_file():
                raise ArchiveError('Only regular files can be chmodded.')
            path.chmod(mode)
            return
        try:
            descriptor = os.open(leaf, _read_flags(), dir_fd=parent)
            try:
                info = os.fstat(descriptor)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ArchiveError('Only regular single-link files can be chmodded.')
                os.fchmod(descriptor, mode)
            finally:
                os.close(descriptor)
        finally:
            os.close(parent)

    def listdir(self, relative=None, control=None):
        if relative is None:
            if self.descriptor is None:
                path = self.path
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode) or _reparse(info) or not stat.S_ISDIR(info.st_mode):
                    raise ArchiveError('Unsafe storage path.')
                names = sorted(os.listdir(path))
                result = []
                for name in names:
                    if control:
                        control.check()
                    try:
                        child = os.stat(path / name, follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    if _reparse(child):
                        raise ArchiveError('Unsafe storage path.')
                    result.append((name, child))
                return result
            descriptor = os.open('.', _directory_flags(), dir_fd=self.descriptor)
        else:
            parent, leaf, fallback_parent = self._parent(relative)
            if self.descriptor is None:
                path = fallback_parent / leaf
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode) or _reparse(info) or not stat.S_ISDIR(info.st_mode):
                    raise ArchiveError('Unsafe storage path.')
                names = sorted(os.listdir(path))
                result = []
                for name in names:
                    if control:
                        control.check()
                    try:
                        child = os.stat(path / name, follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    if _reparse(child):
                        raise ArchiveError('Unsafe storage path.')
                    result.append((name, child))
                return result
            try:
                descriptor = os.open(leaf, _directory_flags(), dir_fd=parent)
            finally:
                os.close(parent)
        try:
            result = []
            for name in sorted(os.listdir(descriptor)):
                if control:
                    control.check()
                try:
                    info = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                result.append((name, info))
            return result
        finally:
            os.close(descriptor)

    def walk(self, relative=None, control=None):
        pending = [relative] if relative is not None else [None]
        while pending:
            current = pending.pop()
            for name, info in self.listdir(current, control):
                if control:
                    control.check()
                child = name if current is None else current + '/' + name
                yield child, info
                if stat.S_ISDIR(info.st_mode):
                    pending.append(child)

    def fsync_directory(self, relative=None):
        if self.descriptor is None:
            fsync_directory(self.path if relative is None else self.path / relative)
            return
        if relative is None:
            try:
                os.fsync(self.descriptor)
            except OSError:
                pass
            return
        parent, leaf, _ = self._parent(relative)
        try:
            descriptor = os.open(leaf, _directory_flags(), dir_fd=parent)
            try:
                os.fsync(descriptor)
            except OSError:
                pass
            finally:
                os.close(descriptor)
        finally:
            os.close(parent)

    def mkdir_parent(self, relative):
        parts = relative.split('/')
        if len(parts) > 1:
            self.mkdir('/'.join(parts[:-1]))

    def temp_directory(self, prefix='.tmp-'):
        for _ in range(10):
            name = prefix + secrets.token_hex(8)
            safe_relative(name)
            try:
                if self.descriptor is None:
                    path = self.path / name
                    if path.exists() or path.is_symlink():
                        raise FileExistsError(name)
                    mkdir_private(path)
                else:
                    os.mkdir(name, 0o700, dir_fd=self.descriptor)
                return name
            except FileExistsError:
                continue
        raise ArchiveError('Could not allocate a temporary directory.')

    def replace_from(self, source_root, source, target):
        if self.descriptor is None or source_root.descriptor is None:
            if self.descriptor is not None or source_root.descriptor is not None:
                raise ArchiveError('Mixed storage roots cannot publish atomically.')
            _, source_leaf, source_parent = source_root._parent(source)
            _, target_leaf, target_parent = self._parent(target)
            os.replace(source_parent / source_leaf, target_parent / target_leaf)
            return
        source_parent = target_parent = None
        try:
            source_parent, source_leaf, _ = source_root._parent(source)
            target_parent, target_leaf, _ = self._parent(target)
            info = os.stat(source_leaf, dir_fd=source_parent, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ArchiveError('Only regular single-link files can be published.')
            os.rename(source_leaf, target_leaf, src_dir_fd=source_parent, dst_dir_fd=target_parent)
            try:
                os.fsync(target_parent)
            except OSError:
                pass
        finally:
            if source_parent is not None:
                os.close(source_parent)
            if target_parent is not None:
                os.close(target_parent)

    def rename_directory(self, source, target):
        if self.descriptor is None:
            _, source_leaf, source_parent = self._parent(source)
            _, target_leaf, target_parent = self._parent(target)
            source_path = source_parent / source_leaf
            target_path = target_parent / target_leaf
            if source_path.is_symlink() or not source_path.is_dir():
                raise ArchiveError('Only directories can be published.')
            if target_path.exists() or target_path.is_symlink():
                raise FileExistsError(target)
            os.rename(source_path, target_path)
            return
        source_parent = target_parent = None
        try:
            source_parent, source_leaf, _ = self._parent(source)
            target_parent, target_leaf, _ = self._parent(target)
            info = os.stat(source_leaf, dir_fd=source_parent, follow_symlinks=False)
            if not stat.S_ISDIR(info.st_mode):
                raise ArchiveError('Only directories can be published.')
            try:
                os.stat(target_leaf, dir_fd=target_parent, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise FileExistsError(target)
            os.rename(source_leaf, target_leaf, src_dir_fd=source_parent, dst_dir_fd=target_parent)
            try:
                os.fsync(target_parent)
            except OSError:
                pass
        finally:
            if source_parent is not None:
                os.close(source_parent)
            if target_parent is not None:
                os.close(target_parent)

    def remove_tree(self, relative):
        safe_relative(relative)
        if self.descriptor is None:
            current = self.path
            for part in relative.split('/')[:-1]:
                current = current / part
                if current.is_symlink() or not current.is_dir():
                    raise ArchiveError('Unsafe storage path.')
            path = current / relative.split('/')[-1]
            if path.is_symlink():
                path.unlink()
            elif path.is_file():
                path.unlink()
            elif path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            return
        parent, leaf, _ = self._parent(relative)
        def remove(directory, name):
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                child = os.open(name, _directory_flags(), dir_fd=directory)
                try:
                    for entry in os.listdir(child):
                        remove(child, entry)
                finally:
                    os.close(child)
                os.rmdir(name, dir_fd=directory)
            else:
                os.unlink(name, dir_fd=directory)
        try:
            remove(parent, leaf)
        except FileNotFoundError:
            pass
        finally:
            os.close(parent)

    def write_private(self, relative, body, control=None):
        with self.open_private(relative, 'wb') as stream:
            data = body.encode('utf-8') if isinstance(body, str) else body
            if control:
                control.write(stream, data, self.path / relative, count=False)
            else:
                stream.write(data)

    def write_json(self, relative, value, control=None, max_bytes=None):
        safe_relative(relative)
        body = (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode('utf-8')
        if max_bytes is not None and len(body) > max_bytes:
            raise LimitExceeded('metadata')
        if control:
            control.check()
        parts = relative.split('/')
        temporary = '/'.join(parts[:-1] + [parts[-1] + '.' + secrets.token_hex(8) + '.tmp'])
        created = False
        try:
            with self.open_private(temporary, 'xb') as stream:
                created = True
                if control:
                    control.write(stream, body, self.path / temporary, count=False)
                else:
                    stream.write(body)
                stream.flush()
                os.fsync(stream.fileno())
            self.replace(temporary, relative)
        finally:
            if created:
                try:
                    self.unlink(temporary)
                except ArchiveError:
                    pass

    def replace(self, source, target):
        source_parent = target_parent = None
        try:
            source_parent, source_leaf, _ = self._parent(source)
            target_parent, target_leaf, _ = self._parent(target)
            if self.descriptor is None:
                os.replace(self.path / source, self.path / target)
                return
            info = os.stat(source_leaf, dir_fd=source_parent, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ArchiveError('Only regular single-link files can be published.')
            os.rename(source_leaf, target_leaf, src_dir_fd=source_parent, dst_dir_fd=target_parent)
            try:
                os.fsync(target_parent)
            except OSError:
                pass
        finally:
            if source_parent is not None:
                os.close(source_parent)
            if target_parent is not None:
                os.close(target_parent)

    def link(self, source, target):
        source_parent = target_parent = None
        try:
            source_parent, source_leaf, _ = self._parent(source)
            target_parent, target_leaf, _ = self._parent(target)
            if self.descriptor is None:
                os.link(self.path / source, self.path / target)
                return
            info = os.stat(source_leaf, dir_fd=source_parent, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ArchiveError('Only regular single-link files can be published.')
            os.link(source_leaf, target_leaf, src_dir_fd=source_parent,
                    dst_dir_fd=target_parent, follow_symlinks=False)
            try:
                os.fsync(target_parent)
            except OSError:
                pass
        finally:
            if source_parent is not None:
                os.close(source_parent)
            if target_parent is not None:
                os.close(target_parent)

    def unlink(self, relative):
        parent, leaf, _ = self._parent(relative)
        if self.descriptor is None:
            try:
                (self.path / relative).unlink()
            except FileNotFoundError:
                pass
            return
        try:
            os.unlink(leaf, dir_fd=parent)
        except FileNotFoundError:
            pass
        finally:
            os.close(parent)

    def fsync(self):
        if self.descriptor is not None:
            try:
                os.fsync(self.descriptor)
            except OSError:
                pass


def write_private(path, body, control=None):
    with open_private(path, 'wb') as stream:
        data = body.encode('utf-8') if isinstance(body, str) else body
        if control:
            control.write(stream, data, path, count=False)
        else:
            stream.write(data)
