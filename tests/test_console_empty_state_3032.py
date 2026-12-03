"""#3032 (נדב, 12/11): מצב ריק -- שתי צורות בלבד, ולכן מקום אחד שמצייר אותן.

הכרעת נדב: כשיש פעולה (אין עדיין אימג'ים -> "קלוט אימג'") אייקון, משפט וכפתור; כשאין (אין התראות) שורה אפורה ושקטה.
ה-audit של 12/11 מנה **ארבע** צורות למצב ריק בקונסולה. לפני ששתי הצורות נקבעות, צריך שכל מצב ריק יעבור דרך
`UI.empty` (console.js) -- אחרת כל שינוי צורה הוא גם ציד של עותקים בקבצים אחרים.

הפרוסה הזו (בלי שינוי חזותי: אותו `<div class="empty">`, אותו טקסט): חמישה עותקים גולמיים של
`<div class="empty">טקסט</div>` עברו ל-`UI.empty`, והטסט נכשל על עותק גולמי נוסף. **לא** נכלל: הצורות עם אייקון
(`<span class="eic">`), הצורות עם סגנון בשורה (`storage.js`), ושינוי הצורה עצמה -- מחכים לצילום.
"""

from __future__ import annotations

import re
from pathlib import Path

from console_src import STATIC, console_js

#: `<div class="empty">` בלי class נוסף, בלי style ובלי אייקון מיד אחריו: העותק הגולמי של הצורה הבסיסית.
RAW = re.compile(r'<div class="empty">(?!<span class="eic">)')

#: ב-console.js שני מקומות שמורשים לכתוב אותו: `UI.empty` עצמה, ו-`UI.datagrid` שמציירת את הריק של הטבלה שלה.
ALLOWED = {"console.js": 2}


def _raw_counts() -> dict[str, int]:
    out = {}
    for path in sorted(Path(STATIC).glob("*.js")):
        n = len(RAW.findall(path.read_text(encoding="utf-8")))
        if n:
            out[path.name] = n
    return out


def test_no_console_file_draws_the_basic_empty_state_by_hand():
    assert _raw_counts() == ALLOWED


def _ui_empty_source() -> str:
    text = console_js()
    start = text.index("  empty(text, action")
    return text[start:text.index("\n", start)]


def test_ui_empty_draws_the_text_and_the_action_in_the_two_shapes_of_mockup_17():
    # The slice above kept the old markup; the shape change it waited for landed in the second slice (test_console_empty_two_shapes_3032.py):
    # with an action the text and the button sit in `.empty.act` (the action in its own `.ea` div, after the text); without one it is the plain row.
    src = _ui_empty_source()
    assert '<div class="empty">' in src
    assert '<div class="ea">${action}</div>' in src


def test_the_five_sites_that_were_hand_written_call_ui_empty():
    consoles = console_js()
    mail = (STATIC / "email_alerts.js").read_text(encoding="utf-8")
    assert 'UI.empty("אין תחנות מצורפות")' in consoles
    assert 'UI.empty("אין התראות")' in consoles
    assert 'UI.empty("עוד לא נשלח מייל.")' in mail
    assert re.search(r'UI\.empty\("אין כללים\. לא יישלח שום מייל\.", emBtn\("כלל חדש…"', mail)
    assert re.search(r'UI\.empty\("אין נמענים\.", emBtn\("נמען חדש…"', mail)
