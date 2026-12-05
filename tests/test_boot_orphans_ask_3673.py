"""#3673 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3673`` מסך 6): רשומות Boot יתומות (A40) -- ערוץ האישור. שרת וסוכן.

**ההכרעה (01/12): השאלה אינה חוסמת.** הסבב ופס הייצור נסגרים כרגיל; הסוכן אינו ממתין ואינו שולח ``prompt``; ה-hello נושא את השדה ``boot_orphans`` והשאלה פתוחה בערוץ.

**השרת** (דרך hello וה-API):

1. hello עם ``boot_orphans`` פותח שאלה אחת: "להשאיר" ברירת המחדל, "למחוק" **הרסנית** (כפתור אדום) ונבחרת רק בתשובה של אדם; מנהל **וגם המכונה** רשאים לענות; 30 דקות.
2. טבלת "הרשומות שיימחקו" (רשומה / שם / הדיסק שלה), עם ההערה על USB ו-PXE.
3. שדה בצורה לא מוכרת, ארוך מדי או ריק: אינו שאלה. השדה אינו ``prompt`` -- לא נשמר ב-``net_devices.prompt`` ולא נועל גל.
4. hello בלי השדה (או עם אוסף אחר) סוגר את האירוע; מכונה שכבתה (אין hello) משאירה אותו פתוח עד שפג; פקיעה = "להשאיר", לא תשובה.

**הסוכן** (sh אמיתי + efibootmgr מזויף, כמו ``test_bootorphans_2231``):

5. אחרי סריקה שמצאה -- ``boot_orphans`` ב-hello, **והסריקה חוזרת מיד** (לא חוסמת). בלי רשומות, ``unchecked`` או יותר מ-8 -- אין שדה.
6. תשובה "למחוק" מהקונסולה מוחקת **בדיוק** את המספרים שבשאלה (סריקה טרייה); "להשאיר", תשובה ישנה (מתחת לרצפה), פקיעה ובלי תשובה -- לא נמחק דבר.
7. רשומה שכבר אינה מתה (הדיסק חזר) אינה נמחקת גם בתשובה "למחוק".

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone

import pytest

from conftest import hello_body
from test_server_room import CLONER1, room_server   # noqa: F401 -- room_server הוא fixture

pytest.importorskip("fastapi")

POINT = "BOOT-ORPHANS"
FIELD = "1800|0003:11111111:ubuntu"
TWO = "1800|0003:3f2a9c1e:Windows Boot Manager,0007:a81d04b7:ubuntu"


def hello(client, mac=CLONER1, field: str | None = FIELD, prompt: str | None = None) -> dict:
    body = hello_body(mac)
    body["joining"] = False
    if field is not None:
        body["boot_orphans"] = field
    if prompt is not None:
        body["waiting_for"], body["prompt"] = "operator", prompt
    response = client.post("/api/v1/agent/hello", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def channel(room_server) -> dict:
    response = room_server["admin"].get("/api/console/brain/asks")
    assert response.status_code == 200, response.text
    return response.json()


def open_asks(room_server) -> list[dict]:
    return [a for a in channel(room_server)["open"] if a["point"] == POINT]


def asked(room_server, field: str = FIELD) -> dict:
    hello(room_server["anon"], field=field)
    got = open_asks(room_server)
    assert len(got) == 1, f"רשומות יתומות, ואין שאלה בערוץ: {channel(room_server)}"
    return got[0]


def mine(answer: dict) -> list[dict]:
    return [a for a in (answer.get("asks") or []) if a["point"] == POINT]


def test_the_question_leaves_by_default_and_deleting_is_the_only_destructive_answer(room_server):
    got = asked(room_server, TWO)

    assert got["title_he"] == "נמצאו 2 רשומות אתחול של דיסק שכבר לא קיים"
    assert [o["id"] for o in got["options"]] == ["leave", "delete"]
    assert got["safe_default"] == "leave" and got["safe_default_he"] == "להשאיר את הרשומות"
    leave, delete = got["options"]
    assert delete["destructive"] is True and delete["label_he"] == "למחוק 2 רשומות" and delete["verb_he"] == "מחיקת הרשומות"
    assert leave["destructive"] is False and "delete" != got["safe_default"]
    assert got["ttl_s"] == 1800 and got["who"] == ["admin", "machine"] and got["entity"] == {"kind": "machine", "key": CLONER1}
    assert "NVRAM" in got["detail_he"] and "אינה נוגעת בדיסקים" in got["detail_he"]


def test_one_entry_is_in_the_singular(room_server):
    got = asked(room_server)

    assert got["title_he"] == "נמצאה רשומת אתחול של דיסק שכבר לא קיים"
    assert [o["label_he"] for o in got["options"]] == ["להשאיר את הרשומה", "למחוק את הרשומה"]


def test_the_table_names_each_entry_and_says_what_is_never_deleted(room_server):
    rows = asked(room_server, TWO)["rows"]

    assert rows["title_he"] == "הרשומות שיימחקו" and rows["cols"] == ["רשומה", "שם", "הדיסק שלה"]
    first = rows["rows"][0]
    assert [c["text"] for c in first] == ["Boot0003", "Windows Boot Manager", "אינו במחשב"]
    assert first[2]["tone"] == "bad" and first[2]["sub"] == "3f2a9c1e–…"
    assert rows["more_he"] == "רשומות USB ו-PXE לא נמחקות, וסדר האתחול נשמר."


def test_more_entries_than_the_table_holds_are_said(room_server):
    many = "1800|" + ",".join(f"{i:04X}:{i:08x}:e{i}" for i in range(1, 8))     # 7 רשומות
    got = asked(room_server, many)

    assert len(got["rows"]["rows"]) == 5 and got["rows"]["more_he"].startswith("ועוד 2 רשומות. ")


@pytest.mark.parametrize("bad", [
    "", "1800|", "|0003:11111111:ubuntu", "x|0003:11111111:ubuntu",
    "1800|0003:11111111", "1800|0003:1111111:ubuntu", "1800|0003:1111111G:ubuntu", "1800|3:11111111:ubuntu", "1800|000g:11111111:ubuntu",
    "1800|0003:11111111:", "1800|0003:11111111:a,0003:22222222:b",                # בלי שם; אותו מספר פעמיים
    "1800|" + ",".join(f"{i:04X}:{i:08x}:e" for i in range(1, 10)),                # 9 רשומות
    "1800|0003:11111111:" + "x" * 500])
def test_a_field_in_a_shape_we_do_not_know_is_not_a_question(room_server, bad):
    hello(room_server["anon"], field=bad)
    assert open_asks(room_server) == []


def test_the_field_is_not_a_prompt_and_holds_no_wave(room_server):
    """השאלה אינה חוסמת: ה-hello לא נושא ``waiting_for``, ושום ``prompt`` לא נשמר על המכונה."""
    asked(room_server)

    conn = room_server["ctx"].conn
    row = conn.execute("SELECT prompt FROM net_devices WHERE mac = ?", (CLONER1,)).fetchone()
    assert row is not None and not row["prompt"], dict(row) if row else row


def test_the_question_reaches_the_machine_and_the_consoles_answer_is_delete(room_server):
    got = asked(room_server)
    assert mine(hello(room_server["anon"]))[0]["state"] == "open"

    done = room_server["admin"].post(f"/api/console/brain/asks/{got['id']}/answer", json={"option": "delete"})
    assert done.status_code == 200, done.text
    seen = mine(hello(room_server["anon"]))[0]
    assert seen["state"] == "answered" and seen["effective"] == "delete" and seen["by_user"] is True


def test_the_answer_at_the_machine_screen_closes_the_question_in_the_console(room_server):
    got = asked(room_server)

    posted = room_server["anon"].post("/api/v1/agent/ask-answer", json={"mac": CLONER1, "ask_id": got["id"], "option": "leave"})
    assert posted.status_code == 200, posted.text
    closed = next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])
    assert closed["state"] == "answered" and closed["answer"] == "leave" and closed["answered_role"] == "machine"


def test_a_repeated_hello_is_one_question_another_set_is_a_new_one(room_server):
    first = asked(room_server)
    hello(room_server["anon"])
    assert len(open_asks(room_server)) == 1

    hello(room_server["anon"], field=TWO)
    now = open_asks(room_server)
    assert len(now) == 1 and now[0]["id"] != first["id"]
    assert next(a for a in channel(room_server)["recent"] if a["id"] == first["id"])["state"] == "cancelled"


def test_a_machine_that_went_quiet_keeps_the_question_open_until_it_expires_as_leave(room_server):
    """מכונה שכבתה אינה שולחת hello: השאלה לא נסגרת בגללה. אחרי 30 דקות בלי תשובה מוחל "להשאיר" -- ולא נמחק דבר."""
    ctx = room_server["ctx"]
    got = asked(room_server)
    assert open_asks(room_server)[0]["id"] == got["id"]                              # אין hello נוסף

    later = datetime.now(timezone.utc) + timedelta(seconds=got["ttl_s"] + 5)
    from server.brain import ask
    assert ask.expire_due(ctx.conn, later) == 1
    seen = ask.for_machine(ctx.conn, CLONER1, later)[0]
    assert seen["state"] == "expired" and seen["effective"] == "leave" and seen["by_user"] is False


def test_a_hello_without_the_field_closes_the_event(room_server):
    got = asked(room_server)

    hello(room_server["anon"], field=None)
    assert next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])["state"] == "cancelled"
    assert open_asks(room_server) == []


def test_with_the_brain_off_nothing_reaches_the_channel(room_server):
    ctx = room_server["ctx"]
    ctx.conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('brain_veto_mode', 'off')")
    ctx.conn.commit()
    hello(room_server["anon"])

    assert open_asks(room_server) == []


# --- הסוכן ----------------------------------------------------------------------------------------------------------

from pathlib import Path                                                       # noqa: E402

from test_bootorphans_2231 import BASH, DEAD2, OLD, OLD2, PXE, UBUNTU, WIN, Box  # noqa: E402,F401
from test_agent import AGENT, posix                                           # noqa: E402

shell = pytest.mark.skipif(BASH is None or shutil.which("jq") is None, reason="bash and jq are required")
TWO_DEAD = dict(nvram=(WIN, PXE, UBUNTU, DEAD2), order="0001,0000,0003,0004")


def ask(id_: int, state: str, effective: str | None = None) -> dict:
    return {"id": id_, "point": POINT, "state": state, "effective": effective}


class Offer(Box):
    """``Box`` של #2231, עם ``ask.sh`` ו-``askgui.sh`` (הנקודה והרצפה) והרשימה של השרת ב-``asks.json``."""

    def __init__(self, tmp_path: Path, asks: list[dict] | None = None, **kw):
        tmp_path.mkdir(parents=True, exist_ok=True)
        super().__init__(tmp_path, **kw)
        self.script += f'. {posix(AGENT)}/lib/core/ask.sh; . {posix(AGENT)}/lib/gui/askgui.sh; '
        self.asks(asks or [])

    def asks(self, asks: list[dict]) -> None:
        (self.run / "asks.json").write_text(json.dumps(asks), encoding="utf-8", newline="\n")

    def file(self, name: str) -> str | None:
        p = self.run / name
        return p.read_text(encoding="utf-8").strip() if p.exists() else None

    def out(self, command: str) -> str:
        import subprocess
        res = subprocess.run([BASH, "-c", 'export PATH="/usr/bin:$PATH"; ' + self.script + command], capture_output=True, text=True,
                             encoding="utf-8", cwd=str(AGENT.parent), stdin=subprocess.DEVNULL)
        assert res.returncode == 0, res.stderr
        return res.stdout


@shell
def test_a_scan_that_found_offers_the_field_and_returns_at_once(tmp_path):
    box = Offer(tmp_path, asks=[ask(3, "answered", "leave")])
    start = datetime.now()
    out = box.out("bootorphans_scan > /dev/null; bootorphans_json")

    assert (datetime.now() - start).total_seconds() < 20, "השאלה אינה חוסמת"
    assert out == f',"boot_orphans":"1800|0003:{OLD[:8]}:ubuntu"', out
    assert box.file("bootorphans.floor") == "3", "הרצפה נלקחה לפני ה-hello ששואל"
    from server.brain import bootorphask
    assert bootorphask.parse(f"1800|0003:{OLD[:8]}:ubuntu")["entries"] == [("0003", OLD[:8], "ubuntu")]


@shell
def test_two_entries_and_a_label_the_server_would_not_parse(tmp_path):
    weird = f'Boot0003* my, "disk": x\tHD(1,GPT,{OLD},0x800,0x1)/File(\\a)'
    box = Offer(tmp_path, nvram=(WIN, PXE, weird, DEAD2), order="0001,0000,0003,0004")
    out = box.out("bootorphans_scan > /dev/null; bootorphans_json")

    field = json.loads("{" + out.lstrip(",") + "}")["boot_orphans"]
    from server.brain import bootorphask
    found = bootorphask.parse(field)
    assert found is not None and [e[0] for e in found["entries"]] == ["0003", "0004"], field
    assert found["entries"][0][2] == "my_ _disk__ x", found["entries"]


@shell
def test_nothing_found_or_not_checked_or_too_many_is_no_field(tmp_path):
    none = Offer(tmp_path / "a", nvram=(WIN, PXE), order="0001,0000")
    assert none.out("bootorphans_scan > /dev/null; bootorphans_json") == ""
    assert none.file("bootorphans.ask") is None

    unchecked = Offer(tmp_path / "b", env="FAKE_V=fail")
    assert unchecked.out("bootorphans_scan > /dev/null; bootorphans_json") == "" and unchecked.file("bootorphans.ask") is None

    many = tuple(f"Boot{i:04X}* e{i}\tHD(1,GPT,{i:08x}-2222-3333-4444-555555555555,0x800,0x1)/File(\\a)" for i in range(0x10, 0x19))   # 9
    box = Offer(tmp_path / "c", nvram=(WIN, PXE) + many, order="0001,0000")
    assert box.out("bootorphans_scan > /dev/null; bootorphans_json") == "" and box.file("bootorphans.ask") is None


@shell
def test_a_new_scan_forgets_the_old_offer(tmp_path):
    box = Offer(tmp_path)
    box.out("bootorphans_scan")
    assert box.file("bootorphans.ask") is not None
    (box.nvram).write_text(box.nvram.read_text().replace("Boot0003", "Boot0009"), newline="\n")
    box.nvram.write_text("".join(l + "\n" for l in ("BootOrder: 0001,0000", WIN, PXE)), newline="\n")
    box.out("bootorphans_scan")

    assert box.file("bootorphans.ask") is None and box.file("bootorphans.floor") is None


def apply(box: Offer, asks: list[dict]) -> list[str]:
    box.asks(asks)
    box.out("bootorphans_apply")
    return box.deletes()


@shell
def test_the_console_answering_delete_deletes_exactly_the_questions_entries(tmp_path):
    box = Offer(tmp_path, asks=[ask(3, "answered", "leave")], **TWO_DEAD)
    box.out("bootorphans_scan")
    assert box.deletes() == []
    deletes = apply(box, [ask(3, "answered", "leave"), ask(7, "answered", "delete")])

    assert deletes == ["-B -b 0003", "-B -b 0004"], deletes
    assert "Boot0003" not in box.nvram.read_text() and "Boot0000*" in box.nvram.read_text() and "Boot0001*" in box.nvram.read_text()
    assert box.file("bootorphans.ask") is None, "תשובה אחת, פעם אחת"
    assert json.loads(box.file("bootorphans-clean.json"))["state"] == "cleaned"


@shell
def test_leave_an_old_answer_and_no_answer_delete_nothing(tmp_path):
    for n, asks in enumerate(([ask(3, "answered", "leave"), ask(7, "answered", "leave")],       # להשאיר
                              [ask(3, "answered", "delete")],                                    # ישנה: מתחת לרצפה
                              [ask(3, "answered", "leave"), ask(7, "expired", "leave")],         # פקעה
                              [ask(3, "answered", "leave"), ask(7, "open")], [])):               # בלי תשובה / בלי רשימה
        box = Offer(tmp_path / str(n), asks=[ask(3, "answered", "leave")], **TWO_DEAD)
        box.out("bootorphans_scan")
        assert apply(box, asks) == [], f"{n}: {asks}"
        assert "Boot0003*" in box.nvram.read_text() and "Boot0004*" in box.nvram.read_text(), f"{n}: the NVRAM was touched"


@shell
def test_an_answered_leave_stops_the_offer(tmp_path):
    box = Offer(tmp_path, asks=[ask(3, "answered", "leave")])
    box.out("bootorphans_scan")
    apply(box, [ask(3, "answered", "leave"), ask(7, "answered", "leave")])

    assert box.file("bootorphans.ask") is None and box.out("bootorphans_json") == ""


@shell
def test_an_entry_that_is_not_dead_any_more_is_not_deleted_even_when_approved(tmp_path):
    box = Offer(tmp_path, asks=[ask(3, "answered", "leave")], **TWO_DEAD)
    box.out("bootorphans_scan")
    # הדיסק של 0004 חזר: ה-PARTUUID שלו על מחיצה שהקרנל מונה. הסריקה הטרייה של ``bootorphans_clean`` מסרבת, הכול-או-כלום.
    box.uuids.write_text(box.uuids.read_text() + f"sda3 {OLD2}\n", newline="\n")
    (box.sys / "sys/class/block/sda3").mkdir()
    (box.sys / "sys/class/block/sda3/partition").write_text("3\n")
    deletes = apply(box, [ask(3, "answered", "leave"), ask(7, "answered", "delete")])

    assert deletes == [], deletes
    assert json.loads(box.file("bootorphans-clean.json"))["state"] == "refused"


@shell
def test_without_a_floor_nothing_is_taken_for_an_answer(tmp_path):
    """רצפה שלא נקראה היא "לא בדקנו", לא 0: תשובה ישנה לא תמחק (עיקרון 5)."""
    box = Offer(tmp_path, asks=[ask(3, "answered", "leave")], **TWO_DEAD)
    box.out("bootorphans_scan")
    (box.run / "bootorphans.floor").unlink()

    assert apply(box, [ask(3, "answered", "delete")]) == []
