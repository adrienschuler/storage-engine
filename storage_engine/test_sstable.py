import pytest

from .sstable import BLOCK_RECORDS, write_sstable

CITIES = sorted({f"city-{n:03}": f"{n:05}" for n in range(3 * BLOCK_RECORDS)}.items())


def test_a_key_in_any_block_is_found(tmp_path):
    table = write_sstable(tmp_path / "000000.sst", CITIES)
    assert all(table[key] == value for key, value in CITIES)


@pytest.mark.parametrize(
    "key",
    [
        pytest.param("aaa", id="before the first key"),
        pytest.param("city-0165", id="between two keys"),
        pytest.param("zzz", id="after the last key"),
    ],
)
def test_an_absent_key_raises_key_error(tmp_path, key):
    table = write_sstable(tmp_path / "000000.sst", CITIES)
    with pytest.raises(KeyError):
        table[key]


def test_a_tombstone_reads_as_none_not_as_absent(tmp_path):
    table = write_sstable(tmp_path / "000000.sst", [("lyon", "69"), ("paris", None)])
    assert table["paris"] is None


def test_iteration_yields_records_in_key_order(tmp_path):
    table = write_sstable(tmp_path / "000000.sst", CITIES)
    assert list(table) == CITIES
