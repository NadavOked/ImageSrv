"""#2558 (mockup 20, Nadav 01/12): the security / monitoring agents a capture found, as a table on the capture's done card.

The agent says it in one sentence in the task's error field (secagents.sh); the card reads the same grammar as the console.
Real binary, lab only (`--png` + IMAGESRV_GUI_TEXTLOG, as test_native_gui_toolbox_649.py): what the card *says*.
"""
from __future__ import annotations

from test_native_gui_toolbox_649 import GUI_TOOLS, _said

NOTE = ("נמצאו 2 סוכנים שנרשמו באימג' עם זהות מכונה: CrowdStrike Falcon (/Windows/System32/drivers/CrowdStrike); "
        "Tanium (/Program Files (x86)/Tanium). אחרי שיכפול, כל המחשבים יציגו אותה זהות מול שרת הניהול של הסוכן. לא שונה דבר בדיסק.")
STATE = "task=done\ntask_name=Windows 11 Lab 500\ntask_disk=sda\nbytes=1000000\n"


def said(tmp_path, error: str, card: str = "done") -> list[str]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    return _said(tmp_path, card, state=STATE + f"task_error={error}\n")


@GUI_TOOLS
def test_the_done_card_draws_the_agents_as_a_table(tmp_path):
    lines = said(tmp_path, "sda: " + NOTE)
    text = "\n".join(lines)
    assert "נמצאו 2 סוכנים שנרשמו באימג' עם זהות מכונה." in lines, text           # the head, with a full stop, not the list
    assert "סוכן" in lines and "נמצא ב" in lines, text                              # the two columns
    assert "CrowdStrike Falcon" in lines and "Tanium" in lines, text
    assert any(l.strip("\u200e") == "/Windows/System32/drivers/CrowdStrike" for l in lines), text
    assert any(l.strip("\u200e") == "/Program Files (x86)/Tanium" for l in lines), text   # parentheses inside a path stay whole
    assert any(l.startswith("מה עושים: להריץ sysprep") for l in lines), text
    assert any(l.startswith("אחרי שיכפול, כל המחשבים") and l.endswith("לא שונה דבר בדיסק.") for l in lines), text
    assert not any("CrowdStrike Falcon (" in l for l in lines), text                 # the list is not also printed as a sentence
    assert not any("sda:" in l for l in lines), text                                  # the "dev: " prefix is not left as a subtitle


@GUI_TOOLS
def test_the_rest_of_the_error_stays_the_subtitle_beside_the_table(tmp_path):
    lines = said(tmp_path, "מחיצה 3: מוצפן ב-BitLocker · " + NOTE)
    text = "\n".join(lines)
    assert any("מחיצה 3: מוצפן ב-BitLocker" in l and "·" not in l.replace("מחיצה", "") for l in lines), text
    assert "CrowdStrike Falcon" in lines, text


@GUI_TOOLS
def test_an_error_with_no_agents_sentence_is_the_subtitle_as_before(tmp_path):
    for error in ("מחיצה 3: מוצפן ב-BitLocker", "לא הצלחנו לבדוק סוכנים במחיצה 3."):
        lines = said(tmp_path / str(abs(hash(error))), error)
        text = "\n".join(lines)
        assert any(error in l for l in lines), text
        assert "נמצא ב" not in lines and not any(l.startswith("מה עושים") for l in lines), text    # no table on "could not check"


@GUI_TOOLS
def test_one_agent_and_the_builtin_card(tmp_path):
    one = ("נמצא סוכן אחד שנרשם באימג' עם זהות מכונה: ESET (/Program Files/ESET). "
           "אחרי שיכפול, כל המחשבים יציגו אותה זהות מול שרת הניהול של הסוכן. לא שונה דבר בדיסק.")
    lines = said(tmp_path / "one", one)
    assert "נמצא סוכן אחד שנרשם באימג' עם זהות מכונה." in lines and "ESET" in lines, lines
    (tmp_path / "builtin").mkdir()
    built = _said(tmp_path / "builtin", "done-agents")
    assert "Tanium" in built and "CrowdStrike Falcon" in built, built             # the PNG card the screenshots come from


def test_the_two_screens_say_the_same_what_to_do():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    todo = "מה עושים: להריץ sysprep בלי הסוכנים, או להסיר את הרישום ולצלם מחדש. אפשר גם להמשיך, אם הסוכנים אמורים להירשם מחדש בהפעלה הראשונה."
    assert todo in (root / "server/static/capture_detail.js").read_text(encoding="utf-8")
    assert todo in (root / "native-gui/src/agentsnote.c").read_text(encoding="utf-8")
