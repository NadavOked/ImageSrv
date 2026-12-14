"""#5319 -- negative control for `server/core/progress_view.py`, `tasks.py`, `touch.py` and `version.py`: direct behavioural
tests for what the existing tests (which reach them through the capture routes and the hot paths) do not pin.

* progress_view: the source-block axis is read only from a single target whose three numbers are real ints inside their
  bounds (a bool is not an int here); the "partition K of M" pair is dropped on its own when it contradicts, the percent
  stays; a missing column is "no progress", not an error; `bytes_total` 0 reads as `None`.
* tasks: the token is 48 hex characters; the staging folder is a single path component directly under the real library root
  (a symlink that leads out is refused); only a failed *capture* discards its staging; the open task of a machine is the
  oldest pending or running one, with exactly the interface-3 fields; a task is claimed only with its own token.
* touch: the escaping, the field rules (`None` is not written, `0` and empty are), `ms=unknown`, `timed` on success and on
  any exception, and the `Meter` window (a line only on the first call at or after the window, then reset; `bytes` and
  `open_max` only when given).
* version: read once.

Equivalent, and not tested (each mutant ran and survived):
* `progress_view.capture_progress`: `targets[0]` -> `targets[-1]` -- there is exactly one target on that branch.
* `tasks.staging_dir`: dropping either half of `startswith(root + os.sep) or dirname(full) != root` -- `dirname(full) == root`
  implies the prefix, and the prefix check is the belt for the day the rule above it is widened (its own docstring).
* `tasks.discard_failed_staging`: `row["id"]` -> `task_id` -- the row was selected by that id.
* `tasks.claim_task`: `if not token` -> `if token is None`, and dropping `or not row["token"]` -- each guard is covered by
  the other plus the comparison (an empty token never equals a non-empty one, and `""` against `""` meets the second).
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import types
from pathlib import Path

import pytest

from server.core import progress_view, tasks, touch, version

# --- progress_view ---------------------------------------------------------------------------------------------------


def row(targets=None, written=0, total=None, **extra):
    import json
    data = {"bytes_written": written, "bytes_total": total}
    if targets is not None:
        data["targets_json"] = targets if isinstance(targets, str) else json.dumps(targets)
    data.update(extra)
    return data


def source(**overrides):
    base = {"partition": 2, "blocks_read": 5, "blocks_total": 10}
    base.update(overrides)
    return base


def progress_of(candidate):
    return progress_view.capture_progress(row([{"source_progress": candidate}]))["source_progress"]


def test_a_row_without_targets_or_totals_is_no_progress_not_an_error():
    assert progress_view.capture_progress({}) == {"bytes_written": 0, "bytes_total": None, "source_progress": None}
    assert progress_view.capture_progress(row(None, 7, 0)) == {"bytes_written": 7, "bytes_total": None, "source_progress": None}
    for empty in ("[]", "", None):
        assert progress_view.capture_progress(row(empty))["source_progress"] is None


def test_the_totals_are_passed_through_and_a_zero_total_is_none():
    assert progress_view.capture_progress(row([], 5, 100))["bytes_written"] == 5
    assert progress_view.capture_progress(row([], 5, 100))["bytes_total"] == 100
    assert progress_view.capture_progress(row([], 0, 0))["bytes_total"] is None


def test_a_sqlite_row_missing_the_column_reads_as_the_default():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    plain = conn.execute("SELECT 5 AS bytes_written").fetchone()
    assert progress_view.capture_progress(plain) == {"bytes_written": 5, "bytes_total": None, "source_progress": None}
    assert progress_view._field(None, "x", "dflt") == "dflt"
    assert progress_view._field({"x": 0}, "x", "dflt") == 0
    assert progress_view._field({}, "x") is None


def test_a_single_valid_target_gives_the_source_axis():
    assert progress_of(source()) == {"partition": 2, "blocks_read": 5, "blocks_total": 10}


def test_two_targets_or_a_non_dict_candidate_give_no_source_axis():
    two = row([{"source_progress": source()}, {"source_progress": source()}])
    assert progress_view.capture_progress(two)["source_progress"] is None
    for bad in (None, "x", [1], 5):
        assert progress_of(bad) is None


@pytest.mark.parametrize("override", [
    {"partition": 0}, {"partition": 129}, {"partition": -1}, {"partition": True}, {"partition": 2.0}, {"partition": "2"},
    {"partition": None}, {"blocks_read": -1}, {"blocks_read": 11}, {"blocks_read": True}, {"blocks_read": 1.5},
    {"blocks_total": 0}, {"blocks_total": 9007199254740992}, {"blocks_total": "10"}, {"blocks_total": None},
    {"blocks_total": 4, "blocks_read": 5}, {"blocks_total": 0, "blocks_read": 0}])
def test_a_source_axis_outside_its_bounds_or_of_the_wrong_type_is_dropped(override):
    assert progress_of(source(**override)) is None


@pytest.mark.parametrize("override", [
    {"partition": 1}, {"partition": 128}, {"blocks_read": 0}, {"blocks_read": 10}, {"blocks_total": 9007199254740991, "blocks_read": 9007199254740991}])
def test_the_bounds_themselves_are_valid(override):
    assert progress_of(source(**override)) is not None


def test_a_missing_key_drops_the_source_axis():
    for key in ("partition", "blocks_read", "blocks_total"):
        candidate = source()
        del candidate[key]
        assert progress_of(candidate) is None


def test_partition_k_of_m_is_added_only_when_both_are_consistent_ints():
    both = progress_of(source(partition_seq=3, partitions_total=4))
    assert both == {"partition": 2, "blocks_read": 5, "blocks_total": 10, "partition_seq": 3, "partitions_total": 4}
    assert progress_of(source(partition_seq=4, partitions_total=4))["partition_seq"] == 4
    assert progress_of(source(partition_seq=1, partitions_total=128))["partitions_total"] == 128
    for seq, count in ((0, 4), (5, 4), (1, 129), (True, 4), (1, True), (1.0, 4), (None, 4), (1, None), ("1", 4)):
        kept = progress_of(source(partition_seq=seq, partitions_total=count))
        assert kept == {"partition": 2, "blocks_read": 5, "blocks_total": 10}, (seq, count)       # the percent stays
    assert progress_of(source(partition_seq=2)) == {"partition": 2, "blocks_read": 5, "blocks_total": 10}


# --- tasks -------------------------------------------------------------------------------------------------------------


def test_a_token_is_48_hex_characters_and_never_repeats():
    tokens = {tasks.new_token() for _ in range(20)}
    assert len(tokens) == 20 and all(re.fullmatch(r"[0-9a-f]{48}", t) for t in tokens)
    assert tasks.TOKEN_BYTES == 24


def test_the_origin_is_the_channel_the_server_marked_and_defaults_to_console():
    assert tasks.request_origin(types.SimpleNamespace(state=types.SimpleNamespace())) == "console"
    assert tasks.request_origin(types.SimpleNamespace(state=types.SimpleNamespace(task_origin="build_gui"))) == "build_gui"
    assert (tasks.ORIGIN_CONSOLE, tasks.ORIGIN_BUILD_GUI) == ("console", "build_gui")


def test_the_fixed_vocabulary_is_what_the_agent_and_the_console_use():
    assert tasks.OPEN_STATES == ("pending", "running")
    assert tasks.CAPTURE_STAGES == ("ntfs_check", "shrink", "stream", "restore_size", "verify")
    assert tasks.TOKEN_HEADER == "X-Imagesrv-Task-Token"


def test_a_task_id_is_one_path_component_under_the_real_library_root(tmp_path):
    assert tasks.staging_dir(tmp_path, "tsk_ab12") == Path(os.path.realpath(tmp_path)) / ".capture-tsk_ab12"
    assert tasks.staging_dir(tmp_path, "A-z_9").name == ".capture-A-z_9"


@pytest.mark.parametrize("bad", ["", "a/b", "..", "a.b", "a\\b", "a:b", "a\x00b", "a b", "a\n", None, 5, b"abc"])
def test_a_task_id_that_is_not_a_single_component_is_refused_by_name(tmp_path, bad):
    with pytest.raises(ValueError):
        tasks.staging_dir(tmp_path, bad)


@pytest.mark.skipif(os.name == "nt", reason="symlinks")
def test_a_staging_folder_that_leads_out_of_the_library_is_refused(tmp_path):
    root = tmp_path / "lib"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / ".capture-evil").symlink_to(outside)
    with pytest.raises(ValueError, match="outside the library root"):
        tasks.staging_dir(root, "evil")


@pytest.mark.skipif(os.name == "nt", reason="symlinks")
def test_a_library_root_that_is_itself_a_symlink_is_resolved_first(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    assert tasks.staging_dir(link, "t1") == Path(os.path.realpath(real)) / ".capture-t1"


@pytest.mark.skipif(os.name == "nt", reason="symlinks")
def test_a_staging_folder_that_leads_into_a_grandchild_of_the_library_is_refused_too(tmp_path):
    root = tmp_path / "lib"
    (root / "sub" / "deeper").mkdir(parents=True)
    (root / ".capture-deep").symlink_to(root / "sub" / "deeper")
    with pytest.raises(ValueError, match="outside the library root"):
        tasks.staging_dir(root, "deep")


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE tasks (id TEXT, mac TEXT, type TEXT, state TEXT, disk TEXT, disk_serial TEXT, image_id TEXT,"
              " name TEXT, description TEXT, folder TEXT, token TEXT, created_at TEXT)")
    return c


def add(conn, task_id, mac="aa", type_="capture", state="pending", created="2026-01-01", token="tok"):
    conn.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                 (task_id, mac, type_, state, "sda", "SER", "img", "nm", "ds", "fd", token, created))


def test_the_open_task_of_a_machine_is_the_oldest_open_one_with_the_interface_fields(conn):
    add(conn, "done", state="done", created="2026-01-01")
    add(conn, "newer", state="running", created="2026-03-01")
    add(conn, "older", state="pending", created="2026-02-01")
    add(conn, "other-machine", mac="bb", created="2025-01-01")
    task = tasks.active_task(conn, "aa")
    assert task == {"id": "older", "type": "capture", "disk": "sda", "disk_serial": "SER", "image_id": "img", "name": "nm",
                    "description": "ds", "folder": "fd", "token": "tok"}
    assert tasks.active_task(conn, "nobody") is None
    conn.execute("UPDATE tasks SET state = 'failed'")
    assert tasks.active_task(conn, "aa") is None


def test_a_machine_with_only_a_running_task_has_it_as_its_open_task(conn):
    add(conn, "r1", state="running")
    assert tasks.active_task(conn, "aa")["id"] == "r1"


def test_no_token_is_never_read_as_the_text_none_and_the_comparison_is_the_constant_time_one(conn, monkeypatch):
    add(conn, "t1", state="running", token="None")
    assert tasks.claim_task(conn, "t1", None) is None and tasks.claim_task(conn, "t1", "") is None
    seen = []
    real = tasks.secrets.compare_digest
    monkeypatch.setattr(tasks.secrets, "compare_digest", lambda a, b: seen.append((a, b)) or real(a, b))
    assert tasks.claim_task(conn, "t1", "None")["id"] == "t1"
    assert seen == [("None", "None")]


def test_a_task_is_claimed_only_with_its_own_token_and_only_while_open(conn):
    add(conn, "t1", state="running", token="secret")
    add(conn, "t2", state="done", token="secret")
    add(conn, "t3", state="pending", token="")
    assert tasks.claim_task(conn, "t1", "secret")["id"] == "t1"
    for task_id, token in (("t1", "wrong"), ("t1", ""), ("t1", None), ("t2", "secret"), ("missing", "secret"), ("t3", ""), ("t3", "x")):
        assert tasks.claim_task(conn, task_id, token) is None, (task_id, token)


def test_a_token_is_compared_as_text_on_both_sides(conn):
    add(conn, "t1", state="running", token=None)
    conn.execute("UPDATE tasks SET token = 123")
    assert tasks.claim_task(conn, "t1", "123")["id"] == "t1"
    assert tasks.claim_task(conn, "t1", 123)["id"] == "t1"


def test_only_a_failed_capture_discards_its_staging(conn, tmp_path, monkeypatch):
    removed = []
    monkeypatch.setattr(tasks, "remove_tree", lambda path, what: removed.append((path, what)))
    add(conn, "c-failed", type_="capture", state="failed")
    add(conn, "c-running", type_="capture", state="running")
    add(conn, "d-failed", type_="deploy", state="failed")
    for task_id in ("c-running", "d-failed", "missing"):
        tasks.discard_failed_staging(conn, tmp_path, task_id)
    assert removed == []
    tasks.discard_failed_staging(conn, tmp_path, "c-failed")
    assert removed == [(tasks.staging_dir(tmp_path, "c-failed"), "capture staging of c-failed")]


# --- touch -------------------------------------------------------------------------------------------------------------


def lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "imagesrv.touch"]


def test_a_line_break_in_a_value_is_written_as_its_escape(caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        touch.note("a\nb", None, path="x\r\ny")
    (line,) = lines(caplog)
    assert line == r"touch a\nb: ms=unknown path=x\r\ny"


def test_a_field_that_is_none_is_not_written_but_zero_false_and_empty_are(caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        touch.note("w", None, a=None, b=0, c=False, d="", e="x")
    assert lines(caplog) == ["touch w: ms=unknown b=0 c=False d= e=x"]


def test_a_field_named_what_does_not_clash_with_the_first_argument(caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        touch.note("cleanup", None, what="import staging", started=3)
    assert lines(caplog) == ["touch cleanup: ms=unknown what=import staging started=3"]


def test_the_elapsed_time_is_whole_milliseconds_never_negative_and_unknown_when_not_measured(monkeypatch):
    monkeypatch.setattr(touch.time, "monotonic", lambda: 100.0)
    assert touch.elapsed_ms(None) == "unknown"
    assert touch.elapsed_ms(98.5) == 1500 and isinstance(touch.elapsed_ms(98.5), int)
    assert touch.elapsed_ms(100.0) == 0
    assert touch.elapsed_ms(105.0) == 0


def test_timed_writes_one_line_with_the_fields_and_what_the_block_added(caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"), touch.timed("copy", src="a") as seen:
        seen["bytes"] = 9
    (line,) = lines(caplog)
    assert re.fullmatch(r"touch copy: ms=\d+ src=a bytes=9", line), line


@pytest.mark.parametrize("exc", [ValueError("x"), KeyboardInterrupt(), OSError("y")])
def test_timed_names_the_failure_keeps_the_fields_and_lets_it_through(caplog, exc):
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"), pytest.raises(type(exc)) as raised,             touch.timed("copy", src="a") as seen:
        seen["bytes"] = 9
        raise exc
    assert raised.value is exc
    (line,) = lines(caplog)
    assert re.fullmatch(r"touch copy: ms=\d+ failed=" + type(exc).__name__ + r" src=a bytes=9", line), line


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def test_the_meter_writes_one_summary_per_window_and_starts_over(caplog):
    clock = Clock()
    clock.t = 100                                                           # the window starts when the meter is made
    meter = touch.Meter("hot", every_s=10, clock=clock)
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        clock.t = 102
        meter.add(101.0)
        clock.t = 104
        meter.add(103.5, failed=True)
        assert lines(caplog) == []                                          # inside the window: nothing
        clock.t = 110                                                       # exactly the window: the line
        meter.add(109.0, nbytes=100, open_now=3)
        assert lines(caplog) == ["touch hot: calls=3 failed=1 ms_total=2500 ms_max=1000 window_s=10 bytes=100 open_max=3"]
        clock.t = 115
        meter.add(114.0)
        clock.t = 120
        meter.add(119.5)
    assert lines(caplog)[1] == "touch hot: calls=2 failed=0 ms_total=1500 ms_max=1000 window_s=10"      # reset, and no bytes field


def test_the_meter_sums_bytes_and_keeps_the_highest_open_count_and_writes_zero_when_given(caplog):
    clock = Clock()
    meter = touch.Meter("dl", every_s=5, clock=clock)
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        clock.t = 1
        meter.add(1.0, nbytes=10, open_now=2)
        clock.t = 2
        meter.add(2.0, nbytes=15, open_now=5)
        clock.t = 3
        meter.add(3.0, open_now=1)
        clock.t = 5
        meter.add(5.0, nbytes=0, open_now=0)
        clock.t = 10
        meter.add(10.0, nbytes=0)
    first, second = lines(caplog)
    assert first == "touch dl: calls=4 failed=0 ms_total=0 ms_max=0 window_s=5 bytes=25 open_max=5"
    assert second == "touch dl: calls=1 failed=0 ms_total=0 ms_max=0 window_s=5 bytes=0"


def test_the_default_window_is_sixty_seconds(caplog):
    clock = Clock()
    meter = touch.Meter("dflt", clock=clock)
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        clock.t = 59
        meter.add(59.0)
        assert lines(caplog) == []
        clock.t = 60
        meter.add(60.0)
    assert lines(caplog) == ["touch dflt: calls=2 failed=0 ms_total=0 ms_max=0 window_s=60"]


def test_the_meter_guards_its_counters_with_a_real_lock():
    meter = touch.Meter("lock", every_s=100, clock=Clock())
    assert meter._lock.acquire(blocking=False) is True
    assert meter._lock.acquire(blocking=False) is False           # held: a second taker waits
    meter._lock.release()


def test_an_open_count_of_zero_is_written_when_it_is_the_only_one_given(caplog):
    clock = Clock()
    meter = touch.Meter("zero", every_s=1, clock=clock)
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        clock.t = 1
        meter.add(1.0, open_now=0)
    assert lines(caplog) == ["touch zero: calls=1 failed=0 ms_total=0 ms_max=0 window_s=1 open_max=0"]


def test_a_meter_call_that_started_in_the_future_counts_as_zero_milliseconds(caplog):
    clock = Clock()
    meter = touch.Meter("neg", every_s=1, clock=clock)
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        clock.t = 1
        meter.add(5.0)
    assert lines(caplog) == ["touch neg: calls=1 failed=0 ms_total=0 ms_max=0 window_s=1"]


# --- version -----------------------------------------------------------------------------------------------------------


def test_the_server_version_is_read_once_including_an_unknown_answer(monkeypatch):
    calls = []

    def current(hooks, root):
        calls.append((hooks, root))

    monkeypatch.setattr(version, "current_version", current)
    monkeypatch.setattr(version, "default_hooks", lambda: "HOOKS")
    version.server_version.cache_clear()
    try:
        assert version.server_version() is None and version.server_version() is None
        assert calls == [("HOOKS", version.REPO_ROOT)]
        monkeypatch.setattr(version, "current_version", lambda hooks, root: "v9")
        assert version.server_version() is None                              # still the first answer, even though it was None
        version.server_version.cache_clear()
        assert version.server_version() == "v9"
    finally:
        version.server_version.cache_clear()
