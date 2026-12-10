"""#2531 מקבץ A, פרוסה 4 -- `_validate_target_slots` ש-`direct` קורא מ-`room` נקרא מ-leaf משלו (`room_targets`).

אחרי פרוסות 1-3 (`test_cycles_2531c/d/e.py`) נשארה ב-`direct` -> `room` קשת אחת: בדיקת בחירת דיסקי היעד. היא תלויה ב-`RoundRefusal`,
ב-`_refuse_if_changed_since_shown` וב-`_is_awake` (ה-`_fresh` והשעון), ולכן כולם עברו ל-`room_targets`; `room` מייבא אותם בחזרה
(אותו אובייקט). `direct` כבר אינו מייבא את `room` כלל.

Negative control: see the PR body -- `server/rounds/direct.py` and `server/rounds/room.py` back to main (`room_targets.py` is a new file, so it is
kept; the tests that read `direct` and `room` fail on main, and the behavioural one sees no call through the leaf).
"""
from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from server import db
from server.rounds import room, room_targets
from test_direct_server import _setup as open_direct
from test_server_room import room_server   # noqa: F401 -- room_server is a fixture

ROUNDS = Path(__file__).resolve().parent.parent / "server" / "rounds"
MOVED = ("RoundRefusal", "_refuse_if_changed_since_shown", "_validate_target_slots", "_fresh", "_is_awake")


def _tree(name: str) -> ast.Module:
    return ast.parse((ROUNDS / name).read_text(encoding="utf-8"))


def _imported(name: str) -> set[str]:
    seen: set[str] = set()
    for node in ast.walk(_tree(name)):
        if isinstance(node, ast.ImportFrom) and node.module:
            seen.add(node.module)
            seen.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            seen.update(a.name for a in node.names)
    return seen


def test_direct_does_not_import_room_at_any_depth():
    assert not _imported("direct.py") & {"server.rounds.room", "server.rounds.room.room"}, _imported("direct.py")
    uses = [n.lineno for n in ast.walk(_tree("direct.py")) if isinstance(n, ast.Name) and n.id == "room"]
    assert not uses, f"direct still names `room` on lines {uses}"


def test_the_leaf_imports_neither_room_nor_direct():
    seen = _imported("room_targets.py")
    assert not seen & {"server.rounds.room", "server.rounds.direct", "server.rounds.room.room", "server.rounds.direct.direct"}, seen


def test_direct_opens_a_round_through_the_leaf_check(room_server, monkeypatch):
    """The behaviour: a direct round's chosen drawers are validated by `room_targets`, not by `room`."""
    seen = []
    real = room_targets._validate_target_slots

    def spy(conn, raw):
        seen.append(raw)
        return real(conn, raw)

    monkeypatch.setattr(room_targets, "_validate_target_slots", spy)
    opened = open_direct(room_server)
    assert len(seen) == 1 and seen[0][0]["ports"] == [1, 2], seen
    assert opened["id"].startswith("room_")


def test_room_keeps_every_moved_name_as_the_same_object_and_no_longer_defines_it():
    source = (ROUNDS / "room.py").read_text(encoding="utf-8")
    for name in MOVED:
        assert getattr(room, name) is getattr(room_targets, name), name
        assert f"def {name}" not in source and f"class {name}" not in source, name
    assert room.AWAKE_SECONDS == room_targets.AWAKE_SECONDS == 30
    assert room._IN_ROOM == room_targets._IN_ROOM


def test_a_refusal_is_still_the_class_cloner_round_catches():
    from server.rounds import cloner_round
    assert cloner_round.RoundRefusal is room_targets.RoundRefusal
    assert issubclass(room_targets.RoundRefusal, ValueError)


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "targets.db")


def test_an_empty_or_foreign_choice_is_refused_in_the_operators_words(conn):
    with pytest.raises(room_targets.RoundRefusal, match="יש לבחור לפחות דיסק יעד אחד"):
        room_targets._validate_target_slots(conn, [])
    with pytest.raises(room_targets.RoundRefusal, match="נבחר מחשב שאינו שייך לחדר השכפול"):
        room_targets._validate_target_slots(conn, [{"mac": "aa:bb:cc:dd:ee:01", "ports": [1]}])


def test_awake_follows_the_clock_of_the_leaf(monkeypatch):
    """`_fresh` reads `datetime` where it now lives: faking the wall clock there moves "awake" (tests/test_clock_jump_1947.py does the same)."""
    now = datetime.now(timezone.utc)
    stamp = now.isoformat()
    assert room_targets._is_awake(stamp) is True
    assert room_targets._is_awake(None, "garbage", now.replace(tzinfo=None).isoformat()) is False   # unreadable / naive: not evidence

    class _Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return now + timedelta(seconds=room_targets.AWAKE_SECONDS + 5)

    monkeypatch.setattr(room_targets, "datetime", _Later)
    assert room_targets._is_awake(stamp) is False
    assert room._is_awake(stamp) is False         # the same function, so the same clock
