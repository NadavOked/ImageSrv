"""#4813 -- two processes that import the simulation harness get different port blocks.

`tools/e2e/harness.py` used fixed ports (8199 agent, 8200 the silent server, 8201 console, 8202 /boot) for every process that
imported it. The public gate runs pytest-xdist: two workers whose tests start the real simulation server at the same time
collided, and one of them died on `ListenerError: http_boot: ... (uvicorn exited 1 -- probably the port is taken)` (public PR 265
part 2/8 on 3.13, PR 267 part 2/8 on 3.12, 05/12). Which test met which worker decided it, so it came and went as tests were added.

Each importing process now claims the first free block of four ports from 8199 (steps of four) under a lock that lives as long as
the process. The tests start real interpreters that import the harness, as two xdist workers do, and read the port each one chose.
Not covered: a whole simulation server on the chosen ports (tests/test_e2e_simulation_real_fault_4116.py does that), and
`SENDER_PORTBASE` (30199), which the Issue does not name and which stays fixed.
"""
from __future__ import annotations

import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHILD = (
    "import sys\n"
    f"sys.path.insert(0, {ROOT.as_posix()!r})\n"
    "from tools.e2e import harness\n"
    "print(harness.PORT, flush=True)\n"
    "sys.stdin.read()\n"                      # stays alive, holding its ports, until the parent closes stdin
)


def _start() -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", CHILD], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)


def _port_of(child: subprocess.Popen) -> int:
    line = child.stdout.readline()
    assert line, f"the child did not print its port: {child.stderr.read()[-500:]}"
    return int(line)


def _end(*children: subprocess.Popen) -> None:
    for child in children:
        child.stdin.close()
    for child in children:
        child.wait(timeout=30)
        child.stdout.close()
        child.stderr.close()


def test_two_processes_alive_together_get_blocks_that_do_not_overlap():
    first = _start()
    second = _start()
    try:
        a, b = _port_of(first), _port_of(second)
    finally:
        _end(first, second)
    assert abs(a - b) >= 4, f"two live processes chose {a} and {b}: the blocks (PORT..PORT+3) overlap"


def test_a_block_with_a_port_in_use_is_skipped():
    probe = _start()
    try:
        free = _port_of(probe)
    finally:
        _end(probe)
    squatter = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        squatter.bind(("127.0.0.1", free + 2))            # what the simulation calls the console port
        squatter.listen()
        child = _start()
        try:
            chosen = _port_of(child)
        finally:
            _end(child)
    finally:
        squatter.close()
    assert not chosen <= free + 2 <= chosen + 3, f"the child chose {chosen}..{chosen + 3}, which holds the busy port {free + 2}"


def test_the_derived_addresses_still_follow_the_port():
    """Control: BASE, the silent server, the console and /boot are PORT, PORT+1, PORT+2, PORT+3 as before."""
    from tools.e2e import harness
    assert harness.BASE == f"https://127.0.0.1:{harness.PORT}"
    assert harness.DEAD_BASE == f"http://127.0.0.1:{harness.PORT + 1}"
    assert (harness.CONSOLE_PORT, harness.BOOT_PORT) == (harness.PORT + 2, harness.PORT + 3)
    assert harness.CONSOLE_BASE == f"http://127.0.0.1:{harness.CONSOLE_PORT}"
