"""#3124 (B-NET-17): the receiver says when it could not read back the receive buffer, instead of saying 0.

`chunkcast recv` asks for `SO_RCVBUF`, reads back what the kernel gave and says it (`rcvbuf <N>` on stdout, "receive buffer N bytes
(asked M)" in its log). The `getsockopt` that reads it back was never checked: when it failed, `got` stayed at its initial 0 and
the receiver said "rcvbuf 0" -- a size, and a wrong one, for a buffer nobody read. Now it says `rcvbuf -1` and "receive buffer
not read (asked M)", as the sender's `sndbuf <asked> -1` does (B-NET-18).

The agent's report reads only `rcvbuf <digits>`, so `-1` reaches the server as `null` (not read), never as a size
(`test_chunk_loss_g7_3064.py`; the guard here is the third test).

Behavioural: the real binary, with `getsockopt(SO_RCVBUF)` made to fail by an LD_PRELOAD shim.

**Negative control:** `agent/chunkcast.c` back at the base -- the receiver says `rcvbuf 0` and "receive buffer 0 bytes", and the test fails.
"""
from __future__ import annotations

import json
import subprocess

import pytest

import chunkcast_rig as C
from native import requires_native
from test_chunk_loss_3064 import _unit
from test_chunkcast_knobs_3522 import cc, img   # noqa: F401  (fixtures)

pytestmark = requires_native("gcc", "zstd", posix=True, why="real chunkcast, and an LD_PRELOAD shim")

SHIM = r'''
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <sys/socket.h>
int getsockopt(int fd, int level, int name, void *val, socklen_t *len)
{
    int (*real)(int, int, int, void *, socklen_t *) = dlsym(RTLD_NEXT, "getsockopt");
    if (level == SOL_SOCKET && name == SO_RCVBUF) { errno = ENOPROTOOPT; return -1; }
    return real(fd, level, name, val, len);
}
'''


@pytest.fixture(scope="module")
def shim(tmp_path_factory):
    root = tmp_path_factory.mktemp("rcvbuf-shim")
    src, so = root / "shim.c", root / "shim.so"
    src.write_text(SHIM, encoding="ascii")
    built = subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", str(src), "-ldl", "-o", str(so)],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert built.returncode == 0, built.stderr
    return so


def _listening_receiver(cc, img, tmp_path, env):   # noqa: F811
    run = C.recv(cc, img, [img.blank(tmp_path / "a.disk")], f"127.0.0.1:{C.free_port()}", C.new_session(), tmp_path / "state",
                 tag=tmp_path / "recv", env=env)
    run.wait_for("rcvbuf ")
    run.process.terminate()
    run.wait()
    return run


def test_a_receiver_that_could_not_read_its_buffer_says_so_and_not_zero(cc, img, shim, tmp_path):   # noqa: F811
    run = _listening_receiver(cc, img, tmp_path, {**C.ENV, "LD_PRELOAD": str(shim)})
    assert "rcvbuf -1" in run.out.read_text().splitlines(), run.log()
    err = run.err.read_text()
    assert "receive buffer not read (asked " in err, err
    assert "receive buffer 0 bytes" not in err, err


def test_a_receiver_that_read_its_buffer_still_says_the_size(cc, img, tmp_path):   # noqa: F811
    run = _listening_receiver(cc, img, tmp_path, None)
    sized = [line for line in run.out.read_text().splitlines() if line.startswith("rcvbuf ")]
    assert len(sized) == 1 and int(sized[0].split()[1]) > 0, run.log()
    assert "receive buffer " + sized[0].split()[1] + " bytes (asked " in run.err.read_text(), run.err.read_text()


def test_the_report_reads_minus_one_as_not_read_never_as_a_size(tmp_path):
    got = dict(_unit(tmp_path, r'''
snmp 0 0; chunk_loss_mark; printf 'listening\nrcvbuf -1\n' > "$RUN_DIR/recv.out"; chunk_loss_tell "$RUN_DIR/recv.out"; show during
'''))
    assert json.loads(got["during"])["rcvbuf_bytes"] is None, got
