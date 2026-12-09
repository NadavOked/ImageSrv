"""#3126 -- what the 08/12 recount found still unmeasured in the network table: A-NET-23, A-NET-32, C-NET-14.

* **A-NET-23**: `touch sender priority: lowered=true` says what `background_cmd` BUILT. `priority.read_back` asks the kernel what it
  APPLIED to the running sender (`getpriority`, `ioprio_get`) and writes `touch sender priority applied: ... match=true|false|unknown`.
  It is run on a real child here (`sh` under the real `nice`/`ionice`), not on a stub: the value is the kernel's.
* **A-NET-32**: the health page's HTTP self-probes write how long they took and what they answered (the declared size for the
  boot-asset probe), also when they did not answer (`failed=<kind>`). Run against a real local HTTP server.
* **C-NET-14**: a run of the udhcpc hook says how long it took and how many things failed -- when something failed, the address
  was changed, or it took a second or more. A renew of an address that is already ours stays silent.

**Negative control:** `server/system/priority.py`, `server/rounds/chunklog.py`, `server/system/health.py` and `tools/build_initramfs.sh`
go back to the base: no line, and the tests fail on the missing line / value, not on an import.
"""

from __future__ import annotations

import http.server
import logging
import re
import shutil
import socket
import sys
import threading

import pytest

pytest.importorskip("fastapi")

from native import requires_native                         # noqa: E402
from test_agent import BASH                                # noqa: E402
from server.rounds import chunklog                         # noqa: E402
from server.system import health, priority                 # noqa: E402

TOUCH = "imagesrv.touch"


@pytest.fixture()
def seen(caplog):
    with caplog.at_level(logging.INFO, logger=TOUCH):
        yield caplog


def lines(caplog, name: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == TOUCH and r.getMessage().startswith(f"touch {name}:")]


def one(caplog, name: str) -> str:
    got = lines(caplog, name)
    assert len(got) == 1, f"expected exactly one 'touch {name}:' line, got {got}"
    return got[0]


# --- A-NET-23 -------------------------------------------------------------------------------------------------------------

linux_with_tools = pytest.mark.skipif(
    not (sys.platform.startswith("linux") and shutil.which("nice") and shutil.which("ionice")),
    reason="the read-back is the Linux kernel's, under the real nice/ionice")


def _run_sender(tmp_path, monkeypatch):
    monkeypatch.setattr(chunklog, "LOG_DIR", tmp_path)
    cmd = ["sh", "-c", "sleep 30", "stand-in-sender", "--file", str(tmp_path / "img" / "p1.esp.pcl.zst")]
    proc = chunklog.run_process(cmd)
    proc.kill()
    proc.wait(timeout=10)


@linux_with_tools
def test_the_sender_the_kernel_runs_is_read_back_as_lowered(tmp_path, monkeypatch, seen):
    _run_sender(tmp_path, monkeypatch)
    line = one(seen, "sender priority applied")
    assert re.search(r"ms=\d+ ", line), line
    assert "nice=10 ionice=2/7 settled=true match=true" in line, line


@linux_with_tools
def test_a_sender_that_runs_at_normal_priority_is_read_back_as_a_mismatch_not_as_lowered(tmp_path, monkeypatch, seen):
    """nice/ionice missing: `background_cmd` runs the plain command (and warns). The read-back must not call that lowered."""
    monkeypatch.setattr(priority.shutil, "which", lambda name, *a, **k: None)
    _run_sender(tmp_path, monkeypatch)
    line = one(seen, "sender priority applied")
    assert "match=false" in line and "ionice=2/7" not in line, line


def _gone(which, pid):
    raise ProcessLookupError(3, "No such process")


def test_a_priority_that_could_not_be_read_is_unknown_never_true(seen):
    priority.read_back(999999999, "chunkcast", comm=lambda pid: "chunkcast", getpriority=_gone,
                       syscall=lambda *a: -1, machine="x86_64")
    line = one(seen, "sender priority applied")
    assert "nice=unknown ionice=unknown settled=true match=unknown" in line, line


def test_a_process_still_in_the_nice_exec_chain_is_not_settled(seen):
    priority.read_back(4242, "chunkcast", wait_s=0.05, comm=lambda pid: "ionice",
                       getpriority=lambda which, pid: 10, syscall=lambda *a: (2 << 13) | 7, machine="x86_64")
    line = one(seen, "sender priority applied")
    assert "settled=false match=unknown" in line and "nice=10 ionice=2/7" in line, line


# --- A-NET-32 -------------------------------------------------------------------------------------------------------------


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/missing"):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", "12")
        self.end_headers()
        self.wfile.write(b"x" * 12)

    def log_message(self, *args):
        pass


@pytest.fixture()
def http_base():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _closed_port_url() -> str:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"http://127.0.0.1:{port}/boot/menu"


def test_a_probe_that_answered_says_how_long_and_what(http_base, seen):
    assert health._http_probe(http_base + "/boot/menu?mac=00:00:00:00:00:00") == 200
    line = one(seen, "http probe")
    assert re.search(r"ms=\d+ url=http://127\.0\.0\.1:\d+/boot/menu status=200$", line), line   # the query (a MAC) is not in the line


def test_a_probe_that_answered_with_an_error_code_says_the_code(http_base, seen):
    assert health._http_probe(http_base + "/missing") == 404
    assert re.search(r"ms=\d+ url=\S+/missing status=404$", one(seen, "http probe"))


def test_a_probe_that_did_not_answer_says_so_and_is_still_none(seen):
    assert health._http_probe(_closed_port_url()) is None
    line = one(seen, "http probe")
    assert re.search(r"ms=\d+ url=\S+/boot/menu failed=URLError$", line), line


def test_a_size_probe_says_the_declared_bytes(http_base, seen):
    assert health._http_size(http_base + "/boot/initrd.img") == (200, 12)
    line = one(seen, "http size")
    assert re.search(r"ms=\d+ url=\S+/boot/initrd\.img status=200 declared=12$", line), line


def test_a_size_probe_with_an_error_code_declares_unknown_not_zero(http_base, seen):
    assert health._http_size(http_base + "/missing") == (404, None)
    assert "status=404 declared=unknown" in one(seen, "http size")


def test_a_size_probe_that_did_not_answer_says_so(seen):
    assert health._http_size(_closed_port_url()) == (None, None)
    assert re.search(r"failed=URLError$", one(seen, "http size"))


# --- C-NET-14 -------------------------------------------------------------------------------------------------------------

pytestmark_hook = requires_native(("bash", BASH))


def _cnet():
    import test_dhcp_hook_log_cnet14 as module
    return module


@pytestmark_hook
def test_a_hook_run_with_a_failure_says_how_long_and_how_many_failed(tmp_path):
    cnet = _cnet()
    (tmp_path / "run").mkdir()
    proc, _calls, log = cnet.run_hook(tmp_path, "renew", current="10.44.0.77", fail={"ifconfig": (1, "SIOCSIFADDR: Cannot assign")})
    assert proc.returncode == 0, proc.stderr
    assert re.search(r"dhcp renew eth0: done: ms=\d+ failed=1$", log, re.M), log


@pytestmark_hook
def test_two_failures_are_counted_as_two(tmp_path):
    cnet = _cnet()
    (tmp_path / "run").mkdir()
    proc, _calls, log = cnet.run_hook(tmp_path, "bound", fail={"flush": (2, "busy"), "ifconfig": (1, "boom")})
    assert proc.returncode == 0, proc.stderr
    assert re.search(r"done: ms=\d+ failed=2$", log, re.M), log


@pytestmark_hook
def test_a_clock_that_cannot_be_read_is_unknown_never_zero(tmp_path, monkeypatch):
    cnet = _cnet()
    real = cnet._hook
    monkeypatch.setattr(cnet, "_hook", lambda resolv: real(resolv).replace("/proc/uptime", "/proc/no-such-uptime"))
    (tmp_path / "run").mkdir()
    proc, _calls, log = cnet.run_hook(tmp_path, "bound", fail={"ifconfig": (1, "boom")})
    assert proc.returncode == 0, proc.stderr
    assert "done: ms=unknown failed=1" in log, log


@pytestmark_hook
def test_a_hook_that_took_a_second_says_so_even_without_a_failure(tmp_path, monkeypatch):
    """a renew of our own address changes nothing and fails nothing -- but a hook that stood for a second is the thing to see."""
    cnet = _cnet()
    real = cnet._hook
    monkeypatch.setattr(cnet, "_hook", lambda resolv: real(resolv).replace("_gw=${router:-}", "sleep 1.2; _gw=${router:-}"))
    (tmp_path / "run").mkdir()
    proc, _calls, log = cnet.run_hook(tmp_path, "renew", current="10.44.0.161", default_route=True)
    assert proc.returncode == 0, proc.stderr
    assert re.search(r"done: ms=1\d{3} failed=0$", log, re.M), log


@pytestmark_hook
def test_a_quiet_renew_of_our_own_address_stays_silent(tmp_path):
    cnet = _cnet()
    (tmp_path / "run").mkdir()
    proc, _calls, log = cnet.run_hook(tmp_path, "renew", current="10.44.0.161", default_route=True)
    assert proc.returncode == 0, proc.stderr
    assert log == "", log
