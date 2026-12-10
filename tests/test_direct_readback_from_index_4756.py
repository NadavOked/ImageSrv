"""#4756 -- a direct send's live manifest takes its `readback_*` from the index chunkcut already cut.

Until now `capture_disk` (CAPTURE_SINK=discard) read every partition twice before the first byte of
the broadcast: `partclone | chunkcut` (the cut and the index), and then `fanout --readback -x` over
the same partition, only to compute `readback_xxh64`, `readback_chunks` and `readback_bytes`
(`rb_capture_json`; #3843 counted it). The second read is gone: the index's third column is the
XXH64 of every 4MiB of the data stream -- a `--readback -x` line (chunkcut.c) -- and its header
carries `chunks` and `data_bytes`.

What this file holds, with the real tools (gcc, libzstd) and the agent's own shell:

* the list `chunkcut` cuts and the list `fanout --readback -x` reads off the same partition are the
  same list, line for line, and the totals meet -- for a partclone stream (512 and 4096 byte blocks,
  with a gap-ridden bit map) and for a raw (partclone.dd) one;
* `rb_capture_json <index>` prints exactly the fields the old read-back printed, from the index alone
  and without a `fanout --readback` call;
* an index that is not what it must be (a row missing, a header that disagrees, a digest that is not
  16 hex digits, another chunk size, no file) gives NO fields and says so in the log -- never a guessed
  value (principle 5), and a capture that uploads gets nothing at all.

Not held here: partclone itself (`partclone.ntfs -I` on a live NTFS, a shrunk memory copy) and a real
wave on the lab's metal -- the issue's items 4 and "not verified". See the PR.

**Negative control:** `agent/lib/localclone/readbacklc.sh` and `agent/lib/capture/capture.sh` back to
the base -> `rb_capture_json` takes (node, fs, bytes), does not read the index, and the direct send
reads the partition again.
"""

from __future__ import annotations

import os
import random
import subprocess
from pathlib import Path

import pytest

import pcl_image as P
from native import requires_native
from test_agent import AGENT, BASH, posix, sh
from test_readback_1805 import TOTAL, USED, _direct_env, _readback, fanout  # noqa: F401  (fanout: the module's fixture)

REPO = Path(__file__).resolve().parent.parent
needs_tools = requires_native("gcc", "zstd", ("bash", BASH), posix=True, why="chunkcut and fanout are C; the agent's shell")
CH = 4194304


@pytest.fixture(scope="module")
def chunkcut(tmp_path_factory) -> Path:
    """Built as tools/build_initramfs.sh builds it: no libzstd-dev, the library by its file name."""
    binary = tmp_path_factory.mktemp("cut4756") / "chunkcut"
    subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread", "-o", str(binary),
                    str(REPO / "agent" / "chunkcut.c"), "-l:libzstd.so.1"], check=True, stdin=subprocess.DEVNULL)
    return binary


def _cut(chunkcut: Path, stream: bytes, where: Path, *flags: str) -> Path:
    index = where / "idx"
    done = subprocess.run([str(chunkcut), "-l", "1", "-T", "2", *flags, "-i", str(index)], input=stream,
                          capture_output=True, timeout=120)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    return index


def _index_rows(index: Path) -> tuple[list[str], list[str]]:
    head, *rows = index.read_text(encoding="ascii").splitlines()
    return head.split(), [r.split()[2] for r in rows]


def _fanout_list(out: str) -> tuple[list[str], list[str]]:
    """(the `c` lines' digests in order, the `n` line's fields) of `fanout --readback -x`."""
    lines = [ln.split() for ln in out.splitlines()]
    return [ln[2] for ln in lines if ln[0] == "c"], [ln for ln in lines if ln[0] == "n"][0]


# --- the two lists are one list ---------------------------------------------------------------------


@needs_tools
@pytest.mark.parametrize("bs", [512, 4096])
def test_the_index_of_a_partclone_stream_is_the_list_fanout_reads_back(chunkcut, fanout, tmp_path, bs):
    k = 4096 // bs                                                     # the same 10MB of data at every block size
    total, used = TOTAL * k, [i * k + j for i in USED for j in range(k)]
    stream = P.image(total, used, bs)    # as `partclone -c -a0` writes it: no checksums between the blocks
    dev = tmp_path / "sdb3"
    dev.write_bytes(P.device(total, used, bs))
    head, listed = _index_rows(_cut(chunkcut, stream, tmp_path))
    rc, out, err = _readback(fanout, dev, stream, "-x", str(dev))      # `partclone -c | fanout --readback -x node`
    assert rc == 0, err
    got, n = _fanout_list(out)
    assert len(listed) >= 2, "a stream of one chunk would prove little"
    assert got == listed
    assert [head[8], head[7]] == [n[1], n[2]], (head, n)               # header: chunks, data_bytes == `n <chunks> <bytes>`


@needs_tools
def test_the_index_of_a_raw_partition_is_the_list_fanout_reads_back(chunkcut, fanout, tmp_path):
    data = random.Random(4756).randbytes(2 * CH + 12345)               # not a whole number of chunks
    dev = tmp_path / "sdb2"
    dev.write_bytes(data)
    head, listed = _index_rows(_cut(chunkcut, data, tmp_path, "--raw"))
    rc, out, err = _readback(fanout, dev, None, "-x", str(dev), str(len(data)))   # `fanout --readback -x node bytes` (partclone.dd)
    assert rc == 0, err
    got, n = _fanout_list(out)
    assert len(listed) == 3 and got == listed
    assert [head[8], head[7]] == [n[1], n[2]], (head, n)


# --- the agent's function --------------------------------------------------------------------------


def _capture_json(tmp_path: Path, index: Path | str, fanout_bin: Path | None, sink: str = "discard") -> tuple[str, str]:
    """(stdout, the log) of `rb_capture_json <index>` as the capture calls it, with this fanout on the PATH."""
    bin_dir = f"{posix(fanout_bin.parent)!r}:" if fanout_bin else ""
    log = tmp_path / "agent.log"
    out = sh(f'export PATH={bin_dir}"$PATH" RUN_DIR={posix(tmp_path)!r} LOG_FILE={posix(log)!r}; '
             f'log() {{ echo "$*" >> "$LOG_FILE"; }}; '
             f'. {posix(AGENT)}/lib/restore/readback.sh; . {posix(AGENT)}/lib/localclone/readbacklc.sh; '
             f'CAPTURE_SINK={sink} rb_capture_json {posix(Path(str(index)))!r}')
    return out, log.read_text(encoding="utf-8") if log.exists() else ""


def _old_fields(fanout_bin: Path, out: str) -> str:
    """What the read-back printed before #4756, built from fanout's own lines: the list's XXH64, its chunks and bytes."""
    got, n = _fanout_list(out)
    listing = "".join(f"{x}\n" for x in got).encode("ascii")
    digest = subprocess.run([str(fanout_bin), "--xxh64"], input=listing, capture_output=True, check=True).stdout.decode().strip()
    return f',"readback_xxh64":"{digest}","readback_chunks":{n[1]},"readback_bytes":{n[2]},"readback_chunk_bytes":{CH}'


@needs_tools
@pytest.mark.parametrize("raw", [False, True], ids=["partclone", "raw"])
def test_the_manifest_fields_come_from_the_index_and_are_the_ones_the_read_back_gave(chunkcut, fanout, tmp_path, raw):
    if raw:
        data = random.Random(4757).randbytes(CH + 4097)
        dev = tmp_path / "sdb2"
        dev.write_bytes(data)
        index = _cut(chunkcut, data, tmp_path, "--raw")
        rc, out, err = _readback(fanout, dev, None, "-x", str(dev), str(len(data)))
    else:
        stream = P.image(TOTAL, USED, 4096)
        dev = tmp_path / "sdb3"
        dev.write_bytes(P.device(TOTAL, USED, 4096))
        index = _cut(chunkcut, stream, tmp_path)
        rc, out, err = _readback(fanout, dev, stream, "-x", str(dev))
    assert rc == 0, err
    fields, log = _capture_json(tmp_path, index, fanout)
    assert fields == _old_fields(fanout, out), (fields, log)
    assert not (tmp_path / "idx.rblist").exists(), "the scratch list is not left behind"


@needs_tools
def test_a_capture_that_uploads_says_nothing_and_a_direct_one_never_reads_the_partition(chunkcut, fanout, tmp_path):
    index = _cut(chunkcut, random.Random(1).randbytes(CH + 1), tmp_path, "--raw")
    assert _capture_json(tmp_path, index, fanout, sink="upload") == ("", "")
    # a fanout that fails on --readback: the function must not call it
    spy = tmp_path / "spy" / "fanout"
    spy.parent.mkdir()
    spy.write_text(f'#!/bin/sh\n[ "$1" != --readback ] || {{ echo called >> "{posix(tmp_path)}/readback.called"; exit 9; }}\n'
                   f'exec "{posix(fanout)}" "$@"\n', newline="\n")
    os.chmod(spy, 0o755)
    fields, log = _capture_json(tmp_path, index, spy)
    assert fields.startswith(',"readback_xxh64":"') and ',"readback_chunks":2,"readback_bytes":4194305,' in fields, (fields, log)
    assert not (tmp_path / "readback.called").exists()


# --- an index that is not what it must be: no fields, and the log says so ---------------------------

GOOD = ["IMAGESRV-IDX 2 raw 4194304 0 0 - 4194305 2 100",
        "0 50 0123456789abcdef", "50 50 fedcba9876543210"]


@needs_tools
@pytest.mark.parametrize("case, mutate", [
    ("a row missing", lambda ls: ls[:-1]),
    ("a row too many", lambda ls: ls + ["100 50 0000000000000001"]),
    ("the header says one chunk too many", lambda ls: [ls[0].replace(" 4194305 2 ", " 4194305 3 ")] + ls[1:]),
    ("the data is more than the chunks hold", lambda ls: [ls[0].replace(" 4194305 2 ", " 9999999999 2 ")] + ls[1:]),
    ("an empty last chunk", lambda ls: [ls[0].replace(" 4194305 2 ", " 4194304 2 ")] + ls[1:]),
    ("a digest in capitals", lambda ls: ls[:-1] + ["50 50 FEDCBA9876543210"]),
    ("a digest too short", lambda ls: ls[:-1] + ["50 50 fedcba98"]),
    ("another chunk size", lambda ls: [ls[0].replace(" 4194304 ", " 1048576 ")] + ls[1:]),
    ("an index of another version", lambda ls: [ls[0].replace("IDX 2", "IDX 1")] + ls[1:]),
    ("not an index at all", lambda ls: ["garbage"]),
    ("an empty file", lambda ls: []),
])
def test_an_index_that_is_not_whole_gives_no_fields_and_the_log_says_not_verified(fanout, tmp_path, case, mutate):
    index = tmp_path / "idx"
    index.write_text("".join(f"{ln}\n" for ln in mutate(GOOD)), encoding="ascii", newline="\n")
    fields, log = _capture_json(tmp_path, index, fanout)
    assert fields == "", (case, fields)
    assert "no read-back list for the direct send" in log and "NOT VERIFIED" in log, (case, log)


@needs_tools
def test_no_index_at_all_gives_no_fields_and_the_log_says_not_verified(fanout, tmp_path):
    fields, log = _capture_json(tmp_path, tmp_path / "idx", fanout)
    assert fields == "" and "NOT VERIFIED" in log, (fields, log)


@needs_tools
def test_the_good_shape_of_these_cases_is_accepted(fanout, tmp_path):
    """Guard: the bad cases above are bad by their one edit, not because GOOD was never acceptable."""
    index = tmp_path / "idx"
    index.write_text("".join(f"{ln}\n" for ln in GOOD), encoding="ascii", newline="\n")
    fields, log = _capture_json(tmp_path, index, fanout)
    assert fields.startswith(',"readback_xxh64":"') and fields.endswith(
        ',"readback_chunks":2,"readback_bytes":4194305,"readback_chunk_bytes":4194304'), (fields, log)
