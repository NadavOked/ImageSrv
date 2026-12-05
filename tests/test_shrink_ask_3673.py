"""#3673 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3673`` מסך 5): כיווץ המקור בקליטה (B9, ``shrink_ask``) בערוץ האחיד -- שרת וסוכן.

**השרת** (דרך hello וה-API, כדי שבבקרה השלילית הטסטים יגיעו להתנהגות ויכשלו עליה):

1. hello עם ``prompt = SHRINKASK: ... -- ...`` פותח שאלה אחת עם שלוש אפשרויות **שאינן הרסניות** (המקור לא נכתב): "לבטל את הקליטה" ברירת
   המחדל (שום דבר לא מכווץ בלי אדם שאמר כן), התקרה מה שהסוכן ממתין, ומנהל **וגם המכונה** רשאים לענות.
2. טבלת "מה יכווץ" (מחיצה / עכשיו / אחרי הכיווץ); כמה מחיצות = ניסוח ברבים; יותר מ-5 שורות נאמרות ב-"ועוד N".
3. הודעה שנקטעה (בלי " -- "), שורה שאינה מתכווצת, או יותר מ-8 שורות: אינה שאלה -- המסך שואל לבדו.
4. תשובה מהקונסולה מגיעה למכונה כ-"answered continue"; תשובה מהמכונה סוגרת אותה בקונסולה; פקיעה = ברירת המחדל "לבטל", לא תשובה.

**הסוכן** (bash אמיתי): ההודעה היא מה שהשרת מפרק, מהתוכנית ש-``shrink_before_capture`` כותב; תשובת הקונסולה מוחזרת מגשר הכיווץ
(``gui_shrink_choice``) כאילו נלחצה במסך; שאלה ישנה שנענתה אינה אישור; תשובה במסך מדווחת; בלי תשובה -- ``cancel``; שידור ישיר אינו שואל בערוץ.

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

POINT = "SHRINK-ASK"
PROMPT = "SHRINKASK: sda|1800|2:230400:86016 -- הקליטה תכווץ במחשב הזה: מחיצה 2 מ-242 GB ל-90 GB — המשך/ביטול"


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
    assert len(got) == 1, f"קליטה שמכווצת, ואין שאלה בערוץ: {channel(room_server)}"
    return got[0]


def mine(answer: dict) -> list[dict]:
    return [a for a in (answer.get("asks") or []) if a["point"] == POINT]


def test_the_question_is_the_approved_one_and_nothing_in_it_is_destructive(room_server):
    got = asked(room_server)

    assert got["title_he"] == "הקליטה תכווץ מחיצה במחשב הזה"
    assert [o["id"] for o in got["options"]] == ["cancel", "continue", "plain"]
    assert [o["label_he"] for o in got["options"]] == ["לבטל את הקליטה", "לכווץ ולקלוט", "לקלוט בלי כיווץ"]
    assert got["safe_default"] == "cancel" and got["safe_default_he"] == "לבטל את הקליטה"
    assert got["options"][0]["outcome_he"] == "שום דבר לא יכווץ והקליטה תיעצר"
    assert not any(o["destructive"] for o in got["options"]), "המקור לא נכתב: הכפתור כחול (מוקאפ מאושר 20/11)"
    assert got["ttl_s"] == 1800 and got["who"] == ["admin", "machine"] and got["entity"] == {"kind": "machine", "key": CLONER1}
    assert "דיסק sda" in got["detail_he"] and "המקור לא נכתב" in got["detail_he"]


def test_the_table_says_what_will_be_shrunk(room_server):
    rows = asked(room_server)["rows"]

    assert rows["title_he"] == "מה יכווץ" and rows["cols"] == ["מחיצה", "עכשיו", "אחרי הכיווץ"]
    cells = rows["rows"][0]
    assert [c["text"] for c in cells] == ["2", "242 GB", "90 GB"] and cells[2]["arrow"] is True


def test_several_partitions_are_one_question_in_the_plural(room_server):
    got = asked(room_server, "SHRINKASK: sda|1800|2:230400:86016,3:20:10 -- x")

    assert got["title_he"] == "הקליטה תכווץ מחיצות במחשב הזה"
    assert [r[0]["text"] for r in got["rows"]["rows"]] == ["2", "3"] and got["rows"]["rows"][1][2]["text"] == "10 MB"


def test_more_rows_than_the_table_holds_are_said_not_dropped(room_server):
    many = ",".join(f"{i}:2000:1000" for i in range(2, 9))      # 7 שורות
    got = asked(room_server, f"SHRINKASK: sda|1800|{many} -- x")

    assert len(got["rows"]["rows"]) == 5 and got["rows"]["more_he"] == "ועוד 2 מחיצות"


@pytest.mark.parametrize("bad", [
    "SHRINKASK: sda|1800|2:230400:86016",                          # נקטעה: בלי " -- "
    "SHRINKASK: sda|1800|2:86016:230400 -- x",                      # לא מתכווצת
    "SHRINKASK: sda|1800|2:1000:1000 -- x",                         # שווה
    "SHRINKASK: sda|1800|0:2000:1000 -- x",                         # מחיצה 0
    "SHRINKASK: sda|1800|2:2000:0 -- x",                            # אחרי = 0
    "SHRINKASK: sda|1800|2:2000:1000,2:3000:1000 -- x",             # אותה מחיצה פעמיים
    "SHRINKASK: SDA|1800|2:2000:1000 -- x", "SHRINKASK: sda|x|2:2000:1000 -- x", "SHRINKASK: sda|1800| -- x",
    "SHRINKASK: sda|1800|" + ",".join(f"{i}:2000:1000" for i in range(2, 11)) + " -- x",
    "הקליטה תכווץ במחשב הזה: מחיצה 2 מ-242 GB ל-90 GB — המשך/ביטול"])
def test_a_message_in_a_shape_we_do_not_know_is_not_a_question(room_server, bad):
    hello(room_server["anon"], prompt=bad)
    assert open_asks(room_server) == []


def test_the_question_reaches_the_machine_and_the_consoles_answer_is_continue(room_server):
    got = asked(room_server)
    assert mine(hello(room_server["anon"]))[0]["state"] == "open"

    done = room_server["admin"].post(f"/api/console/brain/asks/{got['id']}/answer", json={"option": "continue"})
    assert done.status_code == 200, done.text
    seen = mine(hello(room_server["anon"]))[0]
    assert seen["state"] == "answered" and seen["effective"] == "continue" and seen["by_user"] is True


def test_the_answer_at_the_machine_screen_closes_the_question_in_the_console(room_server):
    got = asked(room_server)

    posted = room_server["anon"].post("/api/v1/agent/ask-answer", json={"mac": CLONER1, "ask_id": got["id"], "option": "plain"})
    assert posted.status_code == 200, posted.text
    closed = next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])
    assert closed["state"] == "answered" and closed["answer"] == "plain" and closed["answered_role"] == "machine"


def test_a_repeated_hello_is_one_question_another_disk_is_a_new_one(room_server):
    first = asked(room_server)
    hello(room_server["anon"])
    assert len(open_asks(room_server)) == 1

    hello(room_server["anon"], prompt=PROMPT.replace("sda", "sdb"))
    now = open_asks(room_server)
    assert len(now) == 1 and now[0]["id"] != first["id"] and "דיסק sdb" in now[0]["detail_he"]
    assert next(a for a in channel(room_server)["recent"] if a["id"] == first["id"])["state"] == "cancelled"


def test_without_an_answer_the_question_expires_and_the_default_is_cancel(room_server):
    ctx = room_server["ctx"]
    got = asked(room_server)
    later = datetime.now(timezone.utc) + timedelta(seconds=got["ttl_s"] + 5)

    from server.brain import ask
    assert ask.expire_due(ctx.conn, later) == 1
    seen = ask.for_machine(ctx.conn, CLONER1, later)[0]
    assert seen["state"] == "expired" and seen["effective"] == "cancel" and seen["by_user"] is False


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
PLAN = f"2|g|u|2048|1000|{230400 * 1048576}|{86016 * 1048576}\n"            # idx|guid|uguid|start|size|cur bytes|new bytes


def ask(id_: int, state: str, effective: str | None = None) -> dict:
    return {"id": id_, "point": POINT, "state": state, "effective": effective}


def setup(tmp_path: Path, asks: list[dict]) -> tuple[Path, Path, Path]:
    run = tmp_path / "run"; gui = run / "gui"
    gui.mkdir(parents=True, exist_ok=True)
    (run / "asks.json").write_text(json.dumps(asks), encoding="utf-8", newline="\n")
    (run / "plan").write_text(PLAN, newline="\n")
    return run, gui, run / "plan"


def prelude(run: Path, gui: Path, waited: int) -> str:
    lib = posix(flat_lib())
    return (f"export RUN_DIR={posix(run)!r} GUI_DIR={posix(gui)!r} LOG_FILE={posix(run / 'log')!r} WAIT_SHRINK_GUI_S={waited}; "
            f". {lib}/common.sh; . {lib}/ask.sh; . {lib}/askgui.sh; . {lib}/shrinkplan.sh; . {lib}/shrinkgui.sh; "
            "attended_power_check() { :; }; ask_answer() { echo \"POST $1 $2\" >> \"$RUN_DIR/posted\"; }; ")


def choice(tmp_path: Path, background: str, asks: list[dict], waited: int = 6) -> tuple[str, Path]:
    """``shrink_ask_channel`` על הקוד האמיתי (גשר המסך חי: ``sleep``); ``background`` רץ אחרי שהשאלה על המסך (``shrink-request``)."""
    run, gui, _ = setup(tmp_path, asks)
    out = sh(prelude(run, gui, waited) + "attended() { shift; \"$@\"; }; sleep 30 & _gui_pid=$!; "
             f"( for _ in $(seq 1 100); do [ -s \"$GUI_DIR/shrink-request\" ] && break; sleep 0.1; done; {background} ) & "
             'shrink_ask_channel sda "$RUN_DIR/plan" q; echo "rc=$?"; kill $_gui_pid 2>/dev/null; wait', timeout=60)
    return out.stdout, run


@shell
def test_the_message_to_the_server_is_what_the_server_parses(tmp_path):
    run, gui, plan = setup(tmp_path, [])
    plan.write_text(PLAN + f"3|g|u|9000|1000|{20 * 1048576}|{10 * 1048576}\n", newline="\n")
    out = sh(prelude(run, gui, 1800) + 'shrink_ask_message sda "$RUN_DIR/plan"')

    assert out.stdout.strip() == "SHRINKASK: sda|1800|2:230400:86016,3:20:10", out.stdout + out.stderr
    from server.brain import shrinkask
    assert shrinkask.parse(out.stdout.strip() + " -- x")["rows"] == [(2, 230400 * 1048576, 86016 * 1048576), (3, 20 * 1048576, 10 * 1048576)]


@shell
def test_a_plan_it_cannot_read_or_that_is_too_long_is_no_message(tmp_path):
    run, gui, plan = setup(tmp_path, [])
    plan.write_text(PLAN + "garbage\n", newline="\n")                    # שורה שאינה שורה: לא מדלגים עליה בשקט
    one = sh(prelude(run, gui, 1800) + 'shrink_ask_message sda "$RUN_DIR/plan"')
    plan.write_text("".join(f"{i}|g|u|1|1|{2 * 1048576}|{1048576}\n" for i in range(2, 11)), newline="\n")   # 9 שורות
    nine = sh(prelude(run, gui, 1800) + 'shrink_ask_message sda "$RUN_DIR/plan"')

    assert one.stdout.strip() == "" and nine.stdout.strip() == "", (one.stdout, nine.stdout)


@shell
def test_the_console_answering_continue_returns_continue(tmp_path):
    new = json.dumps([ask(3, "answered", "cancel"), ask(7, "answered", "continue")])
    out, run = choice(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"", [ask(3, "answered", "cancel")])

    assert out.split() == ["continue", "rc=0"], out
    assert not (run / "posted").exists(), "תשובה של הקונסולה אינה נשלחת בחזרה"


@shell
def test_the_console_answering_plain_and_cancel_return_them(tmp_path):
    for n, answer in enumerate(("plain", "cancel")):
        new = json.dumps([ask(3, "answered", "continue"), ask(7, "answered", answer)])
        out, _ = choice(tmp_path / str(n), f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"", [ask(3, "answered", "continue")])
        assert out.split() == [answer, "rc=0"], out


@shell
def test_an_old_answer_is_not_this_questions_answer(tmp_path):
    out, _ = choice(tmp_path, "sleep 1", [ask(3, "answered", "continue")], waited=3)     # רק הישנה ברשימה: אין תשובה

    assert out.split() == ["cancel", "rc=0"], out


@shell
def test_the_floor_is_taken_before_the_hello_that_asks(tmp_path):
    """השרת פתח את השאלה (7) כבר בפעימה הראשונה, לפני שלולאת המסך התחילה: היא עדיין השאלה הזו, לא "ישנה"."""
    run, gui, _ = setup(tmp_path, [ask(3, "answered", "cancel")])
    new = json.dumps([ask(3, "answered", "cancel"), ask(7, "answered", "continue")])
    out = sh(prelude(run, gui, 6) + f"attended() {{ shift; printf '%s' '{new}' > \"$RUN_DIR/asks.json\"; \"$@\"; }}; sleep 30 & _gui_pid=$!; "
             "shrink_ask_channel sda \"$RUN_DIR/plan\" q; echo \"rc=$?\"; kill $_gui_pid 2>/dev/null; wait", timeout=60)

    assert out.stdout.split() == ["continue", "rc=0"], out.stdout + out.stderr


@shell
def test_the_answer_at_the_screen_is_reported_to_the_server(tmp_path):
    new = json.dumps([ask(3, "answered", "cancel"), ask(7, "open")])
    out, run = choice(
        tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"; N=$(IFS='|' read -r n _ < \"$GUI_DIR/shrink-request\"; echo \"$n\"); "
                  "printf '%s|plain\\n' \"$N\" > \"$GUI_DIR/shrink-decision\"", [ask(3, "answered", "cancel")])

    assert out.split() == ["plain", "rc=0"], out
    assert (run / "posted").read_text().strip() == "POST 7 plain"


@shell
def test_no_answer_anywhere_cancels_the_capture(tmp_path):
    out, _ = choice(tmp_path, "sleep 1", [], waited=2)

    assert out.split() == ["cancel", "rc=0"], out


@shell
def test_a_direct_send_asks_on_the_screen_alone(tmp_path):
    """שידור ישיר שואל באותן מילים אחרות: אין הודעה לשרת, וגם תשובה "חדשה" בערוץ אינה נקראת."""
    run, gui, _ = setup(tmp_path, [])
    new = json.dumps([ask(7, "answered", "continue")])
    out = sh(prelude(run, gui, 2) + "CAPTURE_SINK=discard; attended() { printf 'PROMPT=%s\\n' \"$1\"; shift; \"$@\"; }; sleep 30 & _gui_pid=$!; "
             f"( sleep 0.5; printf '%s' '{new}' > \"$RUN_DIR/asks.json\" ) & "
             'shrink_ask_channel sda "$RUN_DIR/plan" "direct q"; echo "rc=$?"; kill $_gui_pid 2>/dev/null; wait', timeout=60)

    assert "PROMPT=direct q" in out.stdout and "SHRINKASK" not in out.stdout, out.stdout
    assert out.stdout.split()[-2:] == ["cancel", "rc=0"], out.stdout
