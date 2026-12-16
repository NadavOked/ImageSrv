"""#2804 -- the photorec wizard of the native GUI (mockup 14 page 11, approved by Nadav
23/11), checked on the real binary's `handle()` like test_native_gui_toolbox_649:
one draw, an event, a draw, and what the screen became and what it sent to the bridge.

Proved here: the steps and what each choice becomes in the six-field argument of
tool-run|photorec (tools_photorec.sh has the grammar), the options that cannot be
sent are not clickable, "free space only" is off for a filesystem photorec does not
read, the resume question is explicit (continue / start over, never guessed), stop is
a record of its own, the live numbers come from the files the agent writes and an
absent file is "not known" (no percent is ever drawn), and the partition list the
agent really writes (`/dev/sda1|/dev/sda|...`) is read.
Lab only: there is no compiler on Windows (GUI_TOOLS).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from test_native_gui_toolbox_649 import (BUILD, DRIVER, GUI, GUI_SRC_DIR, PARTS, TOOLS, _emitted, _run, _states)
from test_shrink_gui import GUI_TOOLS

PHOTOREC = "photorec|recover|שחזור קבצים לפי חתימה|ro|disk:הדיסק לחילוץ|מחלץ קבצים מדיסק גולמי לפי סוג\n"
TOOLS_P = TOOLS + PHOTOREC                       # photorec is the eighth row: index 7
PARTS_P = "sda1|sda|104857600|vfat|EFI\nsda2|sda|16777216||\nsda3|sda|200000000000|ntfs|Windows\n"
DEST = "בדיסק-און-קי שהמחשב עלה ממנו|/data/recovered/photorec/|41 GB\n"
PREV = "2026-11-22_091200|/dev/sda3:other:free:img-office-pdf:paranoid:new|1663\n"

EXTRA_REPORT = r'''
    { int rows = 0; for (int i = 0; i < a->nhits; i++) if (a->hits[i].id >= HIT_PRW_ROW && a->hits[i].id < HIT_PRW_NEXT) rows++;
      printf("# prw step=%%d disk=%%d part=%%d fs=%%d free=%%d fams=%%d opts=%%d prog=%%d pass=%%d files=%%d prev=%%d dest=%%d run=%%d rc=%%d rows=%%d hit2=%%d next=%%d arg=[%%s]\n",
             a->prw.step, a->prw.disk, a->prw.part, a->prw.fs_ext, a->prw.free_only, a->prw.fams, a->prw.opts, a->prw.prog_ok, a->prw.prog_pass,
             a->prw.prog_files, a->prw.prev_ok, a->prw.dest_ok, a->tool_running, a->tool_rc, rows, has_hit(a, HIT_PRW_ROW + 2),
             has_hit(a, HIT_PRW_NEXT), a->prw.started_arg); }
'''
EXTRA_CLICK = r'''
            else if (!strcmp(n, "prw-next")) id = HIT_PRW_NEXT;   else if (!strcmp(n, "prw-back")) id = HIT_PRW_BACK;
            else if (!strcmp(n, "prw-stop")) id = HIT_PRW_STOP;   else if (!strcmp(n, "prw-all")) id = HIT_PRW_ALL;
            else if (!strcmp(n, "prw-none")) id = HIT_PRW_NONE;   else if (!strcmp(n, "prw-resume")) id = HIT_PRW_RESUME;
            else if (!strcmp(n, "prw-fresh")) id = HIT_PRW_FRESH; else if (!strcmp(n, "prw-done")) id = HIT_PRW_DONE;
            else if (!strcmp(n, "prw-again")) id = HIT_PRW_AGAIN;
            else if (!strncmp(n, "row", 3)) id = HIT_PRW_ROW + atoi(n + 3);
            else if (!strncmp(n, "tool", 4) && strcmp(n, "tools")) id = HIT_TOOL_BASE + atoi(n + 4);
'''
EXTRA_ACT = r'''
        else if (!strncmp(act, "w:", 2)) {   /* the agent writes a file next to the state, w:<name>=<text with ~ for newlines> */
            const char *eq = strchr(act + 2, '='); if (!eq) return 6;
            char p[700], body[600]; snprintf(p, sizeof p, "%%s/%%.*s", a.tools_dir, (int)(eq - act - 2), act + 2);
            snprintf(body, sizeof body, "%%s", eq + 1); for (char *q = body; *q; q++) if (*q == '~') *q = '\n';
            FILE *f = fopen(p, "w"); if (!f) return 5; fputs(body, f); fclose(f);
            tools_poll(&a); draw(&a); report(&a); continue;
        }
        else if (!strncmp(act, "rm:", 3)) {
            char p[700]; snprintf(p, sizeof p, "%%s/%%s", a.tools_dir, act + 3); remove(p);
            tools_poll(&a); draw(&a); report(&a); continue;
        }
'''
DRIVER_W = (DRIVER
            .replace("    fflush(stdout);\n}\nstatic int click", EXTRA_REPORT + "    fflush(stdout);\n}\nstatic int click", 1)
            .replace('            else if (!strncmp(n, "disk", 4)) id = HIT_TOOL_DISK_BASE + atoi(n + 4);',
                     '            else if (!strncmp(n, "disk", 4)) id = HIT_TOOL_DISK_BASE + atoi(n + 4);' + EXTRA_CLICK, 1)
            .replace('        else if (!strncmp(act, "result:", 7)) {', EXTRA_ACT + '        else if (!strncmp(act, "result:", 7)) {', 1))


@pytest.fixture(scope="module")
def drv(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("prw-drv")
    (d / "drv.c").write_text(DRIVER_W % {"main_c": (GUI_SRC_DIR / "main.c").as_posix()}, encoding="utf-8")
    srcs = subprocess.run(["make", "-s", "-C", str(GUI), "print-gui-src"],
                          capture_output=True, text=True, timeout=60, check=True, stdin=subprocess.DEVNULL).stdout.split()
    others = [str(GUI / s) for s in srcs if s != "src/main.c"]
    pk = subprocess.run(["pkg-config", "--cflags", "--libs", "pangocairo", "cairo", "libdrm"],
                        capture_output=True, text=True, timeout=60, check=True, stdin=subprocess.DEVNULL).stdout.split()
    cc = shutil.which("cc") or shutil.which("gcc")
    build = subprocess.run([cc, "-O1", "-std=c11", "-D_GNU_SOURCE", f"-I{GUI_SRC_DIR}", "-o", str(d / "drv"),
                            str(d / "drv.c"), *others, *pk, "-lm"],
                           capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr[-3000:]
    return d / "drv"


OPEN = ["f3", "click:tile6", "click:tool7"]      # the toolbox, "שחזור קבצים", photorec


def run(drv, tmp_path, *actions, parts=PARTS_P, files=None, state=BUILD, textlog=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    for name, text in (files or {}).items():
        (tmp_path / name).write_text(text, encoding="utf-8", newline="\n")
    return _run(drv, tmp_path, state, *actions, signed=True, tools=TOOLS_P, parts=parts, textlog=textlog)


def prw(out):
    """every '# prw' line as a dict (the argument may hold ':' -- it is cut by its brackets)."""
    rows = []
    for line in out:
        if line.startswith("# prw "):
            arg = line[line.index("arg=[") + 5:-1]
            rest = line[6:line.index(" arg=[")]
            row = dict(kv.split("=", 1) for kv in rest.split())
            row["arg"] = arg
            rows.append(row)
    return rows


def sent(out):
    return [e for e in _emitted(out) if e.startswith(("tool-run|", "tool-stop|"))]


# --- opening, and the steps ------------------------------------------------------------------------------


@GUI_TOOLS
def test_photorec_opens_its_wizard_not_the_one_button_view(drv, tmp_path):
    out = run(drv, tmp_path, *OPEN)
    s = _states(out)[-1]
    assert s["tools"] == "1" and s["view"] == "4" and s["sel"] == "7", s       # TOOLS_WIZARD
    assert prw(out)[-1]["step"] == "0" and sent(out) == []                      # nothing runs on opening


@GUI_TOOLS
def test_the_full_walk_sends_exactly_the_choices(drv, tmp_path):
    out = run(drv, tmp_path, *OPEN, "click:row0", "click:row5", "click:prw-next",     # disk sda, partition sda3 (ntfs)
              "click:row0", "click:row1", "click:prw-next",                           # ext, then back to "other"
              "click:row3", "click:row8", "click:prw-next",                           # + text, + the rest
              "click:row1", "click:row0", "click:row2", "click:prw-next",             # brute (implies the check), check off (drops brute), keep
              "click:prw-next", files={"photorec-dest": DEST})
    p = prw(out)
    steps = [r["step"] for r in p]
    assert steps[-1] == "5" and "1" in steps and "2" in steps and "3" in steps and "4" in steps, steps
    fs_step = next(r for r in p if r["step"] == "1")
    assert fs_step["fs"] == "0" and fs_step["free"] == "1", fs_step              # ntfs: the marked answers are other + free space only
    assert sent(out) == ["tool-run|photorec|/dev/sda3:other:free:img-office-pdf-txt-rest:keep:new|"], sent(out)
    assert p[-1]["run"] == "1" and p[-1]["arg"].startswith("/dev/sda3:")


@GUI_TOOLS
def test_brute_force_includes_the_check(drv, tmp_path):
    out = run(drv, tmp_path, *OPEN, "click:row0", "click:prw-next", "click:prw-next", "click:prw-next",
              "click:row0", "click:row1")
    assert prw(out)[-2]["opts"] == "0" and prw(out)[-1]["opts"] == "3", prw(out)[-3:]   # check off -> brute on turns it on too


@GUI_TOOLS
def test_the_keyboard_walks_it_too(drv, tmp_path):
    out = run(drv, tmp_path, *OPEN, "c: ", "enter", "enter", "c: ", "left", "c: ", "enter", "enter", "enter",
              files={"photorec-dest": DEST})
    p = prw(out)
    assert sent(out) == ["tool-run|photorec|/dev/sda:other:all:pdf:paranoid:new|"], (sent(out), p[-3:])   # space marks; the whole disk: all, not free
    assert p[-1]["disk"] == "0" and p[-1]["part"] == "-1"


@GUI_TOOLS
def test_enter_without_a_disk_goes_nowhere(drv, tmp_path):
    out = run(drv, tmp_path, *OPEN, "enter")
    assert prw(out)[-1]["step"] == "0" and sent(out) == []


@GUI_TOOLS
def test_no_family_means_no_next(drv, tmp_path):
    out = run(drv, tmp_path, *OPEN, "click:row0", "click:prw-next", "click:prw-next", "click:prw-none", "click:prw-next", "enter")
    p = prw(out)
    assert p[-1]["step"] == "2" and p[-1]["fams"] == "0" and p[-1]["next"] == "0", p[-1]
    out = run(drv, tmp_path / "b", *OPEN, "click:row0", "click:prw-next", "click:prw-next", "click:prw-all", "click:prw-next")
    assert prw(out)[-2]["fams"] == "511" and prw(out)[-1]["step"] == "3"


@GUI_TOOLS
def test_free_space_is_off_for_a_filesystem_photorec_does_not_read(drv, tmp_path):
    # rows: 0 1 the disks, 2 the whole disk, 3 sda1 (vfat), 4 sda2 (no filesystem found), 5 sda3 (ntfs)
    out = run(drv, tmp_path, *OPEN, "click:row0", "click:row5", "click:prw-next")
    assert prw(out)[-1]["hit2"] == "1" and prw(out)[-1]["free"] == "1"
    out = run(drv, tmp_path / "b", *OPEN, "click:row0", "click:row3", "click:prw-next")
    assert prw(out)[-1]["hit2"] == "1"                                                    # FAT is read
    out = run(drv, tmp_path / "c", *OPEN, "click:row0", "click:row4", "click:prw-next")
    p = prw(out)[-1]
    assert p["step"] == "1" and p["hit2"] == "0" and p["free"] == "0", p
    out = run(drv, tmp_path / "d", *OPEN, "click:row0", "click:row2", "click:prw-next")  # the whole disk
    assert prw(out)[-1]["hit2"] == "0" and prw(out)[-1]["free"] == "0"


@GUI_TOOLS
def test_the_two_options_that_cannot_be_sent_are_not_clickable(drv, tmp_path):
    out = run(drv, tmp_path, *OPEN, "click:row0", "click:prw-next", "click:prw-next", "click:prw-next")
    p = prw(out)[-1]
    assert p["step"] == "3" and p["rows"] == "4", p              # check, brute force, keep, low memory -- not partial-cylinder, not expert
    out = run(drv, tmp_path / "b", *OPEN, "click:row0", "click:prw-next", "click:prw-next", "click:prw-next", "click:row4", "click:row5")
    assert "nohit row4" in out and "nohit row5" in out, out[-4:]


@GUI_TOOLS
def test_without_a_destination_the_run_cannot_start(drv, tmp_path):
    out = run(drv, tmp_path, *OPEN, "click:row0", "click:prw-next", "click:prw-next", "click:prw-next", "click:prw-next", "click:prw-next")
    p = prw(out)[-1]
    assert p["step"] == "4" and p["dest"] == "0" and p["next"] == "0" and sent(out) == [], p     # drawn off, no hit: it stays on step 5
    assert "nohit prw-next" in out
    out = run(drv, tmp_path / "b", *OPEN, "click:row0", "click:prw-next", "click:prw-next", "click:prw-next", "click:prw-next",
              "click:prw-next", files={"photorec-dest": DEST})
    assert sent(out) and prw(out)[-1]["run"] == "1"


@GUI_TOOLS
def test_esc_goes_a_step_back_and_from_the_first_to_the_list(drv, tmp_path):
    out = run(drv, tmp_path, *OPEN, "click:row0", "click:prw-next", "click:prw-next", "esc", "esc", "esc")
    steps = [r["step"] for r in prw(out)]
    assert steps[-4:-1] == ["2", "1", "0"], steps
    assert _states(out)[-1]["view"] == "1", _states(out)[-1]          # TOOLS_CAT: the list it came from


# --- the earlier run: explicit, never guessed ---------------------------------------------------------------------


@GUI_TOOLS
def test_an_unfinished_run_is_asked_about_before_step_one(drv, tmp_path):
    out = run(drv, tmp_path, *OPEN, files={"photorec-prev": PREV, "photorec-dest": DEST})
    assert prw(out)[-1]["step"] == "7" and prw(out)[-1]["prev"] == "1" and sent(out) == []


@GUI_TOOLS
def test_continue_sends_the_earlier_choices_with_its_folder_and_start_over_is_a_fresh_wizard(drv, tmp_path):
    out = run(drv, tmp_path, *OPEN, "click:prw-resume", files={"photorec-prev": PREV, "photorec-dest": DEST})
    assert sent(out) == ["tool-run|photorec|/dev/sda3:other:free:img-office-pdf:paranoid:resume-2026-11-22_091200|"], sent(out)
    out = run(drv, tmp_path / "b", *OPEN, "click:prw-fresh", files={"photorec-prev": PREV, "photorec-dest": DEST})
    assert prw(out)[-1]["step"] == "0" and sent(out) == []
    out = run(drv, tmp_path / "c", *OPEN, "esc", files={"photorec-prev": PREV})
    assert sent(out) == [] and _states(out)[-1]["view"] == "1"


@GUI_TOOLS
def test_a_finished_run_is_not_offered(drv, tmp_path):
    out = run(drv, tmp_path, *OPEN, "rm:photorec-prev", files={"photorec-prev": PREV})
    assert prw(out)[-1]["prev"] == "0"


# --- the run: live numbers, stop, the result ------------------------------------------------------------------------


def start(extra=()):
    return [*OPEN, "click:row0", "click:row5", "click:prw-next", "click:prw-next", "click:prw-next", "click:prw-next", "click:prw-next", *extra]


@GUI_TOOLS
def test_the_numbers_come_from_the_agents_file_and_an_absent_file_is_not_known(drv, tmp_path):
    out = run(drv, tmp_path, *start(["w:tool-progress=1|1663|jpg:1204,png:312~", "rm:tool-progress"]), files={"photorec-dest": DEST})
    p = prw(out)
    live = next(r for r in p if r["prog"] == "1")
    assert live["pass"] == "1" and live["files"] == "1663", live
    assert p[-1]["prog"] == "0", p[-1]                                  # file gone: no count, no percent -- "עוד לא נספר דבר"


@GUI_TOOLS
def test_stop_is_a_record_of_its_own(drv, tmp_path):
    out = run(drv, tmp_path, *start(["click:prw-stop"]), files={"photorec-dest": DEST})
    assert sent(out)[-1] == "tool-stop|photorec" and sent(out)[-2].startswith("tool-run|photorec|"), sent(out)


@GUI_TOOLS
def test_esc_while_it_runs_leaves_the_toolbox_and_the_run_goes_on(drv, tmp_path):
    out = run(drv, tmp_path, *start(["esc", "f3"]), files={"photorec-dest": DEST})
    s = _states(out)
    assert s[-2]["tools"] == "0" and s[-1]["tools"] == "1", s[-3:]
    assert s[-1]["view"] == "4" and prw(out)[-1]["run"] == "1" and prw(out)[-1]["step"] == "5"     # back on the wizard, still running
    assert not any(e == "tool-stop|photorec" for e in sent(out))


@GUI_TOOLS
def test_the_result_arrives_and_the_screen_is_the_result(drv, tmp_path):
    outf = tmp_path / "out.txt"
    outf.parent.mkdir(parents=True, exist_ok=True)
    outf.write_text("נספרו ביעד: 1702 קבצים, 3118000 KB (out).\nלפי סוג: jpg 1231 · png 318\nמשך: 3960 שניות\n", encoding="utf-8")
    out = run(drv, tmp_path, *start([f"result:photorec|0|{outf.as_posix()}|1"]), files={"photorec-dest": DEST})
    p = prw(out)[-1]
    assert p["run"] == "0" and p["rc"] == "0" and p["step"] == "6", p
    out = run(drv, tmp_path / "b", *start([f"result:photorec|2|{outf.as_posix()}|1", "click:prw-done"]), files={"photorec-dest": DEST})
    assert _states(out)[-1]["view"] == "1"                              # "סיום": back to the list


@GUI_TOOLS
def test_a_result_without_a_count_line_says_not_counted_not_minus_one(drv, tmp_path):
    """#5575: rc 0 and no "נספרו ביעד" line (a cut output, a changed agent): the count is -1 inside, and the screen said
    "השחזור הסתיים — -1 קבצים" in its title beside a card that said "לא נספר". No screen text may carry the -1."""
    outf = tmp_path / "out.txt"
    outf.parent.mkdir(parents=True, exist_ok=True)
    outf.write_text("לפי סוג: jpg 1231 · png 318\nמשך: 3960 שניות\n", encoding="utf-8")
    log = tmp_path / "text.log"
    out = run(drv, tmp_path, *start([f"result:photorec|0|{outf.as_posix()}|1"]), files={"photorec-dest": DEST}, textlog=log)
    assert prw(out)[-1]["step"] == "6" and prw(out)[-1]["rc"] == "0", prw(out)[-1]
    texts = log.read_text(encoding="utf-8").splitlines()
    assert "השחזור הסתיים — לא נספר" in texts, [t for t in texts if "השחזור" in t]
    assert not [t for t in texts if "-1" in t and "קבצים" in t], [t for t in texts if "-1" in t]
    assert "לא נספר" in texts                                            # the card's own head, unchanged


# --- what the agent writes: the partition list as it really is ---------------------------------------------------------


@GUI_TOOLS
def test_the_partition_lines_the_agent_really_writes_are_read(drv, tmp_path):
    agent = "/dev/sda1|/dev/sda|104857600|vfat|EFI\n/dev/sda3|/dev/sda|200000000000|ntfs|Windows\n"
    out = run(drv, tmp_path, *OPEN, "click:row0", "click:row4", "click:prw-next", parts=agent)
    p = prw(out)[-1]
    assert p["step"] == "1" and p["part"] == "1" and p["free"] == "1", p     # sda3 was found and is NTFS
    out = run(drv, tmp_path / "b", *OPEN, "click:row0", "click:row4", "click:prw-next", "click:prw-next", "click:prw-next",
              "click:prw-next", "click:prw-next", parts=agent, files={"photorec-dest": DEST})
    assert sent(out) == ["tool-run|photorec|/dev/sda3:other:free:img-office-pdf:paranoid:new|"], sent(out)     # one /dev/, not two
