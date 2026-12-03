"""#3497 / #3568, פרוסה ראשונה: `server/brain/rarest.plan` -- מי תורם למי (טהורה, במצב צל, לא מחוברת).

**בקרה שלילית:** `server/brain/rarest.py` הוא קובץ חדש, ולכן מוטציה (ראו ה-PR) ולא חזרה לבסיס: שורת הסדר
`key=lambda k: (rarity[k], k)` הופכת ל-`key=lambda k: k` -- הטסט `test_the_rarest_chunk_goes_first` נופל התנהגותית, והשאר עוברים.
"""

from __future__ import annotations

from server.brain import rarest
from server.brain.rarest import Donor, plan


def donor(mac, have, **kw):
    kw.setdefault("announce_age_s", 1.0)
    kw.setdefault("backlog_bytes", 0)
    kw.setdefault("load", 0.0)
    kw.setdefault("ok", 4)
    kw.setdefault("disk_ok", True)
    return Donor(mac=mac, have=have, **kw)


def chunks_of(picks, target):
    return [k for p in picks if p.target == target for lo, hi in p.chunks for k in range(lo, hi + 1)]


def test_the_rarest_chunk_goes_first():
    a, b = donor("a", ((0, 9),)), donor("b", ((5, 5),))        # chunk 5 has two holders, the rest only a
    assert chunks_of(plan({"t": ((3, 5),)}, [a, b]), "t") == [3, 4, 5]
    # chunks 3 and 4: one holder; chunk 0: two holders. 0 must come after 3 and 4, though 0 < 3.
    c = donor("c", ((0, 0),))
    picks = plan({"t": ((0, 0), (3, 4))}, [donor("a", ((0, 9),)), c])
    assert [p.chunks[0][0] for p in picks] == [3, 0]


def test_a_chunk_nobody_eligible_holds_goes_to_the_server():
    picks = plan({"t": ((7, 7),)}, [donor("a", ((0, 3),))])
    assert [(p.primary, p.backup) for p in picks] == [("server", None)]


def test_the_target_never_donates_to_itself():
    picks = plan({"a": ((1, 1),)}, [donor("a", ((1, 1),))])
    assert picks[0].primary == "server"


def test_stale_announce_or_unmeasured_backlog_is_not_eligible():
    old = donor("old", ((1, 1),), announce_age_s=rarest.HEALTH_TTL_S + 1)
    blind = donor("blind", ((1, 1),), backlog_bytes=None)
    slow = donor("slow", ((1, 1),), backlog_bytes=rarest.BACKLOG_MAX + 1)
    assert plan({"t": ((1, 1),)}, [old, blind, slow])[0].primary == "server"


def test_primary_is_the_best_score_and_backup_the_next():
    busy = donor("busy", ((1, 1),), load=0.9)
    idle = donor("idle", ((1, 1),), load=0.0)
    mid = donor("mid", ((1, 1),), load=0.4)
    p = plan({"t": ((1, 1),)}, [busy, idle, mid])[0]
    assert (p.primary, p.backup) == ("idle", "mid")


def test_unmeasured_signals_earn_nothing_and_a_recent_failure_halves():
    unknown = Donor("u", ((1, 1),), announce_age_s=1.0, backlog_bytes=0)
    assert rarest.score(unknown) == 0.0
    good = donor("g", ((1, 1),))
    failed = donor("f", ((1, 1),), fail_age_s=5.0)
    assert rarest.score(failed) == rarest.score(good) * rarest.FAIL_FACTOR
    assert rarest.score(donor("g2", ((1, 1),), fail_age_s=rarest.FAIL_QUIET_S + 1)) == rarest.score(good)


def test_window_caps_a_target_and_a_donor():
    a = donor("a", ((0, 99),))
    got = chunks_of(plan({"t": ((0, 99),)}, [a]), "t")
    assert len(got) == rarest.WINDOW_CHUNKS
    two = plan({"t1": ((0, 7),), "t2": ((0, 7),)}, [a])
    assert sum(1 for k in chunks_of(two, "t1") + chunks_of(two, "t2")) == 2 * rarest.WINDOW_CHUNKS
    assert sum(p.chunks[0][1] - p.chunks[0][0] + 1 for p in two if p.primary == "a") == rarest.WINDOW_CHUNKS


def test_endgame_doubles_only_the_last_chunks():
    a, b = donor("a", ((0, 99),)), donor("b", ((0, 99),))
    tail = plan({"t": ((90, 90 + rarest.ENDGAME_TAIL - 1),)}, [a, b])
    assert tail and all(p.double for p in tail)
    body = plan({"t": ((0, 20),)}, [a, b])
    assert body and not any(p.double for p in body)


def test_consecutive_chunks_with_the_same_donors_become_one_range():
    p = plan({"t": ((4, 6),)}, [donor("a", ((0, 9),))])
    assert [x.chunks for x in p] == [((4, 6),)]


def test_the_plan_is_deterministic():
    ds = [donor("b", ((0, 9),)), donor("a", ((0, 9),))]
    assert plan({"t": ((0, 5),)}, ds) == plan({"t": ((0, 5),)}, list(reversed(ds)))
