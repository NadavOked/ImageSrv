"""#3497 slice 3a: `targets[].backlog_bytes` -- what a drawer still owes its disk, kept beside `have` (server side).

`rarest.plan` refuses a donor whose backlog is unknown, so until this number reaches the server every chunk is answered
"server" and the shadow `agree=` row would measure missing data. The agent's half (the C receiver writing the number,
`progress.sh` carrying it) is the next slice. Here: the contract of the field, a malformed one refused by name with the
earlier number kept, no word is `None` and never 0, and the real progress route taking the field.
"""

from __future__ import annotations

import pytest

from server.brain import havebook as hb
from test_have_3497 import body
from test_server_room import room_server  # noqa: F401 -- a fixture


def test_the_number_is_kept_per_drawer_and_the_newest_replaces_it():
    book = hb.HaveBook()
    book.note("ses_1", "m1", body({"dev": "sda", "backlog_bytes": 4_000_000}, {"dev": "sdb", "backlog_bytes": 0}), now=10.0)
    book.note("ses_1", "m1", body({"dev": "sda", "backlog_bytes": 1_000_000}), now=12.0)
    assert book.backlog_aged("ses_1", "m1", "sda", now=13.0) == (1_000_000, 1.0)
    assert book.backlog_aged("ses_1", "m1", "sdb", now=13.0) == (0, 3.0), "0 said by the drawer is 0: it is idle"


def test_a_drawer_that_said_nothing_is_none_never_idle():
    book = hb.HaveBook()
    book.note("ses_1", "m1", body({"dev": "sda", "bytes_written": 5}), now=1.0)
    assert book.backlog_aged("ses_1", "m1", "sda", now=1.0) is None
    assert book.backlog_aged("ses_1", "other", "sda", now=1.0) is None


def test_a_number_that_is_too_old_is_not_used():
    book = hb.HaveBook()
    book.note("ses_1", "m1", body({"dev": "sda", "backlog_bytes": 7}), now=1.0)
    assert book.backlog_aged("ses_1", "m1", "sda", now=40.0, max_age_s=30.0) is None
    assert book.backlog_aged("ses_1", "m1", "sda", now=20.0, max_age_s=30.0) == (7, 19.0)


@pytest.mark.parametrize("value", [-1, 1.5, "100", None, True, hb.BACKLOG_LIMIT + 1])
def test_a_field_that_is_not_a_byte_count_is_refused_by_name_and_the_earlier_number_is_kept(value):
    book = hb.HaveBook()
    book.note("ses_1", "m1", body({"dev": "sda", "backlog_bytes": 5}), now=1.0)
    problems = book.note("ses_1", "m1", body({"dev": "sda", "backlog_bytes": value}), now=2.0)
    assert len(problems) == 1 and problems[0].startswith("sda: backlog_bytes"), problems
    assert book.backlog_aged("ses_1", "m1", "sda", now=2.0) == (5, 1.0)


def test_it_does_not_need_a_have_and_a_bad_one_does_not_cost_the_have():
    book = hb.HaveBook()
    problems = book.note("ses_1", "m1", body({"dev": "sda", "backlog_bytes": "x", "have": [{"part": 2, "ranges": [[0, 3]]}]}), now=1.0)
    assert len(problems) == 1 and book.get("ses_1", "m1", "sda", 2, now=1.0) is not None
    book.note("ses_1", "m1", body({"dev": "sdb", "backlog_bytes": 9}), now=1.0)         # no have at all: still kept
    assert book.backlog_aged("ses_1", "m1", "sdb", now=1.0) == (9, 0.0)


def test_a_target_with_a_number_and_no_dev_is_refused_by_name():
    book = hb.HaveBook()
    assert book.note("ses_1", "m1", {"targets": [{"backlog_bytes": 5}]}, now=1.0) == ["a target with a backlog_bytes has no dev"]


def test_a_finished_round_and_a_full_book_are_forgotten(monkeypatch):
    book = hb.HaveBook()
    book.note("ses_1", "m1", body({"dev": "sda", "backlog_bytes": 1}), now=1.0)
    book.note("ses_2", "m1", body({"dev": "sda", "backlog_bytes": 2}), now=1.0)
    book.drop_round("ses_1")
    assert book.backlog_aged("ses_1", "m1", "sda", now=1.0) is None and book.backlog_aged("ses_2", "m1", "sda", now=1.0) == (2, 0.0)
    monkeypatch.setattr(hb, "MAX_ROWS", 2)
    for n in range(4):
        book.note("ses_3", "m1", body({"dev": f"sd{n}", "backlog_bytes": n}), now=2.0 + n)
    assert book.backlog_aged("ses_3", "m1", "sd0", now=9.0) is None and book.backlog_aged("ses_3", "m1", "sd3", now=9.0) is not None


def test_the_progress_route_keeps_the_number_and_a_bad_one_does_not_fail_the_report(room_server):
    from test_chunk_delta_2533 import _wave                               # noqa: PLC0415 -- the same room, the same wave
    from test_server_room import CLONER1                                  # noqa: PLC0415
    ctx, wave = room_server["ctx"], _wave(room_server)

    def progress(value):
        target = {"dev": "sda", "bytes_written": 10, "bytes_total": 100, "state": "writing", "backlog_bytes": value}
        return room_server["anon"].post("/api/v1/agent/progress", json={
            "session_id": wave, "mac": CLONER1, "state": "writing", "targets": [target]})

    answer = progress(8_388_608)
    assert answer.status_code == 200 and answer.json()["ok"] is True
    assert ctx.havebook.backlog_aged(wave, CLONER1, "sda")[0] == 8_388_608
    bad = progress("lots")
    assert bad.status_code == 200 and bad.json()["ok"] is True, "a number nobody acts on yet never fails the report"
    assert ctx.havebook.backlog_aged(wave, CLONER1, "sda")[0] == 8_388_608, "the earlier number is kept"
