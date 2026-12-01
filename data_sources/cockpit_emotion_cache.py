"""Bounded, private component cache. Failure always means a cache miss.

No raw responses/credentials belong here. Callers must validate cached data
again. Files are individually atomic; a nonblocking lock bounds all writers.
"""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import uuid

# Four daily components, range membership, and independently verified pool
# omissions must fit together; 32 evicted progress as each new check arrived.
# This remains a hard cap with the same per-entry byte and private-file limits.
MAX_ENTRIES = 64
MAX_BYTES = 2_000_000
_NAME = re.compile(r'[0-9a-f]{64}\.json')
_TEMP = re.compile(r'[0-9a-f]{32}\.tmp')


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _private(info, directory=False):
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    return (kind(info.st_mode) and info.st_uid == os.getuid() and
            info.st_mode & 0o777 == (0o700 if directory else 0o600) and
            (directory or info.st_nlink == 1))


class ComponentCache:
    def __init__(self, root):
        self.root = Path(root).absolute()
        self._protected = set()

    def protect(self, key):
        """Keep active evidence from eviction this request; never extend TTL."""
        self._protected.add(hashlib.sha256(_json(key).encode()).hexdigest() + '.json')

    @contextmanager
    def _directory(self):
        # Open each ancestor without following symlinks, including races in a
        # parent. Never chmod an existing path or create arbitrary parent trees.
        fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
        try:
            parts = self.root.parts[1:]
            for i, part in enumerate(parts):
                if part in ('.', '..'): raise OSError('UNSAFE_CACHE')
                if i == len(parts) - 1:
                    try: os.mkdir(part, mode=0o700, dir_fd=fd)
                    except FileExistsError: pass
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd); fd = next_fd
            if not parts or not _private(os.fstat(fd), directory=True):
                raise OSError('UNSAFE_CACHE')
            yield fd
        finally:
            os.close(fd)

    def get(self, key, *, now, ttl):
        try:
            name = hashlib.sha256(_json(key).encode()).hexdigest() + '.json'
            with self._directory() as directory:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
                with os.fdopen(fd, 'rb') as stream:
                    info = os.fstat(stream.fileno())
                    if not _private(info) or info.st_size > MAX_BYTES: return None
                    raw = stream.read(MAX_BYTES + 1)
                if len(raw) > MAX_BYTES: return None
                record = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
                if not isinstance(record, dict) or record.get('key') != key or record.get('version') != 1:
                    return None
                saved = record.get('saved')
                lifetime = record.get('ttl')
                if (type(saved) not in (float, int) or not math.isfinite(saved) or
                        type(lifetime) not in (float, int) or not math.isfinite(lifetime) or
                        not 0 <= now - saved < min(ttl, lifetime)): return None
                return record.get('value')
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            return None

    def put(self, key, value, *, now, ttl):
        try:
            if not math.isfinite(now) or not math.isfinite(ttl) or ttl <= 0: return
            encoded = _json(dict(version=1, key=key, saved=now, ttl=ttl, value=value)).encode()
            if len(encoded) > MAX_BYTES: return
            name = hashlib.sha256(_json(key).encode()).hexdigest() + '.json'
            with self._directory() as directory:
                lock = os.open('.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK,
                               0o600, dir_fd=directory)
                try:
                    if not _private(os.fstat(lock)): return
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    # Bounded inspection even if the directory was corrupted.
                    with os.scandir(directory) as entries:
                        names = []
                        for entry in entries:
                            names.append(entry.name)
                            if len(names) > MAX_ENTRIES * 2 + 2: return
                    # With the sole writer lock held, matching temporary files
                    # can only be remnants of a killed earlier worker.
                    for candidate in names:
                        if _TEMP.fullmatch(candidate): os.unlink(candidate, dir_fd=directory)
                    records = [n for n in names if _NAME.fullmatch(n)]
                    if name not in records and len(records) >= MAX_ENTRIES:
                        candidates = [n for n in records if n not in self._protected]
                        if not candidates: return  # Verified source result still remains usable.
                        oldest = min(candidates, key=lambda n: os.stat(n, dir_fd=directory, follow_symlinks=False).st_mtime_ns)
                        os.unlink(oldest, dir_fd=directory)
                    temporary = uuid.uuid4().hex + '.tmp'
                    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                 0o600, dir_fd=directory)
                    try:
                        with os.fdopen(fd, 'wb') as stream:
                            stream.write(encoded)
                            stream.flush()
                            os.fsync(stream.fileno())
                        os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
                    finally:
                        try: os.unlink(temporary, dir_fd=directory)
                        except FileNotFoundError: pass
                finally:
                    os.close(lock)
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            pass
