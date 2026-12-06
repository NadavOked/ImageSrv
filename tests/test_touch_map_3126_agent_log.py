"""#3126 (part of) -- A-NET-13: the agent's log upload (`POST /api/v1/agent/log`) is measured on the server.

Before: the upload was stored (a `journal` line with `lines=`) but nobody could say how long the server took to answer
it or how many bytes it carried -- a slow or failing store of the tail looked like nothing. Now one ``touch agent log
received`` line per window says the calls, how many failed, the milliseconds and the bytes.

* The bytes are those of the body that was read to the end; a refusal before that (unknown machine, over the
  ceiling) carries none and is an answer, not a failure.
* "Failed" is an exception or a log that could not be stored (`code: error`) -- not a 4xx the machine earned.
* The answer itself is unchanged.

The meter is replaced by one with ``every_s=0``, so every call writes its line and the test reads it.

Negative control: `server/agent/api.py` back to the base -- there is no `_LOG_METER` and no line.
"""

from __future__ import annotations

import gzip
import logging

import pytest

pytest.importorskip("fastapi")

from server import db  # noqa: F401  (the `server` fixture's database)
from server.agent import api, logs as agent_logs, registry
from server.core import touch

TOUCH = "imagesrv.touch"
MAC = "aa:bb:cc:dd:31:26"
NAME = "agent log received"


def _gz(text: str) -> bytes:
    return gzip.compress(text.encode("utf-8"))


def _lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == TOUCH and r.getMessage().startswith(f"touch {NAME}:")]


@pytest.fixture()
def seen(caplog, monkeypatch):
    monkeypatch.setattr(api, "_LOG_METER", touch.Meter(NAME, every_s=0), raising=False)
    with caplog.at_level(logging.INFO, logger=TOUCH):
        yield caplog


def _post(server, body: bytes, mac: str = MAC):
    return server["anon"].post(f"/api/v1/agent/log?mac={mac}&session_id=ses_3126&reason=failed", content=body,
                               headers={"Content-Type": "application/gzip"})


def test_an_upload_says_how_long_it_took_and_how_many_bytes_came_and_the_answer_is_unchanged(seen, server):
    registry.add_machine(server["ctx"].conn, MAC, "cloner-9", "grp_CLONERS", "test")
    body = _gz("[10:00:01] partition 3: ok\n" * 40)
    reply = _post(server, body)
    assert reply.status_code == 200 and reply.json()["ok"] is True, reply.text
    [line] = _lines(seen)
    assert "calls=1 failed=0" in line and f"bytes={len(body)}" in line, line


def test_a_log_that_could_not_be_stored_is_counted_failed_and_still_answered_as_before(seen, server, monkeypatch):
    registry.add_machine(server["ctx"].conn, MAC, "cloner-9", "grp_CLONERS", "test")

    def boom(*_a, **_kw):
        raise RuntimeError("disk I/O error")
    monkeypatch.setattr(agent_logs, "_store", boom)
    body = _gz("x\n")
    reply = _post(server, body)
    assert reply.status_code == 400 and reply.json()["code"] == "error", reply.text    # the answer the agent always got
    [line] = _lines(seen)
    assert "calls=1 failed=1" in line and f"bytes={len(body)}" in line, line


def test_a_refusal_is_an_answer_not_a_failure(seen, server):
    body = _gz("x\n")
    reply = _post(server, body, mac="aa:bb:cc:dd:00:01")                 # not registered: the body is read, the store refuses
    assert reply.status_code == 403 and reply.json()["code"] == "unknown_machine", reply.text
    registry.add_machine(server["ctx"].conn, MAC, "cloner-9", "grp_CLONERS", "test")
    big = b"\x1f\x8b" + b"\0" * (agent_logs.MAX_BODY + 1)
    assert _post(server, big).status_code == 413                         # over the ceiling: stopped before the end, no byte count
    unknown, too_big = _lines(seen)
    assert "calls=1 failed=0" in unknown and f"bytes={len(body)}" in unknown, unknown
    assert "calls=1 failed=0" in too_big and "bytes=" not in too_big, too_big
