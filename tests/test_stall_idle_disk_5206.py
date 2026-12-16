"""#5206 (found in #5199): `waiting_disk` was named for a drive the kernel saw idle.

On cloner 1 (11/12) both drawers stood 66 s and the screen, the console and the brain said "waiting for the disk".
chunkcast's own counters said otherwise: `evicted=1655 good=133 busy=0 skipped=0` -- every chunk after the 133rd arrived
half-received and was given up, none was whole and waiting for a drive -- and the round's evidence said the drives sat at
`disk_util_max=18`. `stall.sh` took "datagrams kept coming 2 s after the drawer stopped" for "its own write stands", and
datagrams come whether or not a whole chunk does.

The rule now (a receive pass; `chunkstall.sh`): a drawer is `waiting_disk` only while the kernel says the drive works
(`/sys/block/<dev>/stat`: I/O in flight, or `io_ticks` moving) after the drawer's last byte. A drive not seen working while
chunkcast's `abandoned N` grew after that byte is `waiting_net` with no limit. A stat that was not read is the rule as it
was (principle 5: no evidence is not "idle"), and a fetch is judged as before.

The harness is test_chunk_stall_3336.py's fake clock, with a fake /sys/block/<dev>/stat and chunkcast's stdout.

**בקרה שלילית:** החזרת `stall.sh` ו-`chunkstall.sh` (קובצי הייצור של הצד של הסוכן) מפילה את הטסטים של הסוכן כאן;
החזרת `server/rounds/chunksend.py` מפילה את טסט הנוסח.
"""

from __future__ import annotations

import pytest

from native import requires_native
from test_agent import BASH
from test_chunk_stall_3336 import _ticks

pytestmark = [requires_native(("bash", BASH), "jq", why="the harness of test_chunk_stall_3336.py"), pytest.mark.serial]

#: a drive's /sys/block/<dev>/stat: 11 fields; the 9th is I/O in flight, the 10th io_ticks (ms the drive was busy)
PRE = (
    'export CHUNK_OUT="$RUN_DIR/recv.out"; '
    'io() { mkdir -p "$SYSROOT/sys/block/$1"; echo "1 0 8 4 1 0 8 4 $2 $3 5" > "$SYSROOT/sys/block/$1/stat"; }; '
    # one tick: now, sda bytes, sdb bytes, datagrams, sda (in flight, io_ticks), sdb (in flight, io_ticks), chunks abandoned so far
    'cyc() { io sda "$5" "$6"; io sdb "$7" "$8"; echo "abandoned $9" > "$CHUNK_OUT"; step "$1" "$2" "$3" "$4" 3 3; }; '
)


def _run(tmp_path, drive, abandoned, *, unread=False, pre="", tail=""):
    """Both drawers take bytes until t=101 and then stand; datagrams keep coming every second.
    `drive(t)` = (in flight, io_ticks) of both drives at t; `abandoned(t)` = chunkcast's `abandoned N` at t."""
    calls = ""
    for t in range(100, 108):
        a = (20, 20) if t >= 101 else (10, 10)
        (fa, ta), (fb, tb) = drive(t), drive(t)
        calls += (f"cyc {t} {a[0]} {a[1]} {1000 * (t - 99)} {fa} {ta} {fb} {tb} {abandoned(t)}; " if not unread else
                  f"echo \"abandoned {abandoned(t)}\" > \"$CHUNK_OUT\"; "
                  f"step {t} {a[0]} {a[1]} {1000 * (t - 99)} 3 3; ")
    return _ticks(tmp_path, [], pre=PRE + pre, tail=calls + tail)


IDLE = lambda t: (0, 5000 + 100 * min(t, 101))                # the drive worked up to the last byte and then stopped
BUSY = lambda t: (1, 5000 + 100 * t)                          # I/O in flight all the time: a drive that does not answer
TICKING = lambda t: (0, 5000 + 100 * t)                       # nothing in flight at the sample, but io_ticks keeps moving
LOSING = lambda t: 5 + 3 * max(0, t - 101)                    # chunks given up half-received, still growing after 101
QUIET = lambda t: 5                                           # nothing given up


def test_a_drive_the_kernel_sees_idle_while_chunks_are_given_up_is_not_waiting_for_its_disk(tmp_path):
    """The 11/12 shape: datagrams come, no whole chunk does, the drives sit idle."""
    got = _run(tmp_path, IDLE, LOSING, tail='stall_json sda; echo; echo end')
    assert got["sda"] == ["waiting_net", "101", "-"] and got["sdb"] == ["waiting_net", "101", "-"], got
    assert "waiting_disk" not in got["log"], got["log"]
    assert got["out"].splitlines()[0] == ',"stall":"waiting_net","stall_s":6,"stall_limit_s":null'


@pytest.mark.parametrize("drive", [BUSY, TICKING], ids=["io in flight", "io_ticks moving"])
def test_a_drive_the_kernel_sees_working_is_still_waiting_for_its_disk(tmp_path, drive):
    """The other side of the same fix: a drive that does not take its chunks keeps its name, whatever is abandoned."""
    got = _run(tmp_path, drive, LOSING)
    assert got["sda"] == ["waiting_disk", "101", "120"] and got["sdb"] == ["waiting_disk", "101", "120"], got


def test_an_idle_drive_and_nothing_given_up_is_named_nothing(tmp_path):
    """No evidence of the disk and none of lost chunks: the screen says nothing it cannot back."""
    got = _run(tmp_path, IDLE, QUIET)
    assert got["sda"] is None and got["sdb"] is None, got


def test_chunks_given_up_before_the_drawers_last_byte_prove_nothing_about_the_wait_after_it(tmp_path):
    got = _run(tmp_path, IDLE, lambda t: 5 + 3 * min(t, 100))
    assert got["sda"] is None and got["sdb"] is None, got


def test_a_stat_that_was_not_read_is_the_rule_as_it_was(tmp_path):
    """No /sys/block/<dev>/stat: not "idle" (principle 5). Datagrams came after the drawer stopped: the disk, as before."""
    got = _run(tmp_path, IDLE, LOSING, unread=True)
    assert got["sda"] == ["waiting_disk", "101", "120"] and got["sdb"] == ["waiting_disk", "101", "120"], got


def test_a_fetch_is_not_judged_by_the_kernels_idle_drive(tmp_path):
    """A fetch has no datagrams: its stream counter is the chunks taken. An idle drive there is judged as before."""
    steps = [(100, 10, 10, 1000, 3, 3, 1), (101, 20, 20, 1000, 3, 3, 2)] + [
        (t, 20, 20 + 10 * (t - 101), 1000, 3, 3, t - 99) for t in range(102, 108)]
    for d in ("sda", "sdb"):
        stat = tmp_path / "run" / "sysroot" / "sys" / "block" / d / "stat"
        stat.parent.mkdir(parents=True)
        stat.write_bytes(b"1 0 8 4 1 0 8 4 0 5000 5" + bytes([10]))
    got = _ticks(tmp_path, steps, pre="export CHUNK_TELL=1; ")
    assert got["sda"] == ["waiting_disk", "101", "120"], got


def test_the_end_of_the_pass_removes_what_the_sampling_left(tmp_path):
    got = _run(tmp_path, IDLE, LOSING, tail='chunk_stall_end sda sdb; ls "$RUN_DIR" "$RUN_DIR/targets/sda"')
    assert "stall.io" not in got["out"] and "stall.ab" not in got["out"], got["out"]
    assert got["sda"] is None


def test_the_journal_does_not_say_packets_were_lost_in_the_network_without_knowing():
    from server.rounds import chunksend

    why = chunksend.net_gap_why(False)
    assert "שאבדו ברשת" not in why and "לא נקבע" in why and "דיסק לא דילג" in why, why
    assert "ניתוק רשת" in chunksend.net_gap_why(True)
