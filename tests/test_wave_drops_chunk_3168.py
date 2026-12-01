"""#3168: **מה שהמקלט איבד בגל חתיכות מגיע לקונסולה** -- `server/learn/net_history.wave_drops`, מגירת המכונה, "זריקות בגלים".

הסוכן מדווח בגל חתיכות (`agent/lib/restore/chunkloss.sh`) את מונה הקרנל (`rcvbuf`, `inerrors`) ועוד שלושה: `abandoned`
(חתיכות שהמקלט נטש באמצע), `softnet` (תור הקלט של המעבד) ו-`nic` (הכרטיס). השרת שומר את כולם ב-`wave_rates.drops`
(`session_members.udp_drops_json`, `reports.well_formed_udp_drops`), אבל `wave_drops` -- מה שהקונסולה קוראת -- החזיר רק
את הראשונים. כאן נבדק שהשלושה מגיעים, ושמונה שלא נקרא נשאר `None` ("לא נמדד") ואינו נהפך ל-0 (עיקרון 5).

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.agent import registry
from server.learn import net_history

MAC = "78:ac:c0:9b:18:88"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _wave(conn, sid: str, drops) -> None:
    conn.execute("INSERT INTO wave_rates (session_id, decision, at, drops) VALUES (?, '{}', ?, ?)",
                 (sid, db.now_iso(), json.dumps(drops)))
    conn.commit()


def test_a_chunk_wave_brings_the_abandoned_chunks_the_cpu_queue_and_the_card(conn):
    _wave(conn, "ses_full", {MAC: {"rcvbuf": 731715, "inerrors": 731715, "abandoned": 512, "softnet": 7, "nic": 3}})
    [row] = net_history.wave_drops(conn, MAC)
    assert (row["rcvbuf"], row["inerrors"]) == (731715, 731715)
    assert (row.get("abandoned"), row.get("softnet"), row.get("nic")) == (512, 7, 3)


def test_a_counter_that_was_not_read_is_none_and_a_counter_that_read_zero_is_zero(conn):
    """הצד השני של עיקרון 5: "המקלט לא זרק דבר" (0) ו"לא הצלחנו לקרוא" (None) הם שני דברים, וגם במגירה."""
    _wave(conn, "ses_quiet", {MAC: {"rcvbuf": 0, "inerrors": 0, "abandoned": 0, "softnet": 0, "nic": 0}})
    _wave(conn, "ses_card_unread", {MAC: {"rcvbuf": 0, "inerrors": 0, "abandoned": 0, "softnet": 0, "nic": None}})
    _wave(conn, "ses_nothing_read", {MAC: None})
    quiet, card_unread, nothing_read = (r for sid in ("ses_quiet", "ses_card_unread", "ses_nothing_read")
                                        for r in net_history.wave_drops(conn, MAC) if r["session_id"] == sid)
    assert (quiet.get("abandoned"), quiet.get("softnet"), quiet.get("nic")) == (0, 0, 0)
    assert card_unread.get("nic") is None and card_unread.get("softnet") == 0
    assert (nothing_read["rcvbuf"], nothing_read.get("abandoned"), nothing_read.get("softnet"), nothing_read.get("nic")) == (None,) * 4


def test_a_wave_from_an_agent_that_did_not_send_the_chunk_fields_is_not_read_and_not_zero(conn):
    _wave(conn, "ses_old", {MAC: {"rcvbuf": 5, "inerrors": 5}})
    [row] = net_history.wave_drops(conn, MAC)
    assert row["rcvbuf"] == 5 and (row.get("abandoned"), row.get("softnet"), row.get("nic")) == (None, None, None)


def test_the_console_endpoint_carries_them(server):
    ctx = server["ctx"]
    registry.add_machine(ctx.conn, MAC, "cloner-3", "grp_CLONERS", "test")
    _wave(ctx.conn, "ses_api", {MAC: {"rcvbuf": 9, "inerrors": 9, "abandoned": 4, "softnet": None, "nic": 0}})
    got = server["admin"].get(f"/api/console/machines/{MAC}/data").json()
    [row] = got["wave_drops"]
    assert (row.get("abandoned"), row.get("softnet"), row.get("nic")) == (4, None, 0)
