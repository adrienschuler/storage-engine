from .appendlog import AppendLog


def test_a_line_torn_by_a_crash_is_dropped_on_open(opened, tmp_path):
    path = tmp_path / "data.log"
    opened(AppendLog, path).append('["lyon", "69"]')
    with path.open("ab") as file:
        file.write(b'00000000 ["paris", "7')
    log = opened(AppendLog, path)
    log.append('["nantes", "44"]')
    assert [line for _, line in log] == ['["lyon", "69"]', '["nantes", "44"]']


def test_a_line_reads_back_from_its_offset(opened, tmp_path):
    log = opened(AppendLog, tmp_path / "data.log")
    log.append('["lyon", "69"]')
    offset = log.append('["paris", "75"]')
    assert log.read(offset) == '["paris", "75"]'


def test_a_line_failing_its_checksum_is_dropped_with_everything_after_it(opened, tmp_path):
    path = tmp_path / "data.log"
    log = opened(AppendLog, path)
    log.append('["lyon", "69"]')
    log.close()
    with path.open("ab") as file:
        file.write(b"\0" * 10 + b"\n")
    assert [line for _, line in opened(AppendLog, path)] == ['["lyon", "69"]']
