"""#3497 slice 5b: `chunkcast recv --peer-spec` -- a chunk that the stream left with holes asks a neighbour for exactly the
missing packets (HTTP Range of whole packets, slice 5a), and the receiver checks the WHOLE chunk with BLAKE3 as it checks
any chunk. The real `recv`, `send` and `serve` over loopback; the stream loses packets by a rule that decides by what the
packet IS (chunk, seq), so a run is repeatable.

What is held here, and why each is a test of its own:
- the holes are filled by the neighbour, and the target is byte-for-byte the image (without a neighbour the same loss
  leaves the chunk missing -- the baseline, so the fill is the neighbour's and not the stream's luck);
- a neighbour that lies (right length, other bytes) fills nothing: BLAKE3 over the whole chunk stops it;
- a neighbour that is not there costs the stream nothing: the pass ends, the chunk is missing, and `peer` says it failed;
- a chunk the spec says the neighbour does not hold is never asked about;
- the agent's side: the server's `peer_fill` instruction becomes the receiver's spec (and the flag) -- only for the partition on
  the air, only with fields that pass peerfill's own checks, and with a BLAKE3 list;
- `--peer-spec` without a BLAKE3 list does not start (XXH64 does not stand against a neighbour).

**בקרה שלילית:** `agent/chunkcast.c` חוזר לבסיס -- `recv` אינו מכיר `--peer-spec` (bad option, exit 2) וכל טסט כאן נופל
על "listening" שלא הגיע או על מה שנכתב לדיסק.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import chunkcast_rig as C
import test_chunk_b3_3332 as B3
from agentlib import agent_sources
from test_agent import BASH, posix
from test_peerfill_b29 import HDR, TOKEN, _serve_proc, cc, chunkcut, cut  # noqa: F401 -- fixtures
from test_peerfill_b29 import pytestmark  # noqa: F401 -- gcc, zstd, curl, bash

LOST = frozenset({1, 2, 3, 7, 40})          # packets of the big chunk the stream never delivers


def _big(img: C.Image) -> int:
    k = max(range(img.n - 1), key=lambda i: img.zlens[i])
    assert img.zlens[k] > 100 * 1440, "the fixture's biggest frame must hold more than a hundred packets"
    return k


def _spec(tmp: Path, port: int, first: int, last: int, *, until: int | None = None) -> Path:
    (tmp / "ptok").write_text(TOKEN + "\n")
    spec = tmp / "peer.spec"
    spec.write_text(f"127.0.0.1 {port} {tmp / 'ptok'} {first} {last} {until or int(time.time()) + 300} 127.0.0.1\n")
    return spec


def _run(cc, img, disk, tmp, k, extra):
    session = C.new_session()

    def rule(receiver, kind, chunk, seq, packet):
        return [] if kind == C.DATA and chunk == k and seq in LOST else [packet]

    relay = C.Relay(1, rule)
    target = img.blank(tmp / "t.disk")
    state = tmp / "state"
    try:
        run = C.recv(cc, img, [target], relay.listen(0), session, state, tag=tmp / "rx", stall_s=8, extra=extra)
        tx = C.send(cc, img, relay.addr, session, tag=tmp / "tx", file=img.file)
        assert tx.wait(60) == 0, tx.log()
        assert run.wait(60) == 0, run.log()
    finally:
        relay.close()
    return run, target, state


def _peer_line(run: C.Run) -> list[int]:
    (line,) = [x for x in run.out.read_text().splitlines() if x.startswith("peer ")]
    return [int(v) for v in line.split()[1:]]


def _have(state: Path) -> set[int]:
    got: set[int] = set()
    for row in C.state_of(state).values():
        got |= row["durable"]
    return got


@pytest.fixture
def donor(tmp_path, cc, cut):
    img, disk = cut
    port = C.free_port()
    srv = _serve_proc(cc, tmp_path, img, disk, ["--listen", f"127.0.0.1:{port}", "--allow", "127.0.0.1",
                                                "--until-s", "300", "--read-mibs", "100"])
    assert srv.stdout.readline().strip() == "serving"
    yield port
    srv.kill()
    srv.wait()


def test_without_a_neighbour_the_loss_leaves_the_chunk_missing(tmp_path, cc, cut):
    img, disk = cut
    k = _big(img)
    run, target, state = _run(cc, img, disk, tmp_path, k, B3.b3_args(cc, img, tmp_path))
    assert k not in _have(state), "the baseline: a chunk that lost packets is not durable"
    assert target.read_bytes() != img.expected()


def test_a_neighbour_fills_exactly_the_holes_and_the_chunk_is_the_images(tmp_path, cc, cut, donor):
    img, disk = cut
    k = _big(img)
    spec = _spec(tmp_path, donor, k, k)
    run, target, state = _run(cc, img, disk, tmp_path, k, (*B3.b3_args(cc, img, tmp_path), "--peer-spec", str(spec)))
    reqs, pkts, failed, late, dup = _peer_line(run)
    assert (pkts, failed) == (len(LOST), 0), run.log()
    assert reqs >= 1 and late == 0
    assert k in _have(state)
    assert target.read_bytes() == img.expected()
    assert f"from a neighbour: {len(LOST)} packets" in run.err.read_text()


def test_a_neighbour_that_lies_fills_nothing(tmp_path, cc, cut):
    img, disk = cut
    k = _big(img)

    class Liar(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def do_GET(self):
            lo, hi = map(int, re.match(r"bytes=(\d+)-(\d+)", self.headers["Range"]).groups())
            body = b"\x41" * (hi - lo + 1)                       # the right length, never the image's bytes
            self.send_response(206)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Liar)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        spec = _spec(tmp_path, srv.server_address[1], k, k)
        run, target, state = _run(cc, img, disk, tmp_path, k, (*B3.b3_args(cc, img, tmp_path), "--peer-spec", str(spec)))
    finally:
        srv.shutdown()
    assert _peer_line(run)[1] > 0, "the packets did arrive -- it is the whole chunk's BLAKE3 that refused them"
    assert k not in _have(state)
    assert target.read_bytes() != img.expected()
    assert target.read_bytes()[:C.CH] != b"\x41" * C.CH


def test_a_neighbour_that_is_not_there_costs_the_stream_nothing_and_is_said(tmp_path, cc, cut):
    img, disk = cut
    k = _big(img)
    spec = _spec(tmp_path, C.free_port(), k, k)                  # nobody listens there
    began = time.monotonic()
    run, target, state = _run(cc, img, disk, tmp_path, k, (*B3.b3_args(cc, img, tmp_path), "--peer-spec", str(spec)))
    assert time.monotonic() - began < 40
    reqs, pkts, failed, late, dup = _peer_line(run)
    assert pkts == 0 and failed >= 1, run.log()
    assert k not in _have(state)


def test_a_chunk_the_neighbour_does_not_hold_is_not_asked_about(tmp_path, cc, cut, donor):
    img, disk = cut
    k = _big(img)
    spec = _spec(tmp_path, donor, k + 1, k + 1)                  # the chunk after the big one: not the one that lost packets
    run, target, state = _run(cc, img, disk, tmp_path, k, (*B3.b3_args(cc, img, tmp_path), "--peer-spec", str(spec)))
    assert _peer_line(run)[:2] == [0, 0], run.log()
    assert k not in _have(state)


def test_peer_spec_without_a_blake3_list_does_not_start(tmp_path, cc, cut):
    img, disk = cut
    spec = _spec(tmp_path, C.free_port(), 0, 0)
    run = C._spawn([str(cc / "chunkcast"), "recv", "--listen", f"127.0.0.1:{C.free_port()}", "--session", C.new_session(),
                    "--part", "3", "--pass", "1", *C.image_args(img), "--state", str(tmp_path / "s"),
                    "--peer-spec", str(spec), str(img.blank(tmp_path / "t.disk"))], tmp_path / "nb")
    assert run.wait(20) == 2
    assert "--peer-spec needs --b3-file" in run.err.read_text()


# --- the agent: the server's instruction -> the receiver's spec -----------------------------------------------------------

ID = "a1b2c3d4e5f60718"


def _wire(tmp: Path, ins: dict, *, idx="p3.idx", b3=True, serial="SN-1") -> subprocess.CompletedProcess:
    """peer_fill_take on a progress reply that carries `ins` for drawer `serial`, then chunk_feed_prepare."""
    run = tmp / "run"
    (run / "chunk").mkdir(parents=True, exist_ok=True)
    reply = tmp / "reply.json"
    reply.write_text(json.dumps({"peer_fill": {serial: ins}}))
    args = "--index x --index-xxh64 y --raw" + (f" --b3-file {posix(run / 'chunk' / 'p3.b3')} --b3-file-hash z" if b3 else "")
    script = (f"export RUN_DIR={posix(run)!r} CHUNK_DIR={posix(run / 'chunk')!r} CHUNK_IDX={posix(run / 'chunk' / idx)!r} "
              f"CHUNK_IMAGE_ARGS={args!r} CHUNK_PARALLEL=0; "
              + agent_sources("common", "waits", "restore", "smart", "neighborfill", "peerfill", "peerwire", "chunkfeed")
              + f"peer_fill_take {posix(reply)!r}; CHUNK_FEED_ARGS=''; chunk_feed_prepare; echo \"args=$CHUNK_FEED_ARGS\"")
    return subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", timeout=60,
                          stdin=subprocess.DEVNULL, env=os.environ)


def _ins(**over) -> dict:
    return {"id": ID, "dev": "sda", "part": 3, "ip": "10.1.2.3", "port": 7717, "me": "10.1.2.4", "token": TOKEN,
            "ranges": [[4, 9], [20, 25]], "rate_mibs": 50, "until_s": 120, "speed_kibs": 1024, "speed_s": 30, **over}


def test_the_instruction_becomes_the_receivers_spec_and_the_flag(tmp_path):
    got = _wire(tmp_path, _ins())
    chunk = tmp_path / "run" / "chunk"
    ip, port, tok, first, last, until, me = (chunk / "peer.spec").read_text().split()
    assert (ip, port, first, last, me) == ("10.1.2.3", "7717", "4", "9", "10.1.2.4"), got.stdout + got.stderr
    assert Path(tok).name == "peer.tok" and (chunk / "peer.tok").read_text().strip() == TOKEN
    assert time.time() + 100 < int(until) <= time.time() + 121, "its end is counted from now, in epoch seconds"
    assert f"args=--peer-spec {posix(chunk)}/peer.spec" in got.stdout
    assert oct((chunk / "peer.tok").stat().st_mode & 0o777) == "0o600"


@pytest.mark.parametrize("what,ins,kw", [
    ("another partition's instruction", {"part": 4}, {}),
    ("a token that is not 32 hex", {"token": "zz"}, {}),
    ("a neighbour on 0.0.0.0", {"ip": "0.0.0.0"}, {}),
    ("a port below 1024", {"port": 80}, {}),
    ("a range that ends before it begins", {"ranges": [[9, 4]]}, {}),
    ("no range at all", {"ranges": []}, {}),
])
def test_an_instruction_that_does_not_pass_the_checks_writes_no_spec(tmp_path, what, ins, kw):
    got = _wire(tmp_path, _ins(**ins), **kw)
    assert not (tmp_path / "run" / "chunk" / "peer.spec").exists(), f"{what}: {got.stdout}{got.stderr}"
    assert not (tmp_path / "run" / "chunk" / "peer.tok").exists(), what


def test_without_a_blake3_list_the_receiver_is_not_given_the_flag(tmp_path):
    got = _wire(tmp_path, _ins(), b3=False)
    assert got.stdout.strip().splitlines()[-1] == "args=", got.stdout + got.stderr


def test_the_spec_the_agent_wrote_is_the_one_the_receiver_fills_from(tmp_path, cc, cut, donor):
    """Both halves in one: the shell's spec, the real receiver, the real neighbour."""
    img, disk = cut
    k = _big(img)
    got = _wire(tmp_path, _ins(ip="127.0.0.1", me="127.0.0.1", port=donor, ranges=[[k, k]]))
    spec = tmp_path / "run" / "chunk" / "peer.spec"
    assert spec.exists(), got.stdout + got.stderr
    run, target, state = _run(cc, img, disk, tmp_path, k, (*B3.b3_args(cc, img, tmp_path), "--peer-spec", str(spec)))
    assert _peer_line(run)[1] == len(LOST), run.log()
    assert target.read_bytes() == img.expected()
