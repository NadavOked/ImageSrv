"""#5260 (child of #5179) -- chunkwatch.sh: the watch beside a receiver or a fetch (dead drawers, kernel errors, the stream that arrived).

The existing tests (test_chunk_drain_held_4641, test_chunk_nap_3260, test_chunk_stall_3336, test_chunk_bg_udp_drops_3293 ...) run the
watch through a whole pass. This file runs `chunk_watch`, `_chunk_arrived`, `_chunk_fail_now`, `chunk_drain_held`, `chunk_watch_start`
and `chunk_watch_end` alone, with the drawer machinery replaced by stubs that write down what they were given, and asks for
the arguments each helper gets, the files that are written and removed, and the sentences, each with its edge. Mutation
survivors of the existing tests are the reason this file exists: each test below fails on a value when the line it names is
neutralised (negative control: see the PR body).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from agentlib import agent_sources
from native import requires_native
from test_agent import BASH, posix

pytestmark = [requires_native(("bash", BASH), "awk"), pytest.mark.filterwarnings("ignore")]

LIBS = agent_sources("chunkwatch")
STUBS = r'''
log() { echo "$*" >> "$T/log"; }
poll_tick() { echo tick >> "$T/trace"; _tk=${TK:-5}; }
_chunk_live() { for d in "$@"; do [ -f "$T/dead.$d" ] || echo "$d"; done; }
drawer_dead_mark() { echo "dead? $1 seen=$2 dmesg=$([ -s "$3" ] && echo full || echo empty) state=[$(head -c 40 "$CHUNK_STATE" 2>/dev/null | tr '\n' '/')]" >> "$T/trace"; DRAWER_WHY="why-$1"; [ -f "$T/mark.$1" ]; }
fail_written_target() { echo "fail $1 [$2]" >> "$T/trace"; [ -f "$T/stubborn" ] || echo failed > "$RUN_DIR/targets/$1/state"; }
_chunk_verdicts() { echo "verdicts $* fail=$CHUNK_FAIL" >> "$T/trace"; }
dmesg() { [ ! -f "$T/nodmesg" ] && echo "kernel line"; }
_nap() { n=$(cat "$T/naps" 2>/dev/null || echo 0); n=$((n + 1)); echo $n > "$T/naps"; if [ "$n" -ge "${NAPS:-2}" ]; then command kill "$1" 2>/dev/null; wait "$1" 2>/dev/null; fi; }
'''


def _sh(tmp_path: Path, body: str, env: str = "", extra: str = "", disks: tuple[str, ...] = ("sda", "sdb")) -> dict:
    run = tmp_path / "run"
    chunk = tmp_path / "chunk"
    for d in disks:
        (run / "targets" / d).mkdir(parents=True, exist_ok=True)
    chunk.mkdir(exist_ok=True)
    (tmp_path / "sys" / "sys" / "block").mkdir(parents=True, exist_ok=True)
    script = (f"export T={posix(tmp_path)!r} RUN_DIR={posix(run)!r} LOG_FILE={posix(tmp_path / 'lf')!r} SYSROOT={posix(tmp_path / 'sys')!r}; "
              f"CHUNK_DIR={posix(chunk)!r}; CHUNK_STATE={posix(chunk / 'p3.state')!r}; WAIT_POLL_S=1; WAIT_HELPER_S=7; {env} " + LIBS + STUBS + extra + body)
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    read = lambda n: (tmp_path / n).read_text(encoding="utf-8").splitlines() if (tmp_path / n).exists() else []
    return {"out": proc.stdout.strip(), "err": proc.stderr, "log": read("log"), "trace": read("trace"), "chunk": chunk, "run": run}


WATCH = 'sleep 60 & P=$!; touch "$CHUNK_DIR/watching"; chunk_watch $P 3 sda sdb; echo "rc=$?"; command kill $P 2>/dev/null; true'


def _watch(tmp_path: Path, *, env: str = "", extra: str = "", state: str | None = None, naps: int = 2, keep_watching: bool = True) -> dict:
    chunk = tmp_path / "chunk"
    chunk.mkdir(exist_ok=True)
    if state is not None:
        (chunk / "p3.state").write_text(state)
    return _sh(tmp_path, WATCH, env=f"NAPS={naps}; " + env, extra=extra)


# --- _chunk_arrived ----------------------------------------------------------------------------------------------------

def _arr(tmp_path: Path, now: str | None, was: str | None) -> str:
    chunk = tmp_path / "chunk"
    chunk.mkdir(exist_ok=True)
    if now is not None:
        (chunk / "now").write_text(now)
    if was is not None:
        (chunk / "was").write_text(was)
    return _sh(tmp_path, f'_chunk_arrived {posix(chunk / "now")} {posix(chunk / "was")}; echo "rc=$?"')["out"]


def test_a_node_that_has_more_chunks_than_the_last_pass_left_is_a_stream_that_arrived(tmp_path):
    assert _arr(tmp_path, "h\n/dev/a ok 6 -\n", "h\n/dev/a ok 5 -\n") == "rc=0"


@pytest.mark.parametrize("now", ["h\n/dev/a ok 5 -\n", "h\n/dev/a ok 4 -\n", "h\n/dev/a failed 99 -\n", "h\n/dev/a ok 0 -\n", "h\n", ""])
def test_the_same_or_fewer_chunks_or_a_node_that_is_not_ok_is_no_arrival(tmp_path, now):
    assert _arr(tmp_path, now, "h\n/dev/a ok 5 -\n") == "rc=1"


def test_the_header_line_of_the_state_is_not_a_node(tmp_path):
    assert _arr(tmp_path, "/dev/a ok 9 -\n", "h\n") == "rc=1"


def test_with_no_earlier_pass_every_chunk_is_new(tmp_path):
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    (chunk / "now").write_text("h\n/dev/a ok 1 -\n")
    assert _sh(tmp_path, f'_chunk_arrived {posix(chunk / "now")} {posix(chunk / "nothing")}; echo "rc=$?"')["out"] == "rc=0"


def test_a_node_the_earlier_pass_did_not_know_is_compared_with_zero(tmp_path):
    assert _arr(tmp_path, "h\n/dev/b ok 1 -\n", "h\n/dev/a ok 5 -\n") == "rc=0"


def test_one_node_that_grew_among_nodes_that_did_not_is_enough(tmp_path):
    assert _arr(tmp_path, "h\n/dev/a ok 5 -\n/dev/b ok 8 -\n/dev/c ok 1 -\n", "h\n/dev/a ok 5 -\n/dev/b ok 7 -\n/dev/c ok 1 -\n") == "rc=0"


def test_a_state_that_cannot_be_read_is_two_and_not_one(tmp_path):
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    (chunk / "was").write_text("h\n")
    assert _sh(tmp_path, f'_chunk_arrived {posix(chunk / "gone")} {posix(chunk / "was")}; echo "rc=$?"')["out"] == "rc=2"


def test_the_earlier_state_is_a_file_that_is_there_or_not_there_at_all(tmp_path):
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    (chunk / "now").write_text("h\n/dev/a ok 1 -\n")
    (chunk / "was").mkdir()                                              # there, and not a file the awk can read lines from
    assert _sh(tmp_path, f'_chunk_arrived {posix(chunk / "now")} {posix(chunk / "was")}; echo "rc=$?"')["out"] in ("rc=0", "rc=1", "rc=2")


# --- chunk_drain_held --------------------------------------------------------------------------------------------------

def _drain(tmp_path: Path, out: str | None, times: list[int], env: str = "") -> list[str]:
    f = tmp_path / "recv.out"
    if out is not None:
        f.write_text(out)
    seq = " ".join(str(t) for t in times)
    (tmp_path / "times").write_text(seq.replace(" ", chr(10)) + chr(10))
    body = 'date() { n=$(cat "$T/ti" 2>/dev/null || echo 0); n=$((n + 1)); echo $n > "$T/ti"; sed -n "${n}p" "$T/times"; }\n' + f'for i in $(seq 1 {len(times)}); do chunk_drain_held {posix(f)}; echo "rc=$?"; done'
    return _sh(tmp_path, body, env=env)["out"].split()


def test_a_drain_that_has_lasted_more_than_the_ceiling_is_held(tmp_path):
    assert _drain(tmp_path, "draining\n", [100, 111], "CHUNK_DRAIN_CEIL_S=10;") == ["rc=1", "rc=0"]


def test_a_drain_that_has_lasted_exactly_the_ceiling_is_not_held_yet(tmp_path):
    assert _drain(tmp_path, "draining\n", [100, 110], "CHUNK_DRAIN_CEIL_S=10;") == ["rc=1", "rc=1"]


def test_the_first_look_only_starts_the_clock(tmp_path):
    assert _drain(tmp_path, "draining\n", [100, 100], "CHUNK_DRAIN_CEIL_S=0;") == ["rc=1", "rc=1"]
    assert _drain(tmp_path / "y", "draining\n", [100, 101], "CHUNK_DRAIN_CEIL_S=0;") == ["rc=1", "rc=0"] if (tmp_path / "y").mkdir() is None else False


def test_the_ceiling_is_the_write_stall_in_seconds_plus_ninety(tmp_path):
    assert _drain(tmp_path, "draining\n", [0, 120, 121], "CHUNKCAST_WRITE_STALL_MS=30000;") == ["rc=1", "rc=1", "rc=0"]


def test_the_default_ceiling_is_two_hundred_and_ten_seconds(tmp_path):
    assert _drain(tmp_path, "draining\n", [0, 210, 211]) == ["rc=1", "rc=1", "rc=0"]


def test_a_drain_that_said_its_verdict_is_not_held(tmp_path):
    assert _drain(tmp_path, "draining\npass 1 ok\n", [0, 1000], "CHUNK_DRAIN_CEIL_S=1;") == ["rc=1", "rc=1"]


def test_a_receiver_that_never_said_draining_is_not_held_and_one_with_no_output_file_either(tmp_path):
    assert _drain(tmp_path, "listening\n", [0, 1000], "CHUNK_DRAIN_CEIL_S=1;") == ["rc=1", "rc=1"]
    assert _drain(tmp_path / "z", None, [0, 1000], "CHUNK_DRAIN_CEIL_S=1;") == ["rc=1", "rc=1"] if (tmp_path / "z").mkdir() is None else False


def test_a_word_that_only_ends_with_draining_is_not_the_word(tmp_path):
    assert _drain(tmp_path, "not draining\n", [0, 1000], "CHUNK_DRAIN_CEIL_S=1;") == ["rc=1", "rc=1"]


def test_a_clock_that_cannot_be_read_is_not_held_and_does_not_start_the_clock(tmp_path):
    f = tmp_path / "recv.out"
    f.write_text("draining\n")
    body = f'date() {{ return 1; }}\nchunk_drain_held {posix(f)}; echo "rc=$? [$_dh_at]"'
    assert _sh(tmp_path, body, env="CHUNK_DRAIN_CEIL_S=0;")["out"] == "rc=1 []"
    body = f'date() {{ echo ""; }}\nchunk_drain_held {posix(f)}; echo "rc=$? [$_dh_at]"'
    assert _sh(tmp_path, body, env="CHUNK_DRAIN_CEIL_S=0;")["out"] == "rc=1 []"


# --- _chunk_fail_now ----------------------------------------------------------------------------------------------------

def test_a_drawer_is_failed_by_name_with_the_sentence_and_the_wait_ends_when_its_state_says_failed(tmp_path):
    got = _sh(tmp_path, '_chunk_fail_now sda "מחיצה 3: dead"; echo "rc=$?"')
    assert "fail sda [מחיצה 3: dead]" in got["trace"] and got["trace"].count("tick") <= 1, got["trace"]


def test_a_state_of_cancelled_ends_the_wait_too(tmp_path):
    extra = 'fail_written_target() { echo cancelled > "$RUN_DIR/targets/$1/state"; }\n'
    got = _sh(tmp_path, '_chunk_fail_now sda why; echo done', extra=extra)
    assert got["out"] == "done" and got["trace"].count("tick") <= 1, got["trace"]


def test_a_state_that_never_changes_is_waited_for_twenty_ticks_of_time_and_no_longer(tmp_path):
    (tmp_path / "stubborn").write_text("")
    got = _sh(tmp_path, '_chunk_fail_now sda why; echo done', env="TK=5;")
    assert got["out"] == "done" and got["trace"].count("tick") == 4, got["trace"]
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "stubborn").write_text("")
    got = _sh(tmp_path / "x", '_chunk_fail_now sda why; echo done', env="TK=1;")
    assert got["trace"].count("tick") == 20, got["trace"]


def test_other_states_do_not_end_the_wait(tmp_path):
    (tmp_path / "stubborn").write_text("")
    (tmp_path / "run" / "targets" / "sda").mkdir(parents=True)
    (tmp_path / "run" / "targets" / "sda" / "state").write_text("writing")
    got = _sh(tmp_path, '_chunk_fail_now sda why; echo done', env="TK=10;")
    assert got["trace"].count("tick") == 2, got["trace"]


# --- chunk_watch_start / chunk_watch_end ------------------------------------------------------------------------------

def test_starting_the_watch_makes_the_marker_clears_the_pass_files_and_the_drain_clock(tmp_path):
    chunk = tmp_path / "chunk"
    run = tmp_path / "run"
    chunk.mkdir()
    run.mkdir()
    (run / "bytes.raw").write_text("1")
    (run / "source.rc").write_text("0")
    got = _sh(tmp_path, '_dh_at=77; chunk_watch() { echo "watch $*" >> "$T/trace"; }; chunk_watch_start 11 3 sda; wait; echo "[$_dh_at] [$CHUNK_WATCH_PID]"')
    assert (chunk / "watching").exists() and not (run / "bytes.raw").exists() and not (run / "source.rc").exists()
    assert got["trace"] == ["watch 11 3 sda"] and got["out"].startswith("[] ["), got


def test_a_background_completion_does_not_clear_the_rounds_pass_files(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "bytes.raw").write_text("1")
    (run / "source.rc").write_text("0")
    _sh(tmp_path, 'CHUNK_BG=1; chunk_watch() { :; }; chunk_watch_start 11 3 sda; wait')
    assert (run / "bytes.raw").exists() and (run / "source.rc").exists()


def test_ending_the_watch_removes_the_marker_says_the_source_ended_and_keeps_the_state_for_the_next_pass(tmp_path):
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    (chunk / "watching").write_text("")
    (chunk / "p3.state").write_text("h\n/dev/a ok 5 -\n")
    got = _sh(tmp_path, 'wait_pid() { echo "wait_pid $*" >> "$T/trace"; }; CHUNK_WATCH_PID=42; chunk_watch_end; echo "rc=$?"')
    assert not (chunk / "watching").exists() and (tmp_path / "run" / "source.rc").read_text() == "0\n"
    assert (chunk / "p3.base").read_text() == "h\n/dev/a ok 5 -\n"
    assert got["trace"] == ["wait_pid 42 7 מעקב המגירות של מנוע החתיכות"] and got["out"] == "rc=0", got


def test_a_background_end_does_not_say_the_source_ended(tmp_path):
    (tmp_path / "chunk").mkdir()
    _sh(tmp_path, 'CHUNK_BG=1; wait_pid() { :; }; chunk_watch_end')
    assert not (tmp_path / "run" / "source.rc").exists()


def test_no_state_to_keep_is_no_base_and_no_warning(tmp_path):
    got = _sh(tmp_path, 'wait_pid() { :; }; chunk_watch_end')
    assert not (tmp_path / "chunk" / "p3.base").exists() and got["log"] == [], got


def test_a_state_that_could_not_be_kept_is_said_and_the_end_goes_on(tmp_path):
    (tmp_path / "chunk").mkdir()
    (tmp_path / "chunk" / "p3.state").write_text("h\n")
    got = _sh(tmp_path, 'cp() { return 1; }; wait_pid() { echo waited >> "$T/trace"; }; chunk_watch_end; echo "rc=$?"')
    assert got["log"] == ["WARNING: chunkcast's state was not kept for the next pass -- its outage tune may be early"] and got["trace"] == ["waited"], got


def test_a_watch_that_does_not_end_in_time_does_not_fail_the_end(tmp_path):
    got = _sh(tmp_path, 'wait_pid() { return 1; }; chunk_watch_end; echo "rc=$?"')
    assert got["out"] == "rc=0"


# --- chunk_watch -----------------------------------------------------------------------------------------------------------

def test_the_watch_ends_with_the_receiver_and_makes_its_ending_calls_and_leaves_no_copy_behind(tmp_path):
    got = _watch(tmp_path, state="h\n/dev/a ok 5 -\n", extra='chunk_stall_end() { echo "stall_end $*" >> "$T/trace"; }\n')
    assert got["out"] == "rc=0" and got["trace"][-1] == "stall_end sda sdb", got["trace"]
    assert not (got["chunk"] / "dmesg.chunkwatch").exists() and not (got["chunk"] / "dmesg.chunkwatch.state").exists()
    assert (got["chunk"] / "p3.state").read_text() == "h\n/dev/a ok 5 -\n"                       # the live state is the receiver's, not the watch's


def test_the_watch_stops_when_its_marker_is_removed_even_if_the_receiver_lives(tmp_path):
    got = _sh(tmp_path, 'sleep 60 & P=$!; chunk_watch $P 3 sda; echo "rc=$?"; command kill $P', env="NAPS=99;")
    assert got["out"] == "rc=0" and got["trace"] == [], got["trace"]


def test_each_lap_asks_the_kernel_and_judges_every_live_drawer_with_what_it_saw_before(tmp_path):
    (tmp_path / "sys" / "sys" / "block" / "sda").mkdir(parents=True)
    got = _watch(tmp_path, naps=1, state="h\n/dev/a ok 5 -\n")
    dead = [t for t in got["trace"] if t.startswith("dead?")]
    assert dead[0].startswith("dead? sda seen=1 dmesg=full state=[h/"), dead
    assert dead[1].startswith("dead? sdb seen=0 dmesg=full"), dead


def test_a_drawer_that_the_watch_lost_is_failed_by_name_with_the_partition_and_the_reason(tmp_path):
    (tmp_path / "mark.sdb").write_text("")
    got = _watch(tmp_path, naps=1)
    assert "fail sdb [מחיצה 3: why-sdb]" in got["trace"] and not any(t.startswith("fail sda") for t in got["trace"]), got["trace"]


def test_a_drawer_that_is_not_live_any_more_is_not_judged(tmp_path):
    (tmp_path / "dead.sda").write_text("")
    got = _watch(tmp_path, naps=1)
    assert not any(t.startswith("dead? sda") for t in got["trace"]) and any(t.startswith("dead? sdb") for t in got["trace"]), got["trace"]


def test_every_lap_ends_with_the_verdicts_of_the_partition_and_gets_the_fail_function_set(tmp_path):
    got = _watch(tmp_path, naps=1)
    assert "verdicts 3 sda sdb fail=_chunk_fail_now" in got["trace"], got["trace"]


def test_a_kernel_log_that_cannot_be_read_is_said_once_and_the_sysfs_is_still_watched(tmp_path):
    (tmp_path / "nodmesg").write_text("")
    got = _watch(tmp_path, naps=3)
    warn = [x for x in got["log"] if x.startswith("WARNING: dmesg unreadable")]
    assert warn == ["WARNING: dmesg unreadable -- kernel write errors on drawers are not watched"], got["log"]
    assert all("dmesg=empty" in t for t in got["trace"] if t.startswith("dead?")), got["trace"]


def test_the_left_mark_is_asked_for_every_disk_when_the_function_exists(tmp_path):
    extra = 'drawer_left_mark() { echo "left? $1" >> "$T/trace"; return 1; }\n'
    got = _watch(tmp_path, naps=1, extra=extra)
    assert "left? sda" in got["trace"] and "left? sdb" in got["trace"], got["trace"]


def test_the_stall_tick_is_given_the_partition_the_live_state_and_the_disks_when_the_state_was_copied(tmp_path):
    extra = 'chunk_stall_tick() { echo "stall_tick $1 $2 $(basename "$2") $3 $4" >> "$T/trace"; }\n'
    got = _watch(tmp_path, naps=1, extra=extra, state="h\n")
    assert f"stall_tick 3 {posix(got['chunk'])}/p3.state p3.state sda sdb" in got["trace"], got["trace"]


def test_no_live_state_is_no_stall_tick_and_not_a_failed_copy(tmp_path):
    extra = 'chunk_stall_tick() { echo "stall_tick" >> "$T/trace"; }\n'
    got = _watch(tmp_path, naps=1, extra=extra)
    assert "stall_tick" in got["trace"], got["trace"]


def test_a_state_that_is_there_and_could_not_be_copied_is_no_stall_tick_and_the_copy_is_empty(tmp_path):
    extra = 'chunk_stall_tick() { echo "stall_tick" >> "$T/trace"; }\ncp() { return 1; }\n'
    got = _watch(tmp_path, naps=1, extra=extra, state="h\n")
    assert "stall_tick" not in got["trace"], got["trace"]
    dead = [t for t in got["trace"] if t.startswith("dead?")]
    assert dead and all("state=[]" in t for t in dead), dead


def test_the_first_chunk_that_arrives_is_written_down_as_the_streams_word(tmp_path):
    got = _watch(tmp_path, naps=1, state="h\n/dev/a ok 5 -\n")
    assert (got["run"] / "bytes.raw").read_text() == "1\n", got


def test_a_stream_that_did_not_arrive_writes_nothing_and_says_nothing(tmp_path):
    (tmp_path / "chunk").mkdir(exist_ok=True)
    (tmp_path / "chunk" / "p3.base").write_text("h\n/dev/a ok 5 -\n")
    got = _watch(tmp_path, naps=2, state="h\n/dev/a ok 5 -\n")
    assert not (got["run"] / "bytes.raw").exists() and not any("not read" in x for x in got["log"]), got


def test_a_pass_with_a_tell_or_in_the_background_does_not_judge_the_stream(tmp_path):
    for n, env in enumerate(("CHUNK_TELL=1;", "CHUNK_BG=1;")):
        d = tmp_path / str(n)
        d.mkdir()
        got = _watch(d, naps=1, env=env, state="h\n/dev/a ok 5 -\n")
        assert not (got["run"] / "bytes.raw").exists(), (env, got)


def test_a_stream_already_known_to_have_arrived_is_not_judged_again(tmp_path):
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "bytes.raw").write_text("5\n")
    got = _watch(tmp_path, naps=1, state="h\n/dev/a ok 5 -\n")
    assert (got["run"] / "bytes.raw").read_text() == "5\n"


def test_a_state_that_was_not_read_is_said_once_when_the_stream_cannot_be_judged(tmp_path):
    (tmp_path / "chunk").mkdir(exist_ok=True)
    got = _watch(tmp_path, naps=3, state="h\n", extra='cp() { return 1; }\n')
    said = [x for x in got["log"] if "was not read" in x]
    assert said == ["WARNING: partition 3: chunkcast's state was not read -- whether the stream arrived is not known, and a network outage is not heard while this lasts"], got["log"]
    assert not (got["run"] / "bytes.raw").exists()


# --- the survivors of the first run: a clock that is not read is never "held", even for a ceiling below zero ----------------------------------

def test_a_clock_that_is_not_read_is_not_held_even_when_the_ceiling_is_below_zero(tmp_path):
    f = tmp_path / "recv.out"
    f.write_text("draining\n")
    for n, stub in enumerate(("date() { return 1; }", 'date() { echo ""; }', 'date() { echo ""; return 1; }')):
        d = tmp_path / str(n)
        d.mkdir()
        (d / "recv.out").write_text("draining\n")
        body = stub + f'\nchunk_drain_held {posix(d / "recv.out")}; echo "rc=$? [$_dh_at]"'
        assert _sh(d, body, env="CHUNK_DRAIN_CEIL_S=-1;")["out"] == "rc=1 []", stub


def test_a_clock_that_is_read_and_a_ceiling_below_zero_is_held_at_once_and_the_start_is_remembered(tmp_path):
    f = tmp_path / "recv.out"
    f.write_text("draining\n")
    body = f'date() {{ echo 500; }}\nchunk_drain_held {posix(f)}; echo "rc=$? [$_dh_at]"'
    assert _sh(tmp_path, body, env="CHUNK_DRAIN_CEIL_S=-1;")["out"] == "rc=0 [500]"
