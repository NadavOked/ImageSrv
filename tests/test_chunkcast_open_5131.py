"""#5131 (part of #5006, part C): `chunkcast recv --open DIR` -- the receiver of an index that grows in segments.

The binary is the real one, built as the initramfs builder builds it, on loopback. The index is NOT a file: each segment is a
file `DIR/seg.<n>` of rows (`offset zbytes xxh64 blake3`, a row to a chunk -- the bytes the server keeps), the receiver loads the
rows into the same arrays the whole index fills, and it computes `chain_0` and `chain_k` itself from the bytes it read
(conditions 1-3 of `docs/design/direct-streaming-index-4280.md`). The chain is pinned to the server's own implementation
(`server/rounds/indexchain.py`) by computing both over the same bytes.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import socket
import struct
import subprocess
import time
from pathlib import Path

import pytest

import chunkcast_rig as C
from native import requires_native
from server.rounds import indexchain
from test_chunkcast_2533 import cc  # noqa: F401 -- the real chunkcast, built once

pytestmark = requires_native("gcc", "zstd", posix=True, why="chunkcast צריך gcc, libzstd ו-zstd")

IMAGE = "live_20261211_open5131"
PART = 3


@pytest.fixture(scope="module")
def img3(cc, tmp_path_factory):  # noqa: F811
    """partclone, 2.5 chunks = three, all of them short frames."""
    return C.build(tmp_path_factory.mktemp("img3"), cc / "fanout", noisy=(), chunks=2.5)


@pytest.fixture(scope="module")
def img7(cc, tmp_path_factory):  # noqa: F811
    """seven chunks: more than the four slots a receiver has."""
    return C.build(tmp_path_factory.mktemp("img7"), cc / "fanout", noisy=(), chunks=6.5)


def b3sum(cc: Path, data: bytes) -> str:
    p = subprocess.run([str(cc / "chunkcast"), "b3sum"], input=data, capture_output=True)
    assert p.returncode == 0, p.stderr
    return p.stdout.decode().strip()


def header_of(img: C.Image) -> dict:
    f = img.idx.read_text().splitlines()[0].split()
    return {"kind": f[2], "chunk_bytes": int(f[3]), "head_bytes": int(f[4]), "head_zbytes": int(f[5]), "head_xxh64": f[6],
            "data_bytes": int(f[7]), "chunks": int(f[8]), "file_zbytes": 0}


def rows_of(cc: Path, img: C.Image) -> list[str]:
    """A row to a chunk, as the server keeps them: offset, zbytes, XXH64, BLAKE3 (of the chunk's decompressed bytes)."""
    lines = img.idx.read_text().splitlines()[1:]
    return [f"{lines[k].split()[0]} {lines[k].split()[1]} {lines[k].split()[2]} {b3sum(cc, img.data[k * C.CH:(k + 1) * C.CH])}\n"
            for k in range(img.n)]


def put_segment(directory: Path, seq: int, text: str) -> bytes:
    directory.mkdir(parents=True, exist_ok=True)
    raw = text.encode("ascii")
    part = directory / f"seg.{seq}.part"
    part.write_bytes(raw)
    part.rename(directory / f"seg.{seq}")        # whole or not there, as the agent's pull does it
    return raw


def split(rows: list[str], sizes: list[int]) -> list[str]:
    out, at = [], 0
    for size in sizes:
        out.append("".join(rows[at:at + size]))
        at += size
    assert at == len(rows)
    return out


def open_args(img: C.Image, directory: Path, header: dict | None = None) -> list[str]:
    h = header or header_of(img)
    return ["--open", str(directory), "--open-image", IMAGE,
            "--open-header", ",".join(str(h[n]) for n in indexchain.HEADER_FIELDS),
            *(["--head", str(img.head_z)] if img.kind == "partclone" else ["--raw"])]


def recv_open(cc: Path, img: C.Image, targets: list[Path], addr: str, session: str, state: Path, directory: Path, *, tag: Path,
              pass_: int = 1, header: dict | None = None, stall_s: int = 5) -> C.Run:
    run = C._spawn([str(cc / "chunkcast"), "recv", "--listen", addr, "--session", session, "--part", str(PART),
                    "--pass", str(pass_), *open_args(img, directory, header), "--state", str(state), "--start-s", "20",
                    "--stall-s", str(stall_s), "--sync-ms", "100", *map(str, targets)], tag)
    run.wait_for("listening")
    return run


def end_packet(session: str, pass_: int = 1) -> bytes:
    return struct.pack(">IBBHQ", C.MAGIC, C.END, C.VERSION, PART, int(session, 16)) + struct.pack(">I", pass_)


def announce_packet(session: str, n: int, ident: int, extra: bytes = b"", pass_: int = 1) -> bytes:
    return (struct.pack(">IBBHQ", C.MAGIC, C.ANNOUNCE, C.VERSION, PART, int(session, 16)) + struct.pack(">IQQ", pass_, n, ident)
            + extra)


def data_packet(session: str, k: int, zlen: int, pass_: int = 1) -> bytes:
    return (struct.pack(">IBBHQ", C.MAGIC, C.DATA, C.VERSION, PART, int(session, 16)) + struct.pack(">QII", k, zlen, 0)
            + bytes(min(zlen, 1400)))


def udp(port: int, *packets: bytes) -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for p in packets:
            s.sendto(p, ("127.0.0.1", port))
            time.sleep(0.02)
    finally:
        s.close()


def said(run: C.Run, word: str) -> dict[str, str]:
    line = next(x for x in run.out.read_text().splitlines() if x.startswith(word + " "))
    return dict(pair.split("=", 1) for pair in line.split()[1:])


def chain_of(img: C.Image, segments: list[bytes]) -> str:
    return indexchain.compute_chain(IMAGE, PART, header_of(img), list(enumerate(segments)))


def test_every_row_in_before_the_stream_writes_the_partition_and_the_chain_is_the_servers(cc, img3, tmp_path):  # noqa: F811
    """The rows come in two segments. The disk is the image byte for byte, and the chain this receiver computed from the bytes it
    read is the one the server's own `indexchain` computes over the same bytes -- and the BLAKE3 of the rows' list is the list's."""
    rows = rows_of(cc, img3)
    segs = [put_segment(tmp_path / "seg", i, t) for i, t in enumerate(split(rows, [2, 1]))]
    disk = img3.blank(tmp_path / "a.disk")
    session, port, state = C.new_session(), C.free_port(), tmp_path / "state"
    r = recv_open(cc, img3, [disk], f"127.0.0.1:{port}", session, state, tmp_path / "seg", tag=tmp_path / "recv")
    s = C.send(cc, img3, f"127.0.0.1:{port}", session, tag=tmp_path / "send")
    assert s.wait() == 0, s.log()
    assert r.wait() == 0, r.log()
    assert disk.read_bytes() == img3.expected()
    got = said(r, "open")
    assert (got["rows"], got["chunks"], got["segments"]) == ("3", "3", "2"), got
    assert got["chain"] == chain_of(img3, segs), "the receiver's chain is not the server's over the same bytes"
    assert got["chunk_b3"] == b3sum(cc, b"".join(bytes.fromhex(r_.split()[3]) for r_ in rows))
    assert got["file_zbytes"] == img3.idx.read_text().splitlines()[0].split()[9], "the value rebuild() will write"
    assert indexchain.verify_chain(IMAGE, PART, header_of(img3), list(enumerate(segs)), got["chain"]) is None
    assert said(r, "rxstats")["ahead"] == "0" and said(r, "rxstats")["bad_pkt"] == "0"


def test_a_chunk_whose_row_has_not_come_is_ahead_and_takes_no_slot_and_the_completion_pass_brings_it(cc, img7, tmp_path):  # noqa: F811
    """Seven chunks, four slots, rows for the first two only. The five whose rows are missing are counted `ahead`, not `bad_pkt`
    (a packet that contradicts a row we hold), and none of them evicts or crowds out a chunk that has its row."""
    rows = rows_of(cc, img7)
    put_segment(tmp_path / "seg", 0, "".join(rows[:2]))
    disk = img7.blank(tmp_path / "a.disk")
    session, port, state = C.new_session(), C.free_port(), tmp_path / "state"
    r = recv_open(cc, img7, [disk], f"127.0.0.1:{port}", session, state, tmp_path / "seg", tag=tmp_path / "recv1")
    s = C.send(cc, img7, f"127.0.0.1:{port}", session, tag=tmp_path / "send1")
    assert s.wait() == 0, s.log()
    assert r.wait() == 0, r.log()
    rx = said(r, "rxstats")
    assert int(rx["ahead"]) >= 5 and rx["bad_pkt"] == "0", rx
    assert (rx["evicted"], rx["busy"], rx["bad_chunk"]) == ("0", "0", "0"), rx
    assert C.state_of(state)[str(disk)]["durable"] == {0, 1}, "only the chunks that had their rows are durable"
    assert disk.read_bytes() == img7.expected({0, 1})
    got = said(r, "open")
    assert (got["rows"], got["chain"]) == ("2", "-"), "an index that is not whole has no chain to report"
    # the rest of the rows come; a second pass, from the same state, sends only what is missing
    put_segment(tmp_path / "seg", 1, "".join(rows[2:]))
    r2 = recv_open(cc, img7, [disk], f"127.0.0.1:{port}", session, state, tmp_path / "seg", tag=tmp_path / "recv2", pass_=2)
    s2 = C.send(cc, img7, f"127.0.0.1:{port}", session, tag=tmp_path / "send2", pass_=2, chunks="2-6")
    assert s2.wait() == 0, s2.log()
    assert r2.wait() == 0, r2.log()
    assert disk.read_bytes() == img7.expected()
    assert said(r2, "open")["rows"] == "7" and said(r2, "open")["chain"] != "-"


def test_a_segment_is_taken_in_order_and_only_once(cc, img3, tmp_path):  # noqa: F811
    """seg.1 with no seg.0 is not taken (a hole waits), and a segment that is replaced after it was taken does not change what was
    chained or what the rows were: one copy, read once (condition 2)."""
    rows = rows_of(cc, img3)
    folder = tmp_path / "seg"
    folder.mkdir()
    put_segment(folder, 1, rows[2])
    disk = img3.blank(tmp_path / "a.disk")
    session, port, state = C.new_session(), C.free_port(), tmp_path / "state"
    r = recv_open(cc, img3, [disk], f"127.0.0.1:{port}", session, state, folder, tag=tmp_path / "recv")
    time.sleep(0.6)
    assert "segment" not in r.err.read_text(), "seg.1 was taken before seg.0"
    first = put_segment(folder, 0, "".join(rows[:2]))
    deadline = time.monotonic() + 10
    while "segment 1 taken" not in r.err.read_text() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert "segment 0 taken, 2 of 3 rows" in r.err.read_text() and "segment 1 taken, 3 of 3 rows" in r.err.read_text(), r.log()
    put_segment(folder, 0, rows[0].replace(" ", "  ", 1) + rows[1])        # replaced: other bytes, same name
    udp(port, end_packet(session))
    assert r.wait() == 0, r.log()
    got = said(r, "open")
    assert got["chain"] == chain_of(img3, [first, rows[2].encode()]), "the chain is of the bytes that were read, once"


@pytest.mark.parametrize("what", ["offset", "no_b3", "too_many", "not_hex"])
def test_a_segment_that_is_not_the_rows_of_this_header_refuses_the_stream_by_name(cc, img3, tmp_path, what):  # noqa: F811
    rows = rows_of(cc, img3)
    bad = {"offset": rows[0] + rows[1].replace(rows[1].split()[0], "999", 1) + rows[2],
           "no_b3": rows[0] + " ".join(rows[1].split()[:3]) + "\n" + rows[2],
           "too_many": "".join(rows) + rows[2],
           "not_hex": rows[0] + rows[1][:-3] + "G\n" + rows[2]}[what]
    put_segment(tmp_path / "seg", 0, bad)
    disk = img3.blank(tmp_path / "a.disk")
    session, port, state = C.new_session(), C.free_port(), tmp_path / "state"
    r = recv_open(cc, img3, [disk], f"127.0.0.1:{port}", session, state, tmp_path / "seg", tag=tmp_path / "recv")
    time.sleep(0.4)
    udp(port, end_packet(session))
    assert r.wait() == 9, r.log()
    out = r.out.read_text()
    assert "pass index-refused" in out and "open_refused " in out, out
    assert said(r, "open")["chain"] == "-" and C.state_of(state)[str(disk)]["durable"] == set(), "nothing is written on a refused index"


def test_a_header_that_does_not_open_with_file_zbytes_0_is_refused_before_anything_is_allocated(cc, img3, tmp_path):  # noqa: F811
    h = {**header_of(img3), "file_zbytes": 5}
    disk = img3.blank(tmp_path / "a.disk")
    run = C._spawn([str(cc / "chunkcast"), "recv", "--listen", f"127.0.0.1:{C.free_port()}", "--session", C.new_session(),
                    "--part", str(PART), "--pass", "1", *open_args(img3, tmp_path / "seg", h), "--state", str(tmp_path / "state"),
                    str(disk)], tmp_path / "recv")
    assert run.wait() == 2
    assert "file_zbytes is 5, not 0" in run.err.read_text()


def test_the_stream_id_is_chain_0_and_an_announce_with_another_id_conflicts(cc, img3, tmp_path):  # noqa: F811
    """p+28 of an ANNOUNCE is the first eight bytes of chain_0, p+20 is `chunks`. One that names another stream is a `conflict`
    (ignored, as today); one that names ours is not. A `segments_ready` smuggled behind the ANNOUNCE changes nothing: the rows
    come only from the files, and the chunk of a row we do not have is still ahead."""
    rows = rows_of(cc, img3)
    folder = tmp_path / "seg"
    put_segment(folder, 0, rows[0])
    h = header_of(img3)
    mine = int.from_bytes(indexchain.chain_0(IMAGE, PART, h)[:8], "big")
    disk = img3.blank(tmp_path / "a.disk")
    session, port, state = C.new_session(), C.free_port(), tmp_path / "state"
    r = recv_open(cc, img3, [disk], f"127.0.0.1:{port}", session, state, folder, tag=tmp_path / "recv")
    udp(port, announce_packet(session, img3.n, mine),
        announce_packet(session, img3.n, mine, extra=struct.pack(">Q", 3)),    # "segments_ready = 3", where it must not be believed
        data_packet(session, 2, 100))
    time.sleep(0.3)
    udp(port, announce_packet(session, img3.n, mine ^ 1), end_packet(session))
    assert r.wait() == 7, r.log()          # a conflict and not one good chunk: "another index", as for a whole index
    rx = said(r, "rxstats")
    assert rx["conflict"] == "1", rx
    assert rx["ahead"] == "1" and rx["bad_pkt"] == "0", rx
    assert said(r, "open")["rows"] == "1", "a number behind an ANNOUNCE loaded nothing"
