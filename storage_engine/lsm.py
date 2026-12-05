"""A log-structured merge-tree.

Writes go to a memtable, appended to a log for crash recovery, and flush as the most recent SSTable
segment when it is full. Reads check the memtable, then segments newest first.
"""

from __future__ import annotations

import json
from heapq import merge
from typing import TYPE_CHECKING

from .appendlog import AppendLog, sync_directory
from .sstable import SSTable, write_sstable

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

MEMTABLE_LIMIT = 1000  # keys; real engines count megabytes
COMPACT_AT = 4  # segments


class LSMTree:
    def __init__(
        self, directory: Path, *, memtable_limit: int = MEMTABLE_LIMIT, compact_at: int = COMPACT_AT
    ) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        for partial in directory.glob("*.tmp"):
            partial.unlink()
        self._directory = directory
        self._memtable_limit = memtable_limit
        self._compact_at = compact_at
        self._segments = [SSTable(path) for path in sorted(directory.glob("*.sst"))]
        self._log = AppendLog(directory / "memtable.log")
        self._memtable: dict[str, str | None] = {}
        self._table_bytes = 0
        for _, line in self._log:
            key, value = json.loads(line)
            self._memtable[key] = value

    def put(self, key: str, value: str) -> None:
        self._write(key, value)

    def delete(self, key: str) -> None:
        self._write(key, None)

    def get(self, key: str) -> str | None:
        for table in (self._memtable, *reversed(self._segments)):
            try:
                return table[key]
            except KeyError:
                continue
        return None

    def flush(self) -> None:
        if not self._memtable:
            return
        self._segments.append(self._write_table(sorted(self._memtable.items())))
        self._memtable.clear()
        self._log.truncate()
        if len(self._segments) >= self._compact_at:
            self.compact()

    def compact(self) -> None:
        """Merges every segment into one; tombstones go too, as no older value is left to hide."""
        if len(self._segments) < 2:
            return
        merged = merge(*(_ranked(segment, -age) for age, segment in enumerate(self._segments)))
        compacted = self._write_table(_latest_live(merged))
        for segment in self._segments:  # oldest first, so a crash leaves the newest and their tombstones
            segment.path.unlink()
            sync_directory(self._directory)
        self._segments = [compacted]

    @property
    def bytes_written(self) -> int:
        return self._log.bytes_written + self._table_bytes

    def close(self) -> None:
        self._log.close()

    def _write(self, key: str, value: str | None) -> None:
        self._log.append(json.dumps([key, value]))
        self._memtable[key] = value
        if len(self._memtable) >= self._memtable_limit:
            self.flush()

    def _write_table(self, records: Iterable[tuple[str, str | None]]) -> SSTable:
        table = write_sstable(self._next_segment(), records)
        self._table_bytes += table.path.stat().st_size
        return table

    def _next_segment(self) -> Path:
        number = int(self._segments[-1].path.stem) + 1 if self._segments else 0
        return self._directory / f"{number:06}.sst"


def _ranked(segment: SSTable, rank: int) -> Iterator[tuple[str, int, str | None]]:
    for key, value in segment:
        yield key, rank, value


def _latest_live(records: Iterable[tuple[str, int, str | None]]) -> Iterator[tuple[str, str]]:
    previous = None
    for key, _, value in records:
        if key != previous and value is not None:
            yield key, value
        previous = key
