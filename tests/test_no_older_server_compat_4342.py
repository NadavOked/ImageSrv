"""#4342 (חלק 2 מתוך 3 של #2862): הסוכן אינו מצהיר על תאימות ל-"older server" / "older agent".

הכרעת נדב 11/11: מקלות ישנים לא נתמכים, והסוכן מגיע תמיד מאותו שרת (initramfs). עשרים ההופעות של הביטוי ב-`agent/` נקראו אחת-אחת:

- **שכבת תאימות אמיתית, הוסרה:** `peerfill.sh` -- רצפת המהירות של שכן-משכפל (`PF_SPEED_BPS`/`PF_SPEED_S`) הייתה ברירת מחדל
  "לשרת שלא אומר". המוח כותב `speed_kibs`/`speed_s` בכל הוראה (`server/brain/peer.py`), ולכן שדה חסר הוא הוראה פגומה, והיא נדחית
  כמו כל שדה אחר שלה (עיקרון 5). הטסטים: `test_fill_limits_agent_3659.py`, `test_peerfill_b29.py`.
- **באג אמיתי, לא גרסה:** `hello.sh` -- תשובת hello בלי `now`. השרת כותב אותו בכל hello; היעדרו הוא תקלה, ועד עכשיו נבלע בשקט.
  עכשיו נאמר ביומן (`test_clock_from_server_1447.py`).
- **טיפול בשדה חסר שנשאר, בלי ההסבר השגוי:** שאר ההופעות היו הערות ליד קוד שמטפל בתשובת poll בלי השדה, בקובץ שלא נקרא או בתשובה
  שלא נקראה. ההתנהגות נשארה; ההערה כבר לא טוענת שהסיבה היא גרסה.
- **השוואת גרסאות אמיתית:** `usbsync.sh` `_ys_older` -- מקל מ-patch חדש משרת שכתב את הסנכרון. אינה תאימות לאחור.
- **`writecheck.sh`:** ההופעה נשארת כי PR #3182 נוגע בקובץ. כשהוא ימוזג, הרשומה נמחקת מ-`ALLOWED` כאן.

הטסט נועל את המצב: הביטוי מופיע רק במקומות שהוכרעו, ובכל אחד מהם בכמות שנקראה.

**בקרה שלילית:** כל קובץ ייצור שה-PR נגע בו חוזר לבסיס -- ההערות חוזרות, והטסט נופל על הקובץ בשמו.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PHRASE = re.compile(r"older (server|agent)", re.IGNORECASE)

#: קובץ -> כמה הופעות. כל רשומה היא החלטה, עם הסיבה כאן, לא רשימת השתקות.
ALLOWED = {
    "agent/lib/usb/usbsync.sh": 1,        # _ys_older: השוואת גרסאות אמיתית (ההודעה שהמפעיל רואה), ולא תאימות
    "agent/lib/restore/writecheck.sh": 1,  # #4342: PR #3182 נוגע בקובץ; ימחק אחרי המיזוג שלו
}


def found() -> dict[str, int]:
    out: dict[str, int] = {}
    for path in sorted((REPO / "agent").rglob("*")):
        if not path.is_file() or path.suffix in (".tsv", ".png", ".gz"):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        hits = len(PHRASE.findall(text))
        if hits:
            out[path.relative_to(REPO).as_posix()] = hits
    return out


def test_the_agent_names_no_older_server_except_where_it_was_decided():
    assert found() == ALLOWED


def test_the_one_real_version_comparison_says_why():
    text = (REPO / "agent/lib/usb/usbsync.sh").read_text(encoding="utf-8")
    assert re.search(r"#4342: a real version comparison, not a compat layer", text)
    assert "_ys_older" in text
