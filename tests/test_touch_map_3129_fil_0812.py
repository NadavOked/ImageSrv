"""#3129 -- what the 08/12 recount found still silent in the files/state table: B-FIL-02, B-FIL-01, and `room._int` (A-DB-08).

* **B-FIL-02** (`verdict.sh` `_machine_state`): a drawer whose `state` file cannot be read (or is empty) already counted as failed
  (#3129), but `cat 2>/dev/null` made that silent: the machine ended `partial` with no sentence saying why. The reason (the OS's
  own words, or "is empty") now goes to the agent log -- the FILE only: `_machine_state` is captured with `$(...)`, so a line on
  stdout would become the machine's state.
* **B-FIL-01** (`capture.sh`, `lccopy.sh`): `tail -n 1 partclone.log 2>/dev/null` made "the log cannot be read" read as "the tool said
  nothing". The two are now different sentences; an empty log is still "nothing".
* **`room._wave_pace`** called `_int(d.get("bytes_total"))` without the field name, so a bad number was warned about as `field ?`.

**Negative control:** `verdict.sh`, `capture.sh`, `lccopy.sh` and `room.py` back to the base: the unreadable cases lose their sentence
(the asserts on the log text fail); the readable and the empty-log cases pass in both states.
"""

from __future__ import annotations

import logging

import pytest

from native import requires_native
from test_agent import BASH, posix

needs_bash = requires_native(("bash", BASH))


# --- B-FIL-02 -------------------------------------------------------------------------------------------------------------


def _machine(tmp_path, script):
    from test_cancel_drawer_1386_agent import _agent
    from test_timeouts import log_of
    out = _agent(tmp_path, script + '; _machine_state "sda sdb"')
    return out.stdout.split(), log_of(tmp_path / "run")


@needs_bash
def test_a_state_file_that_is_missing_is_counted_failed_and_said_in_the_log_only(tmp_path):
    answer, log = _machine(tmp_path, 'echo done > "$RUN_DIR/targets/sda/state"; rm -f "$RUN_DIR/targets/sdb/state"')
    assert answer == ["partial"], answer                  # the answer is unchanged, and the sentence did not leak into it
    assert "drawer sdb: state No such file or directory -- counted as failed, the machine is not done" in log, log
    assert "drawer sda" not in log, log


@needs_bash
def test_an_empty_state_file_is_said_to_be_empty(tmp_path):
    answer, log = _machine(tmp_path, 'echo done > "$RUN_DIR/targets/sda/state"; : > "$RUN_DIR/targets/sdb/state"')
    assert answer == ["partial"], answer
    assert "drawer sdb: state is empty -- counted as failed" in log, log


@needs_bash
def test_readable_states_say_nothing(tmp_path):
    answer, log = _machine(tmp_path, 'echo done > "$RUN_DIR/targets/sda/state"; echo failed > "$RUN_DIR/targets/sdb/state"')
    assert answer == ["partial"], answer
    assert "counted as failed" not in log, log


# --- B-FIL-01: capture.sh -------------------------------------------------------------------------------------------------


def _capture_fail(tmp_path, partclone_body):
    from test_capture_refusals import ONE_PARTITION, capture_run
    from test_fanout_hash_1438 import CURL_KEEP
    from test_timeouts import log_of
    stubs = {"sgdisk": ONE_PARTITION, "curl": CURL_KEEP, "partclone.dd": partclone_body}
    _box, run, out = capture_run(tmp_path, stubs=stubs, env={"UPLOADED": posix(tmp_path / "uploaded.bin")})
    return out, log_of(run)


#: a partclone that fails; `-L <file>` is where the agent expects its log, and TOOL_SAYS is what it writes there
FAILS_WITH_LOG = """#!/bin/sh
while [ $# -gt 0 ]; do
    if [ "$1" = -L ]; then shift; printf '%s\\n' "$TOOL_SAYS" > "$1"; fi
    shift
done
exit 1
"""
FAILS_WITHOUT_LOG = "#!/bin/sh\nexit 1\n"


@needs_bash
def test_a_tool_log_that_cannot_be_read_is_not_reported_as_the_tool_saying_nothing(tmp_path):
    _out, log = _capture_fail(tmp_path, FAILS_WITHOUT_LOG)
    assert "capture tool said: (partclone.log not readable:" in log, log
    assert "said: nothing" not in log, log


@needs_bash
def test_a_tool_log_with_a_line_is_quoted(tmp_path, monkeypatch):
    monkeypatch.setenv("TOOL_SAYS", "Partclone fail: read error at block 77")
    _out, log = _capture_fail(tmp_path, FAILS_WITH_LOG)
    assert "capture tool said: Partclone fail: read error at block 77" in log, log


@needs_bash
def test_an_empty_tool_log_is_still_the_tool_saying_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("TOOL_SAYS", "")
    _out, log = _capture_fail(tmp_path, FAILS_WITH_LOG)
    assert "capture tool said:" in log and "not readable" not in log, log


# --- B-FIL-01: lccopy.sh --------------------------------------------------------------------------------------------------


def _judge(tmp_path, tool_log):
    """lccopy.sh lc_judge on a write that failed: the reason the operator reads, with the tool's last line (or the fact it was unreadable)."""
    from test_local_clone_agent import run as lc_run
    setup = ('d=$RUN_DIR/targets/sda; mkdir -p "$LC/run"; target_init sda 100; ata_capture() { :; }; '
             'echo "$d/feed failed 5 write error" > "$LC/run/fanout.out"; echo 1 > $d/pipeline.rc; echo 0 > $d/tee.rc; '
             + tool_log +
             'lc_judge sda 3 aaaaaaaaaaaaaaaa ntfs > /dev/null; echo "err=$(cat $d/error 2>/dev/null)"; true')
    out = lc_run(tmp_path, setup)
    assert out.returncode == 0, out.stderr
    return out.stdout


@needs_bash
def test_a_local_clone_failure_says_when_the_tool_log_could_not_be_read(tmp_path):
    out = _judge(tmp_path, "rm -f $d/partclone.log; ")
    assert "partclone.log לא נקרא" in out, out


@needs_bash
def test_a_local_clone_failure_quotes_the_tool_log_when_it_has_a_line(tmp_path):
    out = _judge(tmp_path, "printf 'Partclone fail: boom\\n' > $d/partclone.log; ")
    assert "· Partclone fail: boom" in out and "לא נקרא" not in out, out


# --- room._int ------------------------------------------------------------------------------------------------------------


def test_the_wave_pace_names_the_field_whose_number_is_not_a_number(caplog):
    pytest.importorskip("fastapi")
    from server.rounds import room as room_mod
    from test_room_pace import _machines
    room_mod._BAD_INT_SEEN.clear()
    with caplog.at_level(logging.WARNING, logger="imagesrv.room"):
        pace = room_mod._wave_pace("2026-11-17T17:16:48+00:00", _machines(
            {"state": "writing", "bytes_written": "x", "bytes_total": "y", "rate_bps": None, "eta_s": None}))
    said = [r.getMessage() for r in caplog.records]
    assert any("report field bytes_total is not a number" in m for m in said), said
    assert any("report field bytes_written is not a number" in m for m in said), said
    assert not any("report field ? " in m for m in said), said
    assert pace["eta_s"] is None
