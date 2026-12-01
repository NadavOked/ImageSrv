"""#2750: no `async def` handler touches the database on the event loop.

An `async def` route runs on the one event loop. A sqlite call in it -- `ctx.conn` / `conn` used directly -- blocks
every other request until it ends (up to `busy_timeout`, 5 s, when the file is locked). The fix is
`await run_in_threadpool(fn, conn, ...)`: the connection is then only an argument of the call.

This test IS the scan (`ast`): every `async def` in `server/` that mentions `conn`, `connection` or `.conn` outside the
arguments of a `run_in_threadpool(...)` call, and outside a nested sync function or lambda, is a hit. A hit must be fixed
or be in `EXEMPT` below. `EXEMPT` is the list #2750 had not looked at yet: a heuristic candidate is not a verified blocker
(some of these touch `conn` only to read a setting once), and an entry leaves the list the day its handler is fixed --
`test_an_exempt_handler_that_no_longer_hits_leaves_the_list` fails on a stale entry, so the list can only shrink.

**Negative control:** see the PR body.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: "path::function" -> the scan finds `conn` on the loop there, and #2750 has not judged it yet.
EXEMPT = {
    "server/app.py::_room_clock": "not judged yet",
    "server/app.py::_storage_heartbeat": "not judged yet",
    "server/app.py::boot_asgi": "not judged yet",
    "server/app.py::lifespan": "not judged yet",
    "server/auto_reboot.py::run": "not judged yet",
    "server/console/api.py::add_machine": "not judged yet",
    "server/console/api.py::add_user": "not judged yet",
    "server/console/api.py::change_own_password": "not judged yet",
    "server/console/api.py::close_session": "not judged yet",
    "server/console/api.py::edit_machine": "not judged yet",
    "server/console/api.py::edit_user": "not judged yet",
    "server/console/api.py::import_machines": "not judged yet",
    "server/console/api.py::login": "not judged yet",
    "server/console/api.py::open_session": "not judged yet",
    "server/console/api.py::put_slot_map": "not judged yet",
    "server/console/api.py::put_slot_name": "not judged yet",
    "server/console/api.py::write_settings": "not judged yet",
    "server/console/dhcp.py::add_interface": "not judged yet",
    "server/console/dhcp.py::describe": "not judged yet",
    "server/console/library.py::_upload_image": "not judged yet",
    "server/console/library.py::add_folder": "not judged yet",
    "server/console/library.py::delete_image": "not judged yet",
    "server/console/library.py::edit_image": "not judged yet",
    "server/console/library.py::mark_system_partition": "not judged yet",
    "server/console/library.py::rename_folder": "not judged yet",
    "server/console/library.py::reorder_folders": "not judged yet",
    "server/console/login.py::finish_login": "not judged yet",
    "server/console/monitor.py::monitor": "not judged yet",
    "server/console/monitor.py::power": "not judged yet",
    "server/console/monitor.py::refuse": "not judged yet",
    "server/console/netcfg.py::_apply": "not judged yet",
    "server/console/netcfg.py::_configure": "not judged yet",
    "server/console/netcfg.py::_save_deploy": "not judged yet",
    "server/console/netcfg.py::configure_second": "not judged yet",
    "server/console/netcfg.py::confirm": "not judged yet",
    "server/console/storage.py::enroll": "not judged yet",
    "server/console/storage.py::node_console_write": "not judged yet",
    "server/console/storage.py::refuse": "not judged yet",
    "server/console/storage.py::remote_monitor": "not judged yet",
    "server/console/storage.py::remote_power": "not judged yet",
    "server/disks/write_backup.py::put": "not judged yet",
    "server/disks/write_backup.py::put_long": "not judged yet",
    "server/interserver/api.py::pair_begin_route": "not judged yet",
    "server/interserver/api.py::pair_complete_route": "not judged yet",
    "server/rounds/room.py::cancel_drawer": "not judged yet",
    "server/rounds/room.py::open_": "not judged yet",
    "server/rounds/room.py::poweroff_missing": "not judged yet",
    "server/rounds/room.py::start_now": "not judged yet",
    "server/rounds/room.py::wake_room": "not judged yet",
    "server/rounds/room_console.py::keep_on_route": "not judged yet",
    "server/rounds/room_console.py::poweroff": "not judged yet",
    "server/vm/vmupdate_api.py::viewer": "not judged yet",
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
                    if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")) == "run_in_threadpool":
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


def test_the_five_handlers_of_the_first_slice_are_off_the_loop():
    hits = scan()
    for name in ("create_group", "reorder_groups", "rename_group", "edit_node", "set_disabled"):
        assert f"server/console/storage.py::{name}" not in hits, name
