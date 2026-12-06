"""#4645, slice 2 -- the build machine's round (and the direct send) draws the partitions' strip of the local clone.

The room the build machine reads (GET room) had no partition anywhere: a drawer's `bytes_written` is compressed, and the cloners'
reports said no partition. Four links, each measured on the real code:

* the cloner's report: ``part_json`` (chunkprog.sh, in ``target_extra_json``) says `part = {idx, in, total}` -- the drawer's first
  partition that is not whole, in bytes of the data stream; ``chunk_stream_init`` writes the plan it reads without a jq per report;
* the server: ``room._part`` (a drawer's `part`, only while it writes, only whole consistent numbers) and
  ``room._round_partitions`` (the image's partitions, all or nothing) -- `drawer_list[].part` and `round.partitions`;
* the build machine's agent: ``gui_room_parts`` (directgui.sh) makes the same ``wave_part=`` records as the cloner's own, from the
  SLOWEST writing drawer -- and says nothing when one writing drawer does not say where it is;
* the screen: ``screen_room`` draws the strip with lcbay.c's function, "✓ הועברה", not under 700px.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_cloner_gui import AGENT, BASH, GUI, _build_gui, posix, sh
from test_failure_screen_1569 import GUI_BUILD

MB = 1_000_000
needs_agent = requires_native("jq", ("bash", BASH), why="the plan and the room are read with jq, as in the agent")


# --- the server --------------------------------------------------------------------------------------------------------

def test_a_drawer_says_where_it_is_only_while_it_writes_and_in_whole_consistent_numbers():
    pytest.importorskip("fastapi")
    from server.rounds.room import _part

    ok = {"state": "writing", "part": {"idx": 3, "in": 500, "total": 1000}}
    assert _part(ok) == {"idx": 3, "in": 500, "total": 1000}
    assert _part({**ok, "state": "done"}) is None and _part({**ok, "state": "failed"}) is None
    assert _part({"state": "writing"}) is None and _part({"state": "writing", "part": "3"}) is None
    for bad in ({"idx": 0, "in": 1, "total": 2}, {"idx": 3, "in": 5, "total": 4}, {"idx": 3, "in": -1, "total": 4}, {"idx": 3, "in": 0, "total": 0},
                {"idx": True, "in": 0, "total": 4}, {"idx": 3, "in": "1", "total": 4}, {"idx": 3, "in": 1.5, "total": 4}, {"idx": 3, "in": 1}):
        assert _part({"state": "writing", "part": bad}) is None, bad


def test_the_rounds_partitions_come_from_the_manifest_all_or_nothing():
    pytest.importorskip("fastapi")
    from server.rounds.room import _round_partitions

    m = {"partitions": [
        {"index": 1, "role": "esp", "fs": "vfat", "used_bytes": 32 * MB, "size_bytes": 100 * MB, "file": "p1.zst", "readback_bytes": 32 * MB},
        {"index": 2, "role": "windows", "fs": "ntfs", "used_bytes": None, "size_bytes": 900 * MB, "file": "p2.zst", "readback_bytes": 800 * MB},
        {"index": 3, "role": "swap", "fs": "swap", "used_bytes": None, "size_bytes": 4000 * MB}]}
    got = _round_partitions(m)
    assert [(p["index"], p["streamed"], p["stream_bytes"]) for p in got] == [(1, True, 32 * MB), (2, True, 800 * MB), (3, False, None)]
    assert got[1]["used_bytes"] is None, "not measured stays null, never 0"
    broken = json.loads(json.dumps(m)); broken["partitions"][1]["size_bytes"] = "big"
    for bad in (broken, {"partitions": []}, {}, None, "x", {"partitions": [5]}):
        assert _round_partitions(bad) is None, bad


# --- the cloner's report -----------------------------------------------------------------------------------------------

PLAN_MANIFEST = {"partitions": [
    {"index": 1, "role": "esp", "fs": "vfat", "file": "p1.zst", "readback_bytes": 100},
    {"index": 2, "role": "swap", "fs": "swap"},
    {"index": 3, "role": "windows", "fs": "ntfs", "file": "p3.zst", "readback_bytes": 900}]}


def _drawer(tmp: Path, state="writing", plan: str | None = "1 100\n3 900\n", streams: dict[int, int] | None = None) -> Path:
    run = tmp / "run"
    t = run / "targets" / "sda"
    t.mkdir(parents=True, exist_ok=True)
    (t / "state").write_text(state + "\n", newline="\n")
    if plan is not None:
        (t / "part_plan").write_text(plan, newline="\n")
    for idx, n in (streams or {}).items():
        (t / f"stream.{idx}").write_text(f"{n}\n", newline="\n")
    return run


def _part_json(run: Path) -> str:
    out = sh(f"export RUN_DIR={posix(run)!r}; . {posix(AGENT)}/lib/restore/chunkprog.sh; part_json sda")
    assert out.returncode == 0, out.stderr
    return out.stdout


@needs_agent
def test_the_report_says_the_first_partition_that_is_not_whole(tmp_path):
    assert _part_json(_drawer(tmp_path, streams={1: 100, 3: 250})) == ',"part":{"idx":3,"in":250,"total":900}'
    assert _part_json(_drawer(tmp_path / "a", streams={1: 40})) == ',"part":{"idx":1,"in":40,"total":100}'
    assert _part_json(_drawer(tmp_path / "b")) == ',"part":{"idx":1,"in":0,"total":100}', "no byte yet is 0 of the first, not nothing"


@needs_agent
def test_the_report_says_nothing_without_evidence(tmp_path):
    assert _part_json(_drawer(tmp_path / "a", streams={1: 100, 3: 900})) == "", "holds every partition"
    assert _part_json(_drawer(tmp_path / "b", state="done", streams={1: 1})) == "", "not writing"
    assert _part_json(_drawer(tmp_path / "c", plan=None, streams={1: 1})) == "", "does not measure the stream"
    assert _part_json(_drawer(tmp_path / "d", plan="1 x\n")) == "", "a plan that is not numbers"


@needs_agent
def test_the_plan_is_written_where_the_stream_total_is_and_goes_with_it(tmp_path):
    run = tmp_path / "run"
    (run / "targets" / "sda").mkdir(parents=True)
    man = tmp_path / "manifest.json"
    man.write_text(json.dumps(PLAN_MANIFEST), newline="\n")
    out = sh(f"export RUN_DIR={posix(run)!r}; . {posix(AGENT)}/lib/restore/chunkprog.sh; chunk_stream_init {posix(man)} sda; echo rc=$?")
    assert out.returncode == 0 and "rc=0" in out.stdout, out.stderr
    assert (run / "targets" / "sda" / "part_plan").read_text() == "1 100\n3 900\n", "the swap has no file: not in the plan"
    man.write_text(json.dumps({"partitions": [{"index": 1, "role": "esp", "fs": "vfat", "file": "p1.zst"}]}), newline="\n")   # a stream that is not said
    out = sh(f"export RUN_DIR={posix(run)!r}; . {posix(AGENT)}/lib/restore/chunkprog.sh; chunk_stream_init {posix(man)} sda; echo rc=$?")
    assert "rc=1" in out.stdout and not (run / "targets" / "sda" / "part_plan").exists() and not (run / "targets" / "sda" / "stream_total").exists()


def test_the_report_carries_it():
    text = (AGENT / "lib" / "core" / "datareport.sh").read_text(encoding="utf-8")
    assert 'part_json "$1"' in text.split("target_extra_json()")[1].split("\n}")[0]


# --- the build machine's agent -----------------------------------------------------------------------------------------

PARTS = [
    {"index": 1, "role": "esp", "fs": "vfat", "size_bytes": 100, "used_bytes": 32, "streamed": True, "stream_bytes": 32},
    {"index": 2, "role": "windows", "fs": "ntfs", "size_bytes": 1000, "used_bytes": None, "streamed": True, "stream_bytes": 800},
    {"index": 3, "role": "swap", "fs": "swap", "size_bytes": 400, "used_bytes": None, "streamed": False, "stream_bytes": None},
    {"index": 4, "role": "recovery", "fs": "ntfs", "size_bytes": 500, "used_bytes": 100, "streamed": True, "stream_bytes": 100},
]


def _d(state, part=None):
    return {"dev": "sda", "state": state, "part": part}


def _room_parts(tmp: Path, drawers: list[list[dict]], partitions=PARTS, mode="room") -> list[str]:
    tmp.mkdir(parents=True, exist_ok=True)
    room = {"round": {"partitions": partitions}, "machines": [{"mac": f"m{i}", "drawer_list": d} for i, d in enumerate(drawers)]}
    (tmp / "room.json").write_text(json.dumps(room), encoding="utf-8", newline="\n")
    (tmp / "mode").write_text(mode + "\n", newline="\n")
    out = sh(f"export GUI_DIR={posix(tmp)!r}; . {posix(AGENT)}/lib/gui/directgui.sh; gui_room_parts")
    assert out.returncode == 0, out.stderr
    return [ln for ln in out.stdout.splitlines() if ln]


def _rows(lines: list[str]) -> list[tuple[str, str, str]]:
    rows = []
    for line in lines:
        assert line.startswith("wave_part="), line
        f = line.split("=", 1)[1].split("|")
        assert len(f) == 8 and f[1], line
        rows.append((f[0], f[5], f[6]))
    return rows


@needs_agent
def test_the_strip_is_the_slowest_writing_drawers_across_the_machines(tmp_path):
    """One cloner's drawer is in Windows (2), another cloner's is still in the ESP (1) with 10 of 32 bytes: the ESP is the one now."""
    lines = _room_parts(tmp_path, [[_d("writing", {"idx": 2, "in": 500, "total": 800})], [_d("writing", {"idx": 1, "in": 10, "total": 32}), _d("failed")]])
    assert _rows(lines) == [("1", "copy", "10"), ("2", "wait", "0"), ("3", "wait", "0"), ("4", "wait", "0")]
    assert lines[0] == "wave_part=1|EFI|vfat|32|100|copy|10|32" and lines[2] == "wave_part=3|swap|swap|0|400|wait|0|"
    assert lines[1] == "wave_part=2|Windows|ntfs|-1|1000|wait|0|800", "used not measured stays -1"


@needs_agent
def test_partitions_before_every_writing_drawer_are_done_and_the_swap_with_them(tmp_path):
    lines = _room_parts(tmp_path, [[_d("writing", {"idx": 4, "in": 30, "total": 100}), _d("writing", {"idx": 4, "in": 60, "total": 100}), _d("done")]])
    assert _rows(lines) == [("1", "done", "32"), ("2", "done", "800"), ("3", "done", "0"), ("4", "copy", "30")], "the least `in` of the drawers at the earliest partition"


@needs_agent
def test_a_wave_that_is_over_is_all_done_and_one_nobody_writes_yet_is_all_waiting(tmp_path):
    assert [s for _, s, _ in _rows(_room_parts(tmp_path / "a", [[_d("done"), _d("verifying")]]))] == ["done"] * 4
    assert [s for _, s, _ in _rows(_room_parts(tmp_path / "b", [[_d("waiting"), _d("failed")]]))] == ["wait"] * 4


@needs_agent
@pytest.mark.parametrize("case", ["no_part", "bad_part", "unknown_idx", "no_partitions", "bad_partition", "other_mode"])
def test_a_room_that_cannot_say_it_all_says_nothing(tmp_path, case):
    """Principle 5: ONE writing drawer that does not say where it is, or a table that is not in shape: no strip, never an all-"waiting" one."""
    writing = [_d("writing", {"idx": 1, "in": 1, "total": 32}), _d("writing", {"idx": 1, "in": 1, "total": 32})]
    if case == "no_part":
        writing[1] = _d("writing")
    if case == "bad_part":
        writing[1] = _d("writing", {"idx": 1, "in": -1, "total": 32})
    if case == "unknown_idx":
        writing[1] = _d("writing", {"idx": 9, "in": 1, "total": 32})
    parts = [] if case == "no_partitions" else ([dict(PARTS[0], streamed="yes")] + PARTS[1:] if case == "bad_partition" else PARTS)
    assert _room_parts(tmp_path, [writing], parts, mode="menu" if case == "other_mode" else "room") == []


def test_the_state_file_gets_it_from_the_room_the_screen_read():
    text = (AGENT / "lib" / "gui" / "guistate.sh").read_text(encoding="utf-8")
    assert "gui_room_parts >>" in text and "direct_gui_records >>" in text


# --- the screen --------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def gui_bin(tmp_path_factory):
    return _build_gui(tmp_path_factory.mktemp("gui"))


def _said(binary: Path, tmp_path: Path, size: str, card: str) -> list[str]:
    log = tmp_path / "text.log"
    env = dict(os.environ, IMAGESRV_GUI_TEXTLOG=str(log))
    if (GUI / "fonts.conf").exists():
        env["FONTCONFIG_FILE"] = str(GUI / "fonts.conf")
    run = subprocess.run([str(binary), "--png", posix(tmp_path / "c"), "--size", size, "--mac", "3C:52:82:A1:00:1F", "--ip", "10.10.10.31"],
                         capture_output=True, text=True, timeout=180, env=env, stdin=subprocess.DEVNULL)
    assert run.returncode == 0, run.stderr[-2000:]
    lines = log.read_text(encoding="utf-8").splitlines()
    start = lines.index(f"@@ {card}-light")
    return lines[start + 1:next((i for i in range(start + 1, len(lines)) if lines[i].startswith("@@ ")), len(lines))]


@GUI_BUILD
def test_the_round_screen_draws_the_strip_and_not_on_a_small_screen(gui_bin, tmp_path):
    said = _said(gui_bin, tmp_path, "1280x800", "room-live")
    assert "3 · Windows" in said and said.count("✓ הועברה") == 2, "\n".join(said)
    (tmp_path / "s").mkdir()
    small = _said(gui_bin, tmp_path / "s", "800x600", "room-live")
    assert not any(" · Windows" in s or "✓ הועברה" in s for s in small), "\n".join(small)
