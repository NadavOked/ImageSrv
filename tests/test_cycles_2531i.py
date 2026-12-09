"""#2531, pair `rounds.room` <-> `rounds.interrupt`: `_attach_wave` lives in the leaf `room_wave`, and `interrupt` calls it from there.

`interrupt` reached `room` for two things only: `_remaining` (already in `room_state`) and `_attach_wave` (opens/adopts the next wave of a round
that continues after "rewrite"). `room` keeps importing the name back, so `room._attach_wave` is the same object.

Negative control: see the PR body -- `server/rounds/interrupt.py` and `server/rounds/room.py` back to main (`room_wave.py` is a new file, so it is kept).
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from server.rounds import room, room_wave
from test_interrupt_decisions_2528 import _two_cloners_running
from test_interrupt_question_2528 import (   # noqa: F401 -- room_server is a fixture
    BOOT_B, CLONER1, CLONER2, beat, hello, post_answer, question, room_server, round_row,
)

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


def test_interrupt_does_not_import_room_at_any_depth():
    assert not _imported("interrupt.py") & {"server.rounds.room"}, _imported("interrupt.py")
    tree = ast.parse((ROUNDS / "interrupt.py").read_text(encoding="utf-8"))
    uses = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "room"]
    assert not uses, f"interrupt still names `room` on lines {uses}"


def test_the_leaf_imports_neither_room_nor_interrupt():
    seen = _imported("room_wave.py")
    assert not seen & {"server.rounds.room", "server.rounds.interrupt", "server.rounds.direct"}, seen


def test_room_keeps_the_name_as_the_same_object_and_no_longer_defines_it():
    assert room._attach_wave is room_wave._attach_wave
    assert "def _attach_wave" not in (ROUNDS / "room.py").read_text(encoding="utf-8")


def test_an_answer_that_rewrites_continues_the_round_through_the_leaf(room_server, monkeypatch):
    """Behaviour: after the last "rewrite" answer the next wave is attached by `room_wave._attach_wave` (called once, from `interrupt`)."""
    ctx, deploy, anon = room_server["ctx"], room_server["deploy"], room_server["anon"]
    _two_cloners_running(room_server)
    assert hello(anon, CLONER1, ["S1"], BOOT_B)["session"] is None
    seen = [m["mac"] for m in question(deploy)["machines"]]
    assert hello(anon, CLONER2, ["T1"], BOOT_B)["session"] is None
    real = room_wave._attach_wave
    calls: list[str] = []
    monkeypatch.setattr(room_wave, "_attach_wave", lambda conn, store, row, total: (calls.append(row["id"]), real(conn, store, row, total))[1])
    assert post_answer(deploy, "rewrite", seen).status_code == 200
    beat(room_server)
    assert not calls, "the round continued before the second answer"
    assert post_answer(deploy, "rewrite", [CLONER2]).status_code == 200
    assert calls == [round_row(ctx)["id"]] and round_row(ctx)["wave_number"] == 2
