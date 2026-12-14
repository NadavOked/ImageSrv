"""#5292 -- K4 (`server/brain/integrity.py`): `readback`, `dev` and `state` of a target are read from closed lists.

What the agent reports for a target went into the audit row as it came: `readback` was any string
(`f"readback={t.readback}"`, no list and no length), and `dev` and `state` the same (`mac/dev/serial` is the name of
every decision). Measured on main `1f2797de5`: `readback='X'*60000` gave one evidence line of 60,009 characters.

What is covered: a value outside the list is written as the fixed mark `unrecognized` (never dropped, never `None`,
never the sender's text), the verdict does not change (not a positive proof: COULD_NOT_VERIFY), the agent's real
values pass untouched, and the raw text goes to the server log only. NOT covered: the console's rendering of the
audit row (JSON, escaped there already), and the body-size ceiling of `POST /progress` (separate, unmeasured).
"""

from __future__ import annotations

import logging

import pytest

from server.brain import integrity as I
from server.brain.integrity import integrity

MARK = "unrecognized"            # the literal, so a missing constant is a failure of behaviour and not of collection
HTML = '<img src=x onerror=alert(1)>\nsecond line'
CEILING = 200                    # an evidence line, characters: the longest legitimate one is far below it


def one(raw: dict, *, closed: bool = True):
    t = I.target("aa:bb:cc:dd:ee:ff", {"dev": "sda", "serial": "S1", "state": "done", **raw}, closed=closed)
    return t, integrity((t,))[0]


@pytest.mark.parametrize("foreign", ["X" * 5000, "X" * 60000, HTML, "VERIFIED", "verified ", "", "ok", "sampled|x"])
def test_a_readback_outside_the_list_is_a_fixed_mark_and_stays_not_a_proof(foreign):
    t, d = one({"readback": foreign})
    assert t.readback == MARK, "a foreign value is neither dropped nor None nor the sender's text"
    assert f"readback={MARK}" in d.evidence
    assert d.verdict == I.COULD_NOT_VERIFY
    assert all(len(line) < CEILING for line in d.evidence) and len(d.reason) < CEILING and len(d.target) < CEILING
    assert "<img" not in repr(d) and "XXXX" not in repr(d)


@pytest.mark.parametrize("value, verdict", [("verified", I.VERIFIED_OK), ("sampled", I.SAMPLED_OK),
                                            ("unverified", I.COULD_NOT_VERIFY),
                                            ("evidence_unreadable", I.COULD_NOT_VERIFY)])
def test_the_agents_own_readback_values_pass_through_untouched(value, verdict):
    t, d = one({"readback": value})
    assert t.readback == value and f"readback={value}" in d.evidence and d.verdict == verdict


def test_a_missing_readback_is_still_none_and_a_foreign_one_is_not_the_same_thing():
    t, d = one({})
    assert t.readback is None and "readback=None" in d.evidence
    assert one({"readback": 7})[0].readback is None, "not a string: not reported, as before"
    assert one({"readback": "x"})[0].readback == MARK


@pytest.mark.parametrize("dev", ["X" * 60000, HTML, "sd a", "a/b", "sda\n", "d" * 49])
def test_a_dev_outside_the_name_shape_is_the_mark_and_the_decision_name_stays_short(dev):
    t, d = one({"dev": dev})
    assert t.dev == MARK and d.target == f"aa:bb:cc:dd:ee:ff/{MARK}/S1"
    assert all(len(line) < CEILING for line in d.evidence)


@pytest.mark.parametrize("dev", ["sda", "nvme0n1", "mmcblk0", "vda", "sdb.1", "d" * 48])
def test_the_real_device_names_pass(dev):
    assert one({"dev": dev})[0].dev == dev


def test_no_dev_is_the_old_question_mark_and_not_the_mark():
    assert one({"dev": None})[0].dev == "?" and one({"dev": ""})[0].dev == "?"


@pytest.mark.parametrize("state", ["X" * 60000, HTML, "DONE", "done ", ["done"], 5, {"a": 1}])
def test_a_closed_round_target_with_a_foreign_state_is_the_mark_and_not_a_proof(state):
    t, d = one({"state": state, "readback": "verified"})
    assert t.state == MARK and f"state={MARK}" in d.evidence and d.verdict == I.COULD_NOT_VERIFY
    assert all(len(line) < CEILING for line in d.evidence)


@pytest.mark.parametrize("state", ["waiting", "writing", "verifying", "naming", "staging", "capturing", "sending",
                                     "done", "failed", "partial", "cancelled"])
def test_the_known_states_pass(state):
    assert one({"state": state})[0].state == state


def test_the_open_round_rule_is_unchanged_a_foreign_state_is_not_judged_before_the_round_closes():
    for state in ("writing", HTML):
        assert I.target("m", {"dev": "sda", "state": state}, closed=False) is None
    assert one({"state": HTML}, closed=True)[0].state == MARK


def test_a_writer_left_in_a_closed_round_is_still_half_written():
    t, d = one({"state": "writing"})
    assert t.state == "writing" and d.verdict == I.HALF_WRITTEN


def test_the_raw_text_goes_to_the_server_log_cut_and_nowhere_else(caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.brain"):
        _, d = one({"readback": HTML + "Z" * 5000, "dev": "zz\n" + "D" * 300})
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "readback" in text and "<img" in text and "aa:bb:cc:dd:ee:ff" in text, "the operator can find who sent it"
    assert "Z" * 250 not in text and "D" * 250 not in text, "cut in the log too"
    assert "<img" not in repr(d)


def test_a_legitimate_report_writes_nothing_to_the_log(caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.brain"):
        one({"readback": "verified"})
    assert caplog.records == []
