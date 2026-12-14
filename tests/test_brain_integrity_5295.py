"""#5295 -- K4 (`server/brain/integrity.py`): `serial` and `error` of a target no longer reach the audit row raw.

Follow-up of #5292 (`readback`, `dev`, `state`). `serial` is part of the name of every decision (`mac/dev/serial`),
of its reason and of the memory key; `error` was written whole as `error=<text>`. Both were any string, with no length.

What is covered: a serial in the shape of a serial (printable ASCII, up to 128 characters -- also a long wwid with
spaces, the kind the cloners report) passes untouched; anything else counts as "no serial" (the identity key is not
guessed, and it does not join the cross-disk correlation) and the evidence says `serial=unrecognized`; `error` is
MATCHED whole (the failure phrases are found even after the cut) and only the evidence line is cut; and the verdict
does not change for the values that exist today. NOT covered: the console's rendering of the audit row, and the
size ceiling of `POST /progress`.
"""

from __future__ import annotations

import logging

import pytest

from server.brain import integrity as I
from server.brain.integrity import integrity

MAC = "aa:bb:cc:dd:ee:ff"
CEILING = 400                        # an evidence line, characters: the cut is 300 plus a short note
HTML = '<img src=x onerror=alert(1)>\nsecond line'
WWID = "t10.ATA     APS-SL3N-512                            SICSD40302WL"       # the APS of a cloner, with spaces
READBACK_FAILED = "האימות אחרי הכתיבה נכשל"
NOT_RUN = "האימות אחרי הכתיבה לא רץ — אין ראיה שהדיסק שמר את מה שנכתב"
STOPPED = "הזרם נקטע לפני סופו"
FOUND = "מחיצה 1: " + READBACK_FAILED + " — הדיסק לא שמר את מה שנכתב"


def one(raw: dict, *, source_failure: str | None = None):
    t = I.target(MAC, {"dev": "sda", "serial": "S1", "state": "failed", **raw}, closed=True, source_failure=source_failure)
    return t, integrity((t,))[0]


@pytest.mark.parametrize("serial", ["S1", "WD-WCC4E1234567", "2", "eui.0025385b71b02b1a", WWID, "x" * 128, " padded "])
def test_a_serial_in_the_shape_of_a_serial_passes_untouched(serial):
    t, d = one({"serial": serial})
    assert t.serial == serial and d.target == f"{MAC}/sda/{serial}" and not t.serial_unrecognized
    assert "serial=unrecognized" not in d.evidence


@pytest.mark.parametrize("serial", ["S" * 60000, "x" * 129, HTML, "ab\x00cd", "tab\there", "דיסק-1", "é"])
def test_a_serial_outside_the_shape_is_no_serial_with_the_mark_in_the_evidence(serial):
    t, d = one({"serial": serial})
    assert t.serial is None and t.serial_unrecognized, "no identity key is guessed or kept"
    assert "serial=unrecognized" in d.evidence and d.target == f"{MAC}/sda/?"
    assert all(len(line) < CEILING for line in d.evidence) and len(d.reason) < CEILING
    assert "<img" not in repr(d) and "SSSS" not in repr(d)


def test_no_serial_and_a_foreign_one_are_told_apart():
    missing = one({"serial": None})[0]
    assert missing.serial is None and not missing.serial_unrecognized
    assert one({"serial": ""})[0].serial_unrecognized is False and one({"serial": 5})[0].serial_unrecognized is False


def test_a_foreign_serial_does_not_join_the_cross_disk_correlation():
    def target(serial):
        return I.target(MAC, {"dev": "sda", "serial": serial, "state": "failed",
                              "readback_failed_chunks": [{"partition": 1, "chunk_index": 7}]}, closed=True)

    def other(serial):
        return I.target("11:22:33:44:55:66", {"dev": "sdb", "serial": serial, "state": "failed",
                                              "readback_failed_chunks": [{"partition": 1, "chunk_index": 7}]}, closed=True)

    two_real = {d.verdict for d in integrity((target("A"), other("B")))}
    assert two_real == {I.SOURCE_FAILURE}, "the same chunk on two real disks: the source (unchanged)"
    one_foreign = {d.verdict for d in integrity((target("A"), other(HTML)))}
    assert one_foreign == {I.DISK_FAILURE}, "a disk whose identity is unknown is not a second disk"


# --- error: matched whole, cut only where it is written ------------------------------------------------------------------


@pytest.mark.parametrize("error", [FOUND, NOT_RUN, STOPPED, "מחיצה 2: הכתיבה נכשלה", ""])
def test_a_short_error_is_in_the_evidence_exactly_as_before(error):
    d = one({"error": error})[1]
    assert (f"error={error}" in d.evidence) == bool(error)
    assert not any(line.startswith("error=") for line in d.evidence) or f"error={error}" in d.evidence


def test_the_cut_is_at_300_and_says_how_much_was_cut():
    at = one({"error": "e" * 300})[1]
    assert "error=" + "e" * 300 in at.evidence, "exactly 300: whole, no note"
    over = one({"error": "e" * 301})[1]
    assert "error=" + "e" * 300 + "...(+1 chars)" in over.evidence
    huge = one({"error": "e" * 60000})[1]
    assert "error=" + "e" * 300 + "...(+59700 chars)" in huge.evidence
    assert all(len(line) < CEILING for line in huge.evidence)


@pytest.mark.parametrize("phrase, verdict", [(FOUND, I.DISK_FAILURE), (NOT_RUN, I.COULD_NOT_VERIFY),
                                             (STOPPED, I.HALF_WRITTEN)])
def test_the_verdict_is_decided_on_the_whole_error_even_when_the_phrase_is_after_the_cut(phrase, verdict):
    short = one({"error": phrase})[1]
    long = one({"error": "x" * 5000 + phrase})[1]
    assert short.verdict == long.verdict == verdict
    assert all(len(line) < CEILING for line in long.evidence)


def test_the_source_failure_match_is_on_the_whole_error_too():
    source = "מקור הזרם נכשל"
    short = one({"error": source}, source_failure=source)[1]
    long = one({"error": "x" * 5000 + source}, source_failure=source)[1]
    assert short.verdict == long.verdict == I.SOURCE_FAILURE
    assert all(len(line) < CEILING for line in long.evidence)


def test_the_target_keeps_the_whole_error_for_whoever_matches_it():
    assert len(one({"error": "x" * 5000})[0].error) == 5000


def test_the_raw_text_goes_to_the_server_log_cut_and_a_good_report_writes_nothing(caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.brain"):
        one({"serial": HTML + "Z" * 5000})
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "serial" in text and "<img" in text and MAC in text and "Z" * 250 not in text
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="imagesrv.brain"):
        one({"serial": WWID, "error": "e" * 5000})
    assert caplog.records == []
