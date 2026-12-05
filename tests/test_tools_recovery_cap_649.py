"""#649: the recovery folder ("recovered") has a size cap, and a run can be deleted from it.

* Before a run: the room left under the cap must hold what the run needs
  (tooldest_prepare) -- otherwise a refusal, nothing run. A size that cannot be
  read is a refusal, not room (principle 5).
* After a run: a folder over its cap is a partial run (rc 2), like a full disk.
* The cap is one constant, TOOLS_RECOVERY_CAP_KB, and an ESTIMATE
  (server/brain/catalog.toml, T-TOOLS-RECOVERY-CAP): the number is Nadav's to decide.
* Deleting a run is a button: no typed name (Nadav 10/10), and nothing outside the folder.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

import pytest

from test_tools_carve_2804 import LIB, ROOT, fake, output, room, sh

REC = "usbdata/recovered"


def seed(case: Path, rel: str, kb: int) -> Path:
    d = case / REC / rel
    d.mkdir(parents=True)
    (d / "f.bin").write_bytes(b"x" * kb * 1024)
    return d


def env(**kv: object) -> str:
    return "".join(f"export {k}={v}; " for k, v in kv.items())


def tools_run(case: Path, **kv: object):
    out = sh(case, env(**kv) + "tools_run scalpel /dev/sda lab-pc; echo rc=$?")
    return out, out.stdout.splitlines()[-1]


# --- before the run ------------------------------------------------------------------------

def test_a_run_that_does_not_fit_under_the_cap_is_refused_before_it_starts(tmp_path):
    case = room(tmp_path)
    seed(case, "old/run1", 100)
    out, rc = tools_run(case, TOOLS_RECOVERY_CAP_KB=100, TOOLS_DEST_MIN_KB=64)
    text = output(case, "scalpel")
    assert rc == "rc=2", out.stderr + text
    assert "תיקיית השחזור מלאה" in text and "הכלי לא הורץ" in text, text
    assert (case / "called").read_text() == "", "the tool ran although there was no room under the cap"
    assert not (case / REC / "scalpel").exists()


def test_a_run_that_fits_under_the_cap_runs(tmp_path):
    case = room(tmp_path)
    seed(case, "old/run1", 10)
    out, rc = tools_run(case, TOOLS_RECOVERY_CAP_KB=10000, TOOLS_DEST_MIN_KB=64)
    assert rc == "rc=0", out.stderr + output(case, "scalpel")
    assert "scalpel" in (case / "called").read_text()


def test_a_size_that_cannot_be_read_is_a_refusal_not_room(tmp_path):
    case = room(tmp_path)
    seed(case, "old/run1", 1)
    fake(case / "bin", "du", 'printf "5\\t%s\\n" "$2"; exit 1')   # a total printed, but du said it failed
    out, rc = tools_run(case, TOOLS_RECOVERY_CAP_KB=100000, TOOLS_DEST_MIN_KB=64)
    assert rc == "rc=2", out.stderr
    assert "לא ניתן למדוד" in output(case, "scalpel")
    assert (case / "called").read_text() == ""


def test_a_cap_that_is_not_a_number_is_a_refusal(tmp_path):
    case = room(tmp_path)
    _, rc = tools_run(case, TOOLS_RECOVERY_CAP_KB="'2G'")
    assert rc == "rc=2"
    assert "אינה מספר תקין" in output(case, "scalpel")
    assert (case / "called").read_text() == ""


# --- after the run -------------------------------------------------------------------------

def test_a_folder_over_its_cap_after_the_run_is_a_partial_run(tmp_path):
    case = room(tmp_path)
    _, rc = tools_run(case, TOOLS_RECOVERY_CAP_KB=1, TOOLS_DEST_MIN_KB=0)
    text = output(case, "scalpel")
    assert rc == "rc=2", text
    assert "חרגה מהתקרה" in text and "חלקי" in text, text
    assert "חולצו" not in text          # never the green sentence


def test_a_size_that_cannot_be_read_after_the_run_is_not_green(tmp_path):
    case = room(tmp_path)
    # du answers until the carver has run (it leaves $CASE/ran), then fails
    fake(case / "bin", "du", '[ -f "$CASE/ran" ] && exit 1; printf "0\\t%s\\n" "$2"')
    _, rc = tools_run(case, TOOLS_RECOVERY_CAP_KB=100000, TOOLS_DEST_MIN_KB=0)
    assert rc == "rc=2", output(case, "scalpel")


# --- the list and the delete ------------------------------------------------------------------

def test_the_list_has_every_run_and_the_cap_line(tmp_path):
    case = room(tmp_path)
    seed(case, "scalpel/2026-11-30_100000", 8)
    seed(case, "rescue/SER-sda", 200)
    out = sh(case, "TOOLS_RECOVERY_CAP_KB=5000; tooldest_recovery_list; echo rc=$?")
    lines = out.stdout.splitlines()
    assert lines[-1] == "rc=0", out.stderr
    rows = {r.split("|")[0]: r.split("|")[1:] for r in lines[:-1]}
    assert set(rows) == {"scalpel/2026-11-30_100000", "rescue/SER-sda", "cap"}, rows
    assert int(rows["rescue/SER-sda"][0]) >= 200 and int(rows["scalpel/2026-11-30_100000"][0]) >= 8
    assert rows["cap"][1] == "5000"
    assert 8 <= int(rows["cap"][0]) < 200, rows["cap"]      # the cap's bar counts what was recovered, not the images


def test_images_in_rescue_are_outside_the_cap_both_ways(tmp_path):
    """ddrescue/safecopy images are as big as the disk (a 2 GB cap would refuse every
    real one) and a rerun resumes them: neither counted nor refused by the cap."""
    case = room(tmp_path)
    seed(case, "rescue/SER-sdz", 500)
    _, rc = tools_run(case, TOOLS_RECOVERY_CAP_KB=100, TOOLS_DEST_MIN_KB=64)
    assert rc == "rc=0", output(case, "scalpel")            # 500 KB of images did not eat a 100 KB cap
    out = sh(case, "export TOOLS_RECOVERY_CAP_KB=1; printf 'y\\n' | tools_run ddrescue-image /dev/sda lab-pc; echo rc=$?")
    assert out.stdout.splitlines()[-1] == "rc=0", out.stdout + output(case, "ddrescue-image")


def test_delete_removes_one_run_without_a_typed_word(tmp_path):
    case = room(tmp_path)
    seed(case, "scalpel/a", 8)
    keep = seed(case, "scalpel/b", 8)
    out = sh(case, "tooldest_recovery_delete scalpel/a; echo rc=$?")     # the one argument: no confirm
    assert out.stdout.splitlines()[-1] == "rc=0", out.stdout + out.stderr
    assert "נמחקה הריצה scalpel/a" in out.stdout
    assert not (case / REC / "scalpel/a").exists() and keep.exists()


def test_deleting_the_last_run_of_a_tool_removes_its_empty_folder(tmp_path):
    case = room(tmp_path)
    seed(case, "foremost/a", 1)
    sh(case, "tooldest_recovery_delete foremost/a")
    assert not (case / REC / "foremost").exists()
    assert (case / REC).is_dir()


@pytest.mark.parametrize("name", [
    "", "scalpel", "../x", "scalpel/..", "scalpel/.", "./scalpel/a", "/etc/x", "scalpel/a/b",
    "scalpel/a b", "scalpel/;id", "scalpel/.hidden", "scalpel//a"])
def test_a_name_that_is_not_a_run_deletes_nothing(tmp_path, name):
    case = room(tmp_path)
    keep = seed(case, "scalpel/a", 1)
    (case / "outside.txt").write_text("keep")
    out = sh(case, f"tooldest_recovery_delete '{name}'; echo rc=$?")
    assert out.stdout.splitlines()[-1] == "rc=2", out.stdout + out.stderr
    assert keep.exists() and (case / "outside.txt").exists() and (case / REC).is_dir()


def test_a_run_that_is_not_there_is_a_refusal(tmp_path):
    case = room(tmp_path)
    seed(case, "scalpel/a", 1)
    out = sh(case, "tooldest_recovery_delete scalpel/zzz; echo rc=$?")
    assert out.stdout.splitlines()[-1] == "rc=2" and "אין ריצה כזו" in out.stdout


@pytest.mark.skipif(os.name == "nt", reason="a symlink needs POSIX; the queue and WSL run this")
def test_a_link_is_not_followed_and_not_deleted_through(tmp_path):
    case = room(tmp_path)
    target = case / "outside"
    target.mkdir()
    (target / "precious").write_text("keep")
    (case / REC / "scalpel").mkdir(parents=True)
    os.symlink(target, case / REC / "scalpel" / "link")
    out = sh(case, "tooldest_recovery_delete scalpel/link; echo rc=$?")
    assert out.stdout.splitlines()[-1] == "rc=2", out.stdout
    assert (target / "precious").read_text() == "keep"


def test_nothing_is_deleted_while_a_tool_runs(tmp_path):
    case = room(tmp_path)
    keep = seed(case, "scalpel/a", 1)
    out = sh(case, 'sleep 30 & echo $! > "$RUN_DIR/tool.running"; tooldest_recovery_delete scalpel/a; echo rc=$?; kill $!')
    assert out.stdout.splitlines()[-1] == "rc=2", out.stdout + out.stderr
    assert "כלי רץ עכשיו" in out.stdout and keep.exists()


def test_with_a_server_and_no_channel_there_is_nothing_to_list_or_delete(tmp_path):
    case = room(tmp_path)
    seed(case, "scalpel/a", 1)
    out = sh(case, "tooldest_recovery_list; echo rc=$?; tooldest_recovery_delete scalpel/a; echo rc=$?", mode="normal")
    assert out.stdout.count("rc=2") == 2, out.stdout
    assert (case / REC / "scalpel/a").exists()


# --- the one constant ----------------------------------------------------------------------------

def test_the_cap_is_one_estimate_in_the_brain_catalog_and_the_code_default_matches_it():
    cat = tomllib.loads((ROOT / "server/brain/catalog.toml").read_text(encoding="utf-8"))
    [item] = [i for i in cat["item"] if i["id"] == "T-TOOLS-RECOVERY-CAP"]
    assert item["source"] == "estimate" and item["layer"] == "thresholds"
    assert item["file"] == "agent/lib/tools/tooldest.sh" and item["symbol"] == "TOOLS_RECOVERY_CAP_KB"
    src = (LIB / "tooldest.sh").read_text(encoding="utf-8")
    assert "TOOLS_RECOVERY_CAP_KB=${TOOLS_RECOVERY_CAP_KB:-2097152}" in src
    assert item["value"].startswith("2 GB")
    assert src.count("TOOLS_RECOVERY_CAP_KB=") == 1      # one constant, not a second copy elsewhere
