"""#5250: the open survivors of the negative control of #5156 (agent/lib/capture/).

1. `lc_unhibernate_target` of hibernation.sh: six of eleven mutations survived the existing
   tests (test_lc_ntfs_note_2009.py, test_lc_faststartup_shrink_2208.py), and so did the
   mutation of the failure return, because the existing assertion is a substring ("rc=1") that
   the log line "ntfsfix (journal) rc=1" satisfies.
2. `direct_chunk_pass` of directchunk.sh, whose four mutations needed the whole pipeline.

The pipeline is real shell: a real fifo, the real subshell and pipe between a reader, the cut and
the fan-out, the real stage-rc files. Only the programs are stubs: the partclone (a function that
prints four bytes and exits with a chosen rc), `capture_cut` (cat), `fanout` (writes the sha256
and the byte count of what went through, and passes it on to the fifo), `chunkcast` (reads the
fifo and says `done`). What is asserted is the return code, the reason and the files and calls.
"""
import hashlib
import json
import os

import pytest
from native import requires_native
from test_agent import AGENT, posix, sh
from test_cloner_gui import BASH
from test_lc_ntfs_note_2009 import NTFS3G, SETUP, box, never_the_source, writes
from test_local_clone_agent import run

pytestmark = requires_native(("bash", BASH))

CAPTURE = f"{posix(AGENT)}/lib/capture"
DATA_SHA = hashlib.sha256(b"DATA").hexdigest()
ORDER = {"seq": 3, "pass": 1, "key": "K", "group": "g", "port": 9, "kbps": 10, "write_kbps": 5}

STUBS = r'''
log() { echo "$*" >> "$RUN_DIR/log"; }
json_get() { jq -r "$2" "$1"; }
is_sha256() { case "$1" in *[!0-9a-f]*|'') return 1 ;; esac; [ "${#1}" -eq 64 ]; }
lc_src_node() { echo /dev/fake; }
partclone_for_fs() { echo pcl; }
partclone_mode() { :; }
capture_pcl_flags() { :; }
capture_cut() { cat; }
unblock_fifo() { :; }
wait_progress() { wait "$1"; }
target_partition_done() { echo "done-called $1" >> "$RUN_DIR/calls"; }
pcl() { printf DATA; return "${PCL_RC:-0}"; }
fanout() {
    # fanout [-S sha-file] [-P count-file] SIZE FIFO
    _f_sha=$2; _f_count=$4; _f_fifo=$6
    echo "$_f_count" > "$RUN_DIR/fanout.count-file"
    cat > "$_f_sha.in"
    sha256sum < "$_f_sha.in" > "$_f_sha"
    wc -c < "$_f_sha.in" > "$_f_count"
    cat "$_f_sha.in" > "$_f_fifo"
}
chunkcast() { cat > "$RUN_DIR/sent.bin"; echo "${CHUNKCAST_SAYS-done 1}"; return "${CHUNKCAST_RC:-0}"; }
'''


def _pass(tmp_path, *, pass_no=1, sha=DATA_SHA, pcl_rc=0, says="done 1", send_rc=0):
    run = tmp_path / "run"
    (run / "targets" / "sda").mkdir(parents=True)
    (tmp_path / "order.json").write_text(json.dumps({**ORDER, "pass": pass_no}), encoding="utf-8")
    script = (
        f"RUN_DIR={posix(run)!r}; LOG_FILE=$RUN_DIR/agent.log; SERVER=http://s; "
        "WAIT_STREAM_START_S=5; WAIT_STREAM_STALL_S=5; WAIT_DRAWER_S=5; WAIT_TIMED_OUT=124; "
        f"PCL_RC={pcl_rc}; CHUNKCAST_SAYS={says!r}; CHUNKCAST_RC={send_rc}; "
        + STUBS + f". {CAPTURE}/directchunk.sh; _direct_chunk_beat() {{ :; }}; "
        f'direct_chunk_pass t1 sda 1 ntfs {sha} {posix(tmp_path / "order.json")}; echo "rc=$? why=$DCHUNK_WHY drc=$DCHUNK_RC"'
    )
    out = sh(script).rstrip(chr(10))

    def read(name):
        path = run / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return out, read


def test_a_pass_that_went_out_whole_is_a_success_and_the_first_one_is_the_partitions_progress(tmp_path):
    out, read = _pass(tmp_path)
    assert out == "rc=0 why= drc=0", out
    assert read("calls") == ["done-called sda"]
    assert read("sent.bin") == ["DATA"]                     # the sender got exactly what was read
    assert read("fanout.count-file") == [f"{posix(tmp_path)}/run/targets/sda/bytes.raw"]


def test_a_repair_pass_counts_in_its_own_file_and_does_not_mark_the_partition_done(tmp_path):
    """The first pass of a partition is the task's progress; a repair over it would overwrite
    the number the operator sees, and a repair is not the partition's completion."""
    out, read = _pass(tmp_path, pass_no=2)
    assert out == "rc=0 why= drc=0", out
    assert read("fanout.count-file") == [f"{posix(tmp_path)}/run/dchunk.1.bytes"]
    assert read("calls") == []
    assert read("targets/sda/bytes.raw") == []              # untouched by the repair


@pytest.mark.parametrize("pcl_rc", [1, 5])
def test_a_reader_that_failed_names_its_stage_and_its_code_whatever_the_later_stages_said(tmp_path, pcl_rc):
    """partclone's rc is the first failed stage: the cut, the fan-out and the sender after it
    only followed, and all of them said 0 here."""
    out, read = _pass(tmp_path, pcl_rc=pcl_rc)
    assert out == f"rc=1 why=הקריאה מהדיסק נכשלה (שלב=pcl rc={pcl_rc}) drc={pcl_rc}", out
    assert read("calls") == []


def test_a_sender_that_failed_after_a_clean_read_is_a_failure_by_its_code(tmp_path):
    out, read = _pass(tmp_path, send_rc=7)
    assert out == "rc=1 why=השליחה נכשלה (chunkcast rc=7) drc=7", out
    assert read("calls") == []


def test_a_stream_that_is_not_what_the_manifest_promised_is_a_failure_not_a_pass(tmp_path):
    """The sha256 of what was read must be the manifest's: a disk that changed between the reads
    (or a pipeline that is not deterministic) is not a pass, whatever the sender said."""
    out, read = _pass(tmp_path, sha="0" * 64)
    assert out == "rc=1 why=הבייטים שנקראו שונים מהמניפסט (הדיסק השתנה בין הקריאות, או שהצינור אינו דטרמיניסטי) drc=1", out
    assert read("calls") == []


def test_a_sender_that_never_said_done_is_no_evidence_that_anything_went_out(tmp_path):
    out, read = _pass(tmp_path, says="progress 3")
    assert out == "rc=1 why=chunkcast לא אמר שהמעבר יצא עד סופו — אין ראיה שנשלח drc=1", out
    assert read("calls") == []


# --- lc_unhibernate_target (hibernation.sh) -----------------------------------------------

CALL = (
    'lc_unhibernate_target sda "$RUN_DIR/m.json"; echo "rc=$?"; '
    'echo "action=$(cat "$RUN_DIR/targets/sda/ntfs.action" 2>/dev/null)"; '
    'for i in 3 4; do echo "p$i=$(cat "$DEVROOT/sda$i")"; done; cat "$LOG_FILE"'
)
#: remove_hiberfile is refused for the Recovery partition (4) only
NTFS3G_REFUSES_4 = NTFS3G.replace('remove_hiberfile) [ ! -f "$BOX/remove_fail" ]',
                                  'remove_hiberfile) [ "$n" != sda4 ] || exit 1; [ ! -f "$BOX/remove_fail" ]')


def _unhib(tmp_path, pre="", rcs=None, *flags, ntfs3g=None):
    env = box(tmp_path, rcs, *flags)
    if ntfs3g is not None:
        path = tmp_path / "box" / "bin" / "ntfs-3g"
        path.write_text(ntfs3g, newline="\n")
        os.chmod(path, 0o755)
    out = run(tmp_path, SETUP + 'mkdir -p "$RUN_DIR/targets/sda"; target_init sda 0; ' + pre + CALL, **env)
    assert out.returncode == 0, out.stderr
    return _answers(out.stdout)


def _answers(stdout):
    """The four lines CALL prints (the log it also prints is mixed into the same stream)."""
    return [x for x in stdout.splitlines() if x.startswith(("rc=", "action=", "p3=", "p4="))]


def test_a_source_dropped_on_its_ram_view_is_noted_on_the_copy_by_the_file_the_drop_left(tmp_path):
    """#2208: nothing is hibernated on the disk because the drop was on the source's RAM view, and
    the copy is orange all the same: the action file is the source's note, copied."""
    lines = _unhib(tmp_path, 'echo unhibernated_ram > "$LC/run/src_unhib"; ')
    assert lines[:2] == ["rc=0", "action=unhibernated_ram"], lines


def test_a_note_that_could_not_be_written_fails_the_target_with_the_code_2(tmp_path):
    lines = _unhib(tmp_path, 'echo x > "$LC/run/src_unhib"; '
                             'cp() { case "$2" in */ntfs.action) return 1 ;; esac; command cp "$@"; }; ')
    assert lines[0] == "rc=2", lines


def test_a_stale_action_from_an_earlier_try_is_not_the_answer_for_a_clean_copy(tmp_path):
    lines = _unhib(tmp_path, 'echo unhibernated > "$RUN_DIR/targets/sda/ntfs.action"; ')
    assert lines[:2] == ["rc=0", "action="], lines


def test_a_dirty_flag_on_the_copy_is_not_a_hibernation_and_nothing_is_written(tmp_path):
    lines = _unhib(tmp_path, "", {"sda3": 15})
    assert lines[:2] == ["rc=0", "action="], lines
    assert writes(tmp_path) == [], writes(tmp_path)


def test_a_plan_that_cannot_be_read_is_an_unchecked_copy_not_a_clean_one(tmp_path):
    """The probe could not even read the plan of NTFS partitions: "could not check" and "checked,
    nothing hibernated" are two answers, and the first is the source's own copy."""
    lines = _unhib(tmp_path, "", None, "plan_fail")
    assert lines[:2] == ["rc=0", "action=same_unchecked"], lines
    assert writes(tmp_path) == [], writes(tmp_path)


def test_a_copy_that_could_not_be_made_the_sources_own_is_a_failure_with_the_code_1(tmp_path):
    env = box(tmp_path, {"sda3": 14}, "expanded", "remove_fail", "gpt_fail")
    out = run(tmp_path, SETUP + 'mkdir -p "$RUN_DIR/targets/sda"; target_init sda 0; '
              'echo "3|ntfs" > "$RUN_DIR/targets/sda/expanded"; ' + CALL, **env)
    assert out.returncode == 0, out.stderr
    lines = _answers(out.stdout)
    assert lines[0] == "rc=1", lines            # the whole line: "rc=1" is also in the log, as ntfsfix's own code
    assert (tmp_path / "run" / "targets" / "sda" / "state").read_text().strip() == "failed"


def test_partitions_dropped_before_the_one_that_failed_are_copied_back_from_the_source(tmp_path):
    """Two hibernated partitions, the drop works on 3 and is refused on 4 (after ntfsfix wrote to
    it). The copy is made the source's own: 3 was written by the drop that worked, and 4 by the one
    that failed -- both come back from the source, byte for byte."""
    lines = _unhib(tmp_path, "", {"sdc3": 14, "sda3": 14, "sda4": 14}, ntfs3g=NTFS3G_REFUSES_4)
    assert lines[:4] == ["rc=0", "action=same", "p3=source-3", "p4=source-4"], lines
    never_the_source(tmp_path)


def test_a_drop_that_worked_on_every_partition_leaves_both_of_them_the_copys_own(tmp_path):
    lines = _unhib(tmp_path, "", {"sdc3": 14, "sda3": 14, "sda4": 14})
    assert lines[:4] == ["rc=0", "action=unhibernated", "p3=target-3", "p4=target-4"], lines
    never_the_source(tmp_path)
