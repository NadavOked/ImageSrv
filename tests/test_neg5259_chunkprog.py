"""#5259 (child of #5179) -- chunkprog.sh: how far into the data stream one drawer is, by the values it writes and prints.

chunk_stream_init (the total and the plan of a drawer from the manifest), chunk_stream_write (the durable bytes of one
partition from the fetch's state and the index), chunk_stream_pair / stream_json (the counters of the report) and
part_json (the first partition that is not whole). Mutation survivors of the existing tests are the reason this file
exists: each test below fails on a value when the line it names is neutralised (negative control: see the PR body).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from agentlib import agent_sources
from test_agent import BASH, posix

pytestmark = pytest.mark.skipif(shutil.which("jq") is None or (shutil.which(BASH) is None and not Path(BASH).exists()),
                                reason="needs jq and bash")

LIBS = agent_sources("sysinfo", "failmark", "progress", "chunkprog")
STUBS = ('_chunk_line() { awk -v n="$1" \'$1 == n\' "$CHUNK_STATE"; }; partition_node() { echo "/dev/$1$2"; }; ')


def _sh(tmp_path: Path, body: str) -> subprocess.CompletedProcess:
    (tmp_path / "run" / "targets" / "sda").mkdir(parents=True, exist_ok=True)
    pre = (f"export RUN_DIR={posix(tmp_path / 'run')!r} CHUNK_STATE={posix(tmp_path / 'state')!r} CHUNK_IDX={posix(tmp_path / 'idx')!r}; ")
    return subprocess.run([BASH, "-c", pre + LIBS + STUBS + body], capture_output=True, text=True, encoding="utf-8",
                          stdin=subprocess.DEVNULL, timeout=30, check=False)


def _t(tmp_path: Path, name: str = "sda") -> Path:
    return tmp_path / "run" / "targets" / name


def _w(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# --- chunk_stream_init --------------------------------------------------------------------------------------------

def _manifest(tmp_path: Path, parts, volumes=None) -> Path:
    m = {"partitions": parts}
    if volumes is not None:
        m["lvm"] = {"volumes": volumes}
    p = tmp_path / "manifest.json"
    p.write_text(json.dumps(m), encoding="utf-8")
    return p


def _init(tmp_path: Path, parts, volumes=None, dev: str = "sda") -> str:
    m = _manifest(tmp_path, parts, volumes)
    out = _sh(tmp_path, f"chunk_stream_init {posix(m)!r} {dev}; echo rc=$?")
    return out.stdout.strip()


def test_the_total_and_the_plan_are_the_sum_and_the_list_of_the_partitions_that_have_a_file(tmp_path):
    rc = _init(tmp_path, [{"index": 1, "file": "p1.pcl", "readback_bytes": 1000}, {"index": 2, "file": "", "readback_bytes": 77},
                          {"index": 3, "readback_bytes": 88}, {"index": 4, "file": "p4.pcl", "readback_bytes": 500}],
               volumes=[{"index": 7, "file": "p7.pcl", "readback_bytes": 200}])
    assert rc == "rc=0"
    assert (_t(tmp_path) / "stream_total").read_text() == "1700\n"
    assert (_t(tmp_path) / "part_plan").read_text() == "1 1000\n4 500\n7 200\n"
    assert not (_t(tmp_path) / "stream_total.new").exists() and not (_t(tmp_path) / "part_plan.new").exists()


@pytest.mark.parametrize("bad", [None, -5, 1.5, "12", True])
def test_a_partition_whose_size_is_not_a_whole_number_of_bytes_leaves_the_drawer_without_a_total_and_clears_the_old_one(tmp_path, bad):
    _w(_t(tmp_path) / "stream_total", "999\n")
    _w(_t(tmp_path) / "part_plan", "9 999\n")
    rc = _init(tmp_path, [{"index": 1, "file": "p1.pcl", "readback_bytes": 1000}, {"index": 2, "file": "p2.pcl", "readback_bytes": bad}])
    assert rc == "rc=1"
    assert not (_t(tmp_path) / "stream_total").exists() and not (_t(tmp_path) / "part_plan").exists()


def test_a_total_of_zero_is_no_total(tmp_path):
    _w(_t(tmp_path) / "stream_total", "999\n")
    rc = _init(tmp_path, [{"index": 1, "file": "p1.pcl", "readback_bytes": 0}])
    assert rc == "rc=1" and not (_t(tmp_path) / "stream_total").exists()


def test_a_manifest_with_no_partition_that_has_a_file_is_no_total(tmp_path):
    _w(_t(tmp_path) / "stream_total", "999\n")
    rc = _init(tmp_path, [{"index": 1, "file": "", "readback_bytes": 10}])
    assert rc == "rc=1" and not (_t(tmp_path) / "stream_total").exists()


def test_a_plan_that_could_not_be_written_is_not_left_stale_beside_the_new_total(tmp_path):
    _w(_t(tmp_path) / "part_plan", "9 999\n")
    (_t(tmp_path) / "part_plan.new").mkdir()                       # the plan's temporary name cannot be written
    _init(tmp_path, [{"index": 1, "file": "p1.pcl", "readback_bytes": 1000}])
    assert (_t(tmp_path) / "stream_total").read_text() == "1000\n"
    assert not (_t(tmp_path) / "part_plan").exists()


# --- chunk_stream_write -------------------------------------------------------------------------------------------

def _write(tmp_path: Path, state: str, idx_head: str = "H 0 0 100 0 0 0 450 5", *, total: bool = True) -> str | None:
    if total:
        _w(_t(tmp_path) / "stream_total", "5000\n")
    _w(tmp_path / "state", state)
    _w(tmp_path / "idx", idx_head + "\n")
    out = _sh(tmp_path, "chunk_stream_write sda 3; echo rc=$?")
    assert out.stdout.strip() == "rc=0", (out.stdout, out.stderr)
    f = _t(tmp_path) / "stream.3"
    return f.read_text() if f.exists() else None


def test_the_durable_bytes_are_the_chunks_times_their_size(tmp_path):
    assert _write(tmp_path, "/dev/sda3 ok 3 0-2\n") == "300\n"
    assert not (_t(tmp_path) / "tmp.stream.3").exists()


def test_when_the_last_chunk_is_durable_the_short_tail_is_taken_off(tmp_path):
    assert _write(tmp_path, "/dev/sda3 ok 5 0-4\n") == "450\n"      # 5 chunks of 100, the data ends at 450
    assert _write(tmp_path, "/dev/sda3 ok 4 0-3\n") == "400\n"


def test_the_last_range_is_the_one_that_says_whether_the_last_chunk_is_durable(tmp_path):
    assert _write(tmp_path, "/dev/sda3 ok 4 0-1,3-4\n") == "350\n"


def test_a_stream_that_is_exactly_whole_chunks_is_measured(tmp_path):
    assert _write(tmp_path, "/dev/sda3 ok 5 0-4\n", "H 0 0 100 0 0 0 500 5") == "500\n"


def test_nothing_durable_with_a_single_chunk_index_is_zero_not_a_negative_number(tmp_path):
    assert _write(tmp_path, "/dev/sda3 ok 0 -\n", "H 0 0 100 0 0 0 50 1") == "0\n"


def test_a_state_line_whose_count_cannot_be_the_chunks_it_lists_is_not_a_measurement(tmp_path):
    assert _write(tmp_path, "/dev/sda3 ok 0 0-0\n", "H 0 0 100 0 0 0 50 1") is None       # would be -50


@pytest.mark.parametrize("state", ["/dev/sda3 failed 3 0-2\n", "/dev/sda3 ok x 0-2\n", "/dev/sdb3 ok 3 0-2\n", ""])
def test_a_line_that_is_not_an_ok_line_with_a_count_of_this_drawer_writes_nothing(tmp_path, state):
    assert _write(tmp_path, state) is None


@pytest.mark.parametrize("head", ["H 0 0 x 0 0 0 450 5", "H 0 0 100 0 0 0 y 5", "H 0 0 100 0 0 0 450 z", "H 0 0 100 0 0 0 450 4"])
def test_an_index_whose_numbers_do_not_make_sense_writes_nothing(tmp_path, head):
    assert _write(tmp_path, "/dev/sda3 ok 3 0-2\n", head) is None       # the last: 4 chunks of 100 cannot hold 450 bytes


def test_a_drawer_without_a_total_is_not_measured(tmp_path):
    assert _write(tmp_path, "/dev/sda3 ok 3 0-2\n", total=False) is None


# --- chunk_stream_pair and stream_json ----------------------------------------------------------------------------

def _pair(tmp_path: Path, total: str | None, streams: dict[str, str], feed: bool = True) -> str:
    if total is not None:
        _w(_t(tmp_path) / "stream_total", total)
    for name, text in streams.items():
        _w(_t(tmp_path) / name, text)
    if feed:
        _w(_t(tmp_path) / "feed.bytes", "1\n")
    return _sh(tmp_path, "stream_json sda; echo").stdout.rstrip("\n")


def test_the_counters_are_the_sum_of_the_partitions_streams_and_the_total_in_the_order_written_then_total(tmp_path):
    assert _pair(tmp_path, "1000\n", {"stream.1": "300\n", "stream.2": "1\n400\n"}) == ',"stream_bytes_written":700,"stream_bytes_total":1000'


def test_a_stream_that_reached_the_total_is_still_a_measurement(tmp_path):
    assert _pair(tmp_path, "1000\n", {"stream.1": "1000\n"}) == ',"stream_bytes_written":1000,"stream_bytes_total":1000'


def test_more_than_the_whole_is_no_measurement_and_the_counters_are_null(tmp_path):
    assert _pair(tmp_path, "1000\n", {"stream.1": "1001\n"}) == ',"stream_bytes_written":null,"stream_bytes_total":null'


@pytest.mark.parametrize("total", ["0\n", "x\n", "", None])
def test_a_drawer_with_no_usable_total_reports_null_counters(tmp_path, total):
    assert _pair(tmp_path, total, {}) == ',"stream_bytes_written":null,"stream_bytes_total":null'


def test_a_file_that_is_not_a_partitions_stream_is_not_counted_and_an_empty_one_counts_as_zero(tmp_path):
    got = _pair(tmp_path, "1000\n", {"stream.1": "100\n", "stream.2": "", "stream.old": "900\n", "tmp.stream.3": "50\n"})
    assert got == ',"stream_bytes_written":100,"stream_bytes_total":1000'


def test_a_drawer_that_is_not_fed_by_the_chunk_engine_prints_nothing(tmp_path):
    assert _pair(tmp_path, "1000\n", {"stream.1": "300\n"}, feed=False) == ""


# --- part_json ----------------------------------------------------------------------------------------------------

PLAN = "1 1000\n2 500\n"


def _part(tmp_path: Path, plan: str = PLAN, state: str | None = "writing\n", streams: dict[str, str] | None = None) -> str:
    _w(_t(tmp_path) / "part_plan", plan)
    if state is not None:
        _w(_t(tmp_path) / "state", state)
    for name, text in (streams or {}).items():
        _w(_t(tmp_path) / name, text)
    return _sh(tmp_path, "part_json sda; echo").stdout.rstrip("\n")


def test_the_first_partition_that_is_not_whole_is_where_the_drawer_is(tmp_path):
    assert _part(tmp_path, streams={"stream.1": "1000\n", "stream.2": "100\n"}) == ',"part":{"idx":2,"in":100,"total":500}'
    assert _part(tmp_path, streams={"stream.1": "300\n"}) == ',"part":{"idx":1,"in":300,"total":1000}'


def test_a_partition_with_no_stream_yet_is_at_zero(tmp_path):
    assert _part(tmp_path) == ',"part":{"idx":1,"in":0,"total":1000}'


def test_a_stream_file_that_holds_no_number_is_zero_not_a_skip(tmp_path):
    assert _part(tmp_path, streams={"stream.1": "abc\n"}) == ',"part":{"idx":1,"in":0,"total":1000}'


def test_a_drawer_that_holds_all_of_its_partitions_is_in_none_of_them(tmp_path):
    assert _part(tmp_path, streams={"stream.1": "1000\n", "stream.2": "500\n"}) == ""


@pytest.mark.parametrize("state", ["done\n", "failed\n", "", None])
def test_a_drawer_that_is_not_writing_has_no_part(tmp_path, state):
    assert _part(tmp_path, state=state) == ""


def test_a_plan_line_that_is_not_two_numbers_ends_the_search_without_a_guess(tmp_path):
    assert _part(tmp_path, plan="x y\n1 1000\n") == ""


def test_the_state_of_the_drawer_before_is_not_the_state_of_this_one(tmp_path):
    _w(_t(tmp_path, "sda") / "part_plan", PLAN)
    _w(_t(tmp_path, "sda") / "state", "writing\n")
    _w(_t(tmp_path, "sdb") / "part_plan", PLAN)                     # sdb: a plan, and no state file
    out = _sh(tmp_path, 'part_json sda; echo; part_json sdb; echo "|end"')
    assert out.stdout.splitlines() == [',"part":{"idx":1,"in":0,"total":1000}', '|end'], (out.stdout, out.stderr)
