"""#3879: משכפל שרק עלה אינו "סוכן ישן". חלון ההאזנה הראשון עוד לא נסגר = ``pending`` ("עוד לא נמדד"), והסיבה אומרת זאת;
"לא נבדק" עם ההוראה לעדכן סוכן נשמר למשכפל שבאמת לא שולח האזנה (מוקאפ 01/12, חבילה 14)."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server import db  # noqa: E402
from server.brain import l2sense, memory, say, veto  # noqa: E402

MAC = "b4:2e:99:07:1a:c4"
GRACE = 180   # ``l2sense.ABSENT_GRACE_S``: מספר מילולי, כדי שהחזרת הקוד תיפול בפסק ולא ב-AttributeError


@pytest.fixture(autouse=True)
def _fresh_state():
    stores = (l2sense._last, l2sense._seen_sample, getattr(l2sense, "_absent_since", {}))
    for store in stores:
        store.clear()
    veto.forget()
    yield
    for store in stores:
        store.clear()


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "pending.db")
    c.execute("PRAGMA foreign_keys = OFF")
    return c


def test_a_pending_hello_is_pending_in_all_three_senses_with_the_window_text():
    for sense in (l2sense.n4_cloner({"pending": True}), l2sense.n6_cloner({"pending": True}, engine_group=None, member=None, wave_age_s=None),
                  l2sense.n8_cloner({"pending": True}, engine_group=None)):
        assert sense.state == "pending"
        assert sense.why == "חלון ההאזנה הראשון עוד לא הסתיים. התוצאה תופיע בעוד כדקה."
        assert "סוכן ישן" not in sense.why


def test_a_cloner_that_never_sends_netwatch_is_not_checked_with_the_instruction():
    for sense in (l2sense.n4_cloner(None), l2sense.n8_cloner(None, engine_group=None)):
        assert sense.state == "not_checked"
        assert "לעדכן סוכן" in sense.why and "imagesrv-netwatch" in sense.why


def test_a_hello_without_netwatch_is_pending_only_inside_the_first_window(conn):
    first = l2sense.note_hello(conn, MAC, None, now=1000.0)
    assert {s.state for s in first} == {"pending"}
    inside = l2sense.note_hello(conn, MAC, None, now=1000.0 + GRACE - 1)
    assert inside == [], "the same judgement is not written again"
    after = l2sense.note_hello(conn, MAC, None, now=1000.0 + GRACE)
    assert {s.state for s in after} == {"not_checked"} and "לעדכן סוכן" in after[0].why
    rows = memory.decisions(conn, kind="machine", key=MAC, rule="N4", limit=10)
    assert [r["verdict"] for r in rows] == ["not_checked", "pending"]


def test_a_cloner_that_reported_once_gets_a_fresh_grace_after_it_goes_silent(conn):
    l2sense.note_hello(conn, MAC, None, now=1000.0)
    l2sense.note_hello(conn, MAC, {"pending": True}, now=1010.0)
    assert MAC not in getattr(l2sense, "_absent_since", {})
    l2sense.note_hello(conn, MAC, None, now=5000.0)
    assert getattr(l2sense, "_absent_since", {}).get(MAC) == 5000.0, "the silence is counted from now, not from the first boot"
    assert l2sense.note_hello(conn, MAC, None, now=5000.0 + GRACE)[0].state == "not_checked"


def test_the_console_says_the_two_verdicts_in_words():
    assert say.VERDICT_HE["pending"] == "עוד לא נמדד" and say.VERDICT_HE["not_checked"] == "לא נבדק"
