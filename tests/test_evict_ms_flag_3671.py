"""#3671: the drawer-eviction ceiling is the brain's (Nadav 23/11), so the C programs take it as a flag.

`fanout --evict-ms N` and `chunkcast ... --evict-ms N` beat the env var (`FANOUT_STALL_EVICT_MS` /
`CHUNKCAST_WRITE_STALL_MS`), which stays as the carrier for tests and for an older server. No flag = today's
behaviour. Not covered here: a chunkcast drawer actually evicted by the flag (needs a slow disk: needs:metal).
"""

from __future__ import annotations

import os
import threading

import pytest

import chunkcast_rig as C
from native import requires_native
from test_fanout import hung_reader, make_fifo, reader, run_fanout

needs_native = requires_native("gcc", "zstd", posix=True, why="real fanout and chunkcast")


@pytest.fixture(scope="module")
def cc(tmp_path_factory):
    root = tmp_path_factory.mktemp("evict-bin")
    return C.build_binaries(root)


@needs_native
def test_fanout_evict_ms_flag_evicts_a_hung_drawer_and_beats_the_env(cc, tmp_path):
    """The env says 10 minutes; the flag says half a second. The hung drive is failed by the flag, loudly,
    and the healthy sibling finishes. Without the flag (the old code) fanout waits out the env and the test
    times out; the old binary would also reject the unknown argument."""
    data = os.urandom(4 * 1024 * 1024)
    good = []
    fifos = [make_fifo(tmp_path, "sda"), make_fifo(tmp_path, "sdb")]
    release = threading.Event()
    good_thread = reader(fifos[0], good)
    hung_thread = hung_reader(fifos[1], release)
    try:
        code, report, err = run_fanout(cc / "fanout", fifos, data, buffer=str(1024 * 1024),
                                       env={"FANOUT_STALL_EVICT_MS": "600000"}, timeout=20,
                                       flags=("--evict-ms", "500"))
    finally:
        release.set()
        good_thread.join(timeout=30)
        hung_thread.join(timeout=30)
    assert code == 1, (report, err)
    assert report["sda"] == "ok", report
    assert report["sdb"] == "failed stalled with no write progress", report
    assert b"".join(good) == data


@needs_native
@pytest.mark.parametrize("value", ["0", "-5", "abc", "86400001", ""])
def test_fanout_evict_ms_rejects_a_bad_value_in_its_own_name(cc, tmp_path, value):
    fifo = make_fifo(tmp_path, "sda")
    code, _report, err = run_fanout(cc / "fanout", [fifo], b"x", buffer=str(1024 * 1024), timeout=10,
                                    flags=("--evict-ms", value))
    assert code == 2, err
    assert "--evict-ms" in err, err


@needs_native
def test_chunkcast_accepts_evict_ms_and_rejects_a_bad_value(cc, tmp_path):
    img = C.build(tmp_path / "img", cc / "fanout", kind="raw", chunks=1, noisy=())
    ok = C.send(cc, img, f"127.0.0.1:{C.free_port()}", C.new_session(), tag=tmp_path / "ok",
                extra=("--evict-ms", "90000"))
    assert ok.wait() == 0, ok.log()
    assert "bad option" not in ok.log()
    for bad_value in ("0", "86400001"):
        bad = C.send(cc, img, f"127.0.0.1:{C.free_port()}", C.new_session(), tag=tmp_path / f"bad{bad_value}",
                     extra=("--evict-ms", bad_value))
        assert bad.wait() != 0, bad.log()
        assert f"bad option '--evict-ms {bad_value}'" in bad.log(), bad.log()
