"""#4440 (אפיק #3653, N1): RTT ושידורים חוזרים של רשת ההפצה, **פסיבית**: מונים שהקרנל ממילא מחזיק, בלי תנועה ובלי זמן לגל.

**מה נקרא (שני מקורות, שניהם קריאה בלבד):**
- `/proc/net/snmp` (`Tcp: RetransSegs`): מונה מצטבר של כל מקטעי ה-TCP ששודרו מחדש בשרת. ``retransmits`` = **ההפרש מהקריאה הקודמת
  בתהליך**, ולכן הקריאה הראשונה אחרי עליית השרת היא "לא נמדד" (אין ממה להחסיר), לא אפס. ההפרש כולל את כל ה-TCP של השרת, לא רק
  הורדות הגל (המכונה היא שרת ייעודי), והחלון הוא מאז הקריאה הקודמת -- לא מאז תחילת הגל.
- `ss -ti` על חיבורי ה-HTTP הקיימים ממילא (`sport = :<port>`): שדה `rtt:<ממוצע>/<סטייה>` לכל חיבור, והחציון שלהם. כשאין חיבור
  פעיל ברגע הקריאה (אין הורדה) -- **אין RTT**, ``None``; לא מפעילים ping ולא פותחים חיבור כדי למדוד.

**מה לא נעשה:** chunkcast הוא UDP בלי בקשת שידור חוזר (`agent/chunkcast.c`), ולכן אין "שידורים חוזרים" שלו: הנתון הזה הוא של ה-HTTP
(ההשלמה וההורדות) בלבד, והוא נקרא כך. אין בדיקת תפוקה לפני הגל (הכרעת נדב, N2).

**⚠️ לא נמדד = ``None``, לעולם לא 0** (עיקרון 5): קובץ חסר (ווינדוס), `ss` חסר או שנתקע, פלט שלא מפוענח, מונה שירד (איתחול
מונים) -- כולם ``None``. הקריאה אינה זורקת.
"""

from __future__ import annotations

import logging
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Callable

from server.brain import planes
from server.core import ports as product_ports   # #3871: the one place a port is named

log = logging.getLogger("imagesrv.brain")

PROC = Path("/proc")
#: כמה זמן `ss` רשאי לרוץ. הוא קורא את טבלת החיבורים בקרנל (מילי-שניות); תקרה כדי שלא יתקע את פקודת השליחה. הערכה.
SS_TIMEOUT_S = 1.0
_RTT = re.compile(r"\brtt:([0-9]+(?:\.[0-9]+)?)/")

_lock = threading.Lock()
_last: int | None = None        #: RetransSegs of the previous read in this process


@dataclass(frozen=True)
class Reading:
    rtt_ms: float | None            #: median of the open HTTP connections' RTT; None = no connection, or not read
    retransmits: int | None         #: TCP segments retransmitted since the previous read; None = not read, or the first read
    connections: int                #: how many connections the RTT is the median of (0 = none)
    took_ms: float | None = None    #: #4440: how long this reading took, wall clock -- the most it can add to the wave (None = not timed)


def parse_ss(text: str) -> list[float]:
    """RTT במילי-שניות של כל חיבור בפלט `ss -ti`. שורה בלי `rtt:` מדולגת; ערך שאינו חיובי אינו מדידה."""
    out = []
    for match in _RTT.finditer(text or ""):
        value = float(match.group(1))
        if value > 0:
            out.append(value)
    return out


def parse_retrans(snmp: str) -> int | None:
    """`RetransSegs` מהקטע `Tcp:` של `/proc/net/snmp` (שורת כותרות ושורת ערכים). ``None`` כשאינו נקרא."""
    rows = [line.split() for line in (snmp or "").splitlines() if line.startswith("Tcp:")]
    if len(rows) < 2 or "RetransSegs" not in rows[0]:
        return None
    try:
        value = int(rows[1][rows[0].index("RetransSegs")])
    except (IndexError, ValueError):
        return None
    return value if value >= 0 else None


def _ss(port: int) -> str | None:
    try:
        done = subprocess.run(["ss", "-ti", "-n", "state", "established", f"( sport = :{int(port)} )"],
                              capture_output=True, text=True, timeout=SS_TIMEOUT_S, check=False,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return done.stdout if done.returncode == 0 else None


def _snmp(proc: Path) -> str | None:
    try:
        return (Path(proc) / "net" / "snmp").read_text(encoding="ascii", errors="replace")
    except OSError:
        return None


def forget() -> None:
    """לבדיקות: התהליך מתחיל בלי קריאה קודמת."""
    global _last
    with _lock:
        _last = None


def read(port: int, *, proc: Path | None = None, ss: Callable[[int], str | None] | None = None) -> Reading:
    """קריאה אחת. אינה זורקת, ואינה פותחת חיבור או שולחת חבילה."""
    global _last
    started = time.perf_counter()
    try:
        rtts = parse_ss((ss or _ss)(port) or "")
        total = parse_retrans(_snmp(proc or PROC) or "")
        with _lock:
            before, _last = _last, total if total is not None else _last
        delta = None if total is None or before is None or total < before else total - before
        return Reading(float(median(rtts)) if rtts else None, delta, len(rtts), round((time.perf_counter() - started) * 1000, 3))
    except Exception:  # noqa: BLE001 -- הקריאה אינה מעכבת ואינה מפילה את השליחה
        log.exception("brain: the passive network reading failed")
        return Reading(None, None, 0)


def net(port: int = product_ports.AGENT, *, proc: Path | None = None, ss: Callable[[int], str | None] | None = None) -> planes.Net:
    """מה שהמישור של הרשת (`planes.Net`) מקבל: ה-RTT וההפרש של השידורים החוזרים, **טריים כרגע** (`age_ms=0`). האבדן (`loss_permille`) אינו
    נקרא כאן ונשאר ``None``: הוא לא נאסף בנתיב הזה, ולכן המישור נשאר `NOT_MEASURED` ואומר איזה מהשלושה חסר (ראו `planes._net`)."""
    got = read(port, proc=proc, ss=ss)
    return planes.Net(loss_permille=None, rtt_ms=got.rtt_ms, retransmits=got.retransmits, age_ms=0, read_ms=got.took_ms)

