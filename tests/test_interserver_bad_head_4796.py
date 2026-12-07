"""#4796 -- an inter-server request line that is not UTF-8, or a `Content-Length` that is not a number, is a 400 and a log line.

`_read_http_head` decoded the request line and the headers with `.decode()` and `_small_request` did
`int(headers["content-length"])`; `_handle` caught `SSL.Error` only, so `UnicodeDecodeError` / `ValueError` ended the
connection's thread with a traceback on stderr and the client with a closed connection and no answer. Reached only after the
pinned handshake, so the risk is low; the cost was an anonymous traceback instead of one log line with the source address.

These tests run the two functions directly (a fake connection, no TLS, no OpenSSL). The same requests over a real mTLS
connection, and the thread being released, are in `tests/test_interserver_bad_head_live_4796.py`.
"""

from __future__ import annotations

import logging

import pytest

from server.interserver import api

PEER = ("10.1.2.3", 5555)


class _Recv:
    """A connection that hands out `data` and then says it is closed."""

    def __init__(self, data: bytes):
        self.data = data

    def recv(self, size: int) -> bytes:
        piece, self.data = self.data[:size], self.data[size:]
        return piece


class _Conn:
    def __init__(self):
        self.sent = b""

    def sendall(self, data: bytes) -> None:
        self.sent += data


class _Raw:
    def getpeername(self):
        return PEER


def _server() -> api.InterserverTLSServer:
    """An instance without `__init__`: `_small_request` needs only `_dispatch`, which the tests set."""
    srv = object.__new__(api.InterserverTLSServer)
    srv._dispatch = lambda peer, method, path, headers, body: b"HTTP/1.1 200 OK\r\nConnection: keep-alive\r\n\r\n{}"
    return srv


# --- the head -------------------------------------------------------------------------------------------------------

def test_a_utf8_head_is_parsed():
    """Control: what the tests below spoil still parses."""
    head = _Recv("GET /api/interserver/v1/ping HTTP/1.1\r\nHost: שרת\r\nContent-Length: 3\r\n\r\nabc".encode())
    method, path, headers, rest = api._read_http_head(head)
    assert (method, path, headers["content-length"], headers["host"], rest) == (
        "GET", "/api/interserver/v1/ping", "3", "שרת", b"abc")


@pytest.mark.parametrize("raw", [
    b"GET /\xff\xfe HTTP/1.1\r\n\r\n",                          # the request line (reproduced on origin/main, 05/12)
    b"GET / HTTP/1.1\r\nX-A: \xff\r\n\r\n",                     # a header value
    b"GET / HTTP/1.1\r\n\xfe: a\r\n\r\n",                       # a header name
])
def test_a_head_that_is_not_utf8_is_a_named_error_not_a_unicode_error(raw):
    with pytest.raises(Exception) as err:       # by name: the class itself is new, and a missing name is not a behaviour
        api._read_http_head(_Recv(raw))
    assert type(err.value).__name__ == "BadRequestHead", repr(err.value)
    assert "not UTF-8" in str(err.value)


# --- the body length ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("declared", ["abc", "-5", "1e3", "0x10", "1 2", "+5", "\u0663"])
def test_a_content_length_that_is_not_a_number_is_400_closed_and_logged_with_the_source(declared, caplog):
    conn = _Conn()
    with caplog.at_level(logging.WARNING, logger="imagesrv.interserver"):
        keep = _server()._small_request(conn, None, "POST", "/x", {"content-length": declared}, b"", raw=_Raw())
    assert keep is False
    assert conn.sent.startswith(b"HTTP/1.1 400"), conn.sent[:60]
    assert b"Connection: close" in conn.sent
    lines = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(lines) == 1 and "10.1.2.3:5555" in lines[0] and "not a number" in lines[0], lines


@pytest.mark.parametrize("declared, body", [("0", b""), ("5", b"hello"), (None, b"")])
def test_a_number_or_no_content_length_is_still_dispatched(declared, body):
    """Control: the check refuses what is not a number and nothing else (a missing header is 0, as before)."""
    conn = _Conn()
    headers = {} if declared is None else {"content-length": declared}
    keep = _server()._small_request(conn, None, "POST", "/x", headers, body, raw=_Raw())
    assert conn.sent.startswith(b"HTTP/1.1 200"), conn.sent[:60]
    assert keep is True
