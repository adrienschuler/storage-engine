import pytest

from .btree import META_PAGE, PAGE_SIZE, CopyOnWriteBTree, WalBTree


def _crash(pages):
    raise OSError("power lost")


def test_splits_cascade_up_to_a_new_root(opened, tmp_path):
    tree = opened(WalBTree, tmp_path, max_keys=3)
    for n in range(20):
        tree.put(f"{n:02}", str(n))
    root = tree._read(tree._root)
    assert not root.leaf
    assert tree._read(root.children[0]).leaf is False
    assert [tree.get(f"{n:02}") for n in range(20)] == [str(n) for n in range(20)]


def test_a_crash_after_the_wal_append_is_redone_on_open(opened, tmp_path, monkeypatch):
    tree = opened(WalBTree, tmp_path, max_keys=3)
    for city in ("brest", "lille", "lyon"):
        tree.put(city, city.upper())
    monkeypatch.setattr(tree, "_apply", _crash)
    with pytest.raises(OSError, match="power lost"):
        tree.put("metz", "METZ")
    reopened = opened(WalBTree, tmp_path, max_keys=3)
    assert [reopened.get(city) for city in ("brest", "lyon", "metz")] == ["BREST", "LYON", "METZ"]
    assert (tmp_path / "pages.wal").read_bytes() == b""


def test_a_wal_entry_torn_by_a_crash_is_ignored(opened, tmp_path):
    tree = opened(WalBTree, tmp_path)
    tree.put("lyon", "69")
    with (tmp_path / "pages.wal").open("a", encoding="utf-8") as wal:
        wal.write('{"1": "[[\\"lyon\\"], [\\"6')
    assert opened(WalBTree, tmp_path).get("lyon") == "69"


def test_copy_on_write_never_overwrites_a_live_page(opened, tmp_path):
    tree = opened(CopyOnWriteBTree, tmp_path)
    tree.put("lyon", "69")
    before = (tmp_path / "pages.db").read_bytes()
    tree.put("lyon", "69001")
    after = (tmp_path / "pages.db").read_bytes()
    assert after[PAGE_SIZE : len(before)] == before[PAGE_SIZE:]
    assert after[:PAGE_SIZE] != before[:PAGE_SIZE]


def test_a_copy_on_write_crash_before_the_root_switch_keeps_the_old_tree(opened, tmp_path, monkeypatch):
    tree = opened(CopyOnWriteBTree, tmp_path, max_keys=3)
    for city in ("brest", "lille", "lyon"):
        tree.put(city, city.upper())
    apply = tree._apply
    monkeypatch.setattr(tree, "_apply", lambda pages: _crash(pages) if META_PAGE in pages else apply(pages))
    with pytest.raises(OSError, match="power lost"):
        tree.put("metz", "METZ")
    reopened = opened(CopyOnWriteBTree, tmp_path, max_keys=3)
    assert [reopened.get(city) for city in ("brest", "lyon", "metz")] == ["BREST", "LYON", None]


def test_copy_on_write_switches_the_root_only_once_the_copies_are_on_disk(opened, tmp_path, monkeypatch):
    tree = opened(CopyOnWriteBTree, tmp_path)
    apply = tree._apply
    batches = []
    monkeypatch.setattr(tree, "_apply", lambda pages: batches.append(set(pages)) or apply(pages))
    tree.put("lyon", "69")
    assert batches[-1] == {META_PAGE}
    assert all(META_PAGE not in batch for batch in batches[:-1])


def test_a_node_too_big_for_its_page_is_refused(opened, tmp_path):
    with pytest.raises(ValueError, match="overflows a 4096-byte page"):
        opened(WalBTree, tmp_path).put("lyon", "6" * PAGE_SIZE)


def test_each_write_reaches_disk_twice_once_in_the_wal_once_in_its_pages(opened, tmp_path):
    tree = opened(WalBTree, tmp_path)
    before = tree.bytes_written
    tree.put("lyon", "69")
    written = tree.bytes_written - before
    assert written > 2 * 2 * PAGE_SIZE  # a leaf and the meta page, each logged then written


def test_a_copy_on_write_crash_during_the_first_commit_reopens_empty(opened, tmp_path, monkeypatch):
    apply = CopyOnWriteBTree._apply
    monkeypatch.setattr(
        CopyOnWriteBTree,
        "_apply",
        lambda tree, pages: _crash(pages) if META_PAGE in pages else apply(tree, pages),
    )
    with pytest.raises(OSError, match="power lost"):
        opened(CopyOnWriteBTree, tmp_path)
    monkeypatch.undo()
    assert opened(CopyOnWriteBTree, tmp_path).get("lyon") is None


def test_a_refused_write_leaves_no_half_split_page_for_the_next_one(opened, tmp_path):
    tree = opened(WalBTree, tmp_path, max_keys=2)
    for key in ("a", "b" + "x" * 2100, "c"):
        tree.put(key, "1")
    with pytest.raises(ValueError, match="overflows"):
        tree.put("b" + "y" * 2100, "1")
    tree.put("a2", "1")
    assert tree.get("c") == "1"
