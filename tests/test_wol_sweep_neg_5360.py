"""#5360 -- `server/learn/wol_sweep.py`: the room clock's early re-send and the no-wake alert, over the `wol_wakes` rows.

`test_learn_wol_1847.py` covers the feature end to end (a wake measured, an early re-send once, an alert once per streak) and
`test_wol_sweep_failure_1847.py` the failure of the read. What is asserted here is the sweep's decisions at their edges, by value, on rows
made here: the exact moment a wake is re-sent (twice the typical time, not before), which wakes are candidates (open, not re-sent yet,
younger than the answer window), what a held machine is spared, what the journal says when the send itself failed, which wake carries the
alert flag (the newest one that has been DECIDED, not one still open), and that two clocks are used for two things: the steady clock for
ages, the wall clock for "is this machine held".

Equivalent mutant, not tested: the alert query without `AND answered_at IS NULL`. A streak of `FAIL_STREAK` means the newest decided
wake is unanswered (`stats` breaks the streak at an answer), and the newest wake past the answer window is that same row.
"""

from __future__ import annotations

import errno
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from server import db
from server.learn import wol as learn_wol, wol_sweep
from server.net import wol

MAC = "78:ac:c0:9b:11:c2"
OTHER = "78:ac:c0:9b:11:c3"
T0 = 1_760_000_000.0
ANS = learn_wol.ANSWER_S


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "imagesrv.db")
    c.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, '02', 'grp_CLONERS', 'x')", (MAC,))
    c.commit()
    return c


def wake(conn, mac, sent, *, seconds=None, early=0, alerted=0):
    """A wake row. `seconds` set = it was answered after that long."""
    conn.execute("INSERT INTO wol_wakes (mac, sent_at, sent_epoch, answered_at, seconds, early, alerted) VALUES (?,?,?,?,?,?,?)",
                 (mac, "x", sent, "y" if seconds is not None else None, seconds, early, alerted))
    conn.commit()
    return conn.execute("SELECT MAX(id) FROM wol_wakes").fetchone()[0]


def typical_50(conn, mac=MAC, start=T0 - 5000):
    """Three answered wakes of 40/50/60 seconds: the typical time is 50 (the median)."""
    for n, seconds in enumerate((40, 50, 60)):
        wake(conn, mac, start + n * 10, seconds=seconds)


def flags(conn, wid):
    r = conn.execute("SELECT early, alerted FROM wol_wakes WHERE id = ?", (wid,)).fetchone()
    return r["early"], r["alerted"]


def journal(conn, event):
    return [dict(r) for r in conn.execute("SELECT detail, machine FROM journal WHERE event = ?", (event,))]


# --- the early re-send ---------------------------------------------------------------------------------------------------------------


def test_a_wake_is_resent_at_exactly_twice_the_typical_time_and_not_a_moment_before(conn):
    typical_50(conn)
    sent = T0
    wid = wake(conn, MAC, sent)
    packets = []
    wol_sweep.sweep(conn, packets.append, now=sent + 99.9)
    assert packets == [] and flags(conn, wid) == (0, 0)
    wol_sweep.sweep(conn, packets.append, now=sent + 100)
    assert packets == [wol.magic_packet(MAC)] and flags(conn, wid) == (1, 0)


def test_the_factor_is_two_and_not_one(conn):
    typical_50(conn)
    wake(conn, MAC, T0)
    packets = []
    wol_sweep.sweep(conn, packets.append, now=T0 + 60)                   # past the typical 50, not past twice it
    assert packets == []


def test_a_wake_already_resent_an_answered_one_and_a_wake_past_the_window_are_not_candidates(conn):
    typical_50(conn)
    done = wake(conn, MAC, T0, early=1)
    answered = wake(conn, MAC, T0 + 1, seconds=70)
    stale = wake(conn, MAC, T0 - ANS - 1)
    packets = []
    wol_sweep.sweep(conn, packets.append, now=T0 + 500)
    assert packets == [] and flags(conn, done) == (1, 0) and flags(conn, answered) == (0, 0) and flags(conn, stale) == (0, 0)


def test_a_wake_just_inside_the_answer_window_is_still_resent(conn):
    typical_50(conn)
    sent = T0
    wid = wake(conn, MAC, sent)
    packets = []
    wol_sweep.sweep(conn, packets.append, now=sent + ANS - 1)
    assert len(packets) == 1 and flags(conn, wid) == (1, 0)


def test_each_candidate_is_resent_to_its_own_machine_by_its_own_typical_time(conn):
    typical_50(conn)
    typical_50(conn, OTHER)
    conn.execute("UPDATE wol_wakes SET seconds = seconds * 10 WHERE mac = ?", (OTHER,))      # typical 500 for the other
    conn.commit()
    wake(conn, MAC, T0)
    wake(conn, OTHER, T0)
    packets = []
    wol_sweep.sweep(conn, packets.append, now=T0 + 150)
    assert packets == [wol.magic_packet(MAC)]


def test_the_resend_is_journaled_with_its_age_the_typical_time_and_the_machine(conn):
    typical_50(conn)
    wake(conn, MAC, T0)
    wol_sweep.sweep(conn, lambda p: None, now=T0 + 101)
    assert journal(conn, "wol_resent") == [{"detail": f"{MAC} after=101s typical=50s", "machine": MAC}]


def test_a_send_that_failed_says_why_in_the_journal_and_the_wake_is_still_marked_resent(conn):
    typical_50(conn)
    wid = wake(conn, MAC, T0)

    def down(packet):
        raise OSError(errno.ENETDOWN, "down")

    wol_sweep.sweep(conn, down, now=T0 + 101)
    (line,) = journal(conn, "wol_resent")
    assert line["detail"] == f"{MAC} after=101s typical=50s failed: {wol.ERRNO_REASONS[errno.ENETDOWN]}"
    assert flags(conn, wid) == (1, 0)                                           # not retried on every tick


def test_a_machine_that_reports_a_hold_is_not_resent_and_its_wake_stays_open(conn):
    typical_50(conn)
    wid = wake(conn, MAC, T0)
    conn.execute("INSERT INTO net_devices (mac, held_at, held_json) VALUES (?, ?, '[]')",
                 (MAC, datetime.fromtimestamp(T0 + 95, timezone.utc).isoformat()))
    conn.commit()
    packets = []
    wol_sweep.sweep(conn, packets.append, now=T0 + 101)
    assert packets == [] and flags(conn, wid) == (0, 0) and journal(conn, "wol_resent") == []


def test_a_hold_report_gone_stale_does_not_spare_the_machine(conn):
    typical_50(conn)
    wake(conn, MAC, T0)
    conn.execute("INSERT INTO net_devices (mac, held_at, held_json) VALUES (?, ?, '[]')",
                 (MAC, datetime.fromtimestamp(T0 + 101 - 3600, timezone.utc).isoformat()))
    conn.commit()
    packets = []
    wol_sweep.sweep(conn, packets.append, now=T0 + 101)
    assert len(packets) == 1


def test_the_age_of_a_wake_is_the_steady_clock_and_the_hold_is_judged_on_the_wall_clock(conn, monkeypatch):
    steady, wall = 5_000.0, T0
    monkeypatch.setattr(wol_sweep, "steadyclock", SimpleNamespace(now=lambda: steady))
    monkeypatch.setattr(wol_sweep, "time", SimpleNamespace(time=lambda: wall))
    typical_50(conn, start=steady - 1000)
    wid = wake(conn, MAC, steady - 101)
    conn.execute("INSERT INTO net_devices (mac, held_at, held_json) VALUES (?, ?, '[]')",
                 (MAC, datetime.fromtimestamp(wall - 5, timezone.utc).isoformat()))
    conn.commit()
    packets = []
    wol_sweep.sweep(conn, packets.append)                                       # no `now`: both clocks are read
    assert packets == [] and flags(conn, wid) == (0, 0)                         # held on the wall clock, though 101 s old on the steady one
    conn.execute("DELETE FROM net_devices")
    conn.commit()
    wol_sweep.sweep(conn, packets.append)
    assert len(packets) == 1 and flags(conn, wid) == (1, 0)


def test_without_a_sender_the_sweep_uses_the_servers_broadcast(conn, monkeypatch):
    seen = []
    monkeypatch.setattr(wol, "_send_broadcast", seen.append)
    typical_50(conn)
    wake(conn, MAC, T0)
    wol_sweep.sweep(conn, now=T0 + 101)
    assert seen == [wol.magic_packet(MAC)]


# --- the no-wake alert ----------------------------------------------------------------------------------------------------------------


def streak(conn, mac, n, start=T0):
    ids = [wake(conn, mac, start + i * 10) for i in range(n)]
    return ids


def test_the_alert_is_at_exactly_the_streak_limit_and_not_one_wake_before(conn):
    ids = streak(conn, MAC, learn_wol.FAIL_STREAK - 1)
    now = T0 + 1000 + ANS
    wol_sweep.sweep(conn, lambda p: None, now=now)
    assert journal(conn, "wol_no_wake") == [] and all(flags(conn, i) == (0, 0) for i in ids)
    ids.append(wake(conn, MAC, T0 + 30))
    wol_sweep.sweep(conn, lambda p: None, now=now)
    assert len(journal(conn, "wol_no_wake")) == 1


def test_the_alert_names_the_machine_the_length_of_the_streak_and_the_machine_column(conn):
    streak(conn, MAC, learn_wol.FAIL_STREAK + 1)
    wol_sweep.sweep(conn, lambda p: None, now=T0 + 1000 + ANS)
    assert journal(conn, "wol_no_wake") == [
        {"detail": f"{MAC} {learn_wol.NO_WAKE_HE.format(n=learn_wol.FAIL_STREAK + 1)}", "machine": MAC}]


def test_the_alert_flag_lands_on_the_newest_decided_wake_and_never_on_one_still_open(conn):
    ids = streak(conn, MAC, learn_wol.FAIL_STREAK)
    now = T0 + 1000 + ANS
    open_one = wake(conn, MAC, now - 5)                                         # sent a moment ago: not decided
    wol_sweep.sweep(conn, lambda p: None, now=now)
    assert [flags(conn, i)[1] for i in ids] == [0, 0, 1]
    assert flags(conn, open_one)[1] == 0


def test_a_wake_exactly_at_the_end_of_the_window_is_decided(conn):
    now = T0 + 1000
    ids = [wake(conn, MAC, now - ANS - 20), wake(conn, MAC, now - ANS - 10), wake(conn, MAC, now - ANS)]
    wol_sweep.sweep(conn, lambda p: None, now=now)
    assert flags(conn, ids[2])[1] == 1 and len(journal(conn, "wol_no_wake")) == 1


def test_a_streak_is_alerted_once_and_a_streak_already_flagged_stays_quiet(conn):
    ids = streak(conn, MAC, learn_wol.FAIL_STREAK)
    now = T0 + 1000 + ANS
    for tick in range(3):
        wol_sweep.sweep(conn, lambda p: None, now=now + tick * 60)
    assert len(journal(conn, "wol_no_wake")) == 1 and flags(conn, ids[-1])[1] == 1
    conn.execute("UPDATE wol_wakes SET alerted = 0")
    conn.commit()
    wol_sweep.sweep(conn, lambda p: None, now=now + 300)
    assert len(journal(conn, "wol_no_wake")) == 2                               # the flag is what silences it


def test_an_answer_after_the_alert_starts_a_new_streak_that_alerts_again(conn):
    streak(conn, MAC, learn_wol.FAIL_STREAK)
    now = T0 + 1000 + ANS
    wol_sweep.sweep(conn, lambda p: None, now=now)
    wake(conn, MAC, now + 10, seconds=45)
    later = now + 5000
    for i in range(learn_wol.FAIL_STREAK):
        wake(conn, MAC, now + 100 + i * 10)
    wol_sweep.sweep(conn, lambda p: None, now=later)
    assert len(journal(conn, "wol_no_wake")) == 2


def test_two_machines_are_alerted_separately_and_only_the_one_in_a_streak(conn):
    streak(conn, MAC, learn_wol.FAIL_STREAK)
    streak(conn, OTHER, learn_wol.FAIL_STREAK - 1)
    wol_sweep.sweep(conn, lambda p: None, now=T0 + 1000 + ANS)
    assert [j["machine"] for j in journal(conn, "wol_no_wake")] == [MAC]
