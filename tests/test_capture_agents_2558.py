"""#2558 (mockup 20 of 01/12): a capture warns that the image carries a security/monitoring agent.

Not blocking, read-only (ntfsls reads the raw partition), and THREE answers per partition: found, not found,
not checked -- "could not check" is its own note, never "clean". The initial list is from public install paths;
the real one is built on the college's build machine (#2558), and these tests hold the mechanism, not the list.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "agent/lib/capture/secagents.sh"
SH = shutil.which("sh")
pytestmark = pytest.mark.skipif(not SH, reason="POSIX sh is required")

PARTS = "1|esp|u1|2048|204800\n3|win|u3|206848|1000000\n4|swap|u4|1206848|2048\n"
STUBS = ('log() { echo "$*" >> "$RUN_DIR/log"; }\n'
         'partition_node() { echo "/dev/$1$2"; }\n'
         '_fs_of() { case "$1" in *1) echo vfat ;; *3) echo ntfs ;; *4) echo swap ;; *) echo unknown ;; esac; }\n')


def lab(tmp_path: Path, present: str = "", win_rc: int = 0, ntfsls: bool = True) -> dict[str, str]:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (tmp_path / "run/targets/sda").mkdir(parents=True)
    (tmp_path / "parts.txt").write_text(PARTS, encoding="utf-8", newline="\n")
    (tmp_path / "present.txt").write_text(present, encoding="utf-8", newline="\n")
    if ntfsls:
        tool = bindir / "ntfsls"
        tool.write_text('#!/bin/sh\necho "$*" >> "$RUN_DIR/ntfsls.calls"\n'
                        '[ "$3" = /Windows ] && exit "$WIN_RC"\n'
                        'grep -qxF -- "$3" "$PRESENT" && exit 0; exit 1\n', encoding="utf-8", newline="\n")
        tool.chmod(0o755)
    env = os.environ.copy()
    env.update(RUN_DIR=str(tmp_path / "run"), PRESENT=str(tmp_path / "present.txt"), WIN_RC=str(win_rc))
    env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
    return env


def note(tmp_path: Path, env: dict[str, str], times: int = 1, before: str = "") -> tuple[int, str]:
    err = tmp_path / "run/targets/sda/error"
    if before:
        err.write_text(before + "\n", encoding="utf-8", newline="\n")
    calls = "".join(f'capture_agents_note sda "{(tmp_path / "parts.txt").as_posix()}"\n' for _ in range(times))
    body = ". " + SCRIPT.as_posix() + "\n" + STUBS + calls + "echo rc=$?"
    done = subprocess.run([SH, "-c", body], env=env, text=True, encoding="utf-8", errors="replace",
                          capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
    assert "rc=0" in done.stdout, (done.stdout, done.stderr)
    return done.returncode, err.read_text(encoding="utf-8").strip() if err.exists() else ""


def test_an_image_with_agents_gets_a_note_naming_each_one_and_where(tmp_path):
    env = lab(tmp_path, "/Program Files/SentinelOne\n/Windows/System32/drivers/CrowdStrike\n")
    _, text = note(tmp_path, env)
    assert "SentinelOne (/Program Files/SentinelOne)" in text and "CrowdStrike Falcon" in text
    assert text.startswith("נמצאו 2 סוכנים שנרשמו באימג' עם זהות מכונה: ") and "לא שונה דבר בדיסק." in text
    assert "CrowdStrike Falcon (/Windows/System32/drivers/CrowdStrike); SentinelOne (/Program Files/SentinelOne)." in text
    assert "sysprep" not in text                             # what to do is the screens' own paragraph (mockup 20), not the note
    assert "לא הצלחנו" not in text


def test_the_list_follows_what_was_measured_on_a_real_windows_11(tmp_path):
    """01/12, a clean HP Windows 11 image: Defender for Endpoint's folder is there on every Windows 11 (no warning),
    HP Touchpoint Analytics holds a machine identity registered with HP's cloud (a warning)."""
    _, clean = note(tmp_path, lab(tmp_path, "/ProgramData/Microsoft/Windows Defender Advanced Threat Protection\n"))
    assert clean == ""
    again = tmp_path / "again"
    again.mkdir()
    _, text = note(again, lab(again, "/ProgramData/HP/HP Touchpoint Analytics Client\n"))
    assert text.startswith("נמצא סוכן אחד שנרשם באימג' עם זהות מכונה: HP Touchpoint Analytics (/ProgramData/HP/")


def test_a_clean_image_gets_no_note_at_all(tmp_path):
    _, text = note(tmp_path, lab(tmp_path, ""))
    assert text == ""


def test_a_partition_that_could_not_be_read_is_not_reported_as_clean(tmp_path):
    _, text = note(tmp_path, lab(tmp_path, "/Program Files/Sophos\n", win_rc=1))
    assert "לא הצלחנו לבדוק סוכנים במחיצה 3" in text
    assert "נמצאו" not in text and "Sophos" not in text      # a failed control probe means nothing was learned


def test_a_missing_tool_is_not_checked_not_clean(tmp_path):
    env = lab(tmp_path, ntfsls=False)
    env["PATH"] = str(tmp_path / "bin")                      # no ntfsls anywhere; sh itself is called by path
    env["PATH"] += os.pathsep + os.path.dirname(SH)
    _, text = note(tmp_path, env)
    assert "לא הצלחנו לבדוק סוכנים במחיצה 3" in text


def test_only_ntfs_partitions_are_read_and_only_through_ntfsls(tmp_path):
    env = lab(tmp_path, "")
    note(tmp_path, env)
    calls = (tmp_path / "run/ntfsls.calls").read_text(encoding="utf-8").splitlines()
    assert calls and all(c.endswith("/dev/sda3") for c in calls) and all(c.startswith("-f -p ") for c in calls)


def test_the_note_is_written_once_and_joins_an_existing_note(tmp_path):
    env = lab(tmp_path, "/Program Files/ESET\n")
    _, text = note(tmp_path, env, times=2, before="מחיצה 3: מוצפן ב-BitLocker")
    assert text.startswith("מחיצה 3: מוצפן ב-BitLocker · נמצא סוכן אחד שנרשם באימג'")
    assert text.count("ESET (/Program Files/ESET)") == 1


def test_the_check_only_reads_and_it_is_wired_into_the_capture_before_the_first_byte():
    source = SCRIPT.read_text(encoding="utf-8")
    code = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#"))
    assert not re.search(r"\b(mount|umount|dd|ntfsresize|ntfsfix|sgdisk|parted)\b|>\s*/dev/(?!null)", code)
    assert 'capture_agents_note "$_disk" "$_parts"' in (ROOT / "agent/lib/capture/capture.sh").read_text(encoding="utf-8")
    agent = (ROOT / "agent/imagesrv-agent").read_text(encoding="utf-8")
    assert agent.index('"$LIB_DIR/secagents.sh"') < agent.index('"$LIB_DIR/capture.sh"')


def test_no_list_entry_can_break_the_notes_grammar_the_screens_parse(tmp_path):
    """The two screens split the list on "; " and each entry at " (/": a name or path holding either is a lie on screen."""
    done = subprocess.run([SH, "-c", ". " + SCRIPT.as_posix() + "\nsecurity_agents_list"], text=True, encoding="utf-8",
                          capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
    rows = [line.split("|") for line in done.stdout.splitlines() if line]
    assert len(rows) >= 10 and all(len(r) == 3 for r in rows), rows
    for _id, name, path in rows:
        assert "; " not in name + path and " (/" not in name and path.startswith("/"), (name, path)


def test_the_note_is_exactly_what_the_console_and_the_gui_tables_parse(tmp_path):
    """The same sentence is a literal in tests/capture_detail_panel.test.cjs and tests/test_native_gui_agents_2558.py: one grammar, three readers."""
    env = lab(tmp_path, "/Windows/System32/drivers/CrowdStrike\n/Program Files (x86)/Tanium\n")
    _, text = note(tmp_path, env)
    assert text == ("נמצאו 2 סוכנים שנרשמו באימג' עם זהות מכונה: CrowdStrike Falcon (/Windows/System32/drivers/CrowdStrike); "
                    "Tanium (/Program Files (x86)/Tanium). אחרי שיכפול, כל המחשבים יציגו אותה זהות מול שרת הניהול של הסוכן. "
                    "לא שונה דבר בדיסק.")


def test_the_console_reads_the_same_sentence_as_a_table():
    """tests/capture_detail_panel.test.cjs holds the console reader (capAgentsParse); this runs its #2558 tests with node."""
    node = shutil.which("node")
    assert node, "node is required: the console's reader of the agents sentence is tested with it"
    done = subprocess.run([node, "--test", "--test-name-pattern=#2558", str(ROOT / "tests/capture_detail_panel.test.cjs")],
                          text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-1000:]
    assert "pass 4" in done.stdout, done.stdout[-1500:]          # four tests ran -- not zero, not a filter that matched nothing
