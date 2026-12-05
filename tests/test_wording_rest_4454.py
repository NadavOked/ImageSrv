"""#4454 (נדב 01/12): אותה פעולה נראית ונקראת אותו דבר בכל מקום -- השאר אחרי עצירה/כיבוי.

הכלל לכל פער כתוב בדוח הבדיקה (`consistency-audit.md`): WoL שוב = "העֵר שוב", ביטול קליטה =
"בטל קליטה…" בחלון אחד, כפתור שפותח מחיקה נגמר ב-…, יכולת והגדרה "מושבתות" ולא "כבויות",
"בדוק עכשיו" לרענון ו"נסה שוב" אחרי כשל, "שנה" לערך בשורה (פועל, מ-01/12)."""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "server" / "static"
JS = "\n".join(p.read_text(encoding="utf-8") for p in sorted(STATIC.glob("*.js")))


def test_old_wordings_are_gone():
    gone = [
        ">שלח WoL שוב<", '"ביטול הקליטה', ">ביטול הקליטה", 'submitLabel: "כיבוי DHCP"', "הדלקת המוניטור",
        'submitLabel: "עצירה"', 'UI.link("שינוי"', ">בדיקה חוזרת<", 'confirmSheet("לבטל את הקליטה?"',
        'onclick="bulkDelete()">מחיקה<', ">מחק תיקייה<", "onclick=\"deleteGroup('${gidEnc}')\">מחיקה<",
        ">כיבוי DHCP…<", '"כיבוי DHCP…"',
    ]
    left = [s for s in gone if s in JS]
    assert not left, left


def test_the_new_wording_is_in_place():
    assert JS.count(">העֵר שוב<") == 1
    # ביטול קליטה: כל הכפתורים הפותחים "בטל קליטה…", והאישור "בטל קליטה", בחלון אחד
    assert len(re.findall(r">בטל קליטה…<", JS)) >= 3 and 'UI.link("בטל קליטה…"' in JS
    assert JS.count('submitLabel: "בטל קליטה"') == 1
    assert re.search(r"function cancelCapture\(taskId\) \{ cancelCaptureVerified\(", JS)
    # כל כפתור שפותח מחיקה נגמר ב-…
    assert 'onclick="bulkDelete()">מחק…<' in JS and ">מחק תיקייה…<" in JS
    # השבתה, לא כיבוי, ליכולת והגדרה
    assert 'submitLabel: "השבת DHCP"' in JS and 'submitLabel: "השבת"' in JS
    assert 'submitLabel: "הפעל מוניטור"' in JS
    assert ">בדוק עכשיו</button>" in JS and 'UI.link("שנה"' in JS
    # "נסה שוב" אחרי כישלון הוא הכפתור הראשי, "בדוק עכשיו" ניטרלי
    assert re.search(r'class="btn primary" onclick="storageConnect\(\'\$\{idEnc\}\'\)">נסה שוב<', JS)
    assert re.search(r'class="btn" onclick="storageCheck\(\'\$\{idEnc\}\'\)">בדוק עכשיו<', JS)
