"""#3124 (A-NET-05) -- how long each sender pass ran and how it ended is in the journal.

`chunk_pass_rates` says what a pass was ASKED (kbps, write_kbps). Nothing said what it took: `_send_pass` measured
the time only of the first pass and kept it in a total. Now every pass leaves one `chunk_pass_done` line per
(session, part, pass): the file, the pass, the seconds and the sender's exit code. A time that was not measured
says "לא נמדד" and an exit code that was not read says "לא נקרא" -- never 0.

Negative control: chunkpass.py, chunksend.py and journal_he.py back to main -- no line, and the engine test fails
on the missing event.
"""

from __future__ import annotations

from server.console import journal_he
from server.rounds import chunkpass

from test_chunksend_2533 import rig, wait_for     # noqa: F401 -- rig is a fixture


def _log() -> tuple[chunkpass.PassLog, list[tuple[str, str, str]]]:
    said: list[tuple[str, str, str]] = []
    return chunkpass.PassLog(lambda e, d, s: said.append((e, d, s)), 1.0), said


def test_a_pass_says_its_seconds_and_its_code_once():
    passlog, said = _log()
    passlog.done("ses_1", 3, 2, "p3.img", 12.34, 0)
    passlog.done("ses_1", 3, 2, "p3.img", 99.0, 0)          # the same pass again: no second line
    assert said == [("chunk_pass_done", "p3.img, מעבר 2: השולח רץ 12.3 שניות, קוד יציאה 0", "ses_1")]


def test_a_time_or_a_code_that_was_not_read_is_not_a_number():
    passlog, said = _log()
    passlog.done("ses_1", 1, 1, "p1.img", None, None)
    assert said[0][1] == "p1.img, מעבר 1: השולח רץ לא נמדד, קוד יציאה לא נקרא"


def test_the_next_pass_and_the_next_part_each_have_their_line():
    passlog, said = _log()
    for part, rnd in ((1, 1), (1, 2), (2, 1)):
        passlog.done("ses_1", part, rnd, "f", 1.0, 0)
    assert len(said) == 3


def test_the_event_has_a_hebrew_label():
    assert "chunk_pass_done" in journal_he.EVENTS_HE


def test_the_engine_says_every_pass_it_ran(rig):
    engine = rig.make()
    rig.tell("a", 1, "listening", {"A1": []}, mbps=140)
    rig.tell("b", 1, "listening", {"B1": []}, mbps=120)
    rig.tell("c", 1, "listening", {"C1": []}, mbps=200)
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    assert wait_for(lambda: rig.named("chunk_pass_done"))
    [line] = rig.named("chunk_pass_done")[:1]
    assert "מעבר 1" in line and "קוד יציאה" in line, line
    assert engine is not None
