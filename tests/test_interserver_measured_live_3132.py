"""#3132 (A-NET-25) -- an inbound mTLS connection says, when it closes, a size and a time.

On close it logs how long the connection lived, how long the handshake took and how many requests it carried;
a handshake that never finished says "unfinished", not "0.000s".
The pure half (A-SYS-14) is `tests/test_interserver_measured_3132.py`. The connection test is the live shape of `tests/test_interserver_bad_head_live_4796.py` (real TLS on loopback).
"""

from __future__ import annotations

import logging
import re

import pytest

from server.interserver import auth as interserver_auth

pytest.importorskip("OpenSSL", reason="pyOpenSSL is needed for the inter-server mTLS (#740)")
from test_interserver_bad_head_live_4796 import _wait_threads, _handler_threads  # noqa: E402
from test_interserver_tls import _client, primary_certs, secondary  # noqa: E402,F401

live = pytest.mark.skipif(
    not interserver_auth.can_export_keying_material(),
    reason="no tls-exporter (pyOpenSSL) -- the live channel cannot be built")


@live
def test_a_closed_connection_says_its_lifetime_its_handshake_and_its_requests(secondary, primary_certs, caplog):
    base = _handler_threads()
    with caplog.at_level(logging.INFO, logger="imagesrv.interserver"):
        code = interserver_auth.open_pairing_window(secondary["conn"])
        with _client(secondary, primary_certs) as client:
            token = client.pair(code=code, primary_id="primary-measured")["token"]
            assert client.ping(token)["ok"] is True
        assert _wait_threads(base) == base
    lines = [r.getMessage() for r in caplog.records if "closed after" in r.getMessage()]
    assert lines, [r.getMessage() for r in caplog.records]
    m = re.search(r"closed after \d+\.\d\ds \(handshake (\d+\.\d{3})s, (\d+) requests\)", lines[-1])
    assert m, lines[-1]
    assert int(m.group(2)) >= 2, lines[-1]
