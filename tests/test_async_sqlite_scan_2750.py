"""#2750: no `async def` handler touches the database on the event loop.

An `async def` route runs on the one event loop. A sqlite call in it -- `ctx.conn` / `conn` used directly -- blocks
every other request until it ends (up to `busy_timeout`, 5 s, when the file is locked). The fix is
`await run_in_threadpool(fn, conn, ...)`: the connection is then only an argument of the call.

This test IS the scan (`ast`): every `async def` in `server/` that mentions `conn`, `connection` or `.conn` outside the
arguments of a `run_in_threadpool(...)` call, and outside a nested sync function or lambda, is a hit. A hit must be fixed
or be in `EXEMPT` below. `EXEMPT` holds what #2750 read by hand and found harmless (a hit of the heuristic that is not a blocker),
each with its reason; an entry leaves the list the day its handler is fixed or gone --
`test_an_exempt_handler_that_no_longer_hits_leaves_the_list` fails on a stale entry, so the list can only shrink.

**Negative control:** see the PR body.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: A call to one of these runs its arguments off the loop: the pool of `run_in_threadpool` (and its shielded form
#: `server.offloop.off_loop`) or a plain `asyncio.to_thread`.
OFF_THE_LOOP = ("run_in_threadpool", "off_loop", "to_thread")

#: "path::function" -> the scan finds `conn` on the loop there, and #2750 has not judged it yet.
EXEMPT = {
    # Read by hand (#2750, 10/12): `rt.conn` is the argument of `email_alerts.Watcher(...)`, whose `__init__` only stores it.
    # The sqlite of the watcher runs in its own thread (`email-alerts`), never on the loop.
    "server/app_clocks.py::lifespan": "verified: Watcher.__init__ stores the connection; its work is its own thread",
}


def _is_conn(node: ast.AST) -> bool:
    return ((isinstance(node, ast.Name) and node.id in ("conn", "connection"))
            or (isinstance(node, ast.Attribute) and node.attr == "conn"))


def scan(root: Path = ROOT / "server") -> set[str]:
    hits = set()
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.AsyncFunctionDef):
                continue
            off_loop = set()
            for call in ast.walk(fn):
                if isinstance(call, ast.Call):
                    f = call.func
                    if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")) in OFF_THE_LOOP:
                        off_loop.update(id(sub) for sub in ast.walk(call))
            nested = set()
            for inner in ast.walk(fn):
                if isinstance(inner, (ast.FunctionDef, ast.Lambda)):
                    nested.update(id(sub) for sub in ast.walk(inner))
            if any(_is_conn(n) and id(n) not in off_loop and id(n) not in nested for n in ast.walk(fn)):
                hits.add(f"{path.relative_to(ROOT).as_posix()}::{fn.name}")
    return hits


def test_no_async_handler_uses_sqlite_on_the_loop_unless_declared():
    new = scan() - set(EXEMPT)
    assert not new, f"async def with the database on the event loop (use run_in_threadpool): {sorted(new)}"


def test_an_exempt_handler_that_no_longer_hits_leaves_the_list():
    stale = set(EXEMPT) - scan()
    assert not stale, f"fixed or gone, remove from EXEMPT: {sorted(stale)}"


def test_the_handlers_of_the_first_two_slices_are_off_the_loop():
    hits = scan()
    for name in ("create_group", "reorder_groups", "rename_group", "edit_node", "set_disabled"):
        assert f"server/console/storage.py::{name}" not in hits, name
    for name in ("edit_image", "mark_system_partition", "delete_image", "reorder_folders", "rename_folder", "add_folder"):
        assert f"server/console/library.py::{name}" not in hits, name
    for name in ("add_user", "edit_user", "put_slot_name", "put_slot_map"):
        assert f"server/console/api.py::{name}" not in hits, name


def test_the_handlers_of_the_third_slice_are_off_the_loop():
    hits = scan()
    assert "server/console/api.py::login" not in hits and "server/console/login.py::finish_login" not in hits
    assert "server/console/dhcp.py::add_interface" not in hits and "server/console/dhcp.py::describe" not in hits


def test_the_handlers_of_the_storage_slice_are_off_the_loop():
    hits = scan()
    for name in ("enroll", "node_console_write", "remote_power"):
        assert f"server/console/storage.py::{name}" not in hits, name


def test_every_exempt_entry_was_read_by_hand():
    assert all(reason.startswith("verified:") for reason in EXEMPT.values()), EXEMPT
