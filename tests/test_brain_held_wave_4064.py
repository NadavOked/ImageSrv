"""#4064 (K10): משכפל תקוע על מסך כישלון מהגל הקודם אינו עוצר גל חדש בשקט -- המוח מחליט ומציג הסבר.

המקרה (VM, 23/11, `room_aec192bf`): משכפל נכשל בבדיקת כתיבה בגל קודם ונשאר דלוק, על מסך הכישלון, ומחכה ל"כבה". הגל החדש נשאר `open`
כתשע דקות, בלי אף סיבה למפעיל, עד שתקרת ה-WoL החוזר הכשילה אותו. הכרעת נדב, 30/11: המוח מחליט ומציג הסבר, ואינו עוצר בשקט.

- **יש עוד עבודה בגל** (משכפל אחר לא מוחזק, עם מגירה לכתוב): ``HELD_WAVE`` בשם המשכפל המוחזק, עם הדיסקים הבעייתיים ולמה הוא לא יצטרף.
  ``WAIT`` כשעוד מחכים למשכפל שלא הצטרף, ``START_WITHOUT`` כשכל השאר כבר הצטרפו. **המוח מציע ואינו פוסל**; הגל אינו משתנה (צל).
- **כל מי שנשאר מוחזק**: ``ROUND_END/CLOSE`` כמו קודם (הכלל הקיים), והסיבה נושאת עכשיו גם את הדיסקים.
- **החלטה לכל (משכפל, פסק)**, פעם אחת, וכשההמלצה משתנה או שהמשכפל הצטרף או כבה -- התוצאה נרשמת.

**בקרה שלילית:** `server/brain/roundend.py`, `server/brain/say.py` ו-`server/rounds/room.py` חוזרים לבסיס (`grep -c HELD_WAVE` על העץ = 0).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")

from server.agent import probe  # noqa: E402,F401
from server.brain import memory, roundend, say, silence, veto  # noqa: E402
from server.db import set_setting  # noqa: E402
from server.rounds import room as room_mod  # noqa: E402
from test_held_console_2031 import PROBLEMS, held_report  # noqa: E402
from test_room_rewake_1721 import _Clock, _round, clockstep  # noqa: E402
from test_server_room import (  # noqa: E402,F401 -- room_server הוא fixture
    CLONER1, CLONER2, cloner_hello, report, room, room_body, room_server,
)


@pytest.fixture(autouse=True)
def _fresh_brain():
    roundend.forget()
    veto.forget()
    yield
    roundend.forget()
    veto.forget()


def C(mac="aa", name="משכפל 1", fresh=True, held=False, joined=False, why=""):
    return roundend.Cloner(mac=mac, name=name, fresh=fresh, held=held, joined=joined, why=why)


def held_found(cloners):
    return [f for f in roundend.judge(cloners, end_s=20) if f.action == roundend.HELD_WAVE]


# --- טהור ---------------------------------------------------------------------------------------------------------------------


def test_a_held_cloner_while_another_still_has_to_join_is_a_wait_that_says_why_and_what_to_do():
    got = held_found([C(held=True, why="sdb: HDD -- תמיכה ב-HDD כבויה בהגדרות"), C(mac="bb", name="משכפל 2")])
    assert [(f.verdict, f.target) for f in got] == [("WAIT", "aa")]
    text = got[0].reason
    assert "משכפל 1" in text and "'כבה'" in text and "sdb: HDD" in text, "who, and which disk"
    assert "לא יצטרף לגל לבד" in text and "WoL לא יעיר אותו" in text, "why it does not come"
    assert "משכפל 2" in text and "אינו נעצר בשקט" in text, "what the wave waits for"
    assert "התחל בכל זאת" in text and "תקרת ה-WoL החוזר" in text, "what to do, and what the old code does if nobody does"
    assert "problems=sdb: HDD -- תמיכה ב-HDD כבויה בהגדרות" in got[0].evidence and "waiting_for=1" in got[0].evidence


def test_a_held_cloner_when_everyone_else_joined_is_a_recommendation_to_start_without_it_not_an_order():
    got = held_found([C(held=True, why="sdb: הכתיבה נכשלה"), C(mac="bb", name="משכפל 2", joined=True)])
    assert [(f.verdict, f.target) for f in got] == [("START_WITHOUT", "aa")]
    assert "כל שאר המשכפלים של הגל כבר הצטרפו" in got[0].reason and "ממליץ" in got[0].reason
    assert "המוח מציע ואינו פוסל" in got[0].reason and "waiting_for=0" in got[0].evidence


def test_every_held_cloner_gets_its_own_explanation():
    got = held_found([C(held=True, why="a"), C(mac="cc", name="משכפל 3", held=True, why="b"), C(mac="bb", name="משכפל 2", joined=True)])
    assert sorted((f.target, f.verdict) for f in got) == [("aa", "START_WITHOUT"), ("cc", "START_WITHOUT")]


def test_without_the_disk_details_the_explanation_is_still_given_and_has_no_empty_parentheses():
    [f] = held_found([C(held=True), C(mac="bb", name="משכפל 2")])
    assert "()" not in f.reason and not any(e.startswith("problems=") for e in f.evidence)


@pytest.mark.parametrize("specs", [
    [{"held": True}],                                                    # רק מוחזקים: זה ROUND_END, לא HELD_WAVE
    [{"held": True, "fresh": False}, {"mac": "bb", "name": "משכפל 2"}],  # למוחזק אין מה לכתוב
    [{"held": True, "joined": True}, {"mac": "bb", "name": "משכפל 2"}],  # הצטרף: אינו חוסם
    [{"held": False}, {"mac": "bb", "name": "משכפל 2"}],                 # אף אחד לא מוחזק
], ids=["only-held", "held-has-nothing", "held-joined", "nobody-held"])
def test_no_explanation_when_nothing_holds_the_wave(specs):
    assert held_found([C(**spec) for spec in specs]) == []


def test_when_every_cloner_left_is_held_the_old_close_decision_stands_and_now_carries_the_disks():
    """#5213: ההחלטה נשארת, אחרי החלון של הקוד הקיים."""
    found = roundend.judge([C(held=True, why="sdb: הכתיבה נכשלה")], end_s=20, wave_age_s=silence.rewake_limit_s())
    assert [(f.action, f.verdict) for f in found] == [("ROUND_END", "CLOSE")]
    assert "sdb: הכתיבה נכשלה" in found[0].reason and "'כבה'" in found[0].reason


def test_the_console_has_words_for_the_new_action_and_verdicts():
    assert say.ACTION_HE["HELD_WAVE"] and say.VERDICT_HE["START_WITHOUT"] and say.VERDICT_HE["WAIT"]


# --- ההחלטה נרשמת (`brain_decisions`) -----------------------------------------------------------------------------------------


def observe(conn, cloners, wave="w1"):
    return roundend.observe(conn, round_id="r1", wave_id=wave, cloners=cloners, end_s=20)


def rows(conn, wave="w1"):
    return [d for d in memory.decisions(conn, round_id=wave, rule="K10", limit=64) if d["action"] == "HELD_WAVE"]


def test_the_explanation_is_recorded_once_for_the_machine_with_its_reason_in_shadow(room_server):
    conn = room_server["ctx"].conn
    for _ in range(3):                                   # דופק של כל כמה שניות: החלטה אחת, לא אחת לכל דופק
        observe(conn, [C(held=True, why="sdb: x"), C(mac="bb", name="משכפל 2")])
    [d] = rows(conn)
    assert (d["verdict"], d["entity_kind"], d["entity_key"], d["mode"], d["outcome_state"]) == ("WAIT", "machine", "aa", "shadow", "open")
    assert "משכפל 1" in d["reason"] and "sdb: x" in d["reason"]


def test_when_the_others_join_the_advice_changes_and_the_old_one_gets_its_outcome(room_server):
    conn = room_server["ctx"].conn
    observe(conn, [C(held=True), C(mac="bb", name="משכפל 2")])
    observe(conn, [C(held=True), C(mac="bb", name="משכפל 2", joined=True)])
    observe(conn, [C(held=True), C(mac="bb", name="משכפל 2", joined=True)])
    got = {d["verdict"]: d for d in rows(conn)}
    assert set(got) == {"WAIT", "START_WITHOUT"}, got
    assert got["WAIT"]["outcome_state"] == "closed" and "ההמלצה השתנתה" in got["WAIT"]["outcome"]
    assert got["START_WITHOUT"]["outcome_state"] == "open"


def test_when_the_held_cloner_is_released_or_joins_the_decision_gets_the_outcome(room_server):
    conn = room_server["ctx"].conn
    observe(conn, [C(held=True), C(mac="bb", name="משכפל 2", joined=True)])
    observe(conn, [C(held=False), C(mac="bb", name="משכפל 2", joined=True)])           # לחצו 'כבה' וחזר
    [d] = rows(conn)
    assert d["outcome_state"] == "closed" and "כבר אינו מוחזק" in d["outcome"], d
    observe(conn, [C(held=True), C(mac="bb", name="משכפל 2", joined=True)], wave="w2")
    observe(conn, [C(held=True, joined=True), C(mac="bb", name="משכפל 2", joined=True)], wave="w2")
    [d2] = rows(conn, "w2")
    assert d2["outcome_state"] == "closed" and "הצטרף" in d2["outcome"], d2


def test_off_records_nothing(room_server):
    conn = room_server["ctx"].conn
    set_setting(conn, veto.SETTING, "off")
    observe(conn, [C(held=True), C(mac="bb", name="משכפל 2")])
    assert rows(conn) == []


# --- שרת אמיתי ----------------------------------------------------------------------------------------------------------------


def _two_cloners_partial(room_server, monkeypatch):
    """גל 1: שני המשכפלים מסיימים חלקית (sda הצליח, sdb נכשל), וגל 2 נפתח לשניהם."""
    ctx, deploy, anon = room_server["ctx"], room_server["deploy"], room_server["anon"]
    drawers = {CLONER1: ["S1", "S2"], CLONER2: ["S3", "S4"]}
    opened = deploy.post("/api/console/room", json=room_body(room_server, 4, drawers))
    assert opened.status_code == 200, opened.text
    for mac, serials in drawers.items():
        wave1 = cloner_hello(anon, mac, serials)["session"]["id"]
    room_mod.sweep(ctx.conn, ctx.store)
    long_ago = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat(timespec="seconds")
    ctx.conn.execute("UPDATE net_devices SET last_seen = ?", (long_ago,))
    ctx.conn.commit()
    for mac in drawers:
        report(anon, wave1, mac, {"sda": "done", "sdb": "failed"}, top="partial")
    room_mod.sweep(ctx.conn, ctx.store)
    row = _round(ctx)
    assert row["state"] == "active" and row["wave_session_id"] != wave1, row
    return row["wave_session_id"]


def test_a_real_wave_with_one_held_cloner_explains_it_and_the_advice_follows_the_others(room_server, monkeypatch):
    """הצורה של המקרה מה-VM: משכפל 1 מוחזק (מסך הכישלון), משכפל 2 עוד לא הצטרף לגל 2 -- ואז הצטרף."""
    ctx, anon = room_server["ctx"], room_server["anon"]
    wave2 = _two_cloners_partial(room_server, monkeypatch)
    held_report(anon, CLONER1)
    room_mod.sweep(ctx.conn, ctx.store)
    [d] = rows(ctx.conn, wave2)
    assert (d["verdict"], d["entity_key"], d["mode"]) == ("WAIT", CLONER1, "shadow"), d
    assert "'כבה'" in d["reason"] and PROBLEMS[0]["reason"] in d["reason"], "the disk problem the machine reported is in the explanation"
    assert _round(ctx)["state"] == "active", "shadow: the round is not touched"

    cloner_hello(anon, CLONER2, ["S3", "S4"])                       # משכפל 2 הצטרף לגל 2
    held_report(anon, CLONER1)
    room_mod.sweep(ctx.conn, ctx.store)
    got = {x["verdict"]: x for x in rows(ctx.conn, wave2)}
    assert set(got) == {"WAIT", "START_WITHOUT"}, got
    assert got["WAIT"]["outcome_state"] == "closed" and got["START_WITHOUT"]["outcome_state"] == "open"


def test_a_real_wave_with_only_held_cloners_keeps_its_close_decision_and_names_the_disks(room_server, monkeypatch):
    """#5213: ההחלטה נשארת, אבל רק אחרי החלון שהקוד הקיים נותן למוחזק (`silence.rewake_limit_s`)."""
    ctx, anon = room_server["ctx"], room_server["anon"]
    wave2 = _two_cloners_partial(room_server, monkeypatch)
    created = ctx.conn.execute("SELECT created_at FROM sessions WHERE id = ?", (wave2,)).fetchone()["created_at"]
    clock = _Clock(datetime.fromisoformat(created))
    monkeypatch.setattr(room_mod, "_utcnow", clock, raising=False)
    if clockstep is not None:
        monkeypatch.setattr(clockstep, "_mono", clock.mono)
    held_report(anon, CLONER1)
    held_report(anon, CLONER2)
    room_mod.sweep(ctx.conn, ctx.store)
    assert not [x for x in memory.decisions(ctx.conn, round_id=wave2, rule="K10", limit=64) if x["action"] == "ROUND_END"]
    clock.now += timedelta(seconds=silence.rewake_limit_s())
    held_report(anon, CLONER1)
    held_report(anon, CLONER2)
    room_mod.sweep(ctx.conn, ctx.store)
    [d] = [x for x in memory.decisions(ctx.conn, round_id=wave2, rule="K10", limit=64) if x["action"] == "ROUND_END"]
    assert d["verdict"] == "CLOSE" and PROBLEMS[0]["reason"] in d["reason"], d
    assert rows(ctx.conn, wave2) == []
