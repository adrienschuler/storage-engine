"""B-trees of fixed-size pages on disk, in their two crash-safe variants.

Leaves hold keys and values, branches hold boundary keys and child page numbers. Deletes leave pages
underfull; real B-trees merge them.
"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .appendlog import AppendLog, sync_directory

if TYPE_CHECKING:
    from pathlib import Path

PAGE_SIZE = 4096
MAX_KEYS = 64  # per page; real B-trees fill pages by bytes
META_PAGE = 0  # holds the root's page number


@dataclass(slots=True)
class Node:
    keys: list[str] = field(default_factory=list)
    values: list[str] = field(default_factory=list)
    children: list[int] = field(default_factory=list)

    @property
    def leaf(self) -> bool:
        return not self.children


class BTree(ABC):
    """The lookup and split logic both variants share; they differ in how pages reach disk."""

    def __init__(self, directory: Path, *, max_keys: int = MAX_KEYS) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "pages.db"
        if not path.exists():
            path.touch()
            sync_directory(directory)
        self._file = path.open("r+b")
        self._max_keys = max_keys
        self._dirty: dict[int, bytes] = {}
        self._page_bytes = 0
        self._recover(directory)
        self._page_count = self._file.seek(0, os.SEEK_END) // PAGE_SIZE
        if meta := self._read_page(META_PAGE).strip(b"\0"):
            self._root: int = json.loads(meta)["root"]
        else:  # a new file, or one whose first commit never wrote its meta page
            self._page_count = 1
            self._root = self._store(None, Node())
            self._commit()

    def put(self, key: str, value: str) -> None:
        self._update(key, value)

    def delete(self, key: str) -> None:
        self._update(key, None)

    def get(self, key: str) -> str | None:
        node = self._read(self._root)
        while not node.leaf:
            node = self._read(node.children[bisect_right(node.keys, key)])
        i = bisect_left(node.keys, key)
        return node.values[i] if i < len(node.keys) and node.keys[i] == key else None

    @property
    def bytes_written(self) -> int:
        return self._page_bytes

    def close(self) -> None:
        self._file.close()

    def _update(self, key: str, value: str | None) -> None:
        self._dirty = {}  # a write refused midway leaves pages the next one must not commit
        root, split = self._insert(self._root, key, value)
        if split:
            boundary, right = split
            root = self._store(None, Node(keys=[boundary], children=[root, right]))
        self._root = root
        self._commit()

    def _insert(self, number: int, key: str, value: str | None) -> tuple[int, tuple[str, int] | None]:
        """The page now holding this node, and its new right sibling's boundary key and page on a split."""
        node = self._read(number)
        if node.leaf:
            _set(node, key, value)
        else:
            i = bisect_right(node.keys, key)
            node.children[i], split = self._insert(node.children[i], key, value)
            if split:
                node.keys.insert(i, split[0])
                node.children.insert(i + 1, split[1])
        if len(node.keys) <= self._max_keys:
            return self._store(number, node), None
        boundary, right = _split(node)
        return self._store(number, node), (boundary, self._store(None, right))

    def _allocate(self) -> int:
        self._page_count += 1
        return self._page_count - 1

    @abstractmethod
    def _recover(self, directory: Path) -> None: ...

    @abstractmethod
    def _page_for(self, number: int | None) -> int:
        """Where a node read from page `number`, or a new node when None, gets written."""

    @abstractmethod
    def _commit(self) -> None: ...

    def _store(self, number: int | None, node: Node) -> int:
        number = self._page_for(number)
        self._dirty[number] = _encode(json.dumps([node.keys, node.values, node.children]))
        return number

    def _take_pages(self) -> dict[int, bytes]:
        """The pages this write changed, the meta page included."""
        self._dirty[META_PAGE] = _encode(json.dumps({"root": self._root}))
        pages, self._dirty = self._dirty, {}
        return pages

    def _apply(self, pages: dict[int, bytes]) -> None:
        for number, page in sorted(pages.items()):
            self._file.seek(number * PAGE_SIZE)
            self._page_bytes += self._file.write(page)
        self._file.flush()
        os.fsync(self._file.fileno())

    def _read(self, number: int) -> Node:
        keys, values, children = json.loads(self._read_page(number))
        return Node(keys, values, children)

    def _read_page(self, number: int) -> bytes:
        self._file.seek(number * PAGE_SIZE)
        return self._file.read(PAGE_SIZE)


class WalBTree(BTree):
    """Overwrites pages in place, after logging them to a write-ahead log.

    A crash mid-split is redone from the log on open instead of leaving a torn page.
    """

    @property
    def bytes_written(self) -> int:
        return super().bytes_written + self._wal.bytes_written

    def close(self) -> None:
        super().close()
        self._wal.close()

    def _recover(self, directory: Path) -> None:
        self._wal = AppendLog(directory / "pages.wal")
        for _, line in self._wal:
            self._apply({int(number): page.encode() for number, page in json.loads(line).items()})
        self._wal.truncate()

    def _page_for(self, number: int | None) -> int:
        return self._allocate() if number is None else number

    def _commit(self) -> None:
        pages = self._take_pages()
        self._wal.append(json.dumps({number: page.decode() for number, page in pages.items()}))
        self._apply(pages)
        self._wal.truncate()


class CopyOnWriteBTree(BTree):
    """Copies the pages a write changes instead of overwriting them, as LMDB does.

    A write copies the pages on its path to fresh ones, then one meta page write switches the root, so
    a crash leaves the old tree whole and no log is needed. That meta write is assumed atomic, being
    smaller than a disk sector; LMDB alternates two meta pages instead, and keeps a free list to reuse
    the replaced pages this tree leaves as garbage.
    """

    def _recover(self, directory: Path) -> None:
        pass

    def _page_for(self, number: int | None) -> int:
        return self._allocate()

    def _commit(self) -> None:
        pages = self._take_pages()
        meta = {META_PAGE: pages.pop(META_PAGE)}
        self._apply(pages)
        self._apply(meta)


def _set(leaf: Node, key: str, value: str | None) -> None:
    i = bisect_left(leaf.keys, key)
    found = i < len(leaf.keys) and leaf.keys[i] == key
    if value is None:
        if found:
            del leaf.keys[i], leaf.values[i]
    elif found:
        leaf.values[i] = value
    else:
        leaf.keys.insert(i, key)
        leaf.values.insert(i, value)


def _split(node: Node) -> tuple[str, Node]:
    """Halves node in place; returns the boundary key and the right half."""
    middle = len(node.keys) // 2
    if node.leaf:
        right = Node(node.keys[middle:], node.values[middle:])
        del node.keys[middle:], node.values[middle:]
        return right.keys[0], right
    boundary = node.keys[middle]
    right = Node(keys=node.keys[middle + 1 :], children=node.children[middle + 1 :])
    del node.keys[middle:], node.children[middle + 1 :]
    return boundary, right


def _encode(text: str) -> bytes:
    page = text.encode()
    if len(page) > PAGE_SIZE:
        raise ValueError(f"node of {len(page)} bytes overflows a {PAGE_SIZE}-byte page")
    return page.ljust(PAGE_SIZE)
