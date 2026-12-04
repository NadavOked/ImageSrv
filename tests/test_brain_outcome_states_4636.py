"""#4636 (שכבת Evaluation, צעד: מצב Pending/Inconclusive): "לא נמדד" אינו הצלחה, והחלטה שנקטעה אינה החלטה שנמדדה.

ברזל 02/12 (#4670, פריט 6): תשע הפעלות מחדש של השרת קטעו 25 החלטות. ה-evaluation חייב להבדיל החלטה **שנקטעה** מהחלטה **שנמדדה**.
`memory.outcome_states` (ודרכו `shadowgate.report()["outcomes"]`, אותו `GET /api/console/brain/shadow-gate`) מחלק את שורות הצל של כל כלל
לחמישה מצבים זרים, ורק `measured` הוא ראיה. ספירה בלבד: שום כלל לא מקודם, שום שער לא משתנה.

**בקרה שלילית:** החזרת `memory.py` ו-`shadowgate.py` לבסיס (שני קובצי הייצור): אין `outcomes` בדוח ואין `outcome_states`, והטסטים נכשלים על הערך.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.brain import memory, shadowgate


def _row(conn, rule, *, outcome=None, matched=None, mode="shadow", n=1):
    for i in range(n):
        did = memory.record(conn, mode=mode, rule=rule, action="A", verdict="V", reason="r", round_id=f"{rule}-{outcome}-{matched}-{i}",
                            predicted=100.0, unit="s")
        if outcome is not None:
            memory.resolve(conn, [did], outcome, actual=100.0 if matched is not None else None, matched=matched)


@pytest.fixture()
def conn(server):
    return server["ctx"].conn


def _mine(conn, rule):
    return next(r for r in shadowgate.report(conn).get("outcomes", []) if r["rule"] == rule)


def test_every_shadow_row_is_in_exactly_one_state(conn):
    _row(conn, "T-ALL", outcome="נמדד", matched=True, n=3)
    _row(conn, "T-ALL", outcome="נמדד", matched=False, n=2)
    _row(conn, "T-ALL", n=4)                                                     # still open
    _row(conn, "T-ALL", outcome=memory.ORPHAN_HE, n=5)                           # a restart cut it
    _row(conn, "T-ALL", outcome=memory.na("shadow does not act"), n=6)           # no result on purpose
    _row(conn, "T-ALL", outcome="נסגר בטקסט, בלי מדידה", n=7)
    got = _mine(conn, "T-ALL")
    assert {k: v for k, v in got.items() if k != "rule"} == {
        "measured": 5, "pending": 4, "interrupted": 5, "not_applicable": 6, "closed_unmeasured": 7}


def test_a_decision_cut_by_a_restart_is_not_a_measured_one_and_not_an_agreement(conn):
    _row(conn, "T-CUT", outcome=memory.ORPHAN_HE, n=25)
    got = _mine(conn, "T-CUT")
    assert (got["interrupted"], got["measured"]) == (25, 0)
    gate = {r["rule"]: r for r in shadowgate.report(conn)["rules"]}["T-CUT"]
    assert gate["state"] == "NOT_MEASURED" and gate["agreement_pct"] is None      # the gate says the same, by its own count


def test_enforced_rows_are_not_counted_as_shadow_evidence(conn):
    _row(conn, "T-ENF", outcome="נמדד", matched=True, n=2)
    _row(conn, "T-ENF", outcome="נמדד", matched=True, mode="enforce", n=9)
    assert _mine(conn, "T-ENF")["measured"] == 2


def test_the_console_endpoint_carries_the_states_and_stays_admin_only(server):
    _row(server["ctx"].conn, "T-API", outcome=memory.ORPHAN_HE, n=2)
    body = server["admin"].get("/api/console/brain/shadow-gate").json()
    assert next(r for r in body["outcomes"] if r["rule"] == "T-API")["interrupted"] == 2
    assert server["deploy"].get("/api/console/brain/shadow-gate").status_code == 403
