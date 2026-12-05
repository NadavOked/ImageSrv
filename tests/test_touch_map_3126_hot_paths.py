"""#3126 (part of) -- the network touch points of the server's busiest paths are measured.

* A-NET-09: the HTTP file body of a partition (`_CountedFile`) -- how many requests, how many bytes, and how many
  downloads were open at once, in one ``touch image file served`` line per window (a repair wave is thousands of
  Range requests: a line for each would bury the journal).
* A-NET-11 / A-NET-12: `POST /agent/hello` and `POST /agent/progress` -- how long each answer took, and how many
  ended in an exception or a 5xx. Nothing about the answer changes.

The meters are replaced by ones with `every_s=0`, so every call writes its line and the test reads it.
"""

from __future__ import annotations

import logging

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from conftest import hello_body
from server.agent import api
from server.brain.served import Served
from server.core import touch

TOUCH = "imagesrv.touch"


def lines(caplog, name: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == TOUCH and r.getMessage().startswith(f"touch {name}:")]


def one(caplog, name: str) -> str:
    got = lines(caplog, name)
    assert len(got) == 1, f"expected exactly one 'touch {name}:' line, got {got}"
    return got[0]


@pytest.fixture()
def seen(caplog):
    with caplog.at_level(logging.INFO, logger=TOUCH):
        yield caplog


def test_a_meter_that_was_given_bytes_and_open_counts_says_them_and_one_that_was_not_does_not():
    out: list[str] = []

    class Catch(logging.Handler):
        def emit(self, record):
            out.append(record.getMessage())
    handler = Catch()
    touch.log.addHandler(handler)
    touch.log.setLevel(logging.INFO)
    try:
        now = [0.0]
        plain = touch.Meter("plain", every_s=10, clock=lambda: now[0])
        rich = touch.Meter("rich", every_s=10, clock=lambda: now[0])
        plain.add(0.0)
        rich.add(0.0, nbytes=1000, open_now=2)
        rich.add(0.0, nbytes=500, open_now=5)
        rich.add(0.0, nbytes=0, open_now=3)
        now[0] = 10.0
        plain.add(0.0)
        rich.add(0.0, failed=True)               # a call that gave neither adds nothing to them
    finally:
        touch.log.removeHandler(handler)
    plain_line = next(o for o in out if o.startswith("touch plain:"))
    rich_line = next(o for o in out if o.startswith("touch rich:"))
    assert "bytes" not in plain_line and "open_max" not in plain_line, plain_line
    assert "calls=4 failed=1" in rich_line and "bytes=1500 open_max=5" in rich_line, rich_line


def _file_app(path, served):
    app = FastAPI()

    @app.get("/f")
    def get():
        return api._CountedFile(path, served=served, ip="10.0.0.5", media_type="application/octet-stream")
    return TestClient(app)


def test_a_served_file_says_how_many_bytes_went_and_how_many_downloads_were_open(seen, tmp_path, monkeypatch):
    monkeypatch.setattr(api, "_FILE_METER", touch.Meter("image file served", every_s=0), raising=False)
    path = tmp_path / "p1.pcl.zst"
    path.write_bytes(b"z" * 3000)
    served = Served()
    served.opened("10.0.0.9")                     # another machine is in the middle of its download
    reply = _file_app(path, served).get("/f")
    assert reply.status_code == 200 and len(reply.content) == 3000
    line = one(seen, "image file served")
    assert "calls=1 failed=0" in line and "bytes=3000 open_max=2" in line, line
    assert served.open_total() == 1               # ours is closed again; the other one is still open


def test_a_range_answer_counts_only_the_bytes_of_the_range(seen, tmp_path, monkeypatch):
    monkeypatch.setattr(api, "_FILE_METER", touch.Meter("image file served", every_s=0), raising=False)
    path = tmp_path / "p1.pcl.zst"
    path.write_bytes(bytes(range(256)) * 4)
    reply = _file_app(path, Served()).get("/f", headers={"range": "bytes=100-299"})
    assert reply.status_code == 206 and len(reply.content) == 200
    line = one(seen, "image file served")
    assert "bytes=200 open_max=1" in line, line


def test_a_hello_says_how_long_it_took_and_the_answer_is_unchanged(seen, server, monkeypatch):
    monkeypatch.setattr(api, "_HELLO_METER", touch.Meter("agent hello", every_s=0), raising=False)
    answer = server["anon"].post("/api/v1/agent/hello", json=hello_body("aa:bb:cc:00:31:26"))
    assert answer.status_code == 200 and answer.json().get("known") is False
    line = one(seen, "agent hello")
    assert "calls=1 failed=0" in line, line


def test_a_hello_that_ended_in_an_exception_is_counted_failed_and_still_raised(seen, server, monkeypatch):
    monkeypatch.setattr(api, "_HELLO_METER", touch.Meter("agent hello", every_s=0), raising=False)

    async def broken(*_a, **_kw):
        raise RuntimeError("boom")
    monkeypatch.setattr(api, "_read_body", broken)
    with pytest.raises(RuntimeError):
        server["anon"].post("/api/v1/agent/hello", json=hello_body("aa:bb:cc:00:31:26"))
    line = one(seen, "agent hello")
    assert "calls=1 failed=1" in line, line


def test_a_progress_report_says_how_long_it_took_and_a_refused_one_is_not_a_failure(seen, server, monkeypatch):
    monkeypatch.setattr(api, "_PROGRESS_METER", touch.Meter("agent progress", every_s=0), raising=False)
    answer = server["anon"].post("/api/v1/agent/progress", json={"mac": "aa:bb:cc:00:31:26"})
    assert answer.status_code < 500
    line = one(seen, "agent progress")
    assert "calls=1 failed=0" in line, line
    seen.clear()
    garbage = server["anon"].post("/api/v1/agent/progress", content=b"{not json",
                                  headers={"content-type": "application/json"})
    assert garbage.status_code == 400
    line = one(seen, "agent progress")
    assert "calls=1 failed=0" in line, line


def test_a_progress_report_that_ended_in_an_exception_is_counted_failed(seen, server, monkeypatch):
    monkeypatch.setattr(api, "_PROGRESS_METER", touch.Meter("agent progress", every_s=0), raising=False)

    async def broken(*_a, **_kw):
        raise RuntimeError("boom")
    monkeypatch.setattr(api, "_read_body", broken)
    with pytest.raises(RuntimeError):
        server["anon"].post("/api/v1/agent/progress", json={})
    line = one(seen, "agent progress")
    assert "calls=1 failed=1" in line, line
