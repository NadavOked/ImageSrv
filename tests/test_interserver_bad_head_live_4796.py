"""#4796 -- over a real mTLS connection: a request line that is not UTF-8 and a `Content-Length: abc` get 400, the connection
is closed and its thread released, and the server logs one line with the source address.

The same shape as `tests/test_interserver_2488_2489.py` (real TLS on loopback). The pure version of the two checks, which
runs without pyOpenSSL, is `tests/test_interserver_bad_head_4796.py`. What is not measured here: what a client other than
this one sees (a close or a reset), which the Issue lists as not verified.
"""

from __future__ import annotations

import logging
import threading
import time

import pytest

pytest.importorskip("OpenSSL", reason="pyOpenSSL is needed for the inter-server mTLS (#740)")

from server.interserver import api as interserver_api, auth as interserver_auth, storage_client
from test_interserver_tls import _Ctx, _client, primary_certs, secondary  # noqa: F401

live = pytest.mark.skipif(
    not interserver_auth.can_export_keying_material(),
    reason="no tls-exporter (pyOpenSSL) -- the live channel cannot be built")


def _handler_threads() -> int:
    return sum(1 for t in threading.enumerate() if t.name == interserver_api.HANDLER_THREAD_NAME)


def _wait_threads(at_most: int, seconds: float = 3.0) -> int:
    deadline = time.monotonic() + seconds
    while _handler_threads() > at_most and time.monotonic() < deadline:
        time.sleep(0.05)
    return _handler_threads()


def _closed_by_the_server(conn) -> bool:
    from OpenSSL import SSL
    try:
        return conn.recv(1) == b""
    except storage_client.InterserverTimeout:
        return False
    except (SSL.ZeroReturnError, SSL.SysCallError, ConnectionError):
        return True


def _answer_to(secondary, primary_certs, raw: bytes, caplog) -> tuple[int, bool, list[str]]:
    base = _handler_threads()
    with caplog.at_level(logging.WARNING, logger="imagesrv.interserver"):
        with _client(secondary, primary_certs) as client:
            conn = client._conn
            conn.limit(5.0, total=True, waiting_for="400")
            conn.sendall(raw)
            try:
                status, _headers, _rest = storage_client._read_http_headers(conn)
            except storage_client.InterserverTimeout:
                pytest.fail("the secondary gave no answer in 5s")
            closed = _closed_by_the_server(conn)
        released = _wait_threads(base) == base
    assert released, "the connection's thread was not released"
    return status, closed, [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]


@live
def test_a_request_line_that_is_not_utf8_gets_400_and_a_log_line_with_the_source(secondary, primary_certs, caplog):
    status, closed, lines = _answer_to(secondary, primary_certs, b"GET /\xff\xfe HTTP/1.1\r\n\r\n", caplog)
    assert status == 400 and closed
    assert any("127.0.0.1" in ln and "not UTF-8" in ln for ln in lines), lines


@live
def test_a_content_length_that_is_not_a_number_gets_400_and_a_log_line_with_the_source(secondary, primary_certs, caplog):
    raw = b"POST /api/interserver/v1/pair/begin HTTP/1.1\r\nContent-Type: application/json\r\nContent-Length: abc\r\n\r\n{}"
    status, closed, lines = _answer_to(secondary, primary_certs, raw, caplog)
    assert status == 400 and closed
    assert any("127.0.0.1" in ln and "not a number" in ln for ln in lines), lines


@live
def test_a_clean_request_is_still_answered(secondary, primary_certs):
    """Control: the same connection shape with a well-formed request."""
    code = interserver_auth.open_pairing_window(secondary["conn"])
    with _client(secondary, primary_certs) as client:
        token = client.pair(code=code, primary_id="primary-live")["token"]
        assert client.ping(token)["ok"] is True
