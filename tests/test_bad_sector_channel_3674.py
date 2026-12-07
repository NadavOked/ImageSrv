"""#3674 (L3, מוקאפ מאושר 20/11 מסכים 4 ו-6): סקטור פגום בשיכפול מקומי בערוץ האחיד -- צד הסוכן.

הסוכן אינו מחליט: הוא שואל במסך כמו קודם (``gui_ask_choice badsect``), אומר לשרת שהוא שואל (``attended`` עם ``BADSECTOR:``), ומבצע
גם תשובה שהגיעה מהקונסולה ב-``asks`` של ה-hello. תשובה במסך נשלחת לשרת, כדי שהקונסולה תראה שנענתה. הבדיקות מריצות את bash האמיתי של הסוכן.

מה נבדק: מציאת שאלה לפי נקודה **מעל רצפה** (שאלה ישנה שנענתה אינה התשובה לשאלה החדשה); רק "נענתה" ורק אפשרות שהקורא מכיר (פקיעה וביטול הם
"אין תשובה": ממשיכים כמו קודם); הלולאה של המסך מחזירה את תשובת הקונסולה; תשובה במסך מדווחת; ההודעה ל-hello היא מה שהשרת מפרק.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from native import requires_native

from test_agent import AGENT, BASH, posix, sh

#: הסוכן קורא את תשובת השרת ב-jq: בלעדיו (ווינדוס) הבדיקות מדולגות בשם, ורצות במעבדה / ב-WSL.
pytestmark = requires_native(("bash", BASH), ("jq", shutil.which("jq")), why="the agent reads the server's answer with jq")


def ask(id_: int, state: str, effective: str | None = None, point: str = "LC-BADSECT") -> dict:
    return {"id": id_, "point": point, "state": state, "effective": effective}


def run(tmp_path: Path, asks: list[dict], script: str, extra: str = "") -> str:
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    (run_dir / "asks.json").write_text(json.dumps(asks), encoding="utf-8", newline="\n")
    return sh(f'export RUN_DIR={posix(run_dir)!r} LOG_FILE={posix(tmp_path / "log")!r}; '
              f'. {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/core/ask.sh; {extra or ":"}; {script}')


def test_ask_find_takes_the_newest_question_of_the_point_above_the_floor(tmp_path):
    asks = [ask(3, "answered", "stop"), ask(5, "open", point="A38"), ask(7, "open")]

    out = run(tmp_path, asks, 'echo "new=$(ask_find LC-BADSECT 0)"; echo "above3=$(ask_find LC-BADSECT 3)"; echo "above7=[$(ask_find LC-BADSECT 7)]"')

    assert out.split() == ["new=7", "above3=7", "above7=[]"]


def test_only_an_answer_of_a_person_to_a_new_question_is_a_decision(tmp_path):
    asks = [ask(3, "answered", "stop"), ask(7, "answered", "continue")]

    out = run(tmp_path, asks, 'echo "new=$(ask_decided LC-BADSECT "continue stop" 3)"; ask_decided LC-BADSECT "continue stop" 7; echo "none=$?"')

    assert out.split() == ["new=continue", "none=1"]      # 3 was an older question: not this one's answer


def test_an_expired_or_cancelled_question_is_no_answer_and_so_is_an_option_the_caller_does_not_know(tmp_path):
    for state in ("expired", "cancelled", "open"):
        out = run(tmp_path, [ask(7, state, "continue")], 'ask_decided LC-BADSECT "continue stop" 0; echo "rc=$?"')
        assert out.split() == ["rc=1"], (state, out)
    out = run(tmp_path, [ask(7, "answered", "teleport")], 'ask_decided LC-BADSECT "continue stop" 0; echo "rc=$?"')
    assert out.split() == ["rc=1"], out


def test_the_screens_answer_is_reported_for_the_new_question_only(tmp_path):
    asks = [ask(3, "answered", "stop"), ask(7, "open")]

    out = run(tmp_path, asks, 'ask_report LC-BADSECT continue 3; ask_report LC-BADSECT stop 7; echo done',
              extra='ask_answer() { echo "POST $1 $2"; }')

    assert out.split("\n")[:2] == ["POST 7 continue", "done"]


def test_the_message_of_the_question_is_what_the_server_parses(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    out = sh(f'export RUN_DIR={posix(run_dir)!r} LOG_FILE={posix(tmp_path / "log")!r} LC={posix(tmp_path / "lc")!r}; mkdir -p "$LC/run"; '
             f'. {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/localclone/lcraw.sh; . {posix(AGENT)}/lib/localclone/lclane.sh; '
             'disk_port() { echo 3; }; '
             'attended() { echo "PROMPT=$1"; shift; "$@"; }; gui_ask_choice() { echo continue; }; '
             'lc_rescue_ask sdc 4 NTFS')

    assert out.splitlines()[0] == ("PROMPT=BADSECTOR: 3|4|60|NTFS -- bad sectors on the source: continue copying what reads, or stop")
    assert out.splitlines()[1] == "continue"
    from server.brain import badsectask
    assert badsectask.parse(out.splitlines()[0].removeprefix("PROMPT=")) == {"port": 3, "idx": 4, "secs": 60, "fs": "NTFS"}


def _ask_loop(tmp_path: Path, background: str, asks: list[dict] | None = None) -> tuple[str, Path]:
    """``gui_ask_choice badsect`` על הקוד האמיתי; ``background`` רץ אחרי שהשאלה על המסך (``ask-request``)."""
    gui = tmp_path / "gui"
    gui.mkdir(parents=True, exist_ok=True)
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    (tmp_path / "rows").write_text("3|4|2000000000\n", newline="\n")
    (run_dir / "asks.json").write_text(json.dumps(asks or [ask(3, "answered", "stop")]), encoding="utf-8", newline="\n")
    out = sh(f"export GUI_DIR={posix(gui)!r} RUN_DIR={posix(run_dir)!r} LOG_FILE={posix(tmp_path / 'log')!r} ASK_FLOOR=3; "   # #4852: התקרה נלקחת לפני ה-hello ששואל (drawergate.sh), לא אחרי הצגת השאלה
             f". {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/core/ask.sh; . {posix(AGENT)}/lib/gui/askgui.sh; "
             "attended_power_check() { :; }; ask_answer() { echo \"POST $1 $2\" >> \"$RUN_DIR/posted\"; }; "
             "sleep 20 & _gui_pid=$!; "
             f"( for _ in $(seq 1 100); do [ -s \"$GUI_DIR/ask-request\" ] && break; sleep 0.1; done; {background} ) & "
             f"gui_ask_choice badsect sdc {posix(tmp_path / 'rows')!r} 8; echo \"rc=$?\"; kill $_gui_pid 2>/dev/null; wait", )
    return out, run_dir


def test_the_screens_loop_carries_out_the_consoles_answer(tmp_path):
    new = json.dumps([ask(3, "answered", "stop"), ask(7, "answered", "stop")])
    out, run_dir = _ask_loop(tmp_path, f"printf '%s' '{new}' > \"$RUN_DIR/asks.json\"")

    assert out.split() == ["stop", "rc=0"], out
    assert not (run_dir / "posted").exists(), "תשובה של הקונסולה אינה נשלחת בחזרה"


def test_an_old_answer_in_the_list_is_not_the_answer_to_this_question(tmp_path):
    out, _ = _ask_loop(tmp_path, "sleep 1")        # רק השאלה הישנה (3, נענתה) ברשימה: אין תשובה, והלולאה מגיעה לתקרה

    assert out.split() == ["rc=1"], out


def test_the_answer_at_the_screen_is_reported_to_the_server(tmp_path):
    """#4852: השאלה (7) כבר פתוחה כשהלולאה מתחילה -- התקרה (3) היא מה שמבדיל אותה מהישנה, ולא מי הקדים את מי."""
    out, run_dir = _ask_loop(
        tmp_path, "N=$(IFS='|' read -r n _ < \"$GUI_DIR/ask-request\"; echo \"$n\"); "
                  "printf '%s|continue\\n' \"$N\" > \"$GUI_DIR/ask-decision\"", [ask(3, "answered", "stop"), ask(7, "open")])

    assert out.split() == ["continue", "rc=0"], out
    assert (run_dir / "posted").read_text().strip() == "POST 7 continue"
