"""#5168 (child #5399) -- `agent/uevent.c`: the whole-disk uevent listener of the cloner (#1971).

`test_disk_uevent_1971.py` has the three whole-disk actions, three kinds of event that must not count, the record cut without its last NUL
(also under AddressSanitizer), the cloner's loop that wakes on the file, and -- with sudo only -- one real kernel event. What is asserted
here is what those leave open:

* each of the three conditions (`SUBSYSTEM=block`, `DEVTYPE=disk`, an action) is needed by itself, whatever their order and whatever else
  the record holds; a near miss of each string is not the string; an empty record, empty strings between NULs, and nothing at all;
* the file is truncated and written whole (`1\\n`), and a file that cannot be written is rc 1 -- an event that matched is not reported as
  one that did not;
* the two buffers: `--parse` reads at most 4095 bytes of stdin, the listener at most 8191 of a datagram -- a key that ends exactly at the
  limit is seen, one byte further it is not;
* the arguments: anything but `FILE` alone (or `--parse FILE`) is the usage line and rc 2;
* the listener loop itself, with NO root: in a user+network namespace (`unshare -Urn`) the process holds CAP_NET_ADMIN over a namespace of its
  own, so a test can put a uevent on the netlink group the way the kernel does. Seen there: a matching event touches the file, an event that
  does not match does not, a datagram cut at the buffer is cut, a full socket buffer (ENOBUFS: the listener stopped while the datagrams
  pile up) is reported on stderr, touches the file anyway and the listener goes on, and a file that cannot be written is reported on stderr
  and the listener goes on too. Where the kernel does not allow it the tests say so by name and skip -- the sudo test of #1971 stays.

Mutation check (#5360 method, #5168 child #5399): 47 curated one-line mutants of `uevent.c`, each compiled and run alone against this file;
39 are caught and 8 stay alive, each also alive against `test_disk_uevent_1971.py` (its real-kernel test, which needs sudo and a loop device,
was left out of that run). Written down here, not tested around:

* equivalent: `strnlen(s, n - p + 1)` (the byte at `n` is the NUL the listener put there), `p <= n` in the record loop (the last pass reads an
  empty string), `fprintf(...) >= 0` for `> 0` (it returns 2), `SOCK_CLOEXEC` (the listener never execs), `.nl_pid = 0` for `getpid()` (the
  kernel picks one), and `disk_event(b, n + 1)` (the same NUL again);
* unreachable from a test: `EINTR` (no signal handler is installed, so no signal interrupts `recv`), and the `recv` error that ends the loop
  (rc 1), which needs a socket that breaks under the process; a failed `socket()` or `bind()` (rc 1 and `perror`) needs a kernel that
  refuses the netlink socket.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from native import requires_native

REPO = Path(__file__).resolve().parent.parent
SOURCE = REPO / "agent" / "uevent.c"
GCC = shutil.which("gcc") or shutil.which("cc")

pytestmark = requires_native(("gcc", GCC), posix=True, why="uevent.c is built with gcc on Linux")


def _ns_ok() -> bool:
    if sys.platform == "win32" or not shutil.which("unshare"):
        return False
    probe = ("import socket; s = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM, 15); s.bind((0, 0)); "
             "s.sendto(b'x\\0', (0, 1))")
    got = subprocess.run(["unshare", "-Urn", sys.executable, "-c", probe], capture_output=True, stdin=subprocess.DEVNULL, timeout=20)
    return got.returncode == 0


needs_ns = requires_native(("unshare -Urn with a netlink uevent send", _ns_ok()), posix=True)


@pytest.fixture(scope="module")
def listener(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("uev") / "imagesrv-uevent"
    build = subprocess.run([GCC, "-O2", "-D_FORTIFY_SOURCE=2", "-Wall", "-Wextra", "-Werror", "-o", str(out), str(SOURCE)], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr
    return out


def parse(listener: Path, mark: Path, record: bytes):
    mark.unlink(missing_ok=True)
    return subprocess.run([str(listener), "--parse", str(mark)], input=record, capture_output=True, timeout=20)


GOOD = [b"add@/devices/x/block/sda", b"ACTION=add", b"SUBSYSTEM=block", b"DEVTYPE=disk"]


def rec(*parts: bytes) -> bytes:
    return b"\0".join(parts) + b"\0"


# --- the record ----------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("drop", [1, 2, 3], ids=["no-action", "no-subsystem", "no-devtype"])
def test_each_of_the_three_conditions_is_needed_by_itself(listener, tmp_path, drop):
    mark = tmp_path / "m"
    parts = [p for i, p in enumerate(GOOD) if i != drop]
    got = parse(listener, mark, rec(*parts))
    assert got.returncode == 2 and not mark.exists()


@pytest.mark.parametrize("order", [(0, 1, 2, 3), (3, 2, 1, 0), (2, 3, 1, 0), (1, 3, 2, 0)])
def test_the_order_of_the_strings_in_the_record_does_not_matter(listener, tmp_path, order):
    mark = tmp_path / "m"
    assert parse(listener, mark, rec(*[GOOD[i] for i in order])).returncode == 0 and mark.read_text() == "1\n"


@pytest.mark.parametrize("near", [
    b"SUBSYSTEM=blocks", b"SUBSYSTEM=bloc", b"SUBSYSTEM=Block", b"SUBSYSTEM=", b"XSUBSYSTEM=block", b"SUBSYSTEM=block ",
    b"DEVTYPE=disks", b"DEVTYPE=dis", b"DEVTYPE=Disk", b"DEVTYPE=", b"XDEVTYPE=disk", b"DEVTYPE=disk ",
    b"ACTION=added", b"ACTION=ad", b"ACTION=", b"ACTION=Add", b"XACTION=add", b"ACTION=bind", b"ACTION=move", b"ACTION=online",
])
def test_a_near_miss_of_a_string_is_not_the_string(listener, tmp_path, near):
    key = near.split(b"=")[0].lstrip(b"X")
    parts = [p for p in GOOD if not p.startswith(key)] + [near]
    mark = tmp_path / "m"
    assert parse(listener, mark, rec(*parts)).returncode == 2 and not mark.exists()


def test_the_three_actions_are_all_that_count_and_any_one_of_them_is_enough(listener, tmp_path):
    mark = tmp_path / "m"
    for action in (b"add", b"remove", b"change"):
        got = parse(listener, mark, rec(b"x", b"ACTION=" + action, b"SUBSYSTEM=block", b"DEVTYPE=disk"))
        assert got.returncode == 0, action
    for action in (b"bind", b"unbind", b"offline", b"move"):
        got = parse(listener, mark, rec(b"x", b"ACTION=" + action, b"SUBSYSTEM=block", b"DEVTYPE=disk"))
        assert got.returncode == 2, action


def test_an_action_among_other_actions_still_counts(listener, tmp_path):
    mark = tmp_path / "m"
    assert parse(listener, mark, rec(b"x", b"ACTION=bind", b"ACTION=remove", b"SUBSYSTEM=block", b"DEVTYPE=disk")).returncode == 0


def test_empty_strings_between_the_nuls_do_not_end_the_record(listener, tmp_path):
    mark = tmp_path / "m"
    assert parse(listener, mark, b"\0\0ACTION=add\0\0\0SUBSYSTEM=block\0\0DEVTYPE=disk\0\0").returncode == 0


def test_an_empty_record_and_a_record_of_nuls_match_nothing(listener, tmp_path):
    mark = tmp_path / "m"
    for body in (b"", b"\0", b"\0" * 50, b"x"):
        got = parse(listener, mark, body)
        assert got.returncode == 2 and not mark.exists(), body


def test_the_strings_are_whole_not_a_part_of_a_longer_one(listener, tmp_path):
    mark = tmp_path / "m"
    got = parse(listener, mark, rec(b"x", b"ACTION=add", b"SUBSYSTEM=block", b"DEVTYPE=disk_extra", b"ID_BUS=DEVTYPE=disk"))
    assert got.returncode == 2 and not mark.exists()


# --- the file -------------------------------------------------------------------------------------------------------------------------------


def test_the_file_is_written_whole_over_whatever_was_in_it(listener, tmp_path):
    mark = tmp_path / "m"
    mark.write_text("x" * 100)
    got = subprocess.run([str(listener), "--parse", str(mark)], input=rec(*GOOD), capture_output=True, timeout=20)
    assert got.returncode == 0 and mark.read_bytes() == b"1\n"


def test_a_file_that_cannot_be_written_is_rc_1_for_an_event_that_matched(listener, tmp_path):
    got = subprocess.run([str(listener), "--parse", str(tmp_path / "no-dir" / "m")], input=rec(*GOOD), capture_output=True, timeout=20)
    assert got.returncode == 1


def test_a_write_that_fails_at_the_flush_is_rc_1_too(listener):
    """`/dev/full` opens, takes the buffered write, and refuses it at `fclose`: the event is not reported as delivered."""
    got = subprocess.run([str(listener), "--parse", "/dev/full"], input=rec(*GOOD), capture_output=True, timeout=20)
    assert got.returncode == 1


def test_an_event_that_does_not_match_never_touches_the_file_even_an_unwritable_one(listener, tmp_path):
    got = subprocess.run([str(listener), "--parse", str(tmp_path / "no-dir" / "m")], input=rec(b"x", b"ACTION=add"), capture_output=True,
                         timeout=20)
    assert got.returncode == 2


# --- the buffers ----------------------------------------------------------------------------------------------------------------------------


def padded(total: int) -> bytes:
    """A matching record of exactly `total` bytes whose last string, `DEVTYPE=disk`, has no NUL and ends at the last byte."""
    head, tail = b"ACTION=add\0SUBSYSTEM=block\0", b"DEVTYPE=disk"
    pad = total - len(head) - len(tail) - 1
    assert pad > 0
    return head + b"X" * pad + b"\0" + tail


def test_parse_reads_4095_bytes_of_stdin_and_not_one_more(listener, tmp_path):
    mark = tmp_path / "m"
    assert parse(listener, mark, padded(4095)).returncode == 0
    assert parse(listener, mark, padded(4096)).returncode == 2 and not mark.exists()
    assert parse(listener, mark, padded(9000)).returncode == 2


def test_a_key_past_the_buffer_is_not_seen_even_when_the_front_of_the_record_is_all_there(listener, tmp_path):
    mark = tmp_path / "m"
    body = rec(b"ACTION=add", b"SUBSYSTEM=block") + b"Y" * 5000 + b"\0DEVTYPE=disk\0"
    assert parse(listener, mark, body).returncode == 2


# --- the arguments --------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("args", [[], ["a", "b"], ["a", "b", "c"], ["--parse"] + ["x"] * 2, ["--other", "x"]], ids=["none", "two", "three", "four", "other"])
def test_anything_but_a_file_alone_is_the_usage_line_and_rc_2(listener, args):
    got = subprocess.run([str(listener), *args], input=b"", capture_output=True, timeout=20)
    assert got.returncode == 2 and got.stderr == b"usage: imagesrv-uevent FILE\n", (args, got.stderr)


# --- the listener, in a namespace of its own ------------------------------------------------------------------------------------------------

HELPER = textwrap.dedent(r'''
    import json, os, signal, socket, subprocess, sys, time
    lst, work = sys.argv[1], sys.argv[2]
    mark, err = os.path.join(work, "mark"), os.path.join(work, "err")
    DISK = b"change@/devices/x/block/sda\0ACTION=change\0SUBSYSTEM=block\0DEVTYPE=disk\0"
    PART = b"add@/devices/x/block/sda/sda1\0ACTION=add\0SUBSYSTEM=block\0DEVTYPE=partition\0"
    out = {}
    tx = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM, 15)
    tx.bind((0, 0))

    def start(path):
        e = open(err, "ab")
        p = subprocess.Popen([lst, path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=e)
        time.sleep(0.4)
        return p

    def seen(path, wait=2.0):
        end = time.time() + wait
        while time.time() < end:
            if os.path.exists(path):
                time.sleep(0.05)
                return True
            time.sleep(0.02)
        return False

    def quiet(path):
        time.sleep(0.5)
        return os.path.exists(path)

    def errtext():
        return open(err, "rb").read().decode(errors="replace")

    p = start(mark)
    # the end of a datagram is the end of the record: what an earlier, longer datagram left in the buffer is not part of this one
    tx.sendto(DISK, (0, 1))
    seen(mark)
    os.unlink(mark)
    tx.sendto(DISK[:-2], (0, 1))                       # `...DEVTYPE=dis` -- the earlier datagram left `k\0` right behind it
    out["stale_tail_touches"] = quiet(mark)
    tx.sendto(PART, (0, 1))
    out["partition_touches"] = quiet(mark)
    tx.sendto(DISK, (0, 1))
    out["disk_touches"] = seen(mark)
    out["disk_content"] = open(mark).read() if os.path.exists(mark) else None

    os.unlink(mark)
    pad = DISK[: DISK.index(b"ACTION")]
    base = pad + b"ACTION=add\0SUBSYSTEM=block\0"
    def sized(total):
        tail = b"DEVTYPE=disk"
        return base + b"X" * (total - len(base) - len(tail) - 1) + b"\0" + tail
    tx.sendto(sized(8191), (0, 1))
    out["at_the_limit"] = seen(mark)
    if os.path.exists(mark):
        os.unlink(mark)
    tx.sendto(sized(8192), (0, 1))
    out["one_past_the_limit"] = quiet(mark)

    # a full socket buffer: stop the listener, let datagrams pile up past its receive buffer, let it go
    if os.path.exists(mark):
        os.unlink(mark)
    open(err, "wb").close()
    os.kill(p.pid, signal.SIGSTOP)
    time.sleep(0.2)
    for _ in range(1500):
        try:
            tx.sendto(PART + b"P" * 900 + b"\0", (0, 1))
        except OSError:
            break
    os.kill(p.pid, signal.SIGCONT)
    out["dropped_touches"] = seen(mark, 4.0)
    out["dropped_said"] = "events were dropped" in errtext()
    out["alive_after_drop"] = p.poll() is None
    if os.path.exists(mark):
        os.unlink(mark)
    time.sleep(0.5)
    tx.sendto(DISK, (0, 1))
    out["works_after_drop"] = seen(mark, 3.0)
    p.kill(); p.wait()

    # a file that cannot be written: said on stderr, and the listener goes on
    open(err, "wb").close()
    bad = os.path.join(work, "no-dir", "mark")
    p = start(bad)
    tx.sendto(DISK, (0, 1))
    time.sleep(0.6)
    out["bad_notify_said"] = "uevent notify" in errtext()
    out["bad_alive"] = p.poll() is None
    p.kill(); p.wait()
    print(json.dumps(out))
''')


@pytest.fixture(scope="module")
def ns_run(listener, tmp_path_factory):
    work = tmp_path_factory.mktemp("ns")
    helper = work / "helper.py"
    helper.write_text(HELPER, encoding="utf-8")
    got = subprocess.run(["unshare", "-Urn", sys.executable, str(helper), str(listener), str(work)], capture_output=True, text=True,
                         timeout=120, stdin=subprocess.DEVNULL)
    assert got.returncode == 0, (got.stdout[-500:], got.stderr[-800:])
    return json.loads(got.stdout.strip().splitlines()[-1])


@needs_ns
def test_a_whole_disk_event_on_the_netlink_group_touches_the_file_and_a_partition_event_does_not(ns_run):
    assert ns_run["partition_touches"] is False
    assert ns_run["disk_touches"] is True and ns_run["disk_content"] == "1\n"


@needs_ns
def test_the_bytes_an_earlier_datagram_left_behind_are_not_read_as_part_of_this_one(ns_run):
    assert ns_run["stale_tail_touches"] is False


@needs_ns
def test_a_datagram_is_read_to_8191_bytes_and_not_one_more(ns_run):
    assert ns_run["at_the_limit"] is True
    assert ns_run["one_past_the_limit"] is False


@needs_ns
def test_a_full_socket_buffer_is_reported_touches_the_file_and_the_listener_goes_on(ns_run):
    assert ns_run["dropped_said"] is True
    assert ns_run["dropped_touches"] is True
    assert ns_run["alive_after_drop"] is True and ns_run["works_after_drop"] is True


@needs_ns
def test_a_file_that_cannot_be_written_is_reported_and_the_listener_goes_on(ns_run):
    assert ns_run["bad_notify_said"] is True and ns_run["bad_alive"] is True
