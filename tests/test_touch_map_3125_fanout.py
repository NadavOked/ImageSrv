"""#3125 (B-DSK-57) -- ``fanout`` says how long the fsync of a regular-file target took, ok or failed.

A FIFO target is not fsynced (EINVAL, skipped) -- so a FIFO says nothing here. A regular file is: the line
``fanout: <path> fsync ok in <n> ms`` is in stderr (the agent's ``fanout.out``), and a target whose fsync fails
is still failed by name (``fail_target``) -- the measurement does not change what fanout decides.
"""

from __future__ import annotations

import os
import re

from native import requires_native
from test_fanout import fanout, run_fanout  # noqa: F401  (fanout is a fixture)

needs_fanout = requires_native("gcc", posix=True, why="fanout צריך gcc")


@needs_fanout
def test_a_regular_file_target_says_how_long_its_fsync_took(fanout, tmp_path):
    target = tmp_path / "sdz" / "feed"
    target.parent.mkdir()
    target.write_bytes(b"")
    data = os.urandom(2 * 1024 * 1024)
    code, report, err = run_fanout(fanout, [target], data)
    assert code == 0 and report == {"sdz": "ok"}, (code, report, err)
    assert re.search(rf"fanout: {re.escape(str(target))} fsync ok in \d+ ms", err), err
    assert target.read_bytes() == data


@needs_fanout
def test_a_fifo_target_is_not_fsynced_and_says_no_fsync(fanout, tmp_path):
    from test_fanout import make_fifo, reader
    fifo = make_fifo(tmp_path, "sda")
    sink: list = []
    thread = reader(fifo, sink)
    code, report, err = run_fanout(fanout, [fifo], b"x" * 4096)
    thread.join(timeout=30)
    assert code == 0 and report == {"sda": "ok"}
    assert " fsync " not in err, err
