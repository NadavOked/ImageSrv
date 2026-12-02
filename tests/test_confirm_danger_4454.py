"""#4454 (נדב 01/12): חלון אישור אדום רק לפעולה הרסנית.

`confirmSheet` אינו אדום כברירת מחדל, ולכן כל קריאה אליו מצהירה על הצבע
במפורש (הארגומנט השישי). פעולה הרסנית (מחיקה, הסרה, ביטול, עצירה) = `true`;
הפעלה, שמירה וניקוי סימון = `false`. הטסט קורא את כל קובצי ה-JS הסטטיים,
כך שקריאה חדשה בלי הארגומנט נופלת כאן.
"""
from __future__ import annotations

import re
from pathlib import Path

from console_src import console_js

STATIC = Path(__file__).resolve().parent.parent / "server" / "static"
_OPEN = re.compile(r"(?<![\w.])confirmSheet\(")
_DESTRUCTIVE = re.compile(r"^(למחוק|להסיר|לבטל|לעצור|לכבות את|לאפס|לנתק|להתנתק)")
_NOT_DESTRUCTIVE = re.compile(r"^(לשמור|להפעיל|לנקות|לסמן|להוציא)")


def _args(src: str, start: int) -> list[str]:
    """הארגומנטים ברמה העליונה של קריאה שהסוגר הפותח שלה ב-start-1."""
    out, depth, cur, i, quote = [], 0, [], start, None
    while i < len(src):
        ch = src[i]
        if quote:
            cur.append(ch)
            if ch == "\\":
                cur.append(src[i + 1]); i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'`":
            quote = ch; cur.append(ch)
        elif ch in "([{":
            depth += 1; cur.append(ch)
        elif ch in ")]}":
            if depth == 0:
                out.append("".join(cur).strip())
                return out
            depth -= 1; cur.append(ch)
        elif ch == "," and depth == 0:
            out.append("".join(cur).strip()); cur = []
        else:
            cur.append(ch)
        i += 1
    raise AssertionError("confirmSheet( בלי סוגר סוגר")


def _calls() -> list[tuple[str, str, list[str]]]:
    found = []
    for path in sorted(STATIC.glob("*.js")):
        src = path.read_text(encoding="utf-8")
        for m in _OPEN.finditer(src):
            if src[max(0, m.start() - 9):m.start()].endswith("function "):
                continue
            found.append((path.name, src[m.end():m.end() + 60].replace("\n", " "), _args(src, m.end())))
    return found


def test_default_is_not_danger():
    src = console_js()
    sig = re.search(r"function confirmSheet\([^)]*\)", src)
    assert sig, "חתימת confirmSheet לא נמצאה"
    assert "danger = false" in sig.group(0), sig.group(0)


def test_every_confirm_sheet_declares_danger():
    calls = _calls()
    assert len(calls) >= 15, f"נמצאו רק {len(calls)} קריאות: הסורק שבור"
    missing = [f"{f}: {head}" for f, head, a in calls if len(a) < 6]
    assert not missing, "confirmSheet בלי ארגומנט danger מפורש:\n" + "\n".join(missing)


def test_destructive_titles_are_red_and_others_are_not():
    bad = []
    for f, head, a in _calls():
        if len(a) < 6:
            continue
        title = a[0].lstrip("`'\"")
        danger = a[5]
        if _DESTRUCTIVE.match(title) and danger != "true":
            bad.append(f"{f}: {title[:30]} -> {danger}")
        if _NOT_DESTRUCTIVE.match(title) and danger == "true":
            bad.append(f"{f}: {title[:30]} -> {danger}")
    assert not bad, "צבע האישור לא מתאים לפעולה:\n" + "\n".join(bad)
