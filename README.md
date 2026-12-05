# storage-engine

The OLTP storage engines of *Designing Data-Intensive Applications*, 2nd edition, chapter 4 "Storage and
Retrieval", in plain Python with no dependencies.

| Module | Book section |
|---|---|
| `hashindex.py` | Storage and Indexing for OLTP: an append-only log with an in-memory hash map of byte offsets |
| `sstable.py`, `bloom.py` | The SSTable file format (sparse index over blocks), Bloom filters |
| `lsm.py` | Constructing and merging SSTables: memtable and its log, segments, tombstones, compaction |
| `btree.py` | B-Trees: `WalBTree` (pages overwritten in place, write-ahead log) and `CopyOnWriteBTree` (the LMDB variant) |

Every engine exposes `put`, `get`, `delete` and `close`, and survives a crash between any two writes.

```sh
make setup   # uv sync, prek hook
make check   # ruff, ty, taplo, pytest
make demo    # the same workload through every engine
```

Simplifications: keys and values are strings stored as JSON lines; nodes hold at most `MAX_KEYS` keys
instead of filling pages by bytes; compaction merges every segment at once; deleted B-tree pages are
never merged or reused.
