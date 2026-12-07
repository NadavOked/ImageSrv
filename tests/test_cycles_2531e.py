"""#2531 מקבץ A, פרוסה 3 -- `fail_wave` ש-`direct` קורא מ-`room` נקרא מ-leaf משלו (`room_fail`).

פרוסה 1 (`test_cycles_2531c.py`) והפרוסה השנייה (`test_cycles_2531d.py`) הורידו את הסמלים הטהורים. `fail_wave` כותב (`update_one` /
`writing` של `server.db`), ולכן אינו יכול לשבת ב-`room_state`, שהחוזה שלו אוסר כתיבה וטעינת `server.db`. כאן הוא מודול של עצמו, ו-`room`
מייבא אותו בחזרה (אותו אובייקט). נשאר ב-`direct` -> `room`: `_validate_target_slots` בלבד.

Negative control: see the PR body -- `server/rounds/direct.py` and `server/rounds/room.py` back to main (`room_fail.py` is a new file, so it is
kept and the test of the leaf itself still runs; the two tests that read `direct` and `room` fail on main).
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from server import db
from server.rounds import direct, room, room_fail

ROUNDS = Path(__file__).resolve().parent.parent / "server" / "rounds"


def _imports(name: str) -> set[str]:
    seen: set[str] = set()
    for node in ast.walk(ast.parse((ROUNDS / name).read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            seen.add(node.module)
            seen.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            seen.update(a.name for a in node.names)
    return seen


def test_direct_fails_a_wave_through_the_leaf_not_through_room():
    tree = ast.parse((ROUNDS / "direct.py").read_text(encoding="utf-8"))
    via_room = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                and n.value.id == "room" and n.attr == "fail_wave"]
    via_leaf = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                and n.value.id == "room_fail" and n.attr == "fail_wave"]
    assert not via_room, f"direct still reaches fail_wave through room, lines {via_room}"
    assert len(via_leaf) == 2, via_leaf


def test_the_leaf_imports_neither_room_nor_direct():
    seen = _imports("room_fail.py")
    assert not seen & {"server.rounds.room", "server.rounds.direct", "server.rounds"}, seen


def test_room_keeps_the_old_name_as_the_same_object():
    assert room.fail_wave is room_fail.fail_wave
    assert "def fail_wave" not in (ROUNDS / "room.py").read_text(encoding="utf-8")


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "rounds.db")
    for rid, wave, state in (("room_a", "ses_a", "active"), ("room_b", "ses_b", "active"), ("room_c", "ses_c", "closed")):
        c.execute("INSERT INTO room_rounds (id, image_id, target_drives, state, wave_session_id, opened_by, created_at)"
                  " VALUES (?, 'img', 2, ?, ?, 'noc', ?)", (rid, state, wave, db.now_iso()))
    c.commit()
    return c


def _row(conn, rid):
    return conn.execute("SELECT state, failed_reason, closed_at FROM room_rounds WHERE id = ?", (rid,)).fetchone()


def test_the_moved_function_fails_the_active_round_of_the_wave_and_only_it(conn):
    assert room_fail.fail_wave(conn, "ses_a", "המשדר נפל") is True
    a, b = _row(conn, "room_a"), _row(conn, "room_b")
    assert (a["state"], a["failed_reason"]) == ("failed", "המשדר נפל") and a["closed_at"]
    assert b["state"] == "active" and b["failed_reason"] is None


def test_a_wave_with_no_active_round_changes_nothing_and_says_so(conn):
    assert room_fail.fail_wave(conn, "ses_c", "x") is False          # a closed round is not reopened as failed
    assert room_fail.fail_wave(conn, "ses_nowhere", "x") is False
    assert _row(conn, "room_c")["state"] == "closed"


def test_commit_false_writes_inside_the_callers_transaction(conn):
    conn.execute("BEGIN")
    assert room_fail.fail_wave(conn, "ses_b", "בתוך טרנזאקציה", commit=False) is True
    conn.rollback()
    assert _row(conn, "room_b")["state"] == "active"                  # nothing was committed by the function itself
    conn.execute("BEGIN")
    assert room.fail_wave(conn, "ses_b", "שוב", commit=False) is True
    conn.commit()
    assert _row(conn, "room_b")["state"] == "failed"


def test_direct_still_imports_only_the_slot_check_from_room():
    """What is left of the cycle: `direct` -> `room` for `_validate_target_slots`, and nothing else (the next slice)."""
    tree = ast.parse((ROUNDS / "direct.py").read_text(encoding="utf-8"))
    left = sorted({n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                   and n.value.id == "room"})
    assert left == ["_validate_target_slots"], left
    assert direct.room is room
