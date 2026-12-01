"""#4343 (חלק 3 מתוך 3 של #2862): הגואי הנייטיב אינו מצהיר על תאימות ל-"older server" / "older agent".

הכרעת נדב 11/11: מקלות ישנים לא נתמכים, והגואי רץ תמיד מאותו initramfs של הסוכן והשרת. 28 ההופעות של הביטוי ב-`native-gui/`
נקראו אחת-אחת (הרשימה המלאה בגוף ה-PR):

- **שכבת תאימות אמיתית, הוסרה:** `state.c`, `room_missing=` -- רשומה של חמישה שדות (בלי `local_copy`) נחשבה תקפה "לסוכן ישן".
  הסוכן כותב שישה תמיד (`guistate.sh`), ולכן חמישה הוא רשומה פגומה, ואינה מצוירת. הטסט: `test_room_precheck_native_432_65.py`.
- **שאר 27 ההופעות:** הערות (ו-`README.md`) ליד קוד שקורא רשומה שקצרה מהמלא ומשלים "לא נמדד" / "ריק" / -1 -- זה טיפול בשדה חסר,
  שנשאר (עיקרון 5: "לא נאמר" אינו "תקין"). ההערה כבר לא טוענת שהסיבה היא גרסה.

הטסט נועל את המצב: אין הופעה של הביטוי ב-`native-gui/`, וה-`README` מתעד את `room_missing=` בשישה שדות.

**בקרה שלילית:** `state.c` חוזר לבסיס -- ההערות חוזרות, והרשומה של חמישה שדות מצוירת שוב (הטסט ב-`test_room_precheck_native_432_65.py`).
"""

from __future__ import annotations

import re
from pathlib import Path

GUI = Path(__file__).resolve().parent.parent / "native-gui"
PHRASE = re.compile(r"older (server|agent)", re.IGNORECASE)


def test_the_native_gui_names_no_older_server_or_agent():
    found = {}
    for path in sorted(GUI.rglob("*")):
        if not path.is_file() or path.suffix not in (".c", ".h", ".md", ".sh", ".py", ".mk", ""):
            continue
        try:
            hits = len(PHRASE.findall(path.read_text(encoding="utf-8")))
        except UnicodeDecodeError:
            continue
        if hits:
            found[path.relative_to(GUI).as_posix()] = hits
    assert found == {}


def test_the_readme_documents_room_missing_with_all_six_fields():
    text = (GUI / "README.md").read_text(encoding="utf-8")
    assert "room_missing=<mac>|<name>|<reason>|<can_poweroff 0/1>|<text>|<local_copy 0/1>" in text
