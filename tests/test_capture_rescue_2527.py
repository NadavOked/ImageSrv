"""#2527, the agent's half of a capture from a source that does not read.

Before: `partclone -c` failing on a bad sector was `source_disk` and the capture ended -- the disk of a dying machine
could not be taken to the server at all (the server's half, `unread_ranges`, entered the library with #4889 and nothing
wrote it). Now (the decision of 16/12, on #2527): the failure is ASKED about, as the local clone asks about bad sectors
(`badsect`, a minute, then it goes on by itself); "continue" reads the partition again with rescuecat, the whole of it,
and uploads it again over the same file. The stream is raw; the manifest row says so and carries the map.

Pinned here, by running the real `capture_disk` (the harness of test_capture_refusals) with a real rescuecat over a
file whose reads fail like a bad disk's, and the real tools of the road back (chunkcut, zstd, partclone.dd):

* the second upload is the partition's bytes with zeros exactly at the unread range, and the manifest row carries
  `fs: unknown`, `raw_why: rescue`, `rescued_fs`, `used_bytes` = the partition's size, `unread_ranges` -- the server's own
  validator takes it, and it is not the partition the expandable pick grows;
* "stop", no rescuecat, a stall, an upload that failed, a direct send, a RAM view and an LV are the old failure, said as before;
* a disk that stops answering is a failed capture by name (rescuecat's 4) -- never a short image, never zeros to the end;
* the map is the evidence: no "# complete", a range off a sector, past the partition, touching, or more than the server
  takes -- refused by name, not cut;
* a restore of the stream writes the partition back, to a plain file (runs everywhere the tools are) and to a loop device
  (a declared skip where there is no loop device): the same bytes, zeros at the range (what was NOT proved:
  a raw NTFS restored by the agent on a machine -- see the PR);
* the restore says it is partial, once, in orange.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from agentlib import agent_sources
from native import DECLARED_PREFIX, requires_native
from test_agent import AGENT, BASH, posix, sh
from test_capture_refusals import CLEAN_PARTITION, ONE_PARTITION, capture_run, refusal_reason
from test_rescuecat_2527 import SHIM, SOURCE

REPO = Path(__file__).resolve().parent.parent

pytestmark = requires_native(("bash", BASH), "gcc", posix=True, why="rescuecat is C, read for real")

SIZE = 100 * 1024 * 1024               # ONE_PARTITION: 204800 sectors
BODY = 261120                          # appended to the 1024-byte FAT head: a node of 64 units of 4096
UNREAD = [8192, 4096, 5]               # one unit of the node, EIO

#: curl that keeps every upload (the first, cut short, and the rescue's) and answers the space check.
CURL_RECORD = (
    "#!/bin/sh\n"
    "case \"$*\" in */preflight*) echo '{\"status\":\"ok\",\"reason\":\"space checked\"}'; exit 0 ;; esac\n"
    'f=""\n'
    'while [ $# -gt 0 ]; do [ "$1" = "-T" ] && { f="$2"; shift; }; shift; done\n'
    'if [ -n "$f" ]; then n=0; while [ -e "$UPLOADED.$((n+1))" ]; do n=$((n+1)); done; cat "$f" > "$UPLOADED.$((n+1))"; fi\n'
    "exit 0\n"
)
#: partclone.fat that reads a little and dies, like one that met a bad sector.
BROKEN_PARTCLONE = '#!/bin/sh\nprintf "partclone-head"\necho "Input/output error" >&2\nexit 1\n'
#: rescuecat as the room's tool, with the shim that makes the node's reads fail (the shim only for this one process).
RESCUECAT_WRAPPER = '#!/bin/sh\nLD_PRELOAD="$RC_SHIM" exec "$RC_BIN" "$@"\n'


@pytest.fixture(scope="module")
def tools(tmp_path_factory):
    d = tmp_path_factory.mktemp("rescue2527")
    subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-o", str(d / "rescuecat"), str(SOURCE)],
                   check=True, stdin=subprocess.DEVNULL)
    (d / "shim.c").write_text(SHIM, newline="\n")
    subprocess.run(["gcc", "-shared", "-fPIC", "-O1", "-Wall", "-o", str(d / "shim.so"), str(d / "shim.c"), "-ldl"],
                   check=True, stdin=subprocess.DEVNULL)
    return d


def _run(tmp_path, tools, *, fail="8192:4096:0", dead=None, pre="", rescuecat=True, partclone=BROKEN_PARTCLONE, env=None):
    stubs = {"sgdisk": ONE_PARTITION, "curl": CURL_RECORD, "partclone.fat": partclone}
    if rescuecat:
        stubs["rescuecat"] = RESCUECAT_WRAPPER
    environment = {"UPLOADED": posix(tmp_path / "up"), "RC_SHIM": posix(tools / "shim.so"), "RC_BIN": posix(tools / "rescuecat"),
                   "RC_FAIL": fail, **({"RC_DEAD_FROM": str(dead)} if dead is not None else {}), **(env or {})}
    return capture_run(tmp_path, stubs=stubs, env=environment,
                       shell_pre=f'_fs_of() {{ echo vfat; }}; yes abcdefgh | head -c {BODY} >> "$DEVROOT/sda1"; ' + pre)


def _uploads(tmp_path) -> list[Path]:
    return sorted(tmp_path.glob("up.*"))


# --- the road: asked, read again, uploaded again, written in the manifest -------------------


def test_a_source_that_does_not_read_is_captured_raw_with_its_map(tmp_path, tools):
    box, run, out = _run(tmp_path, tools)
    assert out.strip().endswith("rc=0"), out + (box / "capture.out").read_text(encoding="utf-8", errors="replace")

    node = (box / "dev" / "sda1").read_bytes()
    assert len(node) == len(CLEAN_PARTITION) + BODY and len(node) % 4096 == 0
    uploads = _uploads(tmp_path)
    assert [p.name for p in uploads] == ["up.1", "up.2"], "the file went twice: the cut-short stream, then the rescue's"
    assert uploads[0].read_bytes() == b"partclone-head"
    expect = bytearray(node)
    expect[UNREAD[0]:UNREAD[0] + UNREAD[1]] = bytes(UNREAD[1])
    assert uploads[1].read_bytes() == bytes(expect), "the rescue stream: every byte, zeros exactly at the unread unit"

    manifest = json.loads((run / "new-manifest.json").read_text(encoding="utf-8"))
    row = manifest["partitions"][0]
    assert (row["fs"], row["raw_why"], row["rescued_fs"]) == ("unknown", "rescue", "vfat")
    assert row["used_bytes"] == row["size_bytes"] == SIZE and row["expandable"] is False
    assert row["unread_ranges"] == [UNREAD]
    assert row["file"] == "p1.esp.pcl.zst" and len(row["sha256"]) == 64


def test_the_server_takes_the_row_the_agent_wrote(tmp_path, tools):
    from server.library.images import unread_ranges_problem

    box, run, out = _run(tmp_path, tools)
    assert out.strip().endswith("rc=0"), out
    row = json.loads((run / "new-manifest.json").read_text(encoding="utf-8"))["partitions"][0]
    assert unread_ranges_problem(row) is None


def test_the_orange_note_says_what_was_not_read(tmp_path, tools):
    box, run, out = _run(tmp_path, tools)
    assert out.strip().endswith("rc=0"), out
    note = (run / "targets" / "sda" / "error").read_text(encoding="utf-8")
    assert "מחיצה 1: נקלטה במצב הצלה — 8 סקטורים לא נקראו ונכתבו כאפסים" in note and "חלקי" in note, note


def test_a_whole_read_the_second_time_is_a_raw_copy_with_no_map(tmp_path, tools):
    """The rescue pass reads everything: nothing unread, so no `unread_ranges` -- absent is "nothing unread" (the server's rule)."""
    box, run, out = _run(tmp_path, tools, fail="999999999:1:0")
    assert out.strip().endswith("rc=0"), out
    row = json.loads((run / "new-manifest.json").read_text(encoding="utf-8"))["partitions"][0]
    assert row["fs"] == "unknown" and row["raw_why"] == "rescue" and "unread_ranges" not in row, row
    assert "כל הסקטורים נקראו" in (run / "targets" / "sda" / "error").read_text(encoding="utf-8")


# --- what stays the old failure ----------------------------------------------------------------


def test_stop_is_the_old_failure_and_the_file_goes_once(tmp_path, tools):
    box, run, out = _run(tmp_path, tools, pre="gui_ask_choice() { echo stop; }; ")
    reason = refusal_reason(box, run, out)
    assert "הקליטה נכשלה (שלב=pcl" in reason, reason
    assert (run / "capture.reason").read_text().strip() == "source_disk"
    assert len(_uploads(tmp_path)) == 1 and not (run / "rescue.map.1").exists()


def test_a_machine_without_rescuecat_fails_as_it_always_did(tmp_path, tools):
    box, run, out = _run(tmp_path, tools, rescuecat=False)
    assert "הקליטה נכשלה (שלב=pcl" in refusal_reason(box, run, out)
    assert not (run / "badsect.rows").exists(), "nothing to rescue with: not asked"


def test_a_disk_that_stops_answering_fails_by_name_and_is_never_a_short_image(tmp_path, tools):
    box, run, out = _run(tmp_path, tools, fail="999999999:1:0", dead=8192)
    reason = refusal_reason(box, run, out)
    assert "קריאת ההצלה נכשלה (שלב=pcl rc=4" in reason, reason
    assert (run / "capture.reason").read_text().strip() == "source_disk"
    assert not (run / "new-manifest.json").exists()


def test_the_answer_is_asked_on_the_screen_that_exists(tmp_path, tools):
    """The row is the local clone's badsect row -- port|partition|the epoch the screen counts down to."""
    box, run, out = _run(tmp_path, tools, pre='gui_ask_choice() { echo "$1 $2 $4" > "$RUN_DIR/asked"; echo continue; }; ')
    assert out.strip().endswith("rc=0"), out
    assert (run / "asked").read_text().split() == ["badsect", "sda", "60"]
    port, idx, epoch = (run / "badsect.rows").read_text().strip().split("|")
    assert idx == "1" and port.isdigit() and int(epoch) > 1_700_000_000


# --- when it is offered (unit) ------------------------------------------------------------------


def _offer(tmp_path, variables: str, extra: str = "") -> str:
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (run / "resume.have").write_text("p1.esp.pcl.zst " + "a" * 64 + "\np2.windows.pcl.zst " + "b" * 64 + "\n", encoding="utf-8")
    return sh(f'''export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)}/log; log() {{ :; }}
disk_port() {{ echo 3; }}; partition_node() {{ echo /d/$1$2; }}; rescuecat() {{ :; }}
{agent_sources("capturerescue")}
_disk=sda; _idx=1; _node=/d/sda1; _file=p1.esp.pcl.zst; _rc=1; _stage=pcl; _uprc=0; {variables}
{extra}
capture_rescue_offer; echo rc=$?''')


@pytest.mark.parametrize("variables,want", [
    ("", 0),
    ("_stage=pipeline", 1),            # a stall, not the source's read
    ("_stage=fanout", 1),
    ("_uprc=1", 1),                    # the upload failed too: not a clean "the source did not read"
    ("CAPTURE_SINK=discard", 1),       # a direct send reads twice and keeps nothing on the server
    ("_node=/ram/view1", 1),           # a shrunk partition is read from its RAM view: its map would not be the disk's
    ("_idx=130", 1),                   # an LV stream
])
def test_when_the_failure_is_the_sources_it_is_offered(tmp_path, variables, want):
    out = _offer(tmp_path, variables)
    assert f"rc={want}" in out, out


def test_a_partition_the_server_kept_is_not_this_stream(tmp_path):
    out = _offer(tmp_path, "")
    assert "rc=0" in out
    kept = (tmp_path / "run" / "resume.have").read_text().split()
    assert "p1.esp.pcl.zst" not in kept and "p2.windows.pcl.zst" in kept, kept


def test_an_answer_of_stop_ends_the_offer(tmp_path):
    assert "rc=1" in _offer(tmp_path, "", extra="gui_ask_choice() { echo stop; }")
    assert "rc=0" in _offer(tmp_path, "", extra="gui_ask_choice() { echo continue; }")
    assert "rc=0" in _offer(tmp_path, "", extra="gui_ask_choice() { return 1; }"), "no answer: it goes on by itself (Nadav 22/10)"


# --- the map is the evidence (unit) -------------------------------------------------------------


def _json(tmp_path, map_text: str, size: int = 65536, extra: str = "") -> str:
    (tmp_path / "map").write_text(map_text, encoding="utf-8", newline="\n")
    return sh(f'''{agent_sources("capturerescue")}{extra}
_out=$(capture_rescue_json {posix(tmp_path)}/map {size}); echo "rc=$?"; echo "$_out"''')


def test_the_map_becomes_the_servers_columns(tmp_path):
    out = _json(tmp_path, "# rescuecat\n8192 4096 5\n32768 512 5\n# complete\n")
    assert out.splitlines() == ["rc=0", ',"unread_ranges":[[8192,4096,5],[32768,512,5]]']


def test_a_map_with_nothing_unread_says_nothing(tmp_path):
    assert _json(tmp_path, "# complete\n").splitlines() == ["rc=0", ""]


@pytest.mark.parametrize("text,why", [
    ("8192 4096 5\n", "חסרה או לא הושלמה"),                               # no "# complete": no evidence
    ("8192 4096 5\n# aborted\n", "חסרה או לא הושלמה"),
    ("8192 4096 5\n# complete\n# complete\n9 9\n", "אינה תקינה"),         # not three columns
    ("8100 4096 5\n# complete\n", "אינה תקינה"),                          # off a sector
    ("8192 100 5\n# complete\n", "אינה תקינה"),
    ("65536 4096 5\n# complete\n", "אינה תקינה"),                         # past the partition
    ("8192 4096 5\n12288 512 5\n# complete\n", "אינה תקינה"),             # touching
    ("32768 512 5\n8192 4096 5\n# complete\n", "אינה תקינה"),             # out of order
])
def test_a_map_that_is_not_evidence_is_refused_by_name(tmp_path, text, why):
    out = _json(tmp_path, text)
    assert out.startswith("rc=1") and why in out, out


def test_more_ranges_than_the_server_takes_are_refused_not_cut(tmp_path):
    out = _json(tmp_path, "0 512 5\n1024 512 5\n2048 512 5\n# complete\n", extra="CAPTURE_RESCUE_MAX_RANGES=2; ")
    assert out.startswith("rc=1") and "יותר מ-2 טווחים" in out, out


# --- the way back: the rescue stream is written to a partition as it is ------------------------------------------------

_PARTCLONE_DD = shutil.which("partclone.dd", path=os.environ.get("PATH", "") + ":/usr/sbin:/sbin")
_SBIN_ENV = {**os.environ, "PATH": os.environ.get("PATH", "") + ":/usr/sbin:/sbin"}


def _rescue_stream(tmp_path, tools):
    """The agent's own cut of a source with two unread ranges (rescuecat with the shim -> chunkcut --raw), as the real
    tools make it. Returns (the source bytes, the unread ranges, the stream file)."""
    chunkcut = tmp_path / "chunkcut"
    subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread", "-o", str(chunkcut), str(AGENT / "chunkcut.c"),
                    "-l:libzstd.so.1"], check=True, stdin=subprocess.DEVNULL)
    src = tmp_path / "src.img"
    data = os.urandom(5 * 1024 * 1024 + 4096)                       # more than one 4 MiB chunk
    src.write_bytes(data)
    bad = [(8192, 4096), (4 * 1024 * 1024 + 512, 512)]               # one unit, and one sector in the second chunk
    spec = ";".join(f"{a}:{n}:0" for a, n in bad)
    env = {**os.environ, "LD_PRELOAD": str(tools / "shim.so"), "RC_FAIL": spec}
    stream = tmp_path / "p1.esp.pcl.zst"
    with stream.open("wb") as packed:
        read = subprocess.Popen([str(tools / "rescuecat"), "read", "-s", str(src), "-b", "512", "-m", str(tmp_path / "map"), "-n", "1"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        cut = subprocess.run([str(chunkcut), "--raw", "-l", "3", "-T", "0", "-i", str(tmp_path / "idx")],
                             stdin=read.stdout, stdout=packed, stderr=subprocess.PIPE)
        read.stdout.close()
        assert read.wait(timeout=120) == 0 and cut.returncode == 0, (read.stderr.read(), cut.stderr)
    return data, bad, stream


def _check_restored(tmp_path, data, bad, stream, dst: Path) -> None:
    """What the partition (a file or a loop device's file) must hold, the map the agent wrote, and the server's index."""
    expect = bytearray(data)
    for a, n in bad:
        expect[a:a + n] = bytes(n)
    assert len(expect) > 4 * 1024 * 1024 and all(bytes(data[a:a + n]) != bytes(n) for a, n in bad), "the source has data at the ranges"
    got = dst.read_bytes()
    assert len(got) >= len(expect), f"the partition written back is short: {len(got)} of {len(expect)} bytes"
    assert got[:len(expect)] == bytes(expect), "the partition written back: the source's bytes, zeros at the map"
    rows = [line.split() for line in (tmp_path / "map").read_text().splitlines() if line and not line.startswith("#")]
    assert [[int(x) for x in r] for r in rows] == [[8192, 4096, 5], [4 * 1024 * 1024 + 512, 512, 5]]
    # and the server derives the same index from the file the agent sent (a raw partition)
    from server.library import chunkformat as F
    from server.agent import readbackhash as RB
    text = (tmp_path / "idx").read_text(encoding="ascii")
    derived = F.derive_index(stream, True, len(data), new=RB.PyXxh64)
    assert derived.render() == text and derived.kind == "raw"


@requires_native("zstd", ("partclone.dd", _PARTCLONE_DD), posix=True,
                 why="the restore's pipe: zstd -dc | partclone.dd")
def test_the_rescue_stream_restores_to_a_plain_file_with_zeros_at_the_range(tmp_path, tools):
    """The same restore as the loop test below, onto a regular file: runs wherever the tools are (no loop device, no root).
    partclone.dd needs a source of a known size to fill a regular file (measured 16/12, WSL, partclone 0.3.36: from a pipe
    it reports 0 bytes and writes nothing), so the stream is decoded to a file first -- the bytes it must write are the same."""
    data, bad, stream = _rescue_stream(tmp_path, tools)
    plain, dst = tmp_path / "plain.img", tmp_path / "dst.img"
    with plain.open("wb") as out:
        decoded = subprocess.run(["zstd", "-dc", str(stream)], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.PIPE)
    assert decoded.returncode == 0, decoded.stderr
    assert plain.stat().st_size == len(data), "the stream decodes to the whole partition, not a short image"
    write = subprocess.run([str(_PARTCLONE_DD), "-L", str(tmp_path / "pc.log"), "-s", str(plain), "-O", str(dst)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=_SBIN_ENV)
    assert write.returncode == 0, write.stderr
    _check_restored(tmp_path, data, bad, stream, dst)


@requires_native("zstd", ("partclone.dd", _PARTCLONE_DD), posix=True,
                 why="the restore's pipe: zstd -dc | partclone.dd")
def test_the_rescue_stream_restores_to_a_loop_device_with_zeros_at_the_range(tmp_path, tools):
    data, bad, stream = _rescue_stream(tmp_path, tools)
    dst = tmp_path / "dst.img"
    dst.write_bytes(bytes(len(data)))
    # partclone.dd writes a block device, not a regular file, from a pipe (measured 16/12, WSL, partclone 0.3.36: a plain
    # file stays 0 bytes) -- so the "partition" is a loop device on dst.img, detached in `finally`. A loop device needs
    # root and /dev/loop-control: the test box and the public CI have neither, and say so as a declared skip
    # (the plain-file test above runs there); the lab VM (root) runs this one.
    loop = subprocess.run(["losetup", "-f", "--show", str(dst)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if loop.returncode != 0:
        pytest.skip(f"{DECLARED_PREFIX}: no loop device here (needs root and /dev/loop-control): {loop.stderr.strip()}")
    dev = loop.stdout.strip()
    try:
        plain = subprocess.Popen(["zstd", "-dc", str(stream)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        write = subprocess.run([str(_PARTCLONE_DD), "-L", str(tmp_path / "pc.log"), "-s", "-", "-O", dev], stdin=plain.stdout, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, env=_SBIN_ENV)
        plain.stdout.close()
        assert plain.wait(timeout=120) == 0 and write.returncode == 0, write.stderr
    finally:
        subprocess.run(["losetup", "-d", dev], stdin=subprocess.DEVNULL, check=False)
    _check_restored(tmp_path, data, bad, stream, dst)


# --- the restore says it ----------------------------------------------------------------------------


def _note(tmp_path, manifest: str, runs: int = 1) -> tuple[str, str]:
    run = tmp_path / "run"
    (run / "targets" / "sda").mkdir(parents=True, exist_ok=True)
    (tmp_path / "m.json").write_text(manifest, encoding="utf-8")
    out = sh(f'''export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)}/log; log() {{ echo "$*" >> "$LOG_FILE"; }}
{agent_sources("partialnote")}
i=0; while [ "$i" -lt {runs} ]; do restore_partial_note sda {posix(tmp_path)}/m.json; echo rc=$?; i=$((i+1)); done''')
    err = run / "targets" / "sda" / "error"
    return out, err.read_text(encoding="utf-8") if err.exists() else ""


@requires_native(("jq", shutil.which("jq")))
def test_the_restore_of_a_partial_image_says_so_once(tmp_path):
    manifest = json.dumps({"partitions": [{"index": 1, "fs": "vfat"},
                                          {"index": 3, "fs": "unknown", "unread_ranges": [[8192, 4096, 5], [65536, 512, 5]]}]})
    out, note = _note(tmp_path, manifest, runs=2)
    assert out.split() == ["rc=0", "rc=0"]
    assert note.count("האימג' חלקי") == 1, note
    assert "מחיצה 3: 9 סקטורים לא נקראו בקליטה ונכתבו כאפסים" in note and "מחיצה 1" not in note, note


@requires_native(("jq", shutil.which("jq")))
def test_the_restore_of_a_whole_image_says_nothing(tmp_path):
    out, note = _note(tmp_path, json.dumps({"partitions": [{"index": 1, "fs": "vfat"}]}))
    assert out.split() == ["rc=0"] and note == ""


@requires_native(("jq", shutil.which("jq")))
def test_a_manifest_that_cannot_be_read_does_not_stop_the_restore_and_is_logged(tmp_path):
    out, note = _note(tmp_path, "{not json")
    assert out.split() == ["rc=0"] and note == ""
    assert "was not read for unread_ranges" in (tmp_path / "run" / "log").read_text(encoding="utf-8")


def test_the_agent_loads_the_new_libraries_and_the_loop_is_called():
    agent = (AGENT / "imagesrv-agent").read_text(encoding="utf-8")
    for lib in ("capturepart", "capturerescue", "partialnote"):
        assert f'"$LIB_DIR/{lib}.sh"' in agent, lib
    assert agent.index('"$LIB_DIR/capturesink.sh"') < agent.index('"$LIB_DIR/capturepart.sh"') < agent.index('"$LIB_DIR/capturerescue.sh"')
    capture = (AGENT / "lib" / "capture" / "capture.sh").read_text(encoding="utf-8")
    assert "capture_partition || return 1" in capture and "capture_stream" not in capture
