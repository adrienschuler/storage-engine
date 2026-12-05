import json
from functools import partial

import pytest

from .btree import CopyOnWriteBTree, WalBTree
from .hashindex import HashIndex
from .lsm import LSMTree

ENGINES = [
    pytest.param(HashIndex, id="hash index"),
    pytest.param(partial(LSMTree, memtable_limit=3, compact_at=3), id="lsm-tree"),
    pytest.param(partial(WalBTree, max_keys=3), id="b-tree with wal"),
    pytest.param(partial(CopyOnWriteBTree, max_keys=3), id="copy-on-write b-tree"),
]
CITIES = {"lyon": "69", "paris": "75", "nantes": "44", "lille": "59", "brest": "29", "nice": "06"}


@pytest.fixture(params=ENGINES)
def engine(request, tmp_path, opened):
    return partial(opened, request.param, tmp_path)


def test_a_missing_key_reads_none(engine):
    assert engine().get("paris") is None


def test_the_latest_put_wins(engine):
    store = engine()
    for city in ("paris", "lyon", "paris"):
        store.put("capital", city)
    assert store.get("capital") == "paris"


def test_a_delete_hides_every_earlier_put(engine):
    store = engine()
    for city, code in CITIES.items():
        store.put(city, code)
    store.put("paris", "75001")
    store.delete("paris")
    assert store.get("paris") is None
    assert store.get("lyon") == "69"


def test_every_key_survives_a_reopen(engine):
    store = engine()
    for city, code in CITIES.items():
        store.put(city, code)
    store.delete("nice")
    store.close()
    reopened = engine()
    assert {city: reopened.get(city) for city in CITIES} == {**CITIES, "nice": None}


def test_writes_survive_a_crash_without_close(engine):
    store = engine()
    for city, code in CITIES.items():
        store.put(city, code)
    assert {city: engine().get(city) for city in CITIES} == CITIES


def test_a_thousand_keys_in_random_order_read_back(engine):
    store = engine()
    keys = [f"user:{n * 7919 % 1000:04}" for n in range(1000)]
    for key in keys:
        store.put(key, key.upper())
    assert all(store.get(key) == key.upper() for key in keys)


def test_no_engine_writes_less_than_an_append_only_log(engine):
    store = engine()
    for city, code in CITIES.items():
        store.put(city, code)
    assert store.bytes_written >= sum(len(json.dumps([city, code])) + 1 for city, code in CITIES.items())


def test_the_hash_index_writes_each_record_once(opened, tmp_path):
    store = opened(HashIndex, tmp_path)
    for city, code in CITIES.items():
        store.put(city, code)
    assert store.bytes_written == (tmp_path / "data.log").stat().st_size
