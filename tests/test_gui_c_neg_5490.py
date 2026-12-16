"""#5490 -- the negative control of native-gui/src/screens_photorec.c (the photorec wizard).

`test_native_gui_photorec_wizard_2804.py` drives the real `handle()` and reads the wizard's state
(step, the six-field argument, the options that are not clickable). It never reads what the screen SAYS,
where the hit rectangles ARE, which row the keyboard stands on, or the screens it only reaches by a
result, a resume record or a different size. A one-line mutation of those lines stayed green.

This file runs the same binary (the 2804 driver, plus three things in the report: the focused row, the
hit rectangles of the wizard, and a mark between draws) and asserts on:

* the text of the LAST draw (IMAGESRV_GUI_TEXTLOG, cut at the mark), so "what the screen says" is read;
* the rectangles of the hits (a click on the centre of a rectangle is what the pointer does);
* the keyboard: the row it stands on after each key;
* the result screen for each rc, the resume screen, the compact size (960x540), no disks, no partition list.

Not covered, on purpose: colours, borders, the hover look and the focus ring are pixels, and this driver
reads text and rectangles, not pixels (the same line stays as "what was not checked" in the PR).
Lab only: there is no compiler on Windows (GUI_TOOLS).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
from test_native_gui_photorec_wizard_2804 import DEST, DRIVER_W, PARTS_P, PREV, TOOLS_P
from test_native_gui_toolbox_649 import BUILD, GUI, GUI_SRC_DIR, _run
from test_shrink_gui import GUI_TOOLS

#: the 2804 driver, and: a size from the environment, a mark in the text log at every draw,
#: the focused row, and the rectangle of every wizard hit.
_SIZE = r'''
static int dw = 1280, dh = 800;
__attribute__((constructor)) static void set_size(void) {
    const char *w = getenv("PRW_W"), *h = getenv("PRW_H");
    if (w) dw = atoi(w);
    if (h) dh = atoi(h);
}
static void mark_draw(void) {
    const char *p = getenv("IMAGESRV_GUI_TEXTLOG");
    FILE *f = p && p[0] ? fopen(p, "a") : NULL;
    if (f) { fputs("@@DRAW\n", f); fclose(f); }
}
static void draw(App *a) {
    mark_draw();
    cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, dw, dh);
    cairo_t *cr = cairo_create(s); app_draw(a, cr, dw, dh); cairo_destroy(cr); cairo_surface_destroy(s);
}
'''
_REPORT = r'''
    printf("# prw2 row=%%d kbd=%%d\n", a->prw.row, a->prw.kbd);
    for (int i = 0; i < a->nhits; i++)
        if (a->hits[i].id >= HIT_PRW_ROW && a->hits[i].id <= HIT_PRW_AGAIN)
            printf("# hit %%d %%.1f %%.1f %%.1f %%.1f\n", a->hits[i].id, a->hits[i].r.x, a->hits[i].r.y, a->hits[i].r.w, a->hits[i].r.h);
'''
_OLD_DRAW = DRIVER_W[DRIVER_W.index("static void draw(App *a) {"):DRIVER_W.index("static int has_hit")]
DRIVER_X = (DRIVER_W.replace(_OLD_DRAW, _SIZE, 1)
            .replace("    fflush(stdout);\n}\nstatic int click", _REPORT + "    fflush(stdout);\n}\nstatic int click", 1))


@pytest.fixture(scope="module")
def drv(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("prw5490-drv")
    (d / "drv.c").write_text(DRIVER_X % {"main_c": (GUI_SRC_DIR / "main.c").as_posix()}, encoding="utf-8")
    srcs = subprocess.run(["make", "-s", "-C", str(GUI), "print-gui-src"],
                          capture_output=True, text=True, timeout=60, check=True, stdin=subprocess.DEVNULL).stdout.split()
    others = [str(GUI / s) for s in srcs if s != "src/main.c"]
    pk = subprocess.run(["pkg-config", "--cflags", "--libs", "pangocairo", "cairo", "libdrm"],
                        capture_output=True, text=True, timeout=60, check=True, stdin=subprocess.DEVNULL).stdout.split()
    cc = shutil.which("cc") or shutil.which("gcc") or "cc"
    build = subprocess.run([cc, "-O1", "-std=c11", "-D_GNU_SOURCE", f"-I{GUI_SRC_DIR}", "-o", str(d / "drv"),
                            str(d / "drv.c"), *others, *pk, "-lm"],
                           capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL, check=False)
    assert build.returncode == 0, build.stderr[-3000:]
    return d / "drv"


OPEN = ["f3", "click:tile6", "click:tool7"]      # the toolbox, "שחזור קבצים", photorec
ONE_DISK = "menu_tools=1\nmachine_name=BUILD-01\ndisk=sda|Samsung SSD 870 EVO 500GB|500107862016|1|0\n"
NO_DISK = "menu_tools=1\nmachine_name=BUILD-01\n"
#: sda is in drawer 2 (its label is "דיסק 2", the model is a line of its own); sdb has no slot
DRAWER = ("menu_tools=1\nmachine_name=BUILD-01\ndisk=sda|Samsung SSD 870 EVO 500GB|500107862016|1|2\n"
          "disk=sdb|WDC WD5000AAKX|500107862016|1|0\n")
SDA_WIN = ["click:row0", "click:row5"]           # disk sda, then partition sda3 "Windows" (ntfs)
TO_FS = [*OPEN, *SDA_WIN, "click:prw-next"]
TO_TYPES = [*TO_FS, "click:prw-next"]
TO_OPTS = [*TO_TYPES, "click:prw-next"]
TO_DEST = [*TO_OPTS, "click:prw-next"]
TO_RUN = [*TO_DEST, "click:prw-next"]


@dataclass
class R:
    out: list[str]
    log: list[str]

    @property
    def draw(self) -> list[str]:
        """the texts of the last draw."""
        i = max(k for k, line in enumerate(self.log) if line == "@@DRAW")
        return self.log[i + 1:]

    @property
    def rows(self) -> list[dict[str, str]]:
        rows = []
        for line in self.out:
            if line.startswith("# prw "):
                arg = line[line.index("arg=[") + 5:-1]
                row = dict(kv.split("=", 1) for kv in line[6:line.index(" arg=[")].split())
                row["arg"] = arg
                rows.append(row)
        return rows

    @property
    def last(self) -> dict[str, str]:
        return self.rows[-1]

    @property
    def row(self) -> int:
        return int([line for line in self.out if line.startswith("# prw2 ")][-1].split("row=")[1].split()[0])

    @property
    def kbd(self) -> int:
        return int([line for line in self.out if line.startswith("# prw2 ")][-1].split("kbd=")[1])

    @property
    def hits(self) -> dict[int, tuple[float, float, float, float]]:
        """the hits of the last draw, by id (a report line is printed after every draw: the last block)."""
        block: dict[int, tuple[float, float, float, float]] = {}
        for line in self.out:
            if line.startswith("@ "):
                block = {}
            elif line.startswith("# hit "):
                p = line.split()
                block[int(p[2])] = (float(p[3]), float(p[4]), float(p[5]), float(p[6]))
        return block

    @property
    def sent(self) -> list[str]:
        return [e for e in self.out if e.startswith("tool-")]


def go(drv, tmp_path, *actions, state=BUILD, parts=PARTS_P, files=None, size=None, tools=TOOLS_P):
    tmp_path.mkdir(parents=True, exist_ok=True)
    for name, text in (files or {}).items():
        (tmp_path / name).write_text(text, encoding="utf-8", newline="\n")
    log = tmp_path / "text.log"
    log.write_text("", encoding="utf-8")
    saved = {k: os.environ.get(k) for k in ("PRW_W", "PRW_H")}
    try:
        if size:
            os.environ["PRW_W"], os.environ["PRW_H"] = str(size[0]), str(size[1])
        else:
            os.environ.pop("PRW_W", None)
            os.environ.pop("PRW_H", None)
        out = _run(drv, tmp_path, state, *actions, signed=True, tools=tools, parts=parts, textlog=log)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return R(out, log.read_text(encoding="utf-8").splitlines())


def step_row(r: R) -> list[tuple[str, str]]:
    """(word, mark) of the numbered steps at the top of the last draw."""
    d = r.draw
    i = d.index("מקור")
    seg = d[i:d.index("קורא ומעתיק החוצה", i)]
    return list(zip(seg[0::2], seg[1::2]))


WORDS6 = ["מקור", "מה לחפש", "סוגי קבצים", "אפשרויות", "יעד", "שחזור"]


def marks(done: int, n: int = 6) -> list[str]:
    return ["✓"] * done + [str(i + 1) for i in range(done, n)]


def result(drv, tmp_path, out_text: str, rc: int, extra=(), **kw) -> R:
    f = tmp_path / "out.txt"
    tmp_path.mkdir(parents=True, exist_ok=True)
    f.write_text(out_text, encoding="utf-8", newline="\n")
    kw.setdefault("files", {"photorec-dest": DEST})
    return go(drv, tmp_path / "r", *TO_RUN, *extra, f"result:photorec|{rc}|{f.as_posix()}|1", **kw)


OUT_OK = ("יעד השמירה: בדיסק-און-קי שהמחשב עלה ממנו · ImageSrv-USB/recovered/out · פנוי: 41 GB\n"
          "מקור: /dev/sda3\nנספרו ביעד: 1702 קבצים, 3118000 KB (out).\nלפי סוג: jpg 1231 · png 318\n"
          "תיקיות: recup_dir.1, recup_dir.2\nמשך: 125 שניות\n")


# --- the step row, the titles ------------------------------------------------------------------------------


@GUI_TOOLS
@pytest.mark.parametrize("acts,done", [(TO_FS, 1), (TO_TYPES, 2), (TO_OPTS, 3), (TO_DEST, 4), (TO_RUN, 5)])
def test_the_step_row_ticks_what_is_behind_and_numbers_what_is_ahead(drv, tmp_path, acts, done):
    r = go(drv, tmp_path, *acts, files={"photorec-dest": DEST})
    assert step_row(r) == list(zip(WORDS6, marks(done))), step_row(r)


@GUI_TOOLS
def test_the_first_step_and_the_resume_question_tick_nothing_and_the_result_has_a_seventh_step(drv, tmp_path):
    assert step_row(go(drv, tmp_path, *OPEN)) == list(zip(WORDS6, marks(0)))
    r = go(drv, tmp_path / "b", *OPEN, files={"photorec-prev": PREV, "photorec-dest": DEST})
    assert r.last["step"] == "7" and step_row(r) == list(zip(WORDS6, marks(0))), step_row(r)   # step 7 is not "after the sixth"
    r = result(drv, tmp_path / "c", OUT_OK, 0)
    assert step_row(r) == list(zip([*WORDS6, "סיום"], marks(6, 7))), step_row(r)


@GUI_TOOLS
def test_the_status_line_of_each_step_says_its_keys(drv, tmp_path):
    keys = "Esc  חזרה    ↑ ↓  מעבר    רווח  סימון    Enter  המשך    F3  יציאה"
    assert keys in go(drv, tmp_path, *OPEN).draw
    assert "Esc / F3  יציאה מהארגז — השחזור ממשיך לרוץ" in go(drv, tmp_path / "b", *TO_RUN, files={"photorec-dest": DEST}).draw
    assert "Esc / Enter  חזרה לכלים    F3  יציאה" in result(drv, tmp_path / "c", OUT_OK, 0).draw
    assert "Esc  חזרה    Enter  המשך    F3  יציאה" in go(drv, tmp_path / "d", *OPEN, files={"photorec-prev": PREV}).draw


@GUI_TOOLS
def test_the_question_of_step_two_names_what_was_chosen(drv, tmp_path):
    r = go(drv, tmp_path, *TO_FS)
    assert "מה לחפש במחיצה Windows?" in r.draw and "NTFS, FAT, exFAT, HFS+ ועוד — זוהתה כאן NTFS" in r.draw
    r = go(drv, tmp_path / "b", *OPEN, "click:row0", "click:row3", "click:prw-next")          # sda1, the first partition (index 0)
    assert "מה לחפש במחיצה EFI?" in r.draw and "NTFS, FAT, exFAT, HFS+ ועוד — זוהתה כאן FAT" in r.draw
    r = go(drv, tmp_path / "c", *OPEN, "click:row0", "click:row4", "click:prw-next")         # sda2: no label, no filesystem
    assert "מה לחפש במחיצה sda2?" in r.draw and "NTFS, FAT, exFAT, HFS+ ועוד — זוהתה כאן סוג לא מזוהה" in r.draw
    r = go(drv, tmp_path / "d", *OPEN, "click:row0", "click:row2", "click:prw-next")         # the whole disk
    assert "מה לחפש בSamsung SSD 870 EVO 500GB?" in r.draw
    assert "NTFS, FAT, exFAT, HFS+ ועוד — כשבוחרים כל הדיסק מערכת הקבצים אינה ידועה" in r.draw


# one partition, one filesystem: the word the list gives it, what the second step does with it
FS_CASES = [("vfat", "EFI", "FAT", 1, 0), ("ntfs", "Windows", "NTFS", 1, 0), ("exfat", "USB", "exFAT", 0, 0),
            ("?", "Odd", "לא נקרא", 0, 0), ("btrfs", "Data", "btrfs", 0, 0), ("", "", "סוג לא מזוהה", 0, 0),
            ("ext4", "Linux", "ext4", 1, 1), ("ext2", "Old", "ext2", 1, 1)]


@GUI_TOOLS
@pytest.mark.parametrize("fs,label,word,free,ext", FS_CASES)
def test_each_filesystem_has_its_word_and_its_answers(drv, tmp_path, fs, label, word, free, ext):
    r = go(drv, tmp_path, *OPEN, "click:row0", "click:row3", parts=f"sda1|sda|1000000000|{fs}|{label}\n")
    name = label or "sda1"
    assert f"{name} · {word}" in r.draw, r.draw
    r = go(drv, tmp_path / "b", *OPEN, "click:row0", "click:row3", "click:prw-next", parts=f"sda1|sda|1000000000|{fs}|{label}\n")
    assert (r.last["fs"], r.last["free"], r.last["hit2"]) == (str(ext), str(free), str(free)), r.last
    assert r.row == (2 if free else 3), r.row                                    # the focus starts on the marked answer
    assert f"זוהתה כאן {word}" in " ".join(r.draw)


@GUI_TOOLS
def test_a_filesystem_photorec_does_not_read_keeps_free_space_off_even_by_the_keyboard(drv, tmp_path):
    r = go(drv, tmp_path, *OPEN, "click:row0", "click:row3", "click:prw-next", "up", "c: ", parts="sda1|sda|1000000000|exfat|USB\n")
    assert r.row == 2 and r.last["free"] == "0", r.last                          # focus on the greyed row; space does not mark it
    assert "זמין רק כשבוחרים מחיצה ש-photorec קורא (NTFS, FAT, ext) — כאן לא." in r.draw
    r = go(drv, tmp_path / "b", *TO_FS)
    assert "רק קבצים שנמחקו. מהיר יותר. אפשרי ב-NTFS, FAT ו-ext." in r.draw


@GUI_TOOLS
def test_the_answers_of_step_two_are_the_ones_clicked(drv, tmp_path):
    r = go(drv, tmp_path, *TO_FS, "click:row0")
    assert (r.last["fs"], r.last["free"]) == ("1", "1"), r.last
    r = go(drv, tmp_path / "b", *TO_FS, "click:row0", "click:row1")
    assert r.last["fs"] == "0", r.last
    r = go(drv, tmp_path / "c", *TO_FS, "click:row3")
    assert r.last["free"] == "0", r.last
    r = go(drv, tmp_path / "d", *TO_FS, "click:row3", "click:row2")
    assert r.last["free"] == "1", r.last


@GUI_TOOLS
def test_the_list_of_step_one_pages_and_scrolls_with_the_keyboard(drv, tmp_path):
    many = "".join(f"sda{i}|sda|{(i + 1) * 100000000}|ntfs|P{i}\n" for i in range(1, 13))   # 2 disks + the whole disk + 12 = 15 rows
    for k, want in ((0, "1–6 מתוך 15 · ↑ ↓"), (5, "1–6 מתוך 15 · ↑ ↓"), (6, "2–7 מתוך 15 · ↑ ↓"), (11, "7–12 מתוך 15 · ↑ ↓")):
        r = go(drv, tmp_path / f"n{k}", *OPEN, "click:row0", *["down"] * k, parts=many)
        assert [x for x in r.draw if "מתוך" in x] == [want] and r.row == k, (k, r.row)
        assert r.draw.count("איזו מחיצה?") == 1 and r.draw.count("איזו מחיצה?") == 1
    r = go(drv, tmp_path / "end", *OPEN, "click:row0", *["down"] * 20, parts=many)
    assert [x for x in r.draw if "מתוך" in x] == ["10–15 מתוך 15 · ↑ ↓"] and r.row == 14, r.row
    small = go(drv, tmp_path / "small", *OPEN, "click:row0", *["down"] * 20, parts=many, size=(960, 540))
    assert [x for x in small.draw if "מתוך" in x] == ["12–15 מתוך 15 · ↑ ↓"], small.draw       # compact: four rows a page
    for height, rows in ((759, 5), (760, 6)):                                           # the page grows by one row exactly here
        r = go(drv, tmp_path / f"h{height}", *OPEN, "click:row0", parts=many, size=(1280, height))
        assert [x for x in r.draw if "מתוך" in x] == [f"1–{rows} מתוך 15 · ↑ ↓"], height
    tiny = go(drv, tmp_path / "tiny", *OPEN, "click:row0", parts=many, size=(960, 440))
    assert [x for x in tiny.draw if "מתוך" in x] == ["1–3 מתוך 15 · ↑ ↓"], "a screen too low for three rows still gets three"
    r = go(drv, tmp_path / "fits", *OPEN, "click:row0", parts="".join(f"sda{i}|sda|{i}00000000|ntfs|P{i}\n" for i in range(1, 4)))
    assert not any("מתוך" in x for x in r.draw), "six rows fit: no 'x of y' line"


@GUI_TOOLS
def test_without_the_partition_list_only_the_whole_disk_is_offered(drv, tmp_path):
    r = go(drv, tmp_path, *OPEN, "click:row0", parts=None)
    assert "לא הצלחנו לקרוא את המחיצות של המחשב — אפשר לשחזר רק מכל הדיסק." in r.draw
    assert "כל הדיסק" in r.draw and r.last["rows"] == "3", r.last
    assert not any("לא הצלחנו" in x for x in go(drv, tmp_path / "b", *OPEN, "click:row0").draw)


@GUI_TOOLS
def test_no_disk_says_so_and_has_no_next(drv, tmp_path):
    r = go(drv, tmp_path, *OPEN, state=NO_DISK)
    assert "לא נמצא דיסק במחשב הזה." in r.draw and r.last["next"] == "0" and r.last["rows"] == "0", r.last
    r = go(drv, tmp_path / "b", *OPEN)
    assert "לא נמצא דיסק במחשב הזה." not in r.draw
    assert r.last["next"] == "0", "two disks and none chosen: the button is drawn off"
    assert go(drv, tmp_path / "c", *OPEN, "click:row0").last["next"] == "1"


@GUI_TOOLS
def test_a_single_disk_is_chosen_from_the_start_and_two_are_not(drv, tmp_path):
    r = go(drv, tmp_path, *OPEN, state=ONE_DISK)
    assert r.last["disk"] == "0" and r.last["next"] == "1", r.last
    r = go(drv, tmp_path / "b", *OPEN, "enter", state=ONE_DISK)
    assert r.last["step"] == "1"
    assert go(drv, tmp_path / "c", *OPEN).last["disk"] == "-1"


@GUI_TOOLS
def test_a_disk_in_a_drawer_is_named_by_its_drawer_and_the_model_goes_under_it(drv, tmp_path):
    r = go(drv, tmp_path, *OPEN, state=DRAWER + "disk_slot=sda|2|SATA 2|\n")
    assert "דיסק 2" in r.draw and "Samsung SSD 870 EVO 500GB · sda" in r.draw, r.draw     # label != model: "model · where"
    assert "sdb" in r.draw and not any(x.endswith(" · sdb") or x == " · sdb" for x in r.draw), r.draw   # label == model: just where
    r = go(drv, tmp_path / "b", *OPEN, "click:row0", "click:row2", "click:prw-next", state=DRAWER + "disk_slot=sda|2|SATA 2|\n")
    assert "מה לחפש בדיסק 2?" in r.draw


@GUI_TOOLS
def test_same_disk_clicked_again_keeps_the_partition_and_another_disk_drops_it(drv, tmp_path):
    r = go(drv, tmp_path, *OPEN, *SDA_WIN, "click:row0")
    assert r.last["part"] == "2", r.last
    r = go(drv, tmp_path / "b", *OPEN, *SDA_WIN, "click:row1")
    assert (r.last["disk"], r.last["part"]) == ("1", "-1"), r.last
    r = go(drv, tmp_path / "c", *OPEN, *SDA_WIN, "click:row2")                       # "the whole disk"
    assert (r.last["disk"], r.last["part"]) == ("0", "-1"), r.last


# --- the families (step 3) and the options (step 4) --------------------------------------------------------------


def gap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    """the horizontal gap between a (the one at the right) and b."""
    return a[0] - (b[0] + b[2])


@GUI_TOOLS
def test_the_families_are_a_three_column_grid_that_starts_at_the_right(drv, tmp_path):
    for size, th, y0 in ((None, 55.0, 256.0), ((960, 540), 46.0, 224.0)):
        h = go(drv, tmp_path / str(size), *TO_TYPES, size=size).hits
        cards = [h[5000 + i] for i in range(9)]
        assert {c[2] for c in cards} == {296.0} and {c[3] for c in cards} == {th}, cards
        for i in range(9):
            assert cards[i][0] == cards[i % 3][0] and cards[i][1] == cards[i - i % 3][1], (i, cards[i])   # a column, a row
        assert gap(cards[0], cards[1]) == 6 and gap(cards[1], cards[2]) == 6, cards
        assert cards[3][1] - cards[0][1] == th + 6 and cards[6][1] - cards[3][1] == th + 6 and cards[0][1] == y0, cards
        all_, none = h[5063], h[5064]
        assert gap(all_, none) == 8 and all_[3] == none[3] == 26 and none[1] == all_[1], (all_, none)
        assert all_[0] + all_[2] == cards[0][0] + cards[0][2], "'mark all' is at the right edge of the cards"
        assert all_[1] + 26 + 10 == cards[0][1], (all_, cards[0])


@GUI_TOOLS
def test_compact_is_everything_lower_than_700(drv, tmp_path):
    assert go(drv, tmp_path / "a", *TO_TYPES, size=(1280, 699)).hits[5000] == (794.0, 224.0, 296.0, 46.0)
    assert go(drv, tmp_path / "b", *TO_TYPES, size=(1280, 700)).hits[5000] == (794.0, 256.0, 296.0, 55.0)
    assert go(drv, tmp_path / "c", *TO_TYPES, size=(1280, 650)).hits[5000][3] == 46.0


@GUI_TOOLS
def test_the_note_under_the_families_goes_in_the_compact_size(drv, tmp_path):
    note = 'החלוקה למשפחות היא שלנו: כל משפחה היא רשימת סוגים של photorec עצמו (File Opt). "כל השאר" מפעיל את כל הסוגים האחרים שהוא מכיר.'
    assert note in go(drv, tmp_path, *TO_TYPES).draw
    assert note not in go(drv, tmp_path / "b", *TO_TYPES, size=(960, 540)).draw
    assert "פחות סוגים = פחות קבצי זבל ומהר יותר. 3 משפחות מסומנות." in go(drv, tmp_path / "c", *TO_TYPES).draw
    assert "9 משפחות מסומנות." in " ".join(go(drv, tmp_path / "d", *TO_TYPES, "click:prw-all").draw)
    assert "0 משפחות מסומנות." in " ".join(go(drv, tmp_path / "e", *TO_TYPES, "click:prw-none").draw)


@GUI_TOOLS
def test_the_option_rows_have_their_rectangles_and_the_two_greyed_have_none(drv, tmp_path):
    for size, rh, y0, nxt in ((None, 53.0, 222.0, 560.0), ((960, 540), 38.0, 190.0, 438.0)):
        h = go(drv, tmp_path / str(size), *TO_OPTS, size=size).hits
        assert sorted(i for i in h if i < 5060) == [5000, 5001, 5002, 5003], sorted(h)
        assert [h[5000 + i][1] for i in range(4)] == [y0 + i * rh for i in range(4)], h
        assert {h[5000 + i][3] for i in range(4)} == {rh} and h[5000][2] == 900.0
        assert h[5060][1] == nxt, h[5060]
    out = go(drv, tmp_path / "off", *TO_OPTS, "click:row4", "click:row5").out
    assert "nohit row4" in out and "nohit row5" in out


@GUI_TOOLS
def test_every_option_toggles_the_way_it_says(drv, tmp_path):
    def opts(*clicks):
        return go(drv, tmp_path / "-".join(clicks or ("x",)), *TO_OPTS, *clicks).last["opts"]
    assert opts() == "1"
    assert opts("click:row0") == "0" and opts("click:row0", "click:row0") == "1"           # the check: off, on
    assert opts("click:row1") == "3" and opts("click:row1", "click:row1") == "1"           # brute force turns the check on, and goes off alone
    assert opts("click:row1", "click:row0") == "0"                                         # no check, no brute force
    assert opts("click:row0", "click:row1") == "3"
    assert opts("click:row2") == "5" and opts("click:row2", "click:row2") == "1"
    assert opts("click:row3") == "9" and opts("click:row3", "click:row3") == "1"
    assert opts("click:row2", "click:row3") == "13"


@GUI_TOOLS
def test_the_summary_says_where_what_and_how(drv, tmp_path):
    def summary(*acts, **kw):
        r = go(drv, tmp_path / f"s{len(list(tmp_path.iterdir()))}", *acts, files={"photorec-dest": DEST}, **kw)
        d = r.draw
        i = d.index("מקור", d.index("קורא ומעתיק החוצה"))
        return d[i + 1], d[i + 3], d[i + 5]
    assert summary(*TO_DEST) == ("Samsung SSD 870 EVO 500GB · Windows · שטח פנוי", "תמונות, מסמכי Office, PDF", "בדיקת קבצים")
    src, types, opts = summary(*OPEN, "click:row0", "click:row3", "click:prw-next", "click:row3", "click:prw-next", "click:prw-all",
                               "click:prw-next", "click:row0", "click:row1", "click:row2", "click:row3", "click:prw-next")
    assert src == "Samsung SSD 870 EVO 500GB · EFI · כל המחיצה", src                           # partition 0, not "the whole disk"
    assert types == "תמונות, מסמכי Office, PDF, טקסט, ארכיונים, וידאו, שמע, תוכנות, כל השאר", types
    assert opts == "בדיקת קבצים, brute force, קבצים פגומים נשמרים, זיכרון נמוך", opts
    src, types, opts = summary(*OPEN, "click:row0", "click:row2", "click:prw-next", "click:prw-next", "click:prw-next",
                               "click:row0", "click:prw-next")
    assert src == "Samsung SSD 870 EVO 500GB · כל הדיסק · כל המחיצה" and opts == "בלי בדיקה נוספת", (src, opts)
    src, _, _ = summary(*OPEN, "click:row0", "click:row2", "click:prw-next", "click:prw-next", "click:prw-next", "click:prw-next",
                        state=DRAWER + "disk_slot=sda|2|SATA 2|\n")
    assert src.startswith("דיסק 2 · כל הדיסק"), src


@GUI_TOOLS
def test_the_destination_line_and_the_two_notes(drv, tmp_path):
    r = go(drv, tmp_path, *TO_DEST, files={"photorec-dest": DEST})
    d = r.draw
    assert d[d.index("לאן לשמור?") + 2:d.index("לאן לשמור?") + 6] == ["הקבצים יישמרו בדיסק-און-קי שהמחשב עלה ממנו", "41 GB", "פנוי:", "/data/recovered/photorec/"], d
    assert "היעד אף פעם אינו הדיסק שמשחזרים ממנו — אחרת הקבצים המשוחזרים דורסים את מה שעוד לא נמצא." in d
    assert "תיקייה חדשה לכל שחזור, ובתוכה recup_dir.1, recup_dir.2… — שום קובץ קיים לא נדרס." in d
    c = go(drv, tmp_path / "c", *TO_DEST, files={"photorec-dest": DEST}, size=(960, 540)).draw
    assert "היעד אף פעם אינו הדיסק שמשחזרים ממנו — אחרת הקבצים המשוחזרים דורסים את מה שעוד לא נמצא." in c
    assert "תיקייה חדשה לכל שחזור, ובתוכה recup_dir.1, recup_dir.2… — שום קובץ קיים לא נדרס." not in c
    nofree = go(drv, tmp_path / "n", *TO_DEST, files={"photorec-dest": "בדיסק|/x/|\n"}).draw
    assert "פנוי:" not in nofree and "הקבצים יישמרו בדיסק" in nofree
    assert go(drv, tmp_path / "ok", *TO_DEST, files={"photorec-dest": DEST}).last["dest"] == "1"


@GUI_TOOLS
def test_enter_without_a_destination_starts_nothing(drv, tmp_path):
    r = go(drv, tmp_path, *TO_DEST, "enter")
    assert r.last["step"] == "4" and r.last["arg"] == "" and r.last["run"] == "0" and r.sent == ["tool-list"], (r.last, r.sent)


@GUI_TOOLS
def test_a_destination_the_agent_took_back_is_not_offered_and_a_half_one_is_no_destination(drv, tmp_path):
    r = go(drv, tmp_path, *TO_DEST, "rm:photorec-dest", files={"photorec-dest": DEST})
    assert r.last["dest"] == "0" and "לא נמצא יעד לשמירה — אי אפשר להתחיל שחזור." in r.draw and r.last["next"] == "0", r.last
    assert "הקבצים יישמרו" not in " ".join(r.draw)
    for half in ("|/data/x/|5\n", "בדיסק||5\n"):
        r = go(drv, tmp_path / f"h{len(half)}", *TO_DEST, files={"photorec-dest": half})
        assert r.last["dest"] == "0" and r.last["next"] == "0", (half, r.last)


# --- what is sent: the six-field argument --------------------------------------------------------------------------


def sent_arg(drv, tmp_path, *acts, **kw) -> str:
    r = go(drv, tmp_path, *acts, files={"photorec-dest": DEST}, **kw)
    runs = [e for e in r.sent if e.startswith("tool-run|photorec|")]
    assert len(runs) == 1, r.sent
    return runs[0].split("|")[2]


@GUI_TOOLS
def test_every_family_and_every_option_has_its_word_in_the_argument(drv, tmp_path):
    every = [*OPEN, "click:row0", "click:row3", "click:prw-next", "click:prw-next", "click:prw-all", "click:prw-next",
             "click:row0", "click:row1", "click:row2", "click:row3", "click:prw-next", "click:prw-next"]
    assert sent_arg(drv, tmp_path, *every) == "/dev/sda1:other:free:img-office-pdf-txt-arch-video-audio-exe-rest:paranoid-brute-keep-lowmem:new"
    nothing = [*OPEN, "click:row0", "click:row2", "click:prw-next", "click:prw-next", "click:prw-next", "click:row0", "click:prw-next", "click:prw-next"]
    assert sent_arg(drv, tmp_path / "b", *nothing) == "/dev/sda:other:all:img-office-pdf:none:new"       # no option at all: "none"; the whole disk: the disk
    ext = [*OPEN, "click:row0", "click:row3", "click:prw-next", "click:row0", "click:row3", "click:prw-next", "click:prw-next", "click:prw-next", "click:prw-next"]
    assert sent_arg(drv, tmp_path / "c", *ext, parts="sda1|sda|1000000000|ext4|Linux\n") == "/dev/sda1:ext:all:img-office-pdf:paranoid:new"


@GUI_TOOLS
def test_a_wizard_opened_again_after_a_run_has_no_run_in_it(drv, tmp_path):
    f = tmp_path / "out.txt"
    tmp_path.mkdir(parents=True, exist_ok=True)
    f.write_text(OUT_OK, encoding="utf-8", newline="\n")
    r = go(drv, tmp_path / "r", *TO_RUN, f"result:photorec|0|{f.as_posix()}|1", "click:prw-done", "click:tool7", files={"photorec-dest": DEST})
    assert r.last["arg"] == "" and r.last["step"] == "0", r.last


# --- the keyboard ----------------------------------------------------------------------------------------------------


@GUI_TOOLS
def test_the_arrows_stop_at_the_ends_of_every_list(drv, tmp_path):
    r = go(drv, tmp_path, *OPEN, "click:row0", *["down"] * 12)
    assert r.row == 5 and r.kbd == 1, r.row                                           # two disks, the whole disk, three partitions
    assert go(drv, tmp_path / "b", *OPEN, "click:row0", *["down"] * 12, *["up"] * 12).row == 0
    assert go(drv, tmp_path / "c", *TO_FS, *["down"] * 6).row == 3 and go(drv, tmp_path / "c2", *TO_FS, *["up"] * 6).row == 0
    assert go(drv, tmp_path / "d", *TO_OPTS, *["down"] * 6).row == 3 and go(drv, tmp_path / "d2", *TO_OPTS, "down", "up", "up").row == 0


@GUI_TOOLS
@pytest.mark.parametrize("keys,row", [(["left"], 1), (["left", "left"], 2), (["left"] * 3, 2), (["left", "right"], 0), (["right"], 0),
                                      (["down"], 3), (["down", "down"], 6), (["down"] * 3, 6), (["down", "up"], 0), (["up"], 0),
                                      (["down", "right"], 3), (["down", "left", "left", "right"], 4), (["left", "left", "down", "down", "down"], 8),
                                      (["down", "down", "left", "left"], 8), (["down", "down", "left", "left", "left"], 8),
                                      (["down", "down", "down", "up", "up"], 0), (["down", "down", "up"], 3)])
def test_the_family_grid_moves_by_the_columns_from_the_right(drv, tmp_path, keys, row):
    assert go(drv, tmp_path, *TO_TYPES, *keys).row == row, keys


@GUI_TOOLS
def test_space_marks_the_focused_row_and_only_space(drv, tmp_path):
    r = go(drv, tmp_path, *TO_TYPES, "left", "c: ")                                    # row 1: "Office" off
    assert r.last["fams"] == "5", r.last
    assert go(drv, tmp_path / "b", *TO_TYPES, "left", "c:x").last["fams"] == "7"
    assert go(drv, tmp_path / "c", *TO_OPTS, "down", "c: ").last["opts"] == "3"        # brute force, through the keyboard


@GUI_TOOLS
def test_the_focus_goes_back_to_the_first_row_whenever_the_step_changes(drv, tmp_path):
    base = go(drv, tmp_path, *TO_FS)
    assert base.row == 2
    assert go(drv, tmp_path / "a", *TO_FS, "down", "enter").row == 0 and go(drv, tmp_path / "a2", *TO_FS, "down", "click:prw-next").row == 0
    assert go(drv, tmp_path / "b", *TO_TYPES, "down", "down", "click:prw-next").row == 0
    assert go(drv, tmp_path / "c", *TO_OPTS, "down", "down", "click:prw-next", files={"photorec-dest": DEST}).row == 0
    assert go(drv, tmp_path / "d", *TO_FS, "esc").row == 0 and go(drv, tmp_path / "e", *TO_TYPES, "down", "esc").row == 0
    assert go(drv, tmp_path / "f", *TO_OPTS, "down", "down", "esc").row == 0 and go(drv, tmp_path / "g", *TO_DEST, "esc", files={"photorec-dest": DEST}).row == 0


@GUI_TOOLS
def test_a_click_sets_the_row_and_drops_the_keyboard_look_and_a_key_brings_it_back(drv, tmp_path):
    r = go(drv, tmp_path, *TO_TYPES, "click:row4")
    assert r.row == 4 and r.kbd == 0, (r.row, r.kbd)
    assert go(drv, tmp_path / "b", *TO_TYPES, "click:row4", "down").kbd == 1
    assert go(drv, tmp_path / "c", *TO_TYPES, "down", "click:row2").kbd == 0


@GUI_TOOLS
def test_the_back_button_is_a_step_back_and_the_first_step_leaves(drv, tmp_path):
    assert go(drv, tmp_path, *TO_TYPES, "click:prw-back").last["step"] == "1"
    s = go(drv, tmp_path / "c", *OPEN, "click:prw-back").out
    assert [x for x in s if x.startswith("@ ")][-1].split("view=")[1].split()[0] == "1", "the first step: back to the list"


# --- the run ------------------------------------------------------------------------------------------------------


@GUI_TOOLS
def test_the_run_screen_names_what_is_read_and_its_size(drv, tmp_path):
    r = go(drv, tmp_path, *TO_RUN, files={"photorec-dest": DEST})
    d = r.draw
    i = d.index("משחזר מ-Windows…")
    assert d[i:i + 2] == ["משחזר מ-Windows…", "אפשר לעצור בכל רגע — מה שנמצא כבר נשמר."], d
    j = d.index("אחוז וזמן נותר: לא ידוע")
    assert d[j - 1:j + 6] == ["Samsung SSD 870 EVO 500GB", "אחוז וזמן נותר: לא ידוע", "Windows", " · ", "שטח פנוי", " · ", "186 GB"], d[j - 1:j + 6]
    whole = [*OPEN, "click:row0", "click:row2", "click:prw-next", "click:prw-next", "click:prw-next", "click:prw-next", "click:prw-next"]
    d = go(drv, tmp_path / "b", *whole, files={"photorec-dest": DEST}).draw
    j = d.index("אחוז וזמן נותר: לא ידוע")
    assert d[j + 1:j + 6] == ["Samsung SSD 870 EVO 500GB", " · ", "כל המחיצה", " · ", "466 GB"], d[j + 1:j + 6]
    assert "משחזר מ-Samsung SSD 870 EVO 500GB…" in d


@GUI_TOOLS
def test_the_run_counts_only_what_the_agent_wrote_and_says_so_when_it_wrote_nothing(drv, tmp_path):
    types = ",".join(f"t{i}:{i}" for i in range(1, 14))
    r = go(drv, tmp_path, *TO_RUN, f"w:tool-progress=3|1234567|{types}", files={"photorec-dest": DEST})
    d = r.draw
    assert "מעבר 3 · אפשר לעצור בכל רגע — מה שנמצא כבר נשמר." in d
    i = d.index("נמצאו עד עכשיו")
    assert d[i:i + 3] == ["נמצאו עד עכשיו", "1,234,567 קבצים", "מעבר 3"], d[i:i + 3]
    j = d.index("סוג")
    assert d[j:j + 10] == ["סוג", "נמצאו", "t1", "1", "t2", "2", "t3", "3", "t4", "4"], d[j:j + 10]          # four rows fit; the 13th type did not corrupt the rest
    assert r.last["prev"] == "0" and r.last["prog"] == "1" and r.last["files"] == "1234567", r.last
    c = go(drv, tmp_path / "c", *TO_RUN, f"w:tool-progress=3|1234567|{types}", files={"photorec-dest": DEST}, size=(960, 540)).draw
    j = c.index("סוג")
    assert c[j:j + 8] == ["סוג", "נמצאו", "t1", "1", "t2", "2", "t3", "3"] and "t4" not in c, c[j:j + 8]
    assert "photorec לא מדווח אחוזים בהרצה אוטומטית. הספירה היא של הקבצים שנשמרו בתיקייה בפועל." in d
    assert "photorec לא מדווח אחוזים בהרצה אוטומטית. הספירה היא של הקבצים שנשמרו בתיקייה בפועל." not in c
    n = go(drv, tmp_path / "n", *TO_RUN, files={"photorec-dest": DEST}).draw
    assert "—" in n and "עוד לא נספר דבר" in n and "נמצאו עד עכשיו" in n
    assert "הספירה לפי סוג מתחילה כשהקובץ הראשון נשמר." in n
    z = go(drv, tmp_path / "z", *TO_RUN, "w:tool-progress=1|0|", files={"photorec-dest": DEST}).draw
    assert "0 קבצים" in z and "הספירה לפי סוג מתחילה כשהקובץ הראשון נשמר." in z and "עוד לא נספר דבר" not in z
    assert "הספירה לפי סוג מתחילה כשהקובץ הראשון נשמר." not in d


@GUI_TOOLS
def test_a_pass_that_is_not_known_yet_is_not_invented(drv, tmp_path):
    r = go(drv, tmp_path, *TO_RUN, "w:tool-progress=|5|jpg:3", files={"photorec-dest": DEST})
    assert "המעבר לא ידוע עדיין" in r.draw and not any(x.startswith("מעבר ") for x in r.draw), r.draw
    assert "אפשר לעצור בכל רגע — מה שנמצא כבר נשמר." in r.draw and r.last["pass"] == "-1", r.last
    r = go(drv, tmp_path / "b", *TO_RUN, "w:tool-progress=0|5|jpg:3", files={"photorec-dest": DEST})
    assert "מעבר 0" in r.draw and "מעבר 0 · אפשר לעצור בכל רגע — מה שנמצא כבר נשמר." in r.draw, r.draw


@GUI_TOOLS
def test_a_type_without_a_count_is_skipped_not_followed(drv, tmp_path):
    r = go(drv, tmp_path, *TO_RUN, "w:tool-progress=1|5|jpg,png:4", files={"photorec-dest": DEST})
    d = r.draw
    j = d.index("סוג")
    assert d[j:j + 4] == ["סוג", "נמצאו", "png", "4"] and "jpg" not in d, d[j:j + 6]


@GUI_TOOLS
def test_stop_is_a_button_of_the_run_and_the_next_button_is_gone(drv, tmp_path):
    r = go(drv, tmp_path, *TO_RUN, files={"photorec-dest": DEST})
    assert "עצור" in r.draw and 5060 not in r.hits, sorted(r.hits)
    assert r.hits[5062] == (1026.0, 483.0, 64.0, 38.0), r.hits                           # under the two cards, however tall they are
    assert go(drv, tmp_path / "c", *TO_RUN, files={"photorec-dest": DEST}, size=(960, 540)).hits[5062] == (866.0, 382.0, 64.0, 38.0)


# --- the result -----------------------------------------------------------------------------------------------------


VERDICT = "הסריקה נכשלה: photorec יצא עם קוד 3."


@GUI_TOOLS
@pytest.mark.parametrize("rc,h1,word", [
    (0, "השחזור הסתיים — 1,702 קבצים", "✓ נספרו ביעד, והכלי סיים את החיפוש"),
    (1, "השחזור הסתיים — לא נמצא אף קובץ", "! הסריקה הסתיימה ולא נמצא אף קובץ"),
    (2, "השחזור לא הושלם", "? חלקי — מה שנשמר עד כאן נשאר ביעד"),
    (3, "השחזור נכשל", "✕ נכשל"),
    (9, "השחזור נכשל", "✕ נכשל")])
def test_each_result_code_has_its_title_and_its_word(drv, tmp_path, rc, h1, word):
    r = result(drv, tmp_path, OUT_OK.replace("מקור:", VERDICT + "\nמקור:", 1), rc)
    d = r.draw
    titles = {"השחזור הסתיים — 1,702 קבצים", "השחזור הסתיים — לא נמצא אף קובץ", "השחזור לא הושלם", "השחזור נכשל"}
    words = {"✓ נספרו ביעד, והכלי סיים את החיפוש", "! הסריקה הסתיימה ולא נמצא אף קובץ", "? חלקי — מה שנשמר עד כאן נשאר ביעד", "✕ נכשל"}
    assert [t for t in d if t in titles] == [h1] and word in d and [w for w in d if w in words] == [word], d
    assert ("1,702 קבצים" in d), "the count is the head of the card for every code"
    assert (VERDICT in d) == (rc != 0), "the tool's own sentence is shown for a result that is not a plain success"
    assert r.last["rc"] == str(rc) and r.last["step"] == "6"


@GUI_TOOLS
def test_numbers_are_written_with_commas_and_a_missing_count_is_not_a_zero(drv, tmp_path):
    for n, want in ((7, "7"), (999, "999"), (1000, "1,000"), (123456, "123,456"), (1234567, "1,234,567")):
        d = result(drv, tmp_path / f"n{n}", f"נספרו ביעד: {n} קבצים, 1 KB (out).\n", 0).draw
        assert f"{want} קבצים" in d and f"השחזור הסתיים — {want} קבצים" in d, (n, d)
    d = result(drv, tmp_path / "zero", "נספרו ביעד: 0 קבצים, 0 KB (out).\n", 1).draw
    assert "0 קבצים" in d and "לא נספר" not in d
    d = result(drv, tmp_path / "none", "משהו אחר\n", 1).draw
    assert "לא נספר" in d and "0 קבצים" not in d


@GUI_TOOLS
@pytest.mark.parametrize("secs,want", [(45, "45 שניות"), (59, "59 שניות"), (60, "1 דק׳ 0 שנ׳"), (125, "2 דק׳ 5 שנ׳"), (3599, "59 דק׳ 59 שנ׳"),
                                       (3600, "1 שעות 0 דק׳"), (3960, "1 שעות 6 דק׳"), (7325, "2 שעות 2 דק׳")])
def test_the_duration_is_written_in_the_unit_that_fits(drv, tmp_path, secs, want):
    d = result(drv, tmp_path, f"נספרו ביעד: 5 קבצים, 1 KB (out).\nמשך: {secs} שניות\n", 0).draw
    i = d.index("משך")
    assert d[i + 1] == want, d[i:i + 2]


@GUI_TOOLS
def test_what_the_tool_did_not_say_is_written_as_not_known(drv, tmp_path):
    d = result(drv, tmp_path, "נספרו ביעד: 5 קבצים, 1 KB (out).\n", 0).draw
    assert d[d.index("משך") + 1] == "לא ידוע" and d[d.index("תיקייה") + 1] == "—", d
    assert "לפי סוג: " not in d and not any(x.startswith("jpg") for x in d)
    d = result(drv, tmp_path / "b", "נספרו ביעד: 5 קבצים, 1 KB (out).\nתיקיות: \nמשך:7\n", 0).draw
    assert d[d.index("משך") + 1] == "לא ידוע" and d[d.index("תיקייה") + 1] == "—", d       # "משך:7" has no space: not the tool's line
    d = result(drv, tmp_path / "c", "נספרו ביעד: 5 קבצים, 1 KB (out).\nלפי סוג: \n", 0).draw
    assert "" not in d, "an empty type list draws nothing"


@GUI_TOOLS
def test_the_kept_damaged_files_are_said_only_when_that_option_was_chosen(drv, tmp_path):
    d = result(drv, tmp_path, OUT_OK, 0).draw
    assert "לא נשמרו (האפשרות כבויה)" in d and "נשמרו בשם שמתחיל ב-b" not in d
    keep = [*OPEN, "click:row0", "click:row5", "click:prw-next", "click:prw-next", "click:prw-next", "click:row2", "click:prw-next", "click:prw-next"]
    f = tmp_path / "out.txt"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(OUT_OK, encoding="utf-8", newline="\n")
    d = go(drv, tmp_path / "k", *keep, f"result:photorec|0|{f.as_posix()}|1", files={"photorec-dest": DEST}).draw
    assert "נשמרו בשם שמתחיל ב-b" in d and "לא נשמרו (האפשרות כבויה)" not in d
    brute = [*OPEN, "click:row0", "click:row5", "click:prw-next", "click:prw-next", "click:prw-next", "click:row1", "click:prw-next", "click:prw-next"]
    d = go(drv, tmp_path / "b", *brute, f"result:photorec|0|{f.as_posix()}|1", files={"photorec-dest": DEST}).draw
    assert "לא נשמרו (האפשרות כבויה)" in d


@GUI_TOOLS
@pytest.mark.parametrize("line", ["יעד השמירה: בדיסק · /x/out · פנוי: 1 GB", "מקור: /dev/sda3", "נספרו ביעד: 5 קבצים, 1 KB (out).",
                                  "לפי סוג: jpg 5", "תיקיות: recup_dir.1", "משך: 3 שניות", ""])
def test_the_verdict_is_the_first_line_that_is_not_a_fact_line(drv, tmp_path, line):
    d = result(drv, tmp_path, f"{line}\n{VERDICT}\nשורה אחרי\n", 3).draw
    assert VERDICT in d and "שורה אחרי" not in d, d
    d = result(drv, tmp_path / "z", f"{line}\nמה זה אומר: x\n{VERDICT}\n", 3).draw
    assert VERDICT not in d, "after 'what it means' the tool is explaining, not judging"


@GUI_TOOLS
def test_a_plain_success_has_no_verdict_and_its_card_is_not_taller_for_a_stray_line(drv, tmp_path):
    plain = result(drv, tmp_path, OUT_OK, 0)
    stray = result(drv, tmp_path / "s", OUT_OK + "שורה תועה של הכלי\n", 0)
    assert "שורה תועה של הכלי" not in stray.draw and stray.hits == plain.hits, (stray.hits, plain.hits)
    failed = result(drv, tmp_path / "f", OUT_OK + VERDICT + "\n", 3)
    assert failed.hits[5067][1] > plain.hits[5067][1], "a failed card has the room of its sentence"


@GUI_TOOLS
def test_the_result_names_the_folder_the_types_and_where_it_was_saved(drv, tmp_path):
    d = result(drv, tmp_path, OUT_OK, 0).draw
    assert "jpg 1231 · png 318" in d and "recup_dir.1, recup_dir.2" in d
    assert "נשמר בדיסק-און-קי שהמחשב עלה ממנו" in d or any(x.startswith("נשמר ב") for x in d), d
    d = result(drv, tmp_path / "b", "נספרו ביעד: 5 קבצים, 1 KB (out).\n", 0).draw
    assert not any(x.startswith("נשמר ב") for x in d), "no destination line from the tool: no destination box"


@GUI_TOOLS
def test_run_again_is_a_fresh_wizard_and_forgets_the_result(drv, tmp_path):
    r = result(drv, tmp_path, OUT_OK, 0, extra=())
    assert 5067 in r.hits and 5068 in r.hits
    f = tmp_path / "o.txt"
    f.write_text(OUT_OK, encoding="utf-8", newline="\n")
    r = go(drv, tmp_path / "a", *TO_RUN, f"result:photorec|0|{f.as_posix()}|1", "click:prw-again", files={"photorec-dest": DEST})
    assert (r.last["step"], r.last["rc"], r.row) == ("0", "-1", 0), r.last
    r = go(drv, tmp_path / "b", *TO_RUN, f"result:photorec|0|{f.as_posix()}|1", "click:prw-done", files={"photorec-dest": DEST})
    assert [x for x in r.out if x.startswith("@ ")][-1].split("view=")[1].split()[0] == "1"


@GUI_TOOLS
def test_enter_and_esc_leave_the_result_and_the_run_does_not_take_enter(drv, tmp_path):
    f = tmp_path / "o.txt"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(OUT_OK, encoding="utf-8", newline="\n")
    for k, key in enumerate(("enter", "esc")):
        r = go(drv, tmp_path / f"k{k}", *TO_RUN, f"result:photorec|0|{f.as_posix()}|1", key, files={"photorec-dest": DEST})
        assert [x for x in r.out if x.startswith("@ ")][-1].split("view=")[1].split()[0] == "1", key
    r = go(drv, tmp_path / "run", *TO_RUN, "enter", "down", "c: ", files={"photorec-dest": DEST})
    assert r.last["step"] == "5" and len([e for e in r.sent if e.startswith("tool-run|")]) == 1, r.last


@GUI_TOOLS
def test_a_run_that_has_not_started_is_not_a_result_even_if_a_code_is_lying_around(drv, tmp_path):
    f = tmp_path / "o.txt"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(OUT_OK, encoding="utf-8", newline="\n")
    r = go(drv, tmp_path / "a", *TO_RUN, files={"photorec-dest": DEST})
    assert r.last["step"] == "5" and r.last["run"] == "1" and r.last["rc"] == "-1", r.last


# --- the question about the earlier run ------------------------------------------------------------------------------


def prev(stamp: str, arg: str, files: int) -> dict[str, str]:
    return {"photorec-prev": f"{stamp}|{arg}|{files}\n", "photorec-dest": DEST}


def sentence(r: R) -> list[str]:
    d = r.draw
    i = d.index("נמצא שחזור שלא הסתיים")
    return d[i + 2:d.index("photorec אינו ממשיך מהמקום שבו נעצר: ההמשך סורק שוב מההתחלה לאותה תיקייה, והקבצים שכבר נשמרו נשארים בה.")]


@GUI_TOOLS
def test_the_resume_question_names_the_disk_the_time_and_what_was_already_saved(drv, tmp_path):
    r = go(drv, tmp_path, *OPEN, files=prev("2026-11-22_091200", "/dev/sda3:other:free:img-office-pdf:paranoid:new", 1663))
    assert "להמשיך את השחזור הקודם?" in r.draw and "שחזור מ-Windows נקטע ב-22/11, בשעה 09:12." in r.draw, r.draw
    assert sentence(r) == ["Windows", " · ", "שטח פנוי", " · ", "3 משפחות", " · ", "1,663 קבצים כבר ביעד"], sentence(r)
    assert "המשך באותה תיקייה" in r.draw and "התחל מחדש" in r.draw
    r = go(drv, tmp_path / "b", *OPEN, files=prev("2026-12-03_173045", "/dev/sdb:other:all:img-pdf-txt-rest:none:new", 20))
    assert "שחזור מ-WDC WD5000AAKX נקטע ב-03/12, בשעה 17:30." in r.draw, r.draw
    assert sentence(r) == ["WDC WD5000AAKX", " · ", "כל המחיצה", " · ", "4 משפחות", " · ", "20 קבצים כבר ביעד"], sentence(r)
    r = go(drv, tmp_path / "c", *OPEN, files=prev("2026-11-22_091200", "/dev/sda2:other:all:img:keep:new", 5))
    assert "שחזור מ-sda2 נקטע ב-22/11, בשעה 09:12." in r.draw                             # a partition without a label: its name
    r = go(drv, tmp_path / "d", *OPEN, files=prev("2026-11-22_091200", "/dev/sdz:other:all:img:keep:new", 5))
    assert "שחזור מ-sdz נקטע ב-22/11, בשעה 09:12." in r.draw                              # a disk this machine does not have: what it was called
    r = go(drv, tmp_path / "e", *OPEN, files=prev("2026-11-22_091200", "/dev/sda:other:all:img:keep:new", 5),
           state=DRAWER + "disk_slot=sda|2|SATA 2|\n")
    assert "שחזור מ-דיסק 2 נקטע ב-22/11, בשעה 09:12." in r.draw, r.draw                   # a disk: its label, not its model


@GUI_TOOLS
@pytest.mark.parametrize("record", ["2026-11-22_091200||5\n", "|/dev/sda3:other:free:img:keep:new|5\n", "||5\n"])
def test_a_half_record_of_an_earlier_run_is_not_a_question(drv, tmp_path, record):
    r = go(drv, tmp_path, *OPEN, files={"photorec-prev": record, "photorec-dest": DEST})
    assert r.last["prev"] == "0" and r.last["step"] == "0", r.last


@GUI_TOOLS
def test_continue_puts_the_earlier_choices_on_the_run_screen(drv, tmp_path):
    r = go(drv, tmp_path, *OPEN, "click:prw-resume", files=prev("2026-12-03_173045", "/dev/sdb:other:all:img-pdf:paranoid:new", 20))
    assert r.sent[-1] == "tool-run|photorec|/dev/sdb:other:all:img-pdf:paranoid:resume-2026-12-03_173045|", r.sent
    d = r.draw
    j = d.index("אחוז וזמן נותר: לא ידוע")
    assert "משחזר מ-WDC WD5000AAKX…" in d and d[j - 1:j + 6] == ["WDC WD5000AAKX", "אחוז וזמן נותר: לא ידוע", "WDC WD5000AAKX", " · ", "כל המחיצה", " · ", "466 GB"], d[j - 1:j + 6]
    r = go(drv, tmp_path / "b", *OPEN, "enter", files=prev("2026-11-22_091200", "/dev/sda3:other:free:img-office-pdf:paranoid:new", 1663))
    assert r.sent[-1] == "tool-run|photorec|/dev/sda3:other:free:img-office-pdf:paranoid:resume-2026-11-22_091200|", r.sent
    d = r.draw
    j = d.index("אחוז וזמן נותר: לא ידוע")
    assert d[j - 1:j + 6] == ["Samsung SSD 870 EVO 500GB", "אחוז וזמן נותר: לא ידוע", "Windows", " · ", "שטח פנוי", " · ", "186 GB"], d[j - 1:j + 6]
    r = go(drv, tmp_path / "c", *OPEN, "click:prw-resume", files=prev("2026-11-22_091200", "/dev/sdz:other:all:img:keep:new", 5), state=ONE_DISK)
    assert "משחזר מ-הדיסק…" in r.draw and "הדיסק" in r.draw and "Samsung SSD 870 EVO 500GB" not in r.draw, r.draw   # a disk that is not here is not the one that was chosen before


@GUI_TOOLS
def test_start_over_and_back_leave_the_old_record_alone_and_enter_on_a_question_is_continue_only(drv, tmp_path):
    f = prev("2026-11-22_091200", "/dev/sda3:other:free:img:keep:new", 5)
    assert go(drv, tmp_path, *OPEN, "click:prw-fresh", files=f).row == 0
    assert go(drv, tmp_path / "b", *OPEN, "down", "c: ", files=f).last["step"] == "7"
    assert go(drv, tmp_path / "c", *OPEN, "down", "c: ", files=f).sent == ["tool-list"]


# --- reading the agent's files ---------------------------------------------------------------------------------------------


@GUI_TOOLS
def test_a_long_destination_is_cut_between_letters_not_inside_one(drv, tmp_path):
    for k, (head, want) in enumerate((("", 47), ("a", 47))):                           # the cut falls on a letter's start, then in its middle
        where = head + "ש" * 60                                                          # 120 bytes into a field of 96
        r = go(drv, tmp_path / f"c{k}", *TO_DEST, files={"photorec-dest": f"{where}|/x/y/|5 GB\n"})
        assert "הקבצים יישמרו " + head + "ש" * want in r.draw, [x for x in r.draw if "הקבצים" in x]


# --- the cards the docs are drawn from (--png) -----------------------------------------------------------------------------


@GUI_TOOLS
@pytest.mark.parametrize("card,must,must_not", [
    ("dest", ["הקבצים יישמרו בדיסק-און-קי שהמחשב עלה ממנו", "דיסק 1 · Windows · שטח פנוי", "התחל שחזור"], ["לא נמצא יעד לשמירה — אי אפשר להתחיל שחזור."]),
    ("run", ["משחזר מ-Windows…", "1,663 קבצים", "jpg", "docx", "pdf", "xlsx", "1,204", "87", "41", "19"], ["png", "עוד לא נספר דבר"]),
    ("res", ["השחזור הסתיים — 1,702 קבצים", "✓ נספרו ביעד, והכלי סיים את החיפוש", "jpg 1231 · png 318 · docx 89 · pdf 41 · xlsx 23"], ["! הסריקה הסתיימה ולא נמצא אף קובץ"]),
    ("resume", ["שחזור מ-Windows נקטע ב-22/11, בשעה 09:12.", "1,663 קבצים כבר ביעד", "3 משפחות"], ["1,664 קבצים כבר ביעד"])])
def test_the_sample_cards_of_the_wizard_say_what_the_mockup_says(tmp_path, card, must, must_not):
    from test_native_gui_toolbox_649 import _said
    (tmp_path / card).mkdir(parents=True)
    said = _said(tmp_path / card, f"tools-prw-{card}", tools=TOOLS_P)
    for want in must:
        assert want in said, (want, said)
    for no in must_not:
        assert no not in said, (no, said)


@GUI_TOOLS
def test_a_list_that_shrinks_under_the_wizard_is_not_read_past_its_end(drv, tmp_path):
    shrunk = "sda1|sda|1000000000|vfat|EFI\n"
    r = go(drv, tmp_path / "b", *TO_FS, f"w:tool-parts={shrunk.strip()}~")
    assert r.last["free"] == "1" and r.last["hit2"] == "0", r.last      # partition 2 is gone: free space is not offered for a ghost
    assert "מה לחפש במחיצה Windows?" not in r.draw, "the name of a partition that is not in the list is not shown"
    r = go(drv, tmp_path / "c", *OPEN, "click:row1", "state:state2", files={"state2": ONE_DISK})
    assert r.last["rows"] == "1", r.last                                  # disk 1 is gone: only the one disk, no "whole disk" row
    assert "איזו מחיצה?" not in r.draw
