"""#3667 (S38): the thresholds of "a machine that does not wake from WoL" are the brain's; the server asks and executes.

The early re-send and the no-wake alert decide through `server.brain.wolrule` (`resend_due`, `no_wake`), and each action
that ran leaves a shadow row (`brain_decisions`, rule LR14) saying why. Moving the threshold into the brain changes
no operator-visible behaviour: the journal lines and the packets are the ones `test_learn_wol_1847.py` already checks.
"""

from __future__ import annotations

import pytest

from server import db
from server.brain import memory, wolrule
from server.learn import wol as learn_wol, wol_sweep

MAC = "78:ac:c0:9b:11:c2"
T0 = 1_760_000_000.0


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "imagesrv.db")
    c.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, '02', 'grp_CLONERS', 'x')", (MAC,))
    c.commit()
    return c


def _cycle(conn, seconds, at):
    learn_wol.sent(conn, MAC, now=at)
    if seconds is not None:
        learn_wol.answered(conn, MAC, now=at + seconds)
    return at + 1000


def test_the_pure_thresholds_are_the_brains():
    assert wolrule.resend_due(50, 100) and not wolrule.resend_due(50, 99.9)
    assert not wolrule.resend_due(None, 10_000), "no typical time is unknown, not 'due'"
    assert wolrule.no_wake(wolrule.FAIL_STREAK) and not wolrule.no_wake(wolrule.FAIL_STREAK - 1)
    assert learn_wol.EARLY_FACTOR == wolrule.EARLY_FACTOR and learn_wol.FAIL_STREAK == wolrule.FAIL_STREAK


def test_a_changed_brain_threshold_moves_the_sweep(conn, monkeypatch):
    for i in range(learn_wol.MIN_SAMPLES):
        _cycle(conn, 50, T0 + i * 1000)
    at = T0 + 10_000
    learn_wol.sent(conn, MAC, now=at)
    monkeypatch.setattr(wolrule, "EARLY_FACTOR", 4)
    packets: list[bytes] = []
    wol_sweep.sweep(conn, packets.append, now=at + 101)
    assert packets == [], "2x would have sent; the brain says 4x"
    wol_sweep.sweep(conn, packets.append, now=at + 201)
    assert len(packets) == 1


def test_the_resend_and_the_alert_leave_a_shadow_row(conn):
    for i in range(learn_wol.MIN_SAMPLES):
        _cycle(conn, 50, T0 + i * 1000)
    at = T0 + 10_000
    learn_wol.sent(conn, MAC, now=at)
    wol_sweep.sweep(conn, lambda p: None, now=at + 101)
    (row,) = memory.decisions(conn, rule=wolrule.RULE, limit=8)
    assert (row["action"], row["verdict"], row["mode"]) == (wolrule.RESEND, "RESEND", "shadow")
    assert row["entity_key"] == MAC and "age_s=101" in str(row["evidence"]) and row["outcome"]
    at = _cycle(conn, None, at + 2000)
    for _ in range(wolrule.FAIL_STREAK - 1):
        at = _cycle(conn, None, at)
    wol_sweep.sweep(conn, lambda p: None, now=at)
    wol_sweep.sweep(conn, lambda p: None, now=at + 60)
    alerts = [d for d in memory.decisions(conn, rule=wolrule.RULE, limit=8) if d["action"] == wolrule.NO_WAKE]
    assert len(alerts) == 1 and alerts[0]["verdict"] == "ALERT"


def test_off_records_nothing_but_the_server_still_acts(conn):
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('brain_veto_mode', 'off')")
    conn.commit()
    for i in range(learn_wol.MIN_SAMPLES):
        _cycle(conn, 50, T0 + i * 1000)
    at = T0 + 10_000
    learn_wol.sent(conn, MAC, now=at)
    packets: list[bytes] = []
    wol_sweep.sweep(conn, packets.append, now=at + 101)
    assert len(packets) == 1 and memory.decisions(conn, rule=wolrule.RULE, limit=8) == []
