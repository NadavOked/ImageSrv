"""#4645 (Nadav 02/12) -- the partitions' strip on the cloner's "שיכפול במקביל", as the local clone has it.

The local clone draws one card per partition ("1 · EFI", "✓ הועתקה", the percent of the one now). The cloner's screen
had none since #1604 ("the stream does not report a partition"). It does, per drawer: `targets/<dev>/stream.<part>`
(the durable stream bytes, chunkprog.sh) out of the manifest's `readback_bytes`. Two halves, both measured on the real
sources:

* the agent: ``gui_wave_parts`` (wavepartsgui.sh) turns the manifest and the drawers' files into ``wave_part=`` records.
  A partition is "done" only when EVERY drawer that is still writing holds it -- the strip is the slowest writing
  drawer's, never the fastest's -- and a writing drawer that does not measure the stream makes the whole strip unsaid;
* the screen: ``state.c`` reads the records (all or nothing), ``screen_cloner`` draws the strip with lcbay.c's one
  function, "✓ הועברה" on a finished partition, and not on a small screen (H < 700), as the local clone.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from agentlib import agent_sources
from native import requires_native
from test_cloner_gui import AGENT, BASH, GUI, PORTS, PRELUDE, _build_gui, env, posix, sh
from test_failure_screen_1569 import GUI_BUILD

REPO = Path(__file__).resolve().parent.parent
MB = 1_000_000
# the mockup's image (room-screen-1017): EFI, MSR, Windows, Recovery -- and a swap that has no file
PARTS = [
    {"index": 1, "role": "esp", "fs": "vfat", "used_bytes": 32 * MB, "size_bytes": 100 * MB, "file": "p1.zst", "readback_bytes": 32 * MB},
    {"index": 2, "role": "msr", "fs": "unknown", "used_bytes": 16 * MB, "size_bytes": 16 * MB, "file": "p2.zst", "readback_bytes": 16 * MB},
    {"index": 3, "role": "windows", "fs": "ntfs", "used_bytes": 18_900 * MB, "size_bytes": 85_000 * MB, "file": "p3.zst", "readback_bytes": 18_900 * MB},
    {"index": 4, "role": "recovery", "fs": "ntfs", "used_bytes": 610 * MB, "size_bytes": 1000 * MB, "file": "p4.zst", "readback_bytes": 610 * MB},
]
SWAP = {"index": 5, "role": "swap", "fs": "swap", "used_bytes": None, "size_bytes": 4000 * MB}
FULL = {1: 32 * MB, 2: 16 * MB, 3: 18_900 * MB, 4: 610 * MB}

needs_agent = requires_native("jq", ("bash", BASH), why="the manifest is read with jq, as in the agent")


def _room(tmp: Path, drawers: dict[str, tuple[str, dict[int, int] | None]], parts=PARTS) -> Path:
    """A cloner's run dir: the manifest, and per drawer its state, its stream_total (None = none) and stream.<part>."""
    run = tmp / "run"
    run.mkdir(parents=True, exist_ok=True)
    (run / "manifest.json").write_text(json.dumps({"name": "Office 2024", "partitions": parts}), newline="\n")
    for dev, (state, stream) in drawers.items():
        t = run / "targets" / dev
        t.mkdir(parents=True, exist_ok=True)
        (t / "state").write_text(state + "\n", newline="\n")
        if stream is not None:
            (t / "stream_total").write_text(f"{sum(FULL.values())}\n", newline="\n")
            for idx, n in stream.items():
                (t / f"stream.{idx}").write_text(f"{n}\n", newline="\n")
    return run


def _records(run: Path) -> list[str]:
    out = sh(f"export RUN_DIR={posix(run)!r}; {agent_sources('lcgui', 'wavepartsgui')}gui_wave_parts")
    assert out.returncode == 0, out.stderr
    return [line for line in out.stdout.splitlines() if line]


def _states(lines: list[str]) -> list[tuple[str, str, str]]:
    """(idx, state, in) of each wave_part record, after checking the record's own shape: 8 fields, label from the manifest."""
    rows = []
    for line in (ln for ln in lines if not ln.startswith("drawer_part=")):   # #4645: the drawers' own records come after the strip's
        assert line.startswith("wave_part="), line
        f = line.split("=", 1)[1].split("|")
        assert len(f) == 8 and f[1], line
        rows.append((f[0], f[5], f[6]))
    return rows


# --- the agent: manifest + drawers' files -> wave_part= ---------------------------------------------------------------

@needs_agent
def test_a_partition_is_done_only_when_every_writing_drawer_holds_it(tmp_path):
    """sda is in Windows, sdb still finishing the MSR: the strip is sdb's -- 1 done, 2 now (at sdb's bytes), the rest waiting."""
    run = _room(tmp_path, {"sda": ("writing", {1: 32 * MB, 2: 16 * MB, 3: 5_000 * MB}),
                           "sdb": ("writing", {1: 32 * MB, 2: 4 * MB})})
    assert _states(_records(run)) == [("1", "done", str(32 * MB)), ("2", "copy", str(4 * MB)), ("3", "wait", "0"), ("4", "wait", "0")]


@needs_agent
def test_the_partition_now_carries_the_slowest_writing_drawers_bytes_and_its_whole_stream(tmp_path):
    run = _room(tmp_path, {"sda": ("writing", {1: 32 * MB, 2: 16 * MB, 3: 9_000 * MB}),
                           "sdb": ("writing", {1: 32 * MB, 2: 16 * MB, 3: 7_000 * MB})})
    lines = _records(run)
    assert _states(lines)[2] == ("3", "copy", str(7_000 * MB))
    assert lines[2] == f"wave_part=3|Windows|ntfs|{18_900 * MB}|{85_000 * MB}|copy|{7_000 * MB}|{18_900 * MB}"
    assert lines[0].startswith("wave_part=1|EFI|vfat|"), lines[0]


@needs_agent
def test_drawers_that_are_not_writing_do_not_hold_the_strip_back(tmp_path):
    """A failed, a waiting and a skipped drawer have no stream files and are not the wave; a done one holds every partition."""
    run = _room(tmp_path, {"sda": ("writing", {1: 32 * MB, 2: 16 * MB, 3: 1_000 * MB}), "sdb": ("failed", None),
                           "sdc": ("waiting", None), "sdd": ("skipped", None), "sde": ("done", None)})
    assert _states(_records(run))[:3] == [("1", "done", str(32 * MB)), ("2", "done", str(16 * MB)), ("3", "copy", str(1_000 * MB))]


@needs_agent
def test_when_every_drawer_is_done_or_verifying_every_partition_is_done(tmp_path):
    run = _room(tmp_path, {"sda": ("done", None), "sdb": ("verifying", None)}, PARTS + [SWAP])
    assert [s for _, s, _ in _states(_records(run))] == ["done"] * 5


@needs_agent
def test_a_wave_nobody_writes_yet_is_all_waiting(tmp_path):
    run = _room(tmp_path, {"sda": ("waiting", None), "sdb": ("waiting", None)}, PARTS + [SWAP])
    assert [s for _, s, _ in _states(_records(run))] == ["wait"] * 5


@needs_agent
def test_a_writing_drawer_that_does_not_measure_the_stream_leaves_the_strip_unsaid(tmp_path):
    """Principle 5: no stream_total (another engine, a manifest that does not say) is not "every partition waiting"."""
    run = _room(tmp_path, {"sda": ("writing", {1: 32 * MB}), "sdb": ("writing", None)})
    assert _records(run) == []


@needs_agent
def test_no_manifest_says_nothing(tmp_path):
    run = _room(tmp_path, {"sda": ("writing", {1: 1})})
    (run / "manifest.json").unlink()
    assert _records(run) == []


@needs_agent
def test_a_partition_without_a_stream_is_done_once_the_stream_is_past_it(tmp_path):
    """The swap has no file (fs swap is the only one that may): not "done" before the stream reached anything after it."""
    parts = [PARTS[0], SWAP, PARTS[2]]
    before = _states(_records(_room(tmp_path / "a", {"sda": ("writing", {1: 32 * MB})}, parts)))
    after = _states(_records(_room(tmp_path / "b", {"sda": ("writing", {1: 32 * MB, 3: 100 * MB})}, parts)))
    assert [s for _, s, _ in before] == ["done", "wait", "copy"]
    assert [s for _, s, _ in after] == ["done", "done", "copy"]


@needs_agent
def test_a_stream_counter_past_the_whole_is_clamped(tmp_path):
    run = _room(tmp_path, {"sda": ("writing", {1: 33 * MB})})
    assert _states(_records(run))[0] == ("1", "done", str(32 * MB))


@needs_agent
def test_the_kiosk_state_carries_the_records_and_the_agent_loads_the_library(tmp_path):
    """cloner_gui_state prints them after the drawers' records; the agent and the kiosk bridge both load the file."""
    run = _room(tmp_path, {"sda": ("writing", {1: 32 * MB, 2: 8 * MB})})
    d = run / "targets" / "sda"
    (d / "total").write_text("100\n"); (d / "bytes.0").write_text("0\n"); (d / "bytes.1").write_text("5", newline="\n")
    (d / "counter.index").write_text("1\n"); (d / "counter").write_text(posix(d / "bytes.1") + "\n")
    gui = tmp_path / "gui"; gui.mkdir()
    (run / "response.json").write_text(json.dumps({"schema": 1}), newline="\n")
    out = sh(env(run, gui) + PRELUDE + agent_sources("fwimage", "roundbeep", "lcgui", "wavepartsgui") + PORTS + "cloner_gui_state")
    assert out.returncode == 0, out.stderr
    state = (gui / "state").read_text(encoding="utf-8").splitlines()
    assert [s for _, s, _ in _states([ln for ln in state if ln.startswith("wave_part=")])] == ["done", "copy", "wait", "wait"]
    assert next(i for i, ln in enumerate(state) if ln.startswith("updated=")) > max(i for i, ln in enumerate(state) if ln.startswith("wave_part="))
    agent = (AGENT / "imagesrv-agent").read_text(encoding="utf-8")
    bridge = (AGENT / "lib" / "gui" / "guibridge.sh").read_text(encoding="utf-8")
    assert '. "$LIB_DIR/wavepartsgui.sh"' in agent and '. "$LIB_DIR/wavepartsgui.sh"' in bridge
    assert "gui_wave_parts" in (AGENT / "lib" / "gui" / "clonergui.sh").read_text(encoding="utf-8")


# --- the screen: state.c + screen_cloner ------------------------------------------------------------------------------

DRAWERS = """cloner=office365 v4
drawer=0|sda|writing|44814663680|85899345920||98000000|419|1||
drawer=1|sdb|writing|40000000000|85899345920||97000000|450|2||
hello_age=4
hello_rc=200
message=x|y
"""
STRIP = f"""wave_part=1|EFI|vfat|{32 * MB}|{100 * MB}|done|{32 * MB}|{32 * MB}
wave_part=2|MSR|unknown|{16 * MB}|{16 * MB}|done|{16 * MB}|{16 * MB}
wave_part=3|Windows|ntfs|{18_900 * MB}|{85_000 * MB}|copy|{7_000 * MB}|{18_900 * MB}
wave_part=4|Recovery|ntfs|{610 * MB}|{1000 * MB}|wait|0|{610 * MB}
"""


@pytest.fixture(scope="module")
def gui_bin(tmp_path_factory):
    return _build_gui(tmp_path_factory.mktemp("gui"))


def _said(binary: Path, tmp_path: Path, state: str, size: str = "1280x800", card: str = "cloner") -> list[str]:
    st = tmp_path / "state.txt"
    st.write_text(state, encoding="utf-8", newline="\n")
    log = tmp_path / "text.log"
    env2 = dict(os.environ, IMAGESRV_GUI_TEXTLOG=str(log))
    if (GUI / "fonts.conf").exists():
        env2["FONTCONFIG_FILE"] = str(GUI / "fonts.conf")
    run = subprocess.run([str(binary), "--png", posix(tmp_path / "c"), "--size", size, "--mac", "3C:52:82:A1:00:1F",
                          "--ip", "10.10.10.31", "--state", posix(st)], capture_output=True, text=True, timeout=120,
                         env=env2, stdin=subprocess.DEVNULL)
    assert run.returncode == 0, run.stderr[-2000:]
    lines = log.read_text(encoding="utf-8").splitlines()
    start = lines.index(f"@@ {card}-light")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("@@ ")), len(lines))
    return lines[start + 1:end]


@GUI_BUILD
def test_the_cloner_draws_a_card_per_partition_with_the_words_of_the_local_clone(gui_bin, tmp_path):
    said = _said(gui_bin, tmp_path, DRAWERS + STRIP)
    text = "\n".join(said)
    for head in ("1 · EFI", "2 · MSR", "3 · Windows", "4 · Recovery"):
        assert head in said, text
    assert said.count("✓ הועברה") == 2, text                                     # EFI, MSR -- "הועברה", not the local clone's "הועתקה"
    assert "הועתקה" not in text and "37%" in said and "ממתינה" in said, text     # Windows 7000/18900 of the stream; Recovery waits
    assert any("18.9 GB" in s for s in said), text                              # Windows' used bytes, from the record


@GUI_BUILD
def test_without_the_records_the_screen_is_as_it_was(gui_bin, tmp_path):
    said = _said(gui_bin, tmp_path, DRAWERS)
    assert not any(" · EFI" in s or "✓ הועברה" in s for s in said), "\n".join(said)


@GUI_BUILD
def test_a_small_screen_has_no_strip_as_the_local_clone(gui_bin, tmp_path):
    said = _said(gui_bin, tmp_path, DRAWERS + STRIP, size="800x600")
    assert not any(" · EFI" in s or "✓ הועברה" in s for s in said), "\n".join(said)


@GUI_BUILD
def test_one_record_out_of_shape_voids_the_strip(gui_bin, tmp_path):
    """A strip with a card missing is a wrong picture: the whole strip is unsaid."""
    bad = STRIP.replace("|copy|", "|going|")
    assert bad != STRIP
    said = _said(gui_bin, tmp_path, DRAWERS + bad)
    assert not any(" · EFI" in s or " · Windows" in s for s in said), "\n".join(said)


@GUI_BUILD
def test_the_local_clone_strip_keeps_its_own_word(gui_bin, tmp_path):
    """The one function (lcbay.c) serves both: the local clone's finished partition still says "הועתקה"."""
    binary = gui_bin
    log = tmp_path / "text.log"
    env2 = dict(os.environ, IMAGESRV_GUI_TEXTLOG=str(log))
    if (GUI / "fonts.conf").exists():
        env2["FONTCONFIG_FILE"] = str(GUI / "fonts.conf")
    run = subprocess.run([str(binary), "--png", posix(tmp_path / "c"), "--size", "1280x800", "--mac", "3C:52:82:A1:00:1F",
                          "--ip", "10.10.10.31"], capture_output=True, text=True, timeout=180, env=env2, stdin=subprocess.DEVNULL)
    assert run.returncode == 0, run.stderr[-2000:]
    lines = log.read_text(encoding="utf-8").splitlines()
    start = lines.index("@@ lcprogress-light")
    block = lines[start + 1:next((i for i in range(start + 1, len(lines)) if lines[i].startswith("@@ ")), len(lines))]
    assert "✓ הועתקה" in block and "✓ הועברה" not in block, "\n".join(block)


# --- #4645: the line of a drawer's row says the partition it is in ------------------------------------------------------

@needs_agent
def test_each_writing_drawer_says_the_partition_it_is_in(tmp_path):
    """sda is in Windows (3), sdb is behind in the MSR (2), sdc holds every partition (no record), sdd failed (none)."""
    run = _room(tmp_path, {"sda": ("writing", {1: 32 * MB, 2: 16 * MB, 3: 5_000 * MB}), "sdb": ("writing", {1: 32 * MB, 2: 4 * MB}),
                           "sdc": ("writing", dict(FULL)), "sdd": ("failed", None)})
    assert sorted(ln for ln in _records(run) if ln.startswith("drawer_part=")) == ["drawer_part=sda|3", "drawer_part=sdb|2"]


@GUI_BUILD
def test_the_drawer_row_says_the_partition_and_the_speed(gui_bin, tmp_path):
    said = _said(gui_bin, tmp_path, DRAWERS.replace("drawer=1|sdb", "drawer_part=sda|3\ndrawer=1|sdb") + STRIP)
    text = "\n".join(said)
    assert any("כותב מחיצה 3 · Windows · " in s and "98 MB/s" in s for s in said), text
    # sdb has no drawer_part record: its row says what it said before
    assert any(s.startswith("כותב · ") and "97 MB/s" in s for s in said), text


@GUI_BUILD
def test_a_drawer_part_record_out_of_shape_changes_nothing(gui_bin, tmp_path):
    said = _said(gui_bin, tmp_path, DRAWERS.replace("drawer=1|sdb", "drawer_part=sda|x\ndrawer=1|sdb") + STRIP)
    assert not any("כותב מחיצה" in s for s in said), "\n".join(said)
