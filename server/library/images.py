"""ספריית האימג'ים — הדיסק הוא מקור האמת.

אימג' = תיקייה עם manifest.json (ממשק 1) וקבצי המחיצות שלצדו. אין טבלת
אימג'ים ב-DB: מה שמונח בתיקייה קיים, מה שנמחק ממנה איננו. זה מה שהופך
גיבוי והעברה ל"להעתיק תיקייה".

בטיחות הגשה: קובץ מוגש רק אם הוא מופיע במניפסט בשמו המדויק — רשימה
לבנה, לא סניטציה של נתיבים.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
from collections.abc import Callable
from pathlib import Path

from server.core.atomicfile import write_atomic
from server.core import finite_json, touch
from server.core.cleanup import size_before
from server.db import journal
from server.library.imagegeom import GPT_TAIL_BYTES, _whole, layout_end_bytes, required_bytes   # noqa: F401 -- #2531: defined there, re-exported
from server.library.lvm_manifest import LVM_LAST_INDEX, is_virtual, lvm_problem

log = logging.getLogger("imagesrv.images")

REQUIRED_FIELDS = ("id", "name", "family", "min_target_bytes", "partitions")
REQUIRED_PARTITION_FIELDS = ("index", "file", "sha256")

#: מזהה אימג' — בדיוק מה שהשרת מייצר בקליטה: `"img_" + secrets.token_hex(3)`
#: (`create_capture` ב-capture.py), כלומר שש ספרות הקסה קטנות.
#:
#: המזהה אינו מחרוזת תצוגה: הוא **שם התיקייה** שהאימג' נכנס אליה, ולכן
#: הוא הגבול בין "מזהה" לבין "נתיב". מניפסט מגיע גם מבחוץ (ייבוא ארכיון),
#: ומזהה כמו `../evil` בו הוא בקשה לכתוב אל מחוץ לספרייה (#110).
IMAGE_ID = re.compile(r"img_[0-9a-f]{6}")
GUID_RE = re.compile(r"[0-9A-F]{8}(?:-[0-9A-F]{4}){3}-[0-9A-F]{12}")
UUID_RE = re.compile(r"(?:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9A-F]{4}-[0-9A-F]{4}|[0-9A-F]{16})")
ATTRS_RE = re.compile(r"[0-9A-F]{16}")
PARTITION_ROLES = {"esp", "msr", "windows", "recovery", "linux", "swap", "data"}
# "" / "unknown" = מחיצה בלי מערכת קבצים (MSR, BIOS boot) — הסוכן מזרים אותה ב-partclone.dd
# (#1419). "unknown" הוא מה ש-_fs_of (manifest.sh) כותב כש-blkid יוצא ≠0 — וזה בדיוק מה
# ש-blkid עושה על מחיצה בלי חתימה. "BitLocker" (#1840) — כרך מוצפן שנקלט גולמי, באותו partclone.dd.
FILESYSTEMS = {"ntfs", "vfat", "ext4", "btrfs", "xfs", "swap", "", "unknown", "BitLocker", "LVM2_member"}   # #3415: xfs; #3627: an LVM physical volume

MIB = 1 << 20
#: הסף בין המשפחות — אותו מספר בדיוק שהסוכן גוזר בו בקליטה (capture.sh).
FAMILY_SPLIT_BYTES = 322122547200


def valid_image_id(value: object) -> bool:
    """האם זה מזהה אימג' — ולא משהו שאפשר "לתקן" לכדי מזהה.

    התשובה היא כן/לא בלבד: אין כאן `strip`, אין `basename` ואין החלפת
    תווים. ניקוי שקט הופך קלט זדוני לקלט תקין, והקורא שנשען עליו כבר
    לא יודע מה בדיוק אישר (עיקרון 5 בכיוון ההפוך). מזהה שאינו תואם —
    נדחה בשמו, עם הודעה שאומרת מה נדחה.
    """
    return isinstance(value, str) and IMAGE_ID.fullmatch(value) is not None


def inside(path: Path, root: Path) -> Path | None:
    """הנתיב המלא אם הוא באמת בתוך `root`, ואחרת `None`.

    החגורה השנייה מתחת ל-`valid_image_id`, ובכוונה לא במקומה: היא בודקת
    את מה שיוצא — הנתיב אחרי הצירוף — ולא את מה שנכנס. regex שמישהו
    ירחיב בעתיד, או שדה נוסף שמישהו יצרף לנתיב, לא ישברו את הגבול.

    `resolve` פותח גם קישורים סימבוליים, ולכן "בתוך" כאן הוא היכן שהנתיב
    באמת נוחת. אם לא הצלחנו לקבוע — אין ראיה חיובית שהוא בפנים, והתשובה
    היא `None` ולא "כנראה בסדר".
    """
    try:
        resolved = path.resolve()
        base = root.resolve()
    except (OSError, ValueError) as exc:      # גם שם עם בייט אפס בתוכו
        log.warning("cannot resolve %s under %s: %s", path, root, exc)
        return None
    return resolved if resolved.is_relative_to(base) else None


def safe_partition_filename(value: object) -> bool:
    """True only for a non-special, single-component partition filename."""
    return (isinstance(value, str) and bool(value) and value not in (".", "..")
            and "/" not in value and "\\" not in value and "\0" not in value)


#: #2447: עומק הקינון המרבי של מניפסט. המניפסט האמיתי עמוק 3–4 (partitions →
#: מחיצה → `system_partition`); מעבר לזה — לא מניפסט, ולא RecursionError.
MANIFEST_MAX_DEPTH = 16


def _unsafe_agent_string(value: object) -> bool:
    """מחרוזת עם תו בקרה או `|` (המפריד של הסוכן) בכל עומק — **או** קינון עמוק
    מ-`MANIFEST_MAX_DEPTH`. איטרטיבית (#2447): description מקונן לעומק ~3000
    זרק RecursionError מתוך `_validate`, שחוזהו להחזיר סיבה."""
    stack = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if isinstance(item, str):
            if any(ord(ch) < 32 or ch == "|" for ch in item):
                return True
        elif isinstance(item, (dict, list)):
            if depth > MANIFEST_MAX_DEPTH:
                return True
            stack.extend((child, depth + 1)
                         for child in (item.values() if isinstance(item, dict) else item))
    return False


def guarded_image_path(image_dir: str | Path, filename: object) -> Path | None:
    """Resolve one image file without following a symlink or leaving its directory."""
    if not safe_partition_filename(filename):
        return None
    root = Path(image_dir)
    candidate = root / filename
    try:
        if candidate.is_symlink():
            return None
    except OSError:
        return None
    resolved = inside(candidate, root)
    return resolved if resolved is not None and resolved.is_file() else None


def disk_family(size_bytes: int) -> int:
    """המשפחה של כונן בגודל נתון (אפיון סעיף 13): מתחת ל-300GiB — 256."""
    return 256 if size_bytes < FAMILY_SPLIT_BYTES else 500


def has_partition_geometry(part: object) -> bool:
    """Whether a partition has meaningful GPT geometry."""
    if not isinstance(part, dict):
        return False
    start = _whole(part.get("start_sector"))
    size = _whole(part.get("size_bytes"))
    # A real GPT data partition cannot start at LBA 0, and an empty
    # partition cannot be recreated or receive a filesystem image.
    return start is not None and start > 0 and size is not None and size > 0


def used_bytes_total(manifest: dict) -> int | None:
    """כמה תפוס בכל מערכות הקבצים של האימג' יחד — מה שהקונסולה מציגה
    כ"בשימוש" (#953).

    `None` = לפחות מחיצה אחת **לא נמדדה** (`used_bytes: null`, סעיף 1
    בממשקים — "would not mount", משפחת #84). סכום חלקי היה מספר שנראה
    אמיתי ואינו: אימג' שמחיצת ה-Windows שלו לא נמדדה היה מוצג "בשימוש
    30 MB" — ה-ESP בלבד — ואיש לא היה רואה שהמדידה חסרה (עיקרון 5).
    לכן חסר אחד = "לא ידוע" כולו, לא 0 ולא סכום של מה שכן נמדד.
    """
    total = 0
    for part in manifest.get("partitions") or []:
        used = _whole(part.get("used_bytes")) if isinstance(part, dict) else None
        if used is None:
            return None
        total += used
    return total


#: ה-MAC שהאימג' קשור אליו — #381, הצד הכותב של #69. אימג' שנקלט
#: ממחשב כיתה שייך למכונה שנקלט ממנה, ומשוחזר **רק אליה**: "אני רוצה
#: שאותו מחשב יקבל בשיעור הבא את הדיסק שלו".
#:
#: השדה יושב במניפסט ולא רק ב-DB (עיקרון 3 — הדיסק הוא מקור האמת):
#: תיקייה שהועתקה לשרת אחר, לגיבוי או לארכיון נושאת את הקשירה איתה.
#: אימג' בלי השדה הוא אימג' חופשי, וזו כל הספרייה שנקלטה עד #381.
MACHINE_MAC = "machine_mac"


def bound_mac(manifest: dict) -> str | None:
    """ה-MAC שהאימג' הזה שייך לו, או `None` לאימג' חופשי.

    מחרוזת ריקה, `null`, מספר או רשימה — כולם "לא קשור", ולא "קשור
    למשהו שלא הבנו": מניפסט מגיע גם מייבוא ארכיון, ושדה פגום בו אינו
    מזהה מכונה. השער עצמו מכריע לפי מה שיוצא מכאן.
    """
    value = manifest.get(MACHINE_MAC)
    return value if isinstance(value, str) and value else None


#: #397 (הכרעת נדב 06/09, אפשרות 2): האימג' קשור ל**מקום בקורס**, לא ל-MAC.
#: `machine_suffix` הוא המקום בכיתה (`01`-`99`, `INS`) של המכונה שממנה נקלט;
#: הקורס הוא תיקיית האימג' (`folder`). `machine_mac` נשאר **מוצא** בלבד,
#: לביקורת. מניפסט עם `machine_suffix` נאכף לפיו; בלעדיו (נקלט לפני #397)
#: האכיפה היא לפי ה-MAC כמו קודם.
MACHINE_SUFFIX = "machine_suffix"
#: המקום הוא זוג: **הכיתה** (`groups.id`) והמקום בה. סיומת לבדה (`07`) קיימת בכל
#: כיתה, ולכן מכונה 07 של כיתה אחרת הייתה עוברת (סריקת אבטחה, HIGH). העברת קורס
#: לכיתה אחרת (הפרוסה הבאה של #397) היא פעולה מפורשת של המפעיל שמעדכנת את הכיתה.
MACHINE_GROUP = "machine_group"


def bound_place(manifest: dict) -> tuple[str, str] | None:
    """`(כיתה, מקום)` שהאימג' שייך להם, או `None` כשאין קשירה שלמה למקום.
    סיומת בלי כיתה אינה קשירה: האכיפה חוזרת ל-MAC."""
    group, suffix = manifest.get(MACHINE_GROUP), manifest.get(MACHINE_SUFFIX)
    if isinstance(group, str) and group and isinstance(suffix, str) and suffix:
        return group, suffix
    return None


#: #2533: אימג' חתיכות. מניפסט שאינו נושא `image_format: 2` הוא **פורמט ישן** —
#: זרם zstd אחד למחיצה — ואינו מופץ עוד (הכרעת נדב 12/11: אין תאימות לאחור, ואין המרה).
IMAGE_FORMAT = 2
LEGACY_FORMAT = "legacy_format"
LEGACY_FORMAT_LABEL = "פורמט ישן — יש לקלוט מחדש"
LEGACY_FORMAT_REASON = "האימג' בפורמט ישן — יש לקלוט אותו מחדש"
_HEX16 = re.compile(r"[0-9a-f]{16}")
_HEX64 = re.compile(r"[0-9a-f]{64}")      # #3332: chunk_b3, the BLAKE3 of a partition's list


def format_problem(manifest: dict) -> tuple[str, str] | None:
    """(קוד, סיבה בעברית) כשהאימג' אינו בפורמט שמופץ — או `None`.

    שני מצבים, ושניהם בשמם (עיקרון 5 — סירוב נוקב בסיבה, לא "נדחה"):
    `legacy_format` — אין `image_format: 2`; `index_mismatch` — הגזירה של האינדקס
    **רצה** ומצאה שהקובץ פגום (zstd סירב לו, המפה אינה תקינה, הפריימים אינם
    חתיכות) או שהאינדקס שנגזר אינו זה שהקליטה חתמה עליו (`index_error`,
    `record_index`): ראיה חיובית שהקובץ אינו מה שנחתך. אינדקס שעוד לא נגזר, או מחיצה בלי `index_xxh64`
    (מניפסט שלא עבר בקליטה שלנו — היא מסרבת לו, `capture.manifest_problem`),
    **אינם** בעיה כאן: הצינור של היום אינו נשען על האינדקס אלא על ה-`sha256`,
    והקריאה החוזרת אומרת "לא אומת" כל עוד אין רשימה (`readbackhash.py`)."""
    if type(manifest.get("image_format")) is not int or manifest["image_format"] != IMAGE_FORMAT:
        return LEGACY_FORMAT, LEGACY_FORMAT_REASON
    for part in manifest.get("partitions") or []:
        if isinstance(part, dict) and carries_a_stream_file(part) and part.get("index_error"):
            return "index_mismatch", (f"מחיצה {part.get('index')}: קובץ המחיצה פגום או אינו תואם"
                                      " למניפסט — יש לקלוט את האימג' מחדש")
    return None


def has_index_xxh64(part: dict) -> bool:
    """למחיצה יש חתימת אינדקס (`index_xxh64`) — 16 ספרות hex קטנות, לא "משהו"."""
    value = part.get("index_xxh64")
    return isinstance(value, str) and _HEX16.fullmatch(value) is not None


def restore_refusal(manifest: dict, macs: list[str] | None,
                    place_of: Callable[[str], tuple[str, str] | None] | None = None) -> str | None:
    """ההודעה שמסרבת לשחזר אימג' קשור למכונה שאינה שלו, או `None`.

    `macs` — היעדים שהשחזור הזה יגיע אליהם: `[mac]` למשיכת יוניקאסט,
    בחירת המחשבים לסבב כיתה, ו-`None` כשהיעד אינו רשימה ידועה — כיתה
    שלמה בלי בחירה, או מגירות בחדר השיכפולים.

    `None` הוא **סירוב** לאימג' קשור, לא היתר: "לא ידענו לאן זה הולך"
    אינו "בדקנו והכל תקין" (עיקרון 5). ההיתר דורש ראיה חיובית —
    רשימת יעדים שאין בה אף אחד מלבד הבעלים.

    הסירוב **נוקב בשמות** ולא אומר "נדחה": מפעיל שרואה "האימג' הזה
    שייך למכונה אחרת" בלי לדעת לאיזו, ובלי לדעת מה ביקש, אינו יודע מה
    לעשות — בדיוק הכשל של #106.
    """
    # #2533: קודם הפורמט — אימג' שאינו מופץ אינו מופץ לאף יעד, גם לא לבעליו.
    problem = format_problem(manifest)
    if problem is not None:
        return problem[1]
    place = bound_place(manifest)
    if place is not None:
        # #397: הקשירה היא למקום. ההיתר דורש ראיה חיובית: יעדים ידועים,
        # ולכל אחד מהם מקום שנקרא ושווה לשל האימג'. מקום שלא נקרא = סירוב.
        if macs and place_of is not None and all(place_of(mac) == place for mac in macs):
            return None
        asked = ", ".join(sorted(macs)) if macs else "כל הקבוצה"
        return (f"האימג' הזה שייך למקום {place[1]} בכיתה {place[0]} ומשוחזר רק למכונה שיושבת בו — "
                f"היעד שנבחר הוא {asked}")
    owner = bound_mac(manifest)
    if owner is None:
        return None
    if macs and set(macs) == {owner}:
        return None
    asked = ", ".join(sorted(macs)) if macs else "כל הקבוצה"
    return (f"האימג' הזה שייך למכונה {owner} ומשוחזר רק אליה — "
            f"היעד שנבחר הוא {asked}")


def lineage_of(manifest: dict) -> str:
    """השושלת של האימג' — מזהה הגרסה הראשונה (#1334). גרסה שנשמרה מ-VM
    נושאת `lineage`; אימג' שלא נגזר מאף אחד הוא השושלת של עצמו."""
    value = manifest.get("lineage")
    return value if isinstance(value, str) and valid_image_id(value) else manifest["id"]


def version_of(manifest: dict) -> int:
    """`version` — מספר שלם מ-1; חסר או פגום = 1 (כל מה שנקלט לפני #1334)."""
    value = manifest.get("version")
    return value if type(value) is int and value >= 1 else 1


def latest_versions(images: dict[str, dict]) -> dict[str, dict]:
    """{שושלת: המניפסט של הגרסה האחרונה} — הגבוהה ביותר, ובשוויון החדשה לפי `created` (#2551)."""
    result: dict[str, dict] = {}
    for manifest in images.values():
        key = lineage_of(manifest)
        best = result.get(key)
        if best is None or (version_of(manifest), str(manifest.get("created", ""))) >                 (version_of(best), str(best.get("created", ""))):
            result[key] = manifest
    return result


def default_versions(images: dict[str, dict], pointers: dict[str, str]) -> dict[str, str]:
    """{שושלת: מזהה ברירת המחדל}. ההצבעה שנקבעה בקונסולה גוברת — אם היא
    מצביעה על גרסה שקיימת **באותה שושלת**; אחרת הגרסה הגבוהה ביותר (ובשוויון
    — החדשה ביותר לפי `created`). כך שמירה מ-VM הופכת את הגרסה החדשה לברירת
    המחדל, ו"קבע כברירת מחדל" מחזיר אחורה בלי למחוק דבר (הכרעה 2)."""
    by_lineage: dict[str, list[dict]] = {}
    for manifest in images.values():
        by_lineage.setdefault(lineage_of(manifest), []).append(manifest)
    result = {}
    for lineage, members in by_lineage.items():
        ids = {m["id"] for m in members}
        chosen = pointers.get(lineage)
        if chosen not in ids:
            chosen = max(members, key=lambda m: (version_of(m), str(m.get("created", ""))))["id"]
        result[lineage] = chosen
    return result


def streamed_partitions(manifest: dict) -> list[dict]:
    """המחיצות שיש להן קובץ בזרם. swap מתועד במניפסט אבל לא נשמר ולא
    משודר (אפיון סעיף 14) — הסוכן יוצר אותו מחדש; `file` שלו הוא null."""
    return [p for p in manifest["partitions"] if p.get("file")]


def ntfs_inconsistent_parts(manifest: dict) -> list:
    """#2972: המחיצות ש-ntfsresize מצא בהן NTFS לא עקבי, ולכן נקלטו בגודלן המלא
    בלי כיווץ (`"ntfs_inconsistent": true` במניפסט). `[]` = אין, או מניפסט ישן
    שלא רשם — לא טענה שהמקור נסגר כראוי."""
    return [part.get("index") for part in (manifest.get("partitions") or [])
            if isinstance(part, dict) and part.get("ntfs_inconsistent") is True]


NTFS_INCONSISTENT_HE = "NTFS לא נסגר כראוי (לא עקבי) — לא כווץ; Windows יריץ chkdsk באתחול הראשון"


def journal_ntfs_inconsistent(conn, manifest: dict, what: str, user: str = "",
                              machine: str | None = None) -> None:
    """#2972: שורת יומן כתומה, בעברית, כשמחיצת NTFS לא עקבית נקראה בגודלה המלא
    בלי כיווץ — האימג' נכנס (או שודר), ו"לא כווץ" אינו "נכשל". בלי מחיצות כאלה — כלום."""
    parts = ntfs_inconsistent_parts(manifest)
    if parts:
        journal(conn, "ntfs_not_shrunk",
                f'{what} מחיצה {", ".join(str(p) for p in parts)}: {NTFS_INCONSISTENT_HE}',
                user, machine=machine)


#: #2527: תקרת הטווחים שמניפסט אחד נושא למחיצה. מעליה הקליטה נכשלת בשמה — אסור לקצץ: מפה חתוכה
#: היא חלקיות שאינה גלויה עד הסוף (עיקרון 4). 20,000 טווחים הם בערך חצי מגה במניפסט.
MAX_UNREAD_RANGES = 20000


def unread_ranges_problem(part: dict) -> str | None:
    """#2527: `unread_ranges` של מחיצה — או הסיבה שהוא פגום; `None` = חסר (שלם, או לא נצפה) או תקין.

    `[[start, length, errno], ...]`, בבייטים מתחילת המחיצה (אותן שלוש עמודות של `rescue.map`
    של rescuecat). **רשימה ריקה אסורה** — שתי צורות ל"שלם" הן שתי צורות ל"לא ידוע". הטווחים
    בגבולות המחיצה, ממוינים, נפרדים (סמוכים מתמזגים) ובכפולות של סקטור — אחרת הסכום אינו מספר
    שאפשר לסמוך עליו."""
    if "unread_ranges" not in part:
        return None
    ranges, index = part["unread_ranges"], part.get("index")
    if not isinstance(ranges, list) or not ranges:
        return f"partition {index} unread_ranges must be a non-empty list (omit it when nothing was unread)"
    if len(ranges) > MAX_UNREAD_RANGES:
        return f"partition {index} has {len(ranges)} unread ranges, over the {MAX_UNREAD_RANGES} a manifest carries"
    if not carries_a_stream_file(part):
        return f"partition {index} carries no stream file, so it cannot have unread ranges"
    size = _whole(part.get("size_bytes"))
    previous_end = -1
    for item in ranges:
        if not isinstance(item, list) or len(item) != 3 or any(type(value) is not int for value in item):
            return f"partition {index} unread range is not [start, length, errno]: {item!r}"
        start, length, err = item
        if start < 0 or length <= 0 or start % 512 or length % 512 or not 1 <= err <= 4095:
            return f"partition {index} unread range is malformed: {item!r}"
        if start <= previous_end:
            return f"partition {index} unread ranges are not sorted and separate: {item!r}"
        previous_end = start + length
        if size is None or previous_end > size:
            return f"partition {index} unread range runs past the end of the partition: {item!r}"
    return None


def partial_parts(manifest: dict) -> list[dict]:
    """#2527: אימג' חלקי — המחיצות שנקלטו עם טווחים שלא נקראו (הכרעת נדב 02/12: מותר בספרייה,
    כמו Clonezilla/FOG). `[{index, ranges, unread_bytes}]`; `[]` = שלם, או מניפסט ישן שלא רשם —
    לא טענה שהדיסק נקרא כולו. מחיצה עם `unread_ranges` פגום אינה נספרת (`_validate` פוסל את המניפסט)."""
    found = []
    for part in manifest.get("partitions") or []:
        if isinstance(part, dict) and "unread_ranges" in part and unread_ranges_problem(part) is None:
            found.append({"index": part.get("index"), "ranges": len(part["unread_ranges"]),
                          "unread_bytes": sum(item[1] for item in part["unread_ranges"])})
    return found


def partial_problem(manifest: dict) -> str | None:
    """#2527: `partial` ברמת האימג' הוא נגזרת — `true` ⇔ יש מחיצה עם `unread_ranges`. השרת כותב אותו
    בקליטה כדי שמי שפותח את manifest.json יראה; ערך שאינו מסכים עם המפה פוסל את המניפסט —
    המפה היא הראיה, והדגל אינו יכול לומר אחרת."""
    if "partial" not in manifest:
        return None
    claimed = manifest["partial"]
    if claimed is not True and claimed is not False:
        return "partial must be true or false"
    if claimed != bool(partial_parts(manifest)):
        return "partial disagrees with the partitions' unread_ranges"
    return None


PARTIAL_HE = "אימג' חלקי: טווחים שלא נקראו מהדיסק נכתבו כאפסים"


def journal_partial(conn, manifest: dict, what: str, user: str = "", machine: str | None = None) -> None:
    """#2527: שורת יומן כשאימג' חלקי נכנס לספרייה — נכנס, ולכן לא "נכשל", אבל גם לא שלם. בלי מחיצות כאלה — כלום."""
    found = partial_parts(manifest)
    if found:
        detail = "; ".join(f'מחיצה {p["index"]}: {p["ranges"]} טווחים, {p["unread_bytes"]} בייט' for p in found)
        journal(conn, "capture_partial", f"{what} {PARTIAL_HE} ({detail})", user, machine=machine)


def carries_a_stream_file(part: dict) -> bool:
    """האם למחיצה הזו יש קובץ בזרם — ולא "משהו שאפשר לקרוא לו קובץ".

    שלוש הצורות שאינן קובץ נבדקות יחד בכוונה: `null`, מחרוזת ריקה,
    והמחרוזת `"null"`. השלישית אינה תיאורטית — הסוכן קורא את המניפסט
    ב-`jq -r`, שמרנדר JSON null **כמחרוזת** `null`, ולכן שם אי אפשר
    להבחין בין השתיים. מחיצה שבאמת נקראת `null` תיפסל כאן, וזה הכיוון
    הנכון של השגיאה: להיכשל בקול על שם מוזר, ולא לתת לו להתפרש כ-swap
    ולהגיע ל-`mkswap` (#424).
    """
    name = part.get("file")
    return isinstance(name, str) and name.strip() not in ("", "null")


def has_sha256(part: dict) -> bool:
    """Whether a streamed partition declares a canonical SHA-256 digest."""
    value = part.get("sha256")
    return (
        isinstance(value, str)
        and re.fullmatch(r"^[0-9a-f]{64}$", value) is not None
    )


def image_os(manifest: dict) -> str:
    """`os` מהמניפסט, ולאימג'ים שנקלטו לפני שהשדה נוסף — מתפקידי המחיצות."""
    declared = manifest.get("os")
    if declared in ("windows", "linux"):
        return declared
    roles = {p.get("role") for p in manifest["partitions"]}
    if "windows" in roles:
        return "windows"
    if "linux" in roles:
        return "linux"
    return "unknown"


def has_disk_guid(manifest: dict) -> bool:
    """האם למניפסט יש `disk_guid` אמיתי — ולא חוסר שמתחזה לערך.

    ארבע הצורות שאינן GUID נבדקות יחד, כמו ב-`carries_a_stream_file`:
    מפתח חסר או `None`, מחרוזת ריקה, המחרוזת `"null"`, וה-GUID
    האפס-מוחלט (nil UUID, `00000000-0000-...`). הסוכן גוזר את
    ה-GUID מ-`sgdisk -p` בקליטה (`capture.sh`), וכשהקריאה **נכשלת**
    השדה יוצא מחרוזת ריקה — לא `null`. `disk_guid` חסר אינו "אין צורך
    ב-GUID" אלא "לא ידענו מה ה-GUID", ושני המצבים שונים (עיקרון 5).

    האפס-המוחלט הוא ערך שנקרא כזבל — GPT פגום, דיסק שאופס עם חתימה
    ששרדה, או כלי partition לא-תקני. הוא "לא הצלחנו לקרוא GUID אמיתי",
    לא זהות, ולכן נכשל-סגור בדיוק כמו ריק ואינו מתחזה לערך.
    """
    value = manifest.get("disk_guid")
    if not isinstance(value, str):
        return False
    v = value.strip()
    if v in ("", "null"):
        return False
    # פורמט GUID תקין בלבד — מחרוזת לא-GUID כמו "unknown" אינה זהות, ותיפול
    # ב-sgdisk -U מול הכיתה. מרחיב את #443/#760 (פורמט, לא רק ריק/אפס-מוחלט).
    if not re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", v):
        return False
    return set(v.replace("-", "")) - {"0"} != set()


#: מה ששם תיקייה או שם אימג' יכולים להיות. **ASCII בלבד, ובכוונה.**
#:
#: מסך התחנה הוא קונסולת טקסט של לינוקס, ושם עברית אינה ניתנת להצגה
#: משתי סיבות בלתי תלויות: ב-initrd אין `setfont` ואין קובץ פונט,
#: **ולקונסולת לינוקס אין תמיכת RTL בכלל**. היפוך המחרוזת מראש עובד על
#: עברית טהורה ונשבר על מעורב — וכל שמות האימג'ים במעבדה מעורבים.
#:
#: והאכיפה כאן ולא במסך, כי הקונסולה היא דפדפן ומציגה עברית מצוין:
#: בלי בדיקה השם ייכתב **בהצלחה**, והכשל יתגלה חודשים אחר כך מול מכונה
#: בכיתה כמסך של ריבועים. זה בדיוק #111 — שם משתמש בעברית עבר את
#: היצירה ואת בדיקת הסיסמה, והפיל את `set_cookie` ב-500 על הסיסמה
#: **הנכונה**: הכישלון היה ניתן לאבחון וההצלחה לא.
#:
#: 48 תווים: שורת התפריט בתחנה היא ``N) <שם>  [<משפחה> GB family]``
#: על קונסולה של 80 עמודות.
#: מתחיל **וגם מסתיים** באות או בספרה. רווח בסוף בלתי נראה על המסך,
#: ו-`nicdesc:eth0 ` מ-#130 הוא בדיוק מה שהוא עושה: מפתח אחר לגמרי
#: מזה שהמפעיל התכוון לו, בלי שום סימן.
#: #2878 (נדב 11/11): גם גרש עברי ׳ (U+05F3), גרשיים ״ (U+05F4) ומקף ארוך — (U+2014): "כיתה ג׳",
#: "תשפ״ו", "אופיס — סטנדרט". גרש/גרשיים יכולים גם לסיים שם; מקף ארוך רק באמצעו, כמו המקף.
#: הגרש הלטיני ' נשאר אסור: שמות עוברים דרך printf/JSON בסקריפטי הסוכן וביומן בגרשיים.
#: השם אינו נתיב (תיקיית האימג' היא ``img_xxxxxx``) ואינו נכנס לפלט GRUB.
DISPLAY_NAME_RE = re.compile("[A-Za-z0-9א-ת]([A-Za-z0-9א-ת׳״— ._-]{0,46}[A-Za-z0-9א-ת׳״])?")
#: הכלל במילים — לחריגה, ול-API שמחזיר אותו בלי טקסט של חריגה (#1535).
DISPLAY_NAME_RULE = ("מותרים אותיות אנגליות או עבריות, ספרות, רווח, נקודה, מקף, מקף ארוך (—), גרש עברי (׳), גרשיים (״) וקו תחתון; "
                     "מתחיל באות או בספרה, עד 48 תווים")


def validate_display_name(value: str, what: str = "השם") -> str:
    """שם תקין לתצוגה, או ValueError בעברית.

    **נדחה בשמו ואינו מנוקה לצורה תקינה** — אותה הכרעה של #110 ושל #102:
    ניקוי שקט הופך "מה שהקלדתי" ל"מה שנשמר" בלי שאיש יידע.

    האכיפה היא **ביצירה בלבד**, כמו ב-`users._check_username`: שם קיים
    לא ייחסם רטרואקטיבית על ידי כלל שנוסף אחריו.
    """
    # **בלי `.strip()`.** רווח בתחילת השם או בסופו הוא בדיוק המקרה
    # ש-"נדחה ואינו מנוקה" נכתב בשבילו: ניקוי שקט הופך "מה שהקלדתי"
    # ל"מה שנשמר" בלי שאיש יידע, ו-`nicdesc:eth0 ` מ-#130 הוא מה שקורה
    # כשהרווח כן נשמר במקום אחד ולא באחר.
    text = value or ""
    if not DISPLAY_NAME_RE.fullmatch(text):
        raise ValueError(f"{what} {text!r} אינו תקין — {DISPLAY_NAME_RULE}")
    return text


def _replace_json(path: Path, data: dict) -> None:
    """כתיבה אטומית של manifest.json: קובץ זמני באותה תיקייה, ואז replace."""
    write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2))


class ImageLibrary:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        # #1066: מיקומים נוספים (NFS/SMB/iSCSI). None = רק `--images`,
        # כמו לפני המיקומים — בדיקות יחידה של הספרייה עצמה.
        self._locations = None
        # #1334: הצבעות "ברירת המחדל" לכל שושלת (טבלת settings). None = בלי
        # הצבעות — הגרסה הגבוהה ביותר.
        self._default_pointers = None
        self._invalid_reporter = None
        self._reported_invalid: set[tuple[str, str]] = set()
        # #1494: שני כותבים ל-manifest.json — עריכת שדות תצוגה והשלמת
        # `used_bytes` מכותרת partclone. קריאה-שינוי-כתיבה של אחד בלי השני
        # הייתה מוחקת את מה שהשני כתב (שינוי שם של המפעיל, למשל).
        self._write_lock = threading.Lock()

    def bind_invalid_reporter(self, reporter) -> None:
        """Report each rejected on-disk manifest once to the operator journal."""
        self._invalid_reporter = reporter

    def _report_invalid(self, path: Path, reason: str) -> None:
        key = (str(path), reason)
        if self._invalid_reporter is not None and key not in self._reported_invalid:
            self._reported_invalid.add(key)
            self._invalid_reporter(path, reason)

    def bind_defaults(self, provider) -> None:
        """מזרים את הצבעות ברירת המחדל מה-DB (`image_versions.pointers`)."""
        self._default_pointers = provider

    def defaults(self, images: dict[str, dict] | None = None) -> dict[str, str]:
        found = images if images is not None else self.scan()
        pointers = self._default_pointers() if self._default_pointers else {}
        return default_versions(found, pointers or {})

    def bind_locations(self, provider) -> None:
        """מזרים את רשימת המיקומים מה-DB. נקרא פעם אחת ב-create_runtime."""
        self._locations = provider

    #: תיקיות העבודה של השרת בתוך שורש הספרייה — קליטה (`.capture-<task>`)
    #: וייבוא (`.import-<token>`). מה שמונח בהן עדיין לא אומת, ולכן הן
    #: אינן חלק מהספרייה.
    WORK_AREA_PREFIX = "."

    def _in_work_area(self, path: Path, root: Path | None = None) -> bool:
        base = root if root is not None else self.root
        try:
            rel = path.relative_to(base)
        except ValueError:
            return False
        return any(part.startswith(self.WORK_AREA_PREFIX) for part in rel.parts[:-1])

    def _scan_root(self, root: Path, loc_id: str, loc_meta: dict) -> dict[str, dict]:
        """מניפסטים תקינים תחת שורש אחד. פגום מדולג, כפילות — אף אחד."""
        found: dict[str, dict] = {}
        ambiguous: set[str] = set()
        if not root.is_dir():
            return found
        for path in sorted(root.rglob("manifest.json")):
            if self._in_work_area(path, root):
                continue
            try:
                manifest = finite_json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError, RecursionError) as exc:   # #2447: גם JSON עמוק מדי
                log.warning("skipping unreadable manifest %s: %s", path, exc)
                self._report_invalid(path, f"unreadable JSON: {exc}")
                continue
            try:
                problem = self._validate(manifest)
            except Exception as exc:  # noqa: BLE001 — #2447: מניפסט אחד אינו מפיל את הספרייה
                log.exception("validating manifest %s crashed -- skipping it", path)
                problem = f"validation crashed: {type(exc).__name__}: {exc}"
            if problem:
                log.warning("skipping manifest %s: %s", path, problem)
                self._report_invalid(path, problem)
                continue
            image_id = manifest["id"]
            if image_id in found or image_id in ambiguous:
                log.warning("duplicate image id %s at %s -- serving neither", image_id, path)
                ambiguous.add(image_id)
                found.pop(image_id, None)
                continue
            manifest["_dir"] = str(path.parent)
            manifest["_location_id"] = loc_id
            manifest["_location_name"] = loc_meta.get("name") or loc_id
            manifest["_available"] = True
            manifest["_state_since"] = loc_meta.get("state_since") or ""
            found[image_id] = manifest
        return found

    def scan(self) -> dict[str, dict]:
        """כל המניפסטים התקינים, לפי id. פגום — מדולג עם אזהרה, לא מפיל.

        שדה לא ידוע במניפסט — מתעלמים, לפי המוסכמות הרוחביות.

        שני מצבים מדולגים בשלמותם, ומאותו טעם — אימג' שאיננו יודעים מה
        הוא לא יוצע לכיתה (עיקרון 5): מניפסט שיושב באזור עבודה, ומזהה
        שיותר מתיקייה אחת מצהירה עליו.

        #1066: מיקום `unreachable`/`disconnected` — האימג'ים האחרונים
        שנראו עליו נשארים ברשימה עם `_available=False` ("לא זמין", לא
        "חסר"). הדיסק הוא מקור האמת כשהוא נגיש; המטמון הוא מה שאין לו
        ייצוג טבעי כשהוא לא.
        """
        found: dict[str, dict] = {}
        ambiguous: set[str] = set()
        roots = self._location_roots()
        for loc in roots:
            if loc["available"]:
                chunk = self._scan_root(Path(loc["path"]), loc["id"], loc)
            else:
                chunk = {}
                for cached in loc.get("cached") or []:
                    if not isinstance(cached, dict) or "id" not in cached:
                        continue
                    item = dict(cached)
                    item["_location_id"] = loc["id"]
                    item["_location_name"] = loc.get("name") or loc["id"]
                    item["_available"] = False
                    item["_state_since"] = loc.get("state_since") or ""
                    item["_dir"] = None
                    chunk[item["id"]] = item
            for image_id, manifest in chunk.items():
                if image_id in found or image_id in ambiguous:
                    log.warning("duplicate image id %s -- serving neither", image_id)
                    ambiguous.add(image_id)
                    found.pop(image_id, None)
                    continue
                found[image_id] = manifest
        return found

    def _location_roots(self) -> list[dict]:
        if self._locations is None:
            return [{"id": "loc_local", "name": "מקומי", "path": self.root,
                     "available": True, "cached": [], "state_since": ""}]
        return list(self._locations() or [])

    @staticmethod
    def _validate(manifest: object, *, require_library_fields: bool = True) -> str | None:
        if not isinstance(manifest, dict):
            return "not an object"
        if manifest.get("schema") != 1:
            return f"unknown schema: {manifest.get('schema')!r}"
        required = REQUIRED_FIELDS if require_library_fields else ("family", "min_target_bytes", "partitions")
        for field in required:
            if field not in manifest:
                return f"missing field: {field}"
        if _unsafe_agent_string(manifest):
            return ("a string field contains a control or agent delimiter character,"
                    f" or the manifest nests deeper than {MANIFEST_MAX_DEPTH}")
        if require_library_fields and (not valid_image_id(manifest["id"])
                                       or not isinstance(manifest["name"], str)
                                       or not manifest["name"]):
            return "image id or name is malformed"
        # שני השדות שההחלטה "האם האימג' נכנס לכונן" נשענת עליהם. מניפסט
        # שהם פגומים בו נדחה כאן, ולא מגיע להשוואה שתשווה מחרוזת למספר.
        # #2420: `version` מוצג בקונסולה ("VM רץ", גרסאות). שלם מ-1, או חסר — לא
        # מחרוזת שמגיעה מספרייה של שרת משנה, משיתוף NAS או מארכיון ונכנסת ל-HTML.
        version = manifest.get("version")
        if version is not None and not (type(version) is int and version >= 1):
            return "version must be a whole number from 1"
        if manifest["family"] not in (256, 500):
            return f"family must be 256 or 500, not {manifest['family']!r}"
        if not (_whole(manifest["min_target_bytes"]) or 0) > 0:
            return "min_target_bytes must be a whole number of bytes"
        for field in ("source_disk_bytes", "total_compressed_bytes"):
            if field in manifest and _whole(manifest[field]) is None:
                return f"{field} must be a whole number of bytes"
        if manifest.get("scheme", "gpt") != "gpt" or manifest.get("sector_size", 512) != 512:
            return "only a GPT manifest with 512-byte sectors is supported"
        if not isinstance(manifest["partitions"], list) or not manifest["partitions"]:
            return "partitions must be a non-empty list"
        for field in ("disk_guid",):
            value = manifest.get(field)
            if value is not None and (not isinstance(value, str) or GUID_RE.fullmatch(value) is None):
                return f"{field} must be a canonical GUID"
        indexes: set[int] = set()
        geometry: list[tuple[int, int, int]] = []
        for part in manifest["partitions"]:
            for field in REQUIRED_PARTITION_FIELDS:
                if not isinstance(part, dict) or field not in part:
                    return f"partition missing field: {field}"
            index = _whole(part["index"])
            if index is None or not 1 <= index <= LVM_LAST_INDEX or index in indexes:   # #3627: 129.. are LV streams (lvm_manifest.py)
                return f"partition index must be unique and between 1 and 128 (an LVM volume: up to {LVM_LAST_INDEX}): {part['index']!r}"
            indexes.add(index)
            # #2447: list/dict אינם hashable — `in set` זרק TypeError במקום להחזיר סיבה.
            if (not isinstance(part.get("role"), str) or not isinstance(part.get("fs"), str)
                    or part["role"] not in PARTITION_ROLES or part["fs"] not in FILESYSTEMS):
                return f"partition {index} has an unsupported role or filesystem"
            for field in ("type_guid", "unique_guid"):
                value = part.get(field)
                if field == "type_guid" or value not in (None, ""):
                    if not isinstance(value, str) or GUID_RE.fullmatch(value) is None:
                        return f"partition {index} has malformed {field}"
            uuid = part.get("uuid")
            if uuid not in (None, "") and (not isinstance(uuid, str) or UUID_RE.fullmatch(uuid) is None):
                return f"partition {index} has malformed uuid"
            attrs = part.get("attrs")
            if attrs not in (None, "") and (not isinstance(attrs, str) or ATTRS_RE.fullmatch(attrs) is None):
                return f"partition {index} has malformed attrs"
            used = part.get("used_bytes")
            size = _whole(part.get("size_bytes"))
            if used is not None and (_whole(used) is None or size is None or used > size):
                return f"partition {index} has malformed used_bytes"
            if not isinstance(part.get("expandable", False), bool):
                return f"partition {index} has malformed expandable flag"
            if not isinstance(part.get("system", False), bool):   # #1875: "is the system" decides min-free
                return f"partition {index} has malformed system flag"
            for field in ("role", "fs", "file", "sha256", "unique_guid", "uuid", "attrs"):
                value = part.get(field)
                if isinstance(value, str) and any(ord(ch) < 32 or ch in "|" for ch in value):
                    return f"partition {index} field {field} contains a control or delimiter character"
            if carries_a_stream_file(part) and not has_sha256(part):
                return f"partition {part['index']} has malformed sha256"
            if carries_a_stream_file(part) and not safe_partition_filename(part.get("file")):
                return f"partition {part['index']} has an unsafe file name"
            problem = unread_ranges_problem(part)   # #2527: the map of a partial image, validated like the rest
            if problem:
                return problem
            if not has_partition_geometry(part):
                return (f"partition {part.get('index')!r} has malformed geometry:"
                        " start_sector and size_bytes must both be positive")
            start = part["start_sector"] * 512
            end = start + part["size_bytes"]
            if part["size_bytes"] % 512 or (end > manifest["min_target_bytes"] and not is_virtual(part)):
                return f"partition {index} geometry is outside the target disk or not sector-aligned"
            if not is_virtual(part):   # #3627: an LV row's start is relative to its PV, not a place on the disk
                geometry.append((start, end, index))
            # מי שפטור מקובץ הוא **`fs == "swap"`**, ולא `role == "swap"`:
            # הסוכן מחליט לפי `fs` בלבד, ורשומה ששני השדות אינם מסכימים
            # בה עברה כאן בשלמותה והגיעה שם ל-`mkswap` (#424). מחיצה
            # שאינה swap ובלי קובץ היא מניפסט פגום, ונפסלת בשמה —
            # עיקרון 6: פגום נתפס כאן, לא מול כיתה.
            if not carries_a_stream_file(part) and part.get("fs") != "swap":
                return (f"partition {part['index']} ({part.get('fs')}) has no file,"
                        " and only a swap partition may have none")
        if not streamed_partitions(manifest):
            return "no partition carries data"
        problem = lvm_problem(manifest)   # #3627
        if problem:
            return problem
        problem = partial_problem(manifest)   # #2527
        if problem:
            return problem
        ordered = sorted(geometry)
        if any(right[0] < left[1] for left, right in zip(ordered, ordered[1:])):
            return "partition geometry overlaps"
        return None

    def get(self, image_id: str) -> dict | None:
        return self.scan().get(image_id)

    def file_path(self, image_id: str, filename: str) -> Path | None:
        """הנתיב לקובץ מחיצה — רק אם המניפסט מכריז עליו בדיוק בשם הזה.

        #86: גם עדכון ה-UEFI db החתום שמגיע עם האימג' (`db_update.file`) — אותו כלל: מוצהר בשמו
        המדויק, בתוך התיקייה, בלי קישור סמלי. ה-sha256 והחתימה נבדקים בסוכן לפני כל כתיבה."""
        manifest = self.get(image_id)
        if manifest is None:
            return None
        if not manifest.get("_dir") or not manifest.get("_available", True):
            return None
        declared = {part["file"] for part in streamed_partitions(manifest)}
        db_update = manifest.get("db_update")
        if isinstance(db_update, dict) and isinstance(db_update.get("file"), str):
            declared.add(db_update["file"])
        if filename not in declared:
            return None
        return guarded_image_path(manifest["_dir"], filename)

    def unmarked_images(self, min_free_gb: int) -> list[dict]:
        """#1896: האימג'ים שמסך מחשב הבנייה ומסך המשכפל מציגים "לא נבדק" עם
        סימון C: — ברירת המחדל של כל שושלת, זמינים, שאפשר לסמן בהם ועוד לא
        סומנו. רק כשהכלל דלוק (`min_free_gb` > 0): כבוי — הם כבר מוצעים."""
        from server.library.minfree import candidates_view, unmarked   # minfree ← images
        if min_free_gb <= 0:
            return []
        scanned = self.scan()
        chosen = set(self.defaults(scanned).values())
        return sorted(({"id": iid, "name": m["name"], "folder": m.get("folder", ""),
                        "candidates": candidates_view(m)}
                       for iid, m in scanned.items()
                       if iid in chosen and m.get("_available", True) and unmarked(m)),
                      key=lambda item: item["id"])

    def allowed_for_disks(self, disks: list[dict] | None, min_free_gb: int = 0) -> list[str]:
        """מזהי האימג'ים שמתאימים לדיסקים שדווחו ב-hello.

        **הכרעה אחת, לפי הגודל בלבד** (#1863, הכרעת נדב 20/10): אימג' מוצע
        כשהוא נכנס לדיסק הפנימי הגדול ביותר — `required_bytes` (#82) ועוד
        `min_free_gb` פנויים במחיצת המערכת (#1354, `min_disk_bytes`). זו
        אותה הכרעה ש-`room.fit_refusal` עושה מול המגירה שנבחרה: אימג' שנכנס
        לחלק מהמגירות מוצע, והמגירה הקטנה מדי נדחית בפתיחת הסבב.

        `family` (256/500) **אינה מסננת יותר** — היא תווית תצוגה. מאז הכיווץ
        (#1171) אימג' "500" נכנס לדיסק 256, והמשפחה הסתירה אותו ממסך
        המשכפל וממחשב הבנייה בזמן שהקונסולה אישרה אותו.

        דרישה שאינה ניתנת לקביעה (`None`) — לא מוצע (עיקרון 5). הסוכן רק
        מציג, הוא לא מסנן בעצמו (כלל ממשק 3).
        """
        # ייבוא מקומי: minfree ← imagefit ← images. במעלה הקובץ זה מעגל.
        from server.library.minfree import min_disk_bytes
        scanned = self.scan()
        # #1334: למכונה מוצעת **ברירת המחדל** של כל שושלת בלבד — סבב חדש
        # מקבל את הגרסה העדכנית (או זו שנקבעה); סבב פתוח ממשיך עם המזהה
        # שלו, כי הוא נשמר בסבב ולא נבחר מכאן.
        chosen = set(self.defaults(scanned).values())
        # #2533: אימג' שאינו מופץ (פורמט ישן, אינדקס שאינו תואם) אינו מוצע למכונה —
        # הפתיחה שלו הייתה מסורבת. הקונסולה מציגה אותו, עם התווית והסיבה.
        images = {iid: m for iid, m in scanned.items()
                  if m.get("_available", True) and iid in chosen and format_problem(m) is None}
        if not disks:
            return sorted(images)
        internal = [
            d.get("size_bytes", 0)
            for d in disks
            if isinstance(d, dict) and not d.get("removable", False)
        ]
        if not internal:
            return []
        biggest = max(internal)
        allowed = []
        for image_id, manifest in images.items():
            need = min_disk_bytes(manifest, min_free_gb)
            if need is None:
                # לא ידענו לחשב כמה הוא צריך — לא מציעים אותו (עיקרון 5).
                log.warning("skipping %s: its size requirement is unknown", image_id)
                continue
            if need <= biggest:
                allowed.append(image_id)
        return sorted(allowed)

    def public_list(self, min_free_gb: int = 0) -> list[dict]:
        """מה שהקונסולה מציגה — בלי נתיבי דיסק פנימיים.

        הסדר בתוך תיקייה: קודם `sort` (שהקונסולה עורכת), ואז שם.
        `min_free_gb` (#1354) — ההגדרה, כדי ש"נכנס לדיסק מ-X" יכלול אותה.
        """
        # ייבוא מקומי: minfree ← imagefit ← images. במעלה הקובץ זה מעגל.
        from server.library.minfree import candidates_view, markable, min_disk_bytes, unchecked, unmarked
        result = []
        scanned = self.scan()
        chosen = set(self.defaults(scanned).values())
        latest = latest_versions(scanned)
        for manifest in scanned.values():
            fmt_code, fmt_reason = format_problem(manifest) or (None, None)
            newest = latest[lineage_of(manifest)]
            result.append(
                {
                    "id": manifest["id"],
                    "name": manifest["name"],
                    "description": manifest.get("description", ""),
                    # #1682 (נדב 14/11, אפשרות ב'): בונים מחדש את ה-initramfs של הלינוקס רק אם המפעיל ביקש. רק `true` מפורש
                    "fix_linux_boot": manifest.get("fix_linux_boot") is True,
                    "folder": manifest.get("folder", ""),
                    "sort": manifest.get("sort", 10**9),
                    "family": manifest["family"],
                    "os": image_os(manifest),
                    "created": manifest.get("created", ""),
                    # #2551: "עודכן" = הגרסה האחרונה בשושלת (לא הנקלטת); `updated_origin`
                    # "vm" = היא נשמרה מעדכון ב-VM, אחרת "capture".
                    "updated": newest.get("created", ""),
                    "updated_origin": "vm" if newest.get("origin") == "vm" else "capture",
                    "source_disk_bytes": manifest.get("source_disk_bytes"),
                    # #953: "נכנס לדיסק מ-X" — הדרישה **הנגזרת** (`required_bytes`,
                    # מה שבדיקה 2.7 אוכפת), לא השדה הגולמי; None = לא ניתן לקבוע.
                    # #1354: כולל המינימום הפנוי במחיצת המערכת; None גם כשה-
                    # `used_bytes` שלה לא נמדד. `layout_bytes` — הפריסה לבדה.
                    "min_target_bytes": min_disk_bytes(manifest, min_free_gb),
                    "layout_bytes": required_bytes(manifest),
                    "min_free_gb": min_free_gb,
                    # #1494: הכלל אינו ניתן לבדיקה (`used_bytes` של מחיצת
                    # המערכת לא נמדד) — הסוכן יסרב בכל מגירה. מחרוזת הסוכן, או None.
                    "min_free_unchecked": unchecked(manifest, min_free_gb),
                    # #1896: המחיצות שאפשר לסמן ביניהן את C: ([] = אין בין מה
                    # לבחור, או שהקליטה סימנה), ו"לא נבדק" עד שמסמנים.
                    "system_candidates": candidates_view(manifest) if markable(manifest) else [],
                    "system_unmarked": unmarked(manifest),
                    "used_bytes": used_bytes_total(manifest),
                    "total_compressed_bytes": manifest.get("total_compressed_bytes", 0),
                    "partitions": len(manifest.get("partitions") or []),
                    # #1012: מסך התחנה צריך להציג את בחירת ההרחבה, אבל
                    # הקיוסק אינו חושף את manifest endpoint בוילן. רק השדות
                    # הדרושים לתצוגה נוסעים בתשובת הקונסולה המאומתת.
                    "expand_partitions": [
                        {key: part.get(key) for key in
                         ("index", "role", "size_bytes", "expandable")}
                        for part in (manifest.get("partitions") or [])
                        if isinstance(part, dict) and part.get("role") in ("windows", "linux")
                    ],
                    # #1066: באיזה מיקום האימג' יושב, והאם המיקום נגיש.
                    "location_id": manifest.get("_location_id") or "loc_local",
                    "available": manifest.get("_available", True),
                    # #1334: גרסאות — השושלת, מספר הגרסה, והאם היא ברירת המחדל.
                    "lineage": lineage_of(manifest),
                    "version": version_of(manifest),
                    "is_default": manifest["id"] in chosen,
                    # #2053: התג "מצב שינה" נגזר מהשדה הקיים (#2213) — כמו שהוא;
                    # None = השדה חסר, ואז אין תג (לא טענה שהמקור לא היה מושהה).
                    "src_unhib": manifest.get("src_unhib"),
                    # #1840: מחיצות BitLocker שנקלטו גולמי — התג והשורה הכתומה בהפצה.
                    "bitlocker": [part.get("index") for part in (manifest.get("partitions") or [])
                                  if isinstance(part, dict) and part.get("fs") == "BitLocker"],
                    # #2533: למה האימג' אינו מופץ — קוד (`legacy_format`, `index_mismatch`)
                    # והנוסח להצגה; None/None = מופץ.
                    "format_problem": fmt_code,
                    "format_reason": LEGACY_FORMAT_LABEL if fmt_code == LEGACY_FORMAT else fmt_reason,
                    # #2972: מחיצות NTFS לא עקביות שנקלטו בלי כיווץ — תג כתום, לא חוסם.
                    "ntfs_inconsistent": ntfs_inconsistent_parts(manifest),
                    # #2527: אימג' חלקי (הכרעת נדב 02/12) — [{index, ranges, unread_bytes}], [] = שלם או לא נרשם.
                    "partial": partial_parts(manifest),
                }
            )
        return sorted(result, key=lambda m: (m["folder"], m["sort"], m["name"]))

    EDITABLE_FIELDS = ("name", "description", "folder", "sort", "fix_linux_boot")

    def write_meta(self, image_id: str, changes: dict) -> bool:
        """עריכת שדות תצוגה במניפסט — שם, תיאור, תיקייה, סדר.

        הדיסק הוא מקור האמת, ולכן העריכה נכתבת ל-manifest.json עצמו,
        אטומית (קובץ זמני + replace). שדות שאינם ברשימה — נדחים.
        """
        manifest = self.get(image_id)
        if manifest is None:
            return False
        if not manifest.get("_dir") or not manifest.get("_available", True):
            raise ValueError("האימג' לא זמין — המיקום אינו נגיש")
        path = Path(manifest["_dir"]) / "manifest.json"
        with self._write_lock:
            return self._write_meta_locked(path, changes)

    def _write_meta_locked(self, path: Path, changes: dict) -> bool:
        raw = json.loads(path.read_text(encoding="utf-8"))
        for key, value in changes.items():
            if key not in self.EDITABLE_FIELDS:
                raise ValueError(f"השדה {key} אינו ניתן לעריכה")
            # `folder` ריק לגיטימי — אימג' שאינו בתיקייה. `name` ריק
            # אינו: אימג' בלי שם אינו ניתן לבחירה במסך התחנה, והוא
            # היה עובר כאן בשקט כי התנאי הקודם דילג על ערך ריק.
            if key == "name" or (key == "folder" and value not in (None, "")):
                # #138: כאן עוברים גם `PUT /images/{id}` וגם שינוי שם
                # תיקייה, ששניהם כותבים דרך write_meta.
                value = validate_display_name(
                    str(value), "שם האימג'" if key == "name" else "שם התיקייה")
            if key == "fix_linux_boot" and not isinstance(value, bool):
                # #1682: מתג, לא ערך. "1" / "false" / None אינם החלטה של מפעיל, ולא נכתבים כמו שהם
                raise ValueError("fix_linux_boot חייב להיות true או false")
            raw[key] = value
        _replace_json(path, raw)
        return True

    def write_course_class(self, image_id: str, group_id: str) -> bool:
        """#397: העברת קורס לכיתה אחרת — כותב `machine_group` במניפסט (עיקרון 3).

        רק לאימג' שיש לו קשירה שלמה למקום; אימג' חופשי או קשור-MAC אינו מקבל
        כיתה, כי `bound_place` היה הופך אותו לקשור-למקום בלי שהמפעיל החליט."""
        manifest = self.get(image_id)
        if manifest is None or bound_place(manifest) is None:
            return False
        if not manifest.get("_dir") or not manifest.get("_available", True):
            raise ValueError("האימג' לא זמין — המיקום אינו נגיש")
        path = Path(manifest["_dir"]) / "manifest.json"
        with self._write_lock:
            raw = json.loads(path.read_text(encoding="utf-8"))
            raw[MACHINE_GROUP] = group_id
            _replace_json(path, raw)
        return True

    #: #1494: המקור של `used_bytes` שלא נמדד בקליטה אלא נגזר אחריה.
    USED_BYTES_SOURCES = ("partclone_header",)

    def record_used_bytes(self, image_id: str, values: dict[int, int], source: str) -> list[int]:
        """משלים `used_bytes` למחיצות שלא נמדדו בקליטה (#1494) — ורק להן.

        `values` = {index: בייטים}. נכתב ל-manifest.json עצמו (עיקרון 3: הדיסק
        הוא מקור האמת, והסוכן קורא את `used_bytes` מהמניפסט שהשרת מגיש),
        אטומית, ולצד כל ערך `used_bytes_source` — ערך נגזר אינו מתחזה למדידה.
        מחיצה שכבר יש לה `used_bytes` אינה נדרסת. מניפסט שהשינוי היה הופך
        לפסול בעיני `_validate` (למשל `used_bytes` גדול מהמחיצה) — אינו נכתב
        כלל, כי אימג' פסול נעלם מהספרייה. מחזיר את האינדקסים שנכתבו.
        """
        if source not in self.USED_BYTES_SOURCES:
            raise ValueError(f"unknown used_bytes source: {source}")
        manifest = self.get(image_id)
        if manifest is None or not manifest.get("_dir") or not manifest.get("_available", True):
            return []
        path = Path(manifest["_dir"]) / "manifest.json"
        with self._write_lock:
            raw = json.loads(path.read_text(encoding="utf-8"))
            written = []
            for part in raw.get("partitions") or []:
                if not isinstance(part, dict) or part.get("used_bytes") is not None:
                    continue
                index = _whole(part.get("index"))
                value = values.get(index) if index is not None else None
                if _whole(value) is None:
                    continue
                part["used_bytes"] = value
                part["used_bytes_source"] = source
                written.append(index)
            if not written:
                return []
            problem = self._validate(raw)
            if problem:
                log.warning("not recording used_bytes for %s: %s", image_id, problem)
                return []
            _replace_json(path, raw)
            return sorted(written)

    def record_system_partition(self, image_id: str, index: object, *,
                                only_unmarked: bool = False) -> str | None:
        """#1896 (הכרעת נדב 22/10): מסמן איזו מחיצה היא C: — `"system": true` ועמו
        `"system_source": "operator"` — באימג' ישן שהקליטה לא סימנה בו, ושתי
        מחיצות ה-windows שלו (או ה-linux, #1899) אינן ניתנות להבחנה. נכתב
        ל-manifest.json עצמו (עיקרון 3: הסוכן והשרת קוראים אותו סימון), **אטומית
        ועמיד** (`write_atomic`, #1908). `only_unmarked` — המשכפל: רק אימג' שעוד
        לא סומן; שינוי סימון — מהקונסולה. מחזיר `None`, או את הסיבה שלא נכתב."""
        from server.library.minfree import OPERATOR, markable, system_candidates  # minfree ← images
        if isinstance(index, bool) or not isinstance(index, int):
            return "לא נבחרה מחיצה"
        manifest = self.get(image_id)
        if manifest is None or not manifest.get("_dir") or not manifest.get("_available", True):
            return "האימג' לא נמצא בספרייה, או שהמיקום שלו אינו נגיש"
        path = Path(manifest["_dir"]) / "manifest.json"
        with self._write_lock:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not markable(raw):
                return "באימג' הזה אין מחיצות לבחור ביניהן, או שהקליטה כבר סימנה את מחיצת המערכת"
            parts = [p for p in raw.get("partitions") or [] if isinstance(p, dict)]
            if only_unmarked and any(p.get("system") is True for p in parts):
                return "מחיצת המערכת באימג' הזה כבר סומנה — שינוי מהקונסולה"
            allowed = [_whole(p.get("index")) for p in system_candidates(raw)]
            if index not in allowed:
                return f"מחיצה {index} אינה אחת המחיצות לבחירה ({', '.join(map(str, allowed))})"
            for part in parts:
                if _whole(part.get("index")) == index:
                    part["system"], part["system_source"] = True, OPERATOR
                else:
                    part.pop("system", None)
                    part.pop("system_source", None)
            problem = self._validate(raw)
            if problem:
                log.warning("not recording the system partition of %s: %s", image_id, problem)
                return f"המניפסט לא נשמר: {problem}"
            write_atomic(path, json.dumps(raw, ensure_ascii=False, indent=2))
        return None

    #: #1805/#1864: חתיכה של זרם הנתונים שהרשימה מגבבת — RB_CHUNK של fanout.c.
    READBACK_CHUNK_BYTES = 4 * 1024 * 1024

    def record_index(self, image_id: str, values: dict) -> list[int]:
        """רושם את מה שהשרת גזר מקובצי המחיצות של אימג' בפורמט 2 (#2533).

        `values` = {index: ערך} מ-`readbackhash.derive`. ערך הוא אחד משניים:

        * `{"index": טקסט האינדקס, "list": רשימת ה-readback, "list_xxh64": …,
          "bytes": אורך זרם הנתונים}` — האינדקס שנגזר **תואם** ל-`index_xxh64`
          שבמניפסט. קודם קובץ האינדקס ליד קובץ המחיצה (`<file>.idx`, אטומית), ורק
          אז המניפסט: `readback_xxh64`, `readback_chunks`, `readback_bytes`,
          `readback_chunk_bytes` — הסוכן קורא את המניפסט שהשרת מגיש (עיקרון 3).
        * `{"error": סיבה}` — האינדקס שנגזר **אינו** זה שהקליטה חתמה עליו. נרשם
          `index_error` במחיצה, ו-`format_problem` מסרב להפיץ את האימג' בשמו.

        ערך שאינו עקבי (רשימה שאינה שורות של 16 ספרות hex, מספר שורות שאינו
        תואם את הבייטים, בייטים מעל `size_bytes`) אינו נכתב: הסוכן היה מכשיל
        עליו מגירות תקינות. מניפסט שהשינוי היה פוסל — לא נכתב כלל. מחזיר את
        האינדקסים שנכתבו."""
        manifest = self.get(image_id)
        if manifest is None or not manifest.get("_dir") or not manifest.get("_available", True):
            return []
        return self._record_index_in(Path(manifest["_dir"]), values)

    def record_index_staged(self, folder: Path, values: dict) -> list[int]:
        """#3502: אותה רישום, בתיקיית הביניים של קליטה -- **לפני** שהאימג' נכנס לספרייה. המניפסט שם עוד
        בלי שדות הספרייה (`id`, `name`...), ולכן נבדק כמו ש-`capture.manifest_problem` בודק אותו."""
        return self._record_index_in(Path(folder), values, staged=True)

    def _record_index_in(self, folder: Path, values: dict, *, staged: bool = False) -> list[int]:
        path = folder / "manifest.json"
        with self._write_lock:
            raw = json.loads(path.read_text(encoding="utf-8"))
            written = []
            for part in raw.get("partitions") or []:
                if not isinstance(part, dict):
                    continue
                index = _whole(part.get("index"))
                value = values.get(index) if index is not None else None
                if not isinstance(value, dict):
                    continue
                error = value.get("error")
                if isinstance(error, str) and error:
                    part["index_error"] = error[:300]
                    written.append(index)
                    continue
                text, listing, xxh = value.get("index"), value.get("list"), value.get("list_xxh64")
                count = _whole(value.get("bytes"))
                size = _whole(part.get("size_bytes"))
                lines = listing.splitlines() if isinstance(listing, str) else None
                chunk = self.READBACK_CHUNK_BYTES
                if lines is None or not isinstance(text, str) or count is None or size is None \
                        or count > size or len(lines) != (count + chunk - 1) // chunk \
                        or any(_HEX16.fullmatch(x) is None for x in lines) \
                        or not (isinstance(xxh, str) and _HEX16.fullmatch(xxh) is not None):
                    continue
                base = guarded_image_path(folder, part.get("file"))
                if base is None:
                    continue
                b3, b3_hash = value.get("b3"), value.get("b3_hash")
                b3_ok = (isinstance(b3, bytes) and len(b3) == 32 * len(lines) and isinstance(b3_hash, str)
                         and _HEX64.fullmatch(b3_hash) is not None)
                write_atomic(base.with_name(base.name + ".idx"), text, encoding="ascii")
                if b3_ok and isinstance(b3, bytes):   # #3332: the list first, then the manifest that names it
                    write_atomic(base.with_name(base.name + ".b3"), b3)
                    part["chunk_b3"] = b3_hash
                part.update({"readback_xxh64": xxh, "readback_chunks": len(lines),
                             "readback_bytes": count, "readback_chunk_bytes": chunk})
                part.pop("index_error", None)
                written.append(index)
            if not written:
                return []
            problem = self._validate(raw, require_library_fields=not staged)
            if problem:
                log.warning("not recording the index for %s: %s", folder, problem)
                return []
            _replace_json(path, raw)
            return sorted(written)

    def delete(self, image_id: str) -> bool:
        """מוחק את תיקיית האימג' כולה. האישור בהקלדת שם — אצל הקורא."""
        manifest = self.get(image_id)
        if manifest is None:
            return False
        if not manifest.get("_dir") or not manifest.get("_available", True):
            return False
        # #3125 (A-DSK-25): the biggest delete the server does (tens of GB) says bytes, files and how long it took;
        # the numbers are read BEFORE it (after it there is nothing to read), and `removed` is read back after.
        folder = manifest["_dir"]
        size, files = size_before(folder)
        with touch.timed("image delete", bytes=size, files=files) as seen:
            shutil.rmtree(folder)
            seen["removed"] = str(not os.path.lexists(folder)).lower()
        return True
