"""#4691 -- `chunkformat.chunk_problem` tells "the chunk is damaged" from "the check did not run".

A frame the decompressor refuses (exit > 0) is positive evidence: a reason string. A decompressor
that could not start, or was killed, judged nothing: `Underived` reaches the caller, and a good
chunk is never reported as damaged (principle 5).
"""

from __future__ import annotations

import sys

import pytest

import chunk_image as C
import pcl_image as P
from server.agent import readbackhash as RB
from server.library import chunkformat as F

PY = RB.PyXxh64
TOTAL, USED = 1030, list(range(0, 1000)) + list(range(1003, 1027)) + [1029]       # two chunks, the last short


def _chunk0():
    blob, text = C.build(P.image(TOTAL, USED, 4096), False)
    index = F.parse_index(text)
    offset, zbytes, _ = index.rows[0]
    return index, blob[offset:offset + zbytes]


def test_the_good_chunk_still_passes_with_a_working_decompressor():
    index, frame = _chunk0()
    assert F.chunk_problem(index, 0, frame, cmd=C.STORED_DC, new=PY) is None


def test_a_decompressor_that_could_not_start_is_not_a_damaged_chunk():
    index, frame = _chunk0()
    with pytest.raises(RB.Underived) as caught:
        F.chunk_problem(index, 0, frame, cmd=("no-such-zstd-4691",), new=PY)
    assert not isinstance(caught.value, RB.BadImage)


def test_a_decompressor_that_was_killed_is_not_a_damaged_chunk():
    index, frame = _chunk0()
    killed = (sys.executable, "-c", "import os, signal; os.kill(os.getpid(), signal.SIGTERM)")
    with pytest.raises(RB.Underived) as caught:
        F.chunk_problem(index, 0, frame, cmd=killed, new=PY)
    assert not isinstance(caught.value, RB.BadImage)
