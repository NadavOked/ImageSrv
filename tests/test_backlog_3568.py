"""#3568 (slice, shadow): `targets[].backlog_bytes` -- the donor's own "write I still owe my disk", kept beside `have`.

Server half only. The agent does not send it yet (it lives inside `chunkcast recv`, C; the export and the proof that the
write is not slowed are bench work, needs:metal), so the book answers `None` = "nobody said" -- and `rarest.eligible`
turns `None` into "not a donor" (principle 5), never into "owes nothing"."""

from __future__ import annotations

from server.brain import havebook as hb
from server.brain import rarest


def body(*targets):
    return {"targets": list(targets)}


def test_a_said_backlog_is_kept_and_a_silent_one_is_none():
    book = hb.HaveBook()
    assert book.note("s1", "m1", body({"dev": "sda", "backlog_bytes": 4096}), now=1.0) == []
    assert book.backlog("s1", "m1", "sda", now=1.0) == 4096
    assert book.backlog("s1", "m1", "sdb", now=1.0) is None, "no word is not 'owes nothing'"
    book.note("s1", "m1", body({"dev": "sdb", "have": [{"part": 0, "ranges": [[0, 1]]}]}), now=1.0)
    assert book.backlog("s1", "m1", "sdb", now=1.0) is None, "a have without a backlog says nothing about it"


def test_zero_is_a_word_and_a_newer_report_replaces_the_older():
    book = hb.HaveBook()
    book.note("s1", "m1", body({"dev": "sda", "backlog_bytes": 9}), now=1.0)
    book.note("s1", "m1", body({"dev": "sda", "backlog_bytes": 0}), now=2.0)
    assert book.backlog("s1", "m1", "sda", now=2.0) == 0


def test_a_malformed_backlog_is_refused_by_name_and_the_earlier_one_stays():
    book = hb.HaveBook()
    book.note("s1", "m1", body({"dev": "sda", "backlog_bytes": 7}), now=1.0)
    for bad in (-1, "7", 1.5, True, None):
        problems = book.note("s1", "m1", body({"dev": "sda", "backlog_bytes": bad}), now=2.0)
        assert len(problems) == 1 and problems[0].startswith("sda:") and "backlog_bytes" in problems[0], bad
    assert book.backlog("s1", "m1", "sda", now=2.0) == 7


def test_too_old_a_word_is_none_and_a_finished_round_is_forgotten():
    book = hb.HaveBook()
    book.note("s1", "m1", body({"dev": "sda", "backlog_bytes": 7}), now=1.0)
    assert book.backlog("s1", "m1", "sda", now=100.0, max_age_s=6) is None
    book.drop_round("s1")
    assert book.backlog("s1", "m1", "sda", now=1.0) is None


def test_the_backlog_the_book_gives_decides_who_is_a_donor():
    book = hb.HaveBook()
    book.note("s1", "m1", body({"dev": "sda", "backlog_bytes": rarest.BACKLOG_MAX + 1}), now=1.0)
    book.note("s1", "m2", body({"dev": "sda", "backlog_bytes": 0}), now=1.0)
    def donor(mac):
        return rarest.Donor(mac=mac, have=((0, 3),), announce_age_s=1.0,
                            backlog_bytes=book.backlog("s1", mac, "sda", now=1.0))
    assert not rarest.eligible(donor("m1"), "m3"), "behind on its own disk"
    assert rarest.eligible(donor("m2"), "m3")
    assert not rarest.eligible(donor("m9"), "m3"), "never spoke: not 'owes nothing'"
