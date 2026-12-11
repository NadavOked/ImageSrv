"""#2531, pair `console.auth` <-> `console.presence`: the grace and revoke-by-hash live in the leaf `session_grace`.

`presence.revoke_one` (the admin's sessions screen) called `auth.revoke_hash`, and `auth.read_session` calls `presence` (idle, touch):
`presence` imported `auth` inside the function. `revoke_hash` also drops the grace entry (`_grace`), so both moved to `session_grace`;
`auth` keeps the names (`in_grace`, `supersede`, `revoke_hash`, `GRACE_SECONDS`) and hands the leaf its own clock (`auth.time`).

Not covered here, on purpose: `console.auth` <-> `console.session_renewal` (needs an interface change; see the PR body).

Negative control: see the PR body -- `server/console/presence.py` and `server/console/auth.py` back to main (the leaf is a new file, so it is kept).
"""
from __future__ import annotations

import ast
import time
from pathlib import Path

from server.console import auth, session_grace
from server.db import connect

CONSOLE = Path(__file__).resolve().parent.parent / "server" / "console"


def _imported(name: str) -> set[str]:
    seen: set[str] = set()
    for node in ast.walk(ast.parse((CONSOLE / name).read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            seen.add(node.module)
            seen.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            seen.update(a.name for a in node.names)
    return seen


def test_presence_does_not_import_auth_at_any_depth():
    assert not _imported("presence.py") & {"server.console.auth"}, _imported("presence.py")


def test_the_leaf_imports_neither_auth_nor_presence():
    assert not _imported("session_grace.py") & {"server.console.auth", "server.console.presence"}, _imported("session_grace.py")


def test_auth_keeps_the_grace_names_and_hands_the_leaf_its_clock(tmp_path, monkeypatch):
    conn = connect(tmp_path / "grace.db")
    monkeypatch.setattr(session_grace, "_grace", {})
    assert auth.GRACE_SECONDS == session_grace.GRACE_SECONDS == 60
    auth.supersede(conn, "tok")
    assert auth.in_grace("tok") is True
    now = time.time()
    monkeypatch.setattr(auth, "time", type("T", (), {"time": staticmethod(lambda: now + 61)}))
    assert auth.in_grace("tok") is False      # the leaf follows `auth.time`, not its own clock


def test_revoking_by_hash_from_the_sessions_screen_drops_the_grace_and_refuses_the_cookie(tmp_path, monkeypatch):
    conn = connect(tmp_path / "revoke.db")
    monkeypatch.setattr(session_grace, "_grace", {})
    session_grace.open_grace(auth._token_hash("old"), time.time())
    assert auth.in_grace("old")
    session_grace.revoke_hash(conn, auth._token_hash("old"), time.time() + 3600)
    assert not auth.in_grace("old")
    assert conn.execute("SELECT COUNT(*) FROM revoked_tokens WHERE token_hash = ?", (auth._token_hash("old"),)).fetchone()[0] == 1
