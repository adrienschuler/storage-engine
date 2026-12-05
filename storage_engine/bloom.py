"""A Bloom filter: `key in bloom` is False only for keys never added."""

from __future__ import annotations

import hashlib
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Collection, Iterator

BITS_PER_KEY = 10  # about 1% false positives


class BloomFilter:
    def __init__(self, keys: Collection[str], bits_per_key: int = BITS_PER_KEY) -> None:
        self._size = max(1, len(keys) * bits_per_key)
        self._hash_count = max(1, round(bits_per_key * math.log(2)))  # minimises false positives
        self._bits = bytearray(math.ceil(self._size / 8))
        for key in keys:
            for bit in self._positions(key):
                self._bits[bit // 8] |= 1 << bit % 8

    def __contains__(self, key: str) -> bool:
        return all(self._bits[bit // 8] & 1 << bit % 8 for bit in self._positions(key))

    def _positions(self, key: str) -> Iterator[int]:
        digest = hashlib.blake2b(key.encode(), digest_size=16).digest()
        first, second = int.from_bytes(digest[:8]), int.from_bytes(digest[8:])
        return ((first + i * second) % self._size for i in range(self._hash_count))
