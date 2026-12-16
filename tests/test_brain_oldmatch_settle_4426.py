"""#4426 (פרוסה ב): `matched` נכתב בסוף גל לפי הטבלה של פרוסה א (`oldmatch.PAIRS`), מאירועי היומן של הגל.

- `events_of`: האירועים של הטבלה בלבד, של הגל הזה בלבד, ורק אחרי `send_done`. יומן שלא נקרא, או גל שלא נגמר = `None`, לא "אין אירועים".
- `settle` כותב דרך `memory.fill_matched`: רק שורה ש-`matched` שלה NULL, ופסק שאינו בטבלה נשאר NULL.
- שורה שכבר מלאה אינה נדרסת, ו-`resolve` שמגיע אחר כך אינו מוחק אותה.
- שני נקודות הסיום של B58 (`server_senses._note_wave`, `netloss._note_for_brain`) קוראות ל-`settle`.

**בקרה שלילית:** הענף הזה בנוי על `oldmatch.py` של פרוסה א, ולכן בקובץ הייצור **הקיים** (`memory.py`, `server_senses.py`, `netloss.py`) הבקרה היא
החזרה לבסיס (בלי `fill_matched` וקריאות ה-`settle`) ובקובץ `oldmatch.py` (שהפרוסה הזאת מוסיפה לו `settle`) -- מוטציה שהופכת את השופט.
"""

from __future__ import annotations

import pytest

from server import db
from server.brain import memory, oldmatch as M, veto
from server.learn import netloss, server_senses

SID = "ses_4426"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _say(conn, event, sid=SID):
    db.journal(conn, event, f"{event} in {sid}", round_id=sid)


def _decide(conn, rule, action, verdict, sid=SID, *, outcome=None):
    return memory.record(conn, mode="shadow", rule=rule, action=action, verdict=verdict, reason="x", round_id=sid,
                         entity=("round", sid), outcome=outcome)


def _matched(conn, row_id):
    return conn.execute("SELECT matched FROM brain_decisions WHERE id = ?", (row_id,)).fetchone()["matched"]


# --- events_of -------------------------------------------------------------------------------------------------------


def test_the_events_are_the_tables_own_and_only_after_the_wave_ended(conn):
    _say(conn, "chunk_drive_behind")
    assert M.events_of(conn, SID) is None                   # no send_done: the wave is still going, silence is not evidence
    _say(conn, "send_done")
    _say(conn, "unrelated_event")
    assert M.events_of(conn, SID) == frozenset({"chunk_drive_behind"})


def test_a_finished_wave_with_none_of_the_events_is_an_empty_set_and_not_none(conn):
    _say(conn, "send_done")
    assert M.events_of(conn, SID) == frozenset()


def test_another_waves_events_are_not_this_waves(conn):
    _say(conn, "send_done")
    _say(conn, "chunk_net_gap", sid="ses_other")
    assert M.events_of(conn, SID) == frozenset()


def test_a_journal_that_cannot_be_read_is_none(conn):
    conn.execute("DROP TABLE journal")
    assert M.events_of(conn, SID) is None


# --- settle ----------------------------------------------------------------------------------------------------------


def test_matched_is_written_from_the_journal_for_each_pair(conn):
    send_slow = _decide(conn, "B58", "SEND_LIMIT", "SLOW_CLONER")
    send_calm = _decide(conn, "B58", "SEND_LIMIT", "NO_LIMIT_SEEN")
    net_ok = _decide(conn, "B58", "NET_LOSS", "OK")
    repair = _decide(conn, "K-REPAIR", "REPAIR_PLAN", "EXHAUSTED")         # not a pair any more (#3321): `repairrule.settle` owns its match
    for event in ("chunk_disk_slow", "chunk_net_gap", "client_failed", "send_done"):
        _say(conn, event)
    assert M.settle(conn, SID) == 3
    assert _matched(conn, send_slow) == 1                  # the brain said slow, the old code said a disk was slow
    assert _matched(conn, send_calm) == 0                  # the brain said calm, the old code blamed a disk
    assert _matched(conn, net_ok) == 0                     # the brain said OK, the old code wrote chunk_net_gap
    assert _matched(conn, repair) is None                  # `client_failed` was an input of its verdict: agreement by construction is not written


def test_a_verdict_that_is_not_in_the_table_stays_not_measured(conn):
    other = _decide(conn, "B58", "SEND_LIMIT", "SERVER_PRESSURE")
    k9 = _decide(conn, "K9", "FAIL_CAUSE", "NETWORK")
    _say(conn, "send_done")
    assert M.settle(conn, SID) == 0
    assert _matched(conn, other) is None and _matched(conn, k9) is None


def test_a_wave_that_did_not_end_writes_nothing_and_a_later_call_fills_it(conn):
    row = _decide(conn, "B58", "NET_LOSS", "NET_GAP")
    _say(conn, "chunk_net_gap")
    assert M.settle(conn, SID) == 0 and _matched(conn, row) is None
    _say(conn, "send_done")
    assert M.settle(conn, SID) == 1 and _matched(conn, row) == 1


def test_a_second_call_is_a_no_op_and_never_overwrites(conn):
    row = _decide(conn, "B58", "NET_LOSS", "NET_GAP")
    _say(conn, "send_done")
    _say(conn, "chunk_net_gap")
    assert M.settle(conn, SID) == 1
    conn.execute("DELETE FROM journal WHERE event = 'chunk_net_gap'")      # the journal changed: the written row does not
    assert M.settle(conn, SID) == 0 and _matched(conn, row) == 1


def test_the_row_of_another_wave_is_not_touched(conn):
    mine, theirs = _decide(conn, "B58", "NET_LOSS", "OK"), _decide(conn, "B58", "NET_LOSS", "OK", sid="ses_other")
    _say(conn, "send_done")
    M.settle(conn, SID)
    assert _matched(conn, mine) == 1 and _matched(conn, theirs) is None


def test_a_row_with_a_closed_outcome_is_still_filled(conn):
    """B58 writes its outcome at registration (`resolve` would skip it): `matched` must not depend on it."""
    row = _decide(conn, "B58", "NET_LOSS", "NET_GAP", outcome="צל")
    _say(conn, "send_done")
    _say(conn, "chunk_net_gap")
    assert M.settle(conn, SID) == 1 and _matched(conn, row) == 1


def test_a_resolve_after_settle_does_not_erase_what_was_measured(conn):
    row = _decide(conn, "K1", "LIVENESS", "LOST")                          # open: no outcome yet
    _say(conn, "send_done")
    _say(conn, "client_lost")
    assert M.settle(conn, SID) == 1
    assert memory.resolve(conn, [row], "ביצע") == 1                        # matched=None means "not measured by the resolver"
    assert _matched(conn, row) == 1


def test_resolve_still_writes_its_own_matched(conn):
    row = _decide(conn, "K3", "DISK_COLOR", "DISK_RED")
    assert memory.resolve(conn, [row], "ביצע", matched=False) == 1
    assert _matched(conn, row) == 0


def test_the_off_switch_writes_nothing(conn, monkeypatch):
    row = _decide(conn, "B58", "NET_LOSS", "OK")
    _say(conn, "send_done")
    monkeypatch.setattr(veto, "mode", lambda _conn: "off")
    assert M.settle(conn, SID) == 0 and _matched(conn, row) is None


def test_settle_never_raises(conn):
    conn.execute("DROP TABLE brain_decisions")
    _say(conn, "send_done")
    assert M.settle(conn, SID) == 0
    assert M.settle(None, SID) == 0 and M.settle(conn, "") == 0


# --- שתי נקודות הסיום של B58 ----------------------------------------------------------------------------------------


def test_the_wave_end_of_the_senses_settles_the_match(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(M, "settle", lambda c, sid: calls.append((c, sid)) or 0)
    server_senses._note_wave(conn, SID, None)
    assert calls == [(conn, SID)]


def test_the_net_loss_note_settles_the_match_after_it_writes_its_row(conn, monkeypatch):
    seen = []
    monkeypatch.setattr(M, "settle", lambda c, sid: seen.append(sid) or 0)
    netloss._note_for_brain(conn, SID, {"state": "ok", "kind": "chunk", "loss": 1.0, "baseline": 1.0})
    assert seen == [SID]
    assert [d["action"] for d in memory.decisions(conn, round_id=SID, rule="B58")] == ["NET_LOSS"]


def test_the_two_notes_together_leave_the_net_loss_row_matched(conn):
    """The order in a real wave: the senses note first, `netloss` after it -- so the NET_LOSS row exists only at the second call."""
    _say(conn, "send_done")
    _say(conn, "chunk_net_gap")
    server_senses._note_wave(conn, SID, None)
    netloss._note_for_brain(conn, SID, {"state": "net_gap", "kind": "chunk", "loss": 9.0, "baseline": 1.0})
    rows = [d for d in memory.decisions(conn, round_id=SID, rule="B58") if d["action"] == "NET_LOSS"]
    assert len(rows) == 1 and rows[0]["matched"] == 1


def test_settle_fills_k1_and_k4_from_the_same_waves_journal(conn):
    """#3321: the new pairs ride on the existing settle -- no new wiring."""
    lost = _decide(conn, "K1", "LIVENESS", "LOST")
    alive = _decide(conn, "K1", "LIVENESS", "ALIVE")
    failed = _decide(conn, "K4", "INTEGRITY", "DISK_FAILURE")
    ok = _decide(conn, "K4", "INTEGRITY", "VERIFIED_OK")
    for event in ("client_lost", "send_done"):
        _say(conn, event)
    assert M.settle(conn, SID) == 2
    assert _matched(conn, lost) == 1                       # the brain said lost, the old code said lost
    assert _matched(conn, failed) == 0                     # the brain said a disk failed, the old code wrote no failure
    assert _matched(conn, alive) is None and _matched(conn, ok) is None     # not measured: stays NULL
