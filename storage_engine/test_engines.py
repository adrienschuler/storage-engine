import json
import multiprocessing
import time
from functools import partial
from itertools import count

import pytest

from .appendlog import CHECKSUM
from .btree import CopyOnWriteBTree, WalBTree
from .hashindex import HashIndex
from .lsm import LSMTree

ENGINES = [
    pytest.param(HashIndex, id="hash index"),
    pytest.param(partial(LSMTree, memtable_limit=3, compact_at=3), id="lsm-tree"),
    pytest.param(WalBTree, id="b-tree with wal"),
    pytest.param(CopyOnWriteBTree, id="copy-on-write b-tree"),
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


def _put_until_killed(engine, directory, acknowledged):
    store = engine(directory)
    for n in count():
        store.put(f"user:{n:05}", str(n))
        acknowledged.value = n + 1


@pytest.mark.parametrize("make", ENGINES)
def test_every_acknowledged_write_survives_a_kill(make, tmp_path, opened):
    spawn = multiprocessing.get_context("spawn")
    acknowledged = spawn.Value("i", 0)
    writer = spawn.Process(target=_put_until_killed, args=(make, tmp_path, acknowledged))
    writer.start()
    while acknowledged.value < 300:  # past a few b-tree splits and lsm compactions
        assert writer.is_alive()
        time.sleep(0.001)
    writer.kill()
    writer.join()
    store, acked = opened(make, tmp_path), acknowledged.value
    assert [store.get(f"user:{n:05}") for n in range(acked)] == [str(n) for n in range(acked)]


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
    logged = sum(len(json.dumps([city, code])) + CHECKSUM + 2 for city, code in CITIES.items())
    assert store.bytes_written >= logged


def test_the_hash_index_writes_each_record_once(opened, tmp_path):
    store = opened(HashIndex, tmp_path)
    for city, code in CITIES.items():
        store.put(city, code)
    assert store.bytes_written == (tmp_path / "data.log").stat().st_size
