"""#2032 -- a local clone whose targets each read the source on their own.

The shared stream is paced by its slowest target. When the source cannot seek
(rotational=0) each target gets a reader of its own -- a lane -- and the lane that
ends first is verified while the others still copy. Stubbed ``partclone``/``fanout``
(``test_local_clone_agent.STREAM_STUBS``); the real fanout is ``test_fanout.py``'s.

What is checked, and why it is not "it runs":

* the decision is made on positive evidence -- an unreadable kind is not an SSD;
* the source is read once per target in lanes and once in all in the shared stream;
* the fast target is verified BEFORE the slow target has finished writing;
* the files lanes would otherwise fight over (plan, dmesg, manifest, the bad-sector
  question) are not shared; the buffer budget is divided by the lanes;
* the screen's counter follows the slowest lane, and a failed lane does not hold it back.
"""

from __future__ import annotations

import re
import hashlib
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_cloner_gui import BASH, posix
from agentlib import lib_path
from test_local_clone_agent import REPO, STREAM_STUBS, run
from test_lc_raw_2017 import STUB as _RAW_STUB

pytestmark = requires_native(("bash", BASH))

DATA = b"imagesrv" * 4096


# --- the decision (lclane.sh lc_readers) ------------------------------------------

def _decide(tmp_path: Path, rotational: str | None, targets: int, **env) -> tuple[str, str]:
    """(LC_MODE, the log's words) for a source whose queue/rotational reads `rotational`."""
    q = tmp_path / "sys" / "block" / "sdc" / "queue"; q.mkdir(parents=True)
    if rotational is not None:
        (q / "rotational").write_text(rotational, newline="\n")
    out = run(tmp_path, f'lc_readers sdc {targets}; echo "mode=$LC_MODE"; cat "$LOG_FILE" 2>/dev/null; true',
              SYSROOT=posix(tmp_path), **env)
    assert out.returncode == 0, out.stderr
    mode = next(l for l in out.stdout.splitlines() if l.startswith("mode=")).split("=")[1]
    return mode, out.stdout


@pytest.mark.parametrize("rot,targets,want", [
    ("0\n", 2, "each"),          # an SSD, two targets: a reader each
    ("0\n", 3, "each"),
    ("0\n", 1, "shared"),        # one target: nothing to separate
    ("1\n", 2, "shared"),        # a HDD: readers would jump the head (owner 22/10)
    ("1\n", 3, "shared"),
    (None, 2, "shared"),         # not readable is not "an SSD" (principle 5)
    ("\n", 2, "shared"),
    ("2\n", 2, "shared"),        # a value nobody defined
    ("rotational", 2, "shared"),
])
def test_each_target_reads_on_its_own_only_when_the_source_is_known_not_to_seek(tmp_path, rot, targets, want):
    mode, out = _decide(tmp_path, rot, targets)
    assert mode == want, out
    if targets >= 2:
        assert "#2032" in out, out                       # the choice is in the log, whichever way it went


def test_the_choice_can_be_forced_for_measuring_and_a_measurement_run_stays_shared(tmp_path):
    assert _decide(tmp_path / "a", "1\n", 2, LC_READERS="each")[0] == "each"
    assert _decide(tmp_path / "b", "0\n", 2, LC_READERS="shared")[0] == "shared"
    assert _decide(tmp_path / "c", "0\n", 2, LC_EXP_DIRECT="1")[0] == "shared"   # lctune.sh's knob is a shared-stream measurement


# --- the copy ---------------------------------------------------------------------

#: a source read is logged; the slow target's write waits (a slow disk holds the stream back)
STUBS = {
    **STREAM_STUBS,
    "partclone.dd": r'''#!/bin/sh
src=; out=
while [ $# -gt 0 ]; do case "$1" in -s) src=$2; shift 2 ;; -O) out=$2; shift 2 ;; *) shift ;; esac; done
if [ "$src" = - ]; then
    case "$out" in *"${STUB_SLOW:-none}1") sleep "${STUB_SLOW_S:-0}" ;; esac
    cat > "$out"; echo "wrote $out" >> "$STUB_BOX/order.log"
else
    echo "read $src" >> "$STUB_BOX/reads.log"
    [ -z "${STUB_READ_S:-}" ] || { sleep "$STUB_READ_S" > /dev/null & wait $!; }   # a slow source: a stop must be able to end it
    cat "$src"
fi
''',
}


def _copy(tmp_path: Path, rotational: str, targets: str = "sda sdb", extra: str = "", fanout_dir: Path | None = None,
          data: bytes = DATA, **env) -> tuple[str, Path]:
    box = tmp_path / "box"; stubs = box / "stubs"; dev = box / "dev"; dev.mkdir(parents=True)
    q = box / "sys" / "block" / "sdc" / "queue"; q.mkdir(parents=True)
    (q / "rotational").write_text(rotational, newline="\n")
    (dev / "sdc1").write_bytes(data)
    make = [f"mkdir -p {posix(stubs)!r}"]
    for name, body in STUBS.items():   # from bash: a Windows-made file is not executable in Git Bash
        if name == "fanout" and fanout_dir is not None:
            continue                   # the real one, compiled from agent/fanout.c
        make += [f"cat > {posix(stubs)}/{name} <<'STUB'\n{body}STUB", f"chmod 0755 {posix(stubs)}/{name}"]
    t = "\n".join(make) + "\n"
    real = f"{posix(fanout_dir)}:" if fanout_dir is not None else ""
    t += (f'export PATH="$(cd {posix(stubs)!r} && pwd):{real}$PATH" STUB_BOX={posix(box)!r} DEVROOT={posix(dev)!r} '
          f'SYSROOT={posix(box)!r}; : > "$STUB_BOX/order.log"; : > "$STUB_BOX/reads.log"; ')
    t += 'mkdir -p "$LC/run"; ata_capture() { :; }; '
    t += f'for d in {targets}; do target_init $d 100; done; '
    t += 'manifest_plan() { echo "tag=${PREP_TAG:-}" >> "$STUB_BOX/tags"; echo "1|g|r|dd|0|0|f|s|x|u|uuid|a"; }; '
    # the verification is lc_finish's own tests'; here it is the moment it is asked for that counts
    t += 'lc_finish() { shift; for d in "$@"; do echo "finish $d" >> "$STUB_BOX/order.log"; done; }; '
    t += '_fanout_buffer() { echo "buffer n=$1" >> "$STUB_BOX/tags"; echo 4194304; }; '
    t += extra
    t += f'_lk_m="$LC/run/manifest.json"; echo \'{{"partitions":[]}}\' > "$_lk_m"; _lk_src=sdc; lc_copy_dispatch {targets}; echo "rc=$?"; '
    t += f'for d in {targets}; do echo "$d=$(cat $RUN_DIR/targets/$d/state)|$(cat $RUN_DIR/targets/$d/lc_ok 2>/dev/null)|$(cat $RUN_DIR/targets/$d/error 2>/dev/null)"; done'
    out = run(tmp_path, t, timeout=120, WAIT_HELPER_S="20", WAIT_DRAWER_S="20", LC_LANE_POLL_S="1", **env)
    assert out.returncode == 0, out.stderr
    return out.stdout, box


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def test_an_ssd_source_is_read_once_per_target_and_each_gets_the_whole_partition(tmp_path):
    out, box = _copy(tmp_path, "0\n")
    assert "rc=0" in out and "sda=waiting|1|" in out and "sdb=waiting|1|" in out, out
    reads = _lines(box / "reads.log")
    assert len(reads) == 2, reads                                   # a reader each
    assert (box / "dev" / "sda1").read_bytes() == DATA == (box / "dev" / "sdb1").read_bytes()
    for d in ("sda", "sdb"):                                        # each lane kept its own evidence
        assert (tmp_path / "run" / "lc" / "run" / f"lane.{d}" / "source.sha").read_text().startswith("1|"), d
        assert (tmp_path / "run" / "lc" / "run" / f"lane.{d}" / "lane.rc").read_text().strip() == "0"
    assert not (tmp_path / "run" / "lc" / "run" / "source.sha").exists()  # nothing was written to the shared place


def test_a_rotational_source_keeps_the_one_shared_stream(tmp_path):
    out, box = _copy(tmp_path, "1\n")
    assert "rc=0" in out and "sda=waiting|1|" in out and "sdb=waiting|1|" in out, out
    assert len(_lines(box / "reads.log")) == 1, _lines(box / "reads.log")     # read once, fanned out
    assert not (tmp_path / "run" / "lc" / "run" / "lanes").exists()
    assert (tmp_path / "run" / "lc" / "run" / "source.sha").exists()
    assert not any(l.startswith("finish") for l in _lines(box / "order.log"))   # lc_run verifies them, all together


def test_the_fast_target_is_verified_while_the_slow_one_still_writes(tmp_path):
    out, box = _copy(tmp_path, "0\n", STUB_SLOW="sdb", STUB_SLOW_S="4")
    assert "rc=0" in out and "sda=waiting|1|" in out and "sdb=waiting|1|" in out, out
    order = _lines(box / "order.log")
    assert order.index("finish sda") < next(i for i, l in enumerate(order) if l.endswith("/sdb1") and l.startswith("wrote")), order
    # and the slow one is verified too -- its own turn, after it ended
    assert order.index("finish sdb") > next(i for i, l in enumerate(order) if l.endswith("/sdb1") and l.startswith("wrote")), order
    assert (tmp_path / "run" / "lc" / "run" / "finished").read_text().split() == ["sda", "sdb"]


def test_a_target_that_took_other_bytes_fails_alone_and_is_not_verified(tmp_path):
    out, box = _copy(tmp_path, "0\n", STUB_CORRUPT="sdb")
    assert "rc=0" in out and "sda=waiting|1|" in out, out
    assert "sdb=failed||" in out and "שונה מהמקור" in out, out
    order = _lines(box / "order.log")
    assert "finish sda" in order and "finish sdb" not in order, order   # a failed lane's target is not "verified"


def test_every_lane_failing_is_no_target_left(tmp_path):
    out, box = _copy(tmp_path, "0\n", STUB_NO_HASH="1")
    assert "rc=1" in out, out
    for d in ("sda", "sdb"):
        assert f"{d}=failed||" in out, out
    assert not any(l.startswith("finish") for l in _lines(box / "order.log"))


def test_lanes_do_not_share_the_plan_file_and_divide_the_buffer(tmp_path):
    """restore.sh names the plan file by `$$` (the parent's, in every lane) and PREP_TAG; and the memory
    a drawer's buffer may take is the machine's, divided by everyone who holds one."""
    _, box = _copy(tmp_path, "0\n", targets="sda sdb sdd")
    tags = _lines(box / "tags")
    plan_tags = sorted(l for l in tags if l.startswith("tag="))
    assert len(plan_tags) == 3 and len(set(plan_tags)) == 3, plan_tags
    assert [l for l in tags if l.startswith("buffer")] == ["buffer n=3"] * 3, tags   # 1 drawer x 3 lanes


def test_a_stop_ends_every_lane_and_nothing_is_verified(tmp_path):
    """The screen's "עצור": stop.req ends each lane's source reader; the copy says 2 and no lane is
    verified after it."""
    out, box = _copy(tmp_path, "0\n", STUB_READ_S="30", extra='( sleep 2; : > "$LC/stop.req" ) & ')
    assert "rc=2" in out, out
    assert not any(l.startswith("finish") for l in _lines(box / "order.log")), _lines(box / "order.log")


def test_a_lane_that_was_killed_is_a_failed_target_not_a_silent_one(tmp_path):
    """No word from a lane (the OOM killer, say) is "not verified" -- never a pass, never a hang."""
    out, box = _copy(tmp_path, "0\n", extra='_lc_copy_parts() { if [ "$1" = sdb ]; then kill -9 $BASHPID; fi; return 0; }; ')
    assert "rc=0" in out and "sda=waiting" in out, out
    assert "sdb=failed||" in out and "נעלם בלי דיווח" in out, out
    order = _lines(box / "order.log")
    assert "finish sda" in order and "finish sdb" not in order, order


#: sdb's lane dies with its partition in flight, as lc_stream leaves one: the source reader (src.pid), the relay's
#: reader (reader.pid) and the writer (pipeline.pid). %s = what the writer does.
_DYING_LANE = (
    '_lc_copy_parts() { if [ "$1" = sdb ]; then '
    'echo "1|copy" > "$LC_LANE/cur"; d="$RUN_DIR/targets/sdb"; '
    'sleep 300 > /dev/null 2>&1 & echo $! > "$LC_LANE/src.pid"; sleep 300 > /dev/null 2>&1 & echo $! > "$d/reader.pid"; '
    '( %s ) > /dev/null 2>&1 & echo $! > "$d/pipeline.pid"; '
    'kill -9 $BASHPID; fi; return 0; }; '
    # the failed mark is the moment the table is wiped: a writer still going then writes under the wipe
    'fail_written_target() { echo "marked $1 writer_alive=$(kill -0 "$(cat "$RUN_DIR/targets/$1/pipeline.pid" 2>/dev/null)" 2>/dev/null && echo yes || echo no)" '
    '>> "$STUB_BOX/order.log"; target_set "$1" failed "$2"; }; '
)
_POLITE_WRITER = 'while kill -0 "$(cat "$d/reader.pid")" 2>/dev/null; do sleep 0.2; done'   # ends when its reader does
_DEAF_WRITER = "trap '' TERM; while :; do sleep 0.2; done"


def _reap(box: Path) -> None:
    """What a test left running (the control runs leave it): by the pids the lane wrote."""
    for f in box.parent.rglob("*.pid"):
        subprocess.run(["bash", "-c", f'kill -9 "$(cat {posix(f)!r})" 2>/dev/null; true'], stdin=subprocess.DEVNULL)


def test_a_lane_that_died_leaves_no_writer_behind_when_its_target_is_marked_failed(tmp_path):
    """The lane's subshell is gone but its partclone/fanout are not (no job control: killing it reaches none
    of them). The failed mark wipes the table; a writer still going then writes under the wipe."""
    try:
        out, box = _copy(tmp_path, "0\n", extra=_DYING_LANE % _POLITE_WRITER)
    finally:
        _reap(tmp_path / "box")
    assert "sdb=failed||" in out and "נעלם בלי דיווח" in out, out
    order = _lines(box / "order.log")
    assert "marked sdb writer_alive=no" in order, order
    assert "finish sda" in order and "finish sdb" not in order, order


def test_ending_a_dead_lanes_children_has_a_ceiling_even_for_a_writer_that_will_not_end(tmp_path):
    import time
    t0 = time.monotonic()
    try:
        out, _ = _copy(tmp_path, "0\n", extra=_DYING_LANE % _DEAF_WRITER, LC_LANE_STOP_S="2")
    finally:
        _reap(tmp_path / "box")
    assert "sdb=failed||" in out and "rc=0" in out, out
    assert time.monotonic() - t0 < 25, time.monotonic() - t0     # a ceiling, not for ever (the run's own timeout is 120)


def test_a_dead_lane_between_partitions_has_no_children_to_stop(tmp_path):
    """No partition in flight (cur says done): a pid left in a file may be anyone's by now -- not killed."""
    out = run(tmp_path, 'mkdir -p "$LC/run/lane.sdb"; target_init sdb 100; echo "1|done" > "$LC/run/lane.sdb/cur"; '
              'sleep 30 > /dev/null 2>&1 & p=$!; echo $p > "$LC/run/lane.sdb/src.pid"; echo $p > "$RUN_DIR/targets/sdb/reader.pid"; '
              '_lc_lane_stop sdb "$LC/run/lane.sdb"; kill -0 $p 2>/dev/null && echo alive || echo killed; kill $p')
    assert out.stdout.split()[-1] == "alive", out.stdout + out.stderr


def test_a_stop_when_a_lane_is_done_copying_ends_the_copy_and_nothing_is_verified_after(tmp_path):
    """lc_lane_finish returned 0 on a stop, leaving the target unmarked and unlisted: lc_run then verified
    and grew it, the stop ignored. Now: 2, a failed target, and lc_run (rc=2) verifies nothing."""
    out, box = _copy(tmp_path, "0\n", extra='_lc_copy_parts() { : > "$LC/stop.req"; return 0; }; ')
    assert "rc=2" in out, out
    for d in ("sda", "sdb"):
        assert f"{d}=failed|" in out, out
    assert "השיכפול נעצר לפני האימות" in out, out
    assert not any(l.startswith("finish") for l in _lines(box / "order.log")), _lines(box / "order.log")
    assert (tmp_path / "run" / "lc" / "run" / "finished").read_text().split() == ["sda", "sdb"]   # lc_unfinished lists nobody


def test_the_buffer_share_is_not_inherited_by_a_later_shared_stream(tmp_path):
    out = run(tmp_path, 'LC_LANES=3; _lk_m=m.json; _lk_src=sdc; lc_readers() { LC_MODE=shared; }; '
              '_lc_copy_parts() { echo "lanes=$LC_LANES"; }; lc_copy_dispatch sda sdb')
    assert out.stdout.split() == ["lanes=1"], out.stdout + out.stderr


# --- the real fanout -----------------------------------------------------------------

@pytest.fixture(scope="module")
def fanout_dir(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("fanout-bin")
    subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-o", str(out / "fanout"),
                    str(REPO / "agent" / "fanout.c")], check=True, stdin=subprocess.DEVNULL)
    return out


@requires_native("gcc", posix=True, why="the real fanout needs gcc and fifos")
def test_lanes_with_the_real_fanout_each_target_agrees_with_its_own_read_of_the_source(tmp_path, fanout_dir):
    """The stand-in hash of the stubs is md5; here it is fanout's own xxh64 and -P counter, through
    lc_judge's four records, one lane per target -- and a lane's counter is its own."""
    payload = hashlib.sha256(b"2032").digest() * (8 * 1024 * 1024 // 32)
    out, box = _copy(tmp_path, "0\n", fanout_dir=fanout_dir, data=payload, STUB_SLOW="sdb", STUB_SLOW_S="2")
    assert "rc=0" in out and "sda=waiting|1|" in out and "sdb=waiting|1|" in out, out
    assert (box / "dev" / "sda1").read_bytes() == payload == (box / "dev" / "sdb1").read_bytes()
    r = tmp_path / "run" / "lc" / "run"
    for d in ("sda", "sdb"):
        sha = (r / f"lane.{d}" / "source.sha").read_text().strip()
        assert re.fullmatch(r"1\|[0-9a-f]{16}", sha), sha                  # fanout's xxh64, 16 hex
        assert (r / f"lane.{d}" / "bytes.1").read_text().split()[-1] == str(len(payload)), d
    assert len(_lines(box / "reads.log")) == 2


# --- the files lanes share: the manifest, the question, the watchers -------------------

def test_a_lane_marking_a_partition_raw_marks_its_own_manifest_not_the_shared_one(tmp_path):
    """lc_raw_mark rewrote the one manifest every lane's read-back and note read: a partition that one
    target's source read turned raw made its neighbour's (copied smart) read-back raw too. A lane keeps
    its own copy of the plan; the shared one is the plan, and stays it."""
    out = run(tmp_path, 'mkdir -p "$LC/run/lane.a"; m="$LC/run/manifest.json"; '
              'jq -n \'{partitions: [{index: 1, fs: "ntfs", size_bytes: 4096, copy: "smart", expandable: true}]}\' > "$m"; '
              'cp "$m" "$LC/run/lane.a/manifest.json"; disk_port() { echo 3; }; '
              'lc_stream() { if [ "$2" = ntfs ]; then LC_SRC_RC=1; return 3; fi; return 0; }; '   # partclone refuses, the raw stream reads
              '( LC_LANE="$LC/run/lane.a"; lc_stream_any 1 ntfs sdc sda; echo "rc=$?" ); '
              'echo "shared=$(jq -r ".partitions[0].copy" "$m") lane=$(jq -r ".partitions[0].copy" "$LC/run/lane.a/manifest.json")"')
    assert out.returncode == 0, out.stderr
    assert out.stdout.split()[-3:] == ["rc=0", "shared=smart", "lane=raw"], out.stdout + out.stderr


def test_each_lane_is_verified_against_its_own_copy_of_the_plan(tmp_path):
    out, box = _copy(tmp_path, "0\n", extra='lc_finish() { echo "finish $2 on ${1#$LC/run/}" >> "$STUB_BOX/order.log"; }; ')
    assert "rc=0" in out, out
    order = _lines(box / "order.log")
    assert "finish sda on lane.sda/manifest.json" in order and "finish sdb on lane.sdb/manifest.json" in order, order


def test_lanes_meeting_the_same_bad_sector_ask_the_operator_once(tmp_path):
    out = run(tmp_path, 'mkdir -p "$LC/run"; '
              '_lc_rescue_ask_now() { echo ask >> "$LC/run/asked"; sleep 2; echo continue; }; '
              '( LC_LANE=a; echo "A=$(lc_rescue_ask sdc 4)" ) & ( LC_LANE=b; sleep 0.3; echo "B=$(lc_rescue_ask sdc 4)" ) & wait; '
              '( LC_LANE=c; echo "C=$(lc_rescue_ask sdc 5)" ) ; '
              'echo "asked=$(wc -l < "$LC/run/asked" | tr -d " ")"; (unset LC_LANE; echo "plain=$(lc_rescue_ask sdc 4)")',
              timeout=60, LC_RESCUE_ASK_S="5")
    assert out.returncode == 0, out.stderr
    got = sorted(out.stdout.split())
    assert got == ["A=continue", "B=continue", "C=continue", "asked=2", "plain=continue"], out.stdout
    # A and B asked about partition 4 once between them; C is another partition; the plain call is not a lane


def test_each_lanes_watcher_reads_its_own_dmesg_file(tmp_path):
    """drawer_watch's `dmesg > file` truncates: two watchers on one file blind each other."""
    out = run(tmp_path, 'drawer_dead_reason() { echo "$3" >> "$RUN_DIR/seen"; return 1; }; dmesg() { echo x; }; '
              'mkdir -p "$RUN_DIR/targets/sda"; echo writing > "$RUN_DIR/targets/sda/state"; '
              '( sleep 1.5 ) & p=$!; LC_LANE="$LC/run/lane.sda" drawer_watch $p 1 sda; wait; '
              '( sleep 1.5 ) & p=$!; drawer_watch $p 1 sda; wait; cat "$RUN_DIR/seen"', timeout=60, WAIT_POLL_S="1")
    names = sorted({Path(l).name for l in out.stdout.split()})
    assert names == ["dmesg.watch", "dmesg.watch.lane.sda"], out.stdout + out.stderr


# --- #2023's inline read-back in lanes ---------------------------------------------------

@pytest.mark.parametrize("rot,want", [
    ({"sdc": "0", "sda": "0", "sdb": "0"}, "1"),   # every disk known not to seek: inline in every lane
    ({"sdc": "0", "sda": "0", "sdb": "1"}, "0"),   # sdb rotational: not in sda's lane either
    ({"sdc": "0", "sda": "0"}, "0"),               # sdb's kind not read: not in sda's lane either
])
def test_every_lane_makes_the_one_inline_choice_of_the_partition(tmp_path, rot, want):
    """readbackinline.sh records one choice per partition (selected.<i>) and lc_finish collects it for every
    target. A lane holds one target: deciding by its own disk alone, an SSD lane selected the partition and a
    HDD lane beside it wrote no inline result -- "not checked" instead of its full read-back after the copy."""
    for d, v in rot.items():
        q = tmp_path / "sys" / "block" / d / "queue"; q.mkdir(parents=True)
        (q / "rotational").write_text(v + "\n", newline="\n")
    out = run(tmp_path, f'. {posix(lib_path("readbackinline.sh"))!r}; mkdir -p "$LC/run/inline"; echo inline > "$LC/run/inline/mode"; '
              'lc_src_node() { echo /dev/sdc1; }; for d in sda sdb; do target_init $d 100; done; '
              '_lc_copy_parts() { rb_inline_select 1 ntfs sdc "$@"; echo "$1=$LC_INLINE" >> "$LC/run/got"; return 1; }; '
              '_lk_m="$LC/run/manifest.json"; echo "{}" > "$_lk_m"; lc_lanes 2 sda sdb; sort "$LC/run/got"; ls "$LC/run/inline"',
              timeout=60, SYSROOT=posix(tmp_path), LC_LANE_POLL_S="1", WAIT_DRAWER_S="20", WAIT_READBACK_S="20")
    assert out.returncode == 0, out.stderr
    lines = out.stdout.split()   # the log is on stdout too
    assert [l for l in lines if l.startswith(("sda=", "sdb="))] == [f"sda={want}", f"sdb={want}"], out.stdout + out.stderr
    assert ("selected.1" in lines) == (want == "1"), out.stdout


# --- the screen (lcgui.sh lc_gui_dir / lc_gui_run) --------------------------------------

def _gui(tmp_path: Path, lanes: dict[str, tuple[str, int]], mid: str = "") -> str:
    """lc_run's `copied` field for lanes {target: (state, bytes)}."""
    parts = ["mkdir -p \"$LC/run\"; "]
    for d, (state, n) in lanes.items():
        parts.append(f'mkdir -p "$RUN_DIR/targets/{d}" "$LC/run/lane.{d}"; echo {state} > "$RUN_DIR/targets/{d}/state"; '
                     f'echo {n} > "$LC/run/lane.{d}/bytes.1"; echo {d} >> "$LC/run/lanes"; ')
    out = run(tmp_path, "".join(parts) + mid + 'lc_gui_run | sed -n "s/^lc_run=//p" | cut -d"|" -f3')
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_the_bar_follows_the_slowest_lane(tmp_path):
    assert _gui(tmp_path, {"sda": ("writing", 900), "sdb": ("writing", 300), "sdd": ("writing", 600)}) == "300"


def test_a_failed_lane_does_not_hold_the_bar_back(tmp_path):
    assert _gui(tmp_path, {"sda": ("writing", 900), "sdb": ("failed", 10)}) == "900"


def test_all_lanes_failed_still_reads_a_lane_not_nothing(tmp_path):
    assert _gui(tmp_path, {"sda": ("failed", 400), "sdb": ("failed", 10)}) == "400"


def test_without_lanes_the_screen_reads_the_run_directory_as_before(tmp_path):
    r = tmp_path / "run" / "lc" / "run"; r.mkdir(parents=True)
    (r / "bytes.1").write_text("1000\n", newline="\n")
    out = run(tmp_path, 'lc_gui_run | sed -n "s/^lc_run=//p" | cut -d"|" -f3')
    assert out.stdout.strip() == "1000", out.stdout + out.stderr


def test_the_partition_states_come_from_the_lane_the_bar_follows(tmp_path):
    """`cur` / source.sha live in the lane: the fast lane being done with partition 1 is not "done" until the slow one is."""
    mid = ('echo \'{"partitions":[{"index":1,"role":"data","fs":"dd","used_bytes":100,"size_bytes":100}]}\' > "$LC/run/manifest.json"; '
           'echo "1|copy" > "$LC/run/lane.sdb/cur"; echo "1|done" > "$LC/run/lane.sda/cur"; echo "1|abc" > "$LC/run/lane.sda/source.sha"; ')
    parts = ["mkdir -p \"$LC/run\"; "]
    for d, (state, n) in {"sda": ("writing", 100), "sdb": ("writing", 40)}.items():
        parts.append(f'mkdir -p "$RUN_DIR/targets/{d}" "$LC/run/lane.{d}"; echo {state} > "$RUN_DIR/targets/{d}/state"; '
                     f'echo {n} > "$LC/run/lane.{d}/bytes.1"; echo {d} >> "$LC/run/lanes"; ')
    out = run(tmp_path, "".join(parts) + mid + 'lc_gui_run | grep "^lc_part="')
    assert out.returncode == 0, out.stderr
    assert out.stdout.split("|")[5] == "copy", out.stdout       # field 6: wait|copy|done|failed


def test_the_retry_round_of_a_lane_reaches_the_screen(tmp_path):
    """lcraw.sh writes `-P <lane>/retry.round`; the screen read $LC/run/retry.round only."""
    parts = ['mkdir -p "$LC/run"; ']
    for d, n in {"sda": 100, "sdb": 40}.items():
        parts.append(f'mkdir -p "$RUN_DIR/targets/{d}" "$LC/run/lane.{d}"; echo writing > "$RUN_DIR/targets/{d}/state"; '
                     f'echo {n} > "$LC/run/lane.{d}/bytes.1"; echo {d} >> "$LC/run/lanes"; ')
    out = run(tmp_path, "".join(parts) + 'echo "2 3" > "$LC/run/lane.sda/retry.round"; lc_gui_run | grep "^lc_retry="')
    assert out.returncode == 0, out.stderr
    assert out.stdout.split() == ["lc_retry=2|3"], out.stdout + out.stderr


# --- the verified-already list, and the wiring -------------------------------------------

def test_a_lane_verified_target_is_not_verified_twice(tmp_path):
    out = run(tmp_path, 'mkdir -p "$LC/run"; echo sdb >> "$LC/run/finished"; echo "[$(lc_unfinished sda sdb sdd)]"; '
              'rm "$LC/run/finished"; echo "[$(lc_unfinished sda sdb)]"')
    assert out.stdout.split("\n")[:2] == ["[sda sdd ]", "[sda sdb ]"], out.stdout + out.stderr


def test_lc_finish_with_nothing_left_to_verify_does_nothing(tmp_path):
    out = run(tmp_path, 'readback_local() { echo READBACK; }; lc_finish m.json; echo "rc=$?"')
    assert out.stdout.split() == ["rc=0"], out.stdout + out.stderr


def test_the_agent_loads_lanes_between_the_copy_and_the_controller():
    agent = (Path(__file__).resolve().parent.parent / "agent" / "imagesrv-agent").read_text(encoding="utf-8")
    assert agent.index('lcraw.sh"; . "$LIB_DIR/lclane.sh"; . "$LIB_DIR/localclone.sh"') > 0
    ctl = (Path(__file__).resolve().parent.parent / "agent" / "lib" / "localclone" / "localclone.sh").read_text(encoding="utf-8")
    assert 'lc_finish "$_lr_r/manifest.json" $(lc_unfinished $_lr_all)' in ctl      # the lanes' targets are not verified again


# --- the bad sectors one lane rescued are that lane's ---------------------------------------

#: readback_local down to its verdict: the stream and the judge are readback's own tests'; here it is which
#: partitions are read, and what the verdict says of a rescue
_READBACK = (f'. {posix(lib_path("readbacklc.sh"))!r}; mkdir -p "$LC/run"; '
             'rb_mode() { echo full; }; rb_seed() { echo 1; }; rb_lc_bytes() { echo 1; }; _rb_live() { echo "$@"; }; '
             '_rb_start() { RB_PID=0; cp "$RB_ALL" "$RUN_DIR/read.$1"; }; _rb_wait() { RB_RESULT=ok; }; '
             '_rb_apply() { echo "applied $1 ${2%%|*}"; }; mkdir -p "$RUN_DIR/readback/sdc" "$RUN_DIR/readback/sda" "$RUN_DIR/readback/sdb"; '
             'for d in sdc sda sdb; do : > "$RUN_DIR/readback/$d/got"; done; '
             'printf \'{"partitions":[{"index":3,"fs":"ntfs","size_bytes":4096},{"index":4,"fs":"ntfs","size_bytes":4096}]}\' > "$LC/run/m.json"; ')


def test_one_lanes_rescue_does_not_make_the_next_lanes_readback_skip_the_partition(tmp_path):
    """run/rescued was one file every lane appended to and every read-back read: partition 4, rescued in
    sda's lane, was left out of sdb's read-back (sdb copied it normally) and sdb said "not verified"."""
    out = run(tmp_path, 'RCS="4 0"; FS=ntfs; SIZE=167772160; STUB_RETRY=nothing; ' + _RAW_STUB
              + 'gui_ask_choice() { echo continue; }; lc_stream_any 4 ntfs sdc sda || echo "rescue rc=$?"; '
              + _READBACK + 'readback_local "$LC/run/m.json" sdc sdb; echo "sdb reads: $(cut -d"|" -f1 "$RUN_DIR/read.sdb" | tr "\n" " ")"; '
              + 'echo "sda kept: $(cat "$RUN_DIR/targets/sda/rescued")"')
    assert out.returncode == 0, out.stderr
    assert "applied sdb verified" in out.stdout and "sdb reads: 3 4 " in out.stdout, out.stdout + out.stderr
    assert "sda kept: 4|" in out.stdout, out.stdout        # sda's own rescue is still said where it belongs


def test_the_target_that_rescued_is_not_verified_over_the_partition_it_could_not_read(tmp_path):
    out = run(tmp_path, 'mkdir -p "$RUN_DIR/targets/sda"; target_init sda 100; echo "4|24" > "$RUN_DIR/targets/sda/rescued"; '
              + _READBACK + 'readback_local "$LC/run/m.json" sdc sda; echo "sda reads: $(cut -d"|" -f1 "$RUN_DIR/read.sda" | tr "\n" " ")"')
    assert "applied sda unverified" in out.stdout and "sda reads: 3 " in out.stdout, out.stdout + out.stderr
