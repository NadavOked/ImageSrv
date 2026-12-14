"""#3003 / #2594 (step 4) — `server/app.py` is split into modules, with no change in behaviour.

What moved, as is, and where:

| module | what |
|---|---|
| `server/runtime.py` | `ServerRuntime`, `ROOM_CLOCK_SECONDS` |
| `server/app_clocks.py` | the background clocks and `_install_room_clock` |
| `server/app_net.py` | `_grub_lock`, `_multicast_addresses`, `_rewrite_stale_firewall`, `_nic_services` |
| `server/app_http.py` | `ConsoleNoStaleCache`, `_server_version`, `_kiosk_room_wake` |
| `server/app_console.py` | `_add_console_routes` (slice 2) |
| `server/app_boot.py` | the recorders of a boot step, `_journal_uki_failed`, `STRIPPED_CMDLINE` and `_boot_asgi` (slice 3) |
| `server/app_agent.py` | `_add_agent_routes` (slice 3) |
| `server/runtime_helpers.py` | `_fail_wave_too`, `_backfill_used_bytes`, `_readback_reporter` (slice 4) |
| `server/runtime_wave.py` | `RuntimeWave`: the wave section of `create_runtime` -- the chunk engine, the brain around it and
  the closures they shared, as fields and methods (slice 5); kept on `ServerRuntime.wave` |

What stayed in `server/app.py`: `create_runtime` and the four `create_*_app` (their names are patched in
a hundred tests), and what a test patches through the module (`sweep_work_areas`). The readback reporters
and `_fail_wave_too` moved in slice 4; their `journal` is patched in `server.runtime_helpers` now
(`test_readback_report_3192`). (`create_storage_locations_router` is patched where it is looked up
now: `server.app_console`; `server_source` and `boot_identity_ok`, where `_record_verified` looks them up:
`server.app_boot`.)

**What this file pins:** every top-level name that `server/app.py` defined before the split is still
importable from `server.app` and is the same object as in its new module (so no caller breaks and no
patch aims at a copy), the moved definitions are not also defined twice, and the modules do not import
each other in a circle. The behaviour itself is pinned by the tests that were already there.

**Negative control:** on the base (`37dc57e16`) `server.runtime` and the other three do not exist, so every
test here fails on `ModuleNotFoundError`; the behaviour tests (`test_app_split`, `test_boot_listener_3486`,
`test_wol`, ...) pass on the base and after.
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

REPO = Path(__file__).resolve().parent.parent

#: every top-level name `server/app.py` had before the split (origin/main 37dc57e16)
BASE_NAMES = (
    "log", "ROOM_CLOCK_SECONDS", "_off_vlan_decline", "_fail_wave_too", "_record_verified", "_probe_decline",
    "ConsoleNoStaleCache", "ServerRuntime", "_room_clock", "_library_roots", "_brain_budget_clock",
    "_server_senses_clock", "_storage_heartbeat", "_install_room_clock", "_backfill_used_bytes",
    "_readback_reporter", "create_runtime", "_grub_lock", "_multicast_addresses", "_rewrite_stale_firewall",
    "_nic_services", "STRIPPED_CMDLINE", "_boot_asgi", "_add_agent_routes", "_server_version",
    "_kiosk_room_wake", "_add_console_routes", "create_agent_app", "create_boot_app", "create_console_app",
    "create_alive_app", "create_app")

MOVED = {
    "server.runtime": ("ROOM_CLOCK_SECONDS", "ServerRuntime"),
    "server.app_clocks": ("_room_clock", "_library_roots", "_brain_budget_clock", "_server_senses_clock",
                          "_storage_heartbeat", "_install_room_clock"),
    "server.app_net": ("_grub_lock", "_multicast_addresses", "_rewrite_stale_firewall", "_nic_services"),
    "server.app_http": ("ConsoleNoStaleCache", "_server_version", "_kiosk_room_wake"),
    "server.app_console": ("_add_console_routes",),
    "server.app_boot": ("STRIPPED_CMDLINE", "_off_vlan_decline", "_record_verified", "_UKI_FAIL_EVERY_S", "_UKI_FAILED_MAX",
                        "_uki_failed_at", "_journal_uki_failed", "_uki_failed_decline", "_probe_decline", "_boot_asgi"),
    "server.app_agent": ("_add_agent_routes",),
    "server.runtime_helpers": ("_fail_wave_too", "_backfill_used_bytes", "_readback_reporter"),
    "server.runtime_wave": ("RuntimeWave",),
}


def _top_level(path: Path) -> set[str]:
    names = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names |= {t.id for t in node.targets if isinstance(t, ast.Name)}
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def test_every_name_the_app_module_had_is_still_importable_from_it():
    app = importlib.import_module("server.app")
    missing = [n for n in BASE_NAMES if not hasattr(app, n)]
    assert missing == []


@pytest.mark.parametrize("module", sorted(MOVED))
def test_a_moved_name_is_the_same_object_in_the_app_module(module):
    app = importlib.import_module("server.app")
    new = importlib.import_module(module)
    for name in MOVED[module]:
        assert getattr(new, name) is getattr(app, name), f"{module}.{name} is a copy"
        if callable(getattr(new, name)):      # a constant has no home of its own
            assert getattr(new, name).__module__ == module, f"{name} is defined elsewhere"


def test_a_moved_definition_is_not_also_defined_in_the_app_module():
    in_app = _top_level(REPO / "server" / "app.py")
    twice = [n for names in MOVED.values() for n in names if n in in_app]
    # `ROOM_CLOCK_SECONDS` is imported into the app module, never assigned there
    assert twice == []


def test_the_moved_modules_define_what_the_table_says_and_nothing_else():
    for module, names in MOVED.items():
        defined = _top_level(REPO / (module.replace(".", "/") + ".py")) - {"log"}
        assert defined == set(names), (module, sorted(defined ^ set(names)))


def test_the_new_modules_do_not_import_each_other_in_a_circle():
    """`runtime` imports no sibling; the others import `runtime` and never `server.app`."""
    for module in MOVED:
        tree = ast.parse((REPO / (module.replace(".", "/") + ".py")).read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                imported.add(("." * node.level) + (node.module or ""))
            elif isinstance(node, ast.Import):
                imported |= {a.name for a in node.names}
        assert "server.app" not in imported and ".app" not in imported, module
        if module == "server.runtime":
            assert not {i for i in imported if i.startswith(("server.app_", ".app_"))}, imported


def test_the_moved_code_logs_under_the_logger_it_always_did():
    """A log line that moved still carries the name `imagesrv.app` (the tests and the journal filter by it)."""
    for module in ("server.app_clocks", "server.app_net", "server.app_boot", "server.runtime_helpers", "server.runtime_wave"):
        assert importlib.import_module(module).log.name == "imagesrv.app"
