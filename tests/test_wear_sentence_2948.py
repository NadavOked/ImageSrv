"""#2948 (third slice, Nadav 01/12, mock-up bundle B item 6) -- ONE sentence about how worn an orange SSD is, in three places.

"שחיקה 93% — עומד להיכשל. כמקור: חלון הודעה. כיעד: מותר." replaces the old "הדיסק שחוק — 90% או יותר" (no figure, no
word about what is allowed) in:

* the agent (`smart.sh`'s words, now `smartwords.sh`): `smart_reason_he ssd_worn <figure>` and the orange note of a disk
  written without asking (`smart_note_he`);
* the console's disks tab (`smartWearHe`, `console.js`; the node test is `wear_sentence_2948.test.cjs`);
* the cloner's GUI: the SMART warning window of the local clone (`smart_reason_text_w`), fed by `lc_disk` field 20.

The figure is the agent's (`smart_wear_pct`, slice 1) and reaches the GUI through `$LC/inv/<dev>.wear` -> `lc_disk` field 20.
**Not measured is not 0** (principle 5): no figure -> the old words, never "שחיקה 0%". The threshold stays 90% (Nadav 15/11).

Negative control: smartwords.sh, smartgate.sh, lcinv.sh, lcgui.sh and the GUI sources back to main -> no sentence, no field 20.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from agentlib import flat_lib
from console_src import console_js
from test_cloner_gui import BASH, GUI, posix
from test_lc_orange_source_2017 import DRIVER, FITS
from test_writemark_1798 import LCINV, _stub, rc_of, sh

REPO = Path(__file__).resolve().parent.parent
AGENT = REPO / "agent"
LIB = flat_lib()
SENTENCE = "שחיקה {n}% — עומד להיכשל. כמקור: חלון הודעה. כיעד: מותר."
OLD = "הדיסק שחוק — 90% או יותר"
needs_bash = pytest.mark.skipif(BASH is None, reason="bash נדרש לסוכן ה-POSIX")


def utf8(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --- the agent -----------------------------------------------------------------------------------------------------


@needs_bash
@pytest.mark.parametrize("args,want", [
    ("ssd_worn 93", SENTENCE.format(n=93)),
    ("ssd_worn 100", SENTENCE.format(n=100)),
    ("ssd_worn", OLD),            # not measured -> the old words, never a made-up figure
    ("ssd_worn ''", OLD),
    ("ssd_worn abc", OLD),
    ("ssd_worn 9x", OLD),
    ("hot 93", "הדיסק התחמם בכתיבה בסבב הקודם"),   # the figure belongs to ssd_worn alone
])
def test_the_agent_says_the_sentence_only_with_a_measured_figure(args, want):
    out = sh(f'SMART_RO_HE=x; . {posix(LIB / "smartwords.sh")}; smart_reason_he {args}')
    assert out.strip() == want, out


@needs_bash
@pytest.mark.parametrize("measured,want", [("93", SENTENCE.format(n=93)), ("", OLD), ("junk", OLD)])
def test_the_orange_note_of_a_written_disk_carries_it(measured, want):
    """smart_note_he warn ssd_worn <disk>: the note a target keeps ("written without asking", #2042)."""
    out = sh(f'SMART_RO_HE=x; . {posix(LIB / "smartwords.sh")}; . {posix(LIB / "smartgate.sh")}; '
             f'smart_wear_pct() {{ [ "$1" = sda ] && echo "{measured}"; }}; smart_note_he warn ssd_worn sda')
    assert out.strip() == f"SMART: {want}", out


@needs_bash
def test_a_wear_figure_that_cannot_be_read_leaves_the_old_words():
    out = sh(f'SMART_RO_HE=x; . {posix(LIB / "smartwords.sh")}; . {posix(LIB / "smartgate.sh")}; '
             'smart_wear_pct() { return 1; }; smart_note_he warn ssd_worn sda')
    assert out.strip() == f"SMART: {OLD}", out


def _inventory(tmp_path: Path, smart_reason: str, wear: str | None) -> tuple[list[str], str | None]:
    """lc_inv_disk of one disk whose SMART reason is `smart_reason`; `wear` = what smart_wear_pct prints (None = rc 1)."""
    box = tmp_path / "sda"
    (box / "stubs").mkdir(parents=True)
    (box / "lc" / "inv").mkdir(parents=True)
    (box / "name.1").write_text("EFI system partition\n", encoding="utf-8", newline="\n")
    figure = "return 1" if wear is None else f"echo '{wear}'"
    out = sh(_stub(box) + f'export PATH="$(cd {posix(box)!r}/stubs && pwd):$PATH" RUN_DIR={posix(box)!r} '
             f'DEVROOT={posix(box)}/dev SYSROOT={posix(box)} LOG_FILE={posix(box)}/log LC={posix(box)}/lc; '
             f'mkdir -p "$LC/inv"; log() {{ :; }}; . {posix(AGENT)}/lib/core/common.sh; '
             f'. {posix(AGENT)}/lib/localclone/lcinv.sh; . {posix(AGENT)}/lib/restore/writemark.sh; ' + LCINV
             + f'smart_probe() {{ echo warn; }}; smart_field() {{ echo {smart_reason}; }}; smart_wear_pct() {{ {figure}; }}; '
             'lc_inv_disk sda > "$LC/inv/sda.line"; cat "$LC/inv/sda.line"')
    wear_file = box / "lc" / "inv" / "sda.wear"
    return out.strip().splitlines()[-1].split("|"), (wear_file.read_text(encoding="utf-8").strip() if wear_file.exists() else None)


@needs_bash
@pytest.mark.parametrize("reason,wear,want", [
    ("ssd_worn", "93", "93"),
    ("ssd_worn", None, ""),         # smart_wear_pct failed: not measured
    ("ssd_worn", "", ""),
    ("hot_now", "93", ""),          # only the wear reason carries a figure
])
def test_the_inventory_writes_the_figure_for_the_screen(tmp_path, reason, wear, want):
    line, got = _inventory(tmp_path, reason, wear)
    assert line[6] == reason, line
    assert got == want, (got, line)


@needs_bash
def test_the_kiosk_carries_it_as_lc_disk_field_20(tmp_path):
    lc = tmp_path / "lc"
    (lc / "inv").mkdir(parents=True)
    (lc / "inv" / "sdb.line").write_text("2|sdb|M|S|1000|warn|ssd_worn|Windows|4|10|900|1|\n", encoding="utf-8", newline="\n")
    (lc / "inv" / "sdb.wear").write_text("93\n", newline="\n")
    (lc / "screen").write_text("local\n", newline="\n")
    gui = tmp_path / "gui"
    gui.mkdir()
    out = sh(f'export RUN_DIR={posix(tmp_path)!r} GUI_DIR={posix(gui)!r} LC={posix(lc)!r}; log() {{ :; }}; '
             f'. {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/localclone/lcgui.sh; '
             'gui_header_state() { :; }; gui_hello_state() { :; }; drawer_slots_refresh() { :; }; '
             'disk_drawer() { echo "2|SATA 1"; }; lc_gui_state; echo "rc=$?"')
    assert rc_of(out) == "rc=0", out
    (line,) = [l for l in (gui / "state").read_text(encoding="utf-8").splitlines() if l.startswith("lc_disk=")]
    fields = line[len("lc_disk="):].split("|")
    assert len(fields) == 20 and fields[19] == "93" and fields[6] == "ssd_worn", fields


# --- the same sentence in the console and the GUI ----------------------------------------------------------------


def test_the_three_places_say_the_same_sentence():
    """Parity (read from the sources): the agent's printf, the console's template literal, the GUI's snprintf."""
    words = utf8(LIB / "smartwords.sh")
    console = "\n".join(utf8(p) for p in (REPO / "server" / "static").glob("console*.js"))
    gui = utf8(GUI / "src" / "screens_rounds.c")
    tail = "— עומד להיכשל. כמקור: חלון הודעה. כיעד: מותר."
    assert f"שחיקה %s%% {tail}" in words
    assert f"שחיקה ${{pct}}% {tail}" in console
    assert f"שחיקה %d%% {tail}" in gui
    # the old words stay only as the "not measured" fallback of each place
    assert OLD.replace("%", "%%") in words and OLD in gui


def test_the_old_sentence_is_not_the_only_one_left():
    """The three tables of reason words (agent / console / GUI) still know ssd_worn without a figure."""
    assert "ssd_worn" in utf8(GUI / "src" / "screens_rounds.c")
    assert "ssd_worn" in console_js()   # #2475: the console is several files now


# --- the GUI window, through the real parser and dialog -----------------------------------------------------------


def _wear_driver(tmp_path: Path) -> Path:
    src = DRIVER.replace('printf("@ focus=%d\\n", a.lcu.focus);', 'printf("@ focus=%d\\n@ reason=%s\\n", a.lcu.focus, a.sdlg.reason);')
    assert src != DRIVER, "the driver of #2017 changed -- take its reason line again"
    (tmp_path / "driver.c").write_text(src, newline="\n")
    srcs = subprocess.run(["make", "-s", "-f", "Makefile", "print-gui-src"], cwd=str(GUI), capture_output=True,
                          text=True, stdin=subprocess.DEVNULL).stdout.split()
    srcs = [posix(GUI / s) for s in srcs if not s.endswith("main.c")]
    build = subprocess.run([BASH, "-c", 'cc -O1 -std=c11 -D_GNU_SOURCE -I"$1/src" $(pkg-config --cflags pangocairo cairo libdrm) '
                            '-o "$2" "$3" ${@:4} $(pkg-config --libs pangocairo cairo libdrm) -lm',
                            "_", posix(GUI), posix(tmp_path / "drv"), posix(tmp_path / "driver.c"), *srcs],
                           capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr
    return tmp_path / "drv"


@pytest.fixture(scope="module")
def wear_driver(tmp_path_factory) -> Path:
    return _wear_driver(tmp_path_factory.mktemp("weardrv"))


def _window_reason(driver: Path, tmp_path: Path, tail: str) -> str:
    """Drawer 3 is an orange ssd_worn source; `tail` is what follows the `why` field of its lc_disk line (drawer ... wear)."""
    state = ("lc_screen=local\nlc_inv=done\nlc_phase=idle\n"
             "lc_disk=1|sda|Samsung|S1|500107862016|ok|ok|Windows|3|212000000000|500107862016|1|\n"
             "lc_disk=2|sdb|WDC|S2|500107862016|ok|ok|Ubuntu|2|38000000000|500107862016|1|\n"
             f"lc_disk=3|sdc|Crucial|S3|480103981056|warn|ssd_worn|Windows|4|148600000000|480103981056|1|{tail}\n" + FITS)
    path = tmp_path / "state.txt"
    path.write_text(state, encoding="utf-8", newline="\n")
    run = subprocess.run([str(driver), posix(path), "NEXT"], capture_output=True, text=True, encoding="utf-8", timeout=120,
                         stdin=subprocess.DEVNULL, env=dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf")))
    assert run.returncode == 0, run.stderr
    (reason,) = [l[len("@ reason="):] for l in run.stdout.splitlines() if l.startswith("@ reason=")]
    return reason


# 13 why, 14 drawer, 15 conn, 16 mark, 17 hw, 18 name, 19 hw words, 20 wear
@pytest.mark.parametrize("wear,want", [
    ("93", SENTENCE.format(n=93)),
    ("100", SENTENCE.format(n=100)),
    ("", OLD),            # not measured
    ("0", OLD),           # 0 is not a figure of an orange wear disk
    ("101", OLD),
    ("9x3", OLD),
    ("-5", OLD),
    ("1234", OLD),
])
def test_the_gui_window_says_the_figure_or_the_old_words(wear_driver, tmp_path, wear, want):
    assert _window_reason(wear_driver, tmp_path, f"|3|SATA 2|||||{wear}") == want


def test_an_agent_that_says_no_field_20_is_the_old_words(wear_driver, tmp_path):
    assert _window_reason(wear_driver, tmp_path, "|3|SATA 2||||") == OLD


def test_the_sentence_never_leaks_to_another_reason():
    """smart_reason_text_w gives the figure to ssd_worn alone (read from the source)."""
    src = utf8(GUI / "src" / "screens_rounds.c")
    body = src[src.index("const char *smart_reason_text_w"):src.index("const char *smart_reason_text(const char *reason)")]
    assert re.search(r'strcmp\(reason, "ssd_worn"\)', body) and "wear >= 1 && wear <= 100" in body
