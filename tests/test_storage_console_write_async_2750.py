"""#2750, slice 11 (storage): `POST|PUT|DELETE /storage-nodes/{nid}/console/{path}` does its sqlite work off the
event loop.

`node_console_write` read the node row on the loop, and after the secondary answered it wrote the node's contact
state and a `peer_write` journal row there too -- on every outcome (sent, not sent, unknown, refused). With the
write lock held by another connection it held every request for up to `busy_timeout` (5 s). The body is still read
on the loop; the database work runs in `run_in_threadpool`.

Same detector as `test_console_routes_async_2750.sqlite_from`: statements executed while the handler's own frame is
on the stack are statements run on the loop. Same two real servers as `test_secondary_console_writes.py`.

Negative control: `server/console/storage.py` back at the base records the node read, the contact write and the
journal row, for the sent and for the refused outcome.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("OpenSSL", reason="pyOpenSSL נדרש ל-mTLS הבין-שרתי (#740)")

from server.interserver import auth as interserver_auth                      # noqa: E402
from test_console_routes_async_2750 import sqlite_from                       # noqa: E402
from test_secondary_console_relay import secondary                           # noqa: E402,F401 -- fixture
from test_storage_transfer import paired                                     # noqa: E402,F401 -- fixture

pytestmark = pytest.mark.skipif(
    not interserver_auth.can_export_keying_material(),
    reason="אין יכולת tls-exporter (pyOpenSSL) — channel-binding לא ניתן לאימות",
)


def test_a_console_write_through_the_primary_does_its_sqlite_off_the_event_loop(server, secondary, paired):
    with sqlite_from("node_console_write", "server/console/storage.py") as on_the_loop:
        resp = server["admin"].post(
            f"/api/console/storage-nodes/{paired}/console/users",
            json={"username": "haifa-op", "password": "Haifa!pass#12345", "role": "deploy"})
    assert resp.status_code == 200, resp.text
    assert on_the_loop == [], f"the console write ran sqlite on the event loop: {on_the_loop}"
    # unchanged: the primary's journal says who did what, and the secondary got the user
    row = server["ctx"].conn.execute(
        "SELECT user, detail FROM journal WHERE event = 'peer_write' ORDER BY id DESC").fetchone()
    assert row["user"] == "noc" and "POST /users → 200" in row["detail"]


def test_a_refused_console_write_still_journals_off_the_loop(server, secondary, paired):
    """An answer of the secondary that is not a success (404 to an unknown user) goes through the other journal
    write of the same route."""
    with sqlite_from("node_console_write", "server/console/storage.py") as on_the_loop:
        resp = server["admin"].delete(f"/api/console/storage-nodes/{paired}/console/users/nobody")
    assert resp.status_code == 404, resp.text
    assert on_the_loop == [], f"the refused console write ran sqlite on the event loop: {on_the_loop}"
    row = server["ctx"].conn.execute(
        "SELECT detail FROM journal WHERE event = 'peer_write' ORDER BY id DESC").fetchone()
    assert "DELETE /users/nobody → 404" in row["detail"]
