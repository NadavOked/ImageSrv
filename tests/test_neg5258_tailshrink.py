"""#5258 (child of #5179) -- tailshrink.sh: the guards and the arithmetic test_tail_shrink_3262 walks past, by value.

The existing file runs the whole admit -> prepare -> finish way and the main refusals. It leaves alive: the exact edge
of the gap, an ambiguous C:, an inconsistent or unmeasured NTFS, the RAM left for a second drawer, the number of MiB
the notice promises, how a RAM disk is sized and found, a plan that is missing or corrupt, a prepare that runs twice,
the checksum helpers, and four of finish's checks (the node, the bytes read back, the size read back, the slot freed).
Every test here fails on a value when the line it names is neutralised (negative control: see the PR body).
The harness is that file's: the real tailshrink.sh with ntfsresize, ntfsfix, modprobe and blockdev faked.
"""

from __future__ import annotations

import copy
import hashlib

import pytest

from test_agent import posix, sh
from test_tail_shrink_3262 import (GAP, MIB, REC_SIZE, admitted, box, calls_of, finish, image,  # noqa: F401
                                   need, needs_shell)
from test_tail_shrink_3262 import fits  # noqa: F401


def _plan(tmp_path, m: dict, disk_bytes: int) -> str:
    run, path, prelude = box(tmp_path, m, disk_bytes)
    return sh(prelude + f"tail_shrink_plan {posix(path)!r} {disk_bytes}").strip().splitlines()[-1]


def _log(run) -> str:
    return "".join(p.read_text(encoding="utf-8") for p in (run / "agent.log", run / "log") if p.exists())


# --- tail_shrink_plan ---------------------------------------------------------------------------------------------

@needs_shell
def test_a_gap_of_nothing_is_not_a_gap_and_one_byte_is_a_whole_mebibyte_of_cut(tmp_path):
    m = image()
    assert _plan(tmp_path / "a", m, need(m)) == "no|ההפרש אינו חיובי"
    assert _plan(tmp_path / "b", m, need(m) - 1) == f"ok|4|{MIB}|{REC_SIZE}|recovery"


@needs_shell
def test_a_machine_with_two_equally_big_windows_partitions_does_not_know_which_is_c(tmp_path):
    m = image()
    twin = copy.deepcopy([p for p in m["partitions"] if p["index"] == 3][0])
    twin["index"] = 2
    m["partitions"].append(twin)
    assert _plan(tmp_path, m, need(m) - GAP) == "no|לא ידוע איזו מחיצה היא C:"


@needs_shell
def test_an_ntfs_that_was_found_inconsistent_is_refused_by_name(tmp_path):
    m = image()
    m["partitions"][-1]["ntfs_inconsistent"] = True
    assert _plan(tmp_path, m, need(m) - GAP) == "no|ה-NTFS במחיצה האחרונה (4) לא עקבי"


@needs_shell
@pytest.mark.parametrize("used", [None, "5"])
def test_a_last_partition_whose_used_bytes_were_not_measured_as_a_number_is_refused_by_name(tmp_path, used):
    m = image()
    if used is None:
        del m["partitions"][-1]["used_bytes"]
    else:
        m["partitions"][-1]["used_bytes"] = used
    assert _plan(tmp_path, m, need(m) - GAP) == "no|used_bytes של המחיצה האחרונה (4) לא נמדד"


# --- tail_shrink_admit --------------------------------------------------------------------------------------------

@needs_shell
def test_a_memory_figure_that_cannot_be_read_is_said_in_the_log_and_not_as_too_little_ram(tmp_path):
    m = image()
    run, path, prelude = box(tmp_path, m, need(m) - GAP, mem="MemAvailable: lots kB\n")
    out = sh(prelude + f'disk_fits sda {posix(path)!r}; echo "rc=$?"')
    assert out.strip().splitlines()[-1] == "rc=1"
    log = _log(run)
    assert "stays refused: MemAvailable unreadable" in log and "does not fit in RAM" not in log, log


@needs_shell
def test_a_second_drawer_needs_ram_for_its_own_copy_of_the_partition(tmp_path):
    """One partition + the reserve = 552 MiB. With a RAM disk already taken by another drawer: two + reserve = 592 MiB."""
    m = image()
    for kb, want in ((606208 - 1, "rc=1"), (606208, "rc=0")):      # (40 MiB x 2 + 512 MiB) in KiB
        t = tmp_path / str(kb)
        run, path, prelude = box(t, m, need(m) - GAP, mem=f"MemAvailable: {kb} kB\n")
        (run / "ramslot.0").mkdir()
        out = sh(prelude + f'disk_fits sda {posix(path)!r}; echo "rc=$?"')
        assert out.strip().splitlines()[-1] == want, (kb, out)


@needs_shell
def test_the_notice_says_how_many_mebibytes_the_partition_is_cut_by(tmp_path):
    m = image()
    rc, err, plan, notice = fits(tmp_path, m, need(m) - GAP)
    assert rc == "rc=0" and notice.startswith("הדיסק קטן מהאימג' — מחיצה 4 תוקטן ב-\u20662 MiB\u2069:"), notice


# --- the RAM disk: its size, its slot, its node ---------------------------------------------------------------------

def _prepared(tmp_path, m, make_nodes=("ram0",), slots=(), body="", disk_bytes=None):
    run, path, prelude = box(tmp_path, m, (disk_bytes or need(m) - GAP))
    for n in make_nodes:
        (run / "dev" / n).write_bytes(b"")
    for s in slots:
        (run / f"ramslot.{s}").mkdir()
    out = sh(prelude + f'disk_fits sda {posix(path)!r} || exit 9; tail_shrink_prepare sda {posix(path)!r}; '
             f'echo "prep=$? err=[$PLAN_ERROR]"; {body}')
    return run, out


@needs_shell
def test_the_ram_disk_is_sized_in_whole_kibibytes_rounded_up(tmp_path):
    run, out = _prepared(tmp_path, image(rec_size=REC_SIZE + 1))
    assert "prep=0" in out, out
    assert any(c.startswith("modprobe brd rd_nr=16 rd_size=40961") for c in calls_of(run)), calls_of(run)


@needs_shell
def test_a_drawer_takes_the_first_free_ram_disk_after_the_ones_that_are_taken(tmp_path):
    run, out = _prepared(tmp_path, image(), make_nodes=("ram0", "ram1"), slots=(0,))
    assert "prep=0" in out, out
    assert (run / "targets" / "sda" / "tail_ram").read_text().strip() == f"4|{posix(run)}/dev/ram1|1"


@needs_shell
def test_a_ram_disk_the_kernel_did_not_make_is_a_named_failure_and_gives_the_slot_back(tmp_path):
    run, out = _prepared(tmp_path, image(), make_nodes=())
    assert "prep=1 err=[מחיצה 4: התקן הזיכרון ram0 לא קיים]" in out, out
    assert not (run / "ramslot.0").exists() and not (run / "targets" / "sda" / "tail_ram").exists()


# --- tail_shrink_prepare --------------------------------------------------------------------------------------------

@needs_shell
def test_a_disk_with_no_plan_is_prepared_with_nothing_and_no_error(tmp_path):
    m = image()
    run, path, prelude = box(tmp_path, m, need(m))
    out = sh(prelude + 'tail_shrink_prepare sda "$RUN_DIR/x"; echo "rc=$? ts=[$TS_MANIFEST] err=[$PLAN_ERROR]"')
    assert out.strip().splitlines()[-1] == "rc=0 ts=[] err=[]", out


@needs_shell
def test_a_plan_with_a_value_that_is_not_a_number_is_a_failure_by_name_and_opens_nothing(tmp_path):
    m = image()
    run, path, prelude = box(tmp_path, m, need(m) - GAP)
    (run / "targets" / "sda" / "tail_shrink").write_text("4|x|41943040|recovery\n")
    out = sh(prelude + f'tail_shrink_prepare sda {posix(path)!r}; echo "rc=$? err=[$PLAN_ERROR]"')
    assert out.strip().splitlines()[-1] == "rc=1 err=[תוכנית ההקטנה פגומה]", out
    assert calls_of(run) == [] and not (run / "ramslot.0").exists()


@needs_shell
def test_preparing_twice_is_the_same_ram_disk_and_not_a_second_one(tmp_path):
    run, out = _prepared(tmp_path, image(), make_nodes=("ram0", "ram1"), body=(
        'tail_shrink_prepare sda "$RUN_DIR/../m.json"; echo "again=$?"; ls "$RUN_DIR" | grep -c "^ramslot"'))
    lines = out.strip().splitlines()
    assert "prep=0" in out and lines[-2] == "again=0" and lines[-1] == "1", out
    assert len([c for c in calls_of(run) if c.startswith("modprobe")]) == 1


# --- _ts_sums, _ts_head_sha -----------------------------------------------------------------------------------------

def _wim(run, node="ram0", name="Winre.wim", data=b"WINRE"):
    d = run / "fix" / node / "Recovery"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_bytes(data)


@needs_shell
def test_the_sums_of_the_wim_files_are_listed_by_name(tmp_path):
    m = image()
    run, path, prelude = box(tmp_path, m, need(m) - GAP)
    _wim(run, name="b.wim", data=b"B")
    _wim(run, name="a.wim", data=b"A")
    out = sh(prelude + '_ts_sums "$RUN_DIR/dev/ram0" "$RUN_DIR/sums"; echo "rc=$?"; cat "$RUN_DIR/sums"')
    lines = out.strip().splitlines()
    assert lines[-3:] == [
        "rc=0", f"{hashlib.sha256(b'A').hexdigest()}  ./Recovery/a.wim",
        f"{hashlib.sha256(b'B').hexdigest()}  ./Recovery/b.wim"], out


@needs_shell
@pytest.mark.parametrize("broken", ["umount() { return 1; };", "find() { return 1; };"])
def test_sums_that_could_not_be_taken_are_no_sums_and_leave_no_file_behind(tmp_path, broken):
    m = image()
    run, path, prelude = box(tmp_path, m, need(m) - GAP)
    _wim(run)
    out = sh(prelude + f'{broken} _ts_sums "$RUN_DIR/dev/ram0" "$RUN_DIR/sums"; echo "rc=$?"')
    assert out.strip().splitlines()[-1] == "rc=1", out
    assert not (run / "sums").exists(), "a list that may be half is not left for the compare to trust"


@needs_shell
def test_the_head_sum_is_of_the_first_bytes_asked_for_and_no_more(tmp_path):
    m = image()
    run, path, prelude = box(tmp_path, m, need(m) - GAP)
    data = bytes(range(256)) * 8
    (run / "blob").write_bytes(data)
    out = sh(prelude + '_ts_head_sha "$RUN_DIR/blob" 1024')
    assert out.strip().splitlines()[-1] == hashlib.sha256(data[:1024]).hexdigest(), out


# --- tail_shrink_finish: the checks that the happy way does not reach ---------------------------------------------

@needs_shell
def test_a_ram_node_that_is_not_the_partitions_fails_the_target_by_name(tmp_path):
    run, out, state, err = finish(tmp_path, env='echo "9|x|0" > "$RUN_DIR/targets/sda/tail_ram";')
    assert "fin=1" in out and state == "failed" and "צומת הזיכרון אבד" in err, (out, err)


@needs_shell
def test_what_is_read_back_from_the_short_partition_must_be_what_was_written(tmp_path):
    flip = ('blockdev() { case "$1" in --getsize64) command blockdev "$@" ;; '
            '*) printf Z | dd of="$RUN_DIR/dev/sda4" bs=1 seek=3 conv=notrunc 2>/dev/null ;; esac; };')
    run, out, state, err = finish(tmp_path, env=flip)
    assert "fin=1" in out and state == "failed" and "שונה ממה שנכתב" in err, (out, err)


@needs_shell
def test_a_filesystem_bigger_than_the_short_partition_fails_the_target_by_name(tmp_path):
    run, out, state, err = finish(tmp_path, env='echo 100 > "$RUN_DIR/bsize.sda4";')
    assert "fin=1" in out and state == "failed" and "גדולה מהמחיצה" in err, (out, err)


@needs_shell
def test_a_partition_size_that_cannot_be_read_fails_the_target_by_name(tmp_path):
    run, out, state, err = finish(tmp_path, env='echo abc > "$RUN_DIR/bsize.sda4";')
    assert "fin=1" in out and state == "failed" and "גודל המחיצה הקצרה לא נקרא" in err, (out, err)
    assert "גדולה מהמחיצה" not in err


@needs_shell
def test_a_failed_finish_gives_its_ram_disk_slot_back(tmp_path):
    run, out, state, err = finish(tmp_path, env="export NR_S_RC=1;")
    assert "fin=1" in out and state == "failed", (out, err)
    assert not list(run.glob("ramslot.*")), "the slot stays taken: the next drawer finds one fewer"


@needs_shell
def test_a_manifest_that_jq_reads_to_nothing_is_a_failure_by_name_and_not_a_cut_table(tmp_path):
    """jq exits 0 on an empty file and prints nothing: the exit code is not the evidence, the bytes are."""
    m = image()
    run, path, prelude = box(tmp_path, m, need(m) - GAP)
    (run / "dev" / "ram0").write_bytes(b"")
    (run / "targets" / "sda" / "tail_shrink").write_text(f"4|{2 * MIB}|{REC_SIZE}|recovery\n")
    out = sh(prelude + ': > "$RUN_DIR/empty.json"; tail_shrink_prepare sda "$RUN_DIR/empty.json"; '
             'echo "rc=$? ts=[$TS_MANIFEST] err=[$PLAN_ERROR]"')
    assert out.strip().splitlines()[-1] == "rc=1 ts=[] err=[לא הצלחנו לבנות את הטבלה החתוכה]", out
