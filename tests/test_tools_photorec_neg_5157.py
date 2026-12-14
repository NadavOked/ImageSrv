"""#5157 -- negative control for `agent/lib/tools/tools_photorec.sh`: the mutants that survived the photorec tests
(`test_tools_photorec_2804.py`, `test_tools_photorec_wizard_2804.py`, `test_tools_carve_2804.py`).

* a filesystem answer outside the closed list (`ext|other`) is let through -> `test_a_filesystem_answer_outside_the_two_runs_nothing`
* the free space of the wizard flips to GB one KB late (`-ge 1048576` -> `-gt`) -> `test_the_free_space_of_the_wizard_is_shown_in_gb_from_exactly_one_gb`
* the progress line of a folder with no files says nothing where it should say 0 (`t + 0` -> `t`)
  -> `test_progress_of_a_search_that_found_nothing_says_zero_files`
* the log needs a pass AND a normal end (`&&` -> `||`)  -> `test_a_log_that_never_began_a_pass_is_not_a_finished_search`
* more files on disk than the log reports pass (`=` -> `-ge`)  -> `test_more_files_on_disk_than_the_log_reports_are_not_a_match`
* the exit code of photorec is dropped from the verdict (`return "$2"` -> `return 0`)
  -> `test_a_photorec_that_exits_with_an_error_after_a_complete_log_is_not_finished`
* a killed silent photorec is reported with another code (`WAIT_TIMED_OUT` -> 0, or the kill not marked)
  -> `test_a_killed_silent_photorec_reports_the_timeout_code_and_not_the_exit_of_the_kill`
* a resumed run keeps `resume-` in wizard.args (`sed` -> `cat`)  -> `test_a_resumed_run_records_that_it_is_a_new_one_so_the_next_resume_offer_is_not_a_resume_of_a_resume`
* one folder or two are told apart wrongly (`=` -> `!=`)  -> `test_the_result_names_one_folder_or_the_range_of_the_folders_photorec_opened`

Not tested, and why: the tick parity of the progress write (`$(($3 % 2)) -eq 1` -> `-eq 0`) -- the first tick is 0,
so the mutant writes one tick EARLIER and then every other tick, as before; what differs is the tick the first line
appears on, which a test can only see by timing a sleep (flaky by construction).
"""

from __future__ import annotations

import shlex

import pytest
from test_tools_carve_2804 import BASH, calls, dests, fake, output, run, sh
from test_tools_photorec_2804 import PHOTOREC
from test_tools_photorec_wizard_2804 import (
    PHOTOREC_SLOW,
    arg,
    ceiling_run,
    photorec_n_room,
    stamp_of,
    wroom,
)

pytestmark = pytest.mark.skipif(not BASH, reason="bash")


def test_a_filesystem_answer_outside_the_two_runs_nothing(tmp_path):
    case = wroom(tmp_path)
    assert run(case, "photorec", arg(fs="zfs"))[1] == "rc=2"
    assert calls(case) == ""


def test_progress_of_a_search_that_found_nothing_says_zero_files(tmp_path):
    case = wroom(tmp_path)
    fake(case / "bin", "photorec", PHOTOREC_SLOW.replace('-lt 3', '-lt 0'))
    wait = ('for i in 1 2 3 4 5 6 7 8 9 10; do [ -s "$GUI_DIR/tool-progress" ] && break; sleep 1; done\n'
            'cat "$GUI_DIR/tool-progress" > "$CASE/progress"; tools_gui_stop')
    sh(case, 'GUI_DIR="$CASE/gui"; mkdir -p "$GUI_DIR"\n'
             f'( tools_run photorec {shlex.quote(arg(fams="img"))} lab-pc; echo "rc=$?" > "$CASE/rc" ) &\n'
             f'bg=$!\n{wait}\nwait $bg')
    assert (case / "progress").read_text().strip() == "1|0|"


@pytest.mark.parametrize("kb,shown", [("1048576", "1 GB"), ("1048575", "1023 MB"), ("3145728", "3 GB")])
def test_the_free_space_of_the_wizard_is_shown_in_gb_from_exactly_one_gb(tmp_path, kb, shown):
    case = wroom(tmp_path)
    (case / "df.kb").write_text(kb)
    sh(case, 'GUI_DIR="$CASE/gui"; mkdir -p "$GUI_DIR"; tools_photorec_prev')
    assert (case / "gui/photorec-dest").read_text().strip().endswith(f"|{shown}"), (case / "gui/photorec-dest").read_text()


def test_a_log_that_never_began_a_pass_is_not_a_finished_search(tmp_path):
    case = wroom(tmp_path)
    no_pass = PHOTOREC.replace('echo "Pass 1 (blocksize=4096) STATUS_EXT2_OFF" >> photorec.log', "true")                       .replace('echo "Pass 1 +$n files" >> photorec.log', "true")
    fake(case / "bin", "photorec", no_pass)
    _, rc = run(case, "photorec", arg())
    assert rc == "rc=2" and "לא סיים את החיפוש" in output(case, "photorec"), output(case, "photorec")


def test_more_files_on_disk_than_the_log_reports_are_not_a_match(tmp_path):
    case = wroom(tmp_path)
    (case / "total.log").write_text("2")                  # three files were saved
    _, rc = run(case, "photorec", arg())
    text = output(case, "photorec")
    assert rc == "rc=2" and "דיווח 2 קבצים ונספרו ביעד 3" in text, text


def test_a_photorec_that_exits_with_an_error_after_a_complete_log_is_not_finished(tmp_path):
    case = wroom(tmp_path)
    (case / "rc.photorec").write_text("1")
    _, rc = run(case, "photorec", arg())
    assert rc == "rc=2" and "החילוץ לא הסתיים כראוי" in output(case, "photorec"), output(case, "photorec")
    [stamp] = dests(case, "photorec")
    assert not (stamp / "out/wizard.done").exists()


def test_a_killed_silent_photorec_reports_the_timeout_code_and_not_the_exit_of_the_kill(tmp_path):
    case = wroom(tmp_path)
    fake(case / "bin", "photorec", PHOTOREC_SLOW.replace("exec sleep 60", 'exec sleep 20'))
    _, rc = ceiling_run(case, arg(fams="img"), 3)
    assert rc == "rc=2"
    assert "(rc 124;" in output(case, "photorec"), output(case, "photorec")


def test_a_resumed_run_records_that_it_is_a_new_one_so_the_next_resume_offer_is_not_a_resume_of_a_resume(tmp_path):
    case = photorec_n_room(tmp_path)
    (case / "photorec.abort").write_text("")
    run(case, "photorec", arg(fams="img-pdf", opts="paranoid"))
    first = stamp_of(case)
    (case / "photorec.abort").unlink()
    run(case, "photorec", arg(fams="img-pdf", opts="paranoid", mode=f"resume-{first.name}"))
    assert (first / "out/wizard.args").read_text().strip() == arg(fams="img-pdf", opts="paranoid")


def test_the_result_names_one_folder_or_the_range_of_the_folders_photorec_opened(tmp_path):
    case = photorec_n_room(tmp_path)
    run(case, "photorec", arg(fams="img"))
    assert "תיקיות: recup_dir.1\n" in output(case, "photorec")
    first = stamp_of(case)
    (first / "out/wizard.done").unlink()                  # as if the first search had been cut
    run(case, "photorec", arg(fams="img", mode=f"resume-{first.name}"))
    assert "תיקיות: recup_dir.1 … recup_dir.2\n" in output(case, "photorec"), output(case, "photorec")
