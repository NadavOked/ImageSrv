"""#2531 מקבץ A, פרוסה 1 -- שלושה סמלים של `room` ש-`direct` צריך יורדים ל-leaf (`room_state`).

`direct` מייבא את `room` ברמת המודול, ו-`room` מייבא את `direct` בתוך פונקציות: מעגל. השבירה המלאה מוציאה את שבעת הסמלים
ש-`direct` לוקח מ-`room`; כאן יוצאים הטהורים שבהם. הטסט נועל את הגבול: `direct` אינו נוגע בהם דרך `room`, ו-`room_state`
אינו מייבא את `room` ולא את `direct`.
"""
from __future__ import annotations

import ast
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent / "server" / "rounds"
MOVED = ("CLONERS_GROUP", "_room_label", "library_packages")


def _tree(name: str) -> ast.AST:
    return ast.parse((SERVER / name).read_text(encoding="utf-8"))


def test_direct_reads_the_moved_symbols_from_the_leaf_not_from_room():
    via_room = sorted(n.attr for n in ast.walk(_tree("direct.py"))
                      if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                      and n.value.id == "room" and n.attr in MOVED)
    assert not via_room, f"direct still reaches {via_room} through room"


def test_the_leaf_imports_neither_room_nor_direct():
    seen: set[str] = set()
    for node in ast.walk(_tree("room_state.py")):
        if isinstance(node, ast.ImportFrom) and node.module:
            seen.add(node.module)
            seen.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            seen.update(a.name for a in node.names)
    assert not seen & {"server.rounds.room", "server.rounds.direct", "server.rounds"}, seen


def test_the_leaf_value_of_the_cloners_group_is_the_registrys():
    # room_state cannot import registry (it pulls server.db, test_room_state_2594), so it holds the value; this is the tie
    from server.agent import registry
    from server.rounds import room_state
    assert room_state.CLONERS_GROUP == registry.CLONERS_GROUP


def test_room_keeps_the_old_names_as_the_same_objects():
    from server.rounds import room, room_state
    for name in MOVED:
        assert getattr(room, name) is getattr(room_state, name), name
    assert room_state.CLONERS_GROUP == "grp_CLONERS"
    assert room_state.library_packages(type("C", (), {"drivers": None})()) == []
