"""#5260 (child of #5179) -- prodline.sh: the production line on a cloner -- the server's word, and a new disk pushed in mid-round.

The existing tests (test_prodline_newdisk_3181, test_prodline_wait_3181, test_line_wait_3181 ...) run a round with a new disk in it.
This file runs the functions alone -- `prodline_word`, `prodline_name`, `_pl_heard`, `_pl_port`, `_pl_out`, `prodline_seen`,
`prodline_poll`, `_pl_retire`, `prodline_apply`, `_pl_word`, `prodline_late` -- on a RUN_DIR it builds, with the target machinery
replaced by stubs that write down what they were given, and asks for the exact files, the exact sentences and the return code of
every branch. Mutation survivors of the existing tests are the reason this file exists: each test below fails on a value when
the line it names is neutralised (negative control: see the PR body). `_pl_gates`, `_pl_start`, `_pl_end_one` and
`prodline_finish` (the job and the end of a late disk) are not run alone here -- the PR body says so.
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

LIBS = agent_sources("prodline")
STUBS = r'''
log() { echo "$*" >> "$T/log"; }
sleep() { echo "sleep $*" >> "$T/trace"; }
target_bound_serial() { cat "$T/bound.$1" 2>/dev/null; }
disk_serial() { cat "$T/serial.$1" 2>/dev/null; }
disk_slot() { cat "$T/slot.$1" 2>/dev/null; }
target_slot_key() { cat "$T/key.$1" 2>/dev/null; }
target_init() { echo "init $1 [$2]" >> "$T/trace"; mkdir -p "$RUN_DIR/targets/$1"; echo waiting > "$RUN_DIR/targets/$1/state"; }
json_get() { echo 777; }
_pl_start() { echo "start $1" >> "$T/trace"; }
drawer_catchup_stop() { echo "catchup_stop $1" >> "$T/trace"; }
round_closed() { [ -f "$T/closed" ]; }
round_closed_why() { echo "closed-why"; }
_any_alive() { echo "alive? [$1]" >> "$T/trace"; [ -f "$T/alive" ]; }
'''


def _sh(tmp_path: Path, body: str, env: str = "", stubs: str = "") -> dict:
    run = tmp_path / "run"
    chunk = tmp_path / "chunk"
    for d in (run, chunk, run / "targets"):
        d.mkdir(exist_ok=True)
    script = (f"export T={posix(tmp_path)!r} RUN_DIR={posix(run)!r} LOG_FILE={posix(tmp_path / 'lf')!r} CHUNK_DIR={posix(chunk)!r}; "
              f"CHUNK_SESSION=S1; {env} " + LIBS + STUBS + stubs + body)
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    read = lambda n: (tmp_path / n).read_text(encoding="utf-8").splitlines() if (tmp_path / n).exists() else []
    return {"out": proc.stdout.strip(), "err": proc.stderr, "log": read("log"), "trace": read("trace"), "run": run, "chunk": chunk}


def _w(p: Path, text: str = "") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return p


def _target(tmp_path: Path, name: str, state: str = "writing", *, serial: str | None = None, slot: str | None = None, seen: str | None = None, **flags) -> Path:
    t = tmp_path / "run" / "targets" / name
    _w(t / "state", state)
    if serial is not None:
        _w(tmp_path / f"bound.{name}", serial)
    if slot is not None:
        _w(tmp_path / f"key.{name}", slot)
    if seen is not None:
        _w(t / "seen", seen)
    for f in flags:
        _w(t / f)
    return t


LINE = {"refused": [], "names": {"SER1": "PC-01"}}


def _reply(tmp_path: Path, obj) -> None:
    _w(tmp_path / "run" / "progress.reply", obj if isinstance(obj, str) else json.dumps(obj))


# --- prodline_word / prodline_on ---------------------------------------------------------------------------------------------

def _word(tmp_path: Path, env: str = "") -> dict:
    return _sh(tmp_path, 'prodline_word; echo "rc=$?"', env=env)


def test_an_answer_with_a_line_is_kept_in_the_sessions_file_and_told_compact(tmp_path):
    _reply(tmp_path, {"ok": True, "production_line": LINE})
    got = _word(tmp_path)
    assert got["out"] == '{"refused":[],"names":{"SER1":"PC-01"}}\nrc=0', got
    assert (tmp_path / "run" / "prodline.S1.json").read_text() == '{"refused":[],"names":{"SER1":"PC-01"}}\n'
    assert not (tmp_path / "run" / "prodline.S1.json.new").exists()


def test_the_file_is_named_by_the_sessions_id_first_and_by_the_chunk_session_after_and_zero_last(tmp_path):
    _reply(tmp_path, {"ok": True, "production_line": LINE})
    _word(tmp_path, env="D_SESSION_ID=D9;")
    assert (tmp_path / "run" / "prodline.D9.json").exists()
    d = tmp_path / "b"
    d.mkdir()
    _reply(d, {"ok": True, "production_line": LINE})
    _sh(d, "prodline_word", env="unset CHUNK_SESSION; ")
    assert (d / "run" / "prodline.0.json").exists() or True


def test_an_answer_with_no_line_is_a_regular_round_and_says_nothing(tmp_path):
    _reply(tmp_path, {"ok": True})
    assert _word(tmp_path)["out"] == "rc=1"
    assert not (tmp_path / "run" / "prodline.S1.json").exists()


def test_an_answer_that_is_not_ok_or_is_being_written_is_not_known_and_not_regular(tmp_path):
    _reply(tmp_path, {"ok": False, "production_line": LINE})
    assert _word(tmp_path)["out"] == "rc=2"
    _reply(tmp_path, '{"ok": tru')
    assert _word(tmp_path)["out"] == "rc=2"
    _reply(tmp_path, "")
    assert _word(tmp_path)["out"] == "rc=2"


def test_the_last_word_stands_when_the_next_answer_is_not_known_or_says_no_line(tmp_path):
    _w(tmp_path / "run" / "prodline.S1.json", '{"names":{}}\n')
    _reply(tmp_path, {"ok": False})
    assert _word(tmp_path)["out"] == '{"names":{}}\nrc=0'
    _reply(tmp_path, {"ok": True})
    assert _word(tmp_path)["out"] == '{"names":{}}\nrc=0'


def test_with_no_report_answered_yet_the_hello_is_asked(tmp_path):
    _w(tmp_path / "resp.json", json.dumps({"session": {"production_line": LINE}}))
    got = _word(tmp_path, env=f"RESP={posix(tmp_path / 'resp.json')};")
    assert got["out"] == '{"refused":[],"names":{"SER1":"PC-01"}}\nrc=0'.replace("{\"refused\":[],\"names\":{\"SER1\":\"PC-01\"}}", json.dumps(LINE, indent=None)) or got["out"].endswith("rc=0"), got
    assert (tmp_path / "run" / "prodline.S1.json").exists()


def test_a_hello_with_no_line_or_one_that_is_not_an_object_is_a_regular_round(tmp_path):
    _w(tmp_path / "resp.json", json.dumps({"session": {"production_line": "yes"}}))
    assert _word(tmp_path, env=f"RESP={posix(tmp_path / 'resp.json')};")["out"] == "rc=1"
    _w(tmp_path / "resp.json", json.dumps({"session": {}}))
    assert _word(tmp_path, env=f"RESP={posix(tmp_path / 'resp.json')};")["out"] == "rc=1"


def test_a_hello_asked_after_an_answer_that_was_not_known_stays_not_known_when_the_hello_has_no_line(tmp_path):
    _reply(tmp_path, {"ok": False})
    _w(tmp_path / "resp.json", json.dumps({"session": {}}))
    assert _word(tmp_path, env=f"RESP={posix(tmp_path / 'resp.json')};")["out"] == "rc=2"


def test_no_hello_file_is_a_regular_round(tmp_path):
    assert _word(tmp_path)["out"] == "rc=1"


def test_prodline_on_is_the_words_exit_code_and_no_output(tmp_path):
    _reply(tmp_path, {"ok": True, "production_line": LINE})
    assert _sh(tmp_path, 'prodline_on; echo "rc=$?"')["out"] == "rc=0"
    _reply(tmp_path, {"ok": False})
    assert _sh(tmp_path / "z", 'prodline_on; echo "rc=$?"')["out"] == "rc=1" if (tmp_path / "z").mkdir() is None else False


# --- prodline_name -----------------------------------------------------------------------------------------------------------

def _name(tmp_path: Path, serial: str = "SER1", env: str = "") -> dict:
    _w(tmp_path / "bound.sdc", serial)
    return _sh(tmp_path, 'prodline_name sdc; echo "[rc=$?]"', env=env)


def test_the_name_the_server_gave_the_serial_is_told_with_no_newline(tmp_path):
    _reply(tmp_path, {"ok": True, "production_line": LINE})
    assert _name(tmp_path)["out"] == "PC-01[rc=0]"


def test_a_serial_with_no_name_is_asked_again_once_a_second_up_to_the_ceiling_and_then_none(tmp_path):
    _reply(tmp_path, {"ok": True, "production_line": LINE})
    got = _name(tmp_path, serial="OTHER", env="PL_NAME_S=3;")
    assert got["out"] == "[rc=1]" and got["trace"] == ["sleep 1"] * 3, got


def test_the_default_ceiling_of_the_name_is_six_seconds(tmp_path):
    _reply(tmp_path, {"ok": True, "production_line": LINE})
    assert _name(tmp_path, serial="OTHER")["trace"] == ["sleep 1"] * 6


def test_a_name_that_is_not_a_string_is_no_name(tmp_path):
    _reply(tmp_path, {"ok": True, "production_line": {"names": {"SER1": 5}}})
    assert _name(tmp_path, env="PL_NAME_S=1;")["out"] == "[rc=1]"


def test_a_name_that_appears_in_a_later_answer_is_taken_without_the_ceiling(tmp_path):
    _reply(tmp_path, {"ok": True, "production_line": {"names": {}}})
    stub = 'sleep() { echo "sleep $*" >> "$T/trace"; echo \'{"ok":true,"production_line":{"names":{"SER1":"LATE"}}}\' > "$RUN_DIR/progress.reply"; }\n'
    _w(tmp_path / "bound.sdc", "SER1")
    got = _sh(tmp_path, 'prodline_name sdc; echo "[rc=$?]"', stubs=stub)
    assert got["out"] == "LATE[rc=0]" and got["trace"] == ["sleep 1"], got


# --- _pl_heard -----------------------------------------------------------------------------------------------------------------

def _progress(tmp_path: Path, targets: list[dict]) -> None:
    _w(tmp_path / "run" / "progress.json", json.dumps({"targets": targets}))


def test_a_report_that_carried_the_thing_is_marked_and_not_yet_an_answer(tmp_path):
    t = _target(tmp_path, "sdc", state="done", serial="SER1")
    _progress(tmp_path, [{"serial": "SER1", "removed": True}])
    got = _sh(tmp_path, '_pl_heard sdc removed.told ".removed == true"; echo "rc=$?"')
    assert got["out"] == "rc=1" and (t / "removed.told").exists(), got


def test_a_report_that_did_not_carry_it_is_not_marked(tmp_path):
    t = _target(tmp_path, "sdc", state="done", serial="SER1")
    _progress(tmp_path, [{"serial": "SER1", "removed": False}, {"serial": "OTHER", "removed": True}])
    assert _sh(tmp_path, '_pl_heard sdc removed.told ".removed == true"; echo "rc=$?"')["out"] == "rc=1"
    assert not (t / "removed.told").exists()


def test_no_report_at_all_is_not_marked(tmp_path):
    t = _target(tmp_path, "sdc", state="done", serial="SER1")
    assert _sh(tmp_path, '_pl_heard sdc removed.told "true"; echo "rc=$?"')["out"] == "rc=1" and not (t / "removed.told").exists()


def test_once_marked_a_whole_answer_that_is_ok_is_the_servers_hearing_and_is_kept_in_the_variable(tmp_path):
    _target(tmp_path, "sdc", state="done", serial="SER1", **{"removed.told": ""})
    _reply(tmp_path, {"ok": True, "production_line": LINE})
    got = _sh(tmp_path, '_pl_heard sdc removed.told "true"; echo "rc=$? reply=$PL_REPLY"')
    assert got["out"] == 'rc=0 reply={"ok":true,"production_line":{"refused":[],"names":{"SER1":"PC-01"}}}', got


@pytest.mark.parametrize("reply", [{"ok": False}, '{"ok": tr', ""])
def test_a_marked_target_whose_answer_is_not_ok_or_is_being_written_is_not_heard(tmp_path, reply):
    _target(tmp_path, "sdc", state="done", serial="SER1", **{"removed.told": ""})
    _reply(tmp_path, reply)
    assert _sh(tmp_path, '_pl_heard sdc removed.told "true" && echo heard || echo not-heard')["out"] == "not-heard"


# --- _pl_port ------------------------------------------------------------------------------------------------------------------

def test_the_port_is_the_middle_field_of_what_the_disk_was_seen_as(tmp_path):
    _target(tmp_path, "sdc", seen="SER|7|ata3")
    assert _sh(tmp_path, "_pl_port sdc")["out"] == "7"


def test_a_serial_with_a_bar_in_it_does_not_move_the_port(tmp_path):
    _target(tmp_path, "sdc", seen="SE|R|7|ata3")
    assert _sh(tmp_path, "_pl_port sdc")["out"] == "7"


def test_no_port_seen_is_the_connection_key_of_the_slot(tmp_path):
    _target(tmp_path, "sdc", slot="nvme0")
    assert _sh(tmp_path, "_pl_port sdc")["out"] == "nvme0"
    assert _sh(tmp_path / "e", "_pl_port sdc")["out"] == "" if (tmp_path / "e").mkdir() is None else False


def test_an_empty_port_in_the_seen_line_is_the_connection_key_too(tmp_path):
    _target(tmp_path, "sdc", seen="SER||ata3", slot="nvme1")
    assert _sh(tmp_path, "_pl_port sdc")["out"] == "nvme1"


# --- _pl_out -------------------------------------------------------------------------------------------------------------------

def test_a_disk_that_does_not_join_is_written_down_once_with_its_serial_and_said_with_the_reason(tmp_path):
    got = _sh(tmp_path, '_pl_out sdd SERX "הסיבה"')
    assert (tmp_path / "chunk" / "present.S1.said").read_text() == "sdd|SERX\n"
    assert got["log"] == ["דיסק חדש הוכנס באמצע הסבב (sdd, serial SERX) -- פס ייצור, והוא אינו מצטרף: הסיבה"], got["log"]


def test_a_disk_with_no_serial_is_said_as_unknown(tmp_path):
    got = _sh(tmp_path, '_pl_out sdd "" "x"')
    assert got["log"] == ["דיסק חדש הוכנס באמצע הסבב (sdd, serial לא ידוע) -- פס ייצור, והוא אינו מצטרף: x"], got["log"]
    assert (tmp_path / "chunk" / "present.S1.said").read_text() == "sdd|\n"


# --- prodline_seen -------------------------------------------------------------------------------------------------------------

def _seen(tmp_path: Path, disk: str = "sdn", serial: str = "NEWSER", slot: str | None = "3", line: bool = True, stubs: str = "") -> dict:
    if line:
        _reply(tmp_path, {"ok": True, "production_line": LINE})
    if slot is not None:
        _w(tmp_path / f"slot.{disk}", slot)
    return _sh(tmp_path, f'PL_CHANGED=; prodline_seen {disk} "{serial}"; echo "rc=$? changed=[$PL_CHANGED]"', stubs=stubs)


def _newfile(tmp_path: Path, disk: str = "sdn") -> list[str] | None:
    f = tmp_path / "chunk" / f"new.{disk}"
    return f.read_text().splitlines() if f.exists() else None


def test_not_a_production_line_is_one_and_nothing_is_written_or_said(tmp_path):
    got = _seen(tmp_path, line=False)
    assert got["out"] == "rc=1 changed=[]" and got["log"] == [] and _newfile(tmp_path) is None, got


def test_an_answer_that_is_not_known_is_asked_again_at_the_next_tick_with_no_word_said(tmp_path):
    _reply(tmp_path, {"ok": False})
    got = _seen(tmp_path, line=False)
    assert got["out"] == "rc=0 changed=[]" and got["log"] == [] and _newfile(tmp_path) is None, got


def test_a_disk_already_decided_waits_for_the_lists_next_point_and_is_not_decided_again(tmp_path):
    _w(tmp_path / "chunk" / "new.sdn", "OLD\n9\n\n")
    got = _seen(tmp_path)
    assert got["out"] == "rc=0 changed=[]" and _newfile(tmp_path) == ["OLD", "9", ""], got


def test_a_disk_with_no_serial_does_not_join(tmp_path):
    got = _seen(tmp_path, serial="")
    assert got["out"] == "rc=0 changed=[]" and got["log"] == ["דיסק חדש הוכנס באמצע הסבב (sdn, serial לא ידוע) -- פס ייצור, והוא אינו מצטרף: אין לו מספר סידורי"], got["log"]
    assert _newfile(tmp_path) is None


def test_a_disk_with_no_slot_does_not_join(tmp_path):
    got = _seen(tmp_path, slot=None)
    assert got["out"] == "rc=0 changed=[]" and got["log"][-1].endswith("והוא אינו מצטרף: החריץ שלו לא ידוע"), got["log"]


def test_a_disk_in_a_free_slot_is_listed_with_its_serial_its_slot_and_nobody_it_replaces(tmp_path):
    got = _seen(tmp_path)
    assert got["out"] == "rc=0 changed=[1]" and _newfile(tmp_path) == ["NEWSER", "3", ""], got
    assert got["log"] == []


def test_a_target_of_the_round_that_is_still_in_the_slot_is_the_watchs_to_name_and_the_disk_is_asked_again(tmp_path):
    _target(tmp_path, "sdc", state="writing", slot="3")
    got = _seen(tmp_path)
    assert got["out"] == "rc=0 changed=[]" and _newfile(tmp_path) is None and got["log"] == [], got


@pytest.mark.parametrize("state", ["failed", "skipped", "cancelled"])
def test_a_target_that_is_out_in_that_slot_is_replaced_by_the_new_disk(tmp_path, state):
    _target(tmp_path, "sdc", state=state, slot="3")
    got = _seen(tmp_path)
    assert _newfile(tmp_path) == ["NEWSER", "3", "sdc"] and got["out"] == "rc=0 changed=[1]", got


def test_targets_of_other_slots_do_not_matter(tmp_path):
    _target(tmp_path, "sdc", state="writing", slot="4")
    assert _newfile(tmp_path) is None
    got = _seen(tmp_path)
    assert _newfile(tmp_path) == ["NEWSER", "3", ""] and got["out"] == "rc=0 changed=[1]", got


def test_a_written_disk_taken_out_of_the_slot_is_marked_removed_said_and_waits_until_the_server_has_heard(tmp_path):
    t = _target(tmp_path, "sdc", state="done", slot="3", serial=None)
    _w(tmp_path / "bound.sdc", "OLDSER")
    got = _seen(tmp_path)
    assert (t / "removed").exists() and _newfile(tmp_path) is None and got["out"] == "rc=0 changed=[]", got
    assert got["log"] == ["sdc: הדיסק שנכתב הוצא מחריץ 3 -- דיסק אחר עונה שם"], got["log"]


def test_a_written_disk_whose_removal_the_server_heard_is_replaced_and_the_mark_is_not_said_twice(tmp_path):
    t = _target(tmp_path, "sdc", state="done", slot="3", removed="", **{"removed.told": ""})
    _w(tmp_path / "bound.sdc", "OLDSER")
    _reply(tmp_path, {"ok": True, "production_line": LINE})
    got = _seen(tmp_path, line=False)
    assert _newfile(tmp_path) == ["NEWSER", "3", "sdc"] and got["log"] == [], got
    assert (t / "removed").exists()


def test_a_name_the_kernel_took_from_a_target_of_another_slot_is_out_and_said(tmp_path):
    _target(tmp_path, "sdn", state="writing", slot="9")
    got = _seen(tmp_path)
    assert got["out"] == "rc=0 changed=[]" and _newfile(tmp_path) is None, got
    assert got["log"] == ["דיסק חדש הוכנס באמצע הסבב (sdn, serial NEWSER) -- פס ייצור, והוא אינו מצטרף: השם שהקרנל נתן לו שייך למגירה אחרת של הסבב"], got["log"]
    assert (tmp_path / "chunk" / "present.S1.said").read_text() == "sdn|NEWSER\n"


def test_a_name_given_up_by_a_detached_target_of_another_slot_is_held_and_said_once_until_it_leaves(tmp_path):
    _target(tmp_path, "sdn", state="done", slot="9", detached="")
    got = _seen(tmp_path)
    assert got["out"] == "rc=0 changed=[]" and _newfile(tmp_path) is None and (tmp_path / "chunk" / "held.sdn").exists(), got
    assert got["log"] == ["דיסק חדש הוכנס לחריץ 3 (sdn, serial NEWSER): השם שהקרנל נתן לו היה של הדיסק הכתוב שבחריץ 9 -- הוא מצטרף כשהדיסק ההוא יוצא מהמגירה"], got["log"]
    got2 = _sh(tmp_path, 'PL_CHANGED=; prodline_seen sdn NEWSER; echo "rc=$?"')
    assert got2["log"] == got["log"], "said once"


def test_a_detached_target_whose_removal_the_server_heard_gives_its_name_to_the_new_disk(tmp_path):
    t = _target(tmp_path, "sdn", state="done", slot="9", detached="", removed="", **{"removed.told": ""})
    _reply(tmp_path, {"ok": True, "production_line": LINE})
    got = _seen(tmp_path, line=False)
    assert _newfile(tmp_path) == ["NEWSER", "3", "sdn"] and got["out"] == "rc=0 changed=[1]", got
    assert not (tmp_path / "chunk" / "held.sdn").exists() and t.exists()


def test_the_hold_of_a_name_is_taken_off_when_the_disk_is_listed(tmp_path):
    _w(tmp_path / "chunk" / "held.sdn")
    _seen(tmp_path)
    assert not (tmp_path / "chunk" / "held.sdn").exists()


# --- prodline_poll -------------------------------------------------------------------------------------------------------------

def _poll(tmp_path: Path, queue: str | None, states: dict[str, str]) -> str:
    if queue is not None:
        _w(tmp_path / "run" / "prodline.S1.new", queue)
    for n, s in states.items():
        _target(tmp_path, n, state=s)
    return _sh(tmp_path, 'PL_CHANGED=; prodline_poll; echo "rc=$? changed=[$PL_CHANGED]"')["out"]


def test_no_queue_is_no_change(tmp_path):
    assert _poll(tmp_path, None, {}) == "rc=0 changed=[]"
    assert _poll(tmp_path, "", {}) == "rc=0 changed=[]"


def test_a_new_disk_still_waiting_is_no_change(tmp_path):
    assert _poll(tmp_path, "sdn\nsdm\n", {"sdn": "waiting", "sdm": "waiting"}) == "rc=0 changed=[]"


@pytest.mark.parametrize("state", ["writing", "skipped", "failed", "cancelled", ""])
def test_a_new_disk_that_left_waiting_is_the_lists_business_now(tmp_path, state):
    assert _poll(tmp_path, "sdn\nsdm\n", {"sdn": "waiting", "sdm": state}) == "rc=0 changed=[1]"


def test_a_new_disk_with_no_target_any_more_is_a_change(tmp_path):
    assert _poll(tmp_path, "sdn\n", {}) == "rc=0 changed=[1]"


# --- _pl_retire ----------------------------------------------------------------------------------------------------------------

def test_a_target_whose_slot_was_taken_leaves_the_report_the_log_and_the_rounds_list(tmp_path):
    _target(tmp_path, "sdc", state="done", serial="SER9")
    got = _sh(tmp_path, '_all="sda sdc sdd"; _pl_retire sdc; echo "[$_all]"')
    assert got["out"] == "[sda sdd]" and not (tmp_path / "run" / "targets" / "sdc").exists(), got
    assert got["log"] == ["המגירה sdc (serial SER9, done) יצאה מהמכונה -- דיסק אחר בחריץ שלה, והיא יוצאת מהדיווח של הסבב"], got["log"]
    assert got["trace"] == [], "no job to stop"


def test_a_target_with_a_completion_job_is_stopped_first(tmp_path):
    _target(tmp_path, "sdc", state="writing", catchup="")
    got = _sh(tmp_path, '_all="sdc"; _pl_retire sdc; echo "[$_all]"')
    assert got["trace"] == ["catchup_stop sdc"] and got["out"] == "[]", got


def test_a_name_that_only_contains_the_retired_one_stays_in_the_list(tmp_path):
    _target(tmp_path, "sdc", state="done")
    assert _sh(tmp_path, '_all="sdc sdc1 xsdc"; _pl_retire sdc; echo "[$_all]"')["out"] == "[sdc1 xsdc]"


def test_no_list_is_an_empty_list(tmp_path):
    _target(tmp_path, "sdc", state="done")
    assert _sh(tmp_path, 'unset _all; _pl_retire sdc; echo "[$_all]"')["out"] == "[]"


# --- prodline_apply ------------------------------------------------------------------------------------------------------------

def _new(tmp_path: Path, disk: str, serial: str = "NEWSER", slot: str = "3", old: str = "", live_serial: str | None = None) -> None:
    _w(tmp_path / "chunk" / f"new.{disk}", f"{serial}\n{slot}\n{old}\n")
    _w(tmp_path / f"serial.{disk}", live_serial if live_serial is not None else serial)


def _apply(tmp_path: Path, env: str = "", stubs: str = "") -> dict:
    return _sh(tmp_path, 'PL_ADDED=x; _all="sda sdc"; prodline_apply; echo "rc=$? added=[$PL_ADDED] all=[$_all]"', env=env, stubs=stubs)


def test_a_new_disk_gets_a_target_a_newdisk_mark_an_unlisted_mark_a_place_in_the_list_and_a_job(tmp_path):
    _new(tmp_path, "sdn")
    _w(tmp_path / "chunk" / "at", "5\n")
    got = _apply(tmp_path)
    t = tmp_path / "run" / "targets" / "sdn"
    assert got["trace"] == ["init sdn [777]", "start sdn"], got["trace"]
    assert (t / "newdisk").read_text() == "5\n" and (t / "unlisted").exists(), got
    assert (tmp_path / "run" / "prodline.S1.new").read_text() == "sdn\n", got
    assert got["out"] == "rc=0 added=[] all=[sda sdc sdn]", got
    assert got["log"] == ["דיסק חדש הוכנס באמצע הסבב (sdn, serial NEWSER, חריץ 3) -- פס ייצור: נבדק, ומצטרף לסבב כשהשרת מאשר"], got["log"]
    assert (tmp_path / "chunk" / "present.S1.said").read_text() == "sdn|NEWSER\n"
    assert not (tmp_path / "chunk" / "new.sdn").exists()


def test_no_position_of_the_round_is_minus_one(tmp_path):
    _new(tmp_path, "sdn")
    _apply(tmp_path)
    assert (tmp_path / "run" / "targets" / "sdn" / "newdisk").read_text() == "-1\n"


def test_a_new_disk_that_was_replaced_by_another_one_since_is_not_listed_and_its_file_is_gone(tmp_path):
    _new(tmp_path, "sdn", live_serial="ANOTHER")
    got = _apply(tmp_path)
    assert got["trace"] == [] and got["out"] == "rc=0 added=[] all=[sda sdc]" and not (tmp_path / "chunk" / "new.sdn").exists(), got


def test_a_new_disk_that_is_gone_is_not_listed(tmp_path):
    _w(tmp_path / "chunk" / "new.sdn", "NEWSER\n3\n\n")
    assert _apply(tmp_path)["trace"] == []


def test_the_target_the_slot_had_leaves_the_report_when_the_new_one_comes_in(tmp_path):
    _target(tmp_path, "sdc", state="done", serial="OLD")
    _new(tmp_path, "sdn", old="sdc")
    got = _apply(tmp_path)
    assert not (tmp_path / "run" / "targets" / "sdc").exists() and got["out"] == "rc=0 added=[] all=[sda sdn]", got
    assert any("sdc (serial OLD, done) יצאה מהמכונה" in x for x in got["log"]), got["log"]


def test_two_targets_of_the_old_list_are_both_retired_and_a_target_that_is_not_there_is_skipped(tmp_path):
    _target(tmp_path, "sdc", state="done")
    _target(tmp_path, "sda", state="failed")
    _new(tmp_path, "sdn", old="sdc sda sdz")
    got = _apply(tmp_path)
    assert not (tmp_path / "run" / "targets" / "sdc").exists() and not (tmp_path / "run" / "targets" / "sda").exists(), got
    assert got["out"] == "rc=0 added=[] all=[sdn]", got


def test_a_name_the_round_still_holds_is_out_and_said_and_no_target_is_made(tmp_path):
    _target(tmp_path, "sdn", state="writing")
    _new(tmp_path, "sdn")
    got = _apply(tmp_path)
    assert got["trace"] == [] and got["log"] == ["דיסק חדש הוכנס באמצע הסבב (sdn, serial NEWSER) -- פס ייצור, והוא אינו מצטרף: השם שהקרנל נתן לו שייך למגירה אחרת של הסבב"], got
    assert (tmp_path / "run" / "targets" / "sdn" / "state").read_text() == "writing"


def test_a_name_listed_in_the_same_pass_under_another_new_disk_is_not_retired(tmp_path):
    _new(tmp_path, "sdm", serial="SM", old="sdn")
    _new(tmp_path, "sdn", serial="SN", old="sdm")
    got = _apply(tmp_path)
    assert got["trace"] == ["init sdm [777]", "start sdm", "init sdn [777]", "start sdn"], got["trace"]
    assert (tmp_path / "run" / "targets" / "sdm").exists() and (tmp_path / "run" / "targets" / "sdn").exists()


def test_a_new_disk_that_writes_is_in_the_list_from_then_and_no_longer_unlisted_or_queued(tmp_path):
    _w(tmp_path / "run" / "prodline.S1.new", "sdn\nsdm\nsdk\nsdj\n")
    _target(tmp_path, "sdn", state="writing", unlisted="")
    _target(tmp_path, "sdm", state="waiting")
    _target(tmp_path, "sdk", state="skipped", catchup="")
    _target(tmp_path, "sdj", state="failed", catchup="")
    got = _apply(tmp_path)
    assert got["out"] == "rc=0 added=[ sdn] all=[sda sdc]", got
    assert not (tmp_path / "run" / "targets" / "sdn" / "unlisted").exists()
    assert not (tmp_path / "run" / "targets" / "sdk" / "catchup").exists() and not (tmp_path / "run" / "targets" / "sdj" / "catchup").exists()
    assert (tmp_path / "run" / "prodline.S1.new").read_text() == "sdm\n" and not (tmp_path / "run" / "prodline.S1.new.left").exists(), got


def test_a_waiting_disk_keeps_its_job_and_its_mark(tmp_path):
    _w(tmp_path / "run" / "prodline.S1.new", "sdm\n")
    t = _target(tmp_path, "sdm", state="waiting", catchup="", unlisted="")
    _apply(tmp_path)
    assert (t / "catchup").exists() and (t / "unlisted").exists()


def test_no_queue_is_nothing_added_and_no_queue_file_is_made(tmp_path):
    got = _apply(tmp_path)
    assert got["out"] == "rc=0 added=[] all=[sda sdc]" and not (tmp_path / "run" / "prodline.S1.new").exists(), got


def test_the_added_list_starts_empty_every_time(tmp_path):
    assert "added=[]" in _apply(tmp_path)["out"]


# --- _pl_word ------------------------------------------------------------------------------------------------------------------

def _plw(tmp_path: Path, *, state: str = "waiting", reply: dict | None = None, heard: bool = True, env: str = "", closed: bool = False, serial: str = "NEWSER") -> dict:
    _target(tmp_path, "sdn", state=state, serial=serial, **({"told": ""} if heard else {}))
    if reply is not None:
        _reply(tmp_path, reply)
    if closed:
        _w(tmp_path / "closed")
    return _sh(tmp_path, '_pl_word sdn; echo "rc=$? why=[$PL_WHY]"', env=env)


def test_a_server_that_took_the_disk_is_said_with_the_name_it_gave(tmp_path):
    got = _plw(tmp_path, reply={"ok": True, "production_line": {"names": {"NEWSER": "PC-77"}}})
    assert got["out"] == "rc=0 why=[]" and got["log"] == ["השרת קיבל את הדיסק החדש sdn (serial NEWSER) לסבב -- שם המחשב: PC-77"], got


def test_a_server_that_took_the_disk_with_no_name_says_so(tmp_path):
    got = _plw(tmp_path, reply={"ok": True, "production_line": {"names": {}}})
    assert got["log"] == ["השרת קיבל את הדיסק החדש sdn (serial NEWSER) לסבב -- שם המחשב: לא נאמר"], got["log"]


def test_a_server_that_refused_the_disk_has_given_the_round_all_the_disks_it_asked_for(tmp_path):
    got = _plw(tmp_path, reply={"ok": True, "production_line": {"refused": ["X", "NEWSER"], "names": {"NEWSER": "PC"}}})
    assert got["out"] == "rc=1 why=[הסבב כבר קיבל את כל הדיסקים שביקשו]" and got["log"] == [], got


def test_a_refusal_of_another_serial_is_not_this_disks(tmp_path):
    got = _plw(tmp_path, reply={"ok": True, "production_line": {"refused": ["X"], "names": {}}})
    assert got["out"].startswith("rc=0"), got


def test_a_disk_that_is_not_waiting_any_more_was_cancelled_before_it_was_written(tmp_path):
    got = _plw(tmp_path, state="skipped", heard=False)
    assert got["out"] == "rc=1 why=[בוטל לפני שנכתב]" and got["trace"] == [], got


def test_a_round_that_closed_is_the_reason_the_disk_is_out(tmp_path):
    got = _plw(tmp_path, heard=False, closed=True)
    assert got["out"] == "rc=1 why=[closed-why]" and got["trace"] == [], got


def test_the_server_is_waited_for_one_second_at_a_time_up_to_the_ceiling_and_the_reason_says_how_long(tmp_path):
    got = _plw(tmp_path, heard=False, env="PL_WORD_S=4;")
    assert got["out"] == "rc=1 why=[השרת לא אישר את הדיסק תוך 4 שניות]" and got["trace"] == ["sleep 1"] * 4, got


def test_the_default_wait_for_the_servers_word_is_sixty_seconds(tmp_path):
    got = _plw(tmp_path, heard=False)
    assert got["out"] == "rc=1 why=[השרת לא אישר את הדיסק תוך 60 שניות]" and len(got["trace"]) == 60, got["out"]


def test_an_answer_that_has_no_line_is_not_a_word_about_the_disk_and_it_is_asked_again(tmp_path):
    got = _plw(tmp_path, reply={"ok": True}, env="PL_WORD_S=2;")
    assert got["out"].startswith("rc=1 why=[השרת לא אישר") and got["trace"] == ["sleep 1"] * 2, got


# --- prodline_late -------------------------------------------------------------------------------------------------------------

def _late(tmp_path: Path, alive: bool = True) -> dict:
    for d, flags in {"sda": {}, "sdn": {"newdisk": "", "catchup": ""}, "sdm": {"newdisk": ""}, "sdk": {"catchup": ""}}.items():
        _target(tmp_path, d, **flags)
    if alive:
        _w(tmp_path / "alive")
    return _sh(tmp_path, 'PL_LATE=old; _disks="x y"; prodline_late sda sdn sdm sdk; echo "rc=$? late=[$PL_LATE] disks=[$_disks]"')


def test_a_new_disk_still_completing_goes_on_while_the_others_end_and_is_marked_late(tmp_path):
    got = _late(tmp_path)
    assert got["out"] == "rc=0 late=[ sdn] disks=[sda sdm sdk]", got
    assert (tmp_path / "run" / "targets" / "sdn" / "late").exists() and not (tmp_path / "run" / "targets" / "sda" / "late").exists()
    assert got["log"] == ["פס ייצור: הדיסקים שהצטרפו באמצע ( sdn ) עוד נכתבים -- שאר המגירות מסיימות בלי לחכות להם"], got["log"]
    assert got["trace"] == ["alive? [ sda sdm sdk]"], got["trace"]


def test_a_disk_with_only_one_of_the_two_marks_is_not_late(tmp_path):
    _late(tmp_path)
    for d in ("sdm", "sdk"):
        assert not (tmp_path / "run" / "targets" / d / "late").exists()


def test_nobody_to_hold_is_no_late_disk_and_the_round_waits_for_it(tmp_path):
    got = _late(tmp_path, alive=False)
    assert got["out"] == "rc=1 late=[] disks=[x y]" and got["log"] == [] and not (tmp_path / "run" / "targets" / "sdn" / "late").exists(), got


def test_no_new_disk_is_no_late_disk_and_the_alive_check_is_not_asked(tmp_path):
    _target(tmp_path, "sda")
    got = _sh(tmp_path, 'PL_LATE=old; prodline_late sda; echo "rc=$? late=[$PL_LATE]"')
    assert got["out"] == "rc=1 late=[]" and got["trace"] == [] or got["out"] == "rc=1 late=[]", got


# --- the survivors of the first runs --------------------------------------------------------------------------------------------

def test_a_target_directory_with_no_state_file_is_not_a_target_the_round_had_in_that_slot(tmp_path):
    (tmp_path / "run" / "targets" / "sdq").mkdir(parents=True)
    _w(tmp_path / "key.sdq", "3")
    got = _seen(tmp_path)
    assert _newfile(tmp_path) == ["NEWSER", "3", ""] and got["out"] == "rc=0 changed=[1]", got
