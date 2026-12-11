"""#3497 slice 5a: `chunkcast serve` answers a range of whole PACKETS inside one frame (CC_PAYLOAD = 1440 bytes each), so a
neighbour that lost a few packets can ask for just those bytes. The real `serve` over real HTTP; the frame is read and
checked whole before any of its bytes go out, and a range that is not packet-aligned or crosses a frame is still 416.
The receiving half (assembling the packets into a chunk, BLAKE3 over the whole chunk) is not here: nothing asks for packets yet.
"""

from __future__ import annotations

import urllib.error
import urllib.request

import chunkcast_rig as C
from test_peerfill_b29 import HDR, TOKEN, _serve_proc, cc, chunkcut, cut  # noqa: F401 -- fixtures
from test_peerfill_b29 import pytestmark  # noqa: F401 -- gcc, zstd, curl, bash

PAYLOAD = 1440


def _get(port: int, lo: int, hi: int):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/", headers={HDR: TOKEN, "Range": f"bytes={lo}-{hi}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as got:
            return got.status, got.read()
    except urllib.error.HTTPError as exc:
        return exc.code, b""


def test_whole_packets_inside_one_frame_are_served_and_everything_else_is_still_refused(tmp_path, cc, cut):
    img, disk = cut
    port = C.free_port()
    srv = _serve_proc(cc, tmp_path, img, disk, ["--listen", f"127.0.0.1:{port}", "--allow", "127.0.0.1",
                                                "--until-s", "120", "--read-mibs", "100"])
    try:
        assert srv.stdout.readline().strip() == "serving"
        k = max(range(img.n - 1), key=lambda i: img.zlens[i])          # the biggest frame that has a next one
        off, zlen = img.offsets[k], img.zlens[k]
        frame = img.frame(k)
        assert zlen > 2 * PAYLOAD, f"the fixture's biggest frame ({zlen} bytes) must hold more than two packets"
        assert _get(port, off + PAYLOAD, off + 2 * PAYLOAD - 1) == (206, frame[PAYLOAD:2 * PAYLOAD]), "packet 1"
        tail = (zlen - 1) // PAYLOAD * PAYLOAD
        assert _get(port, off + tail, off + zlen - 1) == (206, frame[tail:]), "the last, short packet"
        assert _get(port, off, off + zlen - 1) == (206, frame), "the whole frame is the old answer"
        assert _get(port, off + 5, off + PAYLOAD - 1)[0] == 416, "not packet-aligned at the start"
        assert _get(port, off + PAYLOAD, off + 2 * PAYLOAD - 2)[0] == 416, "not packet-aligned at the end"
        assert _get(port, off + PAYLOAD, img.offsets[k + 1] + PAYLOAD - 1)[0] == 416, "across two frames"
    finally:
        srv.kill()
        srv.wait()
