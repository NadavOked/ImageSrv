"""#2531 מקבץ A, פרוסה 2 -- `_disks` ו-`active_round` ש-`direct` קורא מ-`room` נקראים מה-leaf (`room_state`).

פרוסה 1 (`test_cycles_2531c.py`) הורידה שלושה סמלים טהורים. כאן שני הנוספים שכבר יושבים ב-`room_state` ו-`room` רק ייבא אותם
בחזרה: `direct` קרא אותם כ-`room._disks` / `room.active_round`, כלומר דרך `room`, ולכן עדיין נשען עליו בלי צורך. נשארו ב-`room`
ש-`direct` צריך: `_validate_target_slots` ו-`fail_wave` (פרוסה הבאה).
"""
from __future__ import annotations

import ast
import sqlite3
from pathlib import Path

from server.rounds import direct, room, room_state

DIRECT = Path(__file__).resolve().parent.parent / "server" / "rounds" / "direct.py"
MOVED = ("_disks", "active_round")


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE machines (mac TEXT, suffix TEXT)")
    conn.execute("CREATE TABLE net_devices (mac TEXT, disks_json TEXT)")
    return conn


def test_direct_reads_the_disk_inventory_through_the_leaf(monkeypatch):
    # target_floor decides the floor of a direct send from the reported drawers; the leaf is where they are read
    calls = []

    def fake(conn, mac):
        calls.append(mac)
        return [{"port": 2, "size_bytes": 256_000_000_000, "serial": "S"}]

    monkeypatch.setattr(room_state, "_disks", fake)
    floor = direct.target_floor(_conn(), [{"mac": "aa:bb", "ports": [2]}])
    assert calls == ["aa:bb"]
    assert floor["target_bytes"] == 256_000_000_000


def test_direct_reads_the_reported_build_devs_through_the_leaf(monkeypatch):
    monkeypatch.setattr(room_state, "_disks", lambda conn, mac: [{"dev": "sda"}, {"dev": 7}, "x"])
    assert direct._reported_devs(_conn(), "aa:bb") == {"sda"}


def test_direct_names_neither_moved_symbol_through_room():
    via_room = sorted(n.attr for n in ast.walk(ast.parse(DIRECT.read_text(encoding="utf-8")))
                      if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                      and n.value.id == "room" and n.attr in MOVED)
    assert not via_room, f"direct still reaches {via_room} through room"


def test_room_keeps_the_old_names_as_the_same_objects():
    for name in MOVED:
        assert getattr(room, name) is getattr(room_state, name), name


def test_the_real_inventory_read_is_unchanged():
    conn = _conn()
    conn.execute("INSERT INTO net_devices VALUES ('aa:bb', '[{\"port\": 1}]')")
    assert direct._reported_devs(conn, "aa:bb") == set()
    assert direct.target_floor(conn, [{"mac": "aa:bb", "ports": [1]}]) == {
        "target_bytes": None, "target_name": "דיסק 1 במחשב aa:bb"}
