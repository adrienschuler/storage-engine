"""An append-only file of text lines, durable once `append` returns.

Each line carries a checksum: on open, the first line torn or corrupted by a crash is dropped with
everything after it.
"""

from __future__ import annotations

import os
import zlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

CHECKSUM = 8  # hex digits of a CRC-32, then a space


class AppendLog:
    def __init__(self, path: Path) -> None:
        created = not path.exists()
        self._file = path.open("a+b")
        if created:
            sync_directory(path.parent)
        self._file.seek(0)
        intact = 0
        for line in self._file:
            if not _intact(line):
                break
            intact += len(line)
        self._file.truncate(intact)
        self.bytes_written = 0

    def append(self, line: str) -> int:
        """The offset the line starts at."""
        offset = self._file.seek(0, os.SEEK_END)
        payload = line.encode()
        self.bytes_written += self._file.write(b"%08x %s\n" % (zlib.crc32(payload), payload))
        self._file.flush()
        os.fsync(self._file.fileno())
        return offset

    def read(self, offset: int) -> str:
        self._file.seek(offset)
        return self._file.readline()[CHECKSUM + 1 : -1].decode()

    def __iter__(self) -> Iterator[tuple[int, str]]:
        self._file.seek(0)
        offset = 0
        for line in self._file:
            yield offset, line[CHECKSUM + 1 : -1].decode()
            offset += len(line)

    def truncate(self) -> None:
        self._file.truncate(0)
        os.fsync(self._file.fileno())

    def close(self) -> None:
        self._file.close()


def sync_directory(directory: Path) -> None:
    """Makes the files created, renamed or removed in directory survive a crash."""
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _intact(line: bytes) -> bool:
    return line.endswith(b"\n") and line[:CHECKSUM] == b"%08x" % zlib.crc32(line[CHECKSUM + 1 : -1])
