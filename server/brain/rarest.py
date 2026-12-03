"""#3497 / #3568, פרוסה ראשונה, **במצב צל ולא מחוברת לזרם**: מי תורם למי, לפי rarest-first ולפי בריאות התורם.

פונקציה טהורה אחת (`plan`). היא לא נקראת מאף מקום בשרת, לא קוראת DB ולא כותבת דבר; החיווט שלה נכנס רק אחרי
המסמך `docs/design/p2p-repair-3497.md` ואחרי שנדב מאשר. היחידה כאן היא **חתיכה** (4MiB, כמו `peer.py`).

הכלל (דו-שלבי, כמו Dragonfly: המוח מצמצם, המשכפל מבצע):

1. **סדר:** לכל משכפל חסר, החתיכות שחסרות לו לפי מספר המחזיקים בהן (`holders`), הנדירה קודם; בתיקו, מספר חתיכה עולה
   (כתיבה רציפה לדיסק).
2. **תורם:** לחתיכה, מבין המחזיקים הכשרים, הציון הגבוה. תורם **ראשי** ו**גיבוי**. אין מחזיק כשר = לשרת (`server`).
3. **חלון:** לכל משכפל חסר לא יותר מ-`WINDOW_CHUNKS` חתיכות בבת אחת, ולכל תורם לא יותר מ-`WINDOW_CHUNKS` בסך הכול.
4. **endgame:** משכפל שנשארו לו `ENDGAME_TAIL` חתיכות או פחות מקבל לכולן בקשה כפולה (`double`).

**כשר:** ה-announce האחרון שלו טרי (`HEALTH_TTL_S`), הכתיבה שלו לא מפגרת, והוא לא המשכפל החסר עצמו. **עיקרון 5:** אות שלא
נמדד (`None`) נותן **אפס** נקודות, לא "תקין". כשל אחרון (`fail_age_s`) מוריד את הציון בחצי למשך `FAIL_QUIET_S`.
"""

from __future__ import annotations

from dataclasses import dataclass

Ranges = tuple[tuple[int, int], ...]

#: ספים -- כולם `estimate` בקטלוג (T-P2P-*): ערכי התחלה מהתכנון, לא מדידה. הברזל קובע (needs:metal).
WINDOW_CHUNKS = 8           # חתיכות בבת אחת למשכפל חסר ולתורם (32MiB)
HEALTH_TTL_S = 6            # announce ישן מזה = לא כשר (הדיווח כל 2 ש': שלושה שהוחמצו)
FAIL_QUIET_S = 60           # כשל אחרון מוריד ציון בחצי עד כאן
FAIL_FACTOR = 0.5
ENDGAME_TAIL = 8            # חתיכות אחרונות שמקבלות בקשה כפולה
W_LOAD = 0.5                # משקלות הציון; הסכום 1.0
W_SUCCESS = 0.3
W_DISK = 0.2
BACKLOG_MAX = 8 * 1024 * 1024   # כמו ה-8MiB של משוב הקצב (`trident.md` סעיף 5): מעליו הכתיבה שלו מפגרת


@dataclass(frozen=True)
class Donor:
    """מה שהמוח יודע על משכפל שמחזיק חתיכות. ``None`` = לא נמדד."""
    mac: str
    have: Ranges                        # חתיכות שנכתבו ונבדקו (ledger)
    announce_age_s: float | None        # כמה זמן מאז ה-announce האחרון
    load: float | None = None           # 0..1: כמה מהחלון/הקצב שלו תפוס
    ok: int = 0                         # העלאות שהצליחו בגל
    bad: int = 0
    disk_ok: bool | None = None         # בריאות הדיסק (SMART/צבע)
    backlog_bytes: int | None = None    # כתיבה ממתינה שלו
    fail_age_s: float | None = None     # זמן מאז כשל אחרון כתורם; None = לא נכשל


@dataclass(frozen=True)
class Pick:
    target: str
    chunks: Ranges                      # טווחים סגורים של חתיכות רצופות עם אותו ראשי/גיבוי
    primary: str                        # mac, או "server"
    backup: str | None
    rarity: int                         # כמה משכפלים מחזיקים בחתיכה הראשונה בטווח
    double: bool = False


def holds(ranges: Ranges, k: int) -> bool:
    return any(lo <= k <= hi for lo, hi in ranges)


def expand(ranges: Ranges) -> list[int]:
    return [k for lo, hi in ranges for k in range(lo, hi + 1)]


def eligible(d: Donor, target: str) -> bool:
    return (d.mac != target and d.announce_age_s is not None and d.announce_age_s <= HEALTH_TTL_S
            and d.backlog_bytes is not None and d.backlog_bytes <= BACKLOG_MAX)


def score(d: Donor) -> float:
    total = d.ok + d.bad
    s = (W_LOAD * (1 - min(max(d.load, 0.0), 1.0)) if d.load is not None else 0.0) \
        + (W_SUCCESS * d.ok / total if total else 0.0) \
        + (W_DISK if d.disk_ok else 0.0)
    return s * FAIL_FACTOR if d.fail_age_s is not None and d.fail_age_s < FAIL_QUIET_S else s


def plan(needs: dict[str, Ranges], donors: list[Donor]) -> list[Pick]:
    """(מה חסר לכל משכפל, מה שהתורמים יודעים) -> `Pick`-ים. דטרמיניסטי: מיון לפי mac ומספר חתיכה."""
    used: dict[str, int] = {}
    picks: list[Pick] = []
    for target in sorted(needs):
        want = expand(needs[target])
        rarity = {k: sum(1 for d in donors if d.mac != target and holds(d.have, k)) for k in want}
        rows: list[tuple[int, str, str | None, int]] = []
        for k in sorted(want, key=lambda k: (rarity[k], k)):
            if len(rows) >= WINDOW_CHUNKS:
                break
            ranked = sorted((d for d in donors if eligible(d, target) and holds(d.have, k)
                             and used.get(d.mac, 0) < WINDOW_CHUNKS),
                            key=lambda d: (-score(d), d.mac))
            if not ranked:
                rows.append((k, "server", None, rarity[k]))
                continue
            used[ranked[0].mac] = used.get(ranked[0].mac, 0) + 1
            rows.append((k, ranked[0].mac, ranked[1].mac if len(ranked) > 1 else None, rarity[k]))
        tail = len(want) <= ENDGAME_TAIL
        for k, primary, backup, r in rows:       # לפי עדיפות, לא לפי מספר: זה הסדר שהמשכפל מבצע
            last = picks[-1] if picks else None
            if (last and last.target == target and last.primary == primary and last.backup == backup
                    and last.chunks[-1][1] + 1 == k and last.double == tail):
                picks[-1] = Pick(target, last.chunks[:-1] + ((last.chunks[-1][0], k),), primary, backup,
                                 last.rarity, tail)
            else:
                picks.append(Pick(target, ((k, k),), primary, backup, r, tail))
    return picks
