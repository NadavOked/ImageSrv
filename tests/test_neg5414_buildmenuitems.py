"""#5414 (child of #5169) -- buildmenuitems.sh: the gates of the build machine's menu (the class card, the toolbox), on their own.

`class_deploy_on` and `tools_on` read the hello (`$RESP`, else `$RUN_DIR/response.json`) and fall back to `$GUI_DIR/station.json` for the edition flag only;
`tools_on` on the USB stick (`IMAGESRV_MODE=usbclone`) asks `tools_usb_on`, which asks `tools_list` once per process; `tools_menu_record` prints the record.
Each gate is asked the exact exit code on files written here, and only `tools_list` is a stub. Exit codes are the answer: 0 on, 1 off.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq")

AGENT = Path(__file__).resolve().parent.parent / "agent"
LIBS = f". {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/gui/buildmenuitems.sh; "


def _room(tmp_path: Path, hello, station=None, *, resp: bool = False) -> str:
    """The env of one room: the hello in $RUN_DIR/response.json (or in $RESP), station.json in $GUI_DIR when given."""
    run, gui = tmp_path / "run", tmp_path / "gui"
    run.mkdir(parents=True, exist_ok=True)
    gui.mkdir(parents=True, exist_ok=True)
    env = f"RUN_DIR={posix(run)!r}; "
    if hello is not None:
        target = tmp_path / "elsewhere.json" if resp else run / "response.json"
        target.write_text(hello if isinstance(hello, str) else json.dumps(hello), encoding="utf-8", newline="\n")
        if resp:
            env += f"RESP={posix(target)!r}; "
    if station is not None:
        (gui / "station.json").write_text(station if isinstance(station, str) else json.dumps(station), encoding="utf-8", newline="\n")
        env += f"GUI_DIR={posix(gui)!r}; "
    return env


def _call(env: str, body: str) -> tuple[str, int]:
    proc = subprocess.run([BASH, "-c", env + LIBS + body + "; r=$?; printf '\\nrc=%s' $r"], capture_output=True, text=True, encoding="utf-8",
                          stdin=subprocess.DEVNULL, timeout=60, check=False)
    out, _, rc = proc.stdout.rpartition("\nrc=")
    return out.rstrip("\n"), int(rc)


# --- class_deploy_on ----------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("hello,station,expected", [
    ({"classrooms": True, "class_deploy_enabled": True}, None, 0),
    ({"classrooms": True, "class_deploy_enabled": False}, None, 1),
    ({"classrooms": True}, None, 1),
    ({"classrooms": False, "class_deploy_enabled": True}, None, 1),
    ({"class_deploy_enabled": True}, None, 1),
    ({"classrooms": "yes", "class_deploy_enabled": True}, None, 1),
    ({"classrooms": True, "class_deploy_enabled": "yes"}, None, 1),
    ({"classrooms": 1, "class_deploy_enabled": 1}, None, 1),
    ({}, None, 1),
    # the station's own word is the edition flag when the hello does not say true; the switch itself is read from the hello only
    ({"class_deploy_enabled": True}, {"classrooms": True}, 0),
    ({"classrooms": False, "class_deploy_enabled": True}, {"classrooms": True}, 0),
    ({"classrooms": True, "class_deploy_enabled": True}, {"classrooms": False}, 0),
    ({"class_deploy_enabled": True}, {"classrooms": False}, 1),
    ({"classrooms": False}, {"classrooms": True}, 1),
    ({"classrooms": True, "class_deploy_enabled": False}, {"classrooms": True}, 1),
    ({"class_deploy_enabled": True}, {}, 1),
    ({"class_deploy_enabled": True}, "not json", 1),
    ("not json", {"classrooms": True}, 1),
    (None, {"classrooms": True}, 1),
    (None, None, 1),
])
def test_the_class_card_is_on_only_when_the_edition_flag_and_the_operator_switch_both_say_true(tmp_path, hello, station, expected):
    assert _call(_room(tmp_path, hello, station), "class_deploy_on") == ("", expected)


def test_resp_is_the_hello_and_run_dir_response_json_is_not_read_when_it_is_set(tmp_path):
    env = _room(tmp_path, {"classrooms": True, "class_deploy_enabled": True}, resp=True)
    (tmp_path / "run" / "response.json").write_text(json.dumps({"classrooms": False}), encoding="utf-8")
    assert _call(env, "class_deploy_on")[1] == 0, "the switch is read from the same file as the flag: RESP"
    assert _call(env.replace("RESP=", "XRESP="), "class_deploy_on")[1] == 1, "without RESP the run dir's own hello speaks"


def test_the_station_fallback_needs_gui_dir_set_and_the_file_there(tmp_path):
    env = _room(tmp_path, {"class_deploy_enabled": True}, {"classrooms": True})
    assert _call(env, "class_deploy_on")[1] == 0
    assert _call(env.replace("GUI_DIR=", "XGUI_DIR="), "class_deploy_on")[1] == 1, "no GUI_DIR: the fallback is not looked for"
    assert _call(env + "GUI_DIR=; ", "class_deploy_on")[1] == 1, "an empty GUI_DIR is not set"
    (tmp_path / "gui" / "station.json").unlink()
    assert _call(env, "class_deploy_on")[1] == 1, "no station.json"


# --- tools_on ---------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("hello,station,expected", [
    ({"tools": True}, None, 0),
    ({"tools": False}, None, 1),
    ({"tools": "true"}, None, 0),
    ({"tools": "yes"}, None, 1),
    ({"tools": 1}, None, 1),
    ({}, None, 1),
    ({"classrooms": True}, None, 1),
    ({"tools": False}, {"tools": True}, 0),
    ({}, {"tools": True}, 0),
    ({"tools": True}, {"tools": False}, 0),
    ({}, {"tools": False}, 1),
    ({}, {"classrooms": True}, 1),
    ({}, "not json", 1),
    ("not json", {"tools": True}, 0),
    (None, {"tools": True}, 0),
    (None, None, 1),
])
def test_the_toolbox_is_on_when_the_hello_or_else_the_station_says_true(tmp_path, hello, station, expected):
    assert _call(_room(tmp_path, hello, station), "tools_on") == ("", expected)


def test_tools_reads_the_tools_key_and_not_the_class_ones(tmp_path):
    assert _call(_room(tmp_path, {"classrooms": True, "class_deploy_enabled": True, "tools": False}), "tools_on")[1] == 1
    assert _call(_room(tmp_path / "b", {"tools": True}), "class_deploy_on")[1] == 1


def test_resp_and_the_station_fallback_work_for_tools_as_for_the_class_card(tmp_path):
    env = _room(tmp_path, {"tools": True}, resp=True)
    (tmp_path / "run" / "response.json").write_text(json.dumps({"tools": False}), encoding="utf-8")
    assert _call(env, "tools_on")[1] == 0
    assert _call(env.replace("RESP=", "XRESP="), "tools_on")[1] == 1
    env = _room(tmp_path / "c", {}, {"tools": True})
    assert _call(env, "tools_on")[1] == 0
    assert _call(env.replace("GUI_DIR=", "XGUI_DIR="), "tools_on")[1] == 1
    assert _call(env + "GUI_DIR=; ", "tools_on")[1] == 1


# --- the USB stick: no server, no hello -------------------------------------------------------------------------------------------------------


USB = "IMAGESRV_MODE=usbclone; "


def test_on_the_stick_the_hello_is_not_asked_at_all(tmp_path):
    env = _room(tmp_path, {"tools": True}, {"tools": True})
    assert _call(env + USB, "tools_on")[1] == 1, "no tools_list: the stick's toolbox is off whatever the hello says"
    env = _room(tmp_path / "b", {"tools": False})
    assert _call(env + USB + "tools_list() { echo photorec; }; ", "tools_on")[1] == 0, "a tool to show: on, whatever the hello says"


def test_any_other_mode_does_not_ask_tools_list(tmp_path):
    env = _room(tmp_path, {"tools": False})
    stub = "tools_list() { echo photorec; }; "
    assert _call(env + "IMAGESRV_MODE=cloner; " + stub, "tools_on")[1] == 1
    assert _call(env + "IMAGESRV_MODE=; " + stub, "tools_on")[1] == 1
    assert _call(env + stub, "tools_on")[1] == 1


@pytest.mark.parametrize("stub,expected", [
    ("tools_list() { echo photorec; }", 0),
    ("tools_list() { printf 'a\\nb\\n'; }", 0),
    ("tools_list() { printf '\\nphotorec\\n'; }", 1),     # the first line is what is asked: a blank one first is no row
    ("tools_list() { echo; }", 1),
    ("tools_list() { :; }", 1),
    ("tools_list() { echo photorec >&2; }", 1),            # a row on stderr is no row
    ("tools_list() { echo photorec; return 1; }", 0),      # the rows are what counts, not its exit code
    (":", 1),
])
def test_the_stick_toolbox_is_on_when_tools_list_shows_a_first_non_empty_row(tmp_path, stub, expected):
    assert _call(_room(tmp_path, None) + USB + stub + "; ", "tools_usb_on") == ("", expected)


@pytest.mark.parametrize("first,second,expected", [("", "row", "1 1 0"), ("row", "", "0 0 1")])
def test_tools_usb_on_is_read_once_per_process_and_remembers_the_answer(tmp_path, first, second, expected):
    rows = tmp_path / "rows"
    rows.write_text(first, encoding="utf-8", newline="\n")
    body = ("tools_list() { cat \"$T/rows\"; }; tools_usb_on; a=$?; "
            f"printf '%s' {second!r} > \"$T/rows\"; tools_usb_on; b=$?; echo \"$a $b $TOOLS_USB_ON\"")
    out, _ = _call(_room(tmp_path, None) + f"T={posix(tmp_path)!r}; ", body)
    assert out == expected, "the first answer stays: the second call does not ask again"


@pytest.mark.parametrize("preset,expected", [("1", 0), ("0", 1)])
def test_a_preset_answer_is_not_asked_again(tmp_path, preset, expected):
    stub = "tools_list() { echo called >> \"$T/asked\"; echo row; }; "
    out, rc = _call(_room(tmp_path, None) + f"T={posix(tmp_path)!r}; TOOLS_USB_ON={preset}; " + stub, "tools_usb_on")
    assert (out, rc) == ("", expected)
    assert not (tmp_path / "asked").exists()


def test_tools_list_is_asked_when_the_answer_is_unset_and_the_answer_is_a_one_or_a_zero(tmp_path):
    stub = "tools_list() { echo called >> \"$T/asked\"; echo row; }; "
    out, rc = _call(_room(tmp_path, None) + f"T={posix(tmp_path)!r}; " + USB + stub, "tools_usb_on; r=$?; echo \"[$TOOLS_USB_ON]\"; (exit $r)")
    assert (out, rc) == ("[1]", 0)
    assert (tmp_path / "asked").read_text(encoding="utf-8") == "called\n"
    out, rc = _call(_room(tmp_path / "b", None) + USB, "tools_usb_on; r=$?; echo \"[$TOOLS_USB_ON]\"; (exit $r)")
    assert (out, rc) == ("[0]", 1)


# --- the record ---------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("hello,expected", [({"tools": True}, "menu_tools=1"), ({"tools": False}, "menu_tools=0"), ({}, "menu_tools=0"), (None, "menu_tools=0")])
def test_the_menu_tools_record_says_one_or_zero_and_always_returns_zero(tmp_path, hello, expected):
    assert _call(_room(tmp_path, hello), "tools_menu_record") == (expected, 0)


def test_the_menu_tools_record_on_the_stick_follows_tools_list(tmp_path):
    assert _call(_room(tmp_path, {"tools": False}) + USB + "tools_list() { echo x; }; ", "tools_menu_record") == ("menu_tools=1", 0)
    assert _call(_room(tmp_path / "b", {"tools": True}) + USB, "tools_menu_record") == ("menu_tools=0", 0)
