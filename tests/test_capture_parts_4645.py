"""#4645, slice 3 -- the capture (the build machine's "העברה לשרת") draws the partitions' strip of the local clone.

The server already holds the running capture's partition table (capture_detail.py); the build machine's screen got only the
percent and the sequence. Three links, each measured on the real code:

* the server: ``estimate`` (``/api/v1/agent/state`` ``task.estimate``) now carries ``partitions`` -- index, role, fs, size,
  used, state, done_bytes -- the table the console shows;
* the agent: ``gui_capture_parts`` (wavepartsgui.sh, called from guistate.sh) turns it into the same ``wave_part=`` records
  as the cloner (interfaces.md), and says nothing for a table that is not in shape;
* the screen: ``screen_progress`` draws the strip with lcbay.c's function, "✓ הועברה", not under 700px.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from server.library import capture_detail as cd
from test_agent import AGENT, BASH, posix
from test_agent_version import shell
from test_capture_detail import GB, part, row, targets
from test_cloner_gui import GUI, _build_gui
from test_failure_screen_1569 import GUI_BUILD

pytest.importorskip("fastapi")

MAP = [part(1, "done", 100 * GB // 1000, "esp", "vfat"), part(2, "reading", 150 * GB, "windows", "ntfs"), part(3, "waiting", 20 * GB, "recovery"),
       part(4, "waiting", 0, "swap", "swap")]


@pytest.fixture(autouse=True)
def _clean_samples():
    cd._samples.clear(); cd._first.clear()
    yield
    cd._samples.clear(); cd._first.clear()


def test_the_estimate_carries_the_partitions_table_with_the_bytes_done():
    e = cd.estimate(row("t", targets(MAP, blocks=(2, 500, 1000))), now=1000.0)
    assert [(p["index"], p["state"]) for p in e["partitions"]] == [(1, "done"), (2, "reading"), (3, "waiting"), (4, "waiting")]
    assert e["partitions"][1]["done_bytes"] == 75 * GB and e["partitions"][0]["done_bytes"] == 100 * GB // 1000
    assert set(e["partitions"][0]) == {"index", "role", "fs", "size_bytes", "used_bytes", "state", "done_bytes"}


# --- the agent -----------------------------------------------------------------------------------------------------

TASK = {"id": "t", "type": "capture", "state": "running", "disk": "sda", "name": "img", "error": None, "bytes_written": 1_000, "bytes_total": None}


def _records(tmp_path, partitions) -> list[str]:
    est = {"pct": 40, "eta_s": 60, "phase": "read", "partition_seq": 2, "partitions_total": 3, "partitions": partitions}
    (tmp_path / "station-input.json").write_text(json.dumps({"known": True, "name": "build", "disks": [], "task": dict(TASK, estimate=est),
                                                             "server_version": "v0.1.0"}))
    (tmp_path / "mode").write_text("build\n")
    out = shell(tmp_path, f'''
RUN_DIR={posix(tmp_path)!r}; GUI_DIR=$RUN_DIR
. {posix(AGENT / 'lib/gui/guistate.sh')!r}
. {posix(AGENT / 'lib/gui/askgui.sh')!r}
. {posix(AGENT / 'lib/gui/wavepartsgui.sh')!r}
AGENT_VERSION=v0.1.0
http_get() {{ cat {posix(tmp_path / 'station-input.json')!r}; }}
class_deploy_on() {{ return 1; }}
tools_on() {{ return 1; }}
gui_shrink_state() {{ :; }}
disk_slot_records() {{ :; }}
gui_state
''')
    assert out.returncode == 0, out.stderr
    return [ln for ln in (tmp_path / "state").read_text().splitlines() if ln.startswith("wave_part=")]


def _table(*rows):
    return [{"index": i, "role": r, "fs": fs, "size_bytes": z, "used_bytes": u, "state": st, "done_bytes": d} for i, r, fs, z, u, st, d in rows]


GOOD = _table((1, "esp", "vfat", 100, 32, "done", 32), (2, "windows", "ntfs", 1000, 800, "reading", 200), (3, "recovery", "ntfs", 500, 100, "waiting", 0),
              (4, "swap", "swap", 400, None, "waiting", None))


@requires_native(("bash", BASH), "jq")
def test_the_table_becomes_wave_part_records_like_the_cloners(tmp_path):
    assert _records(tmp_path, GOOD) == [
        "wave_part=1|EFI|vfat|32|100|done|32|32",
        "wave_part=2|Windows|ntfs|800|1000|copy|200|800",
        "wave_part=3|Recovery|ntfs|100|500|wait|0|100",
        "wave_part=4|swap|swap|0|400|wait|0|",                # written, not read: done only when every other partition is
    ]


@requires_native(("bash", BASH), "jq")
def test_the_swap_is_done_once_every_other_partition_is(tmp_path):
    done = [dict(p, state="done", done_bytes=p["used_bytes"]) for p in GOOD[:3]] + GOOD[3:]
    assert _records(tmp_path, done)[3] == "wave_part=4|swap|swap|0|400|done|0|"


@requires_native(("bash", BASH), "jq")
def test_an_unmeasured_partition_is_minus_one_and_a_table_out_of_shape_is_unsaid(tmp_path):
    unmeasured = _table((1, "windows", "ntfs", 1000, None, "reading", None))
    assert _records(tmp_path, unmeasured) == ["wave_part=1|Windows|ntfs|-1|1000|copy|0|"]
    bad_state = [dict(GOOD[0], state="going")] + GOOD[1:]
    negative = [dict(GOOD[0], done_bytes=-5)] + GOOD[1:]
    (tmp_path / "a").mkdir()
    assert _records(tmp_path / "a", bad_state) == []
    (tmp_path / "b").mkdir()
    assert _records(tmp_path / "b", negative) == []
    (tmp_path / "c").mkdir()
    assert _records(tmp_path / "c", []) == []


# --- the screen ----------------------------------------------------------------------------------------------------

CAPTURE = """task=running
task_name=Office 2024
task_disk=sda
bytes=21500000000
pct=42
pct_est=1
message=x|y
wave_part=1|EFI|vfat|32000000|100000000|done|32000000|32000000
wave_part=2|Windows|ntfs|18900000000|85000000000|copy|7000000000|18900000000
wave_part=3|Recovery|ntfs|610000000|1000000000|wait|0|610000000
"""


@pytest.fixture(scope="module")
def gui_bin(tmp_path_factory):
    return _build_gui(tmp_path_factory.mktemp("gui"))


def _said(binary: Path, tmp_path: Path, state: str, size: str) -> list[str]:
    st = tmp_path / "state.txt"
    st.write_text(state, encoding="utf-8", newline="\n")
    log = tmp_path / "text.log"
    env = dict(os.environ, IMAGESRV_GUI_TEXTLOG=str(log))
    if (GUI / "fonts.conf").exists():
        env["FONTCONFIG_FILE"] = str(GUI / "fonts.conf")
    run = subprocess.run([str(binary), "--png", posix(tmp_path / "c"), "--size", size, "--mac", "3C:52:82:A1:00:1F", "--ip", "10.10.10.31",
                          "--state", posix(st)], capture_output=True, text=True, timeout=120, env=env, stdin=subprocess.DEVNULL)
    assert run.returncode == 0, run.stderr[-2000:]
    lines = log.read_text(encoding="utf-8").splitlines()
    start = lines.index("@@ progress-light")
    return lines[start + 1:next((i for i in range(start + 1, len(lines)) if lines[i].startswith("@@ ")), len(lines))]


@GUI_BUILD
def test_the_capture_card_draws_the_strip(gui_bin, tmp_path):
    said = _said(gui_bin, tmp_path, CAPTURE, "1280x800")
    text = "\n".join(said)
    assert "1 · EFI" in said and "2 · Windows" in said and "3 · Recovery" in said, text
    assert said.count("✓ הועברה") == 1 and "37%" in said and "ממתינה" in said, text


@GUI_BUILD
def test_the_capture_card_without_records_or_on_a_small_screen_has_no_strip(gui_bin, tmp_path):
    plain = CAPTURE.split("wave_part=")[0]
    assert not any(" · EFI" in s for s in _said(gui_bin, tmp_path, plain, "1280x800")), "no records"
    (tmp_path / "s").mkdir()
    assert not any(" · EFI" in s for s in _said(gui_bin, tmp_path / "s", CAPTURE, "800x600")), "H < 700"
