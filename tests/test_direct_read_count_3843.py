"""#3843 -- how many times is the source partition read in a direct send? The answer, as the code says it.

The design text said two reads ("two reads of the disk, on purpose": read 1 builds the manifest and the
index, every pass reads again). VM 19/11 measured about three, and the lab agent of 01/12 found where
the third one is: read 1 is not one read. Since #1805/#2218 (03/11) `capture_disk` in a direct send
(`CAPTURE_SINK=discard`) also reads every partition BACK (`rb_capture_json` -> `fanout --readback -x`),
because a direct send keeps no image on the server and so nothing there can make the list the cloners
verify against: pass 1 puts the XXH64 of that list in the live manifest.

So, per partition of one wave: (1) `partclone | chunkcut` -- the cut, the index, the head frame;
(2) `fanout --readback -x` -- the list for the live manifest; (3) the pass of the chunk engine
(`directchunk.sh`, an order = one more read), plus one more read of the chunks a repair needs.

This file pins what read 1 reads, by running the real `capture_disk` with stand-ins that record who
read the partition. It is a measurement of the CODE (how many reads are ordered), not of the disk:
the page cache of the guest hides reads the code did order (#3843, "מה עדיין לא אומת"). If a fourth read
sneaks in, or the second is removed (the list could come from the index: a separate Issue), this fails
and says so, and the docs (interfaces.md, directsend.sh) are the next thing to fix.

**Negative control:** `rb_capture_json` taken out of `capture.sh` (`--mutate-base`) -> the direct send
reads once and carries no `readback_*`; a capture that uploads still reads once in both states (guard).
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
#: fanout: the read-back answers the way `fanout --readback -x` does (a `c` line a chunk and an `n` line),
#: --xxh64 hashes a list, and the capture's own mode (-S/-P, taken off by the shared prefix) copies.
FANOUT = (
    '#!/bin/sh\n'
    'case "$1" in\n'
    '  --readback) echo "fanout $*" >> "$RUN_DIR/reads.log"; echo "c 0 0123456789abcdef"; echo "n 1 4096"; exit 0 ;;\n'
    '  --xxh64) cat > /dev/null; echo fedcba9876543210; exit 0 ;;\n'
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
        stubs={"sgdisk": ONE_PARTITION, "curl": CURL_SINK, "partclone.dd": PARTCLONE_DD, "fanout": FANOUT})
    assert out.strip().endswith("rc=0"), out + (box / "capture.out").read_text(encoding="utf-8", errors="replace")
    log = run / "reads.log"
    reads = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return reads, json.loads((run / "new-manifest.json").read_text(encoding="utf-8"))


def test_read_1_of_a_direct_send_reads_the_partition_twice(tmp_path):
    """The cut, then the read-back for the live manifest -- and the pass of the engine is the third read."""
    reads, manifest = _read1(tmp_path, "discard")
    assert [r.split()[0:2] for r in reads] == [["partclone.dd", "-s"], ["fanout", "--readback"]], reads
    node = reads[0].split()[reads[0].split().index("-s") + 1]
    assert node.endswith("/sda1") and node in reads[1], f"the two reads are of different nodes: {reads}"
    # the reason the second read exists: it is where the live manifest's list digest comes from (#1805, #2218)
    part = manifest["partitions"][0]
    assert part["readback_xxh64"] == "fedcba9876543210" and part["readback_chunks"] == 1, part
    assert part["readback_bytes"] == 4096, part


def test_a_capture_that_uploads_reads_the_partition_once(tmp_path):
    """Guard (passes in both states): the library makes the list itself, from the index it was given."""
    reads, manifest = _read1(tmp_path, "")
    assert [r.split()[0:2] for r in reads] == [["partclone.dd", "-s"]], reads
    assert "readback_xxh64" not in manifest["partitions"][0], manifest["partitions"][0]
