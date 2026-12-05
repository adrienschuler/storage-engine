from . import lsm
from .lsm import LSMTree


def _segments(directory):
    return sorted(path.name for path in directory.glob("*.sst"))


def _flushed(tree, *writes):
    for key, value in writes:
        if value is None:
            tree.delete(key)
        else:
            tree.put(key, value)
    tree.flush()


def test_a_tombstone_in_a_newer_segment_hides_the_older_value(opened, tmp_path):
    tree = opened(LSMTree, tmp_path, compact_at=10)
    _flushed(tree, ("city", "paris"))
    _flushed(tree, ("city", None))
    assert tree.get("city") is None


def test_compaction_keeps_the_newest_value_even_when_an_older_one_sorts_higher(opened, tmp_path):
    tree = opened(LSMTree, tmp_path, compact_at=10)
    _flushed(tree, ("city", "paris"), ("code", "zzz"))
    _flushed(tree, ("city", None), ("code", "aaa"))
    tree.compact()
    assert (tree.get("city"), tree.get("code")) == (None, "aaa")
    assert [path.name for path in tmp_path.glob("*.sst")] == ["000002.sst"]


def test_compaction_drops_deleted_keys_from_disk(opened, tmp_path):
    tree = opened(LSMTree, tmp_path, compact_at=10)
    _flushed(tree, ("lyon", "69"), ("paris", "75"))
    _flushed(tree, ("paris", None))
    tree.compact()
    assert list(tree._segments[0]) == [("lyon", "69")]


def test_compaction_removes_old_segments_oldest_first_each_durably(opened, tmp_path, monkeypatch):
    tree = opened(LSMTree, tmp_path, compact_at=10)
    _flushed(tree, ("paris", "75"))
    _flushed(tree, ("paris", None))
    synced = []
    monkeypatch.setattr(lsm, "sync_directory", lambda directory: synced.append(_segments(directory)))
    tree.compact()
    assert synced == [["000001.sst", "000002.sst"], ["000002.sst"]]


def test_a_flush_empties_the_memtable_log(opened, tmp_path):
    tree = opened(LSMTree, tmp_path)
    _flushed(tree, ("lyon", "69"))
    assert (tmp_path / "memtable.log").read_bytes() == b""
    assert opened(LSMTree, tmp_path)._memtable == {}


def test_reaching_compact_at_segments_compacts(opened, tmp_path):
    tree = opened(LSMTree, tmp_path, memtable_limit=1, compact_at=3)
    for city in ("lyon", "paris", "nantes"):
        tree.put(city, city.upper())
    assert len(tree._segments) == 1
    assert tree.get("lyon") == "LYON"


def test_a_table_left_half_written_by_a_crash_is_discarded_on_open(opened, tmp_path):
    (tmp_path / "000000.tmp").write_text('["lyon", "6', encoding="utf-8")
    assert opened(LSMTree, tmp_path).get("lyon") is None
    assert list(tmp_path.glob("*.tmp")) == []
