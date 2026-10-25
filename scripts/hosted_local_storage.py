"""Private local storage for the same immutable hosted workflow contract.

For an explicitly selected local run when cloud storage is unavailable. Records
and media never overwrite earlier attempts. Every path is resolved relative to a
private root using directory descriptors; symlinks and traversal are rejected.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import stat


class LocalFileStore:
    def __init__(self, directory):
        self.root = Path(directory).expanduser().absolute()
        if self.root.is_symlink():
            raise ValueError('Local store root cannot be a symlink.')
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not self.root.is_dir():
            raise ValueError('Local store root must be a directory.')
        os.chmod(self.root, 0o700)

    @staticmethod
    def _parts(path, *, prefix=False):
        if not isinstance(path, str) or '\x00' in path or '\\' in path or path.startswith('/'):
            raise ValueError('Expected a relative storage path.')
        value = path[:-1] if prefix and path.endswith('/') else path
        if prefix and not value:
            return []
        parts = value.split('/')
        if any(part in {'', '.', '..'} or part.startswith('.pending-') for part in parts):
            raise ValueError('Storage path contains an unsafe component.')
        return parts

    @contextmanager
    def _root_fd(self):
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            yield fd
        finally:
            os.close(fd)

    @contextmanager
    def _parent(self, path, *, create=False):
        parts = self._parts(path)
        with self._root_fd() as root:
            fd = os.dup(root)
            try:
                for name in parts[:-1]:
                    if create:
                        try:
                            os.mkdir(name, 0o700, dir_fd=fd)
                        except FileExistsError:
                            pass
                    child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                    os.close(fd)
                    fd = child
                yield fd, parts[-1]
            finally:
                os.close(fd)

    @contextmanager
    def _read(self, path):
        with self._parent(path) as (parent, name):
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                os.close(fd)
                raise ValueError('Storage objects must be regular files.')
            with os.fdopen(fd, 'rb') as source:
                yield source

    def get(self, path):
        try:
            with self._read(path) as source:
                return json.load(source)
        except FileNotFoundError:
            return None

    def _publish(self, path, writer):
        with self._parent(path, create=True) as (parent, name):
            temporary = '.pending-'+secrets.token_hex(16)
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=parent)
            try:
                with os.fdopen(fd, 'wb') as destination:
                    writer(destination)
                    destination.flush()
                    os.fsync(destination.fileno())
                try:
                    os.link(temporary, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
                except FileExistsError:
                    existing = os.stat(name, dir_fd=parent, follow_symlinks=False)
                    if not stat.S_ISREG(existing.st_mode):
                        raise ValueError('Existing storage object is not a regular file.')
                    return False
                os.fsync(parent)
                return True
            finally:
                os.unlink(temporary, dir_fd=parent)

    def create(self, path, value):
        encoded = json.dumps(value, allow_nan=False).encode()
        return self._publish(path, lambda destination: destination.write(encoded))

    def paths(self, prefix):
        self._parts(prefix, prefix=True)
        paths = []
        with self._root_fd() as root:
            for folder, directories, files, fd in os.fwalk('.', dir_fd=root, follow_symlinks=False):
                visible_files = []
                for name in [*directories, *files]:
                    if name.startswith('.pending-'):
                        continue
                    try:
                        mode = os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode
                    except FileNotFoundError:
                        # Another request may finish an atomic publish or delete
                        # media between directory enumeration and this stat.
                        continue
                    if stat.S_ISLNK(mode):
                        raise ValueError('Symlinks are not allowed inside local storage.')
                    if name in files:
                        visible_files.append(name)
                relative = '' if folder == '.' else folder[2:]+'/'
                for name in visible_files:
                    path = relative+name
                    if path.startswith(prefix):
                        paths.append(path)
        return sorted(paths)

    def download(self, path, destination, max_bytes):
        destination = Path(destination)
        count, created = 0, False
        try:
            with self._read(path) as source, destination.open('xb') as output:
                created = True
                os.chmod(destination, 0o600)
                for block in iter(lambda: source.read(1024 * 1024), b''):
                    count += len(block)
                    if count > max_bytes:
                        raise ValueError('Stored media exceeds the permitted size.')
                    output.write(block)
        except Exception:
            if created:
                destination.unlink(missing_ok=True)
            raise
        return count

    def put_file(self, path, source, content_type):
        # Content type is carried by the workflow's immutable artifact manifest.
        source = Path(source)
        if source.is_symlink() or not source.is_file():
            raise ValueError('Artifact source must be a regular file.')
        def copy(destination):
            with source.open('rb') as original:
                for block in iter(lambda: original.read(1024 * 1024), b''):
                    destination.write(block)
        if not self._publish(path, copy):
            raise FileExistsError('Stored media cannot be overwritten.')

    def read_range(self, path, start, end):
        if type(start) is not int or type(end) is not int or not 0 <= start <= end:
            raise ValueError('Invalid byte range.')
        with self._read(path) as source:
            source.seek(start)
            data = source.read(end-start+1)
        if len(data) != end-start+1:
            raise ValueError('Stored media length differs from its manifest.')
        return data

    def delete(self, path):
        try:
            with self._parent(path) as (parent, name):
                existing = os.stat(name, dir_fd=parent, follow_symlinks=False)
                if not stat.S_ISREG(existing.st_mode):
                    raise ValueError('Only regular storage files can be deleted.')
                os.unlink(name, dir_fd=parent)
                os.fsync(parent)
        except FileNotFoundError:
            pass
