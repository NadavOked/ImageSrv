"""#3668: the mechanism of ``enforce`` for the verdict "busy" -- the switch (``brain_busy_mode``) stays off.

`tests/test_brain_busy_3668.py` proves the shadow: the existing chain decides and the brain records the same verdict. Here:

1. **The default is shadow, and shadow answers like the code.** With no setting, a wrong word, or an unreadable value, the
   answer is the existing chain's and the row is ``mode=shadow``. The mechanism does not move by itself.
2. **``enforce`` returns the brain's verdict.** The test makes the brain disagree with the code (the sensors say "free"; the
   brain says ``DEFER``), and ``busy_reason`` follows the brain only when the switch says ``enforce``.
3. **Same sensors, same answer.** On every scenario of the shadow test, ``enforce`` returns what the code returned (the
   brain's `decide` is the same chain), and the row says ``mode=enforce``.
4. **A brain that did not answer does not decide.** ``off`` (the setting, or ``brain_veto_mode=off``) is not read and not
   recorded; a recording that failed returns the existing code's answer. A sensor that raised still raises.

**Negative control:** see the body of the PR.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server import auto_reboot
from server.brain import busy, veto
from server.brain.gate_core import Reading
from server.db import set_setting

from test_brain_busy_3668 import SCENARIOS, Boom, conn, legacy_busy_reason, outcome_of, rows, world  # noqa: F401 -- `conn` is a fixture


SWITCH = "brain_busy_mode"          # a literal, not `busy.SETTING`: without the fix the tests fail on the answer, not on a missing name


def mode(conn, word):
    set_setting(conn, SWITCH, word)


@pytest.fixture(autouse=True)
def _forget():
    veto.forget()
    yield
    veto.forget()


@pytest.mark.parametrize("stored", [None, "garbage", "ENFORCE", ""], ids=["missing", "garbage", "upper", "empty"])
def test_the_switch_that_is_missing_or_unknown_is_shadow(conn, monkeypatch, stored):
    if stored is not None:
        mode(conn, stored)
    rt = world(monkeypatch, conn, db="סבב")
    monkeypatch.setattr(busy, "decide", lambda seen, **kw: Reading(busy.PROCEED, "המוח אומר פנוי", ()))
    assert auto_reboot.busy_reason(rt) == "סבב", "ברירת המחדל: הקוד הקיים מחליט"
    [row] = rows(conn)
    assert row["mode"] == "shadow"


def test_enforce_returns_the_verdict_of_the_brain_and_shadow_does_not(conn, monkeypatch):
    rt = world(monkeypatch, conn)                                   # every sensor says free
    monkeypatch.setattr(busy, "decide", lambda seen, **kw: Reading(busy.DEFER, "המוח: עסוק", ("sensor=test",)))
    assert auto_reboot.busy_reason(rt) is None                      # shadow: the code says free
    mode(conn, "enforce")
    assert auto_reboot.busy_reason(rt) == "המוח: עסוק"
    assert [r["mode"] for r in rows(conn)][0] == "enforce", rows(conn)[0]
    # and the other way: the code says busy, the brain says free
    rt = world(monkeypatch, conn, db="סבב")
    monkeypatch.setattr(busy, "decide", lambda seen, **kw: Reading(busy.PROCEED, "פנוי", ()))
    assert auto_reboot.busy_reason(rt) is None
    mode(conn, "shadow")
    assert auto_reboot.busy_reason(rt) == "סבב"


def test_an_undecided_verdict_is_a_refusal_in_its_own_words_not_free(conn, monkeypatch):
    mode(conn, "enforce")
    rt = world(monkeypatch, conn)
    monkeypatch.setattr(busy, "decide", lambda seen, **kw: Reading(busy.UNDECIDED, "לא כל החושים נקראו", ()))
    assert auto_reboot.busy_reason(rt) == "לא כל החושים נקראו"


@pytest.mark.parametrize("include_update", [True, False], ids=["with_update", "no_update"])
@pytest.mark.parametrize("name", [n for n in SCENARIOS if "raise" not in n])
def test_with_the_same_sensors_enforce_answers_what_the_code_answers(monkeypatch, conn, name, include_update):
    mode(conn, "enforce")
    rt = world(monkeypatch, conn, **SCENARIOS[name])
    want = outcome_of(lambda: legacy_busy_reason(rt, include_update=include_update))
    got = outcome_of(lambda: auto_reboot.busy_reason(rt, include_update=include_update))
    assert got == want, f"{name}: {got} במקום {want}"
    [row] = rows(conn)
    assert row["mode"] == "enforce" and "agree=1" in row["evidence"], row


def test_a_sensor_that_raised_still_raises_in_enforce(monkeypatch, conn):
    mode(conn, "enforce")
    rt = world(monkeypatch, conn, raises="streams")
    with pytest.raises(Boom):
        auto_reboot.busy_reason(rt)
    [row] = rows(conn)
    assert row["mode"] == "enforce" and row["verdict"] == "UNDECIDED"


@pytest.mark.parametrize("which", ["setting", "veto"])
def test_off_is_not_read_not_recorded_and_the_code_decides(monkeypatch, conn, which):
    if which == "setting":
        mode(conn, "off")
    else:
        mode(conn, "enforce")
        set_setting(conn, veto.SETTING, "off")
    rt = world(monkeypatch, conn, db="סבב")
    monkeypatch.setattr(busy, "decide", lambda seen, **kw: Reading(busy.PROCEED, "פנוי", ()))
    assert auto_reboot.busy_reason(rt) == "סבב"
    assert not rows(conn)


def test_a_brain_that_failed_to_record_does_not_decide(monkeypatch, conn):
    mode(conn, "enforce")
    rt = world(monkeypatch, conn, db="סבב")

    def broken(*args, **kwargs):
        raise RuntimeError("the memory is down")
    monkeypatch.setattr(busy.memory, "record", broken)
    assert auto_reboot.busy_reason(rt) == "סבב", "אין פסק של המוח: הקוד הקיים מחליט"
