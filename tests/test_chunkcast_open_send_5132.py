"""#5132 (part of #5006, part D): `chunkcast send --open DIR` -- the sender of an index that grows in segments.

The real binary on loopback. `DIR/seg.<n>` are the rows and `DIR/ack.<n>` is the server's word that it took segment `<n>`
(`agent/lib/capture/directopen.sh` makes it). The sender reads the frames from the file `--file` -- the same `pread` as always --
and sends chunk `k` only when the ack of its segment AND of the one after it exist (the index runs a segment ahead of the data,
condition 4 of `docs/design/direct-streaming-index-4280.md`); in the last segment its own ack is enough. The listener here is a plain
UDP socket, so what is asserted is what really left the sender, and when.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import socket
import struct
import subprocess
import time
from pathlib import Path

import chunkcast_rig as C
from native import requires_native
from server.rounds import indexchain
from test_chunkcast_2533 import cc  # noqa: F401 -- the real chunkcast, built once
from test_chunkcut_2533 import STREAM, chunkcut  # noqa: F401 -- the real chunkcut, built once
from test_chunkcast_open_5131 import IMAGE, PART, header_of, img3, img7, put_segment, rows_of, said, split, recv_open  # noqa: F401

pytestmark = requires_native("gcc", "zstd", posix=True, why="chunkcast צריך gcc, libzstd ו-zstd")


class Listener:
    """A UDP socket that is the receiver: it keeps what arrives, parsed as far as the test needs."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 22)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.data: set[int] = set()
        self.idents: set[int] = set()

    def drain(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            self.sock.settimeout(left)
            try:
                p = self.sock.recv(65536)
            except TimeoutError:
                return
            magic, kind, _v, _part, _session = C.PKT_HEAD.unpack_from(p)
            assert magic == C.MAGIC
            if kind == C.DATA:
                self.data.add(struct.unpack_from(">Q", p, 16)[0])
            elif kind == C.ANNOUNCE:
                self.idents.add(struct.unpack_from(">Q", p, 28)[0])


def spawn_send(cc: Path, port: int, session: str, folder: Path, header_text: str, file: Path, *, tag: Path, wait_s: int = 30) -> C.Run:  # noqa: F811
    env = {**C.ENV, "CHUNKCAST_OPEN_WAIT_S": str(wait_s)}
    return C._spawn([str(cc / "chunkcast"), "send", "--to", f"127.0.0.1:{port}", "--session", session, "--part", str(PART),
                     "--pass", "1", "--open", str(folder), "--open-image", IMAGE, "--open-header", header_text,
                     "--file", str(file), "--kbps", "80000", "--write-kbps", "800000", "--lead-ms", "200", "--tail-ms", "500"],
                    tag, env)


def open_send(cc: Path, img: C.Image, port: int, session: str, folder: Path, *, tag: Path, wait_s: int = 30) -> C.Run:  # noqa: F811
    h = header_of(img)
    return spawn_send(cc, port, session, folder, ",".join(str(h[n]) for n in indexchain.HEADER_FIELDS), img.file, tag=tag,
                      wait_s=wait_s)


def ack(folder: Path, n: int) -> None:
    (folder / f"ack.{n}").write_text('{"ok":true,"status":"new","segments_ready":%d}' % (n + 1))


def make(cc: Path, img: C.Image, folder: Path, sizes: list[int]) -> None:  # noqa: F811
    for n, text in enumerate(split(rows_of(cc, img), sizes)):
        put_segment(folder, n, text)


def test_no_chunk_goes_out_before_the_ack_of_its_segment_and_of_the_one_after_it(cc, img7, tmp_path):  # noqa: F811
    """Seven chunks in segments of 3, 2 and 2. Nothing goes out with no ack, or with the ack of the first segment alone (the
    index is not yet a segment ahead of the data). With acks 0 and 1 the first segment goes, and the second waits for the ack of
    the third -- the last segment, whose own ack lets the rest go. The stream's id is the first eight bytes of the chain_0 that
    the server computes."""
    folder = tmp_path / "seg"
    make(cc, img7, folder, [3, 2, 2])
    lst = Listener()
    run = open_send(cc, img7, lst.port, C.new_session(), folder, tag=tmp_path / "send")
    lst.drain(1.3)
    assert lst.data == set(), "chunks went out with no ack"
    assert lst.idents == {int(indexchain.chain_0(IMAGE, PART, header_of(img7)).hex()[:16], 16)}, "the stream id is chain_0's"
    ack(folder, 0)
    lst.drain(0.8)
    assert lst.data == set(), "one ack is not enough: the index must be a segment ahead of the data"
    ack(folder, 1)
    lst.drain(1.0)
    assert lst.data == {0, 1, 2}, lst.data
    lst.drain(0.5)
    assert lst.data == {0, 1, 2}, "the second segment went out before the ack of the third"
    ack(folder, 2)
    assert run.wait(30) == 0, run.log()
    lst.drain(0.5)
    assert lst.data == set(range(7))
    assert "done 7 " in run.out.read_text()
    told = dict(w.split("=", 1) for w in next(x for x in run.out.read_text().splitlines() if x.startswith("open ")).split()[1:])
    segs = [(folder / f"seg.{n}").read_bytes() for n in range(3)]
    assert (told["rows"], told["chunks"], told["segments"]) == ("7", "7", "3"), told
    assert told["chain"] == indexchain.compute_chain(IMAGE, PART, header_of(img7), list(enumerate(segs))), "the source's index_chain"


def test_the_ack_of_another_segment_is_not_the_ack_of_this_one(cc, img7, tmp_path):  # noqa: F811
    folder = tmp_path / "seg"
    make(cc, img7, folder, [3, 2, 2])
    ack(folder, 1)
    ack(folder, 2)
    lst = Listener()
    run = open_send(cc, img7, lst.port, C.new_session(), folder, tag=tmp_path / "send", wait_s=2)
    assert run.wait(30) == 1, run.log()
    lst.drain(0.3)
    assert lst.data == set(), "chunk 0 went out without the ack of its own segment"


def test_the_last_segments_own_ack_is_enough(cc, img3, tmp_path):  # noqa: F811
    folder = tmp_path / "seg"
    make(cc, img3, folder, [3])
    lst = Listener()
    run = open_send(cc, img3, lst.port, C.new_session(), folder, tag=tmp_path / "send")
    lst.drain(0.8)
    assert lst.data == set()
    ack(folder, 0)
    assert run.wait(30) == 0, run.log()
    lst.drain(0.5)
    assert lst.data == {0, 1, 2}


def test_a_segment_that_is_not_the_rows_of_the_header_refuses_the_stream_and_nothing_goes_out(cc, img3, tmp_path):  # noqa: F811
    folder = tmp_path / "seg"
    rows = rows_of(cc, img3)
    put_segment(folder, 0, rows[0] + rows[1].replace(rows[1].split()[0], "999", 1) + rows[2])
    ack(folder, 0)
    lst = Listener()
    run = open_send(cc, img3, lst.port, C.new_session(), folder, tag=tmp_path / "send", wait_s=5)
    assert run.wait(30) == 9, run.log()
    lst.drain(0.3)
    assert lst.data == set()
    assert "open index refused" in run.err.read_text()


def test_a_sender_that_is_not_given_the_next_ack_ends_by_name_and_does_not_wait_for_ever(cc, img7, tmp_path):  # noqa: F811
    folder = tmp_path / "seg"
    make(cc, img7, folder, [4, 3])
    ack(folder, 0)
    lst = Listener()
    run = open_send(cc, img7, lst.port, C.new_session(), folder, tag=tmp_path / "send", wait_s=2)
    assert run.wait(30) == 1, run.log()
    lst.drain(0.3)
    assert lst.data == set()
    assert "waited 2 s for the server's ack" in run.err.read_text()


def test_the_sender_and_the_receiver_of_an_index_that_grows_make_the_same_disk(cc, img7, tmp_path):  # noqa: F811
    """The two halves together: a receiver in open mode with the rows, a sender in open mode with the acks. The disk is the image."""
    sender, taker = tmp_path / "s", tmp_path / "r"
    sizes = [3, 2, 2]
    make(cc, img7, sender, sizes)
    make(cc, img7, taker, sizes)
    for n in range(3):
        ack(sender, n)
    disk = img7.blank(tmp_path / "a.disk")
    session, port, state = C.new_session(), C.free_port(), tmp_path / "state"
    r = recv_open(cc, img7, [disk], f"127.0.0.1:{port}", session, state, taker, tag=tmp_path / "recv")
    s = open_send(cc, img7, port, session, sender, tag=tmp_path / "send")
    assert s.wait(60) == 0, s.log()
    assert r.wait(60) == 0, r.log()
    assert disk.read_bytes() == img7.expected()
    got = said(r, "open")
    assert (got["rows"], got["chunks"], got["segments"]) == ("7", "7", "3"), got


def test_what_chunkcut_cuts_is_what_the_sender_reads_and_sends(chunkcut, cc, tmp_path):  # noqa: F811
    """The two halves, written apart, meet: the header, the segments and the frames file of the real `chunkcut --open`, the acks
    the server would give, and the real sender. Every chunk of the partition goes out, and the sender's chain_0 is the one the
    cut's header commits to."""
    folder = tmp_path / "cut"
    folder.mkdir()
    done = subprocess.run([str(chunkcut), "--open", str(folder)], input=STREAM, capture_output=True,
                          env={"PATH": "/usr/bin:/bin", "CHUNKCUT_SEG_ROWS": "1"})
    assert done.returncode == 0, done.stderr
    for n in range(2):
        ack(folder, n)
    header = (folder / "header").read_text().strip()
    lst = Listener()
    run = spawn_send(cc, lst.port, C.new_session(), folder, header, folder / "file", tag=tmp_path / "send")
    assert run.wait(30) == 0, run.log()
    lst.drain(0.5)
    assert lst.data == {0, 1}
    fields = dict(zip(indexchain.HEADER_FIELDS, header.split(","), strict=True))
    assert lst.idents == {int(indexchain.chain_0(IMAGE, PART, {k: (v if k in ("kind", "head_xxh64") else int(v))
                                                              for k, v in fields.items()}).hex()[:16], 16)}
