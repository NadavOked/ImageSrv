"""#2445 (שלב 2): `server/net/console_port_swap` -- ההחלפה הממתינה והחזרה האוטומטית, כהחלטה טהורה.

אישור = בקשה בפורט החדש בתוך החלון, באותו אתחול. בקשה בפורט הישן, בקשה בלי פורט ידוע, או אישור אחרי החלון אינם אישור.
אתחול אחר = החזרה מיד. סמן פגום = `None`, לא "אושר".

**בקרה שלילית:** הקובץ חדש, ולכן מוטציה במקום החזרה (ראו גוף ה-PR).
"""

from __future__ import annotations

import json

from server.net import console_port, console_port_swap as swap

BOOT = "11111111-1111-1111-1111-111111111111"


def free(_port: int) -> bool:
    return False


def begun(now=1000.0, window=60):
    got = swap.begin(9443, current=443, round_active=False, in_use=free, now=now, boot=BOOT, window=window)
    assert isinstance(got, swap.Swap)
    return got


def test_begin_applies_the_rules_of_console_port_and_returns_the_refusal_as_is():
    got = swap.begin(9443, current=443, round_active=True, in_use=free, now=0.0, boot=BOOT)
    assert isinstance(got, console_port.Verdict) and not got.ok and "סבב" in got.reason


def test_begin_sets_the_deadline_from_the_window_and_the_boot():
    s = begun(now=1000.0, window=45)
    assert (s.old, s.new, s.deadline, s.boot) == (443, 9443, 1045.0, BOOT)


def test_a_request_on_the_new_port_inside_the_window_commits():
    assert swap.decide(begun(), now=1030.0, boot=BOOT, arrived_on=9443) == swap.Decision(swap.COMMIT)


def test_a_request_on_the_old_port_is_not_a_confirmation():
    got = swap.decide(begun(), now=1030.0, boot=BOOT, arrived_on=443)
    assert got.action == swap.KEEP and "9443" in got.reason


def test_a_timer_tick_alone_keeps_waiting_and_does_not_commit():
    assert swap.decide(begun(), now=1030.0, boot=BOOT).action == swap.KEEP


def test_after_the_window_it_rolls_back_even_if_the_confirmation_just_arrived():
    got = swap.decide(begun(), now=1060.0, boot=BOOT, arrived_on=9443)
    assert got == swap.Decision(swap.ROLLBACK, swap.REASON_EXPIRED)


def test_a_different_boot_rolls_back_at_once():
    got = swap.decide(begun(), now=1001.0, boot="22222222-2222-2222-2222-222222222222", arrived_on=9443)
    assert got == swap.Decision(swap.ROLLBACK, swap.REASON_BOOT)


def test_the_marker_round_trips():
    s = begun()
    assert swap.from_json(swap.to_json(s)) == s


def test_an_unreadable_marker_is_none_not_confirmed():
    good = json.loads(swap.to_json(begun()))
    for bad in ("", "not json", "[]", "null", json.dumps({**good, "schema": 2}), json.dumps({**good, "new": True}),
                json.dumps({**good, "deadline": "soon"}), json.dumps({k: v for k, v in good.items() if k != "boot"})):
        assert swap.from_json(bad) is None, bad
    assert swap.from_json(None) is None
