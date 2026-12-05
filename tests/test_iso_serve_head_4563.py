"""#4563: iPXE sends HEAD on the ISO before the GET. HEAD answers with the headers and never opens the
file; the GET still streams (with Range), and its disk reads run off the event loop."""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path

from boot import iso_serve

MAC = "aa:bb:cc:00:00:10"
ISO = "iso_0a0b0c"
RAW = bytes(range(256)) * 4096          # 1 MiB + enough to cross a Range


class _Spy:
    """Wraps the opened file: records the thread of every read and seek."""

    def __init__(self, handle, log):
        self._handle, self._log = handle, log

    def read(self, n=-1):
        self._log.append(("read", threading.get_ident()))
        return self._handle.read(n)

    def seek(self, *args):
        self._log.append(("seek", threading.get_ident()))
        return self._handle.seek(*args)

    def close(self):
        return self._handle.close()


def _drive(tmp_path, monkeypatch, method, headers=()):
    target = tmp_path / "w.iso"
    target.write_bytes(RAW)
    opened: list = []
    real_open = Path.open

    def spy_open(self, *args, **kwargs):
        handle = real_open(self, *args, **kwargs)
        if self == target:
            opened.append(self)
            return _Spy(handle, opened_log)
        return handle

    opened_log: list = []
    monkeypatch.setattr(Path, "open", spy_open)
    handler = iso_serve.make_handler(lambda mac: ISO if mac == MAC else None, lambda iso_id: target,
                                     lambda raw: raw)
    sent: list = []

    async def send(message):
        sent.append(message)

    async def send_all(send_, status, body, content_type=b"text/plain"):
        sent.append({"type": "http.response.start", "status": status, "headers": []})
        sent.append({"type": "http.response.body", "body": body})

    scope = {"type": "http", "method": method, "query_string": f"mac={MAC}".encode(),
             "headers": [(k.lower().encode(), v.encode()) for k, v in headers]}

    async def run():
        loop_thread = threading.get_ident()
        done = await handler(scope, f"/iso/{ISO}.iso", send, send_all, "http://10.0.0.1:7711")
        return done, loop_thread

    done, loop_thread = asyncio.run(run())
    assert done is True
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m["body"] for m in sent if m["type"] == "http.response.body")
    return start, dict(start["headers"]), body, opened, opened_log, loop_thread


def test_head_answers_with_the_size_and_never_opens_the_file(tmp_path, monkeypatch):
    start, headers, body, opened, log, _ = _drive(tmp_path, monkeypatch, "HEAD")
    assert start["status"] == 200
    assert headers[b"Content-Length"] == str(len(RAW)).encode()
    assert headers[b"Accept-Ranges"] == b"bytes"
    assert body == b""
    assert opened == [] and log == [], "HEAD must not read the ISO"


def test_head_with_range_answers_the_range_headers_without_reading(tmp_path, monkeypatch):
    start, headers, body, opened, log, _ = _drive(tmp_path, monkeypatch, "HEAD", [("Range", "bytes=10-19")])
    assert start["status"] == 206 and headers[b"Content-Length"] == b"10"
    assert headers[b"Content-Range"] == f"bytes 10-19/{len(RAW)}".encode()
    assert body == b"" and opened == []


def test_get_with_range_still_serves_the_bytes_and_reads_off_the_event_loop(tmp_path, monkeypatch):
    start, headers, body, opened, log, loop_thread = _drive(tmp_path, monkeypatch, "GET", [("Range", "bytes=2048-4095")])
    assert start["status"] == 206 and body == RAW[2048:4096]
    assert headers[b"Content-Range"] == f"bytes 2048-4095/{len(RAW)}".encode()
    assert log, "GET must read the file"
    assert all(thread != loop_thread for _, thread in log), "disk reads must not run on the event loop"


def test_get_without_range_serves_the_whole_file(tmp_path, monkeypatch):
    start, headers, body, *_ = _drive(tmp_path, monkeypatch, "GET")
    assert start["status"] == 200 and body == RAW
