"""#5291 (hardening, Low): what the agent reports it applied (`applied_direct`, `applied_wait`, `fill_applied`, #5103) reaches a decision's
`evidence_json` only as numbers that passed the check and as field names from a closed list -- never as the agent's own text, and never longer than
`oldmatch.NOTE_MAX`.

Before: `silence_applied` wrote `raw.get("poll_s")` as it came (`silence_matches` answers `False` the moment ONE field is a differing whole
number, without looking at the other), and `note_applied` / `Fill._applied` joined every list whose items were `int` or `str`, with the
agent's key names. A 60 KB string with a newline and an HTML tag landed in the evidence of an audit row. The comparison itself is not
changed here (`old_match`, `silence_matches` keep their tests in test_brain_applied_report_5103.py): only what is kept.
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.brain import fill, ingest, memory, oldmatch, veto, waitceil

MAC = "aa:bb:cc:00:51:91"
MIB = 1024 * 1024
TODAY = {field: c.value for field, c in waitceil.CEILINGS.items()}
JUNK = "x" * 5000
TAG = "<img src=x onerror=alert(1)>\nFAKE "


@pytest.fixture(autouse=True)
def _forget():
    veto.forget()
    waitceil.forget()
    getattr(ingest, "_silence_rows", {}).clear()   # getattr: the negative control (the code before #5103) has no such table, and must fail on the value, not ERROR in this fixture
    yield
    veto.forget()
    waitceil.forget()
    getattr(ingest, "_silence_rows", {}).clear()   # getattr: the negative control (the code before #5103) has no such table, and must fail on the value, not ERROR in this fixture


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "brain.db")


def _rows(conn, rule):
    return memory.decisions(conn, rule=rule, limit=64)


def _notes(row) -> list[str]:
    return [e for e in row["evidence"] if isinstance(e, str) and e.startswith("agent_reported")]


def _stored(conn, rule) -> int:
    """The bytes of the evidence as the database holds them (what a reader of the audit row gets)."""
    return conn.execute("SELECT length(evidence_json) FROM brain_decisions WHERE rule = ?", (rule,)).fetchone()[0]


def _full(**over) -> dict:
    rep = {f: [v, v, "o"] for f, v in TODAY.items()}
    rep.update(over)
    return rep


# --- the pure renderers ---------------------------------------------------------------------------------------------------


# getattr: on the code without the constant (the negative control) the file must still be collected, so the tests fail on the value
_MAX = getattr(oldmatch, "SHOWN_INT_MAX", 10**9)


@pytest.mark.parametrize("value,want", [(3, "3"), (86400, "86400"), (_MAX, str(_MAX)),
                                        (_MAX + 1, "?"), (10**40, "?"), (0, "?"), (-5, "?"), (True, "?"), (3.0, "?"),
                                        ("3", "?"), (JUNK, "?"), (None, "?"), ([3], "?")])
def test_a_number_is_shown_only_when_it_is_a_whole_positive_one_in_range(value, want):
    assert oldmatch.shown_int(value) == want


@pytest.mark.parametrize("value,want", [([30, 12, "b"], "30/12/b"), ([30, 30, "o"], "30/30/o")])
def test_a_reported_triple_is_shown_as_its_two_numbers_and_its_source(value, want):
    assert oldmatch.shown(value) == want


@pytest.mark.parametrize("value", [[30, 30, "x"], [30, 30, JUNK], [JUNK, 30, "o"], [30, 30], [30, 30, "o", 1], [10**40, 30, "o"], "30", None, 7,
                                   [True, 30, "o"], [30, 30, "b" * 5000]])
def test_any_other_shape_is_a_question_mark_and_never_the_agents_text(value):
    assert oldmatch.shown(value) == "?"


def test_the_note_is_cut_to_the_cap():
    note = oldmatch.note_of("agent_reported", ["a=" + "1" * 5000])
    assert len(note) == oldmatch.NOTE_MAX and note.startswith("agent_reported: a=111")


def test_the_longest_honest_report_fits_the_cap_whole():
    """Seventeen ceilings of the widest numbers the agent holds: the cap does not cut real evidence."""
    widest = {f: [oldmatch.SHOWN_INT_MAX, oldmatch.SHOWN_INT_MAX, "b"] for f in TODAY}
    note = oldmatch.note_of("agent_reported(own/applied/src)", (f"{k}={oldmatch.shown(widest[k])}" for k in sorted(TODAY)))
    assert len(note) < oldmatch.NOTE_MAX and note.count("/b") == len(TODAY), (len(note), len(TODAY))


# --- B3669c ---------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("poll", [JUNK, TAG + "A" * 60000, {"a": JUNK}, [JUNK], 10**40])
def test_a_text_in_the_poll_of_a_report_that_is_already_a_mismatch_never_reaches_the_evidence(conn, poll):
    ingest.silence_shadow(conn, "R-1", "T-1")
    assert ingest.silence_applied(conn, "T-1", {"miss_limit": 999, "poll_s": poll}) is False, "the comparison is unchanged: one differing value is a mismatch"
    [row] = _rows(conn, "B3669c")
    assert row["matched"] == 0
    assert _notes(row) == ["agent_reported: miss_limit=999 poll_s=?"], row["evidence"]
    assert _stored(conn, "B3669c") < 2000, "not the 60 KB the agent sent"


def test_the_honest_silence_report_is_still_kept_as_it_was(conn):
    ingest.silence_shadow(conn, "R-1", "T-1")
    assert ingest.silence_applied(conn, "T-1", {"miss_limit": 30, "poll_s": 2}) is True
    assert _notes(_rows(conn, "B3669c")[0]) == ["agent_reported: miss_limit=30 poll_s=2"]


# --- K-WAIT ---------------------------------------------------------------------------------------------------------------


def test_a_wait_report_with_text_in_the_values_and_in_the_keys_keeps_only_the_numbers_and_the_decided_names(conn):
    waitceil.decide(conn, MAC, "cloner")
    report = _full(helper_s=[99, 99, "o"], discard_s=[JUNK, 1, "o"], line_ask_s=[1, TAG * 500, "o"], nvme_s=[5, 5, JUNK])
    report["evil_" + "k" * 5000] = [1, 1, "o"]
    report["<b>"] = [1, 1, "o"]
    assert waitceil.note_applied(conn, MAC, report) is False, "the comparison is unchanged: helper_s differs"
    [row] = _rows(conn, "K-WAIT")
    [note] = _notes(row)
    assert "helper_s=99/99/o" in note and "discard_s=?" in note and "line_ask_s=?" in note and "nvme_s=?" in note, note
    assert "xxxxx" not in note and "<" not in note and "FAKE" not in note and "evil" not in note, note
    assert len(note) <= oldmatch.NOTE_MAX and _stored(conn, "K-WAIT") < 4000


def test_the_honest_wait_report_is_still_kept_with_every_ceiling(conn):
    waitceil.decide(conn, MAC, "cloner")
    assert waitceil.note_applied(conn, MAC, _full(helper_s=[30, 12, "b"])) is True
    [note] = _notes(_rows(conn, "K-WAIT")[0])
    assert "helper_s=30/12/b" in note and all(f"{field}=" in note for field in set(TODAY) - set(waitceil.DERIVED)), note


# --- K-FILL ---------------------------------------------------------------------------------------------------------------


def _fa(**over) -> dict:
    return {"part": 3, "bad_max": [3, 3, "o"], "word_s": [6, 6, "o"], "ceiling_mibps": [100, 100, "o"], **over}


def _observe(brain, conn, applied):
    targets = [{"dev": "sda", "serial": "A1", "state": "writing", "rejoin": {"part": 3, "missing": 30, "chunks": 18254, "away_s": 2},
                "fill_applied": applied}, {"dev": "sdb", "serial": "A2", "state": "done"}]
    body = {"session_id": "W-5291", "mac": MAC, "state": "writing", "targets": targets}
    return brain.observe(conn, {"id": "R-5291"}, MAC, body, mode="shadow", round_drawers=3)


def test_a_fill_report_with_text_in_a_value_and_in_a_key_keeps_only_the_three_limits_as_numbers(conn):
    applied = _fa(bad_max=[5, 5, "o"], word_s=[JUNK, 1, "o"])
    applied["evil_" + "k" * 5000] = [1, 1, "o"]
    applied[TAG] = [1, 1, "o"]
    _observe(fill.Brain(), conn, applied)
    [row] = _rows(conn, "K-FILL")
    assert row["matched"] == 0, "bad_max 5 against the brain's: the comparison is unchanged"
    [note] = _notes(row)
    assert note == "agent_reported(own/applied/src): bad_max=5/5/o ceiling_mibps=100/100/o word_s=?", note
    assert _stored(conn, "K-FILL") < 4000


def test_the_honest_fill_report_is_still_kept(conn):
    _observe(fill.Brain(), conn, _fa())
    [note] = _notes(_rows(conn, "K-FILL")[0])
    assert note == "agent_reported(own/applied/src): bad_max=3/3/o ceiling_mibps=100/100/o word_s=6/6/o"


def test_the_fields_the_evidence_shows_are_exactly_the_fields_old_match_reads():
    plan = fill.Plan("FEW", fill.NEIGHBOR, ("sdb",), 100 * MIB, 100 * MIB, "r")
    lim = fill.limits(plan)
    own = {"bad_max": lim.bad_max, "word_s": lim.word_s, "ceiling_mibps": lim.ceiling_bps // MIB}
    whole = {f: [own[f], own[f], "o"] for f in fill.APPLIED_FIELDS}
    assert set(own) == set(fill.APPLIED_FIELDS) and fill.old_match(lim, whole) is True
    for field in fill.APPLIED_FIELDS:
        assert fill.old_match(lim, {k: v for k, v in whole.items() if k != field}) is None, field
    assert json.dumps(sorted(fill.APPLIED_FIELDS)) == json.dumps(["bad_max", "ceiling_mibps", "word_s"])
