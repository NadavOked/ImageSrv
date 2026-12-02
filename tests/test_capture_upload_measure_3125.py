"""#3125 (A-DSK-19): the log line of a received partition file says its bytes, seconds and rate.

Touch map: the capture upload (write, sha256, fdatasync, fsync) was judged by "it arrived"; how many bytes and for
how long -- the one number that tells a slow server disk from a slow machine -- was nowhere. What cannot be read is
`?`, never 0 (principle 5).
"""

from __future__ import annotations

import logging

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from server.library import capture  # noqa: E402
from server.core.tasks import TOKEN_HEADER  # noqa: E402

from test_capture import PART_B, make_task, setup_build_machine, task_token  # noqa: E402


def test_the_received_line_carries_bytes_seconds_and_rate(server, caplog):
    mac = setup_build_machine(server)
    tid = make_task(server, mac).json()["id"]
    with caplog.at_level(logging.INFO, logger="imagesrv.capture"):
        r = server["anon"].put(f"/api/v1/capture/{tid}/files/p3.windows.pcl.zst", content=PART_B,
                               headers={TOKEN_HEADER: task_token(server, tid)})
    assert r.status_code == 200, r.text
    line = next(m for m in caplog.messages if m.startswith(f"capture {tid}: received p3.windows.pcl.zst"))
    assert f"({len(PART_B)} bytes in " in line and " s, " in line and line.endswith(" MB/s)"), line


def test_measure_says_question_mark_for_what_it_could_not_read(tmp_path):
    f = tmp_path / "part"
    f.write_bytes(b"x" * 2_000_000)
    assert capture.upload_measure(2.0, f) == " (2000000 bytes in 2.0 s, 1.0 MB/s)"
    assert capture.upload_measure(0.0, f) == " (2000000 bytes in 0.0 s, ? MB/s)"      # a clock that did not move: no rate
    assert capture.upload_measure(1.0, tmp_path / "gone") == " (? bytes in 1.0 s, ? MB/s)"   # cancelled away: not 0 bytes
