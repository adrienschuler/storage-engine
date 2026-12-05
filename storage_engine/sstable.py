"""A Sorted String Table: an immutable file of key-value records, sorted, each key once.

A None value is a tombstone. The sparse index and Bloom filter are rebuilt by one scan on open; real
SSTables store them in the file.
"""

from __future__ import annotations

import json
import os
from bisect import bisect_right
from itertools import islice
from typing import TYPE_CHECKING

from .appendlog import sync_directory
from .bloom import BloomFilter

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

BLOCK_RECORDS = 16  # records per block, each indexed by its first key


def write_sstable(path: Path, records: Iterable[tuple[str, str | None]]) -> SSTable:
    """The records must come sorted by key; a reader never sees a half-written table."""
    partial = path.with_suffix(".tmp")
    with partial.open("w", encoding="utf-8") as file:
        file.writelines(json.dumps(record) + "\n" for record in records)
        file.flush()
        os.fsync(file.fileno())
    partial.replace(path)
    sync_directory(path.parent)
    return SSTable(path)


class SSTable:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._block_keys: list[str] = []
        self._block_offsets: list[int] = []
        keys: list[str] = []
        offset = 0
        with path.open("rb") as file:
            for n, line in enumerate(file):
                key, _ = json.loads(line)
                keys.append(key)
                if n % BLOCK_RECORDS == 0:
                    self._block_keys.append(key)
                    self._block_offsets.append(offset)
                offset += len(line)
        self._bloom = BloomFilter(keys)

    def __getitem__(self, key: str) -> str | None:
        block = bisect_right(self._block_keys, key) - 1
        if key not in self._bloom or block < 0:
            raise KeyError(key)
        with self.path.open("rb") as file:
            file.seek(self._block_offsets[block])
            for line in islice(file, BLOCK_RECORDS):
                found, value = json.loads(line)
                if found == key:
                    return value
                if found > key:
                    break
        raise KeyError(key)

    def __iter__(self) -> Iterator[tuple[str, str | None]]:
        with self.path.open("rb") as file:
            for line in file:
                key, value = json.loads(line)
                yield key, value
