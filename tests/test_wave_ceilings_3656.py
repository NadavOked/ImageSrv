"""#3656 PR 1 (S6-S8, S13; אפיק #3653): תקרות ההמתנה של הגל הן של המוח, והמנוע (`chunksend`) מבצע.

1. **הקבועים אינם בשרת הסבבים.** `ENDED_GRACE_S`, `FETCH_SLOW_S`, `LATER_MAX_WAIT`, `later_max_wait` ו-`later_start_timeout` נמצאים ב-`brain.ceilings`
   ולא ב-`chunksend`/`chunkctx`: אין עותק מקביל שיכול להיסחף. הערכים לא השתנו (150, 600, 600).
2. **המנוע קורא מהמוח.** שינוי הערך במוח משנה את מה שהמנוע מחיל (טסטי chunksend הקיימים מזיזים את `brain.ceilings.ENDED_GRACE_S`).
3. **שורה אחת לגל.** תחילת השידור רושמת `B3656` עם התקרות שהוחלו; `off` אינו רושם; מוח שנפל אינו מפיל את השידור.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import pytest

from server.brain import ceilings as brain_ceilings, memory
from server.db import connect, set_setting
from server.rounds import chunkctx, chunksend

from test_chunksend_2533 import rig, SID, wait_for   # noqa: F401 -- rig הוא fixture

RULE = "B3656"


def test_the_ceilings_live_in_the_brain_with_the_values_they_always_had():
    assert (brain_ceilings.ENDED_GRACE_S, brain_ceilings.FETCH_SLOW_S, brain_ceilings.LATER_MAX_WAIT) == (150, 600, 600)


@pytest.mark.parametrize("name", ["ENDED_GRACE_S", "FETCH_SLOW_S", "LATER_MAX_WAIT", "later_max_wait", "later_start_timeout"])
def test_the_rounds_code_holds_no_copy_of_them(name):
    assert not hasattr(chunksend, name) and not hasattr(chunkctx, name)


@pytest.mark.parametrize("max_wait, want_later, want_start", [(120, 600, 780), (900, 900, 1080), (0, 600, 780)])
def test_the_later_partition_waits(max_wait, want_later, want_start):
    assert brain_ceilings.later_max_wait(max_wait) == want_later
    assert brain_ceilings.later_start_timeout(max_wait, 180) == want_start


def test_the_ended_ceiling_is_lost_wait_plus_the_grace_and_the_stall_window_never_passes_the_fetch_ceiling():
    assert brain_ceilings.ended_ceiling_s(180) == 330
    assert brain_ceilings.stall_window_s(120, 10) == 120             # the fixed ceiling wins over 3 x 10
    assert brain_ceilings.stall_window_s(120, 100) == 300            # 3 x the longest measured gap
    assert brain_ceilings.stall_window_s(120, 1000) == 600           # never more than FETCH_SLOW_S


def _conn(tmp_path):
    return connect(str(tmp_path / "w.db"))


def test_one_row_records_the_ceilings_the_engine_applies(tmp_path):
    conn = _conn(tmp_path)
    brain_ceilings.wave_shadow(conn, "S-1", max_wait=120, start_timeout=180, lost_s=180)
    got = memory.decisions(conn, rule=RULE, limit=10)
    assert len(got) == 1 and got[0]["mode"] == "shadow" and got[0]["action"] == "WAVE_FAIL_CEILINGS"
    ev = dict(item.split("=", 1) for item in got[0]["evidence"])
    assert (ev["first_part_s"], ev["later_part_s"], ev["ended_s"], ev["fetch_slow_s"]) == ("300", "780", "330", "600")
    assert ev["source"].startswith("code:")


def test_off_records_nothing_and_a_dead_connection_does_not_raise(tmp_path):
    conn = _conn(tmp_path)
    set_setting(conn, "brain_veto_mode", "off")
    brain_ceilings.wave_shadow(conn, "S-1", max_wait=120, start_timeout=180, lost_s=180)
    assert memory.decisions(conn, rule=RULE, limit=10) == []
    brain_ceilings.wave_shadow(None, "S-1", max_wait=120, start_timeout=180, lost_s=180)      # no connection: a log line, no exception


def test_the_engine_asks_the_brain_once_per_wave_with_what_it_applies(rig, monkeypatch):
    seen = []
    monkeypatch.setattr(brain_ceilings, "wave_shadow", lambda conn, wave_id, **kw: seen.append((wave_id, kw)))
    rig.make(lost_wait=lambda: 7, start_timeout=3)
    assert wait_for(lambda: seen)
    assert seen == [(SID, {"max_wait": 1, "start_timeout": 3, "lost_s": 7})]
