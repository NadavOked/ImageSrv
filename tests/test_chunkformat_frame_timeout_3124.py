"""#3124 (A-DSK-29) -- a `zstd` that never answers does not hang the chunk cut for ever.

The decoder got its ceiling under A-DSK-28 (a hung `zstd -dc` blocked the background derive for good). The compressor
beside it (`chunkformat._frame`, the default of `cut`) ran with none. A compressor that does not come back within
`FRAME_TIMEOUT_S` is stopped and the cut fails with a name, `CutProblem`, not a guessed frame and not a wait for ever.
"""

from __future__ import annotations

import sys
import time

import pytest

from server.library import chunkformat as F


def test_a_compressor_that_never_comes_back_fails_the_cut_by_name(monkeypatch):
    monkeypatch.setattr(F, "FRAME_TIMEOUT_S", 0.5)
    monkeypatch.setattr(F, "frame_argv", lambda data, level: [sys.executable, "-c", "import time; time.sleep(60)"])
    started = time.monotonic()
    with pytest.raises(F.CutProblem, match=r"did not finish in 0\.5 s on a chunk of 3 bytes"):
        F._frame(b"abc", 3)
    assert time.monotonic() - started < 30, "the ceiling must stop the wait"


def test_a_compressor_that_answers_in_time_still_gives_its_frame(monkeypatch):
    monkeypatch.setattr(F, "frame_argv", lambda data, level: [sys.executable, "-c",
                        "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()[::-1])"])
    assert F._frame(b"abc", 3) == b"cba"


def test_the_ceiling_is_a_value_not_a_wait_for_ever():
    assert 0 < F.FRAME_TIMEOUT_S <= 600
