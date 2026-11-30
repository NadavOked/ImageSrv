"""#3164 (הכרעת נדב 30/11): `net_gap` מסתיר אבדן נמוך, ו"קפץ" מוצג רק מעל סף. את הסף קובע המוח: פריט בקטלוג
(`T-NET-JUMP`), לא הגדרה למפעיל (הכרעה 14/11 על ספים טכניים).

**הבעיה:** כל גל עם `chunk_net_gap` נשפט "לא נבדק (ניתוק)" בלי קשר לגודל האבדן. ב-VM (18/11, 23/11) גם אבדן חבילות של 2%
לא הוצג "קפץ": חתיכה היא אלפי חבילות, ולכן כל אבדן חבילות זעיר מפיל חלק מהחתיכות והגל נכנס ל-`net_gap`.

**המדד:** חתיכות שלא הגיעו בשידור הראשון, באלפית מהחתיכות (`loss_permille`, `chunk_rate.sample_of`, ב-`wave_rates.stream`)
-- לא אחוז אבדן החבילות. ב-VM (23/11) אבדן חבילות 0.01% הפיל כחמישית מהחתיכות והגל הושלם; 0.05% הפיל כשני שלישים והגל נכשל.
הערכים כאן מדומים בגודל הזה (`LOW`, `HIGH`), והסף (`NET_JUMP_PERMILLE`) יושב ביניהם. הוא הערכה ולא נמדד על ברזל.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from server import db
from server.brain import memory, veto
from server.console import journal_he_detail
from server.learn import netloss as learn_netloss, server_io

from test_chunk_netloss_3164 import _assess, _base, _jumps, _wave

REPO = Path(__file__).resolve().parent.parent
LOW = 200          # ‰: בגודל של אבדן חבילות 0.01% -- מתחת לסף
HIGH = 640         # ‰: בגודל של אבדן חבילות 0.05% -- מעל הסף


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    yield db.connect(tmp_path / "imagesrv.db")
    veto.forget()


def test_the_threshold_sits_between_the_two_vm_waves():
    assert LOW < learn_netloss.NET_JUMP_PERMILLE < HIGH


def test_low_loss_in_a_wave_with_a_net_gap_does_not_show_a_jump(conn):
    _base(conn)
    sid = _wave(conn, 9.0, gap=True, first_pass=LOW)
    got = _assess(conn, sid)
    assert got["state"] == "net_gap" and got.get("basis") is None and got.get("first_pass_permille") == LOW
    assert learn_netloss.evaluate_chunk(conn, sid)["state"] == "net_gap"
    assert _jumps(conn) == []
    (row,) = learn_netloss.health_checks(conn)
    assert row["state"] == "off" and "קפץ" not in row["detail"]


def test_loss_over_the_threshold_in_a_wave_with_a_net_gap_shows_a_jump_without_a_baseline(conn):
    _base(conn)
    sid = _wave(conn, 9.0, gap=True, first_pass=HIGH)
    got = _assess(conn, sid)
    assert got["state"] == "jump" and got["basis"] == "first_pass" and got["baseline"] is None and got["waves"] == 0
    assert learn_netloss.evaluate_chunk(conn, sid)["state"] == "jump"
    [line] = _jumps(conn)
    assert line.startswith(f"{sid} if=eth1 drawers=2 rate=400m loss=9.00/GB first_pass=640permille (threshold 500)")
    learn_netloss.evaluate_chunk(conn, sid)                                  # the wave is closed twice: one line
    assert len(_jumps(conn)) == 1
    (row,) = learn_netloss.health_checks(conn)
    assert row["state"] == "warn" and "האבדן ברשת ההפצה קפץ" in row["detail"] and "640‰" in row["detail"] \
        and "סף 500‰" in row["detail"] and sid in row["detail"]


def test_the_threshold_itself_is_not_a_jump_and_one_permille_above_it_is(conn):
    at = learn_netloss.NET_JUMP_PERMILLE
    assert _assess(conn, _wave(conn, 1.0, gap=True, first_pass=at))["state"] == "net_gap"
    assert _assess(conn, _wave(conn, 1.0, gap=True, first_pass=at + 1))["state"] == "jump"


def test_a_net_gap_wave_whose_first_pass_loss_was_not_measured_is_never_a_jump(conn):
    """Principle 5: with no positive evidence of the size there is no "jump", even when the abandoned chunks are many.
    It stays `net_gap`, as before -- not measured is not "high"."""
    assert _assess(conn, _wave(conn, 99.0, gap=True))["state"] == "net_gap"            # no `stream` at all
    sid = _wave(conn, 99.0, gap=True, first_pass=HIGH)
    for broken in ('{"chunk": {"loss_permille": null}}', '{"chunk": {"loss_permille": "900"}}',
                   '{"chunk": {"loss_permille": true}}', '{"chunk": {"loss_permille": -5}}', "not json", '{"chunk": 7}', "[]"):
        conn.execute("UPDATE wave_rates SET stream = ? WHERE session_id = ?", (broken, sid))
        assert _assess(conn, sid)["state"] == "net_gap", broken
    assert _jumps(conn) == []


def test_a_gap_wave_over_the_threshold_is_not_a_baseline_for_the_waves_after_it(conn):
    _base(conn)
    _wave(conn, 9.0, gap=True, first_pass=HIGH)
    got = _assess(conn, _wave(conn, 0.1))
    assert got["state"] == "ok" and got["waves"] == 3 and got["baseline"] == pytest.approx(0.125)


def test_a_wave_the_server_held_back_is_server_disk_even_over_the_threshold(conn):
    sid = _wave(conn, 9.0, gap=True, first_pass=HIGH)
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json, ended_at, result_json, basis)"
                 " VALUES ('wave', ?, ?, '{}', ?, '{}', 'server_disk')", (sid, db.now_iso(), db.now_iso()))
    conn.commit()
    assert server_io.bound(conn, sid) is True
    assert _assess(conn, sid)["state"] == "server_disk"
    assert _jumps(conn) == []


def test_a_wave_without_a_net_gap_is_judged_against_its_baseline_as_before(conn):
    """The guard of the other side: a wave with no `chunk_net_gap` ignores the first-pass loss -- the baseline decides."""
    _base(conn)
    assert _assess(conn, _wave(conn, 0.1, first_pass=HIGH))["state"] == "ok"
    assert _assess(conn, _wave(conn, 2.0, first_pass=LOW))["state"] == "jump"


def test_the_brain_notes_the_jump_over_the_threshold_and_does_not_judge_the_stream_by_it(conn):
    """B58 writes `JUMP` with the threshold and no baseline; X10 stays "not judged" as in any wave with a disconnect --
    it measures abandoned chunks against a learned baseline, and such a wave has none."""
    _base(conn)
    sid = _wave(conn, 9.0, gap=True, first_pass=HIGH)
    learn_netloss.evaluate_chunk(conn, sid)
    [b58] = [d for d in memory.decisions(conn, rule="B58", limit=50) if d["action"] == "NET_LOSS" and d["round_id"] == sid]
    assert b58["verdict"] == "JUMP"
    assert "640" in b58["reason"] and "T-NET-JUMP" in b58["reason"] and "מול בסיס" not in b58["reason"], b58["reason"]
    [x10] = [d for d in memory.decisions(conn, rule="X10", limit=50) if d["action"] == "STREAM_HIT" and d["round_id"] == sid]
    assert x10["verdict"] == "NOT_CLEAN"


def test_the_journal_line_of_a_jump_over_the_threshold_is_translated(conn):
    _base(conn)
    sid = _wave(conn, 9.0, gap=True, first_pass=HIGH)
    learn_netloss.evaluate_chunk(conn, sid)
    lines = _jumps(conn)
    assert len(lines) == 1, lines
    he = journal_he_detail.he_detail("net_loss_jump", lines[0])
    assert "בשידור הראשון לא הגיעו 640‰ מהחתיכות, מעל הסף 500‰" in he
    assert "permille" not in he and "threshold" not in he


def test_the_threshold_is_a_brain_catalog_item_with_the_value_the_code_has():
    items = {i["id"]: i for i in tomllib.loads((REPO / "server/brain/catalog.toml").read_text(encoding="utf-8"))["item"]}
    item = items.get("T-NET-JUMP")
    assert item is not None, "T-NET-JUMP is not in the brain's catalog"
    assert (item["layer"], item["file"], item["symbol"]) == ("thresholds", "server/learn/netloss.py", "NET_JUMP_PERMILLE")
    assert item["value"].startswith(str(learn_netloss.NET_JUMP_PERMILLE)), item["value"]
    assert item["source"] != "measured", "a measured source needs a date, and there is no measurement of this threshold"
