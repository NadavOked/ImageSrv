"""#5042 (Nadav 01/12, "the time is shown as a range"): the regular cloner screen (the drawers' round) says the server's range.

Until now the "time left" line of that screen was the agent's own average ("כ-15 דק' נותרו"): the cloner had no source for the server's
`round.eta_range_s`. Three layers, each run for real:

* the server: `POST /agent/progress` answers a running wave's cloner with `eta_range_s = {low_s, high_s}` (`server/agent/wave_eta.py`),
  and never with a range it does not have (not running, not that wave, no measured `eta_s`, a view that broke) -- never `{0, 0}`.
* the agent: `gui_eta_range_record` (cloner, from `progress.reply`) and `direct_gui_records` (build machine, from the room) write
  `wave_eta_range=<low>|<high>`, or nothing when it is not two counts with low <= high.
* the screen (the real `native-gui` binary): the range as the room screen words it; no range = the figure as it was.

Negative control: `server/agent/api.py`, `agent/lib/gui/clonergui.sh`, `agent/lib/gui/directgui.sh`, `native-gui/src/state.c` and
`native-gui/src/screens_cloner.c` back to the base (`server/agent/wave_eta.py` is new: mutated, see the PR).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from native import requires_native
from test_cloner_gui import BASH, PORTS, PRELUDE, _build_gui, _pkgconfig, env, posix, sh, target
from test_drawer_card_2030 import words

pytest.importorskip("fastapi")

from test_prodline_3181 import CLONER1, _nine, _open, _t, _wave  # noqa: E402
from test_server_room import hello_body, room_server  # noqa: E402,F401

AGENT = Path(__file__).resolve().parent.parent / "agent"
JQ = requires_native(("bash", BASH), ("jq", shutil.which("jq")), why="the agent reads the reply with jq")
GUI_BUILD = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    ("bash", BASH),
    why="native-gui is built on Linux only",
)


# --- the server -------------------------------------------------------------------------------------------------------


def _answer(rs, monkeypatch, round_: dict | Exception | None, wave: str | None = None) -> dict:
    """The progress reply of the cloner of a running wave, with the room view the server would build replaced by `round_`."""
    from server.rounds import room as room_mod
    rs["ctx"].wave_eta._at = None                                    # the view is rebuilt for this answer
    def view(_ctx):
        if isinstance(round_, Exception):
            raise round_
        return {"round": round_}
    monkeypatch.setattr(room_mod, "status_view", view)
    wave = wave or _wave_running(rs)
    answer = rs["anon"].post("/api/v1/agent/progress", json={"session_id": wave, "mac": CLONER1, "state": "writing",
                                                             "targets": [_t("sda", "A1", 1, "writing")]})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _wave_running(rs) -> str:
    if "wave" not in rs:
        _nine(rs)
        assert _open(rs["deploy"], 9).status_code == 200
        rs["wave"] = _wave(rs)
    return rs["wave"]


def test_a_running_waves_cloner_is_told_the_servers_range(room_server, monkeypatch):
    wave = _wave_running(room_server)
    got = _answer(room_server, monkeypatch, {"wave_session_id": wave, "wave_state": "running",
                                              "eta_range_s": {"low_s": 390, "high_s": 821}}, wave)
    assert got["eta_range_s"] == {"low_s": 390, "high_s": 821}, got


@pytest.mark.parametrize("round_", [
    None,                                                            # no round in the room
    {"wave_session_id": "ses_other", "wave_state": "running", "eta_range_s": {"low_s": 1, "high_s": 2}},   # another wave's
    {"wave_state": "open", "eta_range_s": {"low_s": 1, "high_s": 2}},                                      # not running
    {"wave_state": "running"},                                       # eta_s not measured: no range around "not measured"
    {"wave_state": "running", "eta_range_s": {"low_s": 9, "high_s": 3}},   # high < low
    {"wave_state": "running", "eta_range_s": {"low_s": None, "high_s": None}},
    {"wave_state": "running", "eta_range_s": [1, 2]},
    RuntimeError("the room view broke"),
])
def test_no_range_is_no_field_never_zero_and_never_a_failed_report(room_server, monkeypatch, round_):
    wave = _wave_running(room_server)
    if isinstance(round_, dict) and round_.get("wave_session_id") is None:
        round_ = dict(round_, wave_session_id=wave)
    got = _answer(room_server, monkeypatch, round_, wave)
    assert "eta_range_s" not in got, got


def test_the_room_view_is_built_once_for_every_cloner_inside_the_ttl(room_server, monkeypatch):
    from server.rounds import room as room_mod
    wave = _wave_running(room_server)
    calls = []
    def view(_ctx):
        calls.append(1)
        return {"round": {"wave_session_id": wave, "wave_state": "running", "eta_range_s": {"low_s": 60, "high_s": 120}}}
    monkeypatch.setattr(room_mod, "status_view", view)
    room_server["ctx"].wave_eta._at = None
    for _ in range(3):
        assert room_server["ctx"].wave_eta.range_of(room_server["ctx"], wave) == {"low_s": 60, "high_s": 120}
    assert len(calls) == 1, calls


# --- the agent --------------------------------------------------------------------------------------------------------


def _cloner_records(tmp_path: Path, reply: str | None) -> list[str]:
    run, gui = tmp_path / "run", tmp_path / "gui"
    run.mkdir(); gui.mkdir()
    (run / "manifest.json").write_text('{"name":"Office 2024"}', newline="\n")
    (run / "response.json").write_text(json.dumps({"schema": 1, "session": {"id": "ses_1", "state": "running"}}), newline="\n")
    if reply is not None:
        (run / "progress.reply").write_text(reply, newline="\n")
    target(run, "sda", "writing", 100, 40, "5")
    out = sh(env(run, gui) + PRELUDE + f". {posix(AGENT)}/lib/gui/directgui.sh; " + PORTS + "cloner_gui_state")
    assert out.returncode == 0, out.stderr
    return [l for l in (gui / "state").read_text(encoding="utf-8").splitlines() if l.startswith("wave_eta_range=")]


@JQ
def test_the_cloner_writes_the_range_of_its_last_reply(tmp_path):
    assert _cloner_records(tmp_path, '{"ok":true,"eta_range_s":{"low_s":390,"high_s":821}}') == ["wave_eta_range=390|821"]


@JQ
@pytest.mark.parametrize("reply", [None, '{"ok":true}', '{"eta_range_s":{"low_s":9,"high_s":3}}', '{"eta_range_s":{"low_s":"1","high_s":2}}',
                                   '{"eta_range_s":{"low_s":-1,"high_s":2}}', '{"eta_range_s":[1,2]}', "not json"])
def test_a_reply_without_a_readable_range_writes_no_record(tmp_path, reply):
    assert _cloner_records(tmp_path, reply) == []


def _direct_records(tmp_path: Path, round_: dict) -> list[str]:
    gui = tmp_path / "gui"; gui.mkdir()
    (gui / "station.json").write_text(json.dumps({"known": True, "task": {"type": "direct_send", "state": "running"}}),
                                      encoding="utf-8", newline="\n")
    (gui / "mode").write_text("direct\n", newline="\n")
    (gui / "room.json").write_text(json.dumps({"machines": [], "round": round_}), encoding="utf-8", newline="\n")
    out = sh(f"export GUI_DIR={posix(gui)!r}; gui_get() {{ return 0; }}; . {posix(AGENT)}/lib/gui/directgui.sh; direct_gui_records")
    assert out.returncode == 0, out.stderr
    return [l for l in out.stdout.splitlines() if l.startswith("wave_eta_range=")]


@JQ
def test_the_build_machine_takes_the_rooms_range(tmp_path):
    assert _direct_records(tmp_path, {"image_name": "Win11-Lab", "eta_range_s": {"low_s": 390, "high_s": 821}}) == ["wave_eta_range=390|821"]


@JQ
@pytest.mark.parametrize("range_", [None, {"low_s": 9, "high_s": 3}, {"low_s": "a", "high_s": 2}, [1, 2]])
def test_the_build_machine_says_nothing_it_was_not_told(tmp_path, range_):
    assert _direct_records(tmp_path, {"image_name": "Win11-Lab", "eta_range_s": range_}) == []


# --- the screen -------------------------------------------------------------------------------------------------------

G = 1_000_000_000
#: one cloner writing two drawers, 900 s left by the agent's own average ("כ-15 דק' נותרו") -- the round of test_disk_name_elapsed_2980
_ROUND = (
    "cloner=Office 2024\n"
    "drawer_count=3\n"
    "cdrawer_slot=1|SATA 0|\ncdrawer_slot=2|SATA 1|\ncdrawer_slot=3|SATA 2|\n"
    f"drawer=1|sda|writing|{int(22.2 * G)}|{83 * G}||67000000|900|1|SATA 0\n"
    f"drawer=3|sdc|writing|{int(22.2 * G)}|{83 * G}||67000000|900|3|SATA 2\n"
    "cused=sda|256060514304|-1\ncused=sdc|512110190592|-1\n"
    "message=x|y\n"
)


@pytest.fixture(scope="module")
def binary(tmp_path_factory) -> Path:
    return _build_gui(tmp_path_factory.mktemp("gui5042"))


def _line(w: list[str]) -> list[str]:
    return [l for l in w if "נותרו" in l or "נותרה" in l or "דק'" in l]


@GUI_BUILD
@pytest.mark.parametrize("record, said", [
    ("wave_eta_range=390|821\n", "נותרו בערך 6 עד 14 דקות"),        # the room screen's rounding: the low end down, the high end up
    ("wave_eta_range=600|600\n", "נותרו בערך 10 דקות"),
    ("wave_eta_range=40|58\n", "פחות מדקה נותרה"),
    ("wave_eta_range=60|100\n", "נותרו בערך 1 עד 2 דקות"),
])
def test_the_drawers_screen_says_the_servers_range(binary, tmp_path, record, said):
    w = words(binary, tmp_path, _ROUND + record + "updated=1792249500\n", "cloner")
    assert said in w, (said, _line(w))
    assert "כ-15 דק' נותרו" not in w, w                              # not the average of its own beside it


@GUI_BUILD
@pytest.mark.parametrize("record", ["", "wave_eta_range=900|400\n", "wave_eta_range=abc\n", "wave_eta_range=-5|10\n", "wave_eta_range=1|2|3\n"])
def test_no_range_or_one_that_does_not_read_is_the_figure_as_it_was(binary, tmp_path, record):
    w = words(binary, tmp_path, _ROUND + record + "updated=1792249500\n", "cloner")
    assert "כ-15 דק' נותרו" in w, _line(w)
    assert not [l for l in w if "בערך" in l and "דקות" in l], w
