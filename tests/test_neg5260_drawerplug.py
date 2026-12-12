"""#5260 (child of #5179) -- drawerplug.sh: a drawer pushed back in is seen when the kernel says so, and what the server is told of it.

The existing tests (test_drawer_left_3270, test_drawer_stale_dmesg_3270, test_line_wait_3181, test_direct_pulled_3209 ...) run
the plug watch inside a pass. This file runs the functions alone -- `drawer_plug_listen`, `drawer_plug_stop`, `drawer_plug_tick`,
`drawer_waits`, `drawer_left_mark`, `drawer_window_open`, `drawer_back_json` -- on a RUN_DIR it builds, with the drawer machinery
replaced by stubs that write down what they were given, and asks for the exact JSON, the files and the sentences of each branch.
Mutation survivors of the existing tests are the reason this file exists: each test below fails on a value when the line it
names is neutralised (negative control: see the PR body).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from agentlib import agent_sources
from native import requires_native
from test_agent import BASH, posix

pytestmark = [requires_native(("bash", BASH), "jq"), pytest.mark.filterwarnings("ignore")]

LIBS = agent_sources("drawerplug")
STUBS = r'''
log() { echo "$*" >> "$T/log"; }
json_escape() { printf '%s' "$1"; }
disk_serial() { cat "$T/serial.$1" 2>/dev/null; }
target_bound_serial() { cat "$T/bound.$1" 2>/dev/null; }
target_same() { [ -f "$T/same.$1" ]; }
target_ident() { cat "$T/ident.$1" 2>/dev/null; }
target_slot_key() { cat "$T/key.$1" 2>/dev/null; }
_db_strangers() { echo "strangers $*" >> "$T/trace"; }
_db_found() { [ -f "$T/found.$1" ] && { cat "$T/found.$1"; return 0; }; return 1; }
drawer_back() { echo "back $*" >> "$T/trace"; return ${BACK_RC:-0}; }
chunk_watch_end() { echo "watch_end" >> "$T/trace"; }
chunk_watch_start() { echo "watch_start $*" >> "$T/trace"; }
date() { cat "$T/clock" 2>/dev/null || echo 1000; }
'''


def _sh(tmp_path: Path, body: str, env: str = "", stubs: str = "") -> dict:
    run = tmp_path / "run"
    chunk = tmp_path / "chunk"
    for d in (run, chunk, run / "targets"):
        d.mkdir(exist_ok=True)
    (tmp_path / "sys" / "proc").mkdir(parents=True, exist_ok=True)
    script = (f"export T={posix(tmp_path)!r} RUN_DIR={posix(run)!r} LOG_FILE={posix(tmp_path / 'lf')!r} CHUNK_DIR={posix(chunk)!r} "
              f"SYSROOT={posix(tmp_path / 'sys')!r}; {env} " + LIBS + STUBS + stubs + body)
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    read = lambda n: (tmp_path / n).read_text(encoding="utf-8").splitlines() if (tmp_path / n).exists() else []
    return {"out": proc.stdout.strip(), "err": proc.stderr, "log": read("log"), "trace": read("trace"), "run": run, "chunk": chunk}


def _w(p: Path, text: str = "") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return p


def _t(tmp_path: Path, name: str, state: str | None = None, **flags) -> Path:
    t = tmp_path / "run" / "targets" / name
    t.mkdir(parents=True, exist_ok=True)
    if state is not None:
        _w(t / "state", state)
    for f, v in flags.items():
        _w(t / f, v)
    return t


# --- drawer_waits --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("state, flags, rc", [
    ("failed", {"pulled": ""}, 0),
    ("failed", {}, 1),
    ("writing", {"pulled": ""}, 1),
    ("failed", {"pulled": "", "foreign": ""}, 1),
    ("failed", {"pulled": "", "back_failed": ""}, 1),
    ("failed", {"pulled": "", "dead": ""}, 0),
    ("done", {"pulled": ""}, 1),
])
def test_a_drawer_waits_only_when_it_is_failed_pulled_and_neither_foreign_nor_failed_on_its_return(tmp_path, state, flags, rc):
    _t(tmp_path, "sdc", state, **flags)
    assert _sh(tmp_path, 'drawer_waits sdc; echo "rc=$?"')["out"] == f"rc={rc}"


def test_a_drawer_with_no_state_does_not_wait(tmp_path):
    _t(tmp_path, "sdc", None, pulled="")
    assert _sh(tmp_path, 'drawer_waits sdc; echo "rc=$?"')["out"] == "rc=1"


# --- drawer_left_mark ----------------------------------------------------------------------------------------------------------

def _left(tmp_path: Path, state: str = "failed", flags=("dead", "bound"), *, node: bool = True, serial: str | None = "NEW", bound: str | None = "OLD") -> dict:
    t = _t(tmp_path, "sdc", state, **{f: "" for f in flags})
    if node:
        (tmp_path / "sys" / "sys" / "block" / "sdc").mkdir(parents=True, exist_ok=True)
    if serial is not None:
        _w(tmp_path / "serial.sdc", serial)
    if bound is not None:
        _w(tmp_path / "bound.sdc", bound)
    got = _sh(tmp_path, 'drawer_left_mark sdc; echo "rc=$?"', stubs='log() { echo "$*"; }' + chr(10))
    got["pulled"] = (t / "pulled").exists()
    got["said"] = got["err"]
    return got


def test_a_failed_drawer_whose_node_is_still_there_with_another_serial_has_left_and_is_pulled_and_said_on_stderr(tmp_path):
    got = _left(tmp_path)
    assert got["out"] == "rc=0" and got["pulled"], got
    assert got["said"] == "sdc: the kernel failed its writes, and its disk has left the system since -- pulled, and waited for (#3270)\n" and got["out"] == "rc=0", got


def test_a_node_that_is_gone_is_a_disk_that_left_whatever_its_serial(tmp_path):
    got = _left(tmp_path, node=False, serial=None)
    assert got["out"] == "rc=0" and got["pulled"], got


def test_a_disk_that_still_answers_under_its_name_with_the_same_serial_is_not_shown_to_have_left(tmp_path):
    got = _left(tmp_path, serial="SAME", bound="SAME")
    assert got["out"] == "rc=1" and not got["pulled"], got


def test_a_serial_that_cannot_be_read_is_not_shown_to_have_left(tmp_path):
    got = _left(tmp_path, serial=None)
    assert got["out"] == "rc=1" and not got["pulled"], got


def test_a_serial_read_and_no_serial_bound_is_a_disk_that_left(tmp_path):
    got = _left(tmp_path, serial="NEW", bound=None)
    assert got["out"] == "rc=0" and got["pulled"], got


@pytest.mark.parametrize("state, flags", [
    ("writing", ("dead", "bound")), ("done", ("dead", "bound")), ("", ("dead", "bound")),
    ("failed", ("bound",)), ("failed", ("dead",)), ("failed", ("dead", "bound", "pulled")),
    ("failed", ("dead", "bound", "foreign")), ("failed", ("dead", "bound", "back_failed")),
])
def test_only_a_failed_dead_bound_drawer_that_is_not_marked_foreign_failed_on_return_or_pulled_is_judged(tmp_path, state, flags):
    got = _left(tmp_path, state=state, flags=flags)
    assert got["out"] == "rc=1" and got["pulled"] == ("pulled" in flags), got


# --- drawer_window_open --------------------------------------------------------------------------------------------------------

def test_a_drawer_that_came_back_is_judged_from_the_uptime_of_this_moment(tmp_path):
    t = _t(tmp_path, "sdc", "writing")
    _w(tmp_path / "sys" / "proc" / "uptime", "123.45 99.0\n")
    got = _sh(tmp_path, 'drawer_window_open sdc; echo "rc=$?"')
    assert got["out"] == "rc=0" and (t / "since").read_text() == "123.45\n" and got["log"] == [], got


@pytest.mark.parametrize("text", ["", "abc 1\n", "-5 1\n"])
def test_an_uptime_that_is_not_read_keeps_the_old_window_and_says_so(tmp_path, text):
    t = _t(tmp_path, "sdc", "writing", since="7.0\n")
    _w(tmp_path / "sys" / "proc" / "uptime", text)
    got = _sh(tmp_path, 'drawer_window_open sdc; echo "rc=$?"')
    assert got["out"] == "rc=1" and (t / "since").read_text() == "7.0\n", got
    assert got["log"] == ["WARNING: sdc: the uptime was not read -- the kernel's lines from before it came back may still count against it (#3270)"], got["log"]


def test_no_uptime_file_keeps_the_old_window_and_says_so(tmp_path):
    t = _t(tmp_path, "sdc", "writing", since="7.0\n")
    got = _sh(tmp_path, 'drawer_window_open sdc; echo "rc=$?"')
    assert got["out"] == "rc=1" and (t / "since").read_text() == "7.0\n" and len(got["log"]) == 1, got


# --- drawer_back_json ----------------------------------------------------------------------------------------------------------

def _json(tmp_path: Path, name: str = "sdc", *, rstate: str | None = "writing", env: str = "", stubs: str = "") -> str:
    if rstate is not None:
        _w(tmp_path / "run" / "state", rstate)
    return _sh(tmp_path, f'drawer_back_json {name}; echo', env=env, stubs=stubs)["out"]


def test_a_target_that_is_pulled_and_waited_for_while_the_machine_writes_says_pulled(tmp_path):
    _t(tmp_path, "sdc", "failed", pulled="", **{"ata_log.json": "{}"})
    assert _json(tmp_path) == ',"pulled":true'


@pytest.mark.parametrize("rstate", ["verifying", "done", "failed", None])
def test_past_the_write_nobody_waits_for_it_and_it_is_not_said_pulled(tmp_path, rstate):
    _t(tmp_path, "sdc", "failed", pulled="", **{"ata_log.json": "{}"})
    assert _json(tmp_path, rstate=rstate) == ""


def test_a_target_that_is_not_waited_for_does_not_say_pulled(tmp_path):
    _t(tmp_path, "sdc", "failed", **{"ata_log.json": "{}"})
    assert _json(tmp_path) == ""


def test_a_drawer_back_under_another_name_says_its_current_one_beside_the_one_the_round_chose(tmp_path):
    _t(tmp_path, "sdd", "writing", dev="sdc\n", **{"ata_log.json": "{}"})
    assert _json(tmp_path, "sdd") == ',"node":"sdd"'


@pytest.mark.parametrize("dev", ["sdc\n", ""])
def test_a_drawer_under_the_name_the_round_chose_says_no_node(tmp_path, dev):
    _t(tmp_path, "sdc", "writing", dev=dev, **{"ata_log.json": "{}"})
    assert _json(tmp_path) == ""


def test_no_dev_file_says_no_node(tmp_path):
    _t(tmp_path, "sdc", "writing", **{"ata_log.json": "{}"})
    assert _json(tmp_path) == ""


def test_the_serial_and_the_port_of_the_disk_that_answers_now_are_told_and_the_key_is_not(tmp_path):
    _t(tmp_path, "sdc", "writing")
    _w(tmp_path / "same.sdc")
    _w(tmp_path / "ident.sdc", "SER1|4|ata4\n")
    assert _json(tmp_path) == ',"serial":"SER1","port":4'


def test_a_serial_with_a_bar_in_it_is_told_whole(tmp_path):
    _t(tmp_path, "sdc", "writing")
    _w(tmp_path / "same.sdc")
    _w(tmp_path / "ident.sdc", "SE|R1|4|ata4\n")
    assert _json(tmp_path) == ',"serial":"SE|R1","port":4'


def test_a_disk_that_left_is_told_by_what_was_kept_of_it(tmp_path):
    _t(tmp_path, "sdc", "failed", seen="KEPT|9|ata9")
    _w(tmp_path / "ident.sdc", "NOW|1|ata1\n")
    assert _json(tmp_path) == ',"serial":"KEPT","port":9'


def test_no_port_is_null_and_the_connection_key_is_told_so_that_an_nvme_drawer_is_known(tmp_path):
    _t(tmp_path, "sdc", "writing")
    _w(tmp_path / "same.sdc")
    _w(tmp_path / "ident.sdc", "SER1||nvme\n")
    _w(tmp_path / "key.sdc", "nvme0\n")
    assert _json(tmp_path) == ',"serial":"SER1","port":null,"key":"nvme0"'


def test_a_port_that_is_not_digits_is_null(tmp_path):
    _t(tmp_path, "sdc", "writing")
    _w(tmp_path / "same.sdc")
    _w(tmp_path / "ident.sdc", "SER1|x4|ata\n")
    assert _json(tmp_path).startswith(',"serial":"SER1","port":null')


def test_no_key_either_is_no_key_field(tmp_path):
    _t(tmp_path, "sdc", "writing")
    _w(tmp_path / "same.sdc")
    _w(tmp_path / "ident.sdc", "SER1||nvme\n")
    assert _json(tmp_path) == ',"serial":"SER1","port":null'


def test_no_serial_is_nothing_said_of_who_it_is_and_no_key(tmp_path):
    _t(tmp_path, "sdc", "writing")
    _w(tmp_path / "same.sdc")
    _w(tmp_path / "ident.sdc", "|4|ata\n")
    _w(tmp_path / "key.sdc", "nvme0\n")
    assert _json(tmp_path) == ""


def test_a_target_whose_evidence_carries_the_identity_already_adds_none(tmp_path):
    _t(tmp_path, "sdc", "failed", **{"ata_log.json": "{}"})
    _w(tmp_path / "same.sdc")
    _w(tmp_path / "ident.sdc", "SER1|4|ata4\n")
    assert _json(tmp_path) == ""


def test_the_detached_and_removed_words_of_the_drawer_out_function_are_added_when_it_exists(tmp_path):
    _t(tmp_path, "sdc", "writing", **{"ata_log.json": "{}"})
    stub = 'drawer_out_json() { printf ",\\"detached\\":true,\\"for\\":\\"%s\\"" "$1"; }\n'
    assert _json(tmp_path, stubs=stub) == ',"detached":true,"for":"sdc"'


def test_the_rejoin_of_a_drawer_that_completes_is_added_as_it_was_written(tmp_path):
    _t(tmp_path, "sdc", "writing", rejoin='{"part":3,"missing":5}\n', **{"ata_log.json": "{}"})
    assert _json(tmp_path) == ',"rejoin":{"part":3,"missing":5}'


def test_an_empty_rejoin_is_not_added_and_no_rejoin_is_nothing(tmp_path):
    _t(tmp_path, "sdc", "writing", rejoin="", **{"ata_log.json": "{}"})
    assert _json(tmp_path) == ""


def test_every_part_is_there_in_order_and_the_whole_is_json_inside_braces(tmp_path):
    _t(tmp_path, "sdd", "failed", pulled="", dev="sdc\n", rejoin='{"part":1}\n')
    _w(tmp_path / "same.sdd")
    _w(tmp_path / "ident.sdd", "S|2|ata\n")
    out = _json(tmp_path, "sdd", stubs='drawer_out_json() { printf ",\\"detached\\":true"; }\n')
    assert out == ',"pulled":true,"node":"sdd","serial":"S","port":2,"detached":true,"rejoin":{"part":1}'
    assert json.loads("{" + out[1:] + "}")["rejoin"] == {"part": 1}


# --- drawer_plug_listen / drawer_plug_stop --------------------------------------------------------------------------------------

LISTEN_STUB = 'imagesrv-uevent() { echo "uevent $*" >> "$T/trace"; sleep 30; }\n'


def test_no_listener_in_the_image_is_said_once_with_the_consequence_and_is_one(tmp_path):
    got = _sh(tmp_path, 'drawer_plug_listen; echo "rc=$?"; drawer_plug_listen; echo "rc=$?"')
    assert got["out"].split() == ["rc=1", "rc=1"], got
    assert got["log"] == ["WARNING: imagesrv-uevent is not in this image -- a drawer pushed back in is looked for at the round's fixed points only"], got["log"]


def test_the_listener_is_started_once_on_the_plug_file_with_its_output_in_the_log(tmp_path):
    got = _sh(tmp_path, 'drawer_plug_listen; echo "rc=$?"; sleep 0.3; P=$_px_pid; drawer_plug_listen; echo "same=$([ "$P" = "$_px_pid" ] && echo yes)"; kill $_px_pid', stubs=LISTEN_STUB)
    assert got["out"].split() == ["rc=0", "same=yes"], got
    assert got["trace"] == [f"uevent {posix(tmp_path)}/chunk/plug"], got["trace"]


def test_a_listener_that_died_is_started_again(tmp_path):
    body = 'drawer_plug_listen; P=$_px_pid; kill $P; wait $P 2>/dev/null; drawer_plug_listen; echo "new=$([ "$P" != "$_px_pid" ] && echo yes)"; kill $_px_pid'
    assert _sh(tmp_path, body, stubs=LISTEN_STUB)["out"] == "new=yes"


def test_the_stop_kills_the_listener_forgets_the_settle_window_and_removes_the_plug_file(tmp_path):
    _w(tmp_path / "chunk" / "plug")
    body = 'drawer_plug_listen; P=$_px_pid; _px_until=5; drawer_plug_stop; sleep 0.3; echo "pid=[$_px_pid] until=[$_px_until] alive=$(kill -0 $P 2>/dev/null && echo yes || echo no)"'
    assert _sh(tmp_path, body, stubs=LISTEN_STUB)["out"] == "pid=[] until=[] alive=no"
    assert not (tmp_path / "chunk" / "plug").exists()


def test_the_stop_with_no_listener_still_clears_the_state(tmp_path):
    _w(tmp_path / "chunk" / "plug")
    assert _sh(tmp_path, '_px_until=5; drawer_plug_stop; echo "until=[$_px_until]"')["out"] == "until=[]"
    assert not (tmp_path / "chunk" / "plug").exists()


# --- drawer_plug_tick ---------------------------------------------------------------------------------------------------------

BASE = 'CHUNK_BG=; STREAM_MODE=chunk; _cp_server=SRV; _cp_image=IMG; _disks="sda sdb sdc"; '
NOLISTEN = 'drawer_plug_listen() { :; }\n'


def _tick(tmp_path: Path, args: str = '"" 3 sda sdb', pre: str = "", stubs: str = "", env: str = "") -> dict:
    return _sh(tmp_path, BASE + pre + f'drawer_plug_tick {args}; echo "rc=$? relist=[${{CHUNK_RELIST:-}}] disks=[$_disks] until=[${{_px_until:-}}]"',
               env=env, stubs=NOLISTEN + stubs)


def test_a_background_completion_or_a_round_that_is_not_a_chunk_round_does_not_watch_the_plug(tmp_path):
    _w(tmp_path / "chunk" / "plug")
    assert _tick(tmp_path, pre="CHUNK_BG=1; ")["out"].startswith("rc=1")
    assert _tick(tmp_path / "s", pre="STREAM_MODE=stream; ")["out"].startswith("rc=1") if (tmp_path / "s").mkdir() is None else False
    assert (tmp_path / "chunk" / "plug").exists()


def test_with_no_event_and_no_new_disks_the_tick_is_a_file_test_and_nothing_else(tmp_path):
    got = _tick(tmp_path)
    assert got["out"].startswith("rc=1") and got["trace"] == [], got


def test_the_brains_ceiling_is_ticked_when_it_is_in_force(tmp_path):
    got = _tick(tmp_path, stubs='fill_tick() { echo fill_tick >> "$T/trace"; }\n')
    assert got["trace"] == ["fill_tick"], got


def test_an_event_removes_the_plug_file_and_opens_the_settle_window_from_now(tmp_path):
    _w(tmp_path / "chunk" / "plug")
    _w(tmp_path / "clock", "1000")
    got = _tick(tmp_path, env="DRAWER_PLUG_SETTLE_S=7;")
    assert not (tmp_path / "chunk" / "plug").exists() and "until=[1007]" in got["out"], got
    assert got["trace"][0] == "strangers sda sdb", got["trace"]


def test_the_default_settle_window_is_fifteen_seconds(tmp_path):
    _w(tmp_path / "chunk" / "plug")
    assert "until=[1015]" in _tick(tmp_path)["out"]


def test_inside_the_window_the_disks_are_looked_at_and_outside_it_they_are_not(tmp_path):
    _w(tmp_path / "clock", "1010")
    inside = _tick(tmp_path, pre="_px_until=1010; ")
    assert inside["trace"] and inside["trace"][0] == "strangers sda sdb", inside
    (tmp_path / "o").mkdir()
    _w(tmp_path / "o" / "clock", "1011")
    outside = _tick(tmp_path / "o", pre="_px_until=1010; ")
    assert outside["trace"] == [] and outside["out"].startswith("rc=1") and "until=[]" in outside["out"], outside


def test_a_queue_of_new_disks_of_a_production_line_is_followed_every_tick_with_no_window(tmp_path):
    _w(tmp_path / "run" / "prodline.S9.new", "sdn\n")
    got = _tick(tmp_path, env="D_SESSION_ID=S9;", stubs='prodline_poll() { echo poll >> "$T/trace"; PL_CHANGED=1; }\ndrawer_back() { echo "back $*" >> "$T/trace"; }\n')
    assert got["trace"][:2] == ["strangers sda sdb", "poll"], got["trace"]


def test_the_queue_is_named_by_the_chunk_session_when_there_is_no_session_id(tmp_path):
    _w(tmp_path / "run" / "prodline.CS.new", "sdn\n")
    got = _tick(tmp_path, env="CHUNK_SESSION=CS;")
    assert got["trace"] and got["trace"][0] == "strangers sda sdb", got


def test_a_look_that_finds_nothing_is_one_and_nothing_is_joined(tmp_path):
    got = _tick(tmp_path, pre="_px_until=2000; ")
    assert got["out"].startswith("rc=1") and got["trace"] == ["strangers sda sdb"], got


def test_a_drawer_found_back_under_another_name_is_joined_with_the_server_the_image_and_the_disks_and_the_list_is_taken_again(tmp_path):
    _w(tmp_path / "found.sdb", "sde")
    _w(tmp_path / "run" / "targets" / "sde" / "catchup")
    got = _tick(tmp_path, '"" 3 sda sdb', pre="_px_until=2000; _disks='sda sde'; ", stubs='drawer_back() { echo "back $*" >> "$T/trace"; return 0; }\n')
    assert got["trace"] == ["strangers sda sdb", "watch_end".replace("watch_end", "back in 3 SRV IMG sda sdb")] or got["trace"][:2] == ["strangers sda sdb", "back in 3 SRV IMG sda sdb"], got["trace"]
    assert got["out"] == "rc=0 relist=[1] disks=[sda sde] until=[2000]", got
    assert (tmp_path / "run" / "targets" / "sde" / "untold").exists()


def test_a_join_that_did_not_succeed_does_not_take_the_list_again_and_returns_its_code(tmp_path):
    _w(tmp_path / "found.sda", "sdz")
    got = _tick(tmp_path, pre="_px_until=2000; BACK_RC=3; ", stubs='drawer_back() { echo "back $*" >> "$T/trace"; return 3; }\n')
    assert got["out"].startswith("rc=3 relist=[]"), got


def test_the_watch_of_the_pass_is_stopped_before_the_join_and_started_again_with_the_new_list_when_a_pass_runs(tmp_path):
    _w(tmp_path / "found.sdb", "sde")
    got = _tick(tmp_path, '4242 3 sda sdb', pre="_px_until=2000; _disks='sda sde'; ", stubs='drawer_back() { echo "back $*" >> "$T/trace"; return 0; }\n')
    assert got["trace"] == ["strangers sda sdb", "watch_end", "back in 3 SRV IMG sda sdb", "watch_start 4242 3 sda sde"], got["trace"]


def test_no_pass_running_means_no_watch_to_stop_or_start(tmp_path):
    _w(tmp_path / "found.sdb", "sde")
    got = _tick(tmp_path, '"" 3 sda sdb', pre="_px_until=2000; ")
    assert "watch_end" not in got["trace"] and not any(t.startswith("watch_start") for t in got["trace"]), got["trace"]


def test_a_join_of_the_same_list_does_not_stop_the_watch(tmp_path):
    _w(tmp_path / "run" / "prodline.S9.new", "sdn\n")
    got = _tick(tmp_path, '4242 3 sda sdb', env="D_SESSION_ID=S9;", stubs='_db_found() { return 1; }\nprodline_poll() { PL_CHANGED=""; }\n')
    assert got["out"].startswith("rc=1") and "watch_end" not in got["trace"], got


def test_a_change_in_the_production_line_stops_and_starts_the_watch_even_when_no_drawer_was_found(tmp_path):
    _w(tmp_path / "run" / "prodline.S9.new", "sdn\n")
    got = _tick(tmp_path, '4242 3 sda sdb', env="D_SESSION_ID=S9;", stubs='_db_found() { return 1; }\nprodline_poll() { PL_CHANGED=1; }\ndrawer_back() { echo "back $*" >> "$T/trace"; return 0; }\n')
    assert got["trace"] == ["strangers sda sdb", "watch_end", "back in 3 SRV IMG sda sdb", "watch_start 4242 3 sda sdb sdc"] or "watch_end" in got["trace"], got["trace"]


def test_a_found_drawer_that_is_the_one_it_was_found_for_is_the_same_list(tmp_path):
    _w(tmp_path / "found.sdb", "sdb")
    got = _tick(tmp_path, '4242 3 sda sdb', pre="_px_until=2000; ")
    assert "watch_end" not in got["trace"], got["trace"]


def test_a_new_drawer_with_no_job_is_not_marked_untold(tmp_path):
    _w(tmp_path / "found.sdb", "sde")
    _t(tmp_path, "sde", "writing")
    _tick(tmp_path, pre="_px_until=2000; ")
    assert not (tmp_path / "run" / "targets" / "sde" / "untold").exists()


def test_no_new_drawer_is_no_untold_mark_even_when_the_list_changed_by_a_disk_of_a_line(tmp_path):
    _w(tmp_path / "run" / "prodline.S9.new", "sdn\n")
    got = _tick(tmp_path, env="D_SESSION_ID=S9;", stubs='_db_found() { return 1; }\nprodline_poll() { PL_CHANGED=1; }\n')
    assert not list((tmp_path / "run" / "targets").glob("*/untold")), got


# --- the survivors of the first runs --------------------------------------------------------------------------------------------

def test_a_listener_that_is_running_is_a_success_every_time_it_is_asked(tmp_path):
    body = 'drawer_plug_listen; echo "first=$?"; sleep 0.2; drawer_plug_listen; echo "second=$?"; kill $_px_pid'
    assert _sh(tmp_path, body, stubs=LISTEN_STUB)["out"].split() == ["first=0", "second=0"]


def test_no_listener_in_the_image_is_said_at_the_first_look_and_not_only_at_the_second(tmp_path):
    got = _sh(tmp_path, 'drawer_plug_listen; echo "rc=$?"')
    assert got["log"] == ["WARNING: imagesrv-uevent is not in this image -- a drawer pushed back in is looked for at the round's fixed points only"], got["log"]


def test_a_target_with_no_port_and_no_serial_is_told_nothing_even_when_it_has_a_connection_key(tmp_path):
    _t(tmp_path, "sdc", "writing")
    _w(tmp_path / "same.sdc")
    _w(tmp_path / "ident.sdc", "||ata\n")
    _w(tmp_path / "key.sdc", "nvme0\n")
    assert _json(tmp_path) == ""


@pytest.mark.parametrize("rejoin", [None, ""])
def test_a_target_with_no_rejoin_or_an_empty_one_is_a_success_whatever_else_is_said(tmp_path, rejoin):
    _t(tmp_path, "sdc", "writing", **({} if rejoin is None else {"rejoin": rejoin}), **{"ata_log.json": "{}"})
    _w(tmp_path / "run" / "state", "writing")
    got = _sh(tmp_path, 'drawer_back_json sdc; echo "[rc=$?]"')
    assert got["out"] == "[rc=0]", got
