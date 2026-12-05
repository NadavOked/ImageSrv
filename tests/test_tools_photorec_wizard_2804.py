"""#2804: the photorec WIZARD (mockup 14 page 11) -- the shell side. The argument
is six ':'-fields from closed vocabularies; each choice becomes exactly the
photorec `/cmd` words that were measured on the real 7.2-0.1 (tr2, 23/11):
`partition_none,options,..,fileopt,everything,..,<wholespace|freespace>,search`;
`partition_<n>`, `resume` and `options,expert` are NOT used (a syntax error,
a syntax error, and a process that never returns).

Runs through the real framework (tools_run) with a fake photorec on the same
fake machine as test_tools_photorec_2804 (whose fake is reused for the
command-line cases; the resume and stop cases need a photorec that numbers
recup_dir.N like the real one and one that can be killed).
"""

from __future__ import annotations

import re
import shlex
import subprocess
import time

import pytest

from native import requires_native
from test_tools_carve_2804 import BASH, calls, dests, fake, output, prelude, room, run, sh
from test_tools_photorec_2804 import PHOTOREC, photorec_room

pytestmark = requires_native(("bash", BASH))

BLKID = r'''
case "$*" in *"/dev/sda1"*) ;; *) exit 2 ;; esac
[ -f "$CASE/blkid.type" ] || exit 4
cat "$CASE/blkid.type"
'''

# Like the real one: a second run in the same folder opens recup_dir.<next>, and the
# log is appended to / recreated in the current folder.
PHOTOREC_N = PHOTOREC.replace('mkdir -p "$prefix.1" || exit 65', 'k=1; while [ -d "$prefix.$k" ]; do k=$((k + 1)); done; mkdir -p "$prefix.$k" || exit 65') \
    .replace('> "$prefix.1/f$i.png"', '> "$prefix.$k/f$i.png"').replace('echo \'<report/>\' > "$prefix.1/report.xml"', 'echo \'<report/>\' > "$prefix.$k/report.xml"')

# brute force: an earlier pass already printed a (smaller, cumulative) Total line -- measured on the real one
PHOTOREC_BF = PHOTOREC.replace('echo "Pass 1 +$n files" >> photorec.log', 'echo "Total: 1 files found" >> photorec.log; echo "Pass 1 +$n files" >> photorec.log')

# A photorec that has found three files and is still searching until it is killed.
PHOTOREC_SLOW = r'''
printf 'photorec %s\n' "$*" >> "$CASE/called"
prefix=""; prev=""
for a in "$@"; do [ "$prev" = /d ] && prefix=$a; prev=$a; done
echo "Pass 1 (blocksize=4096) STATUS_EXT2_OFF" > photorec.log
mkdir -p "$prefix.1"; i=0; while [ "$i" -lt 3 ]; do echo d > "$prefix.1/f$i.png"; i=$((i + 1)); done
: > "$CASE/ran"
exec sleep 60
'''


def wroom(tmp_path):
    case = photorec_room(tmp_path)
    fake(case / "bin", "blkid", BLKID)
    return case


def arg(dev="/dev/sda", fs="other", scope="all", fams="pdf", opts="none", mode="new"):
    return ":".join([dev, fs, scope, fams, opts, mode])


def last_call(case):
    return calls(case).strip().splitlines()[-1]


def cmdline(case):
    found = re.findall(r"/cmd (\S+) (\S+) \(in", calls(case))
    assert found, calls(case)
    return found[-1]


def test_the_wizard_runs_the_exact_command_with_options_and_families(tmp_path):
    case = wroom(tmp_path)
    rc = run(case, "photorec", arg(fams="img-pdf", opts="paranoid"))[1]
    assert rc == "rc=0", output(case, "photorec")
    src, cmd = cmdline(case)
    assert src == "/dev/sda"
    assert cmd == ("partition_none,options,paranoid,keep_corrupted_file_no,"
                   "fileopt,everything,disable,jpg,enable,png,enable,gif,enable,bmp,enable,tif,enable,psd,enable,"
                   "raf,enable,orf,enable,ico,enable,pdf,enable,wholespace,search")
    assert "expert" not in cmd and "resume" not in cmd and "partition_1" not in cmd


@pytest.mark.parametrize("fams,types", [
    ("pdf", ["pdf"]), ("txt", ["txt"]), ("exe", ["exe"]),
    ("office", ["doc", "zip"]), ("arch", ["zip", "rar", "7z"]),
    ("video", ["mov", "riff", "mkv", "mpg", "flv"]), ("audio", ["mp3", "riff", "flac", "ogg"]),
    ("office-arch", ["doc", "zip", "rar", "7z"]),                    # zip once: Office's and the archives'
])
def test_each_family_enables_exactly_its_photorec_type_names(tmp_path, fams, types):
    case = wroom(tmp_path)
    assert run(case, "photorec", arg(fams=fams))[1] == "rc=0", output(case, "photorec")
    _, cmd = cmdline(case)
    got = re.search(r"fileopt,everything,disable,(.*),wholespace", cmd).group(1)
    assert got == ",".join(f"{t},enable" for t in types), cmd


def test_rest_enables_everything_and_disables_only_the_families_not_chosen(tmp_path):
    case = wroom(tmp_path)
    assert run(case, "photorec", arg(fams="pdf-rest"))[1] == "rc=0", output(case, "photorec")
    _, cmd = cmdline(case)
    opt = re.search(r"fileopt,everything,enable,(.*),wholespace", cmd).group(1).split(",")
    off = opt[0::2]
    assert "pdf" not in off and "jpg" in off and "txt" in off and "exe" in off
    assert opt[1::2] == ["disable"] * len(off)
    # a type a chosen family owns stays on, though another (unchosen) family also lists it
    assert run(case, "photorec", arg(fams="office-rest"))[1] == "rc=0"
    _, cmd = cmdline(case)
    assert "zip,disable" not in cmd and "doc,disable" not in cmd and "rar,disable" in cmd


@pytest.mark.parametrize("opts,words", [
    ("none", "options,paranoid_no,keep_corrupted_file_no"),
    ("paranoid", "options,paranoid,keep_corrupted_file_no"),
    ("brute", "options,paranoid_bf,keep_corrupted_file_no"),
    ("paranoid-brute-keep-lowmem", "options,paranoid_bf,keep_corrupted_file,lowmem"),
    ("keep", "options,paranoid_no,keep_corrupted_file"),
])
def test_the_options_map_to_photorecs_own_words(tmp_path, opts, words):
    case = wroom(tmp_path)
    assert run(case, "photorec", arg(opts=opts))[1] == "rc=0", output(case, "photorec")
    assert cmdline(case)[1].startswith(f"partition_none,{words},fileopt"), cmdline(case)


def test_an_ext_answer_turns_ext_mode_on(tmp_path):
    case = wroom(tmp_path)
    assert run(case, "photorec", arg(fs="ext", opts="paranoid"))[1] == "rc=0"
    assert ",mode_ext2,fileopt," in cmdline(case)[1]


def test_a_partition_is_the_source_itself_and_free_space_needs_a_filesystem_blkid_reads(tmp_path):
    case = wroom(tmp_path)
    (case / "blkid.type").write_text("ntfs\n")
    assert run(case, "photorec", arg("/dev/sda1", scope="free"))[1] == "rc=0", output(case, "photorec")
    src, cmd = cmdline(case)
    assert src == "/dev/sda1" and cmd.endswith(",freespace,search"), (src, cmd)


@pytest.mark.parametrize("blkid_type", [None, "swap", "crypto_LUKS"])
def test_free_space_on_a_filesystem_photorec_cannot_read_is_refused_not_run_as_everything(tmp_path, blkid_type):
    case = wroom(tmp_path)
    if blkid_type:
        (case / "blkid.type").write_text(blkid_type + "\n")
    assert run(case, "photorec", arg("/dev/sda1", scope="free"))[1] == "rc=2"
    assert 'בחרו "בכל המחיצה"' in output(case, "photorec")
    assert calls(case) == ""


def test_free_space_of_a_whole_disk_is_refused(tmp_path):
    case = wroom(tmp_path)
    (case / "blkid.type").write_text("ntfs\n")
    assert run(case, "photorec", arg("/dev/sda", scope="free"))[1] == "rc=2" and calls(case) == ""


@pytest.mark.parametrize("bad", [
    arg(fs="btrfs"), arg(scope="some"), arg(fams=""), arg(fams="img-games"), arg(opts="expert"),
    arg(opts="paranoid-expert"), arg(mode="restart"), arg(mode="resume-"), arg(mode="resume-2026/11"),
    arg() + ":extra", "/dev/sda:other:all:pdf:none", "sda:other:all:pdf:none:new",
    arg("/dev/loop0"), arg("/dev/sdb"), arg("/dev/sdz"), arg("/dev/../sda"),
])
def test_anything_outside_the_vocabularies_runs_nothing(tmp_path, bad):
    case = wroom(tmp_path)
    assert run(case, "photorec", bad)[1] == "rc=2", output(case, "photorec")
    assert calls(case) == ""
    assert not (case / "usbdata/recovered").exists()


def test_a_log_with_a_total_per_pass_is_read_by_its_last_one(tmp_path):
    case = wroom(tmp_path)
    fake(case / "bin", "photorec", PHOTOREC_BF)
    assert run(case, "photorec", arg(opts="brute"))[1] == "rc=0", output(case, "photorec")
    assert "נספרו ביעד: 3 קבצים" in output(case, "photorec")


def test_the_old_one_button_run_is_unchanged(tmp_path):
    case = wroom(tmp_path)
    assert run(case, "photorec", "/dev/sda")[1] == "rc=0"
    assert cmdline(case)[1] == "partition_none,wholespace,search"


# --- resume: explicit, into the same folder, never guessed --------------------------------------

def stamp_of(case):
    [d] = dests(case, "photorec")
    return d


def photorec_n_room(tmp_path):
    case = wroom(tmp_path)
    fake(case / "bin", "photorec", PHOTOREC_N)
    return case


def test_a_cut_run_is_resumed_into_the_same_folder_and_what_was_saved_stays(tmp_path):
    case = photorec_n_room(tmp_path)
    (case / "photorec.abort").write_text("")
    a = arg(fams="img", opts="paranoid")
    assert run(case, "photorec", a)[1] == "rc=2"                       # cut: the log has no end
    first = stamp_of(case)
    assert (first / "out/wizard.args").read_text().strip() == a and not (first / "out/wizard.done").exists()
    (case / "photorec.abort").unlink()
    rc = run(case, "photorec", arg(fams="img", opts="paranoid", mode=f"resume-{first.name}"))[1]
    text = output(case, "photorec")
    assert rc == "rc=0", text
    assert stamp_of(case) == first                                      # the same folder, no new one
    assert "ממשיך באותה תיקייה" in text and "סורק שוב מההתחלה" in text   # said: photorec has no scripted resume
    assert (first / "out/photorec.log.1").is_file() and (first / "out/photorec.log").is_file()
    assert len(list((first / "out/files").glob("recup_dir.*"))) == 2    # the first run's files are still there
    assert (first / "out/wizard.done").is_file()
    assert "נספרו ביעד: 6 קבצים" in text


def test_resume_of_a_run_that_finished_or_never_existed_is_refused(tmp_path):
    case = photorec_n_room(tmp_path)
    assert run(case, "photorec", arg(mode="resume-2026-01-01_000000"))[1] == "rc=2"
    assert "אין שחזור קודם" in output(case, "photorec") and calls(case) == ""
    assert run(case, "photorec", arg())[1] == "rc=0"
    done = stamp_of(case)
    before = calls(case)
    assert run(case, "photorec", arg(mode=f"resume-{done.name}"))[1] == "rc=2"
    assert "אין שחזור קודם" in output(case, "photorec") and calls(case) == before


def test_resume_of_another_source_is_refused(tmp_path):
    case = photorec_n_room(tmp_path)
    (case / "photorec.abort").write_text("")
    run(case, "photorec", arg("/dev/sda1"))
    first = stamp_of(case)
    before = calls(case)
    assert run(case, "photorec", arg("/dev/sda", mode=f"resume-{first.name}"))[1] == "rc=2"
    assert calls(case) == before


def test_the_unfinished_run_is_offered_to_the_gui_and_a_finished_one_is_not(tmp_path):
    case = photorec_n_room(tmp_path)
    gui = f'GUI_DIR="$CASE/gui"; mkdir -p "$GUI_DIR"; '
    (case / "photorec.abort").write_text("")
    a = arg(fams="img-pdf", opts="paranoid")
    run(case, "photorec", a)
    first = stamp_of(case)
    sh(case, gui + "tools_photorec_prev")
    assert (case / "gui/photorec-prev").read_text().strip() == f"{first.name}|{a}|3"
    (case / "photorec.abort").unlink()
    run(case, "photorec", arg(fams="img-pdf", opts="paranoid", mode=f"resume-{first.name}"))
    sh(case, gui + "tools_photorec_prev")
    assert not (case / "gui/photorec-prev").exists()


# --- live progress and stop ------------------------------------------------------------------------

def start_slow(case, a, extra=""):
    """tools_run in the background, a body to run meanwhile, then wait."""
    fake(case / "bin", "photorec", PHOTOREC_SLOW)
    body = (f'GUI_DIR="$CASE/gui"; mkdir -p "$GUI_DIR"\n'
            f'( tools_run photorec {shlex.quote(a)} lab-pc; echo "rc=$?" > "$CASE/rc" ) &\n'
            f'bg=$!\n{extra}\nwait $bg')
    return sh(case, body)


def test_progress_is_the_pass_and_the_files_really_in_the_folder(tmp_path):
    case = wroom(tmp_path)
    wait = ('for i in 1 2 3 4 5 6 7 8 9 10; do [ -s "$GUI_DIR/tool-progress" ] && break; sleep 1; done\n'
            'cat "$GUI_DIR/tool-progress" > "$CASE/progress"; tools_gui_stop')
    start_slow(case, arg(fams="img"), wait)
    assert (case / "progress").read_text().strip() == "1|3|png:3"
    assert not (case / "gui/tool-progress").exists()                    # none left behind for the next run


def test_stop_ends_the_search_keeps_the_files_and_is_not_finished(tmp_path):
    case = wroom(tmp_path)
    t0 = time.time()
    start_slow(case, arg(fams="img"), 'sleep 1; tools_gui_stop')
    assert time.time() - t0 < 30
    assert (case / "rc").read_text().strip() == "rc=2"
    text = output(case, "photorec")
    assert "נעצר על ידי המפעיל" in text and "נספרו ביעד: 3 קבצים" in text
    assert not (stamp_of(case) / "out/wizard.done").exists()            # so the next start offers "המשך"


def test_a_stop_asked_before_is_not_carried_into_the_next_run(tmp_path):
    case = wroom(tmp_path)
    (case / "run/photorec.stop").write_text("")
    assert run(case, "photorec", arg())[1] == "rc=0", output(case, "photorec")


# --- the kiosk: the record loop stays free while the wizard runs --------------------------------------

DISPATCH = '''. "$LIB_DIR/jsonq.sh"; . "$LIB_DIR/buildmenuitems.sh"; . "$LIB_DIR/guibridge.sh"
GUI_DIR="$CASE/gui"; mkdir -p "$GUI_DIR"; GUI_SCREEN=cloner
'''


def test_a_wizard_run_returns_at_once_and_tool_stop_reaches_it_meanwhile(tmp_path):
    case = wroom(tmp_path)
    fake(case / "bin", "photorec", PHOTOREC_SLOW)
    body = DISPATCH + f'''
token="tool-run|photorec|{arg(fams="img")}|"
t0=$(date +%s); gui_dispatch; echo "run rc=$?" > "$CASE/disp"
[ $(( $(date +%s) - t0 )) -le 3 ] && echo quick >> "$CASE/disp"
sleep 1; token="tool-stop|photorec"; gui_dispatch; echo "stop rc=$?" >> "$CASE/disp"
for i in 1 2 3 4 5 6 7 8 9 10; do [ -s "$GUI_DIR/tool-result" ] && break; sleep 1; done
cat "$GUI_DIR/tool-result" > "$CASE/result"
'''
    sh(case, body)
    d = (case / "disp").read_text().split()
    assert d[:2] == ["run", "rc=0"] and "quick" in d and "rc=0" in d[-1]
    assert re.match(r"photorec\|2\|\S+/tool-photorec\.out\|1$", (case / "result").read_text().strip())


def test_other_tools_are_still_waited_for(tmp_path):
    case = room(tmp_path, ["scalpel"])
    body = DISPATCH + 'token="tool-run|scalpel|/dev/sda|"; gui_dispatch; cat "$GUI_DIR/tool-result"'
    out = sh(case, body)
    assert re.match(r"scalpel\|\d\|", out.stdout.strip().splitlines()[-1]), (out.stdout, out.stderr)


# --- a ceiling for the run: silence ends it, a long run that moves does not ------------------------------
# The first version waited for photorec with a bare `wait` (test_timeouts.py caught it): a photorec that
# hangs would hang the kiosk's tool slot for ever, with not one line in the log. The ceiling is for
# SILENCE (nothing read from the source, nothing written to its log), not for the total time.

# like PHOTOREC_SLOW, but it ends by itself after 20s -- so a missing ceiling shows as a slow test, never a hung one
PHOTOREC_SILENT = PHOTOREC_SLOW.replace("exec sleep 60", 'echo $$ > "$CASE/pid"; exec sleep 20')

# logs a line a second for 8 seconds (a long scan that finds nothing new), then the normal fake
PHOTOREC_LONG = 'k=0; while [ "$k" -lt 8 ]; do echo "scan $k" >> photorec.log; k=$((k + 1)); sleep 1; done\n' + PHOTOREC


def ceiling_run(case, a, stall):
    """tools_run with WAIT_TOOL_STALL_S=<stall>; returns (seconds it took, rc line). A fake that outlives
    the 60s of `sh` cannot happen here: both fakes end by themselves."""
    body = (f'WAIT_TOOL_STALL_S={stall}\nprintf \'y\ny\n\' | tools_run photorec {shlex.quote(a)} lab-pc; echo "rc=$?" > "$CASE/rc"\n'
            f'sleep 1; kill -0 "$(cat "$CASE/pid" 2>/dev/null)" 2>/dev/null && echo alive > "$CASE/alive"; :')
    t0 = time.time()
    sh(case, body)
    return time.time() - t0, (case / "rc").read_text().strip()


def test_a_photorec_that_went_silent_is_killed_after_the_ceiling_and_the_run_says_so(tmp_path):
    case = wroom(tmp_path)
    fake(case / "bin", "photorec", PHOTOREC_SILENT)
    took, rc = ceiling_run(case, arg(fams="img"), 3)
    text = output(case, "photorec")
    assert took < 15, f"the run took {took:.0f}s: nobody ended a photorec that was silent for 3s\n{text}"
    assert rc == "rc=2", text
    assert "שתק 3 שניות" in text and "נהרג" in text
    assert "נספרו ביעד: 3 קבצים" in text                                  # what it saved before it went quiet stays
    assert not (case / "alive").exists()                                  # it is really dead, not only reported
    assert not (stamp_of(case) / "out/wizard.done").exists()              # so the next start offers "המשך"
    assert "פג הזמן: photorec" in (case / "run/agent.log").read_text(encoding="utf-8")


def test_a_long_run_that_keeps_logging_is_not_cut_by_a_ceiling_shorter_than_the_run(tmp_path):
    case = wroom(tmp_path)
    fake(case / "bin", "photorec", PHOTOREC_LONG)
    took, rc = ceiling_run(case, arg(fams="img"), 3)
    text = output(case, "photorec")
    assert took >= 7, f"the run ended after {took:.0f}s: it was cut while it was still logging\n{text}"
    assert rc == "rc=0", text
    assert "שתק" not in text and (stamp_of(case) / "out/wizard.done").exists()
