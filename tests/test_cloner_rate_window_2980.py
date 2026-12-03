"""#2980 item 3 -- the speed on the cloner is the room screen's: the bytes of the last window, not the average since the first sample.

Nadav, 12/11: one round on two screens. The build machine said "71MB/s" with "10 השניות האחרונות" (the server's `recent_bps`,
`reports._stamp_window`: the bytes of the last window of 10 s or more) and the cloner said "67MB/s" with "הקצב שנמדד בדיסק הזה" -- which
was `cloner_gui_pace`'s average since the first sample its kiosk saw: it counts the wait before the first byte and every pause since.
The mockup of 12/11 says it itself: "את חלון המהירות האחיד מ-#2980 המוקאפ לא פותר, כי זה חישוב ולא ציור".

`cloner_gui_window` (clonerwin.sh) keeps `$GUI_DIR/win.<dev>` = "epoch bytes rate" and replaces `_cg_rate` with the last closed window's
rate. Until the first window closes -- or when a window moved no byte -- the rate is the average, as before; the end (`eta`) stays the
average's (#3270: a stall slows it, it does not drop it). The window is the server's: a test keeps the two constants equal.

Negative control: clonergui.sh, guibridge.sh and clonerwin.sh back to main (the file does not exist there), tests kept -- every rate below
is the average since the anchor.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

from native import requires_native
from test_cloner_gui import BASH, PORTS, PRELUDE, env, posix, sh, target
from test_agent import AGENT

G = 1_000_000_000
JQ = requires_native("jq", ("bash", BASH), why="json_get reads the image name with jq")
LOAD = f". {posix(AGENT)}/lib/gui/clonerwin.sh; "


def _drawer(tmp_path: Path, *, win: str | None, cur: int, anchor_ago: int = 700, anchor_bytes: int = 1000) -> dict:
    """One cloner_gui_state with sda writing <cur> bytes of 20 GB; the average's anchor <anchor_ago> s ago at <anchor_bytes>; win.sda as given
    (a line with `{ago}` replaced by the epoch that many seconds ago; None = no file)."""
    run, gui = tmp_path / "run", tmp_path / "gui"
    run.mkdir(exist_ok=True); gui.mkdir(exist_ok=True)
    (run / "manifest.json").write_text('{"name":"Office 2024"}', newline="\n")
    (run / "response.json").write_text('{"schema":1}', newline="\n")
    target(run, "sda", "writing", 20 * G, 0, str(cur))
    now = int(time.time())
    (gui / "pace.sda").write_text(f"{now - anchor_ago} {anchor_bytes}\n", newline="\n")
    if win is not None:
        (gui / "win.sda").write_text(re.sub(r"\{(\d+)\}", lambda m: str(now - int(m.group(1))), win) + "\n", newline="\n")
    out = sh(env(run, gui) + PRELUDE + LOAD + PORTS + "cloner_gui_state")
    assert out.returncode == 0, out.stderr
    lines = (gui / "state").read_text(encoding="utf-8").splitlines()
    f = next(l for l in lines if l.startswith("drawer=1|sda|")).split("|")
    return {"rate": int(f[6]), "eta": int(f[7]), "win": (gui / "win.sda").read_text().split() if (gui / "win.sda").exists() else None,
            "now": now, "cur": cur, "avg_from": (cur - anchor_bytes), "anchor_ago": anchor_ago}


def _average(got: dict) -> set[int]:
    """The average since the anchor, for the seconds the run itself can take."""
    return {got["avg_from"] // dt for dt in range(got["anchor_ago"], got["anchor_ago"] + 4)}


@JQ
def test_a_closed_window_is_the_rate_not_the_average(tmp_path):
    base, rate = 50_000_000, 5_000_000                       # 5 MB/s in the last 12 s; the average since the anchor is ~0.23 MB/s
    got = _drawer(tmp_path, win=f"{{12}} {base}", cur=base + 12 * rate)
    window = {(got["cur"] - base) // dt for dt in (12, 13, 14)}
    assert got["rate"] in window, (got, window)
    assert got["rate"] not in _average(got), got
    assert got["win"] is not None and int(got["win"][1]) == got["cur"] and len(got["win"]) == 3, got["win"]   # the next window starts here, with this rate


@JQ
def test_an_open_window_keeps_the_last_closed_ones_rate(tmp_path):
    got = _drawer(tmp_path, win="{3} 1000 7000", cur=900_000)
    assert got["rate"] == 7000, got
    assert got["eta"] in {(20 * G - got["cur"]) // a for a in _average(got) if a}, got   # the end is the average's (#3270)


@JQ
def test_before_the_first_window_closes_the_rate_is_the_average_as_before(tmp_path):
    got = _drawer(tmp_path, win="{3} 1000", cur=900_000)
    assert got["rate"] in _average(got), got


@JQ
def test_a_window_that_moved_no_byte_has_no_rate_and_the_average_stays(tmp_path):
    got = _drawer(tmp_path, win="{15} 900000 7000", cur=900_000)      # the counter did not move for the whole window
    assert got["rate"] in _average(got), got
    assert got["win"] is not None and len(got["win"]) == 2, got["win"]  # the kept 7000 is gone: that window had none


@JQ
def test_a_counter_that_went_back_started_over_and_has_no_rate(tmp_path):
    got = _drawer(tmp_path, win="{15} 5000000 7000", cur=900_000)
    assert got["rate"] in _average(got), got


@JQ
def test_the_first_sight_of_a_drawer_opens_a_window(tmp_path):
    got = _drawer(tmp_path, win=None, cur=900_000)
    assert got["win"] is not None and int(got["win"][1]) == 900_000, got["win"]
    assert got["rate"] in _average(got), got


@JQ
def test_a_drawer_that_is_not_writing_drops_its_window(tmp_path):
    run, gui = tmp_path / "run", tmp_path / "gui"
    run.mkdir(); gui.mkdir()
    (run / "manifest.json").write_text('{"name":"Office 2024"}', newline="\n")
    (run / "response.json").write_text('{"schema":1}', newline="\n")
    (gui / "win.sda").write_text("1 1 5000\n", newline="\n")
    target(run, "sda", "done", 1000, 1000, "")
    out = sh(env(run, gui) + PRELUDE + LOAD + PORTS + "cloner_gui_state")
    assert out.returncode == 0, out.stderr
    assert not (gui / "win.sda").exists()


def test_the_window_is_the_servers_and_the_kiosk_loads_it():
    from server.agent import reports
    src = (Path(AGENT) / "lib/gui/clonerwin.sh").read_text(encoding="utf-8")
    assert re.search(r"CLONER_RATE_WINDOW_S:-(\d+)\}", src).group(1) == str(reports.RATE_WINDOW_S), "the cloner's window and the room screen's must be one"
    assert '. "$LIB_DIR/clonerwin.sh"' in (Path(AGENT) / "lib/gui/guibridge.sh").read_text(encoding="utf-8"), "gui_libs does not load clonerwin.sh"
    assert "cloner_gui_window" in (Path(AGENT) / "lib/gui/clonergui.sh").read_text(encoding="utf-8")
    # the load gate (test_every_lib_file_is_loaded_and_packed): imagesrv-agent sources every lib by name; gui_libs alone is not enough
    assert '. "$LIB_DIR/clonerwin.sh"' in (Path(AGENT) / "imagesrv-agent").read_text(encoding="utf-8"), "imagesrv-agent does not load clonerwin.sh"
