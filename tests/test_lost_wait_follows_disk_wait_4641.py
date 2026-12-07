"""#4641 F3: a silent cloner gets the drawer's disk wait (and the drain's 60 s) before the server marks it lost.

``effective_lost_seconds`` was ``max(lost_wait, NET_WAIT + 30)`` (#4044). The receiver, after the stream, empties every
drive's write queue under one ceiling of ``drawer_disk_wait_seconds + 60`` (``CC_DRAIN_GRACE_MS``, #4638) and reports nothing
meanwhile, so a disk wait raised above 120 s made the server call the machine lost inside its own ceiling. The default
(120 + 60 = 180) is the 180 the server already used: nothing changes unless the wait is raised.
"""

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from server import db
from server.agent import timing
from server.rounds import room, sessions
from test_brain_silence_3657 import conn  # noqa: F401 -- fixture

REPO = Path(__file__).resolve().parent.parent


def _silent_member_state(conn, monkeypatch, *, disk_wait, net_wait, lost_wait, silent_for):
    last_progress = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(room, "_utcnow", lambda: last_progress + timedelta(seconds=silent_for))
    db.set_setting(conn, "lost_wait_seconds", str(lost_wait))
    db.set_setting(conn, "drawer_net_wait_seconds", str(net_wait))
    db.set_setting(conn, "drawer_disk_wait_seconds", str(disk_wait))
    wave = {"id": "W-4641", "started_at": last_progress.isoformat()}
    conn.execute("INSERT INTO session_members (session_id, mac, state, updated_at) VALUES (?, ?, ?, ?)",
                 (wave["id"], "aa:bb:cc:00:00:01", "writing", last_progress.isoformat()))
    conn.commit()
    store = sessions.SessionStore(conn)
    room._mark_lost(conn, store, wave, store.members(wave["id"]))
    return store.members(wave["id"])[0]["state"]


@pytest.mark.parametrize(("disk_wait", "silent_for", "expected"), [
    (300, 300, "writing"),     # past the old 180 s, inside the drain's own ceiling (300 + 60)
    (300, 360, "writing"),     # exactly the ceiling: not lost (the comparison is "more than")
    (300, 361, "lost"),
    (900, 960, "writing"),     # the largest the setting allows: 900 + 60
    (900, 961, "lost"),
    (120, 180, "writing"),     # the default: as it always was
    (120, 181, "lost"),
])
def test_cloner_loss_follows_the_disk_wait(conn, monkeypatch, disk_wait, silent_for, expected):
    got = _silent_member_state(conn, monkeypatch, disk_wait=disk_wait, net_wait=120, lost_wait=180, silent_for=silent_for)
    assert got == expected


def test_the_larger_of_the_network_and_the_disk_wins(conn, monkeypatch):
    # net 300 -> 330; disk 200 -> 260: at 331 s it is lost, at 330 it is not
    assert _silent_member_state(conn, monkeypatch, disk_wait=200, net_wait=300, lost_wait=180, silent_for=330) == "writing"


def test_the_default_is_the_180_the_server_always_used(conn):
    assert timing.effective_lost_seconds(conn) == 180


def test_the_drain_grace_is_the_receivers(conn):
    """The twin of ``CC_DRAIN_GRACE_MS`` in ``agent/chunkcast.c``: a receiver that changes it must change this."""
    src = (REPO / "agent" / "chunkcast.c").read_text(encoding="utf-8")
    found = re.search(r"#define\s+CC_DRAIN_GRACE_MS\s+(\d+)", src)
    assert found, "agent/chunkcast.c has no CC_DRAIN_GRACE_MS: the drain's grace moved, so did the server's twin"
    assert int(found.group(1)) == timing.DRAIN_GRACE_S * 1000
