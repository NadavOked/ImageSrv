"""#3673 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3673`` מסך 3): חלוקת המקום בין המחיצות (A11) בערוץ האחיד -- שרת וסוכן.

**השרת** (דרך hello וה-API, כדי שבבקרה השלילית הטסטים יגיעו להתנהגות ויכשלו עליה):

1. hello עם ``prompt = SHAREPLAN: ... -- ...`` פותח שאלה אחת: "לדלג על הדיסק" ברירת המחדל, "לכתוב עם החלוקה הזו" **אינה הרסנית** (הכפתור כחול,
   מוקאפ מאושר), התקרה מה שהסוכן ממתין, ומנהל **וגם המכונה** רשאים לענות; טבלת "מה ייכתב" וגודל הדיסק מהמלאי.
2. הודעה שנקטעה (בלי " -- "), שורה שלא גדלה, או יותר מדי שורות: אינה שאלה -- המסך שואל לבדו.
3. תשובה מהקונסולה מגיעה למכונה כ-"answered split"; תשובה מהמכונה סוגרת אותה בקונסולה; פקיעה = ברירת המחדל "לדלג", לא תשובה.
4. כמה דיסקים באותה שאלה = עמודת "מגירה", ושורות מעבר ל-5 נאמרות ב-"ועוד N מחיצות".

**הסוכן** (bash אמיתי): ההודעה היא מה שהשרת מפרק; תשובת הקונסולה "split" כותבת את הדיסק ו-"skip" לא; שאלה ישנה שנענתה אינה אישור; תשובה במסך
מדווחת; בלי תשובה לא נכתב דבר.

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

POINT = "DR-SHARE"
#: מחיצה 2: 84 -> 225 GiB-ish; 3: 120 -> 298 (ב-MiB, כמו שהסוכן שולח)
ROWS = "3:2:86016:230400,3:3:122880:305152"
PROMPT = f"SHAREPLAN: 1800|{ROWS} -- Disk 3: חלוקת המקום בין המחיצות ממתינה לאישור"
DISKS = [{"dev": "sdc", "port": 3, "model": "WDC WD5000AAKX", "size_bytes": 512110190592, "serial": "S3", "removable": False,
          "scheme": "gpt", "has_data": True},
         {"dev": "sdb", "port": 2, "model": "ST1000DM010", "size_bytes": 1000204886016, "serial": "S2", "removable": False,
          "scheme": "gpt", "has_data": True}]


def hello(client, mac=CLONER1, prompt: str | None = PROMPT) -> dict:
    body = hello_body(mac)
    body["joining"] = False
    body["disks"] = DISKS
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
    assert len(got) == 1, f"חלוקת מקום, ואין שאלה בערוץ: {channel(room_server)}"
    return got[0]


def mine(answer: dict) -> list[dict]:
    return [a for a in (answer.get("asks") or []) if a["point"] == POINT]


def test_the_question_is_the_approved_one_and_nothing_in_it_is_destructive(room_server):
    got = asked(room_server)

    assert got["title_he"] == "חלוקת המקום בין המחיצות בדיסק החדש"
    assert [o["id"] for o in got["options"]] == ["skip", "split"]
    assert got["safe_default"] == "skip" and got["safe_default_he"] == "לדלג על הדיסק"
    assert [o["label_he"] for o in got["options"]] == ["לדלג על הדיסק", "לכתוב עם החלוקה הזו"]
    assert not any(o["destructive"] for o in got["options"]), "הכפתור כחול: הדיסק ייכתב בכל מקרה אם יאושר"
    assert got["ttl_s"] == 1800 and got["who"] == ["admin", "machine"] and got["entity"] == {"kind": "machine", "key": CLONER1}
    assert "מגירה 3" in got["detail_he"] and "יינתן למחיצה האחרונה" in got["detail_he"]


def test_the_table_says_what_will_be_written_and_the_disk_size(room_server):
    rows = asked(room_server)["rows"]

    assert rows["title_he"] == "מה ייכתב" and rows["cols"] == ["מחיצה", "עכשיו (באימג')", "אחרי"]
    first, second = rows["rows"]
    assert [c["text"] for c in first] == ["2", "90 GB", "242 GB"] and first[2]["arrow"] is True
    assert [c["text"] for c in second] == ["3", "129 GB", "320 GB"]
    assert rows["more_he"] == "המחיצות הקודמות נשארות כפי שהן. הדיסק: 512 GB"


def test_several_drawers_in_one_question_get_a_drawer_column(room_server):
    got = asked(room_server, "SHAREPLAN: 1800|2:2:86016:230400,3:2:86016:230400 -- x")

    assert got["rows"]["cols"] == ["מגירה", "מחיצה", "עכשיו (באימג')", "אחרי"]
    assert [r[0]["text"] for r in got["rows"]["rows"]] == ["2", "3"]
    assert got["title_he"] == "חלוקת המקום בין המחיצות בדיסקים החדשים" and "מגירות 2, 3" in got["detail_he"]
    assert [o["label_he"] for o in got["options"]][0] == "לדלג על הדיסקים" and "הדיסק:" not in got["rows"]["more_he"]


def test_more_rows_than_the_table_holds_are_said_not_dropped(room_server):
    many = ",".join(f"3:{i}:1000:2000" for i in range(2, 9))      # 7 שורות
    got = asked(room_server, f"SHAREPLAN: 1800|{many} -- x")

    assert len(got["rows"]["rows"]) == 5 and "ועוד 2 מחיצות" in got["rows"]["more_he"]


@pytest.mark.parametrize("bad", [
    f"SHAREPLAN: 1800|{ROWS}",                                             # נקטעה: בלי " -- "
    "SHAREPLAN: 1800|3:2:86016:230400,3:3:1228 -- x",                      # שורה לא שלמה
    "SHAREPLAN: 1800|3:2:230400:86016 -- x",                                # לא גדלה
    "SHAREPLAN: 1800|3:0:1000:2000 -- x",                                   # מחיצה 0
    "SHAREPLAN: 1800|" + ",".join(["3:2:1000:2000"] * 9) + " -- x",        # יותר מדי שורות
    "SHAREPLAN: x|3:2:1000:2000 -- x", "SHAREPLAN: 1800| -- x", "חלוקת המקום ממתינה לאישור"])
def test_a_message_in_a_shape_we_do_not_know_is_not_a_question(room_server, bad):
    hello(room_server["anon"], prompt=bad)
    assert open_asks(room_server) == []


def test_the_question_reaches_the_machine_and_the_consoles_answer_is_split(room_server):
    got = asked(room_server)
    assert mine(hello(room_server["anon"]))[0]["state"] == "open"

    done = room_server["admin"].post(f"/api/console/brain/asks/{got['id']}/answer", json={"option": "split"})
    assert done.status_code == 200, done.text
    seen = mine(hello(room_server["anon"]))[0]
    assert seen["state"] == "answered" and seen["effective"] == "split" and seen["by_user"] is True


def test_the_answer_at_the_machine_screen_closes_the_question_in_the_console(room_server):
    got = asked(room_server)

    posted = room_server["anon"].post("/api/v1/agent/ask-answer", json={"mac": CLONER1, "ask_id": got["id"], "option": "split"})
    assert posted.status_code == 200, posted.text
    closed = next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])
    assert closed["state"] == "answered" and closed["answer"] == "split" and closed["answered_role"] == "machine"


def test_a_repeated_hello_is_one_question_a_different_plan_is_a_new_one(room_server):
    first = asked(room_server)
    hello(room_server["anon"])
    assert len(open_asks(room_server)) == 1

    hello(room_server["anon"], prompt="SHAREPLAN: 1800|3:2:86016:240000 -- x")
    now = open_asks(room_server)
    assert len(now) == 1 and now[0]["id"] != first["id"]
    assert next(a for a in channel(room_server)["recent"] if a["id"] == first["id"])["state"] == "cancelled"


def test_without_an_answer_the_question_expires_and_the_default_is_skip(room_server):
    ctx = room_server["ctx"]
    got = asked(room_server)
    later = datetime.now(timezone.utc) + timedelta(seconds=got["ttl_s"] + 5)

    from server.brain import ask
    assert ask.expire_due(ctx.conn, later) == 1
    seen = ask.for_machine(ctx.conn, CLONER1, later)[0]
    assert seen["state"] == "expired" and seen["effective"] == "skip" and seen["by_user"] is False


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
from test_raid_drawer_1808 import LIBS, box                                  # noqa: E402
from agentlib import flat_lib                                                # noqa: E402

shell = pytest.mark.skipif(BASH is None or shutil.which("jq") is None, reason="bash and jq are required")
GIB = 1 << 30
ANSWER = """
for _ in $(seq 1 100); do [ -s "$GUI_DIR/ask-request" ] && break; sleep 0.1; done
N=$(IFS='|' read -r n _ < "$GUI_DIR/ask-request"; echo "$n")
"""


def ask(id_: int, state: str, effective: str | None = None) -> dict:
    return {"id": id_, "point": POINT, "state": state, "effective": effective}


def gate(tmp_path: Path, background: str, asks: list[dict], stubs: str = ""):
    """``drawer_share_gate`` על הקוד האמיתי (``share_plan`` מוחלף: שורות החלוקה ידועות); ``background`` רץ אחרי שהשאלה על המסך."""
    pre, run = box(tmp_path, {"sda": bytes(16384), "sdb": bytes(16384)})
    (run / "asks.json").write_text(json.dumps(asks), encoding="utf-8", newline="\n")
    (run / "manifest.json").write_text("{}", encoding="utf-8")
    pre += (f". {posix(flat_lib())}/ask.sh; "
            "attended() { printf '%s\\n' \"$1\" >> \"$RUN_DIR/prompts\"; shift; \"$@\"; }; "
            "ask_answer() { echo \"POST $1 $2\" >> \"$RUN_DIR/posted\"; }; "
            f"share_plan() {{ [ \"$1\" = sda ] && printf '2|{20 * GIB}|{60 * GIB}\\n3|{30 * GIB}|{90 * GIB}\\n'; return 0; }}; " + stubs)
    out = sh(pre + "sleep 30 & _gui_pid=$!; "
             f"( for _ in $(seq 1 100); do [ -s \"$GUI_DIR/ask-request\" ] && break; sleep 0.1; done; {background} ) & "
             'WAIT_SMART_GUI_S=4 drawer_share_gate "$RUN_DIR/manifest.json" sda sdb > "$RUN_DIR/out"; echo "rc=$?"; kill $_gui_pid 2>/dev/null; wait',
             timeout=60)
    return out, run


@shell
def test_the_message_to_the_server_is_what_the_server_parses(tmp_path):
    out, run = gate(tmp_path, ANSWER + "printf '%s|skip\\n' \"$N\" > \"$GUI_DIR/ask-decision\"", [])

    first = (run / "prompts").read_text(encoding="utf-8").splitlines()[0]
    assert first.startswith("SHAREPLAN: 4|1:2:20480:61440,1:3:30720:92160 -- "), (first, out.stdout + out.stderr)
    from server.brain import shareask
    assert shareask.parse(first)["rows"] == [(1, 2, 20480 * 1048576, 61440 * 1048576), (1, 3, 30720 * 1048576, 92160 * 1048576)]


@shell
def test_the_console_answering_split_writes_the_drawer(tmp_path):
    new = json.dumps([ask(3, "answered", "skip"), ask(7, "answered", "split")])
    out, run = gate(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"", [ask(3, "answered", "skip")])

    assert (run / "out").read_text().split() == ["sdb", "sda"], out.stdout + out.stderr
    assert (run / "targets/sda/share.ok").exists() and not (run / "posted").exists()


@shell
def test_the_console_answering_skip_and_an_old_split_answer_write_nothing(tmp_path):
    new = json.dumps([ask(3, "answered", "split"), ask(7, "answered", "skip")])
    out, run = gate(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"", [ask(3, "answered", "split")])
    assert (run / "out").read_text().split() == ["sdb"], out.stdout + out.stderr
    assert not (run / "targets/sda/share.ok").exists()

    out, run = gate(tmp_path / "old", "sleep 1", [ask(3, "answered", "split")])         # רק הישנה ברשימה: אין תשובה
    assert (run / "out").read_text().split() == ["sdb"], out.stdout + out.stderr
    assert not (run / "targets/sda/share.ok").exists()


@shell
def test_the_answer_at_the_screen_is_reported_to_the_server(tmp_path):
    new = json.dumps([ask(3, "answered", "skip"), ask(7, "open")])
    out, run = gate(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"; " + ANSWER + "printf '%s|split\\n' \"$N\" > \"$GUI_DIR/ask-decision\"",
                    [ask(3, "answered", "skip")])

    assert (run / "targets/sda/share.ok").exists(), out.stdout + out.stderr
    assert (run / "posted").read_text().strip() == "POST 7 split"


@shell
def test_no_answer_anywhere_writes_nothing(tmp_path):
    out, run = gate(tmp_path, "sleep 1", [])

    assert (run / "out").read_text().split() == ["sdb"], out.stdout + out.stderr
    assert not (run / "targets/sda/share.ok").exists()


# --- שתי השאלות על אותה חלוקה: של השרת (#2976, נקודה SHARE) ושל המוח (#3673, DR-SHARE). תשובה מכל מקום סוגרת את השאר ----------

SERVER_Q, BRAIN_Q = 9, 7


def q(id_: int, point: str, state: str, effective: str | None) -> dict:
    # state "open" נושא את התשובה רק כשמצב אחר ("answered:split" = נענתה split)
    if ":" in state:
        state, effective = state.split(":")
    return {"id": id_, "point": point, "state": state, "effective": effective}


# בתחילת השאלה רק שאלת השרת פתוחה (נפתחה ב-ask_open_share); שאלת המוח נפתחת ב-hello שאחריו, ולכן מעל הרצפה
OPEN_BOTH = [ask(3, "answered", "skip"), q(SERVER_Q, "SHARE", "open", None)]
WITH_BRAIN = [ask(3, "answered", "skip"), q(BRAIN_Q, POINT, "open", None), q(SERVER_Q, "SHARE", "open", None)]


def two_questions(tmp_path: Path, background: str, asks: list[dict], rc: int = 0):
    """``gate`` כשהשרת פתח את שאלתו (``ask_open_share`` מחזיר 9, ו-``ask_answer`` מחזיר ``rc``)."""
    return gate(tmp_path, background, asks,
                f"ask_open_share() {{ echo {SERVER_Q}; }}; ask_answer() {{ echo \"POST $1 $2\" >> \"$RUN_DIR/posted\"; return {rc}; }}; ")


def written(run: Path) -> list[str]:
    return (run / "out").read_text().split()


@shell
def test_an_answer_to_the_servers_question_closes_the_brains_too(tmp_path):
    new = json.dumps([ask(3, "answered", "skip"), q(BRAIN_Q, POINT, "open", None), q(SERVER_Q, "SHARE", "answered:split", None)])
    out, run = two_questions(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"", OPEN_BOTH)

    assert written(run) == ["sdb", "sda"] and (run / "targets/sda/share.ok").exists(), out.stdout + out.stderr
    assert (run / "posted").read_text().strip() == f"POST {BRAIN_Q} split"


@shell
def test_an_answer_to_the_brains_question_closes_the_servers_too(tmp_path):
    new = json.dumps([ask(3, "answered", "skip"), q(BRAIN_Q, POINT, "answered:split", None), q(SERVER_Q, "SHARE", "open", None)])
    out, run = two_questions(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"", OPEN_BOTH)

    assert written(run) == ["sdb", "sda"] and (run / "targets/sda/share.ok").exists(), out.stdout + out.stderr
    assert (run / "posted").read_text().strip() == f"POST {SERVER_Q} split"


@shell
def test_an_answer_at_the_screen_closes_both(tmp_path):
    opened = json.dumps(WITH_BRAIN)
    out, run = two_questions(tmp_path, f"printf '%s' '{opened}' > \"$RUN_DIR/asks.json\"; " + ANSWER + "printf '%s|split\\n' \"$N\" > \"$GUI_DIR/ask-decision\"", OPEN_BOTH)

    assert (run / "targets/sda/share.ok").exists(), out.stdout + out.stderr
    assert (run / "posted").read_text().split("\n")[:2] == [f"POST {SERVER_Q} split", f"POST {BRAIN_Q} split"]


def race(tmp_path: Path, brain_word: str, server_word: str):
    """הקונסולה עונה ב-DR-SHARE ``brain_word``; בין הבדיקה לבין ה-POST לשרת השאלה שלו כבר נסגרה ב-``server_word`` (409)."""
    brain = json.dumps([ask(3, "answered", "skip"), q(BRAIN_Q, POINT, f"answered:{brain_word}", None), q(SERVER_Q, "SHARE", "open", None)])
    closed = json.dumps([ask(3, "answered", "skip"), q(BRAIN_Q, POINT, f"answered:{brain_word}", None),
                         q(SERVER_Q, "SHARE", f"answered:{server_word}", None)])
    stubs = (f"ask_open_share() {{ echo {SERVER_Q}; }}; ask_answer() {{ echo \"POST $1 $2\" >> \"$RUN_DIR/posted\"; "
             f"[ \"$1\" != {SERVER_Q} ] || printf '%s' '{closed}' > \"$RUN_DIR/asks.json\"; return 2; }}; ")
    return gate(tmp_path, f"printf '%s' '{brain}' > \"$RUN_DIR/asks.json\"", OPEN_BOTH, stubs)


@shell
def test_two_different_answers_the_first_one_to_the_server_is_carried_out_and_both_questions_say_it(tmp_path):
    """הכרעת נדב 04/12: זו שאלה אחת. השרת קיבל split ראשון; הקונסולה ענתה skip ב-DR-SHARE אחריו -- נכתב split, ושתי השאלות אומרות split."""
    out, run = race(tmp_path, brain_word="skip", server_word="split")

    assert written(run) == ["sdb", "sda"] and (run / "targets/sda/share.ok").exists(), out.stdout + out.stderr
    assert (run / "posted").read_text().split(chr(10))[:2] == [f"POST {SERVER_Q} skip", f"POST {BRAIN_Q} split"]


@shell
def test_the_servers_skip_first_and_a_later_split_in_the_brain_write_nothing_and_both_say_skip(tmp_path):
    out, run = race(tmp_path, brain_word="split", server_word="skip")

    assert written(run) == ["sdb"] and not (run / "targets/sda/share.ok").exists(), out.stdout + out.stderr
    assert (run / "posted").read_text().split(chr(10))[:2] == [f"POST {SERVER_Q} split", f"POST {BRAIN_Q} skip"]
