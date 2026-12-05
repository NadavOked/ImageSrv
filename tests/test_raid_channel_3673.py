"""#3673 (A11, מוקאפ מאושר 20/11 מסך 2): מידע RAID ישן על מגירה בערוץ האחיד -- צד הסוכן.

הסוכן אינו מחליט: הוא שואל במסך כמו קודם (``gui_ask_choice raid``), אומר לשרת שהוא שואל (``attended`` עם ``RAIDMETA:``), ומבצע
גם תשובה שהגיעה מהקונסולה ב-``asks`` של ה-hello. תשובה במסך נשלחת לשרת, כדי שהקונסולה תראה שנענתה. הבדיקות מריצות את bash האמיתי.

מה נבדק: ההודעה ל-hello היא מה שהשרת מפרק; הרצפה נלקחת **לפני** ה-hello ששואל (שאלה שהשרת פתח מיד אינה "ישנה"); הלולאה של המסך מחזירה
את תשובת הקונסולה ל-``drawer_raid_gate`` (מגירה שנענתה "wipe" בקונסולה נכתבת, "skip" -- לא); תשובה במסך מדווחת; בלי תשובה לא נכתב דבר.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from native import requires_native
from test_cloner_gui import BASH, posix, sh
from test_capture_gates import _with_isw_anchor
from test_raid_drawer_1808 import ANSWER, LIBS, box
from agentlib import flat_lib

#: הסוכן קורא את תשובת השרת ב-jq: בלעדיו (ווינדוס) הבדיקות מדולגות בשם, ורצות במעבדה / ב-WSL.
pytestmark = requires_native(("bash", BASH), ("jq", shutil.which("jq")), why="the agent reads the server's answer with jq")

POINT = "RAID-META"


def ask(id_: int, state: str, effective: str | None = None, point: str = POINT) -> dict:
    return {"id": id_, "point": point, "state": state, "effective": effective}


def gate(tmp_path: Path, background: str, asks: list[dict], images=None, stubs: str = "", waiting: str = "WAIT_SMART_GUI_S=4"):
    """``drawer_raid_gate`` על הקוד האמיתי; ``background`` רץ אחרי שהשאלה על המסך (``ask-request``)."""
    pre, run = box(tmp_path, images or {"sda": _with_isw_anchor(), "sdb": bytes(16384)})
    (run / "asks.json").write_text(json.dumps(asks), encoding="utf-8", newline="\n")
    pre += (f". {posix(flat_lib())}/ask.sh; "
            "attended() { printf '%s\\n' \"$1\" >> \"$RUN_DIR/prompts\"; shift; \"$@\"; }; "
            "ask_answer() { echo \"POST $1 $2\" >> \"$RUN_DIR/posted\"; }; " + stubs)
    out = sh(pre + "sleep 30 & _gui_pid=$!; "
             f"( for _ in $(seq 1 100); do [ -s \"$GUI_DIR/ask-request\" ] && break; sleep 0.1; done; {background} ) & "
             f'{waiting} drawer_raid_gate sda sdb > "$RUN_DIR/out"; echo "rc=$?"; kill $_gui_pid 2>/dev/null; wait', timeout=60)
    return out, run


def test_the_message_to_the_server_is_what_the_server_parses(tmp_path):
    out, run = gate(tmp_path, ANSWER + "printf '%s|skip\\n' \"$N\" > \"$GUI_DIR/ask-decision\"", [])

    first = (run / "prompts").read_text(encoding="utf-8").splitlines()[0]
    assert first.startswith("RAIDMETA: 1|isw_raid_member|4 -- "), (first, out.stdout + out.stderr)
    from server.brain import raidask
    assert raidask.parse(first) == {"port": 1, "type": "isw_raid_member", "secs": 60}      # 4 שניות מרוסנות לתקרת המינימום של הערוץ


def test_the_console_answering_wipe_writes_the_drawer(tmp_path):
    new = json.dumps([ask(3, "answered", "skip"), ask(7, "answered", "wipe")])
    out, run = gate(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"", [ask(3, "answered", "skip")])

    assert (run / "out").read_text().split() == ["sda", "sdb"], out.stdout + out.stderr
    assert (run / "targets/sda/raid_wipe").read_text().strip() == "isw_raid_member"
    assert not (run / "posted").exists(), "תשובה של הקונסולה אינה נשלחת בחזרה"


def test_the_console_answering_skip_leaves_the_drawer_unwritten(tmp_path):
    new = json.dumps([ask(3, "answered", "wipe"), ask(7, "answered", "skip")])
    out, run = gate(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"", [ask(3, "answered", "wipe")])

    assert (run / "out").read_text().split() == ["sdb"], out.stdout + out.stderr
    assert (run / "targets/sda/state").read_text().strip() == "skipped" and not (run / "targets/sda/raid_wipe").exists()


def test_an_old_answered_wipe_in_the_list_is_not_the_answer_to_this_question(tmp_path):
    """הבקרה של הרצפה: שאלה ישנה שנענתה "wipe" (מגירה קודמת, סבב קודם) אינה אישור לכתוב את המגירה הזו."""
    out, run = gate(tmp_path, "sleep 1", [ask(3, "answered", "wipe")])

    assert (run / "out").read_text().split() == ["sdb"], out.stdout + out.stderr
    assert not (run / "targets/sda/raid_wipe").exists()


def test_an_expired_question_is_no_approval(tmp_path):
    new = json.dumps([ask(3, "answered", "wipe"), ask(7, "expired", "skip")])
    out, run = gate(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"", [ask(3, "answered", "wipe")])

    assert (run / "out").read_text().split() == ["sdb"], out.stdout + out.stderr
    assert not (run / "targets/sda/raid_wipe").exists()


def test_the_floor_is_taken_before_the_hello_that_asks(tmp_path):
    """השרת פתח את השאלה (7) כבר בפעימה הראשונה, לפני שלולאת המסך התחילה: היא עדיין השאלה הזו, לא "ישנה"."""
    new = json.dumps([ask(3, "answered", "skip"), ask(7, "answered", "wipe")])
    stubs = (f"attended() {{ printf '%s\\n' \"$1\" >> \"$RUN_DIR/prompts\"; shift; printf '%s' '{new}' > \"$RUN_DIR/asks.json\"; \"$@\"; }}; ")
    out, run = gate(tmp_path, "sleep 1", [ask(3, "answered", "skip")], stubs=stubs)

    assert (run / "out").read_text().split() == ["sda", "sdb"], out.stdout + out.stderr
    assert (run / "targets/sda/raid_wipe").read_text().strip() == "isw_raid_member"


def test_the_answer_at_the_screen_is_reported_to_the_server(tmp_path):
    new = json.dumps([ask(3, "answered", "skip"), ask(7, "open")])
    out, run = gate(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"; " + ANSWER + "printf '%s|skip\\n' \"$N\" > \"$GUI_DIR/ask-decision\"",
                    [ask(3, "answered", "skip")])

    assert (run / "out").read_text().split() == ["sdb"], out.stdout + out.stderr
    assert (run / "posted").read_text().strip() == "POST 7 skip"


def test_no_answer_anywhere_is_not_an_approval(tmp_path):
    out, run = gate(tmp_path, "sleep 1", [], waiting="WAIT_SMART_GUI_S=2")

    assert (run / "out").read_text().split() == ["sdb"], out.stdout + out.stderr
    assert (run / "targets/sda/state").read_text().strip() == "skipped" and not (run / "targets/sda/raid_wipe").exists()


def test_a_dialog_with_no_channel_asks_only_at_the_screen(tmp_path):
    """לשאלות שאין להן נקודה בערוץ (כאן ``capture-end``) המסך עונה לבדו (אין להן שורה ב-``gui_ask_point``)."""
    out = sh(f". {posix(flat_lib())}/askgui.sh; echo \"raid=$(gui_ask_point raid) share=$(gui_ask_point share) end=[$(gui_ask_point capture-end)] badsect=$(gui_ask_point badsect)\"")

    assert out.stdout.split() == ["raid=RAID-META", "share=DR-SHARE", "end=[]", "badsect=LC-BADSECT"], out.stdout + out.stderr


def test_the_libs_this_test_loads_are_the_ones_of_the_drawer_test():
    assert "askgui" in LIBS and "drawergate" in LIBS
