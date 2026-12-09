"""#2750, slice 11: `POST /monitor/{mac}/power`, `POST /images/upload` and `POST /storage-nodes/enroll`
do their sqlite work off the event loop.

These three were `async def` routes that read or wrote the database on the loop itself: `power` (the machine
name, the local-copy flag, and the journal row after the frame was written), `_upload_image` (the journal row
after the import) and `enroll` (the identity, the pairing -- a TLS round trip -- and the storage-node row).
With the write lock held by another connection each of them held *every* request for up to `busy_timeout`
(5 s). The body is still read on the loop; the database work runs in `run_in_threadpool`.

The check is behavioural and does not depend on timing: `sqlite_from(handler, module)` wraps
`Database.execute`, and records every statement that runs while the handler's own frame is on the
calling thread's stack. A statement run in a worker thread has no handler frame under it; a statement run
on the loop does.

Negative control: with the three production files back at the base the three cases record statements
(the table read and the journal insert), and the scan in `test_async_sqlite_scan_2750.py` names the three
entries that this slice removed from `EXEMPT`.
"""

from __future__ import annotations

import contextlib
import sys

import pytest

pytest.importorskip("fastapi")

from conftest import MANIFEST_LINUX, write_image                             # noqa: E402
from server import db                                                        # noqa: E402
from server.interserver import auth as interserver_auth                      # noqa: E402
from server.library.archive import tar_stream                                # noqa: E402


@contextlib.contextmanager
def sqlite_from(handler: str, module: str):
    """Statements executed while `handler` (a function named so, in a file ending in `module`) is on the stack."""
    seen: list[str] = []
    real_execute, real_executemany = db.Database.execute, db.Database.executemany

    def on_stack() -> bool:
        frame = sys._getframe(2)                    # 0 = here, 1 = the wrapper, 2 = whoever asked sqlite
        while frame is not None:
            code = frame.f_code
            if code.co_name == handler and code.co_filename.replace("\\", "/").endswith(module):
                return True
            frame = frame.f_back
        return False

    def execute(self, sql, parameters=()):
        if on_stack():
            seen.append(" ".join(str(sql).split())[:70])
        return real_execute(self, sql, parameters)

    def executemany(self, sql, seq_of_parameters):
        if on_stack():
            seen.append(" ".join(str(sql).split())[:70])
        return real_executemany(self, sql, seq_of_parameters)

    db.Database.execute, db.Database.executemany = execute, executemany
    try:
        yield seen
    finally:
        db.Database.execute, db.Database.executemany = real_execute, real_executemany


def test_monitor_power_reads_and_journals_off_the_event_loop(server):
    from test_monitor import SERVER_INIT, browser_handshake, journal_rows
    from test_monitor_power_local_copy_2240 import MAC, POWER, _client, _copying, _frames
    from server.console import monitor

    machine, client = _client(server)
    _copying(server, copying=False)
    with client.websocket_connect(f"/api/console/monitor/{MAC}") as websocket:
        browser_handshake(websocket)
        assert websocket.receive_bytes() == SERVER_INIT
        with sqlite_from("power", "server/console/monitor.py") as on_the_loop:
            ok = client.post(POWER, json={"action": "reboot", "confirm": "Monitor"})
        assert ok.status_code == 200, ok.text
    assert on_the_loop == [], f"POST /power ran sqlite on the event loop: {on_the_loop}"
    # the route is unchanged: the frame went to the machine and the journal row was written
    assert _frames(machine) == [monitor.power_frame("reboot")]
    assert journal_rows(server, "monitor_power") == [(f"{MAC} reboot", "noc")]


def test_image_upload_journals_off_the_event_loop(server, tmp_path):
    source = tmp_path / "source"
    image = {**MANIFEST_LINUX, "id": "img_2750a1"}
    write_image(source, image)
    raw = b"".join(tar_stream(source / "img_2750a1", "img_2750a1"))
    with sqlite_from("_upload_image", "server/console/library.py") as on_the_loop:
        up = server["admin"].post("/api/console/images/upload", content=raw)
    assert up.status_code == 200, up.text
    assert on_the_loop == [], f"POST /images/upload ran sqlite on the event loop: {on_the_loop}"
    row = server["ctx"].conn.execute(
        "SELECT detail FROM journal WHERE event = 'image_upload'").fetchone()
    assert row is not None and row["detail"].startswith("img_2750a1 ")


def test_enroll_pairs_and_writes_its_row_off_the_event_loop(server, monkeypatch):
    from test_interserver_enrollment import _fake_pair_begin, _local_client
    admin = _local_client(server)
    spki = "ee" * 32
    derived = interserver_auth.node_id_from_spki(spki)
    _fake_pair_begin(monkeypatch, secondary_id=derived, spki=spki)
    with sqlite_from("enroll", "server/console/storage.py") as on_the_loop:
        resp = admin.post("/api/console/storage-nodes/enroll", json={
            "url": "https://10.20.0.32:7700/api/interserver/v1", "label": "BRANCH-E",
            "code": "ABC-DEF-GHJ", "expected_secondary_spki": spki, "protocol_version": "2.1"})
    assert resp.status_code == 200, resp.text
    assert on_the_loop == [], f"POST /storage-nodes/enroll ran sqlite on the event loop: {on_the_loop}"
    assert resp.json()["node_id"] == derived
