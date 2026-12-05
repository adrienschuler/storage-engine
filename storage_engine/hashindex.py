"""The chapter's first store: an append-only log and an in-memory hash map of byte offsets.

The map points each key to its latest value's offset; it is rebuilt by a scan on open and must fit in
memory, and the log never shrinks.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from .appendlog import AppendLog

if TYPE_CHECKING:
    from pathlib import Path


class HashIndex:
    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self._log = AppendLog(directory / "data.log")
        self._offsets: dict[str, int] = {}
        for offset, line in self._log:
            key, value = json.loads(line)
            self._index(key, value, offset)

    def put(self, key: str, value: str) -> None:
        self._index(key, value, self._log.append(json.dumps([key, value])))

    def delete(self, key: str) -> None:
        self._index(key, None, self._log.append(json.dumps([key, None])))

    def get(self, key: str) -> str | None:
        if (offset := self._offsets.get(key)) is None:
            return None
        _, value = json.loads(self._log.read(offset))
        return value

    @property
    def bytes_written(self) -> int:
        return self._log.bytes_written

    def close(self) -> None:
        self._log.close()

    def _index(self, key: str, value: str | None, offset: int) -> None:
        if value is None:
            self._offsets.pop(key, None)
        else:
            self._offsets[key] = offset
