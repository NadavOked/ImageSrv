"""#2531, pair `disks.disk_rule` <-> `rounds.room`: `source_refusal` reads the disk inventory from the leaf (`room_state`), not through `room`.

`room` imports `disk_rule` at module level (`SMART_RED_HE`, `machine_failures`), and `disk_rule.source_refusal` imported `room` inside the
function only to call `room._disks` -- which `room` itself re-exports from `room_state` (`test_cycles_2531d.py`). Same object, one arrow fewer.

Negative control: see the PR body -- `server/disks/disk_rule.py` back to main; both tests below fail.
"""
from __future__ import annotations

import ast
import sqlite3
from pathlib import Path

from server.disks import disk_rule
from server.rounds import room, room_state

DISK_RULE = Path(__file__).resolve().parent.parent / "server" / "disks" / "disk_rule.py"


def _imported_modules() -> set[str]:
    seen: set[str] = set()
    for node in ast.walk(ast.parse(DISK_RULE.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            seen.add(node.module)
            seen.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            seen.update(a.name for a in node.names)
    return seen


def test_disk_rule_does_not_import_room_at_any_depth():
    assert not _imported_modules() & {"server.rounds.room"}, _imported_modules()


def test_source_refusal_reads_the_inventory_through_the_leaf(monkeypatch):
    """Behaviour: a disk the leaf does not report gives no refusal; one it reports is decided (not looked up on `room`)."""
    calls = []

    def fake(conn, mac):
        calls.append(mac)
        return [{"dev": "/dev/sda", "serial": "S1"}, "junk"]

    monkeypatch.setattr(room_state, "_disks", fake)
    conn = sqlite3.connect(":memory:")
    assert disk_rule.source_refusal(conn, "aa:bb", "sdb") is None      # not reported: the caller refuses, not this gate
    assert calls == ["aa:bb"]

    seen = []
    monkeypatch.setattr(disk_rule, "machine_failures", lambda c, mac, disks: seen.append(disks) or [])
    from server.brain import diskcolor
    monkeypatch.setattr(diskcolor, "decide", lambda c, disk, failures, **kw: {"source_reason_he": "סירוב"})
    assert disk_rule.source_refusal(conn, "aa:bb", "sda") == "סירוב"
    assert seen == [[{"dev": "/dev/sda", "serial": "S1"}]]            # the non-dict entry is dropped, as before


def test_room_keeps_the_name_as_the_same_object():
    assert room._disks is room_state._disks
