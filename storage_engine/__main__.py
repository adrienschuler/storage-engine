"""The same workload through every engine: times, write amplification and the disk space left.

Write amplification is the bytes an engine wrote to disk over the bytes an append-only log with no index
writes for the same data, checksums included.
"""

from __future__ import annotations

import json
import random
import tempfile
import time
from functools import partial
from pathlib import Path

from .appendlog import CHECKSUM
from .btree import CopyOnWriteBTree, WalBTree
from .hashindex import HashIndex
from .lsm import LSMTree

ENGINES = {
    "hash index": HashIndex,
    "lsm-tree": partial(LSMTree, memtable_limit=100),
    "b-tree with wal": WalBTree,
    "copy-on-write b-tree": CopyOnWriteBTree,
}
KEYS = 1000
WRITES = 5000  # each key overwritten five times on average


def main() -> int:
    rng = random.Random(42)
    writes = [(f"user:{rng.randrange(KEYS):04}", f"{n:08}") for n in range(WRITES)]
    logged = sum(len(json.dumps(write)) + CHECKSUM + 2 for write in writes)  # checksum, space, newline
    print(f"{WRITES} writes over {KEYS} keys, then {KEYS} reads\n")
    print(f"{'engine':<22}{'write ms':>10}{'read ms':>10}{'write amp':>11}{'disk KiB':>10}")
    for name, engine in ENGINES.items():
        with tempfile.TemporaryDirectory() as directory:
            store = engine(Path(directory))
            start = time.perf_counter()
            for key, value in writes:
                store.put(key, value)
            written = time.perf_counter()
            for n in range(KEYS):
                store.get(f"user:{n:04}")
            read = time.perf_counter()
            store.close()
            disk = sum(path.stat().st_size for path in Path(directory).iterdir()) / 1024
        timings = f"{(written - start) * 1000:>10.0f}{(read - written) * 1000:>10.0f}"
        print(f"{name:<22}{timings}{store.bytes_written / logged:>11.1f}{disk:>10.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
