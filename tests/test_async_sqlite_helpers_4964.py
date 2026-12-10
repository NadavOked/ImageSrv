"""#4964: the #2750 scan, one hop further -- a sync helper that touches the database, called from `async def`.

`tests/test_async_sqlite_scan_2750.py` flags an `async def` only when `conn` appears in its own body. A handler that
calls a local helper which does the sqlite work (`_contact(node, error)` -> `record_contact(ctx.conn, ...)`, #4963) runs
that work on the event loop just the same, and the scan did not see it.

This scan: in each module, a sync `def` (at any nesting) that mentions `conn` is a "toucher", and so is a sync `def`
that calls a toucher by name (to a fixed point, so two or more hops count). An `async def` that calls a toucher by name
outside `run_in_threadpool(...)` and outside a nested sync function or lambda is a hit. Same-name helpers in one module
are taken together (any of them touching `conn` makes the name a toucher) -- over-reporting, never under-reporting.

A handler the #2750 scan already flags is left to that file and its `EXEMPT`: one list per handler, so the two lists
cannot disagree after a #2750 slice. When a slice clears `conn` from such a handler's own body but leaves a helper on
the loop, it shows up here.

`EXEMPT` is what this scan found on `main` on 09/12 (each read by hand: the helper does reach `ctx.conn`). They are
#2750 work -- each needs `run_in_threadpool` and its own off-the-loop test -- and are listed on #2750. An entry leaves
the list the day it is fixed; `test_an_exempt_helper_caller_that_no_longer_hits_leaves_the_list` fails on a stale one.
"""

from __future__ import annotations

import ast
from pathlib import Path

from tests.test_async_sqlite_scan_2750 import ROOT, _is_conn, scan

#: "path::function" -> the helper(s) it calls on the loop. Found by #4964, to be fixed as #2750 slices.
EXEMPT = {
    "server/console/dhcp.py::configure": "load / _gates / _commit: get_setting, set_setting, journal",
    "server/console/netcfg.py::configure": "load / check / bond_of: get_setting",
    "server/console/netcfg.py::preview": "load / all_configs / check: get_setting",
    "server/interserver/api.py::pull_from_peer_route": "pull_from_peer: authenticate_parent(ctx.conn)",
    "server/interserver/api.py::pull_grants_revoke_route": "revoke_pull_grant: authenticate_parent(ctx.conn)",
    "server/interserver/api.py::pull_grants_route": "register_pull_grant: authenticate_parent, journal",
    "server/interserver/api.py::receive_image_route": "receive_image_precheck / receive_image",
    "server/library/capture.py::create_capture": "order_capture",
    "server/rounds/room.py::close_": "close_round",
}


def _touchers(tree: ast.AST) -> set[str]:
    defs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    names = {d.name for d in defs if any(_is_conn(n) for n in ast.walk(d))}
    while True:
        more = {d.name for d in defs if d.name not in names
                and any(isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in names
                        for c in ast.walk(d))}
        if not more:
            return names
        names |= more


def helper_scan(root: Path = ROOT / "server") -> set[str]:
    hits = set()
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        touchers = _touchers(tree)
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.AsyncFunctionDef):
                continue
            skip = set()
            for node in ast.walk(fn):
                if isinstance(node, ast.Call):
                    f = node.func
                    if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")) == "run_in_threadpool":
                        skip.update(id(sub) for sub in ast.walk(node))
                if isinstance(node, (ast.FunctionDef, ast.Lambda)):
                    skip.update(id(sub) for sub in ast.walk(node))
            if any(isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in touchers
                   and id(c) not in skip for c in ast.walk(fn)):
                hits.add(f"{path.relative_to(root.parent).as_posix()}::{fn.name}")
    return hits


def _new_hits() -> set[str]:
    return helper_scan() - scan()


def test_no_async_handler_calls_a_sqlite_helper_on_the_loop_unless_declared():
    new = _new_hits() - set(EXEMPT)
    assert not new, f"async def calls a helper that uses the database, on the event loop: {sorted(new)}"


def test_an_exempt_helper_caller_that_no_longer_hits_leaves_the_list():
    stale = set(EXEMPT) - _new_hits()
    assert not stale, f"fixed or gone, remove from EXEMPT: {sorted(stale)}"


_SAMPLE = '''
from starlette.concurrency import run_in_threadpool

def register(ctx):
    def _contact(node):
        record_contact(ctx.conn, node)
        return {}

    def _two_hops(node):
        return _contact(node)

    def _pure(node):
        return {"id": node}

    async def on_loop(node):
        return _contact(node)

    async def two_hops_on_loop(node):
        return _two_hops(node)

    async def in_threadpool(node):
        return await run_in_threadpool(_contact, node)

    async def in_threadpool_call(node):
        return await run_in_threadpool(lambda: _contact(node))

    async def pure_only(node):
        return _pure(node)
'''


def test_a_helper_that_touches_conn_is_seen_one_and_two_hops_away(tmp_path):
    (tmp_path / "server").mkdir()
    (tmp_path / "server" / "mod.py").write_text(_SAMPLE, encoding="utf-8")
    assert helper_scan(tmp_path / "server") == {"server/mod.py::on_loop", "server/mod.py::two_hops_on_loop"}


def test_the_direct_scan_alone_misses_the_helper(tmp_path):
    # The gap #4964 is about: the #2750 scan reads only the handler's own body.
    (tmp_path / "server").mkdir()
    (tmp_path / "server" / "mod.py").write_text(_SAMPLE, encoding="utf-8")
    assert scan(tmp_path / "server") == set()
