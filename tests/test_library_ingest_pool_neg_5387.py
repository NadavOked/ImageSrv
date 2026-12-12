"""#5387 -- negative control for `server/library/ingest_pool.py`.

The server side of the ingest worker (#1517, #4931): `_checked` is principle 6 ("the server does not trust
the worker alone"), `_result` and `_feed` are where a worker that dies, hangs or lies becomes a named
`IngestFailed`.  The existing tests run real workers through the server.  A mutation run over the file
showed which answers were still free: every message and `kind` of `_checked`, the exact hex rule, the frame
layout `_feed` writes and when it calls `wrote`, which stream shapes are "closed its input early", the tail
of stderr, the slot count of `take`/`give`, and what `stream` hands the worker.

Fake processes (a `StreamReader` and a recording writer) drive `_feed`/`_result`, so those run everywhere;
the tests that start a real worker process need POSIX pipes and skip on Windows.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import struct
import sys
import tempfile
from pathlib import Path

import pytest

from server import paths
from server.library import ingest_pool
from server.library.ingest_pool import IngestFailed, _checked, _feed, _result

posix_only = pytest.mark.skipif(os.name == "nt", reason="real worker pipes need POSIX")
GOOD = hashlib.sha256(b"abc").hexdigest()


@pytest.fixture(autouse=True)
def _idle(monkeypatch):
    monkeypatch.setattr(ingest_pool, "_busy", 0)
    monkeypatch.setattr(ingest_pool, "_warned_bad_setting", False)


def run(coro):
    return asyncio.run(coro)


# ---- constants ----------------------------------------------------------------------------------------

def test_the_limits_and_the_names_the_operator_and_the_worker_rely_on():
    assert ingest_pool.ENV == "IMAGESRV_INGEST_WORKERS" and ingest_pool.MAX_WORKERS == 8
    assert ingest_pool.FINISH_TIMEOUT_S == 1800.0 and ingest_pool.FEED_STALL_S == 300.0
    assert ingest_pool._HEAD.format == ">Q"
    command = ingest_pool.WORKER_COMMAND
    assert command[0] == sys.executable and command[1] == "-I"
    assert Path(command[2]).name == "ingest_worker.py" and Path(command[2]).is_file()


# ---- slots ----------------------------------------------------------------------------------------------

def test_a_slot_is_taken_until_the_limit_and_then_the_upload_stays_in_the_main_process(caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.capture"):
        assert ingest_pool.take(2) and ingest_pool.take(2)
        assert ingest_pool.busy() == 2
        assert not ingest_pool.take(2)
    assert ingest_pool.busy() == 2
    assert "ingest workers: 2 of 2 busy -- this upload runs in the main process" in caplog.text


def test_a_limit_of_zero_takes_nothing_even_when_idle():
    assert not ingest_pool.take(0) and ingest_pool.busy() == 0


def test_a_slot_that_is_given_back_can_be_taken_again_and_the_count_never_goes_below_zero():
    assert ingest_pool.take(1)
    ingest_pool.give()
    assert ingest_pool.busy() == 0 and ingest_pool.take(1)
    ingest_pool.give()
    ingest_pool.give()
    ingest_pool.give()
    assert ingest_pool.busy() == 0
    assert ingest_pool.take(1) and ingest_pool.busy() == 1


@pytest.mark.parametrize("raw, expected", [("8", 8), ("0", 0), ("1", 1), (" 5 ", 5), ("", 0)])
def test_the_setting_is_read_without_a_warning_inside_the_range(monkeypatch, caplog, raw, expected):
    monkeypatch.setenv(ingest_pool.ENV, raw)
    with caplog.at_level(logging.WARNING, logger="imagesrv.capture"):
        assert ingest_pool.configured() == expected
    assert not caplog.records


def test_an_unset_setting_is_off(monkeypatch):
    monkeypatch.delenv(ingest_pool.ENV, raising=False)
    assert ingest_pool.configured() == 0


@pytest.mark.parametrize("raw", ["9", "100", "-1", "abc", "1.5"])
def test_a_setting_out_of_range_is_off_and_the_warning_names_the_range(monkeypatch, caplog, raw):
    monkeypatch.setenv(ingest_pool.ENV, raw)
    with caplog.at_level(logging.WARNING, logger="imagesrv.capture"):
        assert ingest_pool.configured() == 0
    assert caplog.records[0].getMessage() == (
        f"IMAGESRV_INGEST_WORKERS={raw!r} is not an integer 0..8 -- ingest workers stay off")


# ---- _checked: the server does not trust the worker alone --------------------------------------------------

def ok(**more):
    return {"ok": True, "sha256": GOOD, "bytes": 3, **more}


def test_a_result_that_matches_what_was_sent_and_what_is_on_disk_is_accepted(tmp_path):
    path = tmp_path / "f"
    path.write_bytes(b"abc")
    assert _checked(ok(), 3, path) == (GOOD, 3)


@pytest.mark.parametrize("kind, expected", [("enospc", "enospc"), ("error", "error"), ("truncated", "error"),
                                             (None, "error"), ("ENOSPC", "error")])
def test_a_worker_that_says_it_failed_is_a_failure_of_the_kind_it_names_or_error(tmp_path, kind, expected):
    with pytest.raises(IngestFailed) as exc:
        _checked({"ok": False, "kind": kind, "error": "the reason"}, 3, tmp_path / "f")
    assert exc.value.kind == expected
    assert str(exc.value) == f"the ingest worker failed ({kind}): the reason"


@pytest.mark.parametrize("flag", [False, None, 0, ""])
def test_only_a_true_ok_is_ok(tmp_path, flag):
    path = tmp_path / "f"
    path.write_bytes(b"abc")
    with pytest.raises(IngestFailed, match="the ingest worker failed"):
        _checked({"ok": flag, "sha256": GOOD, "bytes": 3}, 3, path)


@pytest.mark.parametrize("digest", [None, 5, "", "a" * 63, "a" * 65, "A" * 64, "g" * 64, ("a" * 63) + "G", ["a"] * 64,
                                    GOOD.upper(), " " + GOOD[1:]])
def test_a_sha256_that_is_not_64_lowercase_hex_characters_is_refused(tmp_path, digest):
    path = tmp_path / "f"
    path.write_bytes(b"abc")
    with pytest.raises(IngestFailed) as exc:
        _checked({"ok": True, "sha256": digest, "bytes": 3}, 3, path)
    assert exc.value.kind == "error" and str(exc.value) == "the ingest worker returned no valid sha256"


def test_every_hex_digit_is_valid_and_so_is_a_digest_with_only_digits(tmp_path):
    path = tmp_path / "f"
    path.write_bytes(b"abc")
    for digest in ("0123456789abcdef" * 4, "0" * 64, "f" * 64, "9" * 64, "a" * 64):
        assert _checked({"ok": True, "sha256": digest, "bytes": 3}, 3, path) == (digest, 3)


def test_a_missing_sha256_key_is_refused(tmp_path):
    with pytest.raises(IngestFailed, match="returned no valid sha256"):
        _checked({"ok": True, "bytes": 3}, 3, tmp_path / "f")


@pytest.mark.parametrize("counted", [2, 4, 0, None, "3", 3.5])
def test_a_worker_that_counted_other_than_what_it_was_sent_is_refused_with_both_numbers(tmp_path, counted):
    path = tmp_path / "f"
    path.write_bytes(b"abc")
    with pytest.raises(IngestFailed) as exc:
        _checked({"ok": True, "sha256": GOOD, "bytes": counted}, 3, path)
    assert exc.value.kind == "error"
    assert str(exc.value) == f"the ingest worker counted {counted} bytes of the 3 it was sent"


def test_a_file_that_is_not_on_the_disk_is_refused_in_the_oserrors_words(tmp_path):
    with pytest.raises(IngestFailed) as exc:
        _checked(ok(), 3, tmp_path / "nope")
    assert exc.value.kind == "error" and str(exc.value).startswith("the received file could not be read back: ")
    assert "nope" in str(exc.value) and isinstance(exc.value.__cause__, OSError)


@pytest.mark.parametrize("size", [0, 2, 4, 1000])
def test_a_file_on_the_disk_of_another_size_is_refused_with_both_numbers(tmp_path, size):
    path = tmp_path / "f"
    path.write_bytes(b"x" * size)
    with pytest.raises(IngestFailed) as exc:
        _checked(ok(), 3, path)
    assert exc.value.kind == "error"
    assert str(exc.value) == f"the file on the server disk is {size} bytes, 3 were sent"


def test_the_sent_count_is_checked_before_the_disk_is_read(tmp_path):
    with pytest.raises(IngestFailed, match="counted"):
        _checked({"ok": True, "sha256": GOOD, "bytes": 9}, 3, tmp_path / "nope")


# ---- _feed -------------------------------------------------------------------------------------------------

class _Stdin:
    def __init__(self, drain=None):
        self.frames: list[bytes] = []
        self.closed = 0
        self._drain = drain

    def write(self, data):
        self.frames.append(bytes(data))

    async def drain(self):
        if self._drain is not None:
            await self._drain(len(self.frames))

    def close(self):
        self.closed += 1


class _Proc:
    def __init__(self, stdin=None):
        self.stdin = stdin or _Stdin()


async def _chunks(*parts):
    for part in parts:
        yield part


def feed(proc, parts, batch, wrote=None):
    seen = []
    result = run(_feed(proc, _chunks(*parts), batch, wrote or seen.append))
    return result, seen


def head(n):
    return struct.pack(">Q", n)


def test_chunks_are_collected_into_batches_and_the_rest_goes_out_before_the_closing_frame():
    proc = _Proc()
    (sent, dead), wrote = feed(proc, [b"ab", b"cd", b"e"], 4)
    assert (sent, dead) == (5, False)
    assert proc.stdin.frames == [head(4) + b"abcd", head(1) + b"e", head(0)]
    assert wrote == [4]                                   # the reserve is told about batches, not about the tail
    assert proc.stdin.closed == 1


def test_a_batch_is_sent_as_soon_as_it_reaches_the_size_and_not_a_byte_later():
    proc = _Proc()
    (sent, _), wrote = feed(proc, [b"abcd", b"ef"], 4)
    assert proc.stdin.frames == [head(4) + b"abcd", head(2) + b"ef", head(0)]
    assert sent == 6 and wrote == [4]


def test_a_chunk_larger_than_the_batch_goes_out_whole_in_one_frame():
    proc = _Proc()
    (sent, _), wrote = feed(proc, [b"abcdefghij"], 4)
    assert proc.stdin.frames == [head(10) + b"abcdefghij", head(0)] and sent == 10 and wrote == [10]


def test_no_chunks_is_just_the_closing_frame():
    proc = _Proc()
    (sent, dead), wrote = feed(proc, [], 4)
    assert (sent, dead) == (0, False) and proc.stdin.frames == [head(0)] and wrote == [] and proc.stdin.closed == 1


def test_a_stream_that_ends_exactly_on_a_batch_has_no_tail_frame():
    proc = _Proc()
    (sent, _), wrote = feed(proc, [b"abcd", b"efgh"], 4)
    assert proc.stdin.frames == [head(4) + b"abcd", head(4) + b"efgh", head(0)] and sent == 8 and wrote == [4, 4]


def test_empty_chunks_add_nothing():
    proc = _Proc()
    (sent, _), _ = feed(proc, [b"", b"ab", b""], 4)
    assert proc.stdin.frames == [head(2) + b"ab", head(0)] and sent == 2


@pytest.mark.parametrize("error", [BrokenPipeError, ConnectionResetError])
def test_a_worker_that_closed_the_pipe_is_dead_and_what_was_already_sent_is_counted(error):
    async def drain(count):
        if count == 2:
            raise error()

    proc = _Proc(_Stdin(drain))
    (sent, dead), wrote = feed(proc, [b"abcd", b"efgh", b"ijkl"], 4)
    assert dead is True and sent == 4 and wrote == [4]    # the second batch was written but never confirmed
    assert proc.stdin.closed == 0


def test_a_worker_that_never_reads_fails_by_name_with_the_stall_time_and_the_bytes_sent(monkeypatch):
    async def drain(count):
        if count == 2:
            await asyncio.sleep(30)

    monkeypatch.setattr(ingest_pool, "FEED_STALL_S", 0.3)
    proc = _Proc(_Stdin(drain))
    with pytest.raises(IngestFailed) as exc:
        feed(proc, [b"abcd", b"efgh"], 4)
    assert exc.value.kind == "error"
    assert str(exc.value) == "the ingest worker took no input for 0s (after 4 bytes)"
    assert exc.value.__cause__ is None


# ---- _result -----------------------------------------------------------------------------------------------

class _Out:
    def __init__(self, data: bytes, returncode=0, hang=False):
        self.stdout = asyncio.StreamReader()
        if not hang:
            self.stdout.feed_data(data)
            self.stdout.feed_eof()
        self.returncode = returncode

    async def wait(self):
        return self.returncode


def result_of(data: bytes, *, dead=False, stderr=b"", returncode=0):
    async def go():
        err = tempfile.TemporaryFile()  # noqa: SIM115
        err.write(stderr)
        try:
            return await _result(_Out(data, returncode), dead, err)
        finally:
            err.close()
    return run(go())


def test_the_last_line_of_stdout_is_the_result():
    out = b'noise\n{"ok": false}\n{"ok": true, "bytes": 3}\n'
    assert result_of(out) == {"ok": True, "bytes": 3}


def test_trailing_blank_lines_and_spaces_do_not_hide_the_result():
    assert result_of(b'  {"ok": true}  \n\n\n') == {"ok": True}


@pytest.mark.parametrize("out", [b"", b"\n", b"not json\n", b"[1, 2]\n", b"null\n", b'"text"\n', b"3\n", b'{"ok": true}\ngarbage'])
def test_output_with_no_json_object_on_its_last_line_is_no_result(out):
    with pytest.raises(IngestFailed) as exc:
        result_of(out, returncode=7)
    assert exc.value.kind == "error"
    assert str(exc.value) == "the ingest worker ended without a result (exit code 7)"


def test_a_worker_that_had_closed_its_input_early_is_said_so():
    with pytest.raises(IngestFailed) as exc:
        result_of(b"", dead=True, returncode=1)
    assert str(exc.value) == "the ingest worker closed its input early without a result (exit code 1)"


def test_what_the_worker_wrote_on_stderr_is_appended_after_a_colon_trimmed():
    with pytest.raises(IngestFailed) as exc:
        result_of(b"", stderr=b"  Traceback: boom \n\n", returncode=3)
    assert str(exc.value) == "the ingest worker ended without a result (exit code 3): Traceback: boom"


def test_only_the_last_400_bytes_of_stderr_are_kept():
    noise = b"A" * 600 + b"B" * 400
    with pytest.raises(IngestFailed) as exc:
        result_of(b"", stderr=noise, returncode=1)
    assert str(exc.value).endswith(": " + "B" * 400) and "A" not in str(exc.value)


def test_stderr_that_is_not_utf8_is_replaced_and_not_fatal():
    with pytest.raises(IngestFailed) as exc:
        result_of(b"", stderr=b"bad \xff byte", returncode=1)
    assert "bad � byte" in str(exc.value)


def test_non_utf8_stdout_is_replaced_and_still_no_result():
    with pytest.raises(IngestFailed, match="without a result"):
        result_of(b"\xff\xfe\n")


def test_priority_problems_the_worker_reports_are_logged_one_each(caplog):
    out = json.dumps({"ok": True, "priority": ["no ionice", "no nice"]}).encode() + b"\n"
    with caplog.at_level(logging.WARNING, logger="imagesrv.capture"):
        assert result_of(out)["ok"] is True
    assert [r.getMessage() for r in caplog.records] == ["ingest worker priority: no ionice",
                                                        "ingest worker priority: no nice"]


def test_a_result_with_no_priority_logs_nothing(caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.capture"):
        result_of(b'{"ok": true}\n')
        result_of(b'{"ok": true, "priority": null}\n')
        result_of(b'{"ok": true, "priority": []}\n')
    assert not caplog.records


def test_a_worker_that_gives_no_result_in_time_is_failed_by_name_with_the_seconds(monkeypatch):
    monkeypatch.setattr(ingest_pool, "FINISH_TIMEOUT_S", 0.3)

    async def go():
        err = tempfile.TemporaryFile()  # noqa: SIM115
        try:
            await _result(_Out(b"", hang=True), False, err)
        finally:
            err.close()

    with pytest.raises(IngestFailed) as exc:
        run(asyncio.wait_for(go(), 20))
    assert exc.value.kind == "error"
    assert str(exc.value) == "the ingest worker gave no result within 0s"
    assert exc.value.__cause__ is None


# ---- stream (a real worker process) ----------------------------------------------------------------------

def _command(monkeypatch, code: str) -> None:
    monkeypatch.setattr(ingest_pool, "WORKER_COMMAND", [sys.executable, "-I", "-c", code])


def stream(path, parts=(b"abc",), **kw):
    async def go():
        assert ingest_pool.take(1)
        return await ingest_pool.stream(_chunks(*parts), path, batch=kw.pop("batch", 4), sync_every=kw.pop("sync_every", 1 << 20),
                                        wrote=kw.pop("wrote", lambda n: None))
    return run(asyncio.wait_for(go(), 30))      # a worker left alive by a broken cleanup hangs here: fail instead


@posix_only
def test_a_real_worker_receives_hashes_and_counts_and_the_slot_is_released(tmp_path):
    path = tmp_path / "part"
    wrote = []
    assert stream(path, [b"abcdef", b"gh"], wrote=wrote.append) == (hashlib.sha256(b"abcdefgh").hexdigest(), 8)
    assert path.read_bytes() == b"abcdefgh" and wrote == [6]
    assert ingest_pool.busy() == 0


@posix_only
def test_the_worker_is_given_the_destination_the_sync_interval_and_the_repo_root(tmp_path, monkeypatch):
    path = tmp_path / "part"
    _command(monkeypatch, "import sys, os, json; sys.stdin.buffer.read();"
                          " print(json.dumps({'ok': False, 'kind': 'error', 'error': repr([sys.argv[1:], os.environ.get('IMAGESRV_REPO_ROOT')])}))")
    with pytest.raises(IngestFailed) as exc:
        stream(path, sync_every=777)
    assert repr([[str(path), "777"], str(paths.REPO_ROOT)]) in str(exc.value)


@posix_only
def test_a_worker_that_failed_still_gives_the_slot_back_and_leaves_nothing_running(tmp_path, monkeypatch):
    pidfile = tmp_path / "pid"
    _command(monkeypatch, f"import os, time; open({str(pidfile)!r}, 'w').write(str(os.getpid())); time.sleep(120)")
    monkeypatch.setattr(ingest_pool, "FINISH_TIMEOUT_S", 0.5)
    with pytest.raises(IngestFailed, match="gave no result"):
        stream(tmp_path / "part", batch=1 << 20)
    assert ingest_pool.busy() == 0
    pid = int(pidfile.read_text(encoding="utf-8"))
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


@posix_only
def test_an_exception_from_the_reader_passes_through_unchanged_and_the_worker_dies(tmp_path):
    async def chunks():
        yield b"abc"
        raise RuntimeError("client went away")

    async def go():
        assert ingest_pool.take(1)
        return await ingest_pool.stream(chunks(), tmp_path / "part", batch=1, sync_every=1 << 20, wrote=lambda n: None)

    with pytest.raises(RuntimeError, match="client went away"):
        run(asyncio.wait_for(go(), 20))              # a worker left alive would hang here; fail instead
    assert ingest_pool.busy() == 0


@posix_only
def test_a_wrote_callback_that_raises_stops_the_upload_with_its_own_exception(tmp_path):
    def wrote(n):
        raise OSError("reserve exhausted")

    with pytest.raises(OSError, match="reserve exhausted"):
        stream(tmp_path / "part", [b"abcdef"], wrote=wrote)
    assert ingest_pool.busy() == 0


@posix_only
def test_a_worker_that_counted_wrong_is_refused_even_with_a_valid_hash(tmp_path, monkeypatch):
    _command(monkeypatch, f"import sys, json; sys.stdin.buffer.read(); print(json.dumps({{'ok': True, 'bytes': 99, 'sha256': {GOOD!r}}}))")
    with pytest.raises(IngestFailed, match="counted 99 bytes of the 3 it was sent"):
        stream(tmp_path / "part")


def test_a_bad_setting_is_warned_about_once_however_often_it_is_read(monkeypatch, caplog):
    monkeypatch.setenv(ingest_pool.ENV, "lots")
    with caplog.at_level(logging.WARNING, logger="imagesrv.capture"):
        for _ in range(3):
            assert ingest_pool.configured() == 0
    assert len(caplog.records) == 1


def test_two_slots_taken_and_one_given_back_leave_one_busy():
    assert ingest_pool.take(3) and ingest_pool.take(3)
    ingest_pool.give()
    assert ingest_pool.busy() == 1
    assert ingest_pool.take(3) and ingest_pool.busy() == 2


class _SpyWaitFor:
    """Records the timeouts `asyncio.wait_for` is given in the module under test, and still waits."""

    def __init__(self, monkeypatch):
        self.timeouts: list[float] = []
        real = asyncio.wait_for

        async def wait_for(awaitable, timeout):
            self.timeouts.append(timeout)
            return await real(awaitable, timeout)

        monkeypatch.setattr(ingest_pool.asyncio, "wait_for", wait_for)


def test_the_drain_and_the_finish_and_the_exit_wait_use_their_own_timeouts(monkeypatch):
    spy = _SpyWaitFor(monkeypatch)
    proc = _Proc()
    feed(proc, [b"abcd"], 4)
    assert spy.timeouts == [ingest_pool.FEED_STALL_S, ingest_pool.FEED_STALL_S]
    spy.timeouts.clear()
    result_of(b'{"ok": true}\n')
    assert spy.timeouts == [ingest_pool.FINISH_TIMEOUT_S, 30]


def test_the_stall_is_failed_at_the_stall_time_and_not_much_later(monkeypatch):
    import time

    async def drain(count):
        await asyncio.sleep(30)

    monkeypatch.setattr(ingest_pool, "FEED_STALL_S", 0.3)
    started = time.monotonic()
    with pytest.raises(IngestFailed):
        feed(_Proc(_Stdin(drain)), [b"abcd"], 4)
    assert time.monotonic() - started < 10


@posix_only
def test_a_worker_that_closed_its_input_before_reading_is_named_as_such_by_stream(tmp_path, monkeypatch):
    _command(monkeypatch, "import os; os._exit(0)")
    with pytest.raises(IngestFailed) as exc:
        stream(tmp_path / "part", [b"x" * (1 << 20)] * 6, batch=1 << 20)
    assert str(exc.value) == "the ingest worker closed its input early without a result (exit code 0)"


@posix_only
def test_a_worker_that_died_loudly_has_its_stderr_in_the_failure_through_stream(tmp_path, monkeypatch):
    _command(monkeypatch, "import sys; sys.stdin.buffer.read(); sys.stderr.write('PLANTED-TRACE'); sys.exit(3)")
    with pytest.raises(IngestFailed) as exc:
        stream(tmp_path / "part")
    assert str(exc.value) == "the ingest worker ended without a result (exit code 3): PLANTED-TRACE"


@posix_only
def test_the_worker_inherits_the_servers_environment_and_gets_the_repo_root_added(tmp_path, monkeypatch):
    monkeypatch.setenv("PLANTED_5387", "kept")
    _command(monkeypatch, "import sys, os, json; sys.stdin.buffer.read();"
                          " print(json.dumps({'ok': False, 'kind': 'error', 'error': os.environ.get('PLANTED_5387', 'LOST')}))")
    with pytest.raises(IngestFailed, match="kept"):
        stream(tmp_path / "part")


@posix_only
def test_the_worker_and_its_stderr_file_are_closed_when_the_upload_is_over(tmp_path, monkeypatch):
    made, closed = [], []
    real_file = tempfile.TemporaryFile
    monkeypatch.setattr(ingest_pool.tempfile, "TemporaryFile", lambda *a, **k: made.append(real_file(*a, **k)) or made[-1])
    real_close = ingest_pool._Worker.close
    monkeypatch.setattr(ingest_pool._Worker, "close", lambda self: (closed.append(1), real_close(self))[1])
    assert stream(tmp_path / "part")[1] == 3
    assert closed == [1] and len(made) == 1 and made[0].closed
