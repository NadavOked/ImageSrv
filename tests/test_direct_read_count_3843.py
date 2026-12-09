"""#3843 / #4756 -- how many times is the source partition read in a direct send? The answer, as the code says it.

The design text said two reads ("two reads of the disk, on purpose": read 1 builds the manifest and the
index, every pass reads again). VM 19/11 measured about three, and the lab agent of 01/12 found where
the third one is: read 1 was not one read. Since #1805/#2218 (03/11) `capture_disk` in a direct send
(`CAPTURE_SINK=discard`) also read every partition BACK (`rb_capture_json` -> `fanout --readback -x`),
because a direct send keeps no image on the server and so nothing there can make the list the cloners
verify against: pass 1 puts the XXH64 of that list in the live manifest.

#4756 took that second read out: the list is the index `chunkcut` cut in the first one (its third
column is a `--readback -x` line; test_direct_readback_from_index_4756.py holds that with the real
tools). So, per partition of one wave: (1) `partclone | chunkcut` -- the cut, the index, the head frame,
and with them the list for the live manifest; (2) the pass of the chunk engine (`directchunk.sh`, an
order = one more read), plus one more read of the chunks a repair needs.

This file pins what read 1 reads, by running the real `capture_disk` with stand-ins that record who
read the partition. It is a measurement of the CODE (how many reads are ordered), not of the disk:
the page cache of the guest hides reads the code did order (#3843, "מה עדיין לא אומת"). If a second
read comes back, this fails and says so, and the docs (interfaces.md, directsend.sh) are the next thing
to fix.

**Negative control:** `rb_capture_json` back to its base (`readbacklc.sh`, `capture.sh`) -> the direct
send reads the partition twice again (`fanout --readback`); a capture that uploads reads once in both
states (guard).
"""

from __future__ import annotations

import json
from pathlib import Path

from native import requires_native
from test_agent import BASH
from test_capture_refusals import CURL_SINK, ONE_PARTITION, capture_run

pytestmark = requires_native(("bash", BASH))

#: Stands where partclone.dd stands in the capture's pipe: says who read, then gives some bytes.
PARTCLONE_DD = ('#!/bin/sh\necho "partclone.dd $*" >> "$RUN_DIR/reads.log"\n'
                'head -c 4096 /dev/zero\nexit 0\n')
#: chunkcut: the real tool writes the index at a clean end; this one writes the index of one 4096-byte chunk.
CHUNKCUT = (
    '#!/bin/sh\n'
    'while [ $# -gt 0 ]; do case "$1" in -i) i=$2; shift ;; esac; shift; done\n'
    'cat\n'
    "printf 'IMAGESRV-IDX 2 raw 4194304 0 0 - 4096 1 100\\n0 100 0123456789abcdef\\n' > \"$i\"; "
    "printf '0123456789abcdef\\n' > \"$i.xxh64\"\n"
)
#: fanout: any read-back is a read of the partition and is recorded (and answers the way `fanout --readback -x`
#: does); --xxh64 hashes a list and keeps what it was given; the capture's own mode (-S/-P, taken off by the
#: shared prefix) copies.
FANOUT = (
    '#!/bin/sh\n'
    'case "$1" in\n'
    '  --readback) echo "fanout $*" >> "$RUN_DIR/reads.log"; echo "c 0 0123456789abcdef"; echo "n 1 4096"; exit 0 ;;\n'
    '  --xxh64) tee "$RUN_DIR/xxh.in" > /dev/null; echo fedcba9876543210; exit 0 ;;\n'
    'esac\n'
    'shift\n'
    'tmp="$(mktemp)"\n'
    'cat > "$tmp"\n'
    'fanout_eof "$tmp"\n'
    'for out; do cat "$tmp" > "$out" & done\n'
    'wait\n'
    'for out; do echo "$out ok"; done\n'
    'rm -f "$tmp"\n'
)


def _read1(tmp_path: Path, sink: str) -> tuple[list[str], dict]:
    """The real capture_disk on a one-partition disk: (who read the partition, in order; the manifest)."""
    env = {"CAPTURE_SINK": sink} if sink else None
    box, run, out = capture_run(
        tmp_path, env=env,
        stubs={"sgdisk": ONE_PARTITION, "curl": CURL_SINK, "partclone.dd": PARTCLONE_DD, "chunkcut": CHUNKCUT, "fanout": FANOUT})
    assert out.strip().endswith("rc=0"), out + (box / "capture.out").read_text(encoding="utf-8", errors="replace")
    log = run / "reads.log"
    reads = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return reads, json.loads((run / "new-manifest.json").read_text(encoding="utf-8"))


def test_read_1_of_a_direct_send_reads_the_partition_once(tmp_path):
    """The cut is the only read; the live manifest's list comes from its index (#4756)."""
    reads, manifest = _read1(tmp_path, "discard")
    assert [r.split()[0:2] for r in reads] == [["partclone.dd", "-s"]], reads
    # what the list's digest was made of: the index's third column, not a read of the disk
    part = manifest["partitions"][0]
    assert part["readback_xxh64"] == "fedcba9876543210" and part["readback_chunks"] == 1, part
    assert part["readback_bytes"] == 4096 and part["readback_chunk_bytes"] == 4194304, part
    assert (tmp_path / "box" / "run" / "xxh.in").read_text(encoding="utf-8") == "0123456789abcdef\n"


def test_a_capture_that_uploads_reads_the_partition_once(tmp_path):
    """Guard (passes in both states): the library makes the list itself, from the index it was given."""
    reads, manifest = _read1(tmp_path, "")
    assert [r.split()[0:2] for r in reads] == [["partclone.dd", "-s"]], reads
    assert "readback_xxh64" not in manifest["partitions"][0], manifest["partitions"][0]
