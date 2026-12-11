"""#5148: what `tests/test_boot_trace.py` did not pin in `boot/trace.py`.

The mutation run on `boot/trace.py` (see the PR) left three mutants alive:
the body of `/boot/step` becoming empty, the `gui` init mark vanishing from
the closed list, and the numeric bound of a mark value growing. Each test
below fails on exactly one of them.
"""

from __future__ import annotations

import asyncio

import pytest

from boot import trace
from boot.grub_menu import GrubConfig
from boot.http import create_boot_asgi

MAC = "78:ac:c0:9b:11:c2"
CONFIG = GrubConfig(server_base="http://10.44.0.10:7712")


def step_response() -> tuple[int, dict[str, str], bytes]:
    """One GET /step through the raw ASGI app: (status, headers, body)."""
    app = create_boot_asgi(
        resolve=lambda mac, ip: {"schema": 1, "known": True, "role": "cloner",
                                 "task": None, "session": None},
        config=CONFIG, record=lambda mac, step: True)
    scope = {"type": "http", "method": "GET", "path": "/step", "root_path": "",
             "query_string": f"mac={MAC}&s=entry".encode(), "headers": [],
             "client": ("10.44.0.59", 51321), "server": ("10.44.0.10", 7712)}
    seen: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        seen.append(message)

    asyncio.run(app(scope, receive, send))
    start = next(m for m in seen if m["type"] == "http.response.start")
    headers = {k.decode().lower(): v.decode() for k, v in start.get("headers", [])}
    body = b"".join(m.get("body", b"") for m in seen if m["type"] == "http.response.body")
    return start["status"], headers, body


def test_the_step_answer_has_a_body_so_grub_never_sees_content_length_zero():
    """#12: a zero-length answer is the edge GRUB's HTTP already failed on. The
    existing test compares the body with `trace.TINY_BODY` itself, so an empty
    constant passed it."""
    status, headers, body = step_response()
    assert status == 200
    assert body == b"."
    assert headers.get("content-length") in (None, "1")


def test_the_gui_init_mark_is_accepted():
    """#1709: `gui` is the moment init starts the GUI, before DHCP. The list is
    closed, so a mark that falls out of it is refused instead of logged."""
    assert "gui" in trace.INIT_MARKS
    assert trace.parse_marks("init:1.50,gui:2.25") == {"init": 1.5, "gui": 2.25}


@pytest.mark.parametrize("raw, expected", [
    ("init:1234567.123", {"init": 1234567.123}),        # the widest accepted value
    ("init:0", {"init": 0.0}),
])
def test_the_widest_mark_value_is_accepted(raw, expected):
    assert trace.parse_marks(raw) == expected


@pytest.mark.parametrize("raw", [
    "init:12345678",         # eight integer digits
    "init:1.1234",           # four decimals
    "init:1.",               # a dot with nothing after it
    "init:-1",               # no sign
])
def test_a_mark_value_outside_the_numeric_shape_is_refused(raw):
    """`/proc/uptime` seconds are at most seven digits and three decimals. A
    wider value is not an uptime, and goes to a log line."""
    assert trace.parse_marks(raw) is None
