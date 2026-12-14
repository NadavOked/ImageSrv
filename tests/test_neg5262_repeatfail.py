"""#5262 -- בקרה שלילית ל-`server/brain/repeatfail.py` (B61): סדר הגלים (הישן לפי הזמן הראשון שלו, לא האחרון), גבול הקריאה,
מה ש-`streak` עושה עם היסטוריה ריקה או עם גל חדש בלי סיבה, וכמה גלים נרשמים בראיות. הטסטים הקיימים עוברים דרך `cause.judge`.
"""

from __future__ import annotations

import pytest
from server import db
from server.brain import memory
from server.brain import repeatfail as R

MAC = "78:ac:c0:9b:11:c2"
SERIAL = "SN-5262"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "rf.db")
    c.execute("PRAGMA foreign_keys = OFF")
    return c


def _at(n: int) -> str:
    return f"2026-11-15T10:{n // 60:02d}:{n % 60:02d}+00:00"


def _k9(conn, wave, n, verdict="DRIVE", serial=SERIAL):
    return memory.record(conn, mode="shadow", rule="K9", point="D11", action="FAIL_CAUSE", verdict=verdict, reason="x",
                         round_id=wave, entity=("disk", serial), at=_at(n))


def _part(conn, wave, n, failed=0, serial=SERIAL):
    conn.execute("INSERT INTO port_history (session_id, mac, port, serial, cable_fail, at, failed) VALUES (?,?,?,?,?,?,?)",
                 (wave, MAC, 3, serial, 0, _at(n), failed))
    conn.commit()


# --- waves: הסדר --------------------------------------------------------------------------------------------------


def test_a_wave_is_placed_by_its_first_row_and_not_by_its_last(conn):
    _k9(conn, "w1", 10)
    _k9(conn, "w1", 50)                      # the same wave reports again much later
    _k9(conn, "w2", 30)
    assert [w for w, _ in R.waves(conn, SERIAL)] == ["w2", "w1"], "w1 began at 10, before w2 (30)"


def test_a_wave_is_placed_by_its_participation_row_when_that_is_the_earlier_one(conn):
    _part(conn, "w1", 10)
    _k9(conn, "w1", 50)
    _k9(conn, "w2", 30)
    assert [w for w, _ in R.waves(conn, SERIAL)] == ["w2", "w1"]


def test_the_cause_is_the_most_specific_of_the_wave(conn):
    _k9(conn, "w1", 10, "UNCLASSIFIED")
    _k9(conn, "w1", 11, "DRIVE")
    _k9(conn, "w1", 12, "LINK")
    _k9(conn, "w2", 20, "UNCLASSIFIED")
    _part(conn, "w3", 30)
    assert R.waves(conn, SERIAL) == [("w3", None), ("w2", "UNCLASSIFIED"), ("w1", "LINK")]


def test_only_the_newest_two_hundred_rows_of_each_kind_are_read(conn):
    assert R.LIMIT == 200
    for n in range(201):
        _k9(conn, f"k{n:03d}", n)
    assert len(R.waves(conn, SERIAL)) == 200
    for n in range(201):
        _part(conn, f"p{n:03d}", 1000 + n, serial="OTHER")
    assert len(R.waves(conn, "OTHER")) == 200


# --- streak ----------------------------------------------------------------------------------------------------------


def test_no_history_and_a_new_wave_without_a_cause_are_no_streak():
    assert R.streak([]) == (None, [])
    assert R.streak([("w2", None), ("w1", "DRIVE"), ("w0", "DRIVE")]) == (None, [])


def test_the_streak_is_the_cause_of_the_newest_wave_and_the_waves_that_share_it():
    assert R.streak([("w3", "DRIVE"), ("w2", "DRIVE"), ("w1", "LINK"), ("w0", "DRIVE")]) == ("DRIVE", ["w3", "w2"])
    assert R.streak([("w2", "DRIVE"), ("w1", "LINK")]) == ("DRIVE", ["w2"])


# --- observe ---------------------------------------------------------------------------------------------------------


def _fill(conn, count, cause="DRIVE"):
    for n in range(count):
        _k9(conn, f"w{n:02d}", n, cause)


def test_nothing_is_recorded_without_a_serial_or_a_wave(conn):
    _fill(conn, 4)
    assert R.observe(conn, None, MAC, "w03", repeats=3) is None
    assert R.observe(conn, "", MAC, "w03", repeats=3) is None
    assert R.observe(conn, SERIAL, MAC, None, repeats=3) is None
    assert R.observe(conn, SERIAL, MAC, "", repeats=3) is None
    assert memory.decisions(conn, rule="B61", limit=10) == []


def test_a_wave_that_has_no_row_yet_builds_nothing(conn):
    _fill(conn, 4)
    assert R.observe(conn, SERIAL, MAC, "w99", repeats=3) is None


def test_the_evidence_names_at_most_ten_waves_but_counts_all_of_them(conn):
    _fill(conn, 12)
    assert R.observe(conn, SERIAL, MAC, "w11", repeats=3) is not None
    [row] = memory.decisions(conn, kind="disk", key=SERIAL, rule="B61", limit=5)
    waves = [e for e in row["evidence"] if e.startswith("wave=")]
    assert waves == [f"wave=w{n:02d}" for n in range(11, 1, -1)]
    assert "waves=12" in row["evidence"] and "fail_repeats=3" in row["evidence"]
    assert "(DRIVE)" in row["reason"] and "12 הגלים" in row["reason"]


def test_the_same_wave_and_cause_is_recorded_once(conn):
    _fill(conn, 4)
    assert R.observe(conn, SERIAL, MAC, "w03", repeats=3) is not None
    assert R.observe(conn, SERIAL, MAC, "w03", repeats=3) is None
    assert len(memory.decisions(conn, kind="disk", key=SERIAL, rule="B61", limit=5)) == 1


def test_a_run_one_short_of_the_threshold_says_nothing(conn):
    _fill(conn, 2)
    assert R.observe(conn, SERIAL, MAC, "w01", repeats=3) is None
    _k9(conn, "w02", 2)
    assert R.observe(conn, SERIAL, MAC, "w02", repeats=3) is not None
