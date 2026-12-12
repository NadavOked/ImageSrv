"""#5387 -- negative control for `server/library/ingest_worker.py`.

The worker is the other half of the ingest protocol (#1517): 8-byte big-endian length + data, a zero length
is the end, EOF without it is `truncated` ("the stream closed" is not "the stream ended", principle 5).  The
existing tests drive it only through the server.  A mutation run over the file showed which answers were
still free: the exact `truncated`/`error` texts and which of the three kinds each stream shape gets, the
frame limit on both sides, when the periodic `fdatasync` fires and that it resets, the final `fsync`, what
an ENOSPC says, the priority line, and the usage answer.
"""

from __future__ import annotations

import errno
import hashlib
import io
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from server.library import ingest_worker
from server.library.ingest_worker import HEAD, MAX_FRAME, receive

WORKER = Path(ingest_worker.__file__)


def frame(data: bytes) -> bytes:
    return struct.pack(">Q", len(data)) + data


END = frame(b"")


def stream(*frames: bytes, end: bool = True) -> io.BytesIO:
    return io.BytesIO(b"".join(frames) + (END if end else b""))


@pytest.fixture()
def syncs(monkeypatch):
    """What `receive` asks the disk for: ("data", fd) for fdatasync, ("full", fd) for fsync."""
    seen: list[str] = []
    monkeypatch.setattr(os, "fdatasync", lambda fd: seen.append("data"), raising=False)
    monkeypatch.setattr(os, "fsync", lambda fd: seen.append("full"))
    return seen


def test_the_protocol_constants_are_what_the_server_sends():
    assert HEAD.format == ">Q" and HEAD.size == 8
    assert MAX_FRAME == 16 * 1024 * 1024
    assert ingest_worker.ROOT_ENV == "IMAGESRV_REPO_ROOT"
    assert HEAD.pack(3) == b"\x00" * 7 + b"\x03"


def test_frames_are_written_in_order_and_hashed_and_counted(tmp_path):
    dest = tmp_path / "out"
    result = receive(stream(frame(b"abc"), frame(b"defg")), str(dest), 1 << 20)
    assert result == {"ok": True, "bytes": 7, "sha256": hashlib.sha256(b"abcdefg").hexdigest()}
    assert dest.read_bytes() == b"abcdefg"


def test_only_a_closing_frame_is_a_good_empty_file(tmp_path):
    dest = tmp_path / "out"
    result = receive(stream(), str(dest), 10)
    assert result == {"ok": True, "bytes": 0, "sha256": hashlib.sha256(b"").hexdigest()}
    assert dest.exists() and dest.read_bytes() == b""


def test_nothing_after_the_closing_frame_is_read(tmp_path):
    dest = tmp_path / "out"
    tail = frame(b"junk after the end")
    data = io.BytesIO(frame(b"abc") + END + tail)
    assert receive(data, str(dest), 10)["bytes"] == 3
    assert data.read() == tail


def test_a_stream_that_ends_with_no_frame_at_all_is_truncated_after_zero_bytes(tmp_path):
    result = receive(io.BytesIO(b""), str(tmp_path / "o"), 10)
    assert result == {"ok": False, "kind": "truncated",
                      "error": "the stream ended without its closing frame after 0 bytes"}


def test_a_stream_without_its_closing_frame_is_truncated_and_counts_what_arrived(tmp_path):
    result = receive(stream(frame(b"abc"), frame(b"de"), end=False), str(tmp_path / "o"), 10)
    assert result == {"ok": False, "kind": "truncated",
                      "error": "the stream ended without its closing frame after 5 bytes"}


@pytest.mark.parametrize("cut", [1, 4, 7])
def test_a_header_that_is_cut_short_is_truncated(tmp_path, cut):
    data = io.BytesIO(frame(b"abc") + END[:cut])
    result = receive(data, str(tmp_path / "o"), 10)
    assert result["kind"] == "truncated" and result["error"].endswith("closing frame after 3 bytes")


def test_a_frame_whose_data_is_cut_short_is_truncated_inside_a_frame(tmp_path):
    data = io.BytesIO(frame(b"abc") + struct.pack(">Q", 10) + b"only4")
    result = receive(data, str(tmp_path / "o"), 10)
    assert result == {"ok": False, "kind": "truncated", "error": "the stream ended inside a frame after 3 bytes"}


def test_a_frame_longer_than_the_limit_is_an_error_naming_its_size(tmp_path):
    over = MAX_FRAME + 1
    result = receive(io.BytesIO(frame(b"abc") + struct.pack(">Q", over)), str(tmp_path / "o"), 10)
    assert result == {"ok": False, "kind": "error", "error": f"frame of {over} bytes is over the limit"}


def test_a_frame_of_exactly_the_limit_is_taken(tmp_path):
    big = b"\x07" * MAX_FRAME
    result = receive(stream(frame(big)), str(tmp_path / "o"), 1 << 40)
    assert result["ok"] is True and result["bytes"] == MAX_FRAME
    assert result["sha256"] == hashlib.sha256(big).hexdigest()


def test_a_huge_length_is_refused_before_anything_is_allocated(tmp_path):
    result = receive(io.BytesIO(struct.pack(">Q", 2**63)), str(tmp_path / "o"), 10)
    assert result["kind"] == "error" and str(2**63) in result["error"]


# ---- the disk ---------------------------------------------------------------------------------------------

def test_the_final_fsync_is_one_call_after_the_last_byte_was_flushed(tmp_path, monkeypatch):
    dest = tmp_path / "out"
    seen = {}

    def fsync(fd):
        seen["size"] = os.fstat(fd).st_size
        seen["calls"] = seen.get("calls", 0) + 1

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "fdatasync", lambda fd: None, raising=False)
    assert receive(stream(frame(b"abc")), str(dest), 1 << 20)["ok"]
    assert seen == {"size": 3, "calls": 1}


def test_a_periodic_sync_fires_when_enough_has_been_written_and_counts_again_from_zero(tmp_path, syncs):
    assert receive(stream(frame(b"1234"), frame(b"1234"), frame(b"1234")), str(tmp_path / "o"), 5)["ok"]
    assert syncs == ["data", "full"]                       # 8 >= 5 after the second frame; the third (4) is below 5


def test_the_periodic_sync_is_at_least_not_more_than(tmp_path, syncs):
    assert receive(stream(frame(b"12345")), str(tmp_path / "o"), 5)["ok"]
    assert syncs == ["data", "full"]
    syncs.clear()
    assert receive(stream(frame(b"1234")), str(tmp_path / "p"), 5)["ok"]
    assert syncs == ["full"]


def test_each_frame_over_the_interval_is_synced_on_its_own(tmp_path, syncs):
    assert receive(stream(frame(b"abcdef"), frame(b"ghijkl"), frame(b"mnopqr")), str(tmp_path / "o"), 6)["ok"]
    assert syncs == ["data", "data", "data", "full"]


def test_without_fdatasync_the_periodic_sync_is_a_full_fsync(tmp_path, monkeypatch):
    calls = []
    monkeypatch.delattr(os, "fdatasync", raising=False)
    monkeypatch.setattr(os, "fsync", lambda fd: calls.append(fd))
    assert receive(stream(frame(b"abcdef")), str(tmp_path / "o"), 6)["ok"]
    assert len(calls) == 2


def test_a_full_disk_is_kind_enospc_with_the_oserrors_own_words(tmp_path, monkeypatch):
    def full(fd):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    result = receive(stream(frame(b"abc")), str(tmp_path / "o"), 1 << 20)
    assert result == {"ok": False, "kind": "enospc", "error": f"{OSError(errno.ENOSPC, 'No space left on device')}"}


def test_a_write_that_ran_out_of_space_midway_is_enospc_too(tmp_path, monkeypatch):
    def full(fd):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "fdatasync", full, raising=False)
    result = receive(stream(frame(b"abcdef"), frame(b"ghijkl")), str(tmp_path / "o"), 6)
    assert result["kind"] == "enospc"


@pytest.mark.parametrize("code", [errno.EIO, errno.EACCES, errno.ENOENT, 0])
def test_any_other_os_error_is_kind_error(tmp_path, monkeypatch, code):
    def broken(fd):
        raise OSError(code, "disk on fire")

    monkeypatch.setattr(os, "fsync", broken)
    result = receive(stream(frame(b"abc")), str(tmp_path / "o"), 1 << 20)
    assert result["ok"] is False and result["kind"] == "error" and "disk on fire" in result["error"]


def test_a_destination_that_cannot_be_opened_is_kind_error(tmp_path):
    result = receive(stream(frame(b"abc")), str(tmp_path / "missing" / "o"), 10)
    assert result["ok"] is False and result["kind"] == "error" and "missing" in result["error"]


# ---- priority ---------------------------------------------------------------------------------------------

def test_with_no_repo_root_the_priority_is_unavailable_and_says_why(monkeypatch):
    monkeypatch.delenv(ingest_worker.ROOT_ENV, raising=False)
    assert ingest_worker._lower_priority() == ["priority module unavailable: KeyError('IMAGESRV_REPO_ROOT')"]


def test_the_repo_root_goes_first_on_the_path_and_the_modules_answer_is_returned(tmp_path, monkeypatch):
    import types

    import server.system as system_pkg
    fake = types.ModuleType("server.system.priority")
    fake.lower_this_thread = lambda: ["nice: not permitted"]
    monkeypatch.setitem(sys.modules, "server.system.priority", fake)
    monkeypatch.setattr(system_pkg, "priority", fake, raising=False)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setenv(ingest_worker.ROOT_ENV, str(tmp_path))
    assert ingest_worker._lower_priority() == ["nice: not permitted"]
    assert sys.path[0] == str(tmp_path)


def test_a_priority_module_that_raises_is_a_line_in_the_result_and_not_a_failure(tmp_path, monkeypatch):
    import types

    import server.system as system_pkg
    fake = types.ModuleType("server.system.priority")

    def boom():
        raise RuntimeError("boom")

    fake.lower_this_thread = boom
    monkeypatch.setitem(sys.modules, "server.system.priority", fake)
    monkeypatch.setattr(system_pkg, "priority", fake, raising=False)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setenv(ingest_worker.ROOT_ENV, str(tmp_path))
    assert ingest_worker._lower_priority() == ["priority module unavailable: RuntimeError('boom')"]


# ---- main ---------------------------------------------------------------------------------------------------

class _Stdin:
    def __init__(self, raw: bytes):
        self.buffer = io.BytesIO(raw)


@pytest.mark.parametrize("argv", [["w"], ["w", "dest"], ["w", "dest", "5", "extra"]])
def test_the_wrong_number_of_arguments_is_usage_exit_2_with_nothing_on_stdout(argv, capsys):
    assert ingest_worker.main(argv) == 2
    out = capsys.readouterr()
    assert out.err == "usage: ingest_worker.py <dest> <sync_every>\n" and out.out == ""


def test_a_good_stream_is_one_json_line_and_exit_0_and_no_priority_key_when_nothing_was_lowered(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ingest_worker, "_lower_priority", list)
    monkeypatch.setattr(sys, "stdin", _Stdin(frame(b"abc") + END))
    assert ingest_worker.main(["w", str(tmp_path / "o"), "10"]) == 0
    out = capsys.readouterr().out
    assert out.endswith("\n") and out.count("\n") == 1
    assert json.loads(out) == {"ok": True, "bytes": 3, "sha256": hashlib.sha256(b"abc").hexdigest()}


def test_what_could_not_be_lowered_is_in_the_result(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ingest_worker, "_lower_priority", lambda: ["no ionice"])
    monkeypatch.setattr(sys, "stdin", _Stdin(END))
    assert ingest_worker.main(["w", str(tmp_path / "o"), "10"]) == 0
    assert json.loads(capsys.readouterr().out)["priority"] == ["no ionice"]


def test_a_failed_stream_is_exit_1_and_the_failure_is_still_one_json_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ingest_worker, "_lower_priority", list)
    monkeypatch.setattr(sys, "stdin", _Stdin(frame(b"abc")))
    assert ingest_worker.main(["w", str(tmp_path / "o"), "10"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is False and result["kind"] == "truncated"


def test_the_sync_interval_is_read_as_a_number(tmp_path, monkeypatch, syncs):
    monkeypatch.setattr(ingest_worker, "_lower_priority", list)
    monkeypatch.setattr(sys, "stdin", _Stdin(frame(b"abcdef") + END))
    assert ingest_worker.main(["w", str(tmp_path / "o"), "6"]) == 0
    assert syncs == ["data", "full"]


def test_run_as_an_isolated_script_it_answers_on_stdout_and_exits(tmp_path):
    dest = tmp_path / "out"
    env = {k: v for k, v in os.environ.items() if k != ingest_worker.ROOT_ENV}
    done = subprocess.run([sys.executable, "-I", str(WORKER), str(dest), "100"], input=frame(b"hello") + END,
                          capture_output=True, cwd=tmp_path, timeout=60, env=env, check=False)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.decode("utf-8"))
    assert result["ok"] is True and result["bytes"] == 5 and dest.read_bytes() == b"hello"
    assert result["priority"] == ["priority module unavailable: KeyError('IMAGESRV_REPO_ROOT')"]


def test_run_as_a_script_with_the_wrong_arguments_it_exits_2(tmp_path):
    done = subprocess.run([sys.executable, "-I", str(WORKER), str(tmp_path / "o")], input=b"", capture_output=True,
                          cwd=tmp_path, timeout=60, check=False)
    assert done.returncode == 2 and b"usage: ingest_worker.py <dest> <sync_every>" in done.stderr and done.stdout == b""


def test_run_as_a_script_a_stream_that_stops_is_exit_1_and_truncated(tmp_path):
    done = subprocess.run([sys.executable, "-I", str(WORKER), str(tmp_path / "o"), "100"], input=frame(b"hello"),
                          capture_output=True, cwd=tmp_path, timeout=60, check=False)
    assert done.returncode == 1
    assert json.loads(done.stdout.decode("utf-8"))["kind"] == "truncated"


def test_a_destination_that_already_has_content_is_replaced_and_not_appended_to(tmp_path):
    dest = tmp_path / "out"
    dest.write_bytes(b"OLD CONTENT FROM A KILLED RUN, LONGER THAN THE NEW ONE")
    result = receive(stream(frame(b"abc")), str(dest), 10)
    assert result["ok"] and dest.read_bytes() == b"abc"


def test_the_result_counts_every_byte_after_periodic_syncs_reset_the_unsynced_count(tmp_path, syncs):
    result = receive(stream(frame(b"1234"), frame(b"1234"), frame(b"1234")), str(tmp_path / "o"), 5)
    assert result["bytes"] == 12 and syncs == ["data", "full"]


def test_the_data_is_in_the_file_when_the_periodic_and_the_final_sync_run(tmp_path, monkeypatch):
    sizes = []
    monkeypatch.setattr(os, "fdatasync", lambda fd: sizes.append(("data", os.fstat(fd).st_size)), raising=False)
    monkeypatch.setattr(os, "fsync", lambda fd: sizes.append(("full", os.fstat(fd).st_size)))
    assert receive(stream(frame(b"abcdef"), frame(b"gh")), str(tmp_path / "o"), 6)["ok"]
    assert sizes == [("data", 6), ("full", 8)]


def test_the_sync_interval_argument_of_main_is_the_one_receive_uses(tmp_path, monkeypatch, syncs):
    monkeypatch.setattr(ingest_worker, "_lower_priority", list)
    monkeypatch.setattr(sys, "stdin", _Stdin(frame(b"123") + frame(b"456") + END))
    assert ingest_worker.main(["w", str(tmp_path / "o"), "4"]) == 0
    assert syncs == ["data", "full"]
