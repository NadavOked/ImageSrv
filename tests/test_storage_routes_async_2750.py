"""#2750, slice 11 (storage): `POST /storage-nodes/{nid}/monitor/{mac}/power` does its sqlite work off the event loop.

`remote_power` read the node row first and wrote the `monitor_power` row after the frame, both on the loop. With the
write lock held by another connection it held every request for up to `busy_timeout` (5 s). The body is still read
on the loop; the database work runs in `run_in_threadpool`. (The sibling route `node_console_write`: see
`test_storage_console_write_async_2750.py`.)

Same detector as `test_console_routes_async_2750.sqlite_from`: statements executed while the handler's own frame is
on the stack are statements run on the loop.

Negative control: `server/console/storage.py` back at the base records the node read and the journal row.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("OpenSSL", reason="pyOpenSSL נדרש ל-mTLS הבין-שרתי (#740)")

from server.console import monitor                                           # noqa: E402
from server.interserver import auth as interserver_auth                      # noqa: E402
from test_console_routes_async_2750 import sqlite_from                       # noqa: E402
from test_storage_remote import (                                            # noqa: E402,F401 -- fixtures
    MAC, SERVER_INIT, _browser_handshake, _one_event_loop, _ws_path, machine,
)
from test_storage_transfer import paired, secondary                         # noqa: E402,F401 -- fixtures

pytestmark = pytest.mark.skipif(
    not interserver_auth.can_export_keying_material(),
    reason="אין יכולת tls-exporter (pyOpenSSL) — channel-binding לא ניתן לאימות",
)


def test_remote_power_reads_the_node_and_journals_off_the_event_loop(server, secondary, paired, machine):
    admin = server["admin"]
    path = f"/api/console/storage-nodes/{paired}/monitor/{MAC}/power"
    with _one_event_loop(admin):
        with admin.websocket_connect(_ws_path(paired)) as ws:
            _browser_handshake(ws)
            assert ws.receive_bytes() == SERVER_INIT
            with sqlite_from("remote_power", "server/console/storage.py") as on_the_loop:
                ok = admin.post(path, json={"action": "reboot", "confirm": "Remote"})
            assert ok.status_code == 200, ok.text
            assert ws.receive_bytes() == b"echo:" + monitor.power_frame("reboot")
    assert on_the_loop == [], f"POST .../power ran sqlite on the event loop: {on_the_loop}"
    row = server["ctx"].conn.execute(
        "SELECT detail FROM journal WHERE event = 'monitor_power'").fetchone()
    assert row["detail"] == f"{MAC} reboot node={paired}"
