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
make check   # ruff, ty, pytest
make demo    # the same workload through every engine
```

## Hash index

```mermaid
flowchart LR
    put["put(key, value)"] -->|append| log[(data.log)]
    put -->|"key → offset"| map{{hash map in memory}}
    get["get(key)"] --> map -->|seek offset| log
```

## LSM-tree

```mermaid
flowchart LR
    put["put / delete"] -->|append| wal[(memtable.log)]
    put --> mem[memtable]
    mem -->|"full: flush sorted, empty the log"| sst[("SSTable segments")]
    sst -->|"at 4 segments: merge into one"| sst
    get["get(key)"] --> mem -->|miss| bloom{{"Bloom filter, newest segment first"}}
    bloom -->|maybe present| index["sparse index → one block"] --> sst
```

## B-tree with write-ahead log

```mermaid
flowchart LR
    put["put / delete"] -->|"1. log the changed pages"| wal[(pages.wal)]
    put -->|"2. overwrite them in place"| db[(pages.db)]
    put -->|"3. empty the log"| wal
    wal -.->|"on open: redo"| db
```

## Copy-on-write B-tree

```mermaid
flowchart TB
    meta[meta page] -.->|before| old[old root] --> a[leaf A] & b[leaf B]
    meta -->|"after, one atomic write"| new[new root] --> a & b2["leaf B, copied and changed"]
```

Simplifications:

- Keys and values are strings, encoded as JSON.
- The hash index's log is never compacted, and LSM compaction merges every segment at once.
- SSTables rebuild their sparse index and Bloom filter on open instead of storing them.
- A full B-tree node splits into halves by key count, so a few large records can still overflow a page;
  real B-trees move large values to overflow pages.
- Underfull B-tree pages are never merged, and the copy-on-write tree never reuses the pages it replaces.
