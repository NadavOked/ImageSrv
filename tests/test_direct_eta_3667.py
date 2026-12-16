"""#3667 (G3): the time left of the build machine's direct send is the server's number, not a sum the GUI makes.

Until here the cloner screen of the build machine, in the stage where no cloner has reported a drawer yet (the source-only
stage of #2984), divided its own clock by the block percent (`native-gui/src/screens_cloner.c`). The server now says it
(`task.estimate.eta_s` of `/api/v1/agent/state`, `capture_detail.direct_estimate`), `guistate.sh` hands it over as
`cap_eta_s`, and the screen only shows it. Nothing the operator sees changes: the same words, from another place.

Three layers, each measured on the real code: the server's function and its answer, the state records, and the screen's text.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from native import requires_native
from server.library import capture_detail as cd
from test_agent import BASH, posix
from test_capture import setup_build_machine
from test_capture_estimate_2974 import TASK, _gui_records
from test_cloner_gui import GUI, _pkgconfig

pytest.importorskip("fastapi")

NOW = 1_800_000_000.0
STARTED = datetime.fromtimestamp(NOW - 300, timezone.utc).isoformat(timespec="seconds")
HALF = {"partition": 3, "blocks_read": 500, "blocks_total": 1000}


def row(**over):
    base = {"type": "direct_send", "state": "running", "started_at": STARTED,
            "targets_json": json.dumps([{"dev": "sda", "state": "waiting", "source_progress": HALF}])}
    return {**base, **over}


# --- the server's function ------------------------------------------------------------------------

def test_half_read_after_five_minutes_is_five_minutes_left():
    assert cd.direct_estimate(row(), now=NOW) == {"eta_s": 300, "eta_range_s": {"low_s": 234, "high_s": 492}}


def test_the_figure_follows_the_same_sum_the_gui_made():
    # 25% in 300 s: 300 * 75 / 25 = 900. The percent is the block percent of the partition being read, rounded down.
    quarter = json.dumps([{"dev": "sda", "source_progress": {"partition": 1, "blocks_read": 259, "blocks_total": 1000}}])
    assert cd.direct_estimate(row(targets_json=quarter), now=NOW) ["eta_s"] == 300 * 75 // 25
    done = json.dumps([{"dev": "sda", "source_progress": {"partition": 1, "blocks_read": 1000, "blocks_total": 1000}}])
    assert cd.direct_estimate(row(targets_json=done), now=NOW) == {"eta_s": 0}, "all read: nothing left, said as 0, and no range around 0"


@pytest.mark.parametrize("over", [
    {"started_at": datetime.fromtimestamp(NOW - 9, timezone.utc).isoformat(timespec="seconds")},   # before DIRECT_ETA_MIN_S
    {"started_at": None},                                                                           # no first report yet
    {"started_at": "yesterday"},
    {"started_at": "2026-12-01T10:00:00"},                                                          # no zone: not a clock we can read
    {"targets_json": json.dumps([{"dev": "sda", "state": "waiting"}])},                             # no block count
    {"targets_json": json.dumps([{"dev": "sda", "source_progress": {"partition": 1, "blocks_read": 0, "blocks_total": 9}}])},
    {"state": "pending"}, {"state": "done"}, {"type": "capture"},
])
def test_no_figure_is_not_measured_never_zero(over):
    assert cd.direct_estimate(row(**over), now=NOW) is None


def test_a_row_without_the_column_is_not_measured():
    gone = row()
    del gone["started_at"]
    assert cd.direct_estimate(gone, now=NOW) is None


# --- /api/v1/agent/state ---------------------------------------------------------------------------

def _direct(server, mac, started_ago):
    started = (datetime.now(timezone.utc) - timedelta(seconds=started_ago)).isoformat(timespec="seconds")
    conn = server["ctx"].conn
    conn.execute(
        "INSERT INTO tasks (id, mac, type, disk, image_id, name, state, created_by, created_at, updated_at, token,"
        " started_at, targets_json) VALUES ('tsk_d3667', ?, 'direct_send', 'sda', 'live', 'n', 'running', 'admin', 'x', 'x',"
        " ?, ?, ?)", (mac, "t" * 48, started, json.dumps([{"dev": "sda", "state": "waiting", "source_progress": HALF}])))
    conn.commit()
    return server["anon"].get(f"/api/v1/agent/state?mac={mac}").json()["task"]


def test_the_agent_state_of_a_running_direct_send_carries_its_time_left(server):
    mac = setup_build_machine(server)
    task = _direct(server, mac, 300)
    assert task["type"] == "direct_send"
    assert 298 <= task["estimate"]["eta_s"] <= 303 and set(task["estimate"]) == {"eta_s", "eta_range_s"}, task["estimate"]
    assert task["estimate"]["eta_range_s"]["low_s"] < task["estimate"]["eta_s"] < task["estimate"]["eta_range_s"]["high_s"]


def test_in_its_first_seconds_the_agent_state_says_nothing_about_the_time_left(server):
    mac = setup_build_machine(server)
    assert _direct(server, mac, 2)["estimate"] is None


# --- guistate.sh: the records ---------------------------------------------------------------------

@requires_native(("bash", BASH), "jq")
def test_the_state_records_carry_the_time_left_and_the_block_percent(tmp_path):
    task = dict(TASK, type="direct_send", source_progress=HALF, estimate={"eta_s": 600})
    lines = _gui_records(tmp_path, task)
    for want in ("task_direct=1", "cap_eta_s=600", "pct=50", "partition=3"):
        assert want in lines, (want, lines)
    assert "pct_est=1" not in lines, "the percent of the partition is not an estimate of the whole send"


@requires_native(("bash", BASH), "jq")
def test_the_state_records_carry_the_servers_range_and_none_without_it(tmp_path):
    task = dict(TASK, type="direct_send", source_progress=HALF, estimate={"eta_s": 600, "eta_range_s": {"low_s": 468, "high_s": 985}})
    assert "cap_eta_range=468|985" in _gui_records(tmp_path, task)
    for bad in (None, {}, {"low_s": None, "high_s": 9}, "x"):
        task["estimate"] = {"eta_s": 600, "eta_range_s": bad}
        assert not any(l.startswith("cap_eta_range=") for l in _gui_records(tmp_path, task)), bad


# --- the screen -----------------------------------------------------------------------------------

DRIVER = r'''
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "lcui.h"
#include "state.h"
#include "text.h"
int app_typing_lang(const App *a) { (void)a; return LANG_NONE; }
void winpw_set_run(App *a) { (void)a; }  /* main.c is not linked; winpw_dlg.c (#5030) calls it */
Text __real_text_make(cairo_t *cr, Font font, double px, int weight, const char *utf8, int width_px, Dir dir);
Text __wrap_text_make(cairo_t *cr, Font font, double px, int weight, const char *utf8, int width_px, Dir dir) {
    if (utf8) printf("text=%s\n", utf8);
    return __real_text_make(cr, font, px, weight, utf8, width_px, dir);
}
int main(int argc, char **argv) {
    static App a; a.theme = &THEME_LIGHT;
    FILE *f = fopen(argv[1], "r"); if (!f) return 2;
    state_parse(&a.st, f); fclose(f);
    a.direct_t0 = (long long)time(NULL) - 300;   /* five minutes in: the clock the screen used to divide by the percent */
    app_route(&a);
    cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, 1280, 800);
    cairo_t *cr = cairo_create(s); app_draw(&a, cr, 1280, 800); cairo_destroy(cr);
    printf("@ screen %d cloner %d\n", a.screen, SCREEN_CLONER);
    cairo_surface_destroy(s);
    return 0;
}
'''
SEND = ("task=running\ntask_name=\ntask_disk=sda\ntask_direct=1\nbytes=40000000000\npct=50\npartition=3\n"
        "machine_name=BUILD1\ncloner=Win11-Lab\nrb_mode=full\ncused=sda|256060514304|-1\n")

NATIVE = requires_native(("cc", shutil.which("cc") or shutil.which("gcc")),
                         ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")), ("bash", BASH),
                         why="native-gui נבנה על המעבדה בלבד")


@pytest.fixture(scope="module")
def driver(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("directeta3667")
    (d / "driver.c").write_text(DRIVER, newline="\n")
    srcs = subprocess.run(["make", "-s", "-f", "Makefile", "print-gui-src"], cwd=str(GUI), capture_output=True,
                          text=True, stdin=subprocess.DEVNULL, timeout=30).stdout.split()
    srcs = [str(GUI / s) for s in srcs if not s.endswith("main.c")]
    build = subprocess.run([BASH, "-c", 'cc -O1 -Wall -Wextra -std=c11 -D_GNU_SOURCE -I"$1/src" $(pkg-config --cflags pangocairo cairo libdrm) '
                            '-Wl,--wrap=text_make -o "$2" "$3" ${@:4} $(pkg-config --libs pangocairo cairo libdrm) -lm',
                            "_", posix(GUI), posix(d / "drv"), posix(d / "driver.c"), *srcs],
                           capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr
    return d / "drv"


def _texts(driver: Path, tmp_path: Path, state: str) -> list[str]:
    src = tmp_path / "state.txt"
    src.write_text(state, encoding="utf-8", newline="\n")
    r = subprocess.run([str(driver), posix(src)], capture_output=True, text=True, encoding="utf-8", timeout=120,
                       env=dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf")), stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    head = next(l for l in r.stdout.splitlines() if l.startswith("@ screen"))
    assert head.split()[2] == head.split()[4], f"not the cloner's screen: {head}"
    return [l[len("text="):] for l in r.stdout.splitlines() if l.startswith("text=")]


@NATIVE
def test_the_screen_shows_the_servers_time_left_not_its_own(driver, tmp_path):
    # its own clock says 300 s in at 50%: five minutes. The server says ten, and the screen says what the server said.
    texts = _texts(driver, tmp_path, SEND + "cap_eta_s=600\n")
    assert "כ-10 דק' נותרו" in texts, texts
    assert "כ-5 דק' נותרו" not in texts, texts


@NATIVE
def test_without_the_servers_figure_the_screen_says_it_was_not_measured(driver, tmp_path):
    texts = _texts(driver, tmp_path, SEND)
    assert "הזמן שנותר טרם נמדד" in texts, texts
    assert not any("נותרו" in t and "דק'" in t for t in texts), texts


@NATIVE
def test_the_screen_says_the_servers_range_like_the_room_does(driver, tmp_path):
    # 600 s: the server's range 468..985 s = "7 עד 17" (low end down, high end up), not the figure "כ-10 דק' נותרו"
    texts = _texts(driver, tmp_path, SEND + "cap_eta_s=600\ncap_eta_range=468|985\n")
    assert "נותרו בערך 7 עד 17 דקות" in texts, texts
    assert "כ-10 דק' נותרו" not in texts, texts


@NATIVE
def test_a_range_that_does_not_read_is_the_figure_as_it_was(driver, tmp_path):
    texts = _texts(driver, tmp_path, SEND + "cap_eta_s=600\ncap_eta_range=900|100\n")
    assert "כ-10 דק' נותרו" in texts, texts
    assert not any("בערך" in t for t in texts), texts
