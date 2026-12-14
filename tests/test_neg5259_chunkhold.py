"""#5259 (child of #5179) -- chunkhold.sh: what the server's `hold` and `fail` do to the drawers of one partition.

The existing test (test_chunk_drawer_hold_exec_2023) runs the real receive loop against a fake chunkcast. This file runs
`chunk_hold_take` alone, with the drawer machinery replaced by stubs that write down what they were given, and asks
which drawer is held, which is failed and with which sentence, what the background completion is started with, and what
is left on disk. Mutation survivors of the existing test are the reason this file exists: each test below fails on a
value when the line it names is neutralised (negative control: see the PR body).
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

LIBS = agent_sources("waits", "chunkhold")
NO_ROOM = "ההשלמה ברקע אינה אפשרית במשכפל הזה (אין לה מקום בתוכנית המחיצות) -- הדיסק ייכתב בגל הבא"
DEFAULT_WHY = "השרת הכשיל את הדיסק בהשלמה"
STUBS = r'''
log() { echo "LOG $*" >> "$T/log"; }
wait_pid() { echo "WAIT $*" >> "$T/trace"; [ ! -f "$T/waitfail" ]; }
_chunk_live() { for d in "$@"; do [ -f "$T/dead.$d" ] || echo "$d"; done; }
disk_serial() { cat "$T/serial.$1" 2>/dev/null; }
target_bound_serial() { cat "$T/bound.$1" 2>/dev/null; }
_db_pos() { cat "$T/pos.$1" 2>/dev/null; }
_db_line() { awk -v n="$2" '$1 == n { print; f = 1 } END { exit !f }' "$1" 2>/dev/null; }
partition_node() { echo "/dev/$1$2"; }
fail_written_target() { echo "FAIL $1 [$2] [$3]" >> "$T/trace"; }
_db_start() { echo "START $1 $2 srv=$_db_srv img=$_db_img at=$_db_at" >> "$T/trace"; }
'''


def _take(tmp_path: Path, answer, disks: dict[str, str] | None = None, *, bound: dict[str, str] | None = None,
          pos: str | None = "2", state: str = "", kept: str | None = None, pid: str | None = None, waitfail: bool = False,
          no_start: bool = False, dead: tuple[str, ...] = (), env: str = "") -> dict:
    chunk = tmp_path / "chunk"
    chunk.mkdir(exist_ok=True)
    disks = {"sda": "SER-a", "sdb": "SER-b"} if disks is None else disks
    if answer is not None:
        (chunk / "answer.json").write_text(answer if isinstance(answer, str) else json.dumps(answer), encoding="utf-8")
    for d, s in disks.items():
        (tmp_path / f"serial.{d}").write_text(s)
    for d, s in (bound or {}).items():
        (tmp_path / f"bound.{d}").write_text(s)
    for d in dead:
        (tmp_path / f"dead.{d}").write_text("")
    if pos is not None:
        (tmp_path / "pos.3").write_text(pos)
    if kept is not None:
        (chunk / "p3.kept").write_text(kept)
    if pid is not None:
        (chunk / "apply.pid").write_text(pid)
    if waitfail:
        (tmp_path / "waitfail").write_text("")
    (tmp_path / "state").write_text(state)
    script = (f"export T={posix(tmp_path)!r} CHUNK_DIR={posix(chunk)!r}; CHUNK_STATE={posix(tmp_path / 'state')!r}; {env} "
              + LIBS + STUBS + ("unset -f _db_start; " if no_start else "")
              + '_cp_server=SRV; _cp_image=IMG; '
              + f'chunk_hold_take 1 3 {" ".join(disks)}; echo "rc=$?"')
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    read = lambda n: (tmp_path / n).read_text(encoding="utf-8").splitlines() if (tmp_path / n).exists() else []
    return {"rc": proc.stdout.strip().split("rc=")[-1], "trace": read("trace"), "log": [x[4:] for x in read("log")], "chunk": chunk, "out": proc.stdout + proc.stderr}


def _fails(got: dict) -> list[str]:
    return [t for t in got["trace"] if t.startswith("FAIL")]


def _starts(got: dict) -> list[str]:
    return [t for t in got["trace"] if t.startswith("START")]


# --- which drawers are held, which are failed -------------------------------------------------------------------

def test_a_hold_names_its_drawer_by_serial_and_the_completion_starts_for_that_drawer_alone_with_the_rounds_own_words(tmp_path):
    got = _take(tmp_path, {"hold": ["SER-a"]}, state="/dev/sda3 ok 2 0-0,2-2\n/dev/sdb3 ok 5 0-4\n")
    assert got["rc"] == "0" and _fails(got) == [], got
    assert _starts(got) == ["START sda sda srv=SRV img=IMG at=2"], got["trace"]
    assert (got["chunk"] / "at").read_text() == "2\n"
    assert "partition 3: the server holds sda (SER-a) -- it completes in the background, the others go on" in got["log"]
    assert (got["chunk"] / "p3.kept").read_text() == "/dev/sda3 ok 2 0-0,2-2\n"


def test_a_serial_that_only_contains_the_held_one_is_not_held(tmp_path):
    got = _take(tmp_path, {"hold": ["SER-a-long"]})
    assert _starts(got) == [] and _fails(got) == [] and got["trace"] == [], got


def test_a_fail_matches_the_serial_whole_and_not_as_a_pattern(tmp_path):
    got = _take(tmp_path, {"fail": {"SER.b": "bad"}}, disks={"sda": "SERxb"})
    assert _fails(got) == [] and got["trace"] == [], got


def test_the_serial_the_drawer_is_bound_to_stands_in_when_the_disk_gives_none(tmp_path):
    got = _take(tmp_path, {"hold": ["SER-bound"]}, disks={"sda": ""}, bound={"sda": "SER-bound"})
    assert _starts(got) == ["START sda sda srv=SRV img=IMG at=2"], got["trace"]


def test_a_drawer_with_no_serial_at_all_is_neither_held_nor_failed_even_by_an_empty_name(tmp_path):
    got = _take(tmp_path, {"hold": [""], "fail": {"": "empty name"}}, disks={"sda": ""})
    assert _starts(got) == [] and _fails(got) == [] and got["trace"] == [], got


def test_a_drawer_that_is_no_longer_live_is_not_looked_at(tmp_path):
    got = _take(tmp_path, {"hold": ["SER-a"]}, dead=("sda",))
    assert got["trace"] == [], got


def test_an_answer_whose_hold_is_not_a_list_holds_nobody(tmp_path):
    got = _take(tmp_path, {"hold": {"x": "SER-a"}})
    assert got["trace"] == [], got


def test_an_answer_whose_fail_is_not_an_object_fails_nobody(tmp_path):
    got = _take(tmp_path, {"fail": ["boo"]}, disks={"sda": "0"})       # a list's first key would be "0"
    assert _fails(got) == [] and got["trace"] == [], got


def test_a_fail_alone_without_any_hold_still_fails_its_drawer_with_the_servers_sentence(tmp_path):
    got = _take(tmp_path, {"fail": {"SER-b": "the disk is slow"}})
    assert _fails(got) == ["FAIL sdb [מחיצה 3: the disk is slow] [stream]"], got["trace"]
    assert _starts(got) == []


def test_a_fail_without_a_sentence_is_failed_with_the_default_one(tmp_path):
    got = _take(tmp_path, {"fail": {"SER-b": ""}})
    assert _fails(got) == [f"FAIL sdb [מחיצה 3: {DEFAULT_WHY}] [stream]"], got["trace"]


def test_nobody_named_means_the_fetch_is_not_stopped(tmp_path):
    got = _take(tmp_path, {"hold": ["SER-nobody"], "fail": {"SER-nobody-either": "x"}}, pid="123")
    assert got["trace"] == [] and got["log"] == [], got


# --- no room for a background completion: the drawer fails by name ------------------------------------------------

@pytest.mark.parametrize("variant", ["no-place", "no-function"])
def test_a_held_drawer_that_cannot_be_completed_here_fails_by_name_with_the_reason_and_nothing_starts(tmp_path, variant):
    got = _take(tmp_path, {"hold": ["SER-a"]}, pos=None if variant == "no-place" else "2", no_start=variant == "no-function")
    assert _starts(got) == [], got["trace"]
    assert _fails(got) == [f"FAIL sda [מחיצה 3: {NO_ROOM}] [stream]"], got["trace"]
    assert any("it cannot be completed in the background here -- it fails by name" in line for line in got["log"]), got["log"]


def test_two_held_drawers_of_one_serial_that_cannot_be_completed_each_get_one_sentence_not_two(tmp_path):
    got = _take(tmp_path, {"hold": ["SER-x"]}, disks={"sda": "SER-x", "sdb": "SER-x"}, pos=None)
    assert _fails(got) == [f"FAIL sda [מחיצה 3: {NO_ROOM}] [stream]", f"FAIL sdb [מחיצה 3: {NO_ROOM}] [stream]"], got["trace"]


def test_a_hold_and_a_fail_in_one_answer_each_go_their_own_way(tmp_path):
    got = _take(tmp_path, {"hold": ["SER-a"], "fail": {"SER-b": "no good"}})
    assert _starts(got) == ["START sda sda srv=SRV img=IMG at=2"] and _fails(got) == ["FAIL sdb [מחיצה 3: no good] [stream]"], got["trace"]


# --- the fetch is stopped before anything else --------------------------------------------------------------------

_LIVE = ('sh -c \'trap "echo TERM > $T/marker; exit 0" TERM; while :; do sleep 0.1; done\' & p=$!; sleep 0.3; '
         'echo $p > "$CHUNK_DIR/apply.pid"; ')


def _take_live(tmp_path: Path, answer, env: str = "", waitfail: bool = False) -> tuple[dict, str]:
    chunk = tmp_path / "chunk"
    chunk.mkdir(exist_ok=True)
    (chunk / "answer.json").write_text(json.dumps(answer))
    for d, s in {"sda": "SER-a", "sdb": "SER-b"}.items():
        (tmp_path / f"serial.{d}").write_text(s)
    (tmp_path / "pos.3").write_text("2")
    (tmp_path / "state").write_text("")
    if waitfail:
        (tmp_path / "waitfail").write_text("")
    script = (f"export T={posix(tmp_path)!r} CHUNK_DIR={posix(chunk)!r}; CHUNK_STATE={posix(tmp_path / 'state')!r}; {env} "
              + LIBS + STUBS + '_cp_server=SRV; _cp_image=IMG; ' + _LIVE
              + 'chunk_hold_take 1 3 sda sdb; echo "pid=$p"; for i in $(seq 40); do [ -f "$T/marker" ] && break; sleep 0.1; done; kill -9 $p 2>/dev/null; true')
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    pid = proc.stdout.split("pid=")[1].split()[0]
    trace = (tmp_path / "trace").read_text(encoding="utf-8").splitlines() if (tmp_path / "trace").exists() else []
    log = (tmp_path / "log").read_text(encoding="utf-8").splitlines() if (tmp_path / "log").exists() else []
    return {"trace": trace, "log": [x[4:] for x in log]}, pid


def test_the_fetch_is_ended_and_waited_for_within_the_helpers_ceiling_before_the_drawer_is_started(tmp_path):
    got, pid = _take_live(tmp_path, {"hold": ["SER-a"]})
    assert (tmp_path / "marker").exists(), "the fetch was never told to end"
    assert got["trace"][0] == f"WAIT {pid} 30 ההורדה של מחיצה 3 (המוח החליט על מגירה)", got["trace"]
    assert got["trace"][1].startswith("START sda"), got["trace"]


def test_the_ceiling_is_the_agents_helper_wait(tmp_path):
    got, pid = _take_live(tmp_path, {"hold": ["SER-a"]}, env="WAIT_HELPER_S=4;")
    assert got["trace"][0] == f"WAIT {pid} 4 ההורדה של מחיצה 3 (המוח החליט על מגירה)", got["trace"]


def test_a_fetch_that_did_not_end_in_time_is_said_so(tmp_path):
    got, _ = _take_live(tmp_path, {"hold": ["SER-a"]}, waitfail=True)
    assert "partition 3: the fetch did not stop in time and was killed" in got["log"], got["log"]


@pytest.mark.parametrize("pid", [None, "", "12x", "-5"])
def test_a_fetch_whose_pid_is_not_known_is_not_waited_for(tmp_path, pid):
    got = _take(tmp_path, {"hold": ["SER-a"]}, pid=pid)
    assert not any(t.startswith("WAIT") for t in got["trace"]), got["trace"]
    assert "partition 3: the fetch's pid is not known -- it is not stopped here" in got["log"], got["log"]
    assert _starts(got) == ["START sda sda srv=SRV img=IMG at=2"], got["trace"]


# --- the lines of the fetch's state that a held drawer keeps ------------------------------------------------------

def test_what_a_drawer_already_kept_is_not_overwritten_and_the_others_lines_are_added(tmp_path):
    state = "/dev/sda3 ok 2 0-0,2-2\n/dev/sdb3 ok 3 0-2\n"
    got = _take(tmp_path, {"hold": ["SER-a", "SER-b"]}, state=state, kept="/dev/sdb3 ok 1 0-0\n")
    assert (got["chunk"] / "p3.kept").read_text() == "/dev/sdb3 ok 1 0-0\n/dev/sda3 ok 2 0-0,2-2\n"
    assert [s.split()[:2] for s in _starts(got)] == [["START", "sda"], ["START", "sdb"]], got["trace"]


def test_a_drawer_with_no_line_in_the_state_is_still_started_and_the_reason_is_logged(tmp_path):
    got = _take(tmp_path, {"hold": ["SER-a"]}, state="/dev/sdb3 ok 5 0-4\n")
    assert _starts(got) == ["START sda sda srv=SRV img=IMG at=2"], got["trace"]
    assert any(line.startswith("partition 3: sda has no line in the fetch's state -- the whole partition is fetched for it again")
               for line in got["log"]), got["log"]
    assert not (got["chunk"] / "p3.kept").exists() or (got["chunk"] / "p3.kept").read_text() == ""


def test_a_fail_matches_a_serial_whole_not_as_a_prefix_and_not_by_a_pattern_the_other_way_round(tmp_path):
    got = _take(tmp_path, {"fail": {"SER-b2": "bad"}}, disks={"sda": "SER-b"})              # S1 is the start of S10
    assert _fails(got) == [] and got["trace"] == [], got
    (tmp_path / "y").mkdir()
    got = _take(tmp_path / "y", {"fail": {"SERxb": "bad"}}, disks={"sda": "SER.b"})         # the dot of a serial is a dot
    assert _fails(got) == [] and got["trace"] == [], got
