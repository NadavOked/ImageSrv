"""Coverage of the failure paths of the brain's shadow writers (batch 1216-g).

Every writer here is documented as "never throws": a brain that fell must not stop a boot trace, a WoL clock, a wave or a
repair. Each test makes the storage layer fail and checks the three things the contract promises: no exception, the
documented neutral answer, and an error line in the `imagesrv.brain` log (a failure is visible, not silently folded).
"""

from __future__ import annotations

import logging

import pytest

from server import db
from server.brain import ceilings, learnrules, memory, repairrule, veto, wolrule, writerate

MAC = "78:ac:c0:9b:11:c2"


def _boom(*_a, **_k):
    raise RuntimeError("storage fell")


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


@pytest.fixture()
def failing_record(monkeypatch):
    monkeypatch.setattr(memory, "record", _boom)


def _brain_errors(caplog):
    return [r for r in caplog.records if r.name == "imagesrv.brain" and r.levelno >= logging.ERROR]


def test_learnrules_boot_slow_fall_is_no_row_and_a_log_line(conn, failing_record, caplog):
    assert learnrules.note_boot_slow(conn, MAC, "grub", 30.0, 10.0, 5) is None
    assert any(MAC in r.getMessage() for r in _brain_errors(caplog))


def test_learnrules_disk_bound_fall_is_no_row_and_a_log_line(conn, failing_record, caplog):
    assert learnrules.note_disk_bound(conn, "rnd_x", 0.5, 25.0, 80.0) is None
    assert any("rnd_x" in r.getMessage() for r in _brain_errors(caplog))


def test_learnrules_working_storage_still_returns_a_row_id(conn):
    # the control of the two tests above: the same call without the fall writes a row
    if veto.mode(conn) == "off":
        pytest.skip("brain switch is off in this fixture")
    assert isinstance(learnrules.note_boot_slow(conn, MAC, "grub", 30.0, 10.0, 5), int)


def test_wolrule_resend_fall_is_no_row_and_a_log_line(conn, failing_record, caplog):
    assert wolrule.note_resend(conn, MAC, 120.0, 50.0, None) is None
    assert any(MAC in r.getMessage() for r in _brain_errors(caplog))


def test_wolrule_no_wake_fall_is_no_row_and_a_log_line(conn, failing_record, caplog):
    assert wolrule.note_no_wake(conn, MAC, 4) is None
    assert any(MAC in r.getMessage() for r in _brain_errors(caplog))


@pytest.mark.parametrize("item,expected", [("part=abc", None), ("part=", None), ("part=7", 7), ("round=3", None)])
def test_repairrule_evidence_int_reads_only_real_numbers(item, expected):
    assert repairrule._evidence_int({"evidence": [item]}, "part") == expected


def test_repairrule_evidence_int_without_evidence_is_none():
    assert repairrule._evidence_int({}, "part") is None
    assert repairrule._evidence_int({"evidence": None}, "part") is None


def test_repairrule_settle_fall_is_zero_and_a_log_line(conn, monkeypatch, caplog):
    monkeypatch.setattr(memory, "fill_matched_rows", _boom)
    assert repairrule.settle(conn, "rnd_x") == 0
    assert any("rnd_x" in r.getMessage() for r in _brain_errors(caplog))


def test_writerate_settle_match_fall_is_none_and_the_decision_is_untouched(conn, monkeypatch, caplog):
    monkeypatch.setattr(memory, "fill_matched_row", _boom)
    call = writerate.BaseCall("K-WRITE", "p", "a", "v", "rnd_x", "r", kbps=40_000, row=9)
    assert writerate.settle_match(conn, call, 40_000, "LEARNED") is None
    assert any("9" in r.getMessage() for r in _brain_errors(caplog))
    assert call.kbps == 40_000


def test_ceilings_wave_shadow_fall_does_not_stop_the_broadcast(conn, monkeypatch, caplog):
    monkeypatch.setattr(veto, "mode", lambda c: "shadow")
    monkeypatch.setattr(memory, "record", _boom)
    ceilings.wave_shadow(conn, "wave_x", max_wait=300, start_timeout=180, lost_s=60)
    assert any("wave_x" in r.getMessage() for r in _brain_errors(caplog))


def test_line_settle_objectives_fall_is_zero_and_a_log_line(monkeypatch, caplog):
    from server.brain import line

    class Dead:
        def execute(self, *_a, **_k):
            raise RuntimeError("db fell")

    monkeypatch.setattr(line, "_decided", {"rnd_dead"})
    monkeypatch.setattr(line, "_settled", set())
    assert line.settle_objectives(Dead()) == 0
    assert any("B38" in r.getMessage() for r in _brain_errors(caplog))
    assert "rnd_dead" not in line._settled, "a round whose read fell is not marked settled"
