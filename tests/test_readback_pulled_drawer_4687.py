"""#4687 -- a drawer pulled as the read-back begins, and back before the ceiling, is read back again and completes.

VM lab s10 (02/12 on main 264624ee9, 03/12 on PR #4663): the drive is pulled the moment the read-back starts and pushed
back 3 or 10 seconds later. The read-back fails at once ("no evidence the disk kept what was written") -- principle 4,
right -- and then nobody looked for the disk: `drawer_back all` runs BEFORE the read-back, and `drawer_hold` (#3140) is a
pass's. The disk was back, the machine had already said `failed`, and the round ended with `session_close` and no
`room_done`. A drawer pulled in the middle of the write was forgiven (D25, #3064); this one was not.

Real here: `readback_drawers` (readback.sh), `drawer_back` and `drawer_waits` (drawerback.sh, drawerplug.sh),
`rb_pull_again` (rbpull.sh), and the tail of `run_restore_drawers` itself, cut from drawers.sh at the call site -- so what
is asserted includes that drawers.sh calls it, with the right arguments, between the read-back and the grow. Faked: the
kernel (a sysfs under `sysroot/`), `blockdev` (a flush that fails while its flag is there), `fanout --readback` (the lines
a test put in `rbx.<node>`), and the drawer's coming back -- a background step that returns the disk once the agent
has marked it pulled, so the order is the agent's and not the clock's.

**Negative control:** the mark in `rb_pull_again` never taken (`if _rp_mark ...` -> `if false`) and drawers.sh /
imagesrv-agent as on main: the drawer stays `failed` as before, and every behavioural test here fails on that; the guards
(a disk that stayed, a second failure, another disk) pass in both states.
"""

from __future__ import annotations

import json
from pathlib import Path

from agentlib import REPO_ROOT, flat_lib
from native import requires_native
from test_agent import BASH, posix
from test_readback_agent_1805 import FAIL, NOT_RUN, box_for, disk_lines, log_of, manifest, prelude
from test_timeouts import run_sh

pytestmark = requires_native(("bash", BASH), "jq", why="the manifest is read with jq, as on the machine")

DRAWERS_SH = REPO_ROOT / "agent" / "lib" / "restore" / "drawers.sh"
START = '    drawer_back all "" "$_server" "$_image" $_disks; cancel_pending $_disks;'
END = "    return 0   # #1935"
PLAN = ["1|g|efi|vfat|2048|1|p1.efi.pcl.zst|s|0|u|uuid1|", "2|g|msr||4096|1|p2.msr.pcl.zst|s|0|u|uuid2|",
        "3|g|windows|ntfs|8192|1|p3.windows.pcl.zst|s|0|u|uuid3|", "4|g|swap|swap|16384|1||||u|uuid4|"]

KERNEL = r'''
export SYSROOT="$BOX/sysroot" CHUNK_DIR="$RUN_DIR/chunk" CHUNK_SESSION=ses_1 STREAM_MODE=chunk CHUNK_ASK_POLL_S=1
export DRAWER_HOLD_S=${HOLD:-30}
. LIB/drawerback.sh; . LIB/drawerplug.sh; . LIB/rbpull.sh
list_drawers() { ls "$SYSROOT/sys/block"; }; list_disks() { list_drawers; }
disk_port() { cat "$SYSROOT/sys/block/$1/port" 2>/dev/null; }; ata_port_of() { :; }
drawer_answers() { [ -e "$SYSROOT/sys/block/$1/answers" ]; }       # a read of it came back: only a disk that is there
_chunk_beat() { :; }; stage_at() { :; }; cancel_pending() { :; }; event_beep() { :; }; sgdisk() { :; }
finish_grow() { echo "grow $1" >> "$BOX/trace"; }
mkdir -p "$CHUNK_DIR"
_disk() {   # $1 = name, $2 = serial, $3 = port: in sysfs, answering
    mkdir -p "$SYSROOT/sys/block/$1/device"; echo "$2" > "$SYSROOT/sys/block/$1/device/serial"
    echo 1000 > "$SYSROOT/sys/block/$1/size"; echo "$3" > "$SYSROOT/sys/block/$1/port"; : > "$SYSROOT/sys/block/$1/answers"
}
_p=0; for _d in sdb sdc; do
    _p=$((_p + 1)); _disk "$_d" "SER-$_d" "$_p"
    echo "SER-$_d|1000|$_p" > "$RUN_DIR/targets/$_d/bound"; echo "SER-$_d" > "$RUN_DIR/targets/$_d/write_started"
    echo 4 > "$RUN_DIR/targets/$_d/counter.index"                      # every partition ended: nothing is left to complete
    echo "$_d|SER-$_d" >> "$CHUNK_DIR/present.$CHUNK_SESSION"
done
cp "$BOX/plan" "$RUN_DIR/restore.plan"
'''

GONE = r'''
rm -rf "$SYSROOT/sys/block/sdb"; : > "$BOX/flush_fail.sdb"             # pulled as the read-back begins: the flush is refused
'''

BACK = r'''
( until [ -e "$RUN_DIR/targets/sdb/pulled" ]; do sleep 0.2; done; sleep 1   # the agent marked it: now it comes back
  [ ! -e "$BOX/dev/sdb" ] || : > "$BOX/stray.seen"; : > "$BOX/dev/sdb"; : > "$BOX/dev/sdd"
  _disk "$BACK_AS" "$BACK_SERIAL" 3; [ -z "${KEEP_FLUSH_FAIL:-}" ] || : > "$BOX/flush_fail.$BACK_AS"
  [ "$BACK_AS" != sdb ] || [ -n "${KEEP_FLUSH_FAIL:-}" ] || rm -f "$BOX/flush_fail.sdb" ) > /dev/null 2>&1 &
'''


def _tail() -> str:
    src = DRAWERS_SH.read_text(encoding="utf-8")
    assert START in src and END in src, "the call site moved: this test cuts it out of drawers.sh"
    return "_tail() {\n" + src[src.index(START):src.index(END)] + "    return 0\n}\n"


def _run(tmp_path: Path, *, env: str = "", back: str | None = "sdb", serial: str = "SER-sdb", pulled: bool = True,
         prep=None, mode: str = "full") -> dict:
    box = box_for(tmp_path)
    if prep:
        prep(box)
    (box / "m.json").write_text(json.dumps(manifest(mode)), encoding="utf-8", newline="\n")
    (box / "plan").write_text("".join(p + "\n" for p in PLAN), encoding="utf-8", newline="\n")
    for i in (1, 2, 3, 4):   # sdd: the disk's name if the kernel finds it under another
        (box / "dev" / f"sdd{i}").write_bytes(b"")
        if i in (1, 2, 3):
            (box / f"rbx.sdd{i}").write_text((box / f"rbx.sdb{i}").read_text(), newline="\n")
    script = (prelude(box) + f'export BACK_AS={back or "sdb"} BACK_SERIAL={serial}; {env}\n'   # before the watcher and the ceiling read them
              + KERNEL.replace("LIB", posix(flat_lib())) + (GONE if pulled else "")
              + (BACK if back else "") + _tail()
              + '\n_manifest=' + posix(box / "m.json") + '; _server=http://s; _image=img_x; _disks="sdb sdc"\n'
              + '_tail; echo "RC $?"; echo "DISKS $_disks"; echo "MACHINE $_final"\n'
              + 'for d in sdb sdc sdd; do t=$RUN_DIR/targets/$d; [ -d "$t" ] || continue\n'
              + '  echo "T $d|$(cat "$t/state")|$(cat "$t/error" 2>/dev/null)|$(cat "$t/readback" 2>/dev/null)"; done\n')
    out = run_sh(script, timeout=150)
    res: dict = {"raw": out, "t": {}, "calls": (box / "calls").read_text(encoding="utf-8").splitlines(), "box": box,
                 "log": log_of(box) if (box / "run" / "agent.log").exists() else "",
                 "trace": (box / "trace").read_text(encoding="utf-8").splitlines() if (box / "trace").exists() else []}
    for line in out.splitlines():
        if line.startswith("T "):
            d, state, error, rb = line[2:].split("|", 3)
            res["t"][d] = {"state": state, "error": error, "readback": rb}
        elif line.startswith(("RC ", "DISKS ", "MACHINE ")):
            key, _, val = line.partition(" ")
            res[key.lower()] = val
    return res


def _read_calls(res: dict, node: str) -> int:
    return sum(1 for c in res["calls"] if c.startswith(f"readback {node} -x"))


def test_a_drawer_pulled_as_the_read_back_begins_and_back_in_seconds_is_read_back_again_and_done(tmp_path):
    """The Issue, as the lab saw it: sdb pulled when the read-back starts, back a second after the agent saw it go. Before:
    `failed` for good ("אין ראיה שהדיסק שמר"), the machine `failed`, no `room_done`. Now: it is found by its serial, read
    back whole, `verified` -- like the drawer next to it, which is not read twice -- and is grown with the round."""
    res = _run(tmp_path)
    assert res["rc"] == "0", res["raw"]
    assert res["t"]["sdb"] == {"state": "verifying", "error": "", "readback": "verified"}, res["raw"]
    assert res["t"]["sdc"]["readback"] == "verified" and res["machine"] == "done", res["raw"]
    assert _read_calls(res, "sdb3") == 1 and _read_calls(res, "sdc3") == 1, res["calls"]   # sdc is not read again
    assert res["trace"] == ["grow sdb", "grow sdc"], res["trace"]                            # both grow: neither failed
    log = res["log"]
    assert "failed in the read-back, and its disk has left the system -- pulled, and waited for" in log, log
    assert "the machine stays in the round up to 30s" in log and "back after the pull -- read back again" in log, log
    assert not (res["box"] / "run" / "targets" / "sdb" / "pulled").exists()                  # it is a drawer of the round again


def test_the_drawer_that_came_back_is_read_in_full_even_when_the_round_reads_a_sample(tmp_path):
    """The round's mode is `sample`: the other drawer is sampled (as before), but the one that was pulled is read back every
    chunk -- the kernel dropped writes with its node, and a sample of 1/1000 would not meet them. Its result is `verified`,
    never `sampled`, and the server's lists are not fetched for it again."""
    res = _run(tmp_path, mode="sample")
    assert res["rc"] == "0", res["raw"]
    assert res["t"]["sdb"]["readback"] == "verified", res["raw"]                     # not "sampled"
    assert res["t"]["sdc"]["readback"] == "sampled", res["raw"]                      # the drawer that never left: the round's mode
    sdb = [c for c in res["calls"] if c.startswith("readback sdb3")]
    assert sdb and all(" -s " not in c for c in sdb), res["calls"]                  # sdb3: whole, the second time
    assert sum(1 for c in res["calls"] if c.startswith("get ")) == 3, res["calls"]   # the lists came down once, at the first pass
    assert res["trace"] == ["grow sdb", "grow sdc"], res["trace"]


def test_the_plain_file_the_refused_flush_left_where_the_node_was_does_not_stay_in_dev(tmp_path):
    """`dd of=/dev/sdX` of the flush makes a regular file where the removed node was (lab s10: `blockdev: Inappropriate ioctl
    for device`, three times). The disk's own node cannot take its place while it is there: gone when the drawer is marked."""
    res = _run(tmp_path)
    assert res["t"]["sdb"]["readback"] == "verified", res["raw"]
    assert not (res["box"] / "stray.seen").exists(), "the plain file was still in dev when the disk came back"


def test_a_drawer_back_under_another_name_is_read_back_under_it_and_the_round_follows(tmp_path):
    """The kernel finds the pushed-back disk under a new name, as on metal 13/11: the target follows (`dev` = the name it was
    chosen by), the round's list has the new name, and it is the new node that is read."""
    res = _run(tmp_path, back="sdd")
    assert res["rc"] == "0" and sorted(res["disks"].split()) == ["sdc", "sdd"], res["raw"]
    assert res["t"]["sdd"] == {"state": "verifying", "error": "", "readback": "verified"}, res["raw"]
    assert "sdb" not in res["t"] and _read_calls(res, "sdd3") == 1 and _read_calls(res, "sdb3") == 0, res["calls"]
    assert (res["box"] / "run" / "targets" / "sdd" / "dev").read_text().strip() == "sdb"
    assert sorted(res["trace"]) == ["grow sdc", "grow sdd"], res["trace"]


def test_a_drawer_that_does_not_come_back_by_the_ceiling_stays_failed_by_the_read_backs_words(tmp_path):
    """The ceiling is the server's lost_wait (DRAWER_HOLD_S), and what is left at it is the failure the read-back gave:
    visible, by name, never "verified". The drawer next to it is not touched."""
    res = _run(tmp_path, back=None, env="export HOLD=3")
    t = res["t"]["sdb"]
    assert t["state"] == "failed" and NOT_RUN in t["error"] and t["readback"] == "", res["raw"]
    assert "not back in 3s -- it stays failed" in res["log"], res["log"]
    assert res["t"]["sdc"]["readback"] == "verified" and res["trace"] == ["grow sdc"], res["raw"]
    assert res["machine"] == "partial", res["raw"]
    assert _read_calls(res, "sdc3") == 1, res["calls"]


def test_another_disk_in_its_place_is_not_the_drawer_and_it_stays_failed(tmp_path):
    """Identity (principle 4, #3064): a disk with another serial under its name is not read back as the drawer."""
    res = _run(tmp_path, back="sdb", serial="SER-other", env="export HOLD=3")
    assert res["t"]["sdb"]["state"] == "failed" and res["t"]["sdb"]["readback"] == "", res["raw"]
    assert _read_calls(res, "sdb3") == 0, res["calls"]
    assert res["trace"] == ["grow sdc"], res["trace"]


def test_a_second_failure_is_final_and_it_is_not_tried_a_third_time(tmp_path):
    """It came back and its flush is refused again: it is judged as any drawer is -- failed -- and the machine does not
    wait for it a second time."""
    res = _run(tmp_path, env="export KEEP_FLUSH_FAIL=1")
    assert res["t"]["sdb"]["state"] == "failed" and NOT_RUN in res["t"]["sdb"]["error"], res["raw"]
    assert res["log"].count("back after the pull -- read back again") == 1, res["log"]
    assert res["log"].count("pulled, and waited for") == 1, res["log"]
    assert res["trace"] == ["grow sdc"], res["trace"]


def test_a_drawer_that_failed_its_read_back_and_never_left_is_not_waited_for(tmp_path):
    """The guard: a disk that still answers under its name failed its read-back for a reason of its own (a chunk that
    differs). There is no pull to forgive; it fails at once, as before -- true with or without the fix."""

    def one_chunk_differs(box):
        lines = disk_lines(3).splitlines()
        lines[2] = "c 2 deadbeefdeadbeef"
        (box / "rbx.sdb3").write_text("\n".join(lines) + "\n", newline="\n")

    res = _run(tmp_path, back=None, pulled=False, env="export HOLD=60", prep=one_chunk_differs)
    t = res["t"]["sdb"]
    assert t["state"] == "failed" and FAIL in t["error"], res["raw"]
    assert "stays in the round" not in res["log"] and "pulled" not in res["log"], res["log"]
    assert res["trace"] == ["grow sdc"], res["trace"]


def test_drawers_sh_calls_it_between_the_read_back_and_the_grow_and_the_agent_loads_it():
    """The wiring, read from the files themselves (the behaviour above runs drawers.sh's own tail): the call follows the
    read-back and precedes the grow, and imagesrv-agent sources the file -- without it the function is `not found`."""
    src = DRAWERS_SH.read_text(encoding="utf-8")
    assert src.index("readback_drawers \"$_manifest\"") < src.index("rb_pull_again") < src.index("finish_grow \"$_d\"")
    agent = (REPO_ROOT / "agent" / "imagesrv-agent").read_text(encoding="utf-8")
    assert '. "$LIB_DIR/rbpull.sh"' in agent
