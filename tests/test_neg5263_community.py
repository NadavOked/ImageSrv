"""#5263 -- בקרה שלילית ל-`server/brain/community.py` (K-COMMUNITY): הספים (3 שרתים, 5 מדידות) על הקצה המדויק משני צדיו, היחס 0.7 על
הקצה, מילות הפסק והסיבה, וכל תנאי ההחזרה של `shadow`. מכל הערכים הנבדקים כאן, רק המספרים והמחרוזות נקבעים כאן עצמם ולא נקראים מהמודול
(קבוע שמוטציה שינתה לא יכול "להסתגל" לטסט).
"""

from __future__ import annotations

import logging

import pytest

from server import db
from server.brain import community, memory, veto

MODEL = "WDC WDS240G2G0A"
SERIAL = "WD-1234"


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    c = db.connect(tmp_path / "community.db")
    yield c
    veto.forget()


def _load(conn, model=MODEL, median=400, servers=5, samples=31, generated="2026-12-01T03:00:00Z"):
    conn.execute("INSERT OR REPLACE INTO community_models (model, median_mbps, servers, samples, generated, loaded_at, via)"
                 " VALUES (?, ?, ?, ?, ?, 't', 'console')", (model, median, servers, samples, generated))
    conn.commit()


def _decisions(conn):
    return list(reversed(memory.decisions(conn, kind="disk", key=SERIAL, rule="K-COMMUNITY", limit=50)))


def test_the_names_and_the_two_estimates():
    assert (community.RULE, community.ACTION, community.POINT) == ("K-COMMUNITY", "DISK_SLOW_PRIOR", "model_speed")
    assert (community.SLOW, community.OK) == ("COMMUNITY_SLOW", "COMMUNITY_OK")
    assert (community.MIN_SERVERS, community.MIN_SAMPLES) == (3, 5)


# --- prior: enough servers and measurements, else nothing ------------------------------------------------------------


@pytest.mark.parametrize("servers,samples,enough", [(3, 5, True), (2, 5, False), (3, 4, False), (4, 6, True), (2, 4, False), (100, 4, False),
                                                    (2, 100, False)])
def test_a_prior_needs_at_least_three_servers_and_five_measurements_and_both_edges_count(conn, servers, samples, enough):
    _load(conn, servers=servers, samples=samples)
    got = community.prior(conn, MODEL)
    assert (got is not None) is enough
    if enough:
        assert got == {"model": MODEL, "median_mbps": 400, "servers": servers, "samples": samples, "generated": "2026-12-01T03:00:00Z"}


def test_no_row_or_a_model_that_is_not_a_name_is_no_prior(conn):
    assert community.prior(conn, MODEL) is None
    _load(conn)
    assert community.prior(conn, "other model") is None and community.prior(conn, None) is None and community.prior(conn, "") is None


# --- verdict: the same 0.7 ratio ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("mbps,slow", [(279, True), (280, False), (281, False), (0, True), (400, False), (1000, False)])
def test_slower_than_seven_tenths_of_the_median_is_slow_and_the_edge_is_not(mbps, slow):
    row = {"model": MODEL, "median_mbps": 400, "servers": 5, "samples": 31}
    want, reason = community.verdict(mbps, row)
    assert want == ("COMMUNITY_SLOW" if slow else "COMMUNITY_OK")
    head = "איטי מהרגיל לדגם לפי הקהילה: " if slow else "בטווח הרגיל לדגם לפי הקהילה: "
    assert reason == (f"{head}{mbps} MB/s מול חציון הקהילה 400 MB/s ל-{MODEL} (5 שרתים, 31 מדידות). אין עדיין בסיס מקומי לדגם")


# --- shadow: what it records and when it says nothing ----------------------------------------------------------------------


def test_a_slow_disk_on_a_known_model_is_recorded_in_shadow_with_the_facts(conn):
    _load(conn)
    row_id = community.shadow(conn, MODEL, SERIAL, 200)
    assert isinstance(row_id, int)
    [d] = _decisions(conn)
    assert (d["mode"], d["rule"], d["action"], d["verdict"], d["point"]) == ("shadow", "K-COMMUNITY", "DISK_SLOW_PRIOR", "COMMUNITY_SLOW", "model_speed")
    assert (d["entity_kind"], d["entity_key"], d["id"]) == ("disk", SERIAL, row_id)
    assert d["evidence"][0] == "source=community"
    assert d["evidence"][1] == {"model": MODEL, "mbps": 200, "community_median_mbps": 400, "servers": 5, "samples": 31,
                                "file_generated": "2026-12-01T03:00:00Z", "slow_ratio": 0.7}
    assert d["outcome"].startswith("צל: האיטיות של הדיסק לא נקבעה לפי הקהילה") and d["outcome"].endswith("היא החלטה של נדב")


def test_a_fast_disk_is_recorded_as_ok(conn):
    _load(conn)
    community.shadow(conn, MODEL, SERIAL, 400)
    assert [d["verdict"] for d in _decisions(conn)] == ["COMMUNITY_OK"]


def test_the_same_reading_again_is_not_recorded_twice_but_a_change_is(conn):
    _load(conn)
    assert community.shadow(conn, MODEL, SERIAL, 200) is not None
    assert community.shadow(conn, MODEL, SERIAL, 200) is None
    assert community.shadow(conn, MODEL, SERIAL, 201) is not None       # same verdict, a different reason (the number is in it)
    assert community.shadow(conn, MODEL, SERIAL, 400) is not None       # a different verdict
    assert community.shadow(conn, MODEL, SERIAL, 400) is None
    assert [d["verdict"] for d in _decisions(conn)] == ["COMMUNITY_SLOW", "COMMUNITY_SLOW", "COMMUNITY_OK"]


def test_only_the_last_row_of_this_rule_and_action_decides_whether_it_is_unchanged(conn):
    _load(conn)
    community.shadow(conn, MODEL, SERIAL, 200)
    community.shadow(conn, MODEL, SERIAL, 400)
    assert community.shadow(conn, MODEL, SERIAL, 200) is not None, "the last row says OK: slow is a change again"
    community.shadow(conn, MODEL, "WD-other", 200)
    assert community.shadow(conn, MODEL, SERIAL, 200) is None, "another disk's rows are not this disk's"


def test_a_row_of_another_action_for_the_same_disk_is_not_the_last_say(conn):
    _load(conn)
    memory.record(conn, mode="shadow", rule="K-COMMUNITY", action="OTHER_ACTION", verdict="COMMUNITY_SLOW", reason="x", point="p",
                  evidence=[], entity=("disk", SERIAL), outcome="o")
    assert community.shadow(conn, MODEL, SERIAL, 200) is not None


@pytest.mark.parametrize("serial,mbps", [(None, 200), ("", 200), (5, 200), (SERIAL, None), (SERIAL, True), (SERIAL, False), (SERIAL, 200.0), (SERIAL, "200")])
def test_a_serial_or_a_reading_of_the_wrong_kind_says_nothing(conn, serial, mbps):
    _load(conn)
    assert community.shadow(conn, MODEL, serial, mbps) is None
    assert memory.decisions(conn, limit=5) == []


def test_without_enough_behind_the_number_or_when_off_nothing_is_recorded(conn):
    _load(conn, servers=2)
    assert community.shadow(conn, MODEL, SERIAL, 200) is None
    _load(conn)
    assert community.shadow(conn, "unknown model", SERIAL, 200) is None
    db.set_setting(conn, veto.SETTING, "off")
    assert community.shadow(conn, MODEL, SERIAL, 200) is None
    assert memory.decisions(conn, limit=5) == []


def test_a_failure_inside_is_logged_and_the_answer_is_nothing(conn, caplog, monkeypatch):
    _load(conn)
    monkeypatch.setattr(memory, "record", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        assert community.shadow(conn, MODEL, SERIAL, 200) is None
    assert any("DISK_SLOW_PRIOR of WD-1234 was not recorded" in r.getMessage() for r in caplog.records)


def test_a_failure_reading_the_last_row_is_logged_and_the_row_is_recorded(conn, caplog, monkeypatch):
    _load(conn)
    real = memory.decisions

    def broken(*a, **k):
        raise RuntimeError("cannot read")
    monkeypatch.setattr(memory, "decisions", broken)
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        assert community._unchanged(conn, SERIAL, "COMMUNITY_SLOW", "r") is False
    assert any("the last DISK_SLOW_PRIOR of WD-1234 was not read" in r.getMessage() for r in caplog.records)
    monkeypatch.setattr(memory, "decisions", real)
    assert community.shadow(conn, MODEL, SERIAL, 200) is not None


def test_only_the_last_twelve_rows_of_the_disk_are_looked_through_for_its_last_say(conn):
    _load(conn)
    community.shadow(conn, MODEL, SERIAL, 200)
    for n in range(12):
        memory.record(conn, mode="shadow", rule="K-COMMUNITY", action="OTHER_ACTION", verdict="x", reason=f"r{n}", point="p",
                      evidence=[], entity=("disk", SERIAL), outcome="o")
    assert community.shadow(conn, MODEL, SERIAL, 200) is not None, "the matching row is the thirteenth: past the window"
