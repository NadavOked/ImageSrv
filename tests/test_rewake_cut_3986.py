"""#3986 (הכרעת נדב 01/12): אחרי קטיעת חשמל באמצע גל, הסבב הפתוח ממתין עד 15 דקות ל-WoL, עם הודעה גלויה.

ברזל 21/11 (משכפל 2, `c2-kill.sh`): שלושה WoL אחרי 3.2, 3.8 ו-7.3 דקות מהקטיעה יצאו `ok` בלי DHCP, והרביעי (אחרי 17.5 דקות) העיר.
התקרה הרגילה (6 הערות + 180 ש' אתחול = 540 ש') הכשילה את הסבב לפני כן.

- `silence.judge_rewake(cut=True)`: עד `REWAKE_CUT_MAX` (12) הערות, ותקרה של `REWAKE_CUT_LIMIT_S` (900 = 15 דקות). `cut=False` הוא בדיוק
  ההחלטה מלפני #3986: `tests/test_brain_rewake_3657.py` (האורקל המילולי) ו-`test_room_rewake_1721.py` לא השתנו.
- "נקטע" = השרת סימן את המשכפל `lost` (`client_lost`) בגל של **אותו סבב**; סבב אחר, או משכפל שלא אבד, לא מאריך.
- ההודעה הגלויה ב-`round.missing` של `/room` (כרטיס קיים): "מחכה למחשב שיתעורר", בשורת המכונה החסרה.

**בקרה שלילית:** `server/brain/silence.py` ו-`server/rounds/room.py` חוזרים לבסיס: אין `cut`/`REWAKE_CUT_*`, והטסטים נופלים.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from server.brain import silence

pytest.importorskip("fastapi")

from server.rounds import room as room_mod  # noqa: E402
from test_room_rewake_1721 import _packets_to, _round, _wave1_partial  # noqa: E402
from test_server_room import CLONER1, room, room_server  # noqa: E402,F401

STEP = silence.REWAKE_S
MIN15 = 15 * 60


def _judge(sent, age, *, cut, quiet=1):
    return silence.judge_rewake(round_id="R", sent=sent, age_s=age, since_last=lambda: None, quiet=quiet, waiting=0, cut=cut)


def test_the_cut_ceiling_is_fifteen_minutes_as_nadav_decided():
    assert silence.REWAKE_CUT_LIMIT_S == MIN15
    assert silence.REWAKE_CUT_MAX * silence.REWAKE_S + silence.REWAKE_BOOT_S == MIN15


def test_a_cut_machine_keeps_getting_notes_past_the_normal_cap_and_the_normal_ceiling():
    normal = _judge(silence.REWAKE_MAX, 7 * STEP, cut=False)
    cut = _judge(silence.REWAKE_MAX, 7 * STEP, cut=True)
    assert normal.verdict == silence.WAIT                       # the old rule: no 7th note, waits for boot
    assert (cut.verdict, cut.n, cut.of) == (silence.SEND, silence.REWAKE_MAX + 1, silence.REWAKE_CUT_MAX)
    assert "cut=1" in cut.evidence and f"sent={silence.REWAKE_MAX}/{silence.REWAKE_CUT_MAX}" in cut.evidence


def test_the_normal_ceiling_fails_at_540_and_the_cut_one_does_not():
    normal_limit = silence.REWAKE_MAX * STEP + silence.REWAKE_BOOT_S
    assert _judge(silence.REWAKE_MAX, normal_limit, cut=False).verdict == silence.FAIL
    assert _judge(silence.REWAKE_CUT_MAX, normal_limit, cut=True).verdict == silence.WAIT


def test_the_cut_round_fails_at_exactly_fifteen_minutes_not_before():
    assert _judge(silence.REWAKE_CUT_MAX, MIN15 - 1, cut=True).verdict == silence.WAIT
    assert _judge(silence.REWAKE_CUT_MAX, MIN15, cut=True).verdict == silence.FAIL


def test_the_visible_message_says_waiting_for_the_machine_to_wake_and_how_long_is_left():
    he = silence.cut_wait_he(3, 200)
    assert "מחכה למחשב שיתעורר" in he and "3 מתוך 12" in he and "עוד עד 12 דק'" in he
    assert "עוד עד 1 דק'" in silence.cut_wait_he(12, MIN15 - 5)          # never "0 minutes" while the round is still open
    assert "12 מתוך 12" in silence.cut_wait_he(40, 10)                    # a count above the cap is shown as the cap


def _lost_in_wave1(ctx, mac=CLONER1):
    """השרת סימן את המשכפל `lost` בגל 1 של הסבב -- כמו `_mark_lost` (`client_lost` ביומן, `round_id` = הגל)."""
    wave2 = _round(ctx)["wave_session_id"]
    wave1 = ctx.conn.execute("SELECT id FROM sessions WHERE id != ? ORDER BY created_at LIMIT 1", (wave2,)).fetchone()["id"]
    room_mod.journal(ctx.conn, "client_lost", f"{mac} in {wave1} last=writing", machine=mac, round_id=wave1)


def _tick(clock, ctx, seconds):
    clock.now += timedelta(seconds=seconds)
    room_mod.sweep(ctx.conn, ctx.store)


def test_a_cloner_lost_mid_wave_is_woken_for_fifteen_minutes_and_the_round_waits(room_server, monkeypatch):
    ctx, woken = room_server["ctx"], room_server["woken"]
    clock, _ = _wave1_partial(room_server, monkeypatch)
    _lost_in_wave1(ctx)
    before = _packets_to(woken, CLONER1)
    for _ in range(14):                                          # 14 minutes: past the normal ceiling (9) and the normal cap (6)
        _tick(clock, ctx, STEP)
    assert _round(ctx)["state"] == "active", "the round failed before the fifteen minutes Nadav allowed"
    assert _packets_to(woken, CLONER1) - before == 12 - 0 or _packets_to(woken, CLONER1) - before == 12, \
        "WoL stopped at the normal cap of 6"
    _tick(clock, ctx, STEP)
    _tick(clock, ctx, STEP)
    assert _round(ctx)["state"] == "failed", "after fifteen minutes the round must fail, by name"
    assert _packets_to(woken, CLONER1) - before == silence.REWAKE_CUT_MAX


def test_a_cloner_that_was_not_lost_keeps_the_normal_ceiling(room_server, monkeypatch):
    ctx, woken = room_server["ctx"], room_server["woken"]
    clock, _ = _wave1_partial(room_server, monkeypatch)
    before = _packets_to(woken, CLONER1)
    for _ in range(11):
        _tick(clock, ctx, STEP)
    assert _round(ctx)["state"] == "failed"
    assert _packets_to(woken, CLONER1) - before == silence.REWAKE_MAX


def test_a_loss_from_before_this_round_does_not_extend_it(room_server, monkeypatch):
    ctx, woken = room_server["ctx"], room_server["woken"]
    clock, _ = _wave1_partial(room_server, monkeypatch)
    old = ctx.conn.execute("SELECT id FROM sessions ORDER BY created_at LIMIT 1").fetchone()["id"]
    ctx.conn.execute("UPDATE sessions SET created_at = '2020-01-01T00:00:00+00:00' WHERE id = ?", (old,))
    ctx.conn.commit()
    room_mod.journal(ctx.conn, "client_lost", f"{CLONER1} in {old} last=writing", machine=CLONER1, round_id=old)
    for _ in range(11):
        _tick(clock, ctx, STEP)
    assert _round(ctx)["state"] == "failed"


def _round_stamped_after_wave1(ctx, seconds):
    """#5329: the round row's `created_at` set `seconds` after its first wave's -- what `store.open` then `now_iso()` give across a second boundary."""
    wave2 = _round(ctx)["wave_session_id"]
    made = ctx.conn.execute("SELECT created_at FROM sessions WHERE id != ? ORDER BY created_at LIMIT 1", (wave2,)).fetchone()["created_at"]
    stamp = (datetime.fromisoformat(made) + timedelta(seconds=seconds)).isoformat(timespec="seconds")
    ctx.conn.execute("UPDATE room_rounds SET created_at = ?", (stamp,))   # the test opens one round
    ctx.conn.commit()


def _waiting_note(room_server, monkeypatch, stamped_after):
    ctx, deploy = room_server["ctx"], room_server["deploy"]
    clock, _ = _wave1_partial(room_server, monkeypatch)
    for _ in range(2):
        _tick(clock, ctx, STEP)
    _round_stamped_after_wave1(ctx, stamped_after)
    _lost_in_wave1(ctx)
    (row,) = [m for m in room(deploy)["round"]["missing"] if m["mac"] == CLONER1]
    return "מחכה למחשב שיתעורר" in row["text_he"]


def test_a_loss_in_the_first_wave_counts_when_the_round_row_is_stamped_the_next_second(room_server, monkeypatch):
    assert _waiting_note(room_server, monkeypatch, 1), "the wave and the round are one opening; the stamps are whole seconds"


def test_a_loss_in_a_wave_stamped_well_before_the_round_still_does_not_count(room_server, monkeypatch):
    assert not _waiting_note(room_server, monkeypatch, 3)


def test_the_console_shows_the_waiting_note_on_the_missing_machine_only_for_a_cut(room_server, monkeypatch):
    ctx, deploy = room_server["ctx"], room_server["deploy"]
    clock, _ = _wave1_partial(room_server, monkeypatch)
    for _ in range(2):
        _tick(clock, ctx, STEP)
    plain = [m for m in room(deploy)["round"]["missing"] if m["mac"] == CLONER1]
    assert plain and "מחכה למחשב שיתעורר" not in plain[0]["text_he"] and "wake_wait" not in plain[0]
    _lost_in_wave1(ctx)
    (row,) = [m for m in room(deploy)["round"]["missing"] if m["mac"] == CLONER1]
    assert row["text_he"].startswith(plain[0]["text_he"]), "the existing text is kept, the note is added after it"
    assert "מחכה למחשב שיתעורר" in row["text_he"]
    assert row["wake_wait"]["of"] == silence.REWAKE_CUT_MAX and row["wake_wait"]["limit_s"] == MIN15
