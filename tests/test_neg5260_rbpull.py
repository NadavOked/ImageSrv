"""#5260 (child of #5179) -- rbpull.sh: a drawer pulled out while it was read back, waited for, and read again when it is back.

The existing test (test_readback_pulled_drawer_4687) runs the whole read-back with a pulled drawer. This file runs `_rp_mark`,
`_rp_pending` and `rb_pull_again` alone, with the drawer machinery replaced by stubs that write down what they were given,
and asks for each condition of the mark, the files it leaves, the waiting and its ceiling, and what is read again.
Mutation survivors of the existing test are the reason this file exists: each test below fails on a value when the line it
names is neutralised (negative control: see the PR body).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from agentlib import agent_sources
from native import requires_native
from test_agent import BASH, posix

pytestmark = [requires_native(("bash", BASH), "jq"), pytest.mark.filterwarnings("ignore")]

LIBS = agent_sources("rbpull")
STUBS = r'''
log() { echo "$*" >> "$T/log"; }
disk_serial() { cat "$T/serial.$1" 2>/dev/null; }
target_bound_serial() { cat "$T/bound.$1" 2>/dev/null; }
drawer_waits() { [ -f "$T/waits.$1" ]; }
_chunk_beat() { echo beat >> "$T/trace"; }
round_closed() { [ -f "$T/closed" ] && [ "$(wc -l < "$T/trace")" -ge "$(cat "$T/closed")" ]; }
drawer_back() { echo "back $*" >> "$T/trace"; for d in $(cat "$T/backs" 2>/dev/null); do echo writing > "$RUN_DIR/targets/$d/state"; rm -f "$T/waits.$d"; done; }
stage_at() { echo "stage $*" >> "$T/trace"; }
readback_drawers() { echo "readback server=$RB_SERVER image=$RB_IMAGE manifest=$(basename "$1") disks=$(shift; echo "$*") mode=$(jq -r .readback_mode "$1")" >> "$T/trace"; }
sleep() { echo "sleep $*" >> "$T/trace"; }
date() { n=$(cat "$T/clock" 2>/dev/null || echo 1000); echo $((n + ${STEP:-1})) > "$T/clock"; echo "$n"; }
'''


def _target(tmp_path: Path, name: str, *, state="failed", flags=("bound",), serial=None, bound=None, node=True, devfile=False) -> Path:
    t = tmp_path / "run" / "targets" / name
    t.mkdir(parents=True, exist_ok=True)
    (t / "state").write_text(state)
    for f in flags:
        (t / f).write_text("")
    if serial is not None:
        (tmp_path / f"serial.{name}").write_text(serial)
    if bound is not None:
        (tmp_path / f"bound.{name}").write_text(bound)
    if node:
        (tmp_path / "sys" / "sys" / "block" / name).mkdir(parents=True, exist_ok=True)
    if devfile:
        (tmp_path / "dev").mkdir(exist_ok=True)
        (tmp_path / "dev" / name).write_text("a plain file where the node was")
    return t


def _sh(tmp_path: Path, body: str, env: str = "") -> dict:
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (tmp_path / "sys" / "sys" / "block").mkdir(parents=True, exist_ok=True)
    script = (f"export T={posix(tmp_path)!r} RUN_DIR={posix(run)!r} LOG_FILE={posix(tmp_path / 'lf')!r} SYSROOT={posix(tmp_path / 'sys')!r} "
              f"DEVROOT={posix(tmp_path / 'dev')!r} CHUNK_ASK_POLL_S=3; {env} " + LIBS + STUBS + body)
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    read = lambda n: (tmp_path / n).read_text(encoding="utf-8").splitlines() if (tmp_path / n).exists() else []
    return {"out": proc.stdout.strip(), "err": proc.stderr, "log": read("log"), "trace": read("trace")}


def _mark(tmp_path: Path, name: str = "sdb") -> dict:
    return _sh(tmp_path, f'_rp_mark {name}; echo "rc=$?"')


# --- _rp_mark -------------------------------------------------------------------------------------------------------

def test_a_failed_drawer_whose_disk_is_another_one_now_is_marked_pulled_and_the_log_names_it(tmp_path):
    t = _target(tmp_path, "sdb", serial="NEW", bound="OLD")
    got = _mark(tmp_path)
    assert got["out"] == "rc=0" and (t / "pulled").exists(), got
    assert got["log"] == ["sdb: failed in the read-back, and its disk has left the system -- pulled, and waited for (#4687)"], got["log"]


@pytest.mark.parametrize("state", ["writing", "verifying", "done", "failed2", ""])
def test_only_a_failed_drawer_can_be_marked_pulled(tmp_path, state):
    t = _target(tmp_path, "sdb", state=state, serial="NEW", bound="OLD")
    assert _mark(tmp_path)["out"] == "rc=1" and not (t / "pulled").exists()


def test_a_drawer_that_is_marked_already_is_not_marked_again(tmp_path):
    _target(tmp_path, "sdb", flags=("bound", "pulled"), serial="NEW", bound="OLD")
    got = _mark(tmp_path)
    assert got["out"] == "rc=1" and got["log"] == [], got


@pytest.mark.parametrize("blocker", ["foreign", "back_failed"])
def test_a_drawer_that_was_foreign_or_failed_on_its_return_is_not_pulled(tmp_path, blocker):
    t = _target(tmp_path, "sdb", flags=("bound", blocker), serial="NEW", bound="OLD")
    assert _mark(tmp_path)["out"] == "rc=1" and not (t / "pulled").exists()


def test_a_drawer_that_was_never_bound_is_not_pulled(tmp_path):
    t = _target(tmp_path, "sdb", flags=(), serial="NEW", bound="OLD")
    assert _mark(tmp_path)["out"] == "rc=1" and not (t / "pulled").exists()


def test_the_same_disk_in_the_same_node_is_a_drawer_that_failed_for_its_own_reasons(tmp_path):
    t = _target(tmp_path, "sdb", serial="SAME", bound="SAME")
    assert _mark(tmp_path)["out"] == "rc=1" and not (t / "pulled").exists()


def test_a_node_whose_serial_cannot_be_read_is_not_a_disk_that_left(tmp_path):
    t = _target(tmp_path, "sdb", serial=None, bound="OLD")
    assert _mark(tmp_path)["out"] == "rc=1" and not (t / "pulled").exists()


def test_a_node_that_is_gone_is_a_disk_that_left_and_a_plain_file_in_its_place_is_taken_away(tmp_path):
    t = _target(tmp_path, "sdb", node=False, devfile=True)
    got = _mark(tmp_path)
    assert got["out"] == "rc=0" and (t / "pulled").exists() and not (tmp_path / "dev" / "sdb").exists(), got


def test_a_node_that_is_gone_with_no_file_in_its_place_is_marked_all_the_same(tmp_path):
    t = _target(tmp_path, "sdb", node=False)
    assert _mark(tmp_path)["out"] == "rc=0" and (t / "pulled").exists()


def test_a_file_of_the_dev_directory_is_left_alone_while_the_node_is_still_in_sysfs(tmp_path):
    _target(tmp_path, "sdb", serial="NEW", bound="OLD", devfile=True)
    _mark(tmp_path)
    assert (tmp_path / "dev" / "sdb").exists()


# --- _rp_pending ------------------------------------------------------------------------------------------------------

def test_one_drawer_that_still_waits_among_the_marked_is_a_pending_one(tmp_path):
    (tmp_path / "waits.sdc").write_text("")
    assert _sh(tmp_path, '_rp_pending sda sdb sdc sdd; echo "rc=$?"')["out"] == "rc=0"


def test_no_drawer_that_waits_is_nothing_pending_and_no_drawer_at_all_too(tmp_path):
    assert _sh(tmp_path, '_rp_pending sda sdb; echo "rc=$?"')["out"] == "rc=1"
    assert _sh(tmp_path, '_rp_pending; echo "rc=$?"')["out"] == "rc=1"


# --- rb_pull_again ----------------------------------------------------------------------------------------------------

def _again(tmp_path: Path, env: str = "", disks: str = "sda sdb", extra: str = "", mode: str = "chunk") -> dict:
    (tmp_path / "m.json").write_text('{"readback_mode": "sampled", "x": 1}')
    return _sh(tmp_path, f'STREAM_MODE={mode}; _disks="{disks}"; {extra} rb_pull_again {posix(tmp_path / "m.json")} SRV IMG sdb; echo "rc=$?"', env=env)


def test_a_round_that_is_not_a_chunk_round_does_not_wait_for_a_pulled_drawer(tmp_path):
    _target(tmp_path, "sdb", serial="NEW", bound="OLD")
    got = _again(tmp_path, mode="stream")
    assert got["out"] == "rc=1" and not (tmp_path / "run" / "targets" / "sdb" / "pulled").exists(), got


def test_no_drawer_marked_means_nothing_to_wait_for(tmp_path):
    _target(tmp_path, "sdb", state="writing", serial="NEW", bound="OLD")
    got = _again(tmp_path)
    assert got["out"] == "rc=1" and got["trace"] == [] and got["log"] == [], got


def test_a_pulled_drawer_that_comes_back_is_read_again_in_full_with_the_servers_word_and_the_drawers_that_are_writing(tmp_path):
    _target(tmp_path, "sda", state="verifying")
    _target(tmp_path, "sdb", serial="NEW", bound="OLD")
    (tmp_path / "waits.sdb").write_text("")
    (tmp_path / "backs").write_text("sdb")
    got = _again(tmp_path)
    assert got["out"] == "rc=0", got
    assert got["log"][1] == "readback: sdb pulled while it was read -- the machine stays in the round up to 180s for it", got["log"]
    assert got["log"][2] == "readback: sdb back after the pull -- read back again, every chunk", got["log"]
    assert "back all  SRV IMG sda sdb" in got["trace"], got["trace"]
    assert "stage  sdb readback" in got["trace"] or "stage sdb readback" in " ".join(got["trace"]).replace("  ", " "), got["trace"]
    assert "readback server=SRV image=IMG manifest=manifest.full.json disks=sdb mode=full" in got["trace"], got["trace"]
    assert (tmp_path / "run" / "readback" / "manifest.full.json").exists()


def test_the_read_again_is_of_the_drawers_that_are_writing_only_and_not_of_the_ones_that_are_verifying(tmp_path):
    _target(tmp_path, "sda", state="writing")
    _target(tmp_path, "sdb", serial="NEW", bound="OLD")
    (tmp_path / "waits.sdb").write_text("")
    (tmp_path / "backs").write_text("sdb")
    got = _again(tmp_path)
    assert "readback server=SRV image=IMG manifest=manifest.full.json disks= sda sdb mode=full" in got["trace"] or any("disks=sda sdb" in t for t in got["trace"]), got["trace"]


def test_the_wait_is_a_beat_a_look_at_the_round_a_call_for_the_drawers_and_a_sleep_of_the_polling_interval(tmp_path):
    _target(tmp_path, "sda", state="verifying")
    _target(tmp_path, "sdb", serial="NEW", bound="OLD")
    (tmp_path / "waits.sdb").write_text("")
    (tmp_path / "backs").write_text("")
    got = _again(tmp_path, env="DRAWER_HOLD_S=2; STEP=1;")
    tr = got["trace"]
    assert tr[:3] == ["beat", "back all  SRV IMG sda sdb", "sleep 3"], tr


def test_a_drawer_that_does_not_come_back_in_time_stays_failed_and_the_log_says_how_long_it_waited(tmp_path):
    _target(tmp_path, "sda", state="verifying")
    t = _target(tmp_path, "sdb", serial="NEW", bound="OLD")
    (tmp_path / "waits.sdb").write_text("")
    got = _again(tmp_path, env="DRAWER_HOLD_S=50; STEP=30;")
    assert got["out"] == "rc=1", got
    assert "readback: not back in 50s -- it stays failed" in got["log"], got["log"]
    assert (t / "pulled").exists() and not any(x.startswith("readback") for x in got["trace"]), got["trace"]


def test_the_default_wait_is_a_hundred_and_eighty_seconds(tmp_path):
    _target(tmp_path, "sda", state="verifying")
    _target(tmp_path, "sdb", serial="NEW", bound="OLD")
    (tmp_path / "waits.sdb").write_text("")
    got = _again(tmp_path, env="STEP=100;")
    assert "readback: not back in 180s -- it stays failed" in got["log"], got["log"]


def test_a_wait_that_is_exactly_over_is_over(tmp_path):
    _target(tmp_path, "sda", state="verifying")
    _target(tmp_path, "sdb", serial="NEW", bound="OLD")
    (tmp_path / "waits.sdb").write_text("")
    got = _again(tmp_path, env="DRAWER_HOLD_S=10; STEP=5;")
    assert got["log"][-1] == "readback: not back in 10s -- it stays failed", got["log"]
    assert got["trace"].count("sleep 3") == 1, got["trace"]            # one look after 5s, and at 10s the ceiling


def test_a_round_that_closed_while_it_waited_is_not_waited_for_any_more(tmp_path):
    _target(tmp_path, "sdb", serial="NEW", bound="OLD")
    (tmp_path / "waits.sdb").write_text("")
    (tmp_path / "closed").write_text("1")
    got = _again(tmp_path)
    assert got["out"] == "rc=1" and not any(t.startswith("back") for t in got["trace"]), got


def test_no_drawer_writing_after_the_wait_is_nothing_to_read_again(tmp_path):
    _target(tmp_path, "sda", state="verifying")
    _target(tmp_path, "sdb", serial="NEW", bound="OLD")
    got = _again(tmp_path)                                          # not waiting any more (the stub drawer_waits says no), and not writing
    assert got["out"] == "rc=1" and not any(t.startswith("readback") for t in got["trace"]), got
    assert not any("back after the pull" in x for x in got["log"])


def test_a_manifest_that_cannot_be_made_full_is_read_with_the_one_there_is(tmp_path):
    _target(tmp_path, "sda", state="verifying")
    _target(tmp_path, "sdb", serial="NEW", bound="OLD")
    (tmp_path / "waits.sdb").write_text("")
    (tmp_path / "backs").write_text("sdb")
    (tmp_path / "m.json").write_text("not json")
    got = _sh(tmp_path, f'STREAM_MODE=chunk; _disks="sda sdb"; rb_pull_again {posix(tmp_path / "m.json")} SRV IMG sdb; echo "rc=$?"')
    assert got["out"] == "rc=0" and any(t.startswith("readback server=SRV image=IMG manifest=m.json") for t in got["trace"]), got["trace"]


def test_several_drawers_marked_are_all_in_the_log_line_in_the_order_given(tmp_path):
    for n in ("sdb", "sdc"):
        _target(tmp_path, n, serial="NEW", bound="OLD")
    (tmp_path / "waits.sdb").write_text("")
    (tmp_path / "m.json").write_text('{"readback_mode": "sampled"}')
    got = _sh(tmp_path, f'STREAM_MODE=chunk; _disks="sdb sdc"; DRAWER_HOLD_S=0; rb_pull_again {posix(tmp_path / "m.json")} SRV IMG sdb sdc; echo "rc=$?"')
    assert got["log"][2].startswith("readback: sdb sdc pulled while it was read"), got["log"]
