"""#5026 (of #3497, slice 3b): the agent sends `targets[].backlog_bytes` -- what a drawer still owes its disk.

Three layers, each run for real:

* the receiver (`chunkcast recv`, the real binary): one drive made slow with an LD_PRELOAD on `pwrite`, a fast neighbour and a
  drive that failed at open. `<state>.backlog` says "<node> <bytes>" for the two live ones only, the slow one owes more than its
  neighbour while the pass runs, and every live drawer owes nothing when the drain is done. A failed drive has no line:
  no number is "not known", never 0.
* the shell (`backlog_json`, `chunk_backlog_tick`, `chunk_backlog_end`, run by the real shell): a number that is not one -- a
  missing file, empty, text, negative, a leading zero, more than 2^40 -- is no field, and a drawer whose line vanished loses
  the number it had instead of keeping a stale one.
* the report (`build_progress`): the field is on the target, beside the others, and absent from a drawer with no number.
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest

import chunkcast_rig as C
from agentlib import agent_sources
from native import requires_native
from test_agent import BASH, posix, sh

LIB = "agent/lib/restore/chunkledger.sh"


# --- the receiver ----------------------------------------------------------------------------------------------------

SLOW_PWRITE = """
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <unistd.h>
#include <stdio.h>

ssize_t pwrite(int fd, const void *buf, size_t n, off_t off)
{
    static ssize_t (*real)(int, const void *, size_t, off_t);
    char link[64], path[4096];
    ssize_t len;
    if (!real) real = dlsym(RTLD_NEXT, "pwrite");
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    len = readlink(link, path, sizeof path - 1);
    if (len > 0 && !strncmp(path, getenv("CHUNK_TEST_SLOW"), (size_t)len) && strlen(getenv("CHUNK_TEST_SLOW")) == (size_t)len)
        usleep(400 * 1000);
    return real(fd, buf, n, off);
}
"""


def _backlog(path: Path) -> dict[str, int] | None:
    """`<state>.backlog` as {node: bytes}; None = no file yet (a rename, so never half a file)."""
    try:
        text = path.read_text()
    except FileNotFoundError:
        return None
    return {node: int(n) for node, n in (line.split(" ") for line in text.splitlines())}


@pytest.fixture(scope="module")
def cc(tmp_path_factory):
    return C.build_binaries(tmp_path_factory.mktemp("chunkcast-bin"))


@pytest.fixture(scope="module")
def slow_so(tmp_path_factory):
    root = tmp_path_factory.mktemp("slow")
    src, so = root / "slow.c", root / "slow.so"
    src.write_text(SLOW_PWRITE, encoding="ascii")
    built = subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o", str(so), str(src), "-ldl"],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert built.returncode == 0, built.stderr
    return so


@requires_native("gcc", "zstd", posix=True, why="chunkcast צריך gcc, libzstd ו-zstd")
def test_the_receiver_says_what_each_live_drive_still_owes_and_nothing_for_a_failed_one(cc, slow_so, tmp_path):
    img = C.build(tmp_path / "img", cc / "fanout", kind="raw", noisy=(), chunks=6, name="p3.msr.pcl.zst")
    fast, slow = img.blank(tmp_path / "fast.disk"), img.blank(tmp_path / "slow.disk")
    dead = img.blank(tmp_path / "dead.disk", short=1)            # too small to write: failed at open, a drive that is not alive
    session, port, state = C.new_session(), C.free_port(), tmp_path / "state"
    env = {**C.ENV, "LD_PRELOAD": str(slow_so), "CHUNK_TEST_SLOW": str(slow)}
    r = C.recv(cc, img, [fast, slow, dead], f"127.0.0.1:{port}", session, state, tag=tmp_path / "recv", env=env)
    s = C.send(cc, img, f"127.0.0.1:{port}", session, tag=tmp_path / "send")
    seen: list[dict[str, int]] = []
    while r.process.poll() is None:                              # the pass runs: the numbers are read while it does
        got = _backlog(Path(f"{state}.backlog"))
        if got is not None:
            seen.append(got)
        time.sleep(0.02)
    assert r.process.returncode == 0, r.log()
    assert s.wait(60) == 0, s.log()
    final = _backlog(Path(f"{state}.backlog"))
    assert seen, "no backlog file at all while the pass ran\n" + r.log()
    assert all(str(dead) not in got for got in seen + [final]), "a failed drive has a number: it must have none"
    assert all(set(got) == {str(fast), str(slow)} for got in seen), seen
    gap = max(got[str(slow)] - got[str(fast)] for got in seen)
    assert gap >= C.CH, f"the slow drive never owed a chunk more than its neighbour (most {gap} bytes)\n{seen}"
    assert final == {str(fast): 0, str(slow): 0}, "the drain is done: nothing is owed -- and 0 is a measurement here"


# --- the shell -----------------------------------------------------------------------------------------------------------


needs_bash = pytest.mark.skipif(BASH is None, reason="תחנת פיתוח בלבד: no bash for the agent's shell")


def _room(tmp_path: Path, **drawers: str | None) -> Path:
    """RUN_DIR with a drawer per name; the value is what its `backlog` file holds (None = no file)."""
    run = tmp_path / "run"
    for dev, text in drawers.items():
        t = run / "targets" / dev
        t.mkdir(parents=True, exist_ok=True)
        (t / "state").write_text("writing\n", newline="\n")
        if text is not None:
            (t / "backlog").write_text(text, newline="\n")
    return run


def _json(tmp_path: Path, dev: str = "sda") -> str:
    return sh(f"export RUN_DIR={posix(tmp_path / 'run')!r}; . {LIB}; backlog_json {dev}")


@needs_bash
@pytest.mark.parametrize("text, want", [("0\n", 0), ("4194304\n", 4194304), ("1099511627776\n", 1 << 40)])
def test_a_number_the_drawer_has_is_a_field(tmp_path, text, want):
    _room(tmp_path, sda=text)
    assert json.loads("{" + _json(tmp_path)[1:] + "}") == {"backlog_bytes": want}


@needs_bash
@pytest.mark.parametrize("text", ["", "\n", "abc\n", "-5\n", "12x\n", "007\n", "08\n", "1.5\n", " \n", "1099511627777\n",
                                  "99999999999999999999\n"])
def test_what_is_not_a_number_the_server_takes_is_no_field(tmp_path, text):
    _room(tmp_path, sda=text)
    assert _json(tmp_path) == "", "no information is no field -- never 0"


@needs_bash
def test_a_drawer_with_no_file_carries_no_field(tmp_path):
    _room(tmp_path, sda=None)
    assert _json(tmp_path) == ""


def _tick(tmp_path: Path, live: str | None, disks: str = "sda sdb sdc", idx: int = 3, end: bool = False) -> None:
    """One `chunk_backlog_tick` (or the end of the pass) for `disks`, the receiver's file holding `live` (None = no file)."""
    state = tmp_path / "p3.state"
    if live is not None:
        Path(f"{state}.backlog").write_text(live.replace("/dev/", posix(tmp_path / "dev") + "/"), newline="\n")
    call = (f"chunk_backlog_end {posix(state)!r} {disks}" if end
            else f"chunk_backlog_tick {idx} {posix(state)!r} {disks}")
    sh(f"export RUN_DIR={posix(tmp_path / 'run')!r} DEVROOT={posix(tmp_path / 'dev')!r} LOG_FILE=/dev/null; "
       + agent_sources("common", "restore") + f". {LIB}; {call}")


def _held(tmp_path: Path, dev: str) -> str | None:
    f = tmp_path / "run" / "targets" / dev / "backlog"
    return f.read_text().strip() if f.exists() else None


@needs_bash
def test_the_tick_copies_each_live_drawers_number_and_only_a_number(tmp_path):
    _room(tmp_path, sda=None, sdb=None, sdc=None)
    _tick(tmp_path, "/dev/sda3 4194304\n/dev/sdc3 lots\n")           # sdb: failed, no line; sdc: a line that is not a number
    assert [_held(tmp_path, d) for d in ("sda", "sdb", "sdc")] == ["4194304", None, None]


@needs_bash
def test_a_drawer_whose_line_is_gone_loses_its_number_instead_of_keeping_a_stale_one(tmp_path):
    _room(tmp_path, sda="999\n", sdb="777\n")
    _tick(tmp_path, "/dev/sdb3 0\n", "sda sdb")                      # sda failed meanwhile; sdb owes nothing -- and 0 is said
    assert [_held(tmp_path, d) for d in ("sda", "sdb")] == [None, "0"]


@needs_bash
def test_a_state_file_that_is_not_there_gives_no_numbers(tmp_path):
    _room(tmp_path, sda="999\n")
    _tick(tmp_path, None, "sda")
    assert _held(tmp_path, "sda") is None


@needs_bash
def test_the_number_follows_the_partition_node_of_nvme_names_too(tmp_path):
    _room(tmp_path, nvme0n1="1\n")
    _tick(tmp_path, "/dev/nvme0n1p3 8388608\n", "nvme0n1")
    assert _held(tmp_path, "nvme0n1") == "8388608"


@needs_bash
def test_the_end_of_the_pass_takes_the_numbers_and_the_receivers_file_away(tmp_path):
    _room(tmp_path, sda="999\n", sdb="777\n")
    live = tmp_path / "p3.state.backlog"
    live.write_text("/dev/sda3 999\n", newline="\n")
    _tick(tmp_path, None, "sda sdb", end=True)
    assert [_held(tmp_path, d) for d in ("sda", "sdb")] == [None, None] and not live.exists()


# --- the report ----------------------------------------------------------------------------------------------------------


@needs_bash
def test_the_progress_report_carries_it_on_the_drawer_that_has_one(tmp_path):
    _room(tmp_path, sda="4194304\n", sdb=None)
    run = tmp_path / "run"
    (run / "state").write_text("writing\n", newline="\n")
    out = sh(f"export RUN_DIR={posix(run)!r} LOG_FILE=/dev/null; "
             + agent_sources("common", "sysinfo", "progress", "datareport", "opsay", "failmark", "stall", "chunkledger")
             + "build_progress ses_1 aa:bb:cc:dd:ee:ff")
    by_dev = {t["dev"]: t for t in json.loads(out)["targets"]}
    assert by_dev["sda"]["backlog_bytes"] == 4194304
    assert "backlog_bytes" not in by_dev["sdb"], "a drawer with no number does not say 0"
