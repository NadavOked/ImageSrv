"""#3661 (B22, אפיק #3653): מי מקבל שם בפס ייצור -- ההחלטה במוח (`server/brain/line.py`, `pick_name`), `rounds/prodline.py` מבצע.

עד כאן `prodline._free` ו-`_extra` בחרו לבד: השם השמור למגירה, הראשון בתור, או "אין מקום"
(`sum(לא נכשל) >= target`). ההכרעה (נדב 15/11) לא השתנתה ו**ההתנהגות זהה** -- הטסטים של `test_prodline_3181.py` עוברים כמות שהם;
מה שחדש: ההכרעה במקום אחד במוח, **מתבצעת בכל מצב** (גם `off`: שם אינו פעולה הרסנית), ונרשמת בשורה אחת לכל דיסק שנכנס באמצע
הסבב (`LINE` / B22 / `NAME`): `RESERVED_NAME`, `NEXT_IN_QUEUE`, `UNNAMED`, ו-`NO_ROOM` (פעם אחת לדיסק, לא כל 2 שניות).

**בקרה שלילית:** בבסיס אין `pick_name` ואין שורות B22; הטסטים נופלים על ה-assert של השורות ושל `line.pick_name`.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server import db                                                            # noqa: E402
from server.brain import line                                                    # noqa: E402
from server.rounds import prodline                                               # noqa: E402
from test_prodline_3181 import (FIRST, _nine, _open, _progress, _queue, _t, _wave)   # noqa: E402,F401
from test_server_room import CLONER1, CLONER2, cloner_hello, room, room_server   # noqa: E402,F401


def R(state, mac=None, port=None, name="LAB-X"):
    return {"state": state, "mac": mac, "port": port, "name": name}


def test_the_states_the_brain_reads_are_the_rounds_own():
    assert (line.QUEUED_ROW, line.RESERVED_ROW, line.FAILED_ROW) == (prodline.QUEUED, prodline.RESERVED, prodline.FAILED)
    assert prodline.FREE == (line.QUEUED_ROW,)


def test_the_name_kept_for_this_drawer_comes_before_the_queue_and_a_failed_disk_never_comes_back():
    rows = [R("failed", "m1", 2, "LAB-02"), R("reserved", "m1", 1, "LAB-10"), R("queued", None, None, "LAB-11")]
    got = line.pick_name(rows, "m1", 1, 3)
    assert (got.verdict, got.row["name"]) == (line.RESERVED_NAME, "LAB-10")
    other = line.pick_name(rows, "m1", 3, 3)            # a drawer with nothing kept: the first in the queue
    assert (other.verdict, other.row["name"]) == (line.NEXT_IN_QUEUE, "LAB-11")
    assert line.pick_name([R("failed", "m1", 2, "LAB-02")], "m1", 2, 3).verdict == line.UNNAMED   # its own name is never given again


def test_no_name_and_no_room_is_refused_and_a_failed_disks_room_is_unnamed():
    full = [R("writing"), R("writing"), R("failed")]
    assert line.pick_name(full, "m", 1, 3).verdict == line.UNNAMED          # 2 of 3 not failed: room for one
    assert line.pick_name([R("writing"), R("writing"), R("done")], "m", 1, 3).verdict == line.NO_ROOM
    assert line.pick_name([R("writing")], "m", 1, None).verdict == line.NO_ROOM   # the line is not read: no room is invented


def rows_of(rs, rule_action="NAME"):
    return [dict(r) for r in rs["ctx"].conn.execute(
        "SELECT * FROM brain_decisions WHERE rule = 'LINE' AND action = ? ORDER BY id", (rule_action,))]


def test_every_disk_that_comes_in_mid_round_has_a_decision_row_with_its_name(room_server):
    line.forget()
    _nine(room_server)
    assert _open(room_server["deploy"], 11, {"names": FIRST, "queue": _queue(2)}).status_code == 200
    wave = _wave(room_server)
    _progress(room_server, wave, CLONER1, [_t("sda", "A1", 1, "done", detached=True)])
    _progress(room_server, wave, CLONER1, [_t("sda", "A1", 1, "done", detached=True, removed=True)])
    got = _progress(room_server, wave, CLONER1, [_t("sda", "A1", 1, "done", removed=True), _t("sdf", "N1", 1, "writing")])
    assert got["production_line"]["names"]["N1"] == "LAB-10"
    got = _progress(room_server, wave, CLONER2, [_t("sdf", "Z1", 3, "writing")])        # a drawer with nothing kept: the queue
    assert got["production_line"]["names"]["Z1"] == "LAB-11"
    first, second = rows_of(room_server)
    assert (first["verdict"], first["point"], first["mode"], first["entity_kind"], first["entity_key"]) == ("RESERVED_NAME", "B22", "shadow", "disk", "N1")
    assert "name=LAB-10" in first["evidence_json"] and "serial=N1" in first["evidence_json"] and first["reason"].endswith("LAB-10")
    assert (second["verdict"], second["entity_key"]) == ("NEXT_IN_QUEUE", "Z1") and "name=LAB-11" in second["evidence_json"]


def test_a_disk_in_place_of_a_failed_one_is_unnamed_and_the_next_is_refused_once(room_server):
    line.forget()
    _nine(room_server)
    assert _open(room_server["deploy"], 10, {"names": FIRST, "queue": _queue(1)}).status_code == 200
    wave = _wave(room_server)
    _progress(room_server, wave, CLONER2, [_t("sdf", "Z1", 1, "writing")])
    _progress(room_server, wave, CLONER1, [_t("sdb", "A2", 2, "failed", error="I/O error")])
    both = [_t("sdb", "A2", 2, "failed", error="I/O error"), _t("sdh", "N2", 2, "writing")]
    got = _progress(room_server, wave, CLONER1, both)
    assert got["production_line"]["refused"] == [] and "N2" not in got["production_line"]["names"]
    for _ in range(3):                                   # the agent reports every 2 s: one row, not three
        got = _progress(room_server, wave, CLONER1, [*both, _t("sdi", "N3", 3, "writing")])
    assert got["production_line"]["refused"] == ["N3"]
    assert [(r["verdict"], r["entity_key"]) for r in rows_of(room_server)] == [
        ("NEXT_IN_QUEUE", "Z1"), ("UNNAMED", "N2"), ("NO_ROOM", "N3")]
    unnamed = rows_of(room_server)[1]
    assert "name=none" in unnamed["evidence_json"] and "נכתב בלי שם" in unnamed["reason"]


def test_off_still_decides_who_is_named_and_records_nothing(room_server):
    line.forget()
    db.set_setting(room_server["ctx"].conn, "brain_veto_mode", "off")
    _nine(room_server)
    assert _open(room_server["deploy"], 10, {"names": FIRST, "queue": _queue(1)}).status_code == 200
    wave = _wave(room_server)
    got = _progress(room_server, wave, CLONER2, [_t("sdf", "Z1", 1, "writing")])
    assert got["production_line"]["names"]["Z1"] == "LAB-10"
    assert rows_of(room_server) == []
