"""#2531, pair `rounds.interrupt` <-> `rounds.interrupt_ask`: the channel question no longer imports `interrupt`.

`interrupt_ask` needed four small things from `interrupt` (`_name`, `_what_he`, `_left_he`, `SETTING`) and `interrupt.answer` (for `carry_out`).
The texts and the setting name moved to the leaf `interrupt_text` (`interrupt` re-exports the same objects); `carry_out` moved to `interrupt`,
which already imports `interrupt_ask` for `sync`/`answered`/`unanswered`. One arrow is left: `interrupt` -> `interrupt_ask`.

Negative control: see the PR body -- `server/rounds/interrupt.py`, `interrupt_ask.py` and `server/brain/ask_api.py` back to main
(`interrupt_text.py` is a new file, so it is kept; the tests that read `interrupt_ask` and call `interrupt.carry_out` fail on main).
"""
from __future__ import annotations

import ast
from pathlib import Path

from server.rounds import interrupt, interrupt_ask, interrupt_text

ROUNDS = Path(__file__).resolve().parent.parent / "server" / "rounds"


def _imported(name: str) -> set[str]:
    seen: set[str] = set()
    for node in ast.walk(ast.parse((ROUNDS / name).read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            seen.add(node.module)
            seen.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            seen.update(a.name for a in node.names)
    return seen


def test_interrupt_ask_does_not_import_interrupt_at_any_depth():
    seen = _imported("interrupt_ask.py")
    assert not seen & {"server.rounds.interrupt"}, seen
    uses = [n.lineno for n in ast.walk(ast.parse((ROUNDS / "interrupt_ask.py").read_text(encoding="utf-8")))
            if isinstance(n, ast.Name) and n.id == "interrupt"]
    assert not uses, f"interrupt_ask still names `interrupt` on lines {uses}"


def test_the_leaf_imports_nothing_from_rounds():
    assert not {m for m in _imported("interrupt_text.py") if m.startswith("server.rounds")}, _imported("interrupt_text.py")


def test_interrupt_keeps_every_moved_name_as_the_same_object():
    for name in ("SETTING", "_name", "_what_he", "_left_he"):
        assert getattr(interrupt, name) is getattr(interrupt_text, name), name
    assert interrupt.SETTING == "interrupt_ask_minutes"
    assert interrupt_text._what_he([{"name": "A"}]) == "המשכפל A כבה או אותחל באמצע הסבב"
    assert interrupt_text._left_he(1) == "דיסק אחד לא הושלם." and interrupt_text._left_he(3) == "3 דיסקים לא הושלמו."


def test_carry_out_lives_in_interrupt_and_ignores_an_answer_that_is_not_ready():
    assert not hasattr(interrupt_ask, "carry_out")
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE room_rounds (id TEXT)")
    assert interrupt.carry_out(conn, {"round_id": "nope", "state": "answered", "entity": {"key": "m"}}) == 0   # no such round
