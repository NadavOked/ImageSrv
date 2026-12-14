"""#5313 -- negative control for `server/interserver/primary_alive.py`: the mutants that survived `test_primary_alive.py`.

* the path the installer asks (`installer/gui-bridge.sh`, `PRIMARY_ALIVE_PATH`) is the path the listener answers on --
  the one contract between the two that no test spelled out (`ALIVE_PATH` changed -> every test followed it)
  -> `test_the_path_is_the_one_the_installer_asks`

Equivalent, and not tested: `docs_url=None` / `redoc_url=None` -> a path. FastAPI adds the docs pages only when
`openapi_url` is set too, and it is `None`; `test_nothing_else_is_reachable_on_the_listener` and
`test_the_app_carries_exactly_one_route` pin that, and the `openapi_url` mutant is killed by them.
"""

from __future__ import annotations

import re
from pathlib import Path

from server.interserver import primary_alive

BRIDGE = Path(__file__).resolve().parent.parent / "installer" / "gui-bridge.sh"


def test_the_path_is_the_one_the_installer_asks():
    asked = re.search(r"^PRIMARY_ALIVE_PATH=(\S+)$", BRIDGE.read_text(encoding="utf-8"), re.MULTILINE)
    assert asked is not None, "installer/gui-bridge.sh no longer names PRIMARY_ALIVE_PATH"
    assert asked.group(1) == primary_alive.ALIVE_PATH
