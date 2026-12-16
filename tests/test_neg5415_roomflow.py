"""#5415 (child of #5169) -- roomflow.sh: the cloning-room round the build machine's GUI opens and drives, run on its own.

Everything that reaches the server or the screen is a stub function, so nothing is sent anywhere and no machine is touched (the power-off, wake and cancel calls only
end in a stubbed `console_post`): `console_post` writes down its three arguments and the body file it was given at that moment, and answers a scripted HTTP code and
exit code, and copies a scripted reply to its output file; `console_say`, `log`, `gui_error`, `gui_get` write into `$T`; `date` answers a fixed second. `json_get` and
`jq` are real, and so is the `awk` of `room_slots_json`. The existing tests reach these functions through the whole bridge (guibridge.sh); here each is asked alone.
"""

from __future__ import annotations

import json
import shlex
import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq")

AGENT = Path(__file__).resolve().parent.parent / "agent"
MAC = "aa:bb:cc:dd:ee:ff"
MAC2 = "11:22:33:44:55:66"

STUBS = r'''
log() { printf '%s\n' "$*" >> "$T/log"; }
console_say() { printf '%s|%s\n' "$1" "$2" >> "$T/say"; }
gui_error() { printf '%s | %s\n' "$1" "$2" >> "$T/gui_error"; return "$(cat "$T/gui_error.rc" 2>/dev/null || echo 0)"; }
date() { echo "${NOW:-1000}"; }
console_post() {
    _n=$(cat "$T/post.n" 2>/dev/null || echo 0); _n=$((_n + 1)); echo "$_n" > "$T/post.n"
    printf '%s|%s|%s\n' "$1" "$2" "$3" >> "$T/posts"
    cp "$2" "$T/post.body.$_n" 2>/dev/null
    [ ! -f "$T/post.reply" ] || cp "$T/post.reply" "$3"
    printf '%s' "$(cat "$T/post.code" 2>/dev/null || echo 200)"
    return "$(cat "$T/post.rc" 2>/dev/null || echo 0)"
}
gui_get() {
    printf '%s|%s\n' "$1" "$2" >> "$T/gets"
    [ "$(cat "$T/gui_get.rc" 2>/dev/null || echo 0)" = 0 ] || return 1
    cp "$T/room.reply" "$2"
}
'''


class Room:
    def __init__(self, tmp_path: Path):
        self.t = tmp_path
        self.run = tmp_path / "run"
        self.run.mkdir(parents=True)
        self.gui = tmp_path / "gui"
        self.gui.mkdir()

    def put(self, name: str, text: str) -> None:
        (self.t / name).write_text(text, encoding="utf-8", newline="\n")

    def sh(self, body: str, extra: str = "") -> tuple[str, int]:
        env = f"T={posix(self.t)!r}; RUN_DIR={posix(self.run)!r}; GUI_DIR={posix(self.gui)!r}; {extra} "
        script = (env + f". {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/gui/roomflow.sh; " + STUBS + body + "; r=$?; printf '\\nrc=%s' $r")
        proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
        out, _, rc = proc.stdout.rpartition("\nrc=")
        return out.rstrip("\n"), int(rc)

    def lines(self, name: str) -> list[str]:
        f = self.t / name
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []

    def posts(self) -> list[str]:
        return self.lines("posts")

    def body(self, n: int = 1) -> str:
        return (self.t / f"post.body.{n}").read_text(encoding="utf-8")


# --- room_open ------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("image", ["", "a b", "a/b", "a$b", "a;b", "a'b", "é", "תמונה", "a\tb"])
def test_a_bad_image_id_is_refused_before_anything_is_written_or_sent(tmp_path, image):
    r = Room(tmp_path)
    assert r.sh(f"room_open {image!r} 3") == ("", 1)
    assert r.lines("log") == ["room round: bad image id"] and r.posts() == [] and not (r.run / "room_open.json").exists()


@pytest.mark.parametrize("count", ["", "x", "1x", "-1", "1.5", " 1", "1 ", "0x1"])
def test_a_drive_count_that_is_not_digits_is_refused_and_named(tmp_path, count):
    r = Room(tmp_path)
    assert r.sh(f"room_open img {count!r}") == ("", 1)
    assert r.lines("log") == [f"room round: not a number of drives: {count}"] and r.posts() == []


@pytest.mark.parametrize("count", ["0", "00", "000"])
def test_zero_drives_is_refused_with_its_own_reason(tmp_path, count):
    r = Room(tmp_path)
    assert r.sh(f"room_open img {count}") == ("", 1)
    assert r.lines("log") == ["room round: at least one drive"] and r.posts() == []


def test_room_open_with_no_arguments_is_refused(tmp_path):
    assert Room(tmp_path).sh("room_open") == ("", 1)


@pytest.mark.parametrize("image", ["a", "Ab_1.2-x", "ZZ", "0", "a.b-c_D9"])
def test_any_letters_digits_dot_dash_and_underscore_make_an_image_id(tmp_path, image):
    r = Room(tmp_path)
    r.put("post.reply", '{"id":"room_ab12"}')
    assert r.sh(f"room_open {image} 1")[1] == 0
    assert r.body() == f'{{"image_id":"{image}","target_drives":1}}'


def test_the_round_is_one_post_of_the_exact_body_to_room_with_the_two_files_of_run_dir(tmp_path):
    r = Room(tmp_path)
    r.put("post.reply", '{"id":"room_ab12"}')
    assert r.sh("room_open img7 12") == ("", 0)
    assert r.posts() == [f"room|{posix(r.run)}/room_open.json|{posix(r.run)}/room_open_resp.json"]
    assert r.body() == '{"image_id":"img7","target_drives":12}'
    assert json.loads((r.run / "room_open.json").read_text(encoding="utf-8")) == {"image_id": "img7", "target_drives": 12}


def test_the_extra_fields_are_added_after_the_count_exactly_as_given(tmp_path):
    r = Room(tmp_path)
    extra = f',"target_slots":[{{"mac":"{MAC}","ports":[1,2]}}],"driver_models":[]'
    assert r.sh("room_open img 2", extra=f"ROOM_OPEN_EXTRA='{extra}'; ")[1] == 0
    assert r.body() == '{"image_id":"img","target_drives":2' + extra + "}"
    json.loads(r.body())


def test_a_round_that_is_opened_says_so_in_the_log_with_the_image_and_the_count(tmp_path):
    r = Room(tmp_path)
    r.put("post.reply", '{"id":"room_ab12"}')
    assert r.sh("room_open img7 12") == ("", 0)
    assert r.lines("log") == ["cloning room round opened from the build machine: img7 x12"]
    assert r.lines("say") == []


@pytest.mark.parametrize("code", ["400", "401", "403", "409", "500", "201", "000", ""])
def test_a_code_that_is_not_200_is_said_and_the_round_is_not_opened(tmp_path, code):
    r = Room(tmp_path)
    r.put("post.code", code)
    r.put("post.reply", '{"id":"room_ab12"}')
    assert r.sh("room_open img 2") == ("", 1)
    assert r.lines("say") == [f"{code}|The round was not opened"]
    assert r.lines("log") == [] and not (r.run / "room.watch").exists()


def test_a_post_that_fails_to_run_is_a_failure_with_nothing_said(tmp_path):
    r = Room(tmp_path)
    r.put("post.rc", "7")
    r.put("post.code", "000")
    assert r.sh("room_open img 2") == ("", 1)
    assert r.lines("say") == [] and r.lines("log") == []


@pytest.mark.parametrize("answer,watch", [
    ('{"id":"room_ab12"}', "room_ab12|1234"),
    ('{"id":"room_A1"}', "room_A1|1234"),
    ('{"id":"room_9"}', "room_9|1234"),
    ('{"id":"room_"}', None),
    ('{"id":"room_a-b"}', None),
    ('{"id":"room_a_b"}', None),
    ('{"id":"room_a b"}', None),
    ('{"id":"ab12"}', None),
    ('{"id":"Room_ab12"}', None),
    ('{"id":"xroom_ab12"}', None),
    ('{"id":""}', None),
    ('{"id":null}', None),
    ('{"id":5}', None),
    ('{}', None),
    ('not json', None),
])
def test_the_round_id_is_watched_only_when_it_is_room_and_letters_and_digits(tmp_path, answer, watch):
    r = Room(tmp_path)
    r.put("post.reply", answer)
    assert r.sh("room_open img 2", extra="NOW=1234; ") == ("", 0), "a round that was opened is opened whatever its id looks like"
    if watch:
        assert (r.run / "room.watch").read_text(encoding="utf-8") == watch + "\n"
        assert r.lines("log") == ["cloning room round opened from the build machine: img x2"]
    else:
        assert not (r.run / "room.watch").exists()
        assert r.lines("log") == ["cloning room round opened from the build machine: img x2", "room round: no round id in the answer -- its end will not be asked"]


# --- room_end_watch ---------------------------------------------------------------------------------------------------------------------------


def _watch(r: Room, text: str = "room_ab12|1000\n") -> None:
    (r.run / "room.watch").write_text(text, encoding="utf-8", newline="\n")


def _isolated() -> str:
    """interrupt_room_watch is asked for the file it was given and nothing else, so the watch is measured alone."""
    return "interrupt_room_watch() { echo \"$1\" >> \"$T/irw\"; }; "


def test_no_watch_file_is_a_non_zero_and_nothing_is_asked(tmp_path):
    r = Room(tmp_path)
    assert r.sh(_isolated() + "room_end_watch") == ("", 1)
    assert r.lines("gets") == []


def test_an_empty_watch_file_is_a_non_zero_too(tmp_path):
    r = Room(tmp_path)
    _watch(r, "")
    assert r.sh(_isolated() + "room_end_watch")[1] == 1


def test_the_kiosk_asks_the_server_for_the_room_into_its_own_file(tmp_path):
    r = Room(tmp_path)
    _watch(r)
    r.put("room.reply", '{"round":{"id":"room_ab12","state":"active"}}')
    r.sh(_isolated() + "room_end_watch")
    assert r.lines("gets") == [f"room|{posix(r.gui)}/room-watch.json"]


def test_an_active_round_renews_the_watch_with_now_and_hands_the_room_to_the_question(tmp_path):
    r = Room(tmp_path)
    _watch(r, "room_ab12|5\n")
    r.put("room.reply", '{"round":{"id":"room_ab12","state":"active"}}')
    assert r.sh(_isolated() + "room_end_watch", extra="NOW=2000; ") == ("", 0)
    assert (r.run / "room.watch").read_text(encoding="utf-8") == "room_ab12|2000\n"
    assert r.lines("irw") == [f"{posix(r.gui)}/room-watch.json"]
    assert not (r.run / "room.ended").exists()


@pytest.mark.parametrize("reply", [
    '{"round":null}',
    '{"round":{"id":"room_other","state":"active"}}',
    '{"round":"room_ab12"}',
    '{"round":[]}',
    '{"round":{"state":"active"}}',
    '{"round":{"id":null,"state":"active"}}',
])
def test_a_round_that_is_no_longer_the_one_watched_is_ended_and_the_watch_becomes_the_ended_mark(tmp_path, reply):
    r = Room(tmp_path)
    _watch(r, "room_ab12|5\n")
    r.put("room.reply", reply)
    assert r.sh(_isolated() + "room_end_watch") == ("", 0)
    assert not (r.run / "room.watch").exists()
    assert (r.run / "room.ended").read_text(encoding="utf-8") == "room_ab12|5\n"
    assert r.lines("irw") == []


@pytest.mark.parametrize("state", ["failed", "closing", "finished", "cancelled", "ACTIVE", ""])
def test_a_round_in_any_other_state_drops_the_watch_and_asks_nothing(tmp_path, state):
    r = Room(tmp_path)
    _watch(r)
    r.put("room.reply", json.dumps({"round": {"id": "room_ab12", "state": state}}))
    assert r.sh(_isolated() + "room_end_watch") == ("", 0)
    assert not (r.run / "room.watch").exists() and not (r.run / "room.ended").exists()
    assert r.lines("irw") == []


def test_a_round_with_no_state_is_unknown_and_drops_the_watch(tmp_path):
    r = Room(tmp_path)
    _watch(r)
    r.put("room.reply", '{"round":{"id":"room_ab12"}}')
    assert r.sh(_isolated() + "room_end_watch") == ("", 0)
    assert not (r.run / "room.watch").exists() and not (r.run / "room.ended").exists()


@pytest.mark.parametrize("reply", ['{"x":1}', "[]", '"room"', "5", "null", "not json", "{}"])
def test_a_reply_that_is_not_a_room_is_no_answer_and_the_watch_stays_while_it_is_young(tmp_path, reply):
    r = Room(tmp_path)
    _watch(r, "room_ab12|1000\n")
    r.put("room.reply", reply)
    assert r.sh(_isolated() + "room_end_watch", extra="NOW=1599; ") == ("", 1)
    assert (r.run / "room.watch").read_text(encoding="utf-8") == "room_ab12|1000\n"
    assert r.lines("log") == [] and not (r.run / "room.ended").exists()


def test_a_room_that_could_not_be_read_keeps_the_watch_until_the_time_is_up(tmp_path):
    r = Room(tmp_path)
    _watch(r, "room_ab12|1000\n")
    r.put("gui_get.rc", "1")
    assert r.sh(_isolated() + "room_end_watch", extra="NOW=1599; ") == ("", 1)
    assert (r.run / "room.watch").is_file() and r.lines("log") == []


@pytest.mark.parametrize("now,dropped", [(1599, False), (1600, True), (1601, True), (99999, True)])
def test_the_watch_is_dropped_aloud_when_the_server_has_not_confirmed_it_for_ten_minutes(tmp_path, now, dropped):
    r = Room(tmp_path)
    _watch(r, "room_ab12|1000\n")
    r.put("gui_get.rc", "1")
    assert r.sh(_isolated() + "room_end_watch", extra=f"NOW={now}; ")[1] == 1
    assert (not (r.run / "room.watch").exists()) is dropped
    assert r.lines("log") == (["room round room_ab12: not confirmed for 600s -- no longer watched (the idle power-off counts again)"] if dropped else [])


def test_the_time_limit_is_room_watch_max_s_when_it_is_set(tmp_path):
    r = Room(tmp_path)
    _watch(r, "room_ab12|1000\n")
    r.put("gui_get.rc", "1")
    assert r.sh(_isolated() + "room_end_watch", extra="NOW=1059; ROOM_WATCH_MAX_S=60; ")[1] == 1 and (r.run / "room.watch").exists()
    assert r.sh(_isolated() + "room_end_watch", extra="NOW=1060; ROOM_WATCH_MAX_S=60; ")[1] == 1 and not (r.run / "room.watch").exists()
    assert r.lines("log") == ["room round room_ab12: not confirmed for 60s -- no longer watched (the idle power-off counts again)"]


@pytest.mark.parametrize("seen", ["", "x", "10x", "-5", "1.5"])
def test_a_watch_with_no_readable_time_counts_from_zero_and_is_dropped_at_once(tmp_path, seen):
    r = Room(tmp_path)
    _watch(r, f"room_ab12|{seen}\n")
    r.put("gui_get.rc", "1")
    assert r.sh(_isolated() + "room_end_watch", extra="NOW=700; ")[1] == 1
    assert not (r.run / "room.watch").exists()
    assert r.lines("log") == ["room round room_ab12: not confirmed for 600s -- no longer watched (the idle power-off counts again)"]


@pytest.mark.parametrize("seen", ["", "x", "10x", "-5", "1.5"])
def test_a_watch_with_no_readable_time_is_dropped_exactly_at_the_limit_and_not_a_second_before(tmp_path, seen):
    for now, dropped in ((599, False), (600, True)):
        r = Room(tmp_path / str(now))
        _watch(r, f"room_ab12|{seen}\n")
        r.put("gui_get.rc", "1")
        assert r.sh(_isolated() + "room_end_watch", extra=f"NOW={now}; ")[1] == 1
        assert (not (r.run / "room.watch").exists()) is dropped


def test_a_watch_file_without_a_newline_is_read_but_not_taken_as_a_good_one(tmp_path):
    r = Room(tmp_path)
    _watch(r, "room_ab12|1000")
    r.put("room.reply", '{"round":{"id":"room_ab12","state":"active"}}')
    assert r.sh(_isolated() + "room_end_watch", extra="NOW=1100; ")[1] == 1, "read -r fails on an unterminated line"


# --- room_slots_json --------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("value,expected", [
    (f"{MAC}@1", [{"mac": MAC, "ports": [1]}]),
    (f"{MAC}@1,2,10", [{"mac": MAC, "ports": [1, 2, 10]}]),
    (f"{MAC}@3/{MAC2}@4,5", [{"mac": MAC, "ports": [3]}, {"mac": MAC2, "ports": [4, 5]}]),
    (f"{MAC}@0", [{"mac": MAC, "ports": [0]}]),
    ("a@1", [{"mac": "a", "ports": [1]}]),
    (f"{MAC}@1/{MAC2}@2/{MAC}@3", [{"mac": MAC, "ports": [1]}, {"mac": MAC2, "ports": [2]}, {"mac": MAC, "ports": [3]}]),
])
def test_the_selection_becomes_the_target_slots_array(tmp_path, value, expected):
    out, rc = Room(tmp_path).sh(f"room_slots_json {value!r}")
    assert rc == 0 and json.loads(out) == expected
    assert out == json.dumps(expected, separators=(",", ":")), "no spaces and no line breaks: it is pasted into a JSON body"


@pytest.mark.parametrize("value", [
    "", "A", f"{MAC.upper()}@1", f"{MAC} @1", f"{MAC}@1;", f"{MAC}@x", f"{MAC}@", f"{MAC}", "@1", f"{MAC}@1,", f"{MAC}@,1", f"{MAC}@1,,2", f"{MAC}@1@2",
    f"{MAC}@-1", f"{MAC}@1.5", "/", f"/{MAC}@1", f"{MAC}@1//{MAC2}@2", f"{MAC}@1/@2", f"{MAC}@1/{MAC2}", "@", ",", "g@1", f'{MAC}@1"',
])
def test_a_selection_that_is_not_read_whole_is_refused_and_so_nothing_is_posted(tmp_path, value):
    assert Room(tmp_path).sh(f"room_slots_json {value!r} > /dev/null")[1] == 1


@pytest.mark.parametrize("value", ["/", f"/{MAC}@1", "@", ",", f"{MAC}@x", "@1", f"{MAC}@"])
def test_a_selection_whose_first_record_is_refused_prints_nothing_at_all(tmp_path, value):
    assert Room(tmp_path).sh(f"room_slots_json {value!r}") == ("", 1)


def test_a_selection_that_is_refused_prints_no_complete_array_for_the_caller_to_use(tmp_path):
    out, rc = Room(tmp_path).sh(f"room_slots_json {f'{MAC}@x'!r}")
    assert rc == 1
    with pytest.raises(json.JSONDecodeError):
        json.loads(out or "{")


# --- room_drivers_json ------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("value,expected", [
    (f"{MAC}|1|Intel|Z690", [{"mac": MAC, "port": 1, "vendor": "Intel", "model": "Z690"}]),
    (f"{MAC}|12|Dell Inc.|OptiPlex 7090", [{"mac": MAC, "port": 12, "vendor": "Dell Inc.", "model": "OptiPlex 7090"}]),
    (f"{MAC}|9|HP|A|{MAC2}|10|Lenovo|B", [{"mac": MAC, "port": 9, "vendor": "HP", "model": "A"}, {"mac": MAC2, "port": 10, "vendor": "Lenovo", "model": "B"}]),
    (f"{MAC}|99|ח|ט", [{"mac": MAC, "port": 99, "vendor": "ח", "model": "ט"}]),
])
def test_the_driver_selection_becomes_the_driver_models_array_in_the_documented_key_order(tmp_path, value, expected):
    out, rc = Room(tmp_path).sh(f"room_drivers_json {value!r}")
    assert rc == 0 and json.loads(out) == expected
    assert out == json.dumps(expected, separators=(",", ":"), ensure_ascii=False)


@pytest.mark.parametrize("value", [
    "", "a", f"{MAC}|1|Intel", f"{MAC}|1|Intel|Z690|x", f"{MAC}|1|Intel|Z690|{MAC2}|2|X",
    f"{MAC.upper()}|1|Intel|Z690", "0g:bb:cc:dd:ee:ff|1|Intel|Z690", "aa:bb:cc:dd:ee:fg|1|Intel|Z690", "aa:bb:cc:dd:ee|1|Intel|Z690", "aa:bb:cc:dd:ee:ff:00|1|Intel|Z690", "aa-bb-cc-dd-ee-ff|1|Intel|Z690", f"{MAC}x|1|Intel|Z690",
    f"x{MAC}|1|Intel|Z690", f"{MAC}|0|Intel|Z690", f"{MAC}|100|Intel|Z690", f"{MAC}|01|Intel|Z690", f"{MAC}|x|Intel|Z690", f"{MAC}||Intel|Z690", f"{MAC}|-1|Intel|Z690",
    f"{MAC}|1||Z690", f"{MAC}|1|Intel|", f"{MAC}|1||", "|||", f"{MAC}|1|Intel|Z690|{MAC2}|0|HP|A", f"{MAC}|1|Intel|Z690|bad|1|HP|A",
])
def test_a_driver_selection_that_is_not_whole_is_refused_and_prints_nothing(tmp_path, value):
    assert Room(tmp_path).sh(f"room_drivers_json {value!r} 2>/dev/null") == ("", 5)


# --- room_open_extra --------------------------------------------------------------------------------------------------------------------------


SLOTS = f"{MAC}@1,2"
SLOTS_JSON = f'[{{"mac":"{MAC}","ports":[1,2]}}]'
DRV = f"{MAC}|1|Intel|Z690"
DRV_JSON = f'[{{"mac":"{MAC}","port":1,"vendor":"Intel","model":"Z690"}}]'


@pytest.mark.parametrize("slots,drivers,expected", [
    ("", "", ""),
    (SLOTS, "", f',"target_slots":{SLOTS_JSON}'),
    (SLOTS, DRV, f',"target_slots":{SLOTS_JSON},"driver_models":{DRV_JSON}'),
])
def test_the_extra_is_empty_or_target_slots_or_both_in_that_order(tmp_path, slots, drivers, expected):
    assert Room(tmp_path).sh(f"room_open_extra {slots!r} {drivers!r}") == (expected, 0)


@pytest.mark.parametrize("slots,drivers", [
    ("", DRV),                               # drivers go only on a selection
    (f"{MAC}@x", ""),
    (f"{MAC}@x", DRV),
    (SLOTS, "bad"),
    (SLOTS, f"{MAC}|0|Intel|Z690"),
])
def test_a_selection_or_drivers_that_are_not_read_whole_refuse_the_extra_and_print_nothing(tmp_path, slots, drivers):
    assert Room(tmp_path).sh(f"room_open_extra {slots!r} {drivers!r} 2>/dev/null") == ("", 1)


def test_the_extra_with_no_arguments_is_empty(tmp_path):
    assert Room(tmp_path).sh("room_open_extra") == ("", 0)


# --- room_action ------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("picked", ["", "AA:BB", "zz", "a b", "aa:bb;", "aa:bb\n", "ä", "aa:bb/cc"])
def test_a_wake_with_no_valid_pick_is_refused_and_never_means_the_whole_room(tmp_path, picked):
    r = Room(tmp_path)
    assert r.sh(f"room_action wake {picked!r}") == ("", 1)
    assert r.lines("log") == ["room wake: no valid cloner picked"] and r.posts() == [] and not (r.run / "room_empty.json").exists()


def test_a_wake_with_no_pick_argument_at_all_is_refused_too(tmp_path):
    r = Room(tmp_path)
    assert r.sh("room_action wake") == ("", 1) and r.posts() == []


def test_an_accepted_action_is_logged_through_log_and_not_swallowed(tmp_path):
    r = Room(tmp_path)
    assert r.sh("log() { echo \"LOG:$*\"; }; room_action start") == ("LOG:cloning room: start accepted", 0)


def test_a_wake_posts_the_picked_macs_as_a_list_and_logs_the_counts(tmp_path):
    r = Room(tmp_path)
    r.put("post.reply", '{"sent":3,"failed":1}')
    assert r.sh(f"room_action wake {f'{MAC},{MAC2}'!r}") == ("", 0)
    assert r.posts() == [f"room/wake|{posix(r.run)}/room_empty.json|{posix(r.run)}/room_action.json"]
    assert json.loads(r.body()) == {"macs": [MAC, MAC2]}
    assert r.lines("log") == ["cloning room: wake accepted", "Wake-on-LAN sent: 3 machines, 1 failed"]


@pytest.mark.parametrize("reply,said", [
    ('{"sent":0,"failed":2}', "Wake-on-LAN sent: 0 machines, 2 failed"),
    ('{"sent":5}', "Wake-on-LAN sent: 5 machines, null failed"),
    ('{}', "Wake-on-LAN sent: null machines, null failed"),
    ('not json', "Wake-on-LAN sent: null machines, null failed"),
])
def test_the_wake_counts_are_the_servers_and_a_missing_one_is_said_as_null_not_as_zero(tmp_path, reply, said):
    r = Room(tmp_path)
    r.put("post.reply", reply)
    assert r.sh(f"room_action wake {MAC}")[1] == 0
    assert r.lines("log")[-1] == said


def test_start_posts_an_empty_object_and_logs_nothing_more_than_the_accept(tmp_path):
    r = Room(tmp_path)
    r.put("post.reply", '{"sent":3,"failed":1}')
    assert r.sh("room_action start") == ("", 0)
    assert r.posts() == [f"room/start|{posix(r.run)}/room_empty.json|{posix(r.run)}/room_action.json"]
    assert r.body() == "{}\n"
    assert r.lines("log") == ["cloning room: start accepted"]


@pytest.mark.parametrize("action,args", [("start", ""), ("wake", MAC)])
@pytest.mark.parametrize("code", ["400", "401", "403", "409", "500", "201", "000", ""])
def test_a_code_that_is_not_200_is_said_with_the_action_and_nothing_is_accepted(tmp_path, action, args, code):
    r = Room(tmp_path)
    r.put("post.code", code)
    assert r.sh(f"room_action {action} {args!r}") == ("", 1)
    assert r.lines("say") == [f"{code}|The room did not accept '{action}'"] and r.lines("log") == []


@pytest.mark.parametrize("action,args", [("start", ""), ("wake", MAC)])
def test_a_post_that_fails_to_run_is_a_failure_and_nothing_is_said(tmp_path, action, args):
    r = Room(tmp_path)
    r.put("post.rc", "9")
    assert r.sh(f"room_action {action} {args!r}") == ("", 1)
    assert r.lines("say") == [] and r.lines("log") == []


# --- room_poweroff / room_poweroff_all --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("mac", ["", "AA:BB", "zz", "a b", "aa:bb;", "aa:bb/cc", "ä"])
def test_a_bad_mac_is_refused_before_anything_is_written(tmp_path, mac):
    r = Room(tmp_path)
    assert r.sh(f"room_poweroff {mac!r} 'name' ''") == ("", 1)
    assert r.posts() == [] and not (r.run / "room_poweroff.json").exists()


@pytest.mark.parametrize("flag", ["0", "2", "true", "false", "11", " ", "x"])
def test_a_local_copy_flag_that_is_not_empty_or_one_is_refused(tmp_path, flag):
    r = Room(tmp_path)
    assert r.sh(f"room_poweroff {MAC} 'name' {flag!r}") == ("", 1)
    assert r.posts() == [] and not (r.run / "room_poweroff.json").exists()
    assert r.sh(f"room_poweroff_all 'name' {flag!r}") == ("", 1) and r.posts() == []


@pytest.mark.parametrize("flag,expected", [("", False), ("1", True)])
@pytest.mark.parametrize("name", ["LAB-3", 'q"uote', "back\\slash", "משכפל 3", "a b", ""])
def test_the_poweroff_body_carries_the_confirmed_name_and_the_local_copy_flag(tmp_path, name, flag, expected):
    r = Room(tmp_path)
    assert r.sh(f"room_poweroff {MAC} {shlex.quote(name)} {flag!r}") == ("", 0)
    assert r.posts() == [f"room/missing/{MAC}/poweroff|{posix(r.run)}/room_poweroff.json|{posix(r.run)}/room_action.json"]
    assert json.loads(r.body()) == {"confirm_name": name, "confirm_local_copy": expected}
    assert r.lines("log") == [f"cloning room: power-off requested for the missing cloner {MAC}"]


@pytest.mark.parametrize("flag,expected", [("", False), ("1", True)])
@pytest.mark.parametrize("name", ["LAB-3", 'q"uote', "משכפל 3", ""])
def test_the_poweroff_of_the_whole_room_posts_the_same_body_to_the_room_path_and_logs_nothing(tmp_path, name, flag, expected):
    r = Room(tmp_path)
    assert r.sh(f"room_poweroff_all {name!r} {flag!r}") == ("", 0)
    assert r.posts() == [f"room/poweroff|{posix(r.run)}/room_poweroff.json|{posix(r.run)}/room_action.json"]
    assert json.loads(r.body()) == {"confirm_name": name, "confirm_local_copy": expected}
    assert r.lines("log") == [] and r.lines("say") == []


@pytest.mark.parametrize("code", ["400", "401", "403", "409", "500", "201", "000", ""])
def test_a_poweroff_that_is_not_200_is_said_and_refused(tmp_path, code):
    r = Room(tmp_path)
    r.put("post.code", code)
    assert r.sh(f"room_poweroff {MAC} n 1") == ("", 1)
    assert r.lines("say") == [f"{code}|The machine was not asked to power off"] and r.lines("log") == []
    r2 = Room(tmp_path / "b")
    r2.put("post.code", code)
    assert r2.sh("room_poweroff_all n 1") == ("", 1)
    assert r2.lines("say") == [f"{code}|The room was not asked to power off"]


def test_a_poweroff_post_that_fails_to_run_is_a_failure_with_nothing_said(tmp_path):
    r = Room(tmp_path)
    r.put("post.rc", "3")
    assert r.sh(f"room_poweroff {MAC} n 1") == ("", 1) and r.sh("room_poweroff_all n 1") == ("", 1)
    assert r.lines("say") == [] and r.lines("log") == []


# --- room_drawer_cancel -----------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("dev", ["", "SDA", "sd-a", "sd_a", "a b", "sda;", "../x", "a/b", "ä", "sda\n"])
def test_a_drawer_that_is_not_a_kernel_name_is_refused_and_nothing_is_written(tmp_path, dev):
    r = Room(tmp_path)
    assert r.sh(f"room_drawer_cancel {MAC} {dev!r}") == ("", 1)
    assert r.posts() == [] and not (r.run / "gui-action.json").exists() and r.lines("gui_error") == []


@pytest.mark.parametrize("dev", ["sda", "nvme0n1", "a", "sdz9", "0"])
def test_a_cancel_posts_the_mac_and_the_drawer_to_room_drawer_cancel_and_logs_it(tmp_path, dev):
    r = Room(tmp_path)
    assert r.sh(f"room_drawer_cancel {MAC} {dev}") == ("", 0)
    assert r.posts() == [f"room/drawer/cancel|{posix(r.run)}/gui-action.json|{posix(r.run)}/gui-result.json"]
    assert json.loads(r.body()) == {"mac": MAC, "dev": dev}
    assert r.lines("log") == [f"drawer cancel asked from the GUI: {MAC} {dev}"] and r.lines("gui_error") == []


@pytest.mark.parametrize("reply,why", [
    ('{"detail":"הכונן כבר סיים"}', "הכונן כבר סיים"),
    ('{"detail":"x y"}', "x y"),
    ('{"detail":""}', ""),
    ('{"detail":null}', ""),
    ('{}', ""),
    ('not json', ""),
    ('[]', ""),
])
@pytest.mark.parametrize("code", ["409", "403", "500", "201"])
def test_a_refused_cancel_shows_the_servers_words_or_says_the_reason_is_unknown_with_the_code(tmp_path, code, reply, why):
    r = Room(tmp_path)
    r.put("post.code", code)
    r.put("post.reply", reply)
    assert r.sh(f"room_drawer_cancel {MAC} sda") == ("", 0)
    shown = why or "סיבה לא ידועה"
    assert r.lines("gui_error") == [f"הביטול נדחה: {shown} (http {code}) | drawer cancel refused (http {code})"]
    assert r.lines("log") == []


def test_a_refused_cancel_with_no_reply_file_says_the_reason_is_unknown(tmp_path):
    r = Room(tmp_path)
    r.put("post.code", "409")
    assert r.sh(f"room_drawer_cancel {MAC} sda")[1] == 0
    assert r.lines("gui_error") == ["הביטול נדחה: סיבה לא ידועה (http 409) | drawer cancel refused (http 409)"]


def test_a_refused_cancel_returns_what_gui_error_returns(tmp_path):
    r = Room(tmp_path)
    r.put("post.code", "409")
    r.put("gui_error.rc", "4")
    assert r.sh(f"room_drawer_cancel {MAC} sda") == ("", 4)


def test_a_cancel_post_that_fails_to_run_is_a_failure_and_shows_nothing(tmp_path):
    r = Room(tmp_path)
    r.put("post.rc", "5")
    assert r.sh(f"room_drawer_cancel {MAC} sda") == ("", 1)
    assert r.lines("gui_error") == [] and r.lines("log") == []


# --- interrupt_rows ---------------------------------------------------------------------------------------------------------------------------


def _rows(r: Room, doc, path: str = ".") -> tuple[str, int]:
    r.put("rows.json", doc if isinstance(doc, str) else json.dumps(doc))
    return r.sh(f"interrupt_rows {posix(r.t)}/rows.json {path!r} 2>/dev/null")


def test_a_disk_row_is_the_port_now_and_the_port_when_written(tmp_path):
    r = Room(tmp_path)
    assert _rows(r, [{"port": 3, "was_port": 5}, {"port": 1, "was_port": 1}]) == ("3|5\n1|1", 0)


@pytest.mark.parametrize("port,now", [(1, 1), (99, 99), (50, 50), (0, 0), (100, 0), (-1, 0), (1.5, 1.5), (None, 0), ("3", 0), (True, 0), ([1], 0)])
def test_a_port_now_outside_one_to_ninety_nine_or_not_a_number_is_zero_not_connected(tmp_path, port, now):
    r = Room(tmp_path)
    out, rc = _rows(r, [{"port": port, "was_port": 2}])
    assert (out, rc) == (f"{now}|2", 0)


def test_a_missing_port_is_zero(tmp_path):
    assert _rows(Room(tmp_path), [{"was_port": 7}]) == ("0|7", 0)


@pytest.mark.parametrize("was", [0, 100, -1, None, "3", True, [1], {}, 101])
def test_a_was_port_outside_one_to_ninety_nine_or_not_a_number_makes_the_list_unusable(tmp_path, was):
    assert _rows(Room(tmp_path), [{"port": 1, "was_port": was}])[1] != 0


@pytest.mark.parametrize("was", [1, 99, 98])
def test_the_edges_of_was_port_are_inclusive(tmp_path, was):
    assert _rows(Room(tmp_path), [{"port": 1, "was_port": was}]) == (f"1|{was}", 0)


def test_a_missing_was_port_makes_the_list_unusable(tmp_path):
    assert _rows(Room(tmp_path), [{"port": 1}])[1] != 0


@pytest.mark.parametrize("count,ok", [(0, False), (1, True), (2, True), (15, True), (16, True), (17, False), (40, False)])
def test_a_list_of_one_to_sixteen_disks_is_usable(tmp_path, count, ok):
    out, rc = _rows(Room(tmp_path), [{"port": i % 90 + 1, "was_port": i % 90 + 1} for i in range(count)])
    assert rc == (0 if ok else 5), "an error of the filter itself (5), not an empty answer (4)"
    if ok:
        assert len(out.splitlines()) == count


@pytest.mark.parametrize("doc", ["{}", "5", '"x"', "null", "true", "not json", ""])
def test_a_list_that_is_not_an_array_is_unusable(tmp_path, doc):
    assert _rows(Room(tmp_path), doc)[1] != 0


def test_the_path_picks_the_disks_array_out_of_a_bigger_document(tmp_path):
    doc = {"round": {"machines": [{"disks": [{"port": 1, "was_port": 2}]}, {"disks": [{"port": 3, "was_port": 4}]}]}}
    assert _rows(Room(tmp_path), doc, "[.round.machines[].disks[]]") == ("1|2\n3|4", 0)
    assert _rows(Room(tmp_path / "b"), doc, ".round.machines[0].disks") == ("1|2", 0)
    assert _rows(Room(tmp_path / "c"), doc, ".round.nothing")[1] != 0


def test_a_file_that_is_not_there_is_unusable(tmp_path):
    assert Room(tmp_path).sh(f"interrupt_rows {posix(tmp_path)}/nothing.json . 2>/dev/null")[1] != 0


# --- interrupt_room_watch ---------------------------------------------------------------------------------------------------------------------


def _question(*machines, answer=None, extra: dict | None = None) -> dict:
    return {"round": {"interrupt": {"answer": answer, "machines": list(machines), **(extra or {})}}}


M1 = {"mac": MAC, "disks": [{"port": 1, "was_port": 2}, {"port": 0, "was_port": 3}]}
M2 = {"mac": MAC2, "disks": [{"port": 4, "was_port": 4}]}


def _irw(r: Room, doc) -> tuple[str, int]:
    r.put("irw.json", doc if isinstance(doc, str) else json.dumps(doc))
    return r.sh(f"interrupt_room_watch {posix(r.t)}/irw.json")


def test_an_open_question_becomes_the_interrupt_file_with_the_macs_first_and_then_the_rows(tmp_path):
    r = Room(tmp_path)
    assert _irw(r, _question(M1, M2)) == ("", 0)
    assert (r.run / "room.interrupt").read_text(encoding="utf-8") == f'["{MAC}","{MAC2}"]\n1|2\n0|3\n4|4\n'
    assert not (r.run / "room.interrupt.next").exists() and not (r.run / "interrupt.gone").exists()


def test_a_question_without_an_answer_key_is_open(tmp_path):
    r = Room(tmp_path)
    doc = {"round": {"interrupt": {"machines": [M2]}}}
    assert _irw(r, doc) == ("", 0)
    assert (r.run / "room.interrupt").read_text(encoding="utf-8") == f'["{MAC2}"]\n4|4\n'


@pytest.mark.parametrize("answer", ["yes", "no", "", 0, False, {}, []])
def test_a_question_that_has_an_answer_is_not_open_whatever_the_answer_is(tmp_path, answer):
    r = Room(tmp_path)
    assert _irw(r, _question(M1, answer=answer)) == ("", 0)
    assert not (r.run / "room.interrupt").exists() and not (r.run / "interrupt.gone").exists()


@pytest.mark.parametrize("doc", [
    {"round": {}}, {"round": None}, {"round": {"interrupt": None}}, {"round": {"interrupt": []}}, {"round": {"interrupt": "x"}}, {}, [],
    {"round": {"interrupt": {"answer": None}}},
    {"round": {"interrupt": {"answer": None, "machines": []}}},
    {"round": {"interrupt": {"answer": None, "machines": [{"mac": MAC, "disks": []}]}}},
    {"round": {"interrupt": {"answer": None, "machines": [{"mac": MAC, "disks": [{"port": 1, "was_port": 0}]}]}}},
    "not json", "",
])
def test_no_open_question_or_rows_that_are_not_whole_leave_no_interrupt_file_and_no_gone_mark_when_none_was_up(tmp_path, doc):
    r = Room(tmp_path)
    assert _irw(r, doc) == ("", 0)
    assert not (r.run / "room.interrupt").exists() and not (r.run / "room.interrupt.next").exists() and not (r.run / "interrupt.gone").exists()


@pytest.mark.parametrize("doc", [
    _question(M1, answer="yes"), {"round": None}, {}, "not json",
    _question({"mac": MAC, "disks": [{"port": 1, "was_port": 0}]}),
])
def test_a_question_that_was_up_and_is_not_any_more_is_removed_and_the_gone_mark_is_made(tmp_path, doc):
    r = Room(tmp_path)
    (r.run / "room.interrupt").write_text("old\n", encoding="utf-8")
    assert _irw(r, doc) == ("", 0)
    assert not (r.run / "room.interrupt").exists() and not (r.run / "room.interrupt.next").exists()
    assert (r.run / "interrupt.gone").is_file() and (r.run / "interrupt.gone").stat().st_size == 0


def test_a_question_that_is_still_up_replaces_the_old_file_and_makes_no_gone_mark(tmp_path):
    r = Room(tmp_path)
    (r.run / "room.interrupt").write_text("old\n", encoding="utf-8")
    assert _irw(r, _question(M2)) == ("", 0)
    assert (r.run / "room.interrupt").read_text(encoding="utf-8") == f'["{MAC2}"]\n4|4\n'
    assert not (r.run / "interrupt.gone").exists()


def test_a_half_written_next_file_of_an_earlier_call_does_not_survive_a_refusal(tmp_path):
    r = Room(tmp_path)
    (r.run / "room.interrupt.next").write_text("half", encoding="utf-8")
    assert _irw(r, {"round": None}) == ("", 0)
    assert not (r.run / "room.interrupt.next").exists()
