"""#3687 (S32; אפיק #3653): תקרות השתיקה של מחשב הבנייה בהפצה ישירה הן החלטה של המוח, **בצל**.

שתי התקרות הן אותה שתיקה, ולכן שורה אחת: מעבר שנקטע (`directchunk.SILENCE_GRACE_S` מעל `lost_wait_seconds`), ומשימת המקור של סבב שנסגר
(`SOURCE_SILENT_S`, שהיה ב-`direct_settle`). הערכים הם של המוח (`server/brain/ceilings.py`): אין עותק מקביל שיכול להיסחף, וההתנהגות זהה להיום.

1. **רישום.** פתיחת סבב ישיר רושמת שורה אחת `B3687` (`shadow`, `WAIT`) עם `lost_s`, `grace_s`, `ceiling_s`, `settle_s` ומקור.
2. **אין עותק מקביל.** הערכים שנרשמו הם הקבועים של הקוד: משנים קבוע והשורה אומרת אותו שינוי; ו-`lost_wait_seconds` נקרא מההגדרה.
3. **צל לא משנה.** הערכים נשארים 150 ו-120. **(30/11, #3687 הסעיף השני בגמור):** `SILENCE_GRACE_S` עבר ל-`server/brain/ceilings.py` ו-`directchunk` מקבל ממנו את התקרה
   (`source_silence_s`, בלי עותק בקוד של directchunk). **(05/12, החצי השני):** `SOURCE_SILENT_S` עבר לשם, ו-`direct_settle` מקבל אותו (`source_settle_s`), בלי עותק. אימות ברזל פתוח.
4. **ברירות מחדל בטוחות.** `off` = לא נקרא ולא נרשם; מוח שנפל אינו מפיל פתיחת סבב.

**בקרה שלילית:** `server/brain/ceilings.py` ו-`server/rounds/direct.py` חוזרים לבסיס (ו-`catalog.toml`): `source_silence_shadow` נעלם, ופתיחת הסבב אינה
רושמת, ולכן הטסטים ההתנהגותיים נופלים ב-assert על `[row]` ריק, והטסט של הקטלוג נופל על `B3687`. **החצי השני (05/12):** מחזירים גם את `server/rounds/direct_settle.py`:
הקבוע חוזר אליו, ולכן שני הטסטים של `direct_settle` נופלים (`hasattr` אומר שיש עותק; ומשימת המקור נסגרת אחרי 120 ש' למרות שהמוח אומר 1000).
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from server.agent import timing as agent_timing
from server.brain import memory, veto
from server.db import connect, set_setting
from test_direct_server import _setup as open_direct
from test_server_room import CLONER1, heartbeat, report, room, room_server   # noqa: F401 -- room_server הוא fixture

RULE = "B3687"
REPO = Path(__file__).resolve().parent.parent


def brain():
    """מודול התקרות של המוח. חסר הפונקציה = כשל בשמה, לא ImportError שמסתיר שהטסט לא רץ."""
    from server.brain import ceilings
    if not hasattr(ceilings, "source_silence_shadow"):
        pytest.fail("server/brain/ceilings.py אינו מכיר את שתיקת המקור: אין תקרת שתיקה של מחשב הבנייה במוח")
    return ceilings


def rows(conn):
    return memory.decisions(conn, rule=RULE, limit=50)


def evidence(row) -> dict[str, str]:
    return dict(item.split("=", 1) for item in row["evidence"])


def test_the_open_direct_round_records_both_silence_ceilings_from_the_codes_constants(room_server):
    ceilings = brain()
    ctx = room_server["ctx"]
    opened = open_direct(room_server)
    [row] = rows(ctx.conn)
    assert (row["mode"], row["action"], row["point"], row["verdict"]) == ("shadow", "DIRECT_SOURCE_SILENCE", "direct_open", "WAIT")
    assert row["round_id"] == opened["id"]
    got = evidence(row)
    lost = agent_timing.lost_seconds(ctx.conn)
    assert got["task"] == opened["task_id"]
    assert got["lost_s"] == f"{lost:g}" and got["grace_s"] == f"{ceilings.SILENCE_GRACE_S:g}", got
    assert got["ceiling_s"] == f"{lost + ceilings.SILENCE_GRACE_S:g}", got
    assert got["settle_s"] == f"{ceilings.SOURCE_SILENT_S:g}", got
    assert got["source"].startswith("code:") and "unmeasured" in got["source"], got
    assert (ceilings.SILENCE_GRACE_S, ceilings.SOURCE_SILENT_S) == (150, 120)     # the values did not move


def test_the_row_carries_the_brains_constants_not_a_copy(room_server, monkeypatch):
    monkeypatch.setattr(brain(), "SILENCE_GRACE_S", 200)
    monkeypatch.setattr(brain(), "SOURCE_SILENT_S", 90)
    opened = open_direct(room_server)
    [row] = [r for r in rows(room_server["ctx"].conn) if r["round_id"] == opened["id"]]
    got = evidence(row)
    assert got["grace_s"] == "200" and got["settle_s"] == "90", got


def test_the_ceiling_follows_lost_wait_seconds_from_the_setting(room_server):
    brain()
    ctx = room_server["ctx"]
    set_setting(ctx.conn, agent_timing.LOST, "300")
    open_direct(room_server)
    [row] = rows(ctx.conn)
    got = evidence(row)
    assert got["lost_s"] == "300" and got["ceiling_s"] == "450", got


def test_off_records_nothing_and_a_fallen_brain_does_not_throw(tmp_path, monkeypatch):
    ceilings = brain()
    conn = connect(tmp_path / "off.db")
    set_setting(conn, veto.SETTING, "off")
    ceilings.source_silence_shadow(conn, "room_off", "tsk_off", 180, 150, 120)
    assert memory.decisions(conn, limit=50) == []
    set_setting(conn, veto.SETTING, "shadow")

    def boom(*a, **k):
        raise RuntimeError("the brain fell")
    monkeypatch.setattr(memory, "record", boom)
    ceilings.source_silence_shadow(conn, "room_x", "tsk_x", 180, 150, 120)


def test_the_rule_is_in_the_catalog_and_points_at_the_code():
    with (REPO / "server" / "brain" / "catalog.toml").open("rb") as f:
        items = {it["id"]: it for it in tomllib.load(f)["item"]}
    item = items.get(RULE)
    assert item is not None, "B3687 אינו בקטלוג"
    assert item["mode"] == "shadow" and item["symbol"] == "source_silence_shadow"
    covered = {(a["file"], a["symbol"]) for a in item["also"]}
    assert ("server/brain/ceilings.py", "SILENCE_GRACE_S") in covered
    assert ("server/brain/ceilings.py", "SOURCE_SILENT_S") in covered


# --- #3687, הסעיף השני בגמור: directchunk מקבל את התקרה מהמוח, בלי הקבוע המקביל ---------------------------------

def test_directchunk_has_no_copy_of_the_ceiling():
    from server.rounds import directchunk
    brain()
    assert not hasattr(directchunk, "SILENCE_GRACE_S"), "directchunk עדיין מחזיק קבוע שתיקה: התקרה היא של המוח"


def test_the_brain_ceiling_is_the_lost_wait_plus_the_grace():
    ceilings = brain()
    assert ceilings.source_silence_s(180) == 330 and ceilings.source_silence_s(300) == 450     # הערך של היום: 150 מעל lost_wait_seconds


def test_the_server_hands_directchunk_the_brains_ceiling(tmp_path, monkeypatch):
    """`create_app` בונה את `DirectChunks` עם `silence` שנקרא **מהמוח**: משנים את התקרה במוח והמעבר ממתין לפיה."""
    from server.app import create_app
    from server.rounds import directchunk
    from test_server_room import MANIFEST_256, write_image
    ceilings = brain()
    built: list[directchunk.DirectChunks] = []

    class Spy(directchunk.DirectChunks):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            built.append(self)

    monkeypatch.setattr(directchunk, "DirectChunks", Spy)
    write_image(tmp_path / "images", MANIFEST_256)
    app = create_app(tmp_path / "data", tmp_path / "images", "http://10.44.12.10:7712")
    try:
        (live,) = built
        lost = agent_timing.lost_seconds(app.state.ctx.conn)
        assert live.silence() == lost + 150
        monkeypatch.setattr(ceilings, "SILENCE_GRACE_S", 200)
        assert live.silence() == lost + 200, "התקרה של directchunk אינה נשענת על המוח"
    finally:
        app.state.ctx.chunk.close()


# --- #3687, החצי השני: direct_settle מקבל את תקרת סגירת משימת המקור מהמוח, בלי הקבוע המקביל ---------------------

def test_direct_settle_has_no_copy_of_the_ceiling():
    from server.rounds import direct_settle
    brain()
    assert not hasattr(direct_settle, "SOURCE_SILENT_S"), "direct_settle עדיין מחזיק קבוע שתיקה: התקרה היא של המוח"


def test_the_brain_settle_ceiling_is_the_value_of_today():
    assert brain().source_settle_s() == 120


@pytest.mark.parametrize("brain_says, later_s, task_state", [
    (1000, 125, "running"),     # המוח אומר לחכות 1000 ש': אחרי 125 ש' המשימה עוד פתוחה (הקוד הישן סגר אותה ב-120)
    (30, 35, "failed"),         # המוח אומר 30 ש': אחרי 35 ש' היא נסגרת (הקוד הישן חיכה 120)
])
def test_the_source_task_of_a_closed_round_closes_by_the_brains_ceiling(room_server, monkeypatch, brain_says, later_s, task_state):
    from test_direct_closed_means_closed_2985 import _later, _running_wave, _task
    ceilings = brain()
    ctx = room_server["ctx"]
    opened = _running_wave(room_server)
    report(room_server["anon"], opened["wave_session_id"], CLONER1, {"sda": "done", "sdb": "done"})
    heartbeat(room_server)
    monkeypatch.setattr(ceilings, "SOURCE_SILENT_S", brain_says)
    _later(monkeypatch, later_s)
    heartbeat(room_server)
    assert _task(ctx, opened["task_id"])["state"] == task_state
