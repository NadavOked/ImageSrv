"""#2528 -- a local clone cut by a hard power-off goes on from what is already on its targets (agent/lib/localclone/lcresume.sh).

Nothing is kept across the cut ($RUN_DIR is tmpfs); the state is the target drive itself: its table with the #1798 mark
and its bytes. The real ``lc_resume_arm`` / ``lc_resume_decide`` / ``lc_resume_split`` / ``_lc_copy_parts`` /
``lc_prepare_target`` run here; the disks are files, ``sgdisk -p`` prints a table kept in a file, ``fanout --readback``
hashes a file in 4KiB chunks (the real reader is test_readback_1805.py's), and the stream itself (``lc_stream_any``) is a
stand-in that records what it was asked to write and copies the partition.

What is checked -- the drive's bytes and the calls, never "it ran":

1. cut in the middle: only the partition that is not on the target is streamed; the finished ones are not, and count as done;
2. a drive without the mark, a replaced source, a replaced drive, another layout: written from the start, and the log says which;
3. a read that failed, or vouches for nothing: written from the start (principle 5), never "looks fine";
4. a sample rejects a cut partition before any full read; only an identical whole list takes a partition off the stream;
5. targets decide alone: one that resumes and one that does not, in the same partition;
6. lc_prepare_target arms before the table is rewritten and decides after it.

**Negative control**: the wiring in lccopy.sh/imagesrv-agent back to the base and lcresume.sh's decision neutralised -- every
streaming test then streams every partition of every target (the calls list says so), and the guards (no mark, replaced
drive, replaced source) pass in both states.
"""

from __future__ import annotations

import os
import random
from pathlib import Path

import pytest

from native import requires_native
from test_cloner_gui import BASH, posix
from test_local_clone_agent import REPO, run

pytestmark = requires_native(("bash", BASH), "jq", "md5sum", "seq", why="the manifest is read with jq; the stand-in reader hashes with md5sum")

SIZES = {1: 12288, 2: 8192, 3: 40960}          # partition bytes: 3, 2 and 10 chunks of 4KiB
MARK = "imagesrv-incomplete"
GUID = "11111111-2222-3333-4444-555555555555"

FANOUT = r'''#!/bin/sh
[ "$1" = --readback ] || exit 2
shift; full=1
while [ $# -gt 0 ]; do case "$1" in -x) shift ;; -s) full=0; shift 3 ;; *) break ;; esac; done
node=$1; bytes=${2:-}; b=$(basename "$node"); cat > /dev/null
echo "readback $b $([ $full = 1 ] && echo full || echo sample)" >> "$STUB_BOX/calls"
[ "${STUB_RB_FAIL:-}" != "$b" ] || exit 4
[ "${STUB_RB_EMPTY:-}" != "$b" ] || exit 0
size=$(wc -c < "$node" | tr -d ' '); [ -z "$bytes" ] || size=$bytes
n=$(( (size + 4095) / 4096 ))
if [ $full = 1 ]; then idx=$(seq 0 $((n - 1))); else idx=$(printf '%s\n' 0 $((n / 2)) $((n - 1)) | sort -n -u); fi
for i in $idx; do echo "c $i $(dd if="$node" bs=4096 skip=$i count=1 2>/dev/null | md5sum | cut -c1-16)"; done
echo "n $n $size"
'''
PARTCLONE = "#!/bin/sh\nexit 0\n"


def table(guid: str, sectors: int, name: str, ends: tuple[int, ...] = (30, 40, 90)) -> str:
    rows = "".join(f"   {i}   {2048 + 100 * (i - 1)}   {2048 + 100 * (i - 1) + e}   {e} KiB   0700  {name}\n"
                   for i, e in enumerate(ends, 1))
    return (f"Disk /dev/x: {sectors} sectors, 3.0 MiB\nLogical sector size: 512 bytes\nDisk identifier (GUID): {guid}\n"
            f"Number  Start (sector)    End (sector)  Size       Code  Name\n{rows}")


def data(i: int, salt: str = "") -> bytes:
    return random.Random(f"{salt}{i}").randbytes(SIZES[i])


class Box:
    def __init__(self, tmp: Path, fs: str = "dd"):
        self.tmp, self.fs = tmp, fs
        self.dev = tmp / "box" / "dev"; self.box = tmp / "box"; self.dev.mkdir(parents=True)
        for i in SIZES:
            (self.dev / f"sdc{i}").write_bytes(data(i))

    def target(self, name: str, done=(), cut: int | None = None, mark=True, old=None, new=None):
        """A target as a cut copy left it: the partitions in `done` whole, `cut` half written (the rest zeros), the others empty."""
        for i, n in SIZES.items():
            body = data(i) if i in done else b"\0" * n
            if i == cut:
                body = data(i)[: n // 2] + b"\0" * (n - n // 2)
            (self.dev / f"{name}{i}").write_bytes(body)
        nm = MARK if mark else "Basic data partition"
        (self.box / f"table.{name}").write_text(old or table(GUID, 6144, nm), newline="\n")
        (self.box / f"new.{name}").write_text(new or table(GUID, 6144, MARK), newline="\n")

    def manifest(self) -> str:
        parts = ",".join(f'{{"index":{i},"type_guid":"x","role":"data","fs":"{self.fs}","start_sector":{2048 + 100 * (i - 1)},'
                         f'"size_bytes":{n},"file":"local:p{i}","sha256":null,"expandable":false,"unique_guid":"","uuid":null,'
                         f'"attrs":"","used_bytes":{n}}}' for i, n in SIZES.items())
        return '{"schema":1,"scheme":"gpt","partitions":[' + parts + ']}'

    def go(self, targets: list[str], steps: str = "", **env) -> tuple[str, list[str]]:
        stubs = self.box / "stubs"
        make = [f"mkdir -p {posix(stubs)!r}"]
        for name, body in (("fanout", FANOUT), ("partclone.ntfs", PARTCLONE)):
            make += [f"cat > {posix(stubs)}/{name} <<'STUB'\n{body}STUB", f"chmod 0755 {posix(stubs)}/{name}"]
        t = "\n".join(make) + "\n"
        t += (f'export PATH="$(cd {posix(stubs)!r} && pwd):$PATH" STUB_BOX={posix(self.box)!r} DEVROOT={posix(self.dev)!r}; '
              f'. agent/lib/restore/writemark.sh; . agent/lib/localclone/lcresume.sh; ata_capture() {{ :; }}; ')
        t += f'mkdir -p "$LC/run"; cat > "$LC/run/manifest.json" <<\'MAN\'\n{self.manifest()}\nMAN\n'
        t += 'sgdisk() { [ "$1" = -p ] && cat "$STUB_BOX/table.${2##*/}"; }; '
        t += ('lc_stream_any() { echo "stream $1 $(echo $4 $5 $6)" >> "$STUB_BOX/calls"; _i=$1; shift 3; '
              'for _t in "$@"; do cp "$DEVROOT/sdc$_i" "$DEVROOT/$_t$_i"; done; return 0; }; ')
        t += "".join(f"target_init {x} 100; " for x in targets)
        t += steps or ('for _t in ' + " ".join(targets) + '; do lc_resume_arm $_t; cp "$STUB_BOX/new.$_t" "$STUB_BOX/table.$_t"; '
                       'lc_resume_decide $_t; done; ')
        t += '_lk_m="$LC/run/manifest.json"; _lk_src=sdc; _lc_copy_parts ' + " ".join(targets) + '; echo "rc=$?"; '
        t += "".join(f'echo "ok.{x}=$(tr "\\n" , < "$RUN_DIR/targets/{x}/lc_ok" 2>/dev/null)"; echo "state.{x}=$(cat "$RUN_DIR/targets/{x}/state")"; echo "err.{x}=$(cat "$RUN_DIR/targets/{x}/error" 2>/dev/null)"; '
                     for x in targets)
        t += 'echo "copied1=$(cat "$LC/run/bytes.1" 2>/dev/null)"; echo "--log"; cat "$LOG_FILE" 2>/dev/null; true'
        out = run(self.tmp, t, timeout=180, WAIT_HELPER_S="20", WAIT_DRAWER_S="20", WAIT_POLL_S="1", **env)
        assert out.returncode == 0, out.stdout + out.stderr
        calls = (self.box / "calls")
        return out.stdout, (calls.read_text().splitlines() if calls.exists() else [])


def streams(calls: list[str]) -> list[str]:
    return [c for c in calls if c.startswith("stream")]


def test_cut_in_the_middle_writes_only_the_partition_that_is_not_there(tmp_path):
    b = Box(tmp_path); b.target("sda", done=(1, 2), cut=3)
    out, calls = b.go(["sda"])
    assert "rc=0" in out and streams(calls) == ["stream 3 sda"], (streams(calls), out)
    assert "ok.sda=1,2,\n" in out                      # the two finished partitions count as done, without a stream
    assert f"copied1={SIZES[1]}\n" in out              # the screen's "copied" has the partition that was not written again
    assert (b.dev / "sda3").read_bytes() == data(3)    # and the cut one is whole now
    assert "ב-sda היא זהה למקור" in out and "לא נקלטה כמות שהיא" in out, out   # each decision is in the log, by partition


def test_a_complete_drive_is_streamed_nowhere(tmp_path):
    b = Box(tmp_path); b.target("sda", done=(1, 2, 3))
    out, calls = b.go(["sda"])
    assert streams(calls) == [] and "ok.sda=1,2,3,\n" in out and "state.sda=waiting" in out, out


def test_a_sample_rejects_a_cut_partition_before_any_full_read(tmp_path):
    b = Box(tmp_path); b.target("sda", done=(1, 2), cut=3)
    _, calls = b.go(["sda"])
    assert "readback sda3 sample" in calls and "readback sda3 full" not in calls, calls
    assert "readback sda1 sample" in calls and "readback sda1 full" in calls, calls   # a whole one is read in full before it is believed


def test_a_drive_without_the_mark_is_written_from_the_start_and_never_read(tmp_path):
    b = Box(tmp_path); b.target("sda", done=(1, 2, 3), mark=False)        # a finished clone, or a foreign drive
    out, calls = b.go(["sda"])
    assert streams(calls) == ["stream 1 sda", "stream 2 sda", "stream 3 sda"], calls
    assert not any(c.startswith("readback sda") for c in calls), calls


def test_another_source_is_written_from_the_start_and_the_log_says_why(tmp_path):
    b = Box(tmp_path)
    b.target("sda", done=(1, 2, 3), old=table("99999999-2222-3333-4444-555555555555", 6144, MARK))   # the table of ANOTHER source's clone
    out, calls = b.go(["sda"])
    assert len(streams(calls)) == 3 and not any(c.startswith("readback sda") for c in calls), calls
    assert "אינה של ההעתקה הזו" in out, out


def test_another_drive_size_or_layout_is_written_from_the_start(tmp_path):
    b = Box(tmp_path)
    b.target("sda", done=(1, 2, 3), old=table(GUID, 12288, MARK))                       # a drive of another size
    b.target("sdb", done=(1, 2, 3), old=table(GUID, 6144, MARK, ends=(30, 40, 95)))     # another layout
    out, calls = b.go(["sda", "sdb"])
    assert len(streams(calls)) == 3 and all(c.endswith("sda sdb") for c in streams(calls)), calls
    assert not any(c.startswith("readback") for c in calls), calls


def test_the_same_table_with_other_bytes_is_written_from_the_start(tmp_path):
    b = Box(tmp_path); b.target("sda", done=(1, 2, 3))
    for i in SIZES:
        (b.dev / f"sdc{i}").write_bytes(data(i, "other"))                               # the source was replaced by one of the same shape
    out, calls = b.go(["sda"])
    assert len(streams(calls)) == 3, calls
    assert [(b.dev / f"sda{i}").read_bytes() == data(i, "other") for i in SIZES] == [True] * 3
    assert "לא נקלטה כמות שהיא" in out, out


@pytest.mark.parametrize("env", [{"STUB_RB_FAIL": "sda1"}, {"STUB_RB_EMPTY": "sda1"}, {"STUB_RB_FAIL": "sdc1"}])
def test_a_read_that_failed_or_said_nothing_is_not_evidence(tmp_path, env):
    b = Box(tmp_path); b.target("sda", done=(1, 2, 3))                                # it IS whole -- but nothing proved it
    out, calls = b.go(["sda"], **env)
    assert "stream 1 sda" in streams(calls), (env, calls, out)


def test_a_partition_of_which_only_the_head_is_right_is_not_taken_off_the_stream(tmp_path):
    b = Box(tmp_path); b.target("sda", done=(1, 2, 3))
    (b.dev / "sda1").write_bytes(data(1)[:4096] + b"\0" * (SIZES[1] - 4096))          # only the head is right
    out, calls = b.go(["sda"])
    assert streams(calls) == ["stream 1 sda"], (calls, out)                           # the others are whole and stay off the stream


def test_two_targets_decide_alone(tmp_path):
    b = Box(tmp_path); b.target("sda", done=(1, 2), cut=3); b.target("sdb", done=(), mark=False)
    out, calls = b.go(["sda", "sdb"])
    assert [" ".join(sorted(c.split())) for c in streams(calls)] == ["1 sdb stream", "2 sdb stream", "3 sda sdb stream"], calls
    # only what was taken off the stream counts as done here (the stream stand-in records nothing)
    assert "ok.sda=1,2,\n" in out and "ok.sdb=\n" in out, out
    for t in ("sda", "sdb"):
        assert [(b.dev / f"{t}{i}").read_bytes() for i in SIZES] == [data(i) for i in SIZES]


def test_a_ntfs_partition_taken_off_the_stream_still_gets_its_backup_boot_sector(tmp_path):
    b = Box(tmp_path, fs="ntfs"); b.target("sda", done=(1, 2, 3))
    steps = ('ntfs_boot_target() { echo "boot $2 $3" >> "$STUB_BOX/calls"; [ "$2" != 2 ] || { NTFS_BOOT_ERROR="boot2"; return 1; }; }; '
             'lc_resume_arm sda; cp "$STUB_BOX/new.sda" "$STUB_BOX/table.sda"; lc_resume_decide sda; ')
    out, calls = b.go(["sda"], steps=steps)
    assert "boot 1 ntfs" in calls and "boot 2 ntfs" in calls, calls
    assert "state.sda=failed" in out and "ok.sda=1," in out and "err.sda=boot2" in out, out    # a backup sector that did not land fails the target by name


def test_prepare_target_arms_before_the_table_is_rewritten_and_decides_after(tmp_path):
    for same, want in ((True, "resume"), (False, "")):
        b = Box(tmp_path / str(same)); b.target("sda", done=(1,), old=table(GUID, 6144, MARK),
                                                new=table(GUID if same else "99999999-2222-3333-4444-555555555555", 6144, MARK))
        steps = ('lc_hdd_gate() { :; }; disk_fits() { :; }; expand_last() { :; }; expand_fallback() { :; }; reread_table() { :; }; '
                 'apply_gpt() { cp "$STUB_BOX/new.$1" "$STUB_BOX/table.$1"; }; target_set() { :; }; '
                 'lc_prepare_target sda "$LC/run/manifest.json"; echo "prep=$?"; ')
        out, calls = b.go(["sda"], steps=steps)
        assert "prep=0" in out and (len([c for c in streams(calls) if c == "stream 1 sda"]) == (0 if want else 1)), (same, calls, out)
