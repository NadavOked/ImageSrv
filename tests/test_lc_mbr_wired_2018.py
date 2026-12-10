"""#2018 stage 1, the wiring: an MBR disk is a source of the local clone -- the whole disk, copied raw to every target that holds it.

The mechanism (lcmbr.sh, test_lc_mbr_copy_2018.py) was in main with nothing calling it, and lcinv.sh refused the disk by name.
Here the real inventory (``lc_inv_disk``), the real verdict (``lc_fit_verdict``), the real ``lc_run`` and the real kiosk chain
are driven over plain files as disks: what the screen reads (the target's state, its orange line, the counters, ``cur``) and
what is on the disks (every byte of the source, the mark gone, the source untouched).

The disks are files: the copy is bytes, and a file shows exactly what a disk would. Not covered: a real MBR disk (HP 8000,
needs:metal), the native screen's cards and words (mockup 7 of 01/12 -- the GUI's), Windows booting from the copy.

Negative control: lcinv.sh, lchdd.sh, localclone.sh, lcmbr.sh and guibridge.sh at their base -- the disk is refused by name,
and lc_run goes to ``lc_source_parts``: every test below fails on a value (the PR has the lines).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import hygiene
from agentlib import agent_sources, flat_lib
from native import requires_native
from test_cloner_gui import BASH, posix
from test_lc_mbr_copy_2018 import MARK, MIB, REAL, disk
from test_local_clone_agent import LIBS, REPO

pytestmark = requires_native(("bash", BASH))

NOTE = "הועתק במצב גולמי (כמו dd) — טבלת MBR"
SIZE = 5 * MIB + 1024   # not a whole number of MiB: the last chunk is short


def run(box: Path, script: str, timeout: int = 90, **env) -> subprocess.CompletedProcess:
    run_dir = box / "run"; run_dir.mkdir(exist_ok=True)
    pre = f'export RUN_DIR={posix(run_dir)!r} IMAGESRV_TEST=1 MAC=aa:bb:cc:dd:ee:ff; '
    pre += "".join(f'export {k}={v!r}; ' for k, v in env.items())
    pre += agent_sources(*LIBS, "writemark")
    return hygiene.run_group([BASH, "-c", 'export PATH="/usr/bin:$PATH"; ' + pre + script],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                             stdin=subprocess.DEVNULL, cwd=str(REPO))


def make(tmp_path: Path, sizes: dict[str, int], src: bytes | None = None) -> Path:
    """sda is the source (an MBR-looking disk); the others hold 0xff. ``sys/block/<d>/size`` in sectors, as sysfs says."""
    box = tmp_path / "box"
    (box / "dev").mkdir(parents=True)
    for name, size in sizes.items():
        (box / "dev" / name).write_bytes(src if name == "sda" and src is not None else (disk(REAL, size) if name == "sda" else b"\xff" * size))
        (box / "sysroot" / "sys" / "block" / name).mkdir(parents=True)
        (box / "sysroot" / "sys" / "block" / name / "size").write_text(f"{size // 512}\n", newline="\n")
    return box


#: the machine's side, as test_no_wipe_before_write_1409's: serials per name, a source that answers, no real hardware.
#: The inventory is the real ``lc_inv_disk`` for every disk, so ``.mbr`` and the line come from production code.
PRE = (
    'DEVROOT="$RUN_DIR/../dev"; SYSROOT="$RUN_DIR/../sysroot"; LC="$RUN_DIR/lc"; LOG_FILE="$RUN_DIR/log"; : > "$LOG_FILE"; '
    'disk_serial() { printf "S-%s" "$1"; }; disk_port() { echo 1; }; logical_block_size() { echo "${SECTOR:-512}"; }; '
    'smart_probe() { echo ok; }; smart_field() { :; }; disk_failure_cause() { return 1; }; disk_scheme() { echo mbr; }; '
    'blockdev() { case "$1" in --getsize64) stat -c %s "$2" ;; esac; }; ata_capture() { :; }; '
    'lc_end() { kill "$_lr_beat" 2>/dev/null; }; '
    'mkdir -p "$LC/inv" "$LC/measure"; '
    'for d in sda sdb sdc; do lc_inv_disk "$d" > "$LC/inv/$d.line"; done; echo sda > "$LC/source"; lc_measure sda; '
)
STATES = ('for d in sdb sdc; do echo "$d=$(cat "$RUN_DIR/targets/$d/state")|$(cat "$RUN_DIR/targets/$d/error" 2>/dev/null)"; done')


def states(out: subprocess.CompletedProcess) -> dict[str, str]:
    assert out.returncode == 0, out.stderr
    return dict(line.split("=", 1) for line in out.stdout.splitlines() if line[:3] in ("sdb", "sdc"))


def lc(box: Path, shim: str = ":", targets: str = "sdb sdc", **env) -> tuple[dict[str, str], subprocess.CompletedProcess]:
    out = run(box, PRE + shim + f'; lc_run sda "{targets}" 0; {STATES}', LC_MBR_CHUNK_MIB="1", **env)
    return states(out), out


def disk_bytes(box: Path, name: str) -> bytes:
    return (box / "dev" / name).read_bytes()


# --- the inventory ---------------------------------------------------------------------------------------------------

def test_an_mbr_disk_is_a_usable_source_and_is_the_whole_disk(tmp_path):
    box = make(tmp_path, {"sda": SIZE, "sdb": SIZE})
    out = run(box, PRE + 'cat "$LC/inv/sda.line"; ls "$LC/inv/sda.mbr"; cat "$LC/inv/sda.mark"')
    assert out.returncode == 0, out.stderr
    line, _, mark = out.stdout.splitlines()
    port, dev, _model, serial, size, smart, _why, os_, nparts, used, need, usable, why = line.split("|")
    assert (dev, serial, size, nparts, used, need, usable, why) == ("sda", "S-sda", str(SIZE), "0", str(SIZE), str(SIZE), "1", ""), line
    assert os_ == "", "an OS name only when it was recognised: none is guessed"
    assert mark == "clean", mark


def test_an_mbr_disk_cut_in_the_middle_of_a_copy_is_never_a_source(tmp_path):
    box = make(tmp_path, {"sda": SIZE, "sdb": SIZE}, src=disk(MARK, SIZE))
    out = run(box, PRE + 'cat "$LC/inv/sda.line"; cat "$LC/inv/sda.mark"')
    fields = out.stdout.splitlines()[0].split("|")
    assert fields[11] == "0" and "כתיבה לא הושלמה" in fields[12], out.stdout
    assert out.stdout.splitlines()[1] == "incomplete", out.stdout


def test_a_sector_size_that_is_not_512_is_refused_by_name(tmp_path):
    box = make(tmp_path, {"sda": SIZE, "sdb": SIZE})
    out = run(box, PRE + 'cat "$LC/inv/sda.line"', SECTOR="4096")
    fields = out.stdout.splitlines()[0].split("|")
    assert fields[11] == "0" and fields[12] == "גודל סקטור 4096 — נתמך 512 בלבד", out.stdout


# --- the measure and the verdict --------------------------------------------------------------------------------------

def test_the_copy_moves_the_whole_disk_and_nothing_is_shrunk(tmp_path):
    box = make(tmp_path, {"sda": SIZE, "sdb": SIZE})
    out = run(box, PRE + 'cat "$LC/measure/sda" "$LC/measure/sda.copy"')
    assert out.stdout.splitlines() == ["none||", f"{SIZE}|"], out.stdout


def test_the_verdict_is_the_whole_disk_fits_or_short(tmp_path):
    box = make(tmp_path, {"sda": SIZE, "sdb": SIZE, "sdc": SIZE - 512})
    out = run(box, PRE + 'lc_fit_verdict sda sdb; lc_fit_verdict sda sdc')
    assert out.stdout.splitlines() == [f"fits|{SIZE}|", f"short|{SIZE}|"], (out.stdout, out.stderr)


def test_the_kiosk_draws_the_verdict_of_an_mbr_source(tmp_path):
    """The kiosk's own chain (gui_libs) carries lcmbr.sh: lc_gui_state asks lc_fit_verdict there."""
    box = make(tmp_path, {"sda": SIZE, "sdb": SIZE, "sdc": SIZE - 512})
    gui = box / "gui"; gui.mkdir()
    out = run(box, PRE + f'export GUI_DIR={posix(gui)!r} LIB_DIR={posix(flat_lib())!r}; echo local > "$LC/screen"; echo idle > "$LC/phase"; '
              'echo done > "$LC/inv.state"; echo 0 > "$RUN_DIR/min_free_gb"; '
              f'. {posix(REPO)}/agent/lib/gui/guibridge.sh; gui_libs; lc_gui_state')
    assert out.returncode == 0 and "not found" not in out.stderr, out.stderr
    lines = (gui / "state").read_text(encoding="utf-8").splitlines()
    assert f"lc_fit=sdb|fits|{SIZE}|" in lines and f"lc_fit=sdc|short|{SIZE}|" in lines, lines


# --- the run -------------------------------------------------------------------------------------------------------------

def test_every_target_gets_every_byte_and_says_it_in_orange(tmp_path):
    box = make(tmp_path, {"sda": SIZE, "sdb": SIZE + 2 * MIB, "sdc": SIZE})
    src = disk_bytes(box, "sda")
    got, out = lc(box)
    assert got == {"sdb": f"done|{NOTE}", "sdc": f"done|{NOTE}"}, (got, out.stderr)
    assert disk_bytes(box, "sda") == src, "the source is never written"
    assert disk_bytes(box, "sdb")[:SIZE] == src and disk_bytes(box, "sdc") == src, "byte for byte, the real signature back"
    assert disk_bytes(box, "sdb")[SIZE:] == b"\xff" * (2 * MIB), "the rest of a bigger target is not touched, not grown"
    r = box / "run" / "lc" / "run"
    assert (r / "total").read_text().strip() == str(SIZE) and (r / "cur").read_text().strip() == "1|done"
    assert (r / "bytes.1").read_text().split()[-1] == str(SIZE), "the screen's counter reached the total"
    assert (box / "run" / "targets" / "sdb" / "bytes.0").read_text().split()[-1] == str(SIZE), "and each target's own"


def test_a_target_smaller_than_the_disk_is_refused_before_a_byte_and_the_others_go_on(tmp_path):
    box = make(tmp_path, {"sda": SIZE, "sdb": SIZE, "sdc": SIZE - 512})
    got, out = lc(box)
    assert got["sdb"] == f"done|{NOTE}" and got["sdc"].startswith("failed|לא נכנס: חסרים"), (got, out.stderr)
    assert disk_bytes(box, "sdc") == b"\xff" * (SIZE - 512), "nothing was written to it"


def test_a_byte_that_came_back_wrong_fails_that_target_alone_and_it_stays_marked(tmp_path):
    """The write 'succeeded' and one byte of sdb is wrong: the read-back catches it, sdc is not held back."""
    box = make(tmp_path, {"sda": SIZE, "sdb": SIZE, "sdc": SIZE})
    flip = ('dd() { command dd "$@"; _r=$?; case "$*" in *"of=$DEVROOT/sdb"*"bs=1048576"*) printf Z | command dd of="$DEVROOT/sdb" bs=1 seek=2000000 conv=notrunc 2>/dev/null ;; esac; return $_r; }')
    got, out = lc(box, flip)
    assert got["sdb"] == "failed|הקריאה בחזרה מהיעד אינה זהה למקור" and got["sdc"] == f"done|{NOTE}", (got, out.stderr)
    assert disk_bytes(box, "sdb")[440:444].hex() == MARK, "a target that did not read back keeps the 'incomplete' mark"
    assert disk_bytes(box, "sdc") == disk_bytes(box, "sda")


def test_stop_ends_the_copy_between_two_chunks_and_every_target_is_left_marked(tmp_path):
    box = make(tmp_path, {"sda": SIZE, "sdb": SIZE, "sdc": SIZE})
    stop = ('dd() { case "$*" in *"of="*"seek=2 "*) : > "$LC/stop.req" ;; esac; command dd "$@"; }')
    got, out = lc(box, stop)
    assert got == {"sdb": "failed|השיכפול נעצר — היעד אינו שמיש", "sdc": "failed|השיכפול נעצר — היעד אינו שמיש"}, (got, out.stderr)
    assert (box / "run" / "lc" / "run" / "stopped").exists(), "lc_end ends it as 'stopped by hand', not as a failure"
    for d in ("sdb", "sdc"):
        assert disk_bytes(box, d)[440:444].hex() == MARK, d


def test_a_target_that_stops_answering_is_failed_by_name_and_the_other_finishes(tmp_path):
    box = make(tmp_path, {"sda": SIZE, "sdb": SIZE, "sdc": SIZE})
    hang = ('dd() { case "$*" in *"of=$DEVROOT/sdb"*"seek=2 "*) sleep 40 ;; esac; command dd "$@"; }')
    got, out = lc(box, hang, LC_STALL_S="3")
    assert got["sdb"] == "failed|הדיסק לא התקדם 3 שניות — היעד אינו שמיש" and got["sdc"] == f"done|{NOTE}", (got, out.stderr)


def test_the_machine_of_the_run_loads_the_mbr_file_in_both_chains():
    for rel in ("imagesrv-agent", "lib/gui/guibridge.sh"):
        assert '. "$LIB_DIR/lcmbr.sh"' in (REPO / "agent" / rel).read_text(encoding="utf-8"), rel
