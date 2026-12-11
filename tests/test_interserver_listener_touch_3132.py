"""#3132 (Closes) -- row A-NET-25 of the table: the inter-server TLS listener says its life in numbers when it stops.

How long it listened, how many connections it admitted and how many it refused at the cap (``touch interserver listener``).
A listener that never admitted anything says ``accepted=0``, not nothing, and a second ``stop()`` adds no second line.
Live, on loopback with the real mTLS (needs pyOpenSSL, like test_interserver_tls: it is skipped without it).
"""

from __future__ import annotations

import logging
import re

import pytest

from test_interserver_tls import _client, primary_certs, secondary  # noqa: F401

TOUCH = "imagesrv.touch"


def lines(caplog, name):
    return [r.getMessage() for r in caplog.records if r.name == TOUCH and r.getMessage().startswith(f"touch {name}:")]


@pytest.fixture()
def seen(caplog):
    with caplog.at_level(logging.INFO, logger=TOUCH):
        yield caplog


def test_a_listener_that_served_one_connection_says_so_when_it_stops(secondary, primary_certs, seen):
    with _client(secondary, primary_certs) as client:
        status, _headers, _body = client._request("GET", "/ping")      # no token: refused auth, but the connection was admitted
    assert status == 401
    secondary["server"].stop()
    (line,) = lines(seen, "interserver listener")
    assert re.fullmatch(r"touch interserver listener: ms=\d+ accepted=1 refused=0", line), line


def test_a_listener_that_served_nothing_says_zero_and_a_second_stop_adds_no_line(secondary, seen):
    secondary["server"].stop()
    secondary["server"].stop()
    (line,) = lines(seen, "interserver listener")
    assert re.fullmatch(r"touch interserver listener: ms=\d+ accepted=0 refused=0", line), line
