"""#5132 (part of #5006, part D): `chunkcut --open DIR` -- the cut of an index that grows in segments.

The real binary, built as the initramfs builder builds it. `--open DIR` puts the frames in `DIR/file` and the index beside
them as `DIR/seg.<n>`, a row to a chunk (`offset zbytes xxh64 blake3`), each renamed into place only after the frames of its
rows are written. The header a stream opens with is `DIR/header`, with `file_zbytes` 0 (#5130). Nothing here talks to a
server: the server's own `rebuild` is run over the segments, to hold the two halves to one another.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

from native import requires_native
from server.library import chunkformat as F
from server.rounds import indexchain, indexsegments
from test_chunkcut_2533 import HEAD_BYTES, STREAM, chunkcut, cut  # noqa: F401 -- the real chunkcut, built once

pytestmark = requires_native("gcc", "zstd", posix=True, why="chunkcut is C, linked to the system's libzstd")

CH = 4 << 20
ENV = {"PATH": "/usr/bin:/bin", "CHUNKCUT_SEG_ROWS": "1"}


def cut_open(binary: Path, data: bytes, where: Path, *flags: str, env: dict | None = None) -> subprocess.CompletedProcess:
    where.mkdir(parents=True, exist_ok=True)
    return subprocess.run([str(binary), *flags, "--open", str(where)], input=data, capture_output=True, env=env or ENV)


def plain(binary: Path, where: Path):
    where.mkdir(parents=True, exist_ok=True)
    return cut(binary, STREAM, where)


def header_of(where: Path) -> dict:
    values = (where / "header").read_text(encoding="ascii").strip().split(",")
    assert len(values) == len(indexchain.HEADER_FIELDS)
    return {name: (v if name in ("kind", "head_xxh64") else int(v)) for name, v in zip(indexchain.HEADER_FIELDS, values)}


def segments_of(where: Path) -> list[bytes]:
    found, k = [], 0
    while (where / f"seg.{k}").exists():
        found.append((where / f"seg.{k}").read_bytes())
        k += 1
    return found


def test_the_frames_and_the_whole_index_are_the_regular_cuts_byte_for_byte(chunkcut, tmp_path):  # noqa: F811
    """Same stream, two ways: stdout and `-i`, and `--open DIR`. The frames are the same bytes, and so are the index, its XXH64
    and its BLAKE3 list: `--open` changes where things go and when the index is visible, never what they are."""
    rc, frames, err, index = plain(chunkcut, tmp_path / "plain")
    assert rc == 0, err
    done = cut_open(chunkcut, STREAM, tmp_path / "open")
    assert done.returncode == 0, done.stderr
    assert done.stdout == b""                                   # the frames are not on stdout
    assert (tmp_path / "open" / "file").read_bytes() == frames
    for suffix in ("", ".xxh64", ".b3"):
        assert Path(str(tmp_path / "open" / "index") + suffix).read_bytes() == Path(str(index) + suffix).read_bytes()


def test_the_segments_are_the_rows_of_the_index_and_the_server_rebuilds_the_same_index_from_them(chunkcut, tmp_path):  # noqa: F811
    """One segment a chunk (CHUNKCUT_SEG_ROWS=1). Every row is `offset zbytes xxh64 blake3`, the header opens with
    `file_zbytes` 0, and `indexsegments.rebuild` -- the server's -- over the segments gives the index file and the BLAKE3 list
    the regular cut wrote."""
    rc, frames, err, index = plain(chunkcut, tmp_path / "plain")
    assert rc == 0, err
    done = cut_open(chunkcut, STREAM, tmp_path / "open")
    assert done.returncode == 0, done.stderr
    segs = segments_of(tmp_path / "open")
    assert len(segs) == 2 and all(s.endswith(b"\n") and s.count(b"\n") == 1 for s in segs)
    header = header_of(tmp_path / "open")
    assert header["file_zbytes"] == 0 and header["chunks"] == 2 and header["kind"] == "partclone"
    rebuilt = indexsegments.rebuild(header, b"".join(segs))
    assert not isinstance(rebuilt, str), rebuilt
    assert rebuilt == (index.read_bytes(), Path(str(index) + ".b3").read_bytes())
    assert F.parse_index(rebuilt[0].decode("ascii")).file_zbytes == len(frames)


def test_the_default_segment_is_256_rows_and_the_last_has_what_is_left(chunkcut, tmp_path):  # noqa: F811
    """No CHUNKCUT_SEG_ROWS: both rows of a two-chunk partition are one segment."""
    done = cut_open(chunkcut, STREAM, tmp_path / "open", env={"PATH": "/usr/bin:/bin"})
    assert done.returncode == 0, done.stderr
    segs = segments_of(tmp_path / "open")
    assert len(segs) == 1 and segs[0].count(b"\n") == 2


def test_a_segment_is_there_while_the_stream_still_goes_on_and_its_frames_are_already_written(chunkcut, tmp_path):  # noqa: F811
    """The point of the mode: the first chunk is cut and its row visible before the rest of the disk has been read. The head and
    the first chunk go in; stdin stays open; `seg.0` appears, and every byte of the frames its row names is in `DIR/file` --
    the order a sender that reads the file relies on."""
    where = tmp_path / "open"
    where.mkdir()
    p = subprocess.Popen([str(chunkcut), "--open", str(where)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=ENV)
    try:
        p.stdin.write(STREAM[:HEAD_BYTES + CH])
        p.stdin.flush()
        end = time.monotonic() + 30
        while not (where / "seg.0").exists() and time.monotonic() < end and p.poll() is None:
            time.sleep(0.02)
        assert (where / "seg.0").exists(), "no segment while the stream goes on"
        assert p.poll() is None and not (where / "seg.1").exists() and not (where / "index").exists()
        offset, zbytes, _xxh, digest = (where / "seg.0").read_text().split()
        assert len(digest) == 64
        assert (where / "file").stat().st_size >= int(offset) + int(zbytes)
        assert (where / "header").exists()
        p.stdin.write(STREAM[HEAD_BYTES + CH:])
        p.stdin.close()
        assert p.wait(30) == 0, p.stderr.read()
    finally:
        p.kill()
        for pipe in (p.stdin, p.stdout, p.stderr):
            pipe.close()
    assert (where / "seg.1").exists() and (where / "index").exists()


def test_a_stream_that_is_not_whole_leaves_no_index_and_no_segment_that_names_a_chunk_it_did_not_cut(chunkcut, tmp_path):  # noqa: F811
    done = cut_open(chunkcut, STREAM[:-100], tmp_path / "open")
    assert done.returncode == 1
    assert b"early" in done.stderr
    assert not (tmp_path / "open" / "index").exists()


@pytest.mark.parametrize("flags", [("--raw",), ("-i", "x")])
def test_open_is_a_partclone_stream_with_its_index_in_the_directory(chunkcut, tmp_path, flags):  # noqa: F811
    done = cut_open(chunkcut, STREAM, tmp_path / "open", *flags)
    assert done.returncode == 2 and b"usage" in done.stderr
    assert not (tmp_path / "open" / "file").exists()


def test_a_bad_segment_size_is_refused(chunkcut, tmp_path):  # noqa: F811
    for bad in ("0", "257", "x"):
        done = cut_open(chunkcut, STREAM, tmp_path / bad, env={"PATH": "/usr/bin:/bin", "CHUNKCUT_SEG_ROWS": bad})
        assert done.returncode == 2 and b"CHUNKCUT_SEG_ROWS" in done.stderr
