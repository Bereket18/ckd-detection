"""Shared helpers for tests that need to see what the code does to the disk."""

from __future__ import annotations

import builtins
import hashlib
import io
import os
from pathlib import Path


class FileWriteWatcher:
    """Record any attempt to open a file for writing.

    ``open``, ``io.open`` and ``os.open`` are all patched because libraries use
    different doors. Reads are allowed; the tests that use this only claim that
    a request path writes nothing.
    """

    def __init__(self) -> None:
        self.writes: list[tuple[str, str]] = []

    def __enter__(self):
        self._open = builtins.open
        self._io_open = io.open
        self._os_open = os.open

        def tracked_open(file, mode="r", *args, **kwargs):
            if any(flag in mode for flag in ("w", "a", "x", "+")):
                self.writes.append((str(file), mode))
            return self._open(file, mode, *args, **kwargs)

        def tracked_io_open(file, mode="r", *args, **kwargs):
            if any(flag in mode for flag in ("w", "a", "x", "+")):
                self.writes.append((str(file), mode))
            return self._io_open(file, mode, *args, **kwargs)

        def tracked_os_open(path, flags, *args, **kwargs):
            write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
            if flags & write_flags:
                self.writes.append((str(path), f"flags={flags}"))
            return self._os_open(path, flags, *args, **kwargs)

        builtins.open = tracked_open
        io.open = tracked_io_open
        os.open = tracked_os_open
        return self

    def __exit__(self, *exc_info):
        builtins.open = self._open
        io.open = self._io_open
        os.open = self._os_open
        return False


def tree_digest(root: Path) -> dict[str, str]:
    """Relative path -> sha256 for every file under ``root`` (empty if absent)."""
    if not root.exists():
        return {}
    digest = {}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        digest[path.relative_to(root).as_posix()] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
    return digest


def snapshot(path: Path):
    """Directory trees by content hash; single files by mtime and size."""
    if path.is_dir():
        return tree_digest(path)
    stat = path.stat()
    return (stat.st_mtime_ns, stat.st_size)
