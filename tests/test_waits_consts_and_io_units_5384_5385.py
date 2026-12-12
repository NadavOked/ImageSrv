"""#5384 and #5385: two small things in `server/learn/`, one test each.

#5384: `waits.py` defined `_HELD` and `_FREED` twice, with the same values, once above `round_waits` and once above `wave_hold`.
The later one overwrote the earlier at import, so a change to the first copy did nothing (found while mutating it in #5361: the
mutant survived, shadowed). They are defined once now.

#5385: `server_io._numbers` (the details of the `server_disk_slow` / `server_disk_undecided` journal lines) put the unit outside
the "not measured" wrapper, so a missing value read `read=לא נמדדMB/s`. The unit belongs to the value: with no value there is
none.
"""

import ast
from pathlib import Path

from server.learn import server_io, waits

NOT_MEASURED = "לא נמדד"


def _module_level_assignments(path: str, name: str) -> int:
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    return sum(isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)
               for n in tree.body)


def test_the_held_and_freed_event_names_are_defined_once():
    for name in ("_HELD", "_FREED"):
        assert _module_level_assignments(waits.__file__, name) == 1, name
    # the one definition is the full pair of each: the old and the current event names
    assert set(waits._HELD) == {"send_held_smart", "send_held_prompt"}
    assert set(waits._FREED) == {"send_hold_released", "send_prompt_released"}


def _result(**over) -> dict:
    return {"read_mbps": 412.34, "write_mbps": 0.0, "util": 0.5, "await_ms": 3.25, "device": "sda", **over}


def test_a_missing_value_has_no_unit_stuck_to_it():
    line = server_io._numbers(_result(read_mbps=None, write_mbps=None, util=None, await_ms=None, library_wait=None))
    for unit in ("MB/s", "ms", "%"):
        assert NOT_MEASURED + unit not in line, line
    assert line.count(NOT_MEASURED) == 5, line
    assert "device=sda" in line


def test_a_measured_value_keeps_its_unit():
    line = server_io._numbers(_result(library_wait=0.25))
    assert line == "read=412.3MB/s write=0.0MB/s util=50% await=3.2ms device=sda libwait=25%", line
