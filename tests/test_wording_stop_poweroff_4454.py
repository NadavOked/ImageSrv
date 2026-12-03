"""#4454 (נדב 01/12, כלל 1): על כפתורים כותבים פועל. עצירת סבב וכיבוי נקראים אותו דבר
בקונסולה ובגואי: הכפתור הפותח "עצור סבב…" / "כבה" / "כבה את כל המשכפלים…" (טקסט אדום עם …),
וכפתור האישור בחלון הוא אותו פועל בלי …."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "server" / "static"
NATIVE = ROOT / "native-gui" / "src"


def _read(folder: Path, pattern: str) -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob(pattern))}


JS = _read(STATIC, "*.js")
C = _read(NATIVE, "*.c")

OLD_JS = [
    r">עצירת הסבב…?<", r">בטל את הסבב<", r">עצור סבב<", r">כבה אותו<", r">כיבוי כולם…<", r">כיבוי כל המשכפלים…<",
    r'submitLabel: "(עצירת הסבב|כיבוי|כיבוי כל המשכפלים)"', r'title: "לעצור את סבב החדר\?"',
]
OLD_C = [r'(btn_label\(cr, ?|sizeof ok, ?)"(בטל את הסבב…?|כבה אותו|כבה את כל החדר)"', r'"כבה בכל זאת":"כבה את כל החדר"']


def test_old_stop_and_poweroff_wordings_are_gone():
    found = []
    for name, src in JS.items():
        for pat in OLD_JS:
            if re.search(pat, src):
                found.append(f"{name}: {pat}")
    for name, src in C.items():
        for pat in OLD_C:
            if re.search(pat, src):
                found.append(f"{name}: {pat}")
    assert not found, "ניסוח ישן של עצירה/כיבוי:\n" + "\n".join(found)


def test_one_wording_on_every_surface():
    js = "\n".join(JS.values())
    c = "\n".join(C.values())
    # הכפתור הפותח: ארבעה מקומות בקונסולה (חדר, חדר ברשימה, סבב, סניף), ושניים בגואי (חדר וכיתה)
    assert len(re.findall(r">עצור סבב…</button>", js)) >= 4
    assert c.count('"עצור סבב…"') >= 2
    # האישור: אותו פועל, בלי …
    assert len(re.findall(r'submitLabel: "עצור סבב"', js)) >= 3
    assert '"כבה את כל המשכפלים…</button>' not in js and js.count(">כבה את כל המשכפלים…</button>") == 2
    assert 'submitLabel: "כבה את כל המשכפלים"' in js
    assert 'btn_label(cr, "כבה")' in c and 'btn_label(cr,"כבה את כל המשכפלים")' in c
