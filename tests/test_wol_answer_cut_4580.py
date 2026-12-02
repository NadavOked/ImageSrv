"""#4580: the WoL learning's "did not wake" threshold follows the room's real ceiling.

After a hard power cut (#3986) the room waits up to 900 s for a cloner. A note that worked
between 540 and 900 s after the send used to count in the learning as a failure (`ANSWER_S`
was 540, derived from the old 6-note ceiling), although the room was still waiting and the
machine did wake.
"""
from __future__ import annotations

import pytest

from server import db
from server.brain import silence
from server.learn import wol as learn_wol

MAC = "78:ac:c0:9b:11:c2"
T0 = 1_760_000_000.0


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "imagesrv.db")
    c.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, '02',"
              " 'grp_CLONERS', 'x')", (MAC,))
    c.commit()
    return c


def test_the_answer_window_is_not_shorter_than_the_longest_room_ceiling():
    assert learn_wol.ANSWER_S >= silence.REWAKE_CUT_LIMIT_S
    assert learn_wol.ANSWER_S >= silence.REWAKE_MAX * silence.REWAKE_S + silence.REWAKE_BOOT_S


def test_a_note_that_worked_700_s_after_a_cut_is_an_answered_wake(conn):
    learn_wol.sent(conn, MAC, now=T0)
    learn_wol.answered(conn, MAC, now=T0 + 700)
    row = conn.execute("SELECT answered_at, seconds FROM wol_wakes").fetchone()
    assert row["answered_at"] and row["seconds"] == 700
    got = learn_wol.stats(conn, MAC, now=T0 + 701)
    assert got["decided"] == 1 and got["answered"] == 1 and got["streak"] == 0


def test_the_open_wake_is_not_decided_failed_while_the_room_still_waits(conn):
    learn_wol.sent(conn, MAC, now=T0)
    assert learn_wol.stats(conn, MAC, now=T0 + 700)["streak"] == 0      # still open, not a failure
    assert learn_wol.stats(conn, MAC, now=T0 + learn_wol.ANSWER_S + 1)["streak"] == 1


def test_a_resend_inside_the_cut_window_is_the_same_wake(conn):
    learn_wol.sent(conn, MAC, now=T0)
    learn_wol.sent(conn, MAC, now=T0 + 700)             # room_rewake, note 12
    assert conn.execute("SELECT COUNT(*), MAX(resent) FROM wol_wakes").fetchone()[:] == (1, 1)
