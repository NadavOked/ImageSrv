"""#3676 (אפיק #3653): חמש הנקודות של קבוצה (ב), 'המשתמש מחליט', רשומות ב-`server/brain/catalog.toml`.

הכרעת נדב 18/11: הערכים והמחיקות האלה נשארים של המשתמש, והמוח אינו משנה ואינו מוחק אותם. הפרוסה הראשונה של ה-Issue
היא פריט בקטלוג לכל נקודה (`CB-<נקודה>`: קובץ, סימבול, שורה, ערך, ו-`why` עם ההכרעה), כמו ש-#3677 רשם את קבוצה (ג).
נשאר ב-#3676: שורת `brain_decisions` ושאלה בערוץ לכל נקודה, והטבלה בתוך שאלה.

הרשימה מוקלדת כאן בכוונה, ולא נגזרת מהקטלוג: טסט שקורא את הרשימה מהקובץ שהוא בודק לא נופל כשמוחקים ממנו שורה.

**מה הטסט הזה בודק מעבר לקיום:** שה-`value` בקטלוג הוא **הערך שהקוד מחזיק עכשיו**, נקרא מהמודול החי (או מהקובץ,
ל-C ול-sh). קטלוג שאומר '24 שעות' בזמן שהקוד אומר 12 הוא ציטוט ישן, לא ראיה (עיקרון 5ב).

**בקרה שלילית:** מחזירים את `server/brain/catalog.toml` לבסיס, וכל בדיקה כאן נופלת בשם הנקודה החסרה. בנפרד: משנים ערך
בקוד (`STALE_AFTER_S` ל-12 שעות) והבדיקה של `value` נופלת על הערך, בשם הנקודה.
"""

from __future__ import annotations

import importlib
import re
import tomllib
from functools import cache
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
CATALOG = REPO / "server" / "brain" / "catalog.toml"

GROUP_B = "S47 S51 S52 G6 L6".split()
KINDS = {"deletion", "retention", "setting", "product"}


def _items() -> list[dict]:
    with CATALOG.open("rb") as f:
        return tomllib.load(f)["item"]


ITEMS = _items()
BY_ID = {it["id"]: it for it in ITEMS}


@cache
def _lines(rel: str) -> list[str]:
    return (REPO / rel).read_text(encoding="utf-8", errors="replace").split("\n")


def _locations() -> list[tuple[str, dict]]:
    """כל מקום שפריט של קבוצה (ב) מצביע עליו: הראשי וכל אחד מ-`also`."""
    out = []
    for point in GROUP_B:
        it = BY_ID.get(f"CB-{point}")
        if it is None:
            continue
        out.append((f"CB-{point}", it))
        for n, extra in enumerate(it.get("also", []), start=1):
            out.append((f"CB-{point}.also{n}", extra))
    return out


LOCATIONS = _locations()


def _text(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8", errors="replace")


def test_the_list_is_the_five_points():
    # רשימה שהתקצרה בשקט הייתה מעבירה כל בדיקה למטה בלי לבדוק את מה שנמחק (עיקרון 5)
    assert len(GROUP_B) == 5 and len(set(GROUP_B)) == 5


def test_every_group_b_point_is_in_the_catalog():
    missing = [p for p in GROUP_B if f"CB-{p}" not in BY_ID]
    assert missing == [], f"נקודות של קבוצה (ב) שחסרות ב-catalog.toml: {missing}"


def test_the_catalog_has_no_group_b_item_outside_the_list():
    # פריט שנוסף לקבוצה בלי להגיע לרשימה הזו הוא נקודה שמישהו הכריע עליה בלי שהטסט יודע
    extra = sorted(it["id"] for it in ITEMS if it.get("group") == "ב" and it["id"] not in {f"CB-{p}" for p in GROUP_B})
    assert extra == [], extra


@pytest.mark.parametrize("point", GROUP_B)
def test_each_item_says_what_it_is(point):
    it = BY_ID.get(f"CB-{point}")
    assert it is not None, f"CB-{point} חסר ב-catalog.toml"
    assert it["group"] == "ב" and it["point"] == point, it
    assert it["kind"] in KINDS, it["kind"]
    assert it["layer"] == "decisions" and it["status"] == "exists" and it["source"] == "decision", it
    # `why` מצטט את ההכרעה (תאריך), ו-`value` אינו ריק: בלעדיהם הפריט הוא שם בלי תוכן
    assert re.search(r"\d{2}/\d{2}", it["why"]), f"CB-{point}: ב-why אין תאריך של הכרעה"
    assert it["value"].strip(), f"CB-{point}: אין value"


@pytest.mark.parametrize("name, where", LOCATIONS, ids=[n for n, _ in LOCATIONS])
def test_every_location_exists(name, where):
    rel = where["file"]
    assert (REPO / rel).is_file(), f"{name}: הקובץ {rel} אינו קיים"
    lines = _lines(rel)
    if "line" in where:
        assert 1 <= where["line"] <= len(lines), f"{name}: שורה {where['line']} מעבר לסוף {rel} ({len(lines)})"
    assert where["symbol"] in _text(rel), f"{name}: הסימבול {where['symbol']} אינו ב-{rel}"


# --- ה-value של הקטלוג הוא מה שהקוד מחזיק עכשיו ----------------------------------------------------------


def _define(rel: str, name: str) -> int:
    m = re.search(rf"^#define\s+{name}\s+(\d+)\b", _text(rel), re.M)
    assert m, f"{name} לא נמצא ב-{rel} כ-#define מספרי"
    return int(m.group(1))


def _usb_default(name: str) -> str:
    m = re.search(rf"^USB_DEF_{name}=(\S+?)(?:\s|$)", _text("agent/lib/usb/usbclone.sh"), re.M)
    assert m, f"USB_DEF_{name} לא נמצא ב-usbclone.sh"
    return m.group(1)


def _live_values() -> dict[str, str]:
    work_areas = importlib.import_module("server.library.work_areas")
    housekeeping = importlib.import_module("server.system.housekeeping")
    transfer_cap = importlib.import_module("server.interserver.transfer_cap")
    assert transfer_cap.DEFAULT == 0, "S52: ברירת המחדל אינה 0 -- הניסוח 'ללא הגבלה' בקטלוג כבר אינו נכון"
    return {
        "S47": f"{work_areas.STALE_AFTER_S // 3600} שעות",
        "S51": f"{housekeeping.RETENTION_DAYS} יום; יומן {housekeeping.JOURNAL_DAYS} יום",
        "S52": f"{transfer_cap.DEFAULT} (ללא הגבלה)",
        "G6": f"{_define('native-gui/src/install_state.h', 'INSTALL_AUTO_REBOOT_S')} ש'",
        "L6": (f"min_free {_usb_default('MIN_FREE_GB')}GB, readback {_usb_default('READBACK')}, "
               f"temp_warn {_usb_default('TEMP_WARN_C')}C, poweroff {_usb_default('POWEROFF_S')} ש'"),
    }


@pytest.mark.parametrize("point", GROUP_B)
def test_the_catalog_value_is_what_the_code_holds_now(point):
    it = BY_ID.get(f"CB-{point}")
    assert it is not None, f"CB-{point} חסר ב-catalog.toml"
    live = _live_values()[point]
    assert it["value"] == live, f"CB-{point}: הקטלוג אומר {it['value']!r}, הקוד מחזיק {live!r}"
