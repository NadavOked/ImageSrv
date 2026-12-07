"""#3673 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3673`` מסך 4): החזרת מחיצה שכווצה בקליטה (A39, ``growback``) בערוץ האחיד -- שרת וסוכן.

**השרת** (דרך hello וה-API, כדי שבבקרה השלילית הטסטים יגיעו להתנהגות ויכשלו עליה):

1. hello עם ``prompt = SHRINKBACK: ... -- ...`` פותח שאלה אחת: "להשאיר כמו שהיא" ברירת המחדל (שום דבר לא נכתב על הדיסק בלי אדם שאמר כן),
   "להחזיר לגודלה במקור" **אינה הרסנית** (הכפתור כחול, מוקאפ מאושר), התקרה מה שהסוכן ממתין, ומנהל **וגם המכונה** רשאים לענות.
2. טבלת "מה כווץ" (מחיצה / עכשיו / גודלה במקור); כמה מחיצות = ניסוח ברבים; יותר מ-5 שורות נאמרות ב-"ועוד N".
3. הודעה שנקטעה (בלי " -- "), שורה שאינה קטנה מגודלה, או יותר מ-8 שורות: אינה שאלה -- המסך שואל לבדו.
4. תשובה מהקונסולה מגיעה למכונה כ-"answered restore"; תשובה מהמכונה סוגרת אותה בקונסולה; פקיעה = ברירת המחדל "להשאיר", לא תשובה.

**הסוכן** (bash אמיתי): ההודעה היא מה שהשרת מפרק, מהקובץ ש-``shrink_offer_disk`` כותב; תשובת הקונסולה "restore" מחזירה ``restore`` מ-``shrink_restore_ask`` ו-"leave"
מחזירה ``leave``; שאלה ישנה שנענתה אינה אישור; תשובה במסך מדווחת; בלי תשובה -- ``leave``.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from conftest import hello_body
from test_server_room import CLONER1, room_server   # noqa: F401 -- room_server הוא fixture

pytest.importorskip("fastapi")

POINT = "SHRINK-BACK"
PROMPT = "SHRINKBACK: sda|1800|2:86016:230400 -- מחיצה 2 בדיסק sda כווצה לקליטה ולא הוחזרה לגודלה — החזר/השאר"


def hello(client, mac=CLONER1, prompt: str | None = PROMPT) -> dict:
    body = hello_body(mac)
    body["joining"] = False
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


def asked(room_server, prompt: str = PROMPT) -> dict:
    hello(room_server["anon"], prompt=prompt)
    got = open_asks(room_server)
    assert len(got) == 1, f"מחיצה מכווצת, ואין שאלה בערוץ: {channel(room_server)}"
    return got[0]


def mine(answer: dict) -> list[dict]:
    return [a for a in (answer.get("asks") or []) if a["point"] == POINT]


def test_the_question_is_the_approved_one_and_nothing_in_it_is_destructive(room_server):
    got = asked(room_server)

    assert got["title_he"] == "מחיצה 2 כווצה בקליטה ולא הוחזרה לגודלה"
    assert [o["id"] for o in got["options"]] == ["leave", "restore"]
    assert got["safe_default"] == "leave" and got["safe_default_he"] == "להשאיר כמו שהיא"
    assert [o["label_he"] for o in got["options"]] == ["להשאיר כמו שהיא", "להחזיר לגודלה במקור"]
    assert got["options"][0]["outcome_he"] == "שום דבר לא נכתב על הדיסק"
    assert not any(o["destructive"] for o in got["options"]), "הכפתור כחול (מוקאפ מאושר 20/11)"
    assert got["ttl_s"] == 1800 and got["who"] == ["admin", "machine"] and got["entity"] == {"kind": "machine", "key": CLONER1}
    assert "דיסק sda" in got["detail_he"] and "בלי החזרה ווינדוס עולה" in got["detail_he"]


def test_the_table_says_what_was_shrunk(room_server):
    rows = asked(room_server)["rows"]

    assert rows["title_he"] == "מה כווץ" and rows["cols"] == ["מחיצה", "עכשיו", "גודלה במקור"]
    cells = rows["rows"][0]
    assert [c["text"] for c in cells] == ["2", "90 GB", "242 GB"] and cells[2]["arrow"] is True


def test_several_partitions_are_one_question_in_the_plural(room_server):
    got = asked(room_server, "SHRINKBACK: sda|1800|2:86016:230400,3:10:20 -- x")

    assert got["title_he"] == "מחיצות 2, 3 כווצו בקליטה ולא הוחזרו לגודלן"
    assert [o["label_he"] for o in got["options"]] == ["להשאיר כמו שהן", "להחזיר לגודלן במקור"]
    assert [r[0]["text"] for r in got["rows"]["rows"]] == ["2", "3"] and got["rows"]["rows"][1][1]["text"] == "10 MB"


def test_more_rows_than_the_table_holds_are_said_not_dropped(room_server):
    many = ",".join(f"{i}:1000:2000" for i in range(2, 9))      # 7 שורות
    got = asked(room_server, f"SHRINKBACK: sda|1800|{many} -- x")

    assert len(got["rows"]["rows"]) == 5 and got["rows"]["more_he"] == "ועוד 2 מחיצות"


@pytest.mark.parametrize("bad", [
    "SHRINKBACK: sda|1800|2:86016:230400",                         # נקטעה: בלי " -- "
    "SHRINKBACK: sda|1800|2:86016:2304 -- x" "|extra",              # שדה נוסף
    "SHRINKBACK: sda|1800|2:230400:86016 -- x",                     # לא קטנה מגודלה
    "SHRINKBACK: sda|1800|0:1000:2000 -- x",                        # מחיצה 0
    "SHRINKBACK: SDA|1800|2:1000:2000 -- x", "SHRINKBACK: sda|x|2:1000:2000 -- x", "SHRINKBACK: sda|1800| -- x",
    "SHRINKBACK: sda|1800|" + ",".join(["2:1000:2000"] * 9) + " -- x",
    "מחיצה 2 כווצה לקליטה — החזר/השאר"])
def test_a_message_in_a_shape_we_do_not_know_is_not_a_question(room_server, bad):
    hello(room_server["anon"], prompt=bad)
    assert open_asks(room_server) == []


def test_the_question_reaches_the_machine_and_the_consoles_answer_is_restore(room_server):
    got = asked(room_server)
    assert mine(hello(room_server["anon"]))[0]["state"] == "open"

    done = room_server["admin"].post(f"/api/console/brain/asks/{got['id']}/answer", json={"option": "restore"})
    assert done.status_code == 200, done.text
    seen = mine(hello(room_server["anon"]))[0]
    assert seen["state"] == "answered" and seen["effective"] == "restore" and seen["by_user"] is True


def test_the_answer_at_the_machine_screen_closes_the_question_in_the_console(room_server):
    got = asked(room_server)

    posted = room_server["anon"].post("/api/v1/agent/ask-answer", json={"mac": CLONER1, "ask_id": got["id"], "option": "leave"})
    assert posted.status_code == 200, posted.text
    closed = next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])
    assert closed["state"] == "answered" and closed["answer"] == "leave" and closed["answered_role"] == "machine"


def test_a_repeated_hello_is_one_question_another_disk_is_a_new_one(room_server):
    first = asked(room_server)
    hello(room_server["anon"])
    assert len(open_asks(room_server)) == 1

    hello(room_server["anon"], prompt=PROMPT.replace("sda", "sdb"))
    now = open_asks(room_server)
    assert len(now) == 1 and now[0]["id"] != first["id"] and "דיסק sdb" in now[0]["detail_he"]
    assert next(a for a in channel(room_server)["recent"] if a["id"] == first["id"])["state"] == "cancelled"


def test_without_an_answer_the_question_expires_and_the_default_is_leave(room_server):
    ctx = room_server["ctx"]
    got = asked(room_server)
    later = datetime.now(timezone.utc) + timedelta(seconds=got["ttl_s"] + 5)

    from server.brain import ask
    assert ask.expire_due(ctx.conn, later) == 1
    seen = ask.for_machine(ctx.conn, CLONER1, later)[0]
    assert seen["state"] == "expired" and seen["effective"] == "leave" and seen["by_user"] is False


def test_a_hello_without_the_message_closes_the_event(room_server):
    got = asked(room_server)

    hello(room_server["anon"], prompt=None)
    assert next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])["state"] == "cancelled"
    assert open_asks(room_server) == []


def test_with_the_brain_off_nothing_reaches_the_channel(room_server):
    ctx = room_server["ctx"]
    ctx.conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('brain_veto_mode', 'off')")
    ctx.conn.commit()
    hello(room_server["anon"])

    assert open_asks(room_server) == []


# --- הסוכן ----------------------------------------------------------------------------------------------------------

from test_cloner_gui import BASH, posix, sh                                  # noqa: E402
from agentlib import flat_lib                                                # noqa: E402

shell = pytest.mark.skipif(BASH is None or shutil.which("jq") is None, reason="bash and jq are required")


def ask(id_: int, state: str, effective: str | None = None) -> dict:
    return {"id": id_, "point": POINT, "state": state, "effective": effective}


def restore_ask(tmp_path: Path, background: str, asks: list[dict], waited: int = 6) -> tuple[str, Path]:
    """``shrink_restore_ask`` על הקוד האמיתי (גשר המסך חי: ``sleep``); ``background`` רץ אחרי שהשאלה על המסך (``ask-request``)."""
    run = tmp_path / "run"; gui = run / "gui"; target = run / "targets" / "sda"
    for d in (gui, target):
        d.mkdir(parents=True, exist_ok=True)
    (run / "asks.json").write_text(json.dumps(asks), encoding="utf-8", newline="\n")
    (target / "shrunk.ask").write_text(f"2|table|{230400 * 1048576}|{86016 * 1048576}\n", newline="\n")
    out = sh(f"export RUN_DIR={posix(run)!r} GUI_DIR={posix(gui)!r} LOG_FILE={posix(run / 'log')!r} WAIT_SHRINK_GUI_S={waited} ASK_FLOOR=3; "   # #4852: כמו shrink_ask_back: התקרה נלקחת לפני ה-hello ששואל, לא אחרי הצגת השאלה
             f". {posix(flat_lib())}/common.sh; . {posix(flat_lib())}/ask.sh; . {posix(flat_lib())}/askgui.sh; . {posix(flat_lib())}/shrinkoffer.sh; "
             "attended_power_check() { :; }; ask_answer() { echo \"POST $1 $2\" >> \"$RUN_DIR/posted\"; }; "
             "sleep 30 & _gui_pid=$!; "
             f"( for _ in $(seq 1 100); do [ -s \"$GUI_DIR/ask-request\" ] && break; sleep 0.1; done; {background} ) & "
             'shrink_restore_ask sda "$RUN_DIR/targets/sda/shrunk.ask"; echo "rc=$?"; kill $_gui_pid 2>/dev/null; wait', timeout=60)
    return out.stdout, run


@shell
def test_the_message_to_the_server_is_what_the_server_parses(tmp_path):
    run = tmp_path / "run"; (run / "targets" / "sda").mkdir(parents=True)
    (run / "targets" / "sda" / "shrunk.ask").write_text(f"2|table|{230400 * 1048576}|{86016 * 1048576}\n3|fs|{2000 * 1048576}|{1000 * 1048576}\n", newline="\n")
    out = sh(f"export RUN_DIR={posix(run)!r} LOG_FILE={posix(run / 'log')!r} WAIT_SHRINK_GUI_S=1800; "
             f". {posix(flat_lib())}/common.sh; . {posix(flat_lib())}/shrinkoffer.sh; shrink_back_message sda \"$RUN_DIR/targets/sda/shrunk.ask\"")

    assert out.stdout.strip() == "SHRINKBACK: sda|1800|2:86016:230400,3:1000:2000", out.stdout + out.stderr
    from server.brain import growbackask
    assert growbackask.parse(out.stdout.strip() + " -- x")["rows"] == [(2, 86016 * 1048576, 230400 * 1048576), (3, 1000 * 1048576, 2000 * 1048576)]


@shell
def test_the_console_answering_restore_returns_restore(tmp_path):
    new = json.dumps([ask(3, "answered", "leave"), ask(7, "answered", "restore")])
    out, run = restore_ask(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"", [ask(3, "answered", "leave")])

    assert out.split() == ["restore", "rc=0"], out
    assert not (run / "posted").exists(), "תשובה של הקונסולה אינה נשלחת בחזרה"


@shell
def test_the_console_answering_leave_and_an_old_restore_answer_return_leave(tmp_path):
    new = json.dumps([ask(3, "answered", "restore"), ask(7, "answered", "leave")])
    out, _ = restore_ask(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"", [ask(3, "answered", "restore")])
    assert out.split() == ["leave", "rc=0"], out

    out, _ = restore_ask(tmp_path / "old", "sleep 1", [ask(3, "answered", "restore")], waited=3)     # רק הישנה ברשימה: אין תשובה
    assert out.split() == ["leave", "rc=0"], out


@shell
def test_the_floor_is_taken_before_the_hello_that_asks(tmp_path):
    """השרת פתח את השאלה (7) כבר בפעימה הראשונה, לפני שלולאת המסך התחילה: היא עדיין השאלה הזו, לא "ישנה"."""
    run = tmp_path / "run"; (run / "gui").mkdir(parents=True); (run / "targets" / "sda").mkdir(parents=True)
    (run / "asks.json").write_text(json.dumps([ask(3, "answered", "leave")]), encoding="utf-8", newline="\n")
    (run / "targets" / "sda" / "shrunk.ask").write_text(f"2|table|{230400 * 1048576}|{86016 * 1048576}\n", newline="\n")
    new = json.dumps([ask(3, "answered", "leave"), ask(7, "answered", "restore")])
    out = sh(f"export RUN_DIR={posix(run)!r} GUI_DIR={posix(run / 'gui')!r} LOG_FILE={posix(run / 'log')!r} WAIT_SHRINK_GUI_S=6; "
             f". {posix(flat_lib())}/common.sh; . {posix(flat_lib())}/ask.sh; . {posix(flat_lib())}/askgui.sh; . {posix(flat_lib())}/shrinkoffer.sh; "
             "attended_power_check() { :; }; "
             f"attended() {{ shift; printf '%s' '{new}' > \"$RUN_DIR/asks.json\"; \"$@\"; }}; sleep 30 & _gui_pid=$!; "
             "shrink_ask_back sda \"$RUN_DIR/targets/sda/shrunk.ask\" 'q'; echo \"rc=$?\"; kill $_gui_pid 2>/dev/null; wait", timeout=60)

    assert out.stdout.split() == ["restore", "rc=0"], out.stdout + out.stderr


@shell
def test_the_answer_at_the_screen_is_reported_to_the_server(tmp_path):
    """#4852: השאלה (7) כבר פתוחה כשהלולאה מתחילה -- התקרה (3) היא מה שמבדיל אותה מהישנה, ולא מי הקדים את מי."""
    out, run = restore_ask(
        tmp_path, "N=$(IFS='|' read -r n _ < \"$GUI_DIR/ask-request\"; echo \"$n\"); "
                  "printf '%s|restore\\n' \"$N\" > \"$GUI_DIR/ask-decision\"", [ask(3, "answered", "leave"), ask(7, "open")])

    assert out.split() == ["restore", "rc=0"], out
    assert (run / "posted").read_text().strip() == "POST 7 restore"


@shell
def test_no_answer_anywhere_leaves_the_partition_as_it_is(tmp_path):
    out, _ = restore_ask(tmp_path, "sleep 1", [], waited=2)

    assert out.split() == ["leave", "rc=0"], out
