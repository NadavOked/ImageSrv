"""#397: העברת קורס בין כיתות. קורס = תיקיית האימג' (הכרעה ב-#69, אפשרות א');
מקום בקורס = (תיקייה, `suffix`). הכללים כאן טהורים, בלי DB ובלי דיסק.

הכרעות נדב 05/09: כיתה **גדולה** מהקורס מגדילה אותו (המכונות העודפות מצטרפות),
וכיתה **קטנה** ממנו מסורבת — לא פריסה חלקית ולא אזהרה שאפשר לדלג עליה, והסירוב
נוקב בשני המספרים, כמו `min_target_bytes` שנוקב בגודל האימג' ובגודל הכונן.
"""

from __future__ import annotations

from server.library.images import bound_place

#: מפתח ההגדרה: {תיקייה: {"group": מזהה כיתה, "places": [מקומות הקורס]}}.
#: המקומות נשמרים כאן כי קורס שגדל (32 מקומות) לא נגזר מהאימג'ים לבדם —
#: לשני המקומות החדשים אין עדיין אימג', והקורס שלהם כבר קיים.
COURSE_KEY = "course_classes"


def places_of(manifests: list[dict], recorded: list[str] | None = None) -> set[str]:
    """מקומות הקורס: המקומות שאימג' קשור נושא, ובנוסף מה שנרשם בהגדלה."""
    places = {place[1] for m in manifests if (place := bound_place(m)) is not None}
    return places | {p for p in (recorded or []) if isinstance(p, str) and p}


def move_refusal(folder: str, places: set[str], class_label: str, class_places: set[str]) -> str | None:
    """סירוב כשיש מקום בקורס שאין לו מכונה בכיתה, או `None`. נוקב בשני המספרים."""
    missing = sorted(places - class_places)
    if not missing:
        return None
    return (f"הקורס {folder} הוא {len(places)} מקומות והכיתה {class_label} היא {len(class_places)} "
            f"מכונות — אין בכיתה מכונה למקומות {', '.join(missing)}, והשרת אינו מעביר קורס לכיתה קטנה ממנו")


def growth_of(places: set[str], class_places: set[str]) -> list[str]:
    """המקומות שהכיתה מוסיפה לקורס (מכונות עודפות שמצטרפות אליו)."""
    return sorted(class_places - places)


def growth_notice(size: int) -> str:
    """הנוסח שהמפעיל מאשר לפני הגדלה (#397): הגדילה חד-כיוונית."""
    return f"הקורס יגדל ל-{size} מקומות ולא יוכל לחזור לכיתות של פחות מ-{size}"
